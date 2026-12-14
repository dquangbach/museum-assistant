import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

from rag.src.clients.dut_ai import DIMENSIONS, DUTClient, normalize
from rag.src.retrieval.bm25 import BM25Index
from rag.src.retrieval.dense import (
    EMBEDDED_FIELD_CONTEXTUAL,
    DenseIndex,
    build_embedding_text,
    build_embeddings_index,
)
from rag.src.retrieval.hybrid import HybridRetriever


class FakeClient:
    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * (DIMENSIONS - 1) for _ in texts]

    def rerank(self, question: str, texts: list[str]) -> list[dict]:
        return [{"index": i, "score": float(i + 1) / len(texts)} for i in reversed(range(len(texts)))]


class HybridRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.chunks_path = Path(self.tmp.name) / "chunks.json"
        self.bm25_path = Path(self.tmp.name) / "bm25_index.json"
        self.emb_path = Path(self.tmp.name) / "embeddings.json"
        self.chunks = [
            {
                "chunk_id": "TOPIC005_S01_C01",
                "topic_id": "TOPIC005",
                "group_id": "GROUP02",
                "topic_title": "Văn hóa Sa Huỳnh",
                "section_title": "Mộ chum",
                "breadcrumb": "Khảo cổ > Văn hóa Sa Huỳnh > Mộ chum",
                "text": "Người Sa Huỳnh mai táng bằng mộ chum gốm.",
            },
            {
                "chunk_id": "TOPIC013_S01_C01",
                "topic_id": "TOPIC013",
                "group_id": "GROUP03",
                "topic_title": "Thành Điện Hải",
                "section_title": "Súng thần công",
                "breadcrumb": "Lịch sử đấu tranh > Thành Điện Hải > Súng thần công",
                "text": "Khẩu súng thần công bằng đồng phát hiện tại Xuân Thiều năm 2019.",
            },
        ]
        self.chunks_path.write_text(json.dumps(self.chunks, ensure_ascii=False), encoding="utf-8")
        self.client = FakeClient()
        BM25Index.build_from_chunks_file(self.chunks_path, self.bm25_path)
        build_embeddings_index(self.chunks_path, self.emb_path, self.client)

    def test_contextual_embedding_and_cache_isolation(self):
        formatted = build_embedding_text(self.chunks[0], include_context=True)
        self.assertIn("Đường dẫn: Khảo cổ > Văn hóa Sa Huỳnh > Mộ chum", formatted)
        self.assertIn("Nội dung: Người Sa Huỳnh mai táng bằng mộ chum gốm.", formatted)
        data = json.loads(self.emb_path.read_text(encoding="utf-8"))
        self.assertEqual(data["embedded_field"], EMBEDDED_FIELD_CONTEXTUAL)

        # Cached vectors reused when force=True with same embedded_field
        with patch.object(self.client, "embed", side_effect=AssertionError("should use cache")):
            build_embeddings_index(self.chunks_path, self.emb_path, self.client, force=True, include_context=True)

        # Switching include_context=False must NOT reuse contextual_v1 cache
        seen_texts: list[str] = []
        with patch.object(
            self.client,
            "embed",
            side_effect=lambda texts: seen_texts.extend(texts) or FakeClient().embed(texts),
        ):
            build_embeddings_index(self.chunks_path, self.emb_path, self.client, force=True, include_context=False)
        self.assertEqual(len(seen_texts), 2)
        self.assertFalse(seen_texts[0].startswith("Đường dẫn:"))

    def test_hybrid_rrf_boosts_bm25_and_caches_query(self):
        retriever = HybridRetriever.load(
            self.chunks_path, self.bm25_path, self.emb_path, client=self.client
        )
        with patch.object(self.client, "embed", wraps=self.client.embed) as spy:
            # Dense vectors are tied (both [1, 0, ...]), so BM25 lifts TOPIC013 to rank #1!
            hits = retriever.retrieve("sung than cong xuan thieu", mode="hybrid", hybrid_alpha=0.7)
            self.assertEqual(hits[0].chunk["chunk_id"], "TOPIC013_S01_C01")
            self.assertGreater(hits[0].bm25, 0.0)
            # Second identical query uses LRU cache
            retriever.retrieve("sung than cong xuan thieu", mode="hybrid", hybrid_alpha=0.7)
            self.assertEqual(spy.call_count, 1)

    def test_bm25_only_mode_works_without_embeddings_or_client(self):
        retriever = HybridRetriever.load(
            self.chunks_path, self.bm25_path, embeddings_path=None, client=None, require_dense=False
        )
        hits = retriever.retrieve("mộ chum", mode="bm25")
        self.assertEqual(hits[0].chunk["chunk_id"], "TOPIC005_S01_C01")
        self.assertEqual(hits[0].mode, "bm25")

    def test_rerank_includes_breadcrumb(self):
        retriever = HybridRetriever.load(
            self.chunks_path, self.bm25_path, self.emb_path, client=self.client
        )
        candidates = retriever.retrieve("mộ chum", mode="hybrid")
        captured: list[str] = []
        with patch.object(
            self.client,
            "rerank",
            side_effect=lambda q, texts: captured.extend(texts)
            or [{"index": i, "score": 0.9 - i * 0.2} for i in range(len(texts))],
        ):
            reranked = retriever.rerank("mộ chum", candidates, top_k=2)
        self.assertTrue(captured[0].startswith("Khảo cổ > Văn hóa Sa Huỳnh > Mộ chum\n"))
        self.assertEqual(reranked[0].mode, "hybrid+rerank")

    def test_dense_index_rejects_modified_chunks(self):
        self.chunks_path.write_text(self.chunks_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
        with self.assertRaises(ValueError):
            DenseIndex.load(self.chunks_path, self.emb_path)

    def test_dut_client_retry_and_validation(self):
        for bad_vec in ([0.0] * DIMENSIONS, [1.0, 2.0], [float("nan")] * DIMENSIONS):
            with self.assertRaises(ValueError):
                normalize(bad_vec)

        client = DUTClient("test-key", "https://textembedding.dutai.io.vn/v1/", max_retries=3)
        self.assertEqual(client.base_url, "https://textembedding.dutai.io.vn")

        class FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps([[1.0] + [0.0] * (DIMENSIONS - 1)]).encode("utf-8")

        attempts = {"n": 0}

        class FakeOpener:
            def open(self, req, timeout=120):
                attempts["n"] += 1
                if attempts["n"] < 2:
                    raise URLError("transient")
                return FakeResp()

        with patch("rag.src.clients.dut_ai.build_opener", return_value=FakeOpener()), patch(
            "rag.src.clients.dut_ai.time.sleep"
        ):
            vecs = client.embed(["hello"])
            self.assertEqual(len(vecs), 1)
            self.assertEqual(attempts["n"], 2)


if __name__ == "__main__":
    unittest.main()
