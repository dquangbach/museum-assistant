#!/usr/bin/env python3
"""Build PostgreSQL BM25 inverted index and incrementally sync Qdrant dense vectors.

Only new/modified chunks are sent to DUT AI /embed; deleted chunks are pruned from Qdrant:
    python3 rag/scripts/index.py
    python3 rag/scripts/index.py --bm25-only
    python3 rag/scripts/index.py --force
"""
import argparse
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from rag.scripts._runner import run_rag_cli


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Xây dựng chỉ mục BM25 (PostgreSQL) và đồng bộ vector BAAI/bge-m3 (Qdrant)."
    )
    parser.add_argument("--bm25-only", action="store_true", help="Chỉ cập nhật BM25 trong PostgreSQL, bỏ qua Qdrant")
    parser.add_argument("--force", action="store_true", help="Ép upsert lại toàn bộ vector lên Qdrant")
    parser.add_argument("--batch-size", type=int, help="Số chunk mỗi batch gọi DUT AI /embed (mặc định 8)")
    parser.add_argument("--no-context", action="store_true", help="Chỉ embed text gốc thay vì contextual_v1")
    parser.add_argument("--storage", choices=["postgres_qdrant", "local"], help="Backend lưu trữ")
    parser.add_argument("--direct", action="store_true", help="Chạy trực tiếp trên Python hiện tại, không qua docker compose")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cli_args = ["index"]
    if args.bm25_only:
        cli_args.append("--bm25-only")
    if args.force:
        cli_args.append("--force")
    if args.batch_size is not None:
        cli_args.extend(["--batch-size", str(args.batch_size)])
    if args.no_context:
        cli_args.append("--no-context")
    return run_rag_cli(cli_args, storage=args.storage, direct=args.direct)


if __name__ == "__main__":
    raise SystemExit(main())
