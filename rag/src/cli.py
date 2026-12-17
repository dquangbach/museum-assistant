"""Unified CLI for standalone Markdown RAG (PostgreSQL + Qdrant default, optional local JSON)."""
import argparse
import hashlib
import json
from pathlib import Path

from rag.src.clients.dut_ai import DIMENSIONS, DUTClient
from rag.src.config import RAGConfig
from rag.src.generation.gemini_client import GeminiClient
from rag.src.generation.generator import RAGGenerator
from rag.src.ingestion.chunker import chunk_documents, ingest_markdown_directory
from rag.src.ingestion.markdown_loader import load_raw_markdown_dir
from rag.src.retrieval.bm25 import BM25Index
from rag.src.retrieval.dense import EMBEDDED_FIELD_CONTEXTUAL, EMBEDDED_FIELD_TEXT, build_embeddings_index
from rag.src.retrieval.hybrid import HybridRetriever
from rag.src.storage.postgres_store import PostgresIndexStore
from rag.src.storage.qdrant_store import QdrantVectorStore


def _make_pg_store(cfg: RAGConfig) -> PostgresIndexStore:
    return PostgresIndexStore(cfg.postgres_dsn)


def _make_qdrant_store(cfg: RAGConfig, pg_store: PostgresIndexStore | None = None) -> QdrantVectorStore:
    return QdrantVectorStore(
        base_url=cfg.qdrant_url,
        collection=cfg.qdrant_collection,
        api_key=cfg.qdrant_api_key,
        chunk_loader=pg_store.get_chunks_by_ids if pg_store is not None else None,
    )


def _cmd_ingest(args: argparse.Namespace, cfg: RAGConfig, storage: str) -> None:
    raw_dir = Path(args.raw_dir) if args.raw_dir else cfg.raw_dir
    chunk_size = args.chunk_size if args.chunk_size is not None else cfg.chunk_size_tokens
    overlap = args.chunk_overlap if args.chunk_overlap is not None else cfg.chunk_overlap_tokens

    if storage == "local":
        chunks_path = Path(args.output) if args.output else cfg.chunks_path
        chunks = ingest_markdown_directory(
            raw_dir=raw_dir,
            output_path=chunks_path,
            chunk_size_tokens=chunk_size,
            chunk_overlap_tokens=overlap,
        )
        tokens = [c.token_count for c in chunks]
        topics = {c.topic_id for c in chunks}
        print(
            f"[local] Ingested {len(topics)} topics -> {len(chunks)} chunks "
            f"(chunk_size={chunk_size}, overlap={overlap}, "
            f"tokens min={min(tokens)} avg={sum(tokens)/len(tokens):.1f} max={max(tokens)})."
        )
        print(f"Saved: {chunks_path}")
        return

    docs = load_raw_markdown_dir(raw_dir)
    chunks = chunk_documents(docs, chunk_size_tokens=chunk_size, chunk_overlap_tokens=overlap)
    chunk_dicts = [c.to_dict() for c in chunks]
    pg = _make_pg_store(cfg)
    result = pg.sync_chunks(chunk_dicts, chunk_size_tokens=chunk_size, chunk_overlap_tokens=overlap)
    tokens = [c.token_count for c in chunks]
    topics = {c.topic_id for c in chunks}
    print(
        f"[postgres] Ingested {len(topics)} topics -> {result['upserted']} chunks upserted "
        f"(deleted={result['deleted']}, chunk_size={chunk_size}, overlap={overlap}, "
        f"tokens min={min(tokens)} avg={sum(tokens)/len(tokens):.1f} max={max(tokens)})."
    )


