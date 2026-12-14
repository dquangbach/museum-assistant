#!/usr/bin/env python3
"""Ingest raw Markdown files (rag/data/raw/*.md) and sync chunks into PostgreSQL.

Run after editing or adding Markdown files in `rag/data/raw/`:
    python3 rag/scripts/ingest.py
    python3 rag/scripts/ingest.py --chunk-size 500 --chunk-overlap 80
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
        description="Parse rag/data/raw/*.md thành chunks (~500 tokens) và đồng bộ vào PostgreSQL."
    )
    parser.add_argument("--raw-dir", help="Thư mục Markdown nguồn (mặc định rag/data/raw)")
    parser.add_argument("--chunk-size", type=int, help="Số token mục tiêu mỗi chunk (mặc định theo .env)")
    parser.add_argument("--chunk-overlap", type=int, help="Số token overlap giữa 2 chunk liền kề")
    parser.add_argument("--storage", choices=["postgres_qdrant", "local"], help="Backend lưu trữ")
    parser.add_argument("--output", help="Đường dẫn chunks.json (chỉ dùng với --storage local)")
    parser.add_argument("--direct", action="store_true", help="Chạy trực tiếp trên Python hiện tại, không qua docker compose")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cli_args = ["ingest"]
    if args.raw_dir:
        cli_args.extend(["--raw-dir", args.raw_dir])
    if args.chunk_size is not None:
        cli_args.extend(["--chunk-size", str(args.chunk_size)])
    if args.chunk_overlap is not None:
        cli_args.extend(["--chunk-overlap", str(args.chunk_overlap)])
    if args.output:
        cli_args.extend(["--output", args.output])
    return run_rag_cli(cli_args, storage=args.storage, direct=args.direct)


if __name__ == "__main__":
    raise SystemExit(main())
