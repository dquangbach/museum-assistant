"""Lightweight stdlib HTTP server for the Dockerized RAG service (PostgreSQL + Qdrant + Gemini)."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from typing import Any

from rag.src.clients.dut_ai import DUTClient
from rag.src.config import RAGConfig
from rag.src.generation.gemini_client import GeminiClient
from rag.src.generation.generator import RAGGenerator
from rag.src.retrieval.hybrid import HybridRetriever
from rag.src.storage.postgres_store import PostgresIndexStore
from rag.src.storage.qdrant_store import QdrantVectorStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("rag.server")


def build_handler(
    cfg: RAGConfig,
    *,
    pg_store: Any = None,
    qdrant_store: Any = None,
    dut_client: Any = None,
    gemini_client: Any = None,
) -> type[BaseHTTPRequestHandler]:
    pg = pg_store if pg_store is not None else PostgresIndexStore(cfg.postgres_dsn)
    qdrant = (
        qdrant_store
        if qdrant_store is not None
        else QdrantVectorStore(
            base_url=cfg.qdrant_url,
            collection=cfg.qdrant_collection,
            api_key=cfg.qdrant_api_key,
            chunk_loader=pg.get_chunks_by_ids,
        )
    )
    dut = dut_client if dut_client is not None else (DUTClient.from_config(cfg, timeout=15, max_retries=1) if cfg.dut_ai_api_key else None)
    gemini = gemini_client if gemini_client is not None else (GeminiClient.from_config(cfg) if cfg.gemini_api_key else None)
    retriever = HybridRetriever.from_stores(
        bm25_store=pg,
        vector_store=qdrant,
        client=dut,
        rerank_max_chars=cfg.rerank_max_chars,
    )
    generator = RAGGenerator(
        retriever=retriever,
        llm_client=gemini,
        default_min_rerank_score=cfg.min_rerank_score,
        default_top_k=cfg.top_k,
        default_candidate_k=cfg.candidate_k,
        default_hybrid_alpha=cfg.hybrid_alpha,
    )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:
            logger.info("%s - %s", self.address_string(), format % args)

        def _send_json(self, status: int, body: dict) -> None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json_body(self) -> dict | None:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 65536:
                self._send_json(400, {"detail": "Payload không hợp lệ."})
                return None
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(payload, dict):
                self._send_json(422, {"detail": "Body phải là JSON object."})
                return None
            return payload

        def do_GET(self) -> None:
            if self.path == "/health/live":
                self._send_json(200, {"status": "ok"})
                return
            if self.path == "/health/ready":
                pg_ok = False
                try:
                    pg_ok = pg.health()
                except Exception:
                    pg_ok = False
                qdrant_ok = qdrant.health()
                status = 200 if (pg_ok and qdrant_ok) else 503
                self._send_json(
                    status,
                    {
                        "status": "ok" if status == 200 else "degraded",
                        "postgres": "ok" if pg_ok else "unavailable",
                        "qdrant": "ok" if qdrant_ok else "unavailable",
                        "gemini": "configured" if gemini is not None else "not_configured",
                        "gemini_model": gemini.model if gemini is not None else cfg.gemini_model,
                    },
                )
                return
            if self.path == "/stats":
                try:
                    self._send_json(
                        200,
                        {
                            "storage_backend": "postgres_qdrant",
                            "postgres": pg.stats(),
                            "qdrant": qdrant.stats(),
                            "gemini": {
                                "configured": gemini is not None,
                                "model": gemini.model if gemini is not None else cfg.gemini_model,
                                "thinking_level": cfg.gemini_thinking_level,
                            },
                        },
                    )
                except Exception as exc:
                    logger.exception("Stats error")
                    self._send_json(503, {"detail": str(exc)})
                return
            self._send_json(404, {"detail": "Not found"})

        def _handle_query(self) -> None:
            payload = self._read_json_body()
            if payload is None:
                return
            query = str(payload.get("query") or payload.get("q") or "").strip()
            if len(query) < 2:
                self._send_json(422, {"detail": "Trường 'query' phải có ít nhất 2 ký tự."})
                return
            mode = str(payload.get("mode") or "hybrid")
            topic_id = payload.get("topic_id")
            group_id = payload.get("group_id")
            top_k = int(payload.get("top_k") or cfg.top_k)
            candidate_k = int(payload.get("candidate_k") or cfg.candidate_k)
            alpha = float(payload["alpha"]) if "alpha" in payload and payload["alpha"] is not None else cfg.hybrid_alpha
            use_rerank = bool(payload.get("rerank", cfg.use_rerank))

            candidates = retriever.retrieve(
                question=query,
                mode=mode,
                topic_id=topic_id,
                group_id=group_id,
                candidate_k=candidate_k,
                hybrid_alpha=alpha,
            )
            if mode == "bm25" or not use_rerank:
                hits = candidates[:top_k]
            else:
                hits = retriever.rerank(query, candidates, top_k=top_k)

            self._send_json(
                200,
                {
                    "query": query,
                    "mode": hits[0].mode if hits else mode,
                    "count": len(hits),
                    "results": [
                        {
                            "chunk_id": h.chunk["chunk_id"],
                            "topic_id": h.chunk["topic_id"],
                            "group_id": h.chunk["group_id"],
                            "breadcrumb": h.chunk["breadcrumb"],
                            "source_file": h.chunk["source_file"],
                            "token_count": h.chunk["token_count"],
                            "language": h.chunk["language"],
                            "score": h.score,
                            "cosine": h.cosine,
                            "bm25": h.bm25,
                            "rerank": h.rerank,
                            "text": h.chunk["text"],
                        }
                        for h in hits
                    ],
                },
            )

        def _handle_ask(self) -> None:
            if gemini is None:
                self._send_json(503, {"detail": "Thiếu GEMINI_API_KEY trên dịch vụ RAG."})
                return
            payload = self._read_json_body()
            if payload is None:
                return
            question = str(payload.get("question") or payload.get("query") or payload.get("q") or "").strip()
            if len(question) < 2:
                self._send_json(422, {"detail": "Trường 'question' phải có ít nhất 2 ký tự."})
                return
            mode = str(payload.get("mode") or "hybrid")
            topic_id = payload.get("topic_id")
            group_id = payload.get("group_id")
            top_k = int(payload["top_k"]) if payload.get("top_k") is not None else None
            candidate_k = int(payload["candidate_k"]) if payload.get("candidate_k") is not None else None
            alpha = float(payload["alpha"]) if payload.get("alpha") is not None else None
            min_score = (
                float(payload["min_rerank_score"])
                if payload.get("min_rerank_score") is not None
                else None
            )
            use_rerank = bool(payload.get("rerank", cfg.use_rerank))
            model_override = payload.get("model")

            result = generator.ask(
                question=question,
                mode=mode,
                topic_id=topic_id,
                group_id=group_id,
                top_k=top_k,
                candidate_k=candidate_k,
                hybrid_alpha=alpha,
                use_rerank=use_rerank,
                min_rerank_score=min_score,
                model=str(model_override).strip() if model_override else None,
            )
            self._send_json(200, result.to_dict())

        def do_POST(self) -> None:
            if self.path not in {"/query", "/ask"}:
                self._send_json(404, {"detail": "Not found"})
                return
            try:
                if self.path == "/query":
                    self._handle_query()
                else:
                    self._handle_ask()
            except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
                self._send_json(422, {"detail": str(exc)})
            except Exception as exc:
                logger.exception("POST %s failed", self.path)
                self._send_json(502, {"detail": str(exc)})

    return Handler


def create_server(
    cfg: RAGConfig,
    host: str = "0.0.0.0",
    port: int | None = None,
    *,
    pg_store: Any = None,
    qdrant_store: Any = None,
    dut_client: Any = None,
    gemini_client: Any = None,
) -> ThreadingHTTPServer:
    handler_cls = build_handler(
        cfg,
        pg_store=pg_store,
        qdrant_store=qdrant_store,
        dut_client=dut_client,
        gemini_client=gemini_client,
    )
    bind_port = port if port is not None else cfg.rag_port
    return ThreadingHTTPServer((host, bind_port), handler_cls)


def main() -> None:
    cfg = RAGConfig.from_env()
    pg_store = PostgresIndexStore(cfg.postgres_dsn)
    pg_store.ensure_schema()
    server = create_server(cfg, host="0.0.0.0", port=cfg.rag_port, pg_store=pg_store)
    logger.info(
        "RAG service listening on 0.0.0.0:%s (PostgreSQL + Qdrant + Gemini[%s])",
        cfg.rag_port,
        cfg.gemini_model if cfg.gemini_api_key else "disabled",
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