def _cmd_index(args: argparse.Namespace, cfg: RAGConfig, storage: str) -> None:
    include_context = False if args.no_context else cfg.include_context
    field = EMBEDDED_FIELD_CONTEXTUAL if include_context else EMBEDDED_FIELD_TEXT

    if storage == "local":
        chunks_path = cfg.chunks_path
        if not chunks_path.exists():
            raise SystemExit(f"Chưa có {chunks_path}; hãy chạy `python3 -m rag.src.cli ingest --storage local` trước.")
        bm25 = BM25Index.build_from_chunks_file(chunks_path, cfg.bm25_index_path)
        print(f"[local] BM25 index saved: {cfg.bm25_index_path} (docs={len(bm25.chunks)}, vocab={bm25.vocab_size()}).")
        if args.bm25_only:
            return
        client = DUTClient.from_config(cfg)
        count = build_embeddings_index(
            chunks_path=chunks_path,
            output_path=cfg.embeddings_path,
            client=client,
            batch_size=args.batch_size,
            force=args.force,
            include_context=include_context,
            chunk_size_tokens=cfg.chunk_size_tokens,
            chunk_overlap_tokens=cfg.chunk_overlap_tokens,
        )
        print(f"[local] Dense embeddings saved: {cfg.embeddings_path} ({count} vectors, {DIMENSIONS}d, {field}).")
        return

    pg = _make_pg_store(cfg)
    bm25_info = pg.build_bm25_index()
    print(
        f"[postgres] BM25 index built in PostgreSQL: docs={bm25_info['docs']}, "
        f"vocab={bm25_info['vocab']}, postings={bm25_info['postings']} ({bm25_info['schema_version']})."
    )
    if args.bm25_only:
        return

    chunks = pg.list_chunks()
    qdrant = _make_qdrant_store(cfg, pg)
    client = DUTClient.from_config(cfg) if cfg.dut_ai_api_key else None
    seed_paths = [cfg.embeddings_cache_path, cfg.embeddings_path]
    sync_info = qdrant.sync_embeddings(
        chunks=chunks,
        client=client,
        include_context=include_context,
        batch_size=args.batch_size,
        force=args.force,
        seed_paths=seed_paths,
        cache_path=cfg.embeddings_cache_path,
    )
    print(
        f"[qdrant] Collection '{cfg.qdrant_collection}' synced ({DIMENSIONS}d, {field}): "
        f"total={sync_info['total_chunks']}, upserted={sync_info['upserted']}, "
        f"api={sync_info['embedded_via_api']}, seed={sync_info['reused_from_seed']}, "
        f"unchanged={sync_info['unchanged_in_qdrant']}, deleted={sync_info['deleted_stale']}."
    )


def _build_retriever(cfg: RAGConfig, storage: str, mode: str, need_client: bool) -> HybridRetriever:
    client = DUTClient.from_config(cfg, timeout=15, max_retries=1) if need_client else None
    if storage == "local":
        return HybridRetriever.load(
            chunks_path=cfg.chunks_path,
            bm25_path=cfg.bm25_index_path,
            embeddings_path=cfg.embeddings_path,
            client=client,
            require_dense=(mode in {"hybrid", "dense"}),
            rerank_max_chars=cfg.rerank_max_chars,
        )
    pg = _make_pg_store(cfg)
    qdrant = _make_qdrant_store(cfg, pg) if mode in {"hybrid", "dense"} else None
    return HybridRetriever.from_stores(bm25_store=pg, vector_store=qdrant, client=client, rerank_max_chars=cfg.rerank_max_chars)


def _cmd_query(args: argparse.Namespace, cfg: RAGConfig, storage: str) -> None:
    need_client = args.mode in {"hybrid", "dense"} or (not args.no_rerank and args.mode != "bm25")
    retriever = _build_retriever(cfg, storage, args.mode, need_client)

    alpha = cfg.hybrid_alpha if args.alpha is None else args.alpha
    candidates = retriever.retrieve(
        question=args.q,
        mode=args.mode,
        topic_id=args.topic,
        group_id=args.group,
        candidate_k=args.candidate_k,
        hybrid_alpha=alpha,
    )
    if args.mode == "bm25" or args.no_rerank or not cfg.use_rerank:
        results = candidates[: args.top_k]
    else:
        results = retriever.rerank(args.q, candidates, top_k=args.top_k)

    if not results:
        print("Không tìm thấy đoạn phù hợp.")
        return

    for rank, hit in enumerate(results, 1):
        c = hit.chunk
        print(
            f"\n{rank}. {c['chunk_id']} | storage={storage} | mode={hit.mode} | "
            f"score={hit.score:.6f} (cosine={hit.cosine:.4f}, bm25={hit.bm25:.4f})"
        )
        print(f"   Breadcrumb: {c['breadcrumb']}")
        print(f"   Source: {c['source_file']} | tokens={c['token_count']} | lang={c['language']}")
        preview = c["text"].replace("\n", " ")
        print(f"   Text: {preview[:320]}{'...' if len(preview) > 320 else ''}")


