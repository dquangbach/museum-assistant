#!/usr/bin/env python3
"""Show RAG index, vector store, and Gemini readiness stats.

Usage:
    python3 rag/scripts/stats.py
    python3 rag/scripts/stats.py --json
    python3 rag/scripts/stats.py --cli
"""
import argparse
import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from rag.scripts._runner import run_rag_cli
from rag.scripts.chat import DEFAULT_RAG_URL, RAGHttpClient


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Kiểm tra trạng thái raw Markdown, PostgreSQL BM25, Qdrant và Gemini.")
    parser.add_argument("--url", default=DEFAULT_RAG_URL, help=f"URL dịch vụ RAG (mặc định {DEFAULT_RAG_URL})")
    parser.add_argument("--json", action="store_true", help="In JSON đầy đủ từ HTTP /health/ready và /stats")
    parser.add_argument("--cli", action="store_true", help="Chạy trực tiếp lệnh `rag.src.cli stats` thay vì gọi HTTP")
    parser.add_argument("--direct", action="store_true", help="Dùng kèm --cli để chạy trực tiếp không qua docker compose")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cli:
        return run_rag_cli(["stats"], direct=args.direct)

    raw_count = len(list((REPO_ROOT / "rag" / "data" / "raw").glob("*.md")))
    client = RAGHttpClient(base_url=args.url, timeout=15.0)
    try:
        ready = client.health_ready()
        stats = client.stats()
    except RuntimeError as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"raw_md_files": raw_count, "ready": ready, "stats": stats}, ensure_ascii=False, indent=2))
        return 0

    pg = stats.get("postgres", {})
    qd = stats.get("qdrant", {})
    gm = stats.get("gemini", {})
    print(f"Raw Markdown files : {raw_count} (rag/data/raw/)")
    print(
        f"PostgreSQL chunks  : {pg.get('chunks')} chunks | {pg.get('topics')} topics | "
        f"tokens min={pg.get('min_tokens')} avg={pg.get('avg_tokens')} max={pg.get('max_tokens')}"
    )
    print(
        f"PostgreSQL BM25    : schema={pg.get('bm25_schema')} | vocab={pg.get('bm25_vocab')} | "
        f"postings={pg.get('bm25_postings')} | synced={pg.get('bm25_synced')}"
    )
    print(
        f"Qdrant collection  : {qd.get('collection')} | points={qd.get('points_count')} | "
        f"dim={qd.get('vector_size')} | distance={qd.get('distance')} | status={qd.get('status')}"
    )
    print(
        f"Gemini generation  : configured={gm.get('configured')} | model={gm.get('model')} | "
        f"thinking_level={gm.get('thinking_level')}"
    )
    print(f"Service readiness  : {ready.get('status')} ({args.url})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
