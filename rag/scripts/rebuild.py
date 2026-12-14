#!/usr/bin/env python3
"""One-command pipeline to re-ingest raw Markdown, rebuild BM25, sync Qdrant vectors, and check stats.

Use this right after editing or adding `.md` files in `rag/data/raw/`:
    python3 rag/scripts/rebuild.py
    python3 rag/scripts/rebuild.py --bm25-only
    python3 rag/scripts/rebuild.py --force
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
        description="Đồng bộ trọn gói sau khi cập nhật rag/data/raw/*.md: ingest -> index (BM25 + Qdrant) -> stats."
    )
    parser.add_argument("--raw-dir", help="Thư mục Markdown nguồn (mặc định rag/data/raw)")
    parser.add_argument("--chunk-size", type=int, help="Số token mục tiêu mỗi chunk")
    parser.add_argument("--chunk-overlap", type=int, help="Số token overlap giữa 2 chunk")
    parser.add_argument("--bm25-only", action="store_true", help="Chỉ cập nhật BM25, chưa đồng bộ vector Qdrant")
    parser.add_argument("--force", action="store_true", help="Ép upsert lại toàn bộ vector lên Qdrant")
    parser.add_argument("--batch-size", type=int, help="Batch size gọi DUT AI /embed")
    parser.add_argument("--no-context", action="store_true", help="Chỉ embed text gốc thay vì contextual_v1")
    parser.add_argument("--storage", choices=["postgres_qdrant", "local"], help="Backend lưu trữ")
    parser.add_argument("--direct", action="store_true", help="Chạy trực tiếp trên Python hiện tại, không qua docker compose")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    ingest_cmd = ["ingest"]
    if args.raw_dir:
        ingest_cmd.extend(["--raw-dir", args.raw_dir])
    if args.chunk_size is not None:
        ingest_cmd.extend(["--chunk-size", str(args.chunk_size)])
    if args.chunk_overlap is not None:
        ingest_cmd.extend(["--chunk-overlap", str(args.chunk_overlap)])

    index_cmd = ["index"]
    if args.bm25_only:
        index_cmd.append("--bm25-only")
    if args.force:
        index_cmd.append("--force")
    if args.batch_size is not None:
        index_cmd.extend(["--batch-size", str(args.batch_size)])
    if args.no_context:
        index_cmd.append("--no-context")

    steps = [
        ("[1/3] Ingest Markdown -> PostgreSQL chunks", ingest_cmd),
        ("[2/3] Build BM25 (PostgreSQL) & sync Vectors (Qdrant)", index_cmd),
        ("[3/3] Kiểm tra trạng thái đồng bộ", ["stats"]),
    ]

    for label, cmd in steps:
        print(f"\n=== {label} ===")
        code = run_rag_cli(cmd, storage=args.storage, direct=args.direct)
        if code != 0:
            print(f"Dừng lại vì lỗi ở bước: {label}", file=sys.stderr)
            return code

    print("\nHoàn tất đồng bộ dữ liệu RAG.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