def _cmd_ask(args: argparse.Namespace, cfg: RAGConfig, storage: str) -> None:
    need_dut = args.mode in {"hybrid", "dense"} or (not args.no_rerank and args.mode != "bm25")
    retriever = _build_retriever(cfg, storage, args.mode, need_dut)
    gemini = GeminiClient.from_config(cfg, model=args.model)
    generator = RAGGenerator(
        retriever=retriever,
        llm_client=gemini,
        default_min_rerank_score=cfg.min_rerank_score,
        default_top_k=cfg.top_k,
        default_candidate_k=cfg.candidate_k,
        default_hybrid_alpha=cfg.hybrid_alpha,
    )
    result = generator.ask(
        question=args.q,
        mode=args.mode,
        topic_id=args.topic,
        group_id=args.group,
        top_k=args.top_k,
        candidate_k=args.candidate_k,
        hybrid_alpha=args.alpha,
        use_rerank=cfg.use_rerank and not args.no_rerank,
        min_rerank_score=args.min_score,
        model=args.model,
    )
    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
        return

    print(result.answer)
    usage_str = ""
    if result.usage:
        usage_str = f" | tokens={result.usage.get('total_tokens', 0)}"
    print(
        f"\n[answered={result.answered} | model={result.model} | "
        f"mode={result.retrieval_mode} | prompt={result.prompt_version}{usage_str}]"
    )
    if args.show_sources and result.sources:
        print("Sources:")
        for idx, src in enumerate(result.sources, 1):
            print(
                f"  {idx}. {src['chunk_id']} ({src['topic_id']}) "
                f"score={src['score']:.4f} | {src['breadcrumb']}"
            )


def _cmd_stats(args: argparse.Namespace, cfg: RAGConfig, storage: str) -> None:
    raw_files = sorted(cfg.raw_dir.glob("*.md"))
    print(f"Raw Markdown files: {len(raw_files)} ({cfg.raw_dir})")
    print(f"Storage backend: {storage}")

    if storage == "local":
        if not cfg.chunks_path.exists():
            print("chunks.json: NOT BUILT")
            return
        raw_bytes = cfg.chunks_path.read_bytes()
        chunks_sha = hashlib.sha256(raw_bytes).hexdigest()
        chunks = json.loads(raw_bytes)
        tokens = [c["token_count"] for c in chunks]
        print(
            f"chunks.json: {len(chunks)} chunks | {len({c['topic_id'] for c in chunks})} topics | "
            f"tokens min={min(tokens)} avg={sum(tokens)/len(tokens):.1f} max={max(tokens)}"
        )
        if cfg.bm25_index_path.exists():
            bm = json.loads(cfg.bm25_index_path.read_text(encoding="utf-8"))
            synced = bm.get("source_sha256") == chunks_sha
            print(f"bm25_index.json: docs={bm.get('doc_count')} | vocab={len(bm['fields']['body_acc']['df'])} | synced={synced}")
        else:
            print("bm25_index.json: NOT BUILT")
        if cfg.embeddings_path.exists():
            emb = json.loads(cfg.embeddings_path.read_text(encoding="utf-8"))
            synced = emb.get("source_sha256") == chunks_sha
            print(
                f"embeddings.json: vectors={len(emb.get('records', []))} | model={emb.get('model')} | "
                f"field={emb.get('embedded_field')} | synced={synced}"
            )
        else:
            print("embeddings.json: NOT BUILT")
        return

    pg = _make_pg_store(cfg)
    pg_stats = pg.stats()
    print(
        f"PostgreSQL rag_chunks: {pg_stats['chunks']} chunks | {pg_stats['topics']} topics | "
        f"tokens min={pg_stats['min_tokens']} avg={pg_stats['avg_tokens']} max={pg_stats['max_tokens']}"
    )
    print(
        f"PostgreSQL BM25: schema={pg_stats['bm25_schema']} | vocab={pg_stats['bm25_vocab']} | "
        f"postings={pg_stats['bm25_postings']} | synced={pg_stats['bm25_synced']}"
    )
    qdrant = _make_qdrant_store(cfg, pg)
    q_stats = qdrant.stats()
    if q_stats.get("exists"):
        print(
            f"Qdrant '{q_stats['collection']}': points={q_stats['points_count']} | "
            f"vector_size={q_stats['vector_size']} | distance={q_stats['distance']} | status={q_stats['status']}"
        )
    else:
        print(f"Qdrant '{q_stats['collection']}': NOT CREATED")


