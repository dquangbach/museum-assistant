#!/usr/bin/env python3
"""Quick retrieval test script (calls POST /query without invoking Gemini).

Usage:
    python3 rag/scripts/search.py --q "Người xưa tại Bàu Dũ kiếm thức ăn bằng cách nào?"
    python3 rag/scripts/search.py --q "sung than cong thanh dien hai" --mode bm25 --top-k 5
    python3 rag/scripts/search.py --q "Thành Điện Hải" --topic TOPIC013 --json
"""
import argparse
import json
from pathlib import Path
import sys
import time

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from rag.scripts.chat import DEFAULT_RAG_URL, RAGHttpClient, print_search_response


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Test nhanh retrieval (BM25 / Dense / Hybrid + Rerank) qua HTTP :8003.")
    parser.add_argument("--q", required=True, help="Câu truy vấn tìm kiếm")
    parser.add_argument("--mode", choices=["hybrid", "bm25", "dense"], default="hybrid")
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--no-rerank", action="store_true", help="Bỏ qua bước DUT AI /rerank")
    parser.add_argument("--topic", help="Lọc theo topic_id (vd: TOPIC013)")
    parser.add_argument("--group", help="Lọc theo group_id (vd: GROUP03)")
    parser.add_argument("--url", default=DEFAULT_RAG_URL, help=f"URL dịch vụ RAG (mặc định {DEFAULT_RAG_URL})")
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--json", action="store_true", help="In JSON kết quả gốc")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    client = RAGHttpClient(base_url=args.url, timeout=args.timeout)
    t0 = time.perf_counter()
    try:
        data = client.query(
            args.q.strip(),
            mode=args.mode,
            top_k=args.top_k,
            rerank=not args.no_rerank,
            topic_id=args.topic.upper() if args.topic else None,
            group_id=args.group.upper() if args.group else None,
        )
    except RuntimeError as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 1

    elapsed = time.perf_counter() - t0
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    print_search_response(data, elapsed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
