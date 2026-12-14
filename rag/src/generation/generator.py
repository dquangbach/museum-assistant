"""End-to-end RAG answer generator (Retrieve -> Rerank -> Gate -> Gemini -> Clean Text)."""
import logging
from typing import Any

from rag.src.generation.prompts import (
    NO_EVIDENCE_ANSWER,
    PROMPT_VERSION,
    SYSTEM_INSTRUCTION,
    build_user_prompt,
    clean_answer_text,
    is_refusal_answer,
)
from rag.src.retrieval.hybrid import HybridRetriever
from rag.src.schemas import AskResult, SearchHit

logger = logging.getLogger("rag.generation")


def _hit_to_source(hit: SearchHit) -> dict[str, Any]:
    chunk = hit.chunk
    return {
        "chunk_id": chunk["chunk_id"],
        "topic_id": chunk["topic_id"],
        "group_id": chunk["group_id"],
        "topic_title": chunk.get("topic_title", ""),
        "section_title": chunk.get("section_title", ""),
        "breadcrumb": chunk.get("breadcrumb", ""),
        "source_file": chunk.get("source_file", ""),
        "score": round(float(hit.score), 6),
        "cosine": round(float(hit.cosine), 6),
        "bm25": round(float(hit.bm25), 6),
        "rerank": round(float(hit.rerank), 6) if hit.rerank is not None else None,
    }


class RAGGenerator:
    """Orchestrates retrieval, two-layer abstention gating, and clean Gemini generation."""

    def __init__(
        self,
        retriever: HybridRetriever,
        llm_client: Any = None,
        default_min_rerank_score: float = 0.05,
        default_top_k: int = 3,
        default_candidate_k: int = 10,
        default_hybrid_alpha: float = 0.7,
    ):
        self.retriever = retriever
        self.llm_client = llm_client
        self.default_min_rerank_score = float(default_min_rerank_score)
        self.default_top_k = int(default_top_k)
        self.default_candidate_k = int(default_candidate_k)
        self.default_hybrid_alpha = float(default_hybrid_alpha)

    def ask(
        self,
        question: str,
        *,
        mode: str = "hybrid",
        topic_id: str | None = None,
        group_id: str | None = None,
        top_k: int | None = None,
        candidate_k: int | None = None,
        hybrid_alpha: float | None = None,
        use_rerank: bool = True,
        min_rerank_score: float | None = None,
        model: str | None = None,
        fallback_to_bm25: bool = True,
    ) -> AskResult:
        cleaned = (question or "").strip()
        if len(cleaned) < 2:
            raise ValueError("Câu hỏi phải có ít nhất 2 ký tự.")
        if len(cleaned) > 2000:
            raise ValueError("Câu hỏi không được vượt quá 2000 ký tự.")
        if self.llm_client is None:
            raise ValueError("Thiếu GEMINI_API_KEY để sinh câu trả lời.")

        k = self.default_top_k if top_k is None else int(top_k)
        cand_k = self.default_candidate_k if candidate_k is None else int(candidate_k)
        alpha = self.default_hybrid_alpha if hybrid_alpha is None else float(hybrid_alpha)
        min_score = self.default_min_rerank_score if min_rerank_score is None else float(min_rerank_score)

        if k < 1 or k > 10:
            raise ValueError("top_k phải nằm trong khoảng [1, 10].")
        if cand_k < 1 or cand_k > 50:
            raise ValueError("candidate_k phải nằm trong khoảng [1, 50].")
        if min_score < 0.0:
            raise ValueError("min_rerank_score phải >= 0.")

        target_model = (model or getattr(self.llm_client, "model", "")).strip()

        used_bm25_fallback = False
        try:
            candidates = self.retriever.retrieve(
                question=cleaned,
                mode=mode,
                topic_id=topic_id,
                group_id=group_id,
                candidate_k=cand_k,
                hybrid_alpha=alpha,
            )
        except RuntimeError as exc:
            if mode == "hybrid" and fallback_to_bm25:
                logger.warning("Hybrid retrieval failed (%s); falling back to PostgreSQL BM25.", exc)
                used_bm25_fallback = True
                candidates = self.retriever.retrieve(
                    question=cleaned,
                    mode="bm25",
                    topic_id=topic_id,
                    group_id=group_id,
                    candidate_k=cand_k,
                    hybrid_alpha=alpha,
                )
            else:
                raise

        if not candidates:
            return AskResult(
                question=cleaned,
                answer=NO_EVIDENCE_ANSWER,
                answered=False,
                model=target_model,
                prompt_version=PROMPT_VERSION,
                retrieval_mode="bm25_fallback" if used_bm25_fallback else mode,
                sources=[],
                usage={},
            )

        if used_bm25_fallback or mode == "bm25" or not use_rerank:
            retrieval_mode = "bm25_fallback" if used_bm25_fallback else candidates[0].mode
            hits = [h for h in candidates[:k] if h.score > 0.0]
        else:
            try:
                reranked = self.retriever.rerank(cleaned, candidates, top_k=min(k, len(candidates)))
                retrieval_mode = reranked[0].mode if reranked else f"{mode}+rerank"
                hits = [h for h in reranked if h.rerank is not None and h.rerank >= min_score]
            except RuntimeError as exc:
                if mode == "hybrid" and fallback_to_bm25:
                    logger.warning("DUT AI rerank failed (%s); falling back to unreranked hybrid hits.", exc)
                    retrieval_mode = "hybrid_fallback"
                    hits = [h for h in candidates[:k] if h.score > 0.0]
                else:
                    raise

        # Layer 1 abstention gate: skip Gemini call if no chunk clears relevance threshold.
        if not hits:
            return AskResult(
                question=cleaned,
                answer=NO_EVIDENCE_ANSWER,
                answered=False,
                model=target_model,
                prompt_version=PROMPT_VERSION,
                retrieval_mode=retrieval_mode,
                sources=[],
                usage={},
            )

        user_prompt = build_user_prompt(cleaned, hits)
        response = self.llm_client.generate(
            prompt=user_prompt,
            system_instruction=SYSTEM_INSTRUCTION,
            model=model,
        )
        answer = clean_answer_text(response.text)

        # Layer 2 abstention gate: model explicitly declined due to missing evidence in context.
        if is_refusal_answer(answer):
            return AskResult(
                question=cleaned,
                answer=NO_EVIDENCE_ANSWER,
                answered=False,
                model=response.model,
                prompt_version=PROMPT_VERSION,
                retrieval_mode=retrieval_mode,
                sources=[],
                usage=response.usage,
            )

        return AskResult(
            question=cleaned,
            answer=answer,
            answered=True,
            model=response.model,
            prompt_version=PROMPT_VERSION,
            retrieval_mode=retrieval_mode,
            sources=[_hit_to_source(h) for h in hits],
            usage=response.usage,
        )