def main(argv: list[str] | None = None) -> None:
    cfg = RAGConfig.from_env()
    parser = argparse.ArgumentParser(description="Standalone Markdown RAG CLI (PostgreSQL BM25 + Qdrant Vectors)")
    parser.add_argument(
        "--storage",
        choices=["postgres_qdrant", "local"],
        default=cfg.storage_backend,
        help=f"Storage backend (default {cfg.storage_backend})",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_ingest = sub.add_parser("ingest", help="Parse Markdown files in rag/data/raw and store chunks")
    p_ingest.add_argument("--raw-dir", help="Override raw Markdown directory")
    p_ingest.add_argument("--output", help="Override local chunks.json path (local mode only)")
    p_ingest.add_argument("--chunk-size", type=int, help=f"Target chunk size in tokens (default {cfg.chunk_size_tokens})")
    p_ingest.add_argument("--chunk-overlap", type=int, help=f"Overlap in tokens (default {cfg.chunk_overlap_tokens})")

    p_index = sub.add_parser("index", help="Build BM25 index (PostgreSQL) and Dense vectors (Qdrant)")
    p_index.add_argument("--bm25-only", action="store_true", help="Only build BM25 index (no vector upsert)")
    p_index.add_argument("--force", action="store_true", help="Force re-upsert all vectors")
    p_index.add_argument("--batch-size", type=int, default=8)
    p_index.add_argument("--no-context", action="store_true", help="Embed raw text only instead of contextual_v1")

    p_query = sub.add_parser("query", help="Search the indexed Markdown knowledge base")
    p_query.add_argument("--q", required=True, help="Search query")
    p_query.add_argument("--mode", choices=["hybrid", "bm25", "dense"], default="hybrid")
    p_query.add_argument("--topic", help="Filter by topic_id, e.g. TOPIC013")
    p_query.add_argument("--group", help="Filter by group_id, e.g. GROUP03")
    p_query.add_argument("--candidate-k", type=int, default=cfg.candidate_k)
    p_query.add_argument("--top-k", type=int, default=cfg.top_k)
    p_query.add_argument("--alpha", type=float, help=f"Dense weight in RRF (default {cfg.hybrid_alpha})")
    p_query.add_argument("--no-rerank", action="store_true", help="Skip DUT AI /rerank step")

    p_ask = sub.add_parser("ask", help="Retrieve relevant chunks and generate a clean answer with Gemini")
    p_ask.add_argument("--q", required=True, help="Visitor question")
    p_ask.add_argument("--mode", choices=["hybrid", "bm25", "dense"], default="hybrid")
    p_ask.add_argument("--topic", help="Filter by topic_id, e.g. TOPIC013")
    p_ask.add_argument("--group", help="Filter by group_id, e.g. GROUP03")
    p_ask.add_argument("--candidate-k", type=int, default=cfg.candidate_k)
    p_ask.add_argument("--top-k", type=int, default=cfg.top_k)
    p_ask.add_argument("--alpha", type=float, help=f"Dense weight in RRF (default {cfg.hybrid_alpha})")
    p_ask.add_argument("--min-score", type=float, help=f"Min rerank threshold (default {cfg.min_rerank_score})")
    p_ask.add_argument("--no-rerank", action="store_true", help="Skip DUT AI /rerank step")
    p_ask.add_argument("--model", help=f"Override Gemini model (default {cfg.gemini_model})")
    p_ask.add_argument("--show-sources", action="store_true", help="Display matched source metadata below the answer")
    p_ask.add_argument("--json", action="store_true", help="Output full structured JSON response")

    sub.add_parser("stats", help="Show raw files, PostgreSQL index, and Qdrant vector stats")

    args = parser.parse_args(argv)
    try:
        if args.command == "ingest":
            _cmd_ingest(args, cfg, args.storage)
        elif args.command == "index":
            _cmd_index(args, cfg, args.storage)
        elif args.command == "query":
            _cmd_query(args, cfg, args.storage)
        elif args.command == "ask":
            _cmd_ask(args, cfg, args.storage)
        elif args.command == "stats":
            _cmd_stats(args, cfg, args.storage)
    except (ValueError, RuntimeError, OSError, KeyError) as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
