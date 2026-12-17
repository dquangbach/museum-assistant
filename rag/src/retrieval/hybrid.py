"""Hybrid retriever supporting both PostgreSQL+Qdrant (Docker) and local JSON backends."""
from collections import OrderedDict
from pathlib import Path
from typing import Any

from rag.src.retrieval.bm25 import BM25Index
from rag.src.retrieval.dense import DenseIndex
from rag.src.schemas import SearchHit


class HybridRetriever:
    def __init__(
        self,
        bm25_index: Any,
        dense_index: Any = None,
        client: Any = None,
        max_query_cache: int = 256,
        rerank_max_chars: int = 1200,
    ):
        if rerank_max_chars < 256:
            raise ValueError("RAG_RERANK_MAX_CHARS phải >= 256.")
        self.rerank_max_chars = rerank_max_chars
        self.bm25_index = bm25_index
        self.dense_index = dense_index
        self.client = client
        self.max_query_cache = max(0, int(max_query_cache))
        self._query_cache: OrderedDict[str, list[float]] = OrderedDict()

    @classmethod
    def load(
        cls,
        chunks_path: Path,
        bm25_path: Path,
        embeddings_path: Path | None = None,
        client: Any = None,
        require_dense: bool = True,
        rerank_max_chars: int = 1200,
    ) -> "HybridRetriever":
        bm25 = BM25Index.load(chunks_path, bm25_path)
        dense: DenseIndex | None = None
        if embeddings_path is not None and Path(embeddings_path).exists():
            dense = DenseIndex.load(chunks_path, embeddings_path)
        elif require_dense:
            raise ValueError("Chưa có chỉ mục embeddings.json; hãy chạy `python3 -m rag.src.cli index --storage local` trước.")
        return cls(bm25_index=bm25, dense_index=dense, client=client, rerank_max_chars=rerank_max_chars)

    @classmethod
    def from_stores(
        cls,
        bm25_store: Any,
        vector_store: Any = None,
        client: Any = None,
        max_query_cache: int = 256,
        rerank_max_chars: int = 1200,
    ) -> "HybridRetriever":
        return cls(
            bm25_index=bm25_store,
            dense_index=vector_store,
            client=client,
            max_query_cache=max_query_cache,
            rerank_max_chars=rerank_max_chars,
        )

    def _embed_query(self, query_text: str) -> list[float]:
        if self.client is None:
            raise ValueError("Thiếu DUTClient để tạo query embedding.")
        if self.max_query_cache > 0 and query_text in self._query_cache:
            self._query_cache.move_to_end(query_text)
            return self._query_cache[query_text]
        vector = self.client.embed([query_text])[0]
        if self.max_query_cache > 0:
            self._query_cache[query_text] = vector
            if len(self._query_cache) > self.max_query_cache:
                self._query_cache.popitem(last=False)
        return vector

    def retrieve(
        self,
        question: str,
        mode: str = "hybrid",
        topic_id: str | None = None,
        group_id: str | None = None,
        candidate_k: int = 5,
        hybrid_alpha: float = 0.7,
    ) -> list[SearchHit]:
        if candidate_k < 1:
            raise ValueError("candidate_k phải >= 1.")
        if mode not in {"hybrid", "bm25", "dense"}:
            raise ValueError("mode phải thuộc {'hybrid', 'bm25', 'dense'}.")
        if not 0.0 <= hybrid_alpha <= 1.0:
            raise ValueError("hybrid_alpha phải trong khoảng [0, 1].")

        cleaned = question.strip()
        if not cleaned:
            return []

        if mode == "bm25":
            rows = self.bm25_index.search(cleaned, topic_id=topic_id, group_id=group_id, top_k=candidate_k)
            return [SearchHit(chunk=r["chunk"], score=r["score"], bm25=r["score"], mode="bm25") for r in rows]

        if self.dense_index is None:
            raise ValueError(f"Chế độ '{mode}' cần chỉ mục dense embeddings.")

        # Short-circuit without API call when using an in-memory DenseIndex and no chunks match the filter.
        if hasattr(self.dense_index, "chunks"):
            eligible_count = sum(
                1
                for c in self.dense_index.chunks
                if (not topic_id or c.get("topic_id") == topic_id)
                and (not group_id or c.get("group_id") == group_id)
            )
            if eligible_count == 0:
                return []

        query_vec = self._embed_query(cleaned)
        pool_k = max(candidate_k * 3, 40)
        dense_rows = self.dense_index.search(query_vec, topic_id=topic_id, group_id=group_id, top_k=pool_k)

        if mode == "dense" or hybrid_alpha >= 1.0:
            return [
                SearchHit(chunk=r["chunk"], score=r["cosine"], cosine=r["cosine"], mode="dense")
                for r in dense_rows[:candidate_k]
            ]

        bm25_rows = self.bm25_index.search(cleaned, topic_id=topic_id, group_id=group_id, top_k=pool_k)

        k_rrf = 60.0
        dense_rank = {r["chunk"]["chunk_id"]: (rank, r["cosine"], r["chunk"]) for rank, r in enumerate(dense_rows, 1)}
        bm25_rank = {r["chunk"]["chunk_id"]: (rank, r["score"], r["chunk"]) for rank, r in enumerate(bm25_rows, 1)}

        all_ids = set(dense_rank) | set(bm25_rank)
        fused: list[SearchHit] = []
        for cid in all_ids:
            rrf = 0.0
            cos = 0.0
            bm = 0.0
            chunk = None
            if cid in dense_rank:
                d_r, cos, chunk = dense_rank[cid]
                rrf += hybrid_alpha / (k_rrf + d_r)
            if cid in bm25_rank:
                b_r, bm, b_chunk = bm25_rank[cid]
                rrf += (1.0 - hybrid_alpha) / (k_rrf + b_r)
                if chunk is None:
                    chunk = b_chunk
            fused.append(SearchHit(chunk=chunk, score=rrf, bm25=bm, cosine=cos, mode="hybrid"))

        fused.sort(key=lambda h: (-h.score, -h.cosine, -h.bm25, h.chunk["chunk_id"]))
        return fused[:candidate_k]

    def rerank(self, question: str, candidates: list[SearchHit], top_k: int = 3) -> list[SearchHit]:
        if top_k < 1:
            raise ValueError("top_k phải >= 1.")
        if not candidates:
            return []
        if self.client is None:
            raise ValueError("Thiếu DUTClient để gọi /rerank.")
        # Trim only scoring payload; generation and source text retain full chunks.
        texts = []
        for hit in candidates:
            breadcrumb = (hit.chunk.get("breadcrumb") or "").strip()[:200]
            prefix = f"{breadcrumb}\n" if breadcrumb else ""
            budget = self.rerank_max_chars - len(prefix)
            text = hit.chunk["text"].strip()
            if len(text) > budget:
                preview = text[:budget]
                # Avoid cutting the last word when a whitespace boundary is available.
                boundary = preview.rfind(" ")
                text = preview[:boundary] if boundary > budget // 2 else preview
            texts.append(prefix + text)
        rows = self.client.rerank(question, texts)
        out: list[SearchHit] = []
        for r in rows[:top_k]:
            src = candidates[r["index"]]
            out.append(
                SearchHit(
                    chunk=src.chunk,
                    score=r["score"],
                    bm25=src.bm25,
                    cosine=src.cosine,
                    rerank=r["score"],
                    mode=f"{src.mode}+rerank",
                )
            )
        return out
