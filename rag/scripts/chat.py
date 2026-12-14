#!/usr/bin/env python3
"""Interactive terminal chat & smoke-test CLI for the Dockerized Museum RAG service.

Runs with Python standard library only (works on host macOS/Linux/Windows or inside the `rag` container):
    python3 rag/scripts/chat.py
    python3 rag/scripts/chat.py --sources
    python3 rag/scripts/chat.py --q "Người xưa tại Bàu Dũ kiếm thức ăn bằng cách nào?" --sources
    python3 rag/scripts/chat.py --demo
"""
import argparse
from dataclasses import dataclass
import json
import os
import sys
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import ProxyHandler, Request, build_opener

try:
    import readline  # noqa: F401 - enables line editing & history in interactive terminal
except ImportError:
    pass

DEFAULT_RAG_URL = os.environ.get("RAG_URL", "http://localhost:8003").rstrip("/")

DEMO_CASES: list[dict[str, Any]] = [
    {
        "label": "In-domain (Khảo cổ Bàu Dũ)",
        "question": "Người xưa tại Bàu Dũ kiếm thức ăn bằng cách nào?",
        "expect_answered": True,
        "expect_topic": "TOPIC005",
    },
    {
        "label": "In-domain (Súng thần công trưng bày)",
        "question": "Khẩu súng thần công trưng bày tại Bảo tàng Đà Nẵng có đặc điểm gì?",
        "expect_answered": True,
        "expect_topic": "TOPIC013",
    },
    {
        "label": "Out-of-domain (Từ chối ngoài bảo tàng)",
        "question": "Thời tiết ở Tokyo hôm nay bao nhiêu độ?",
        "expect_answered": False,
        "expect_topic": None,
    },
]


@dataclass
class ChatSessionState:
    base_url: str = DEFAULT_RAG_URL
    mode: str = "hybrid"
    top_k: int = 3
    rerank: bool = True
    topic_id: str | None = None
    group_id: str | None = None
    model: str | None = None
    show_sources: bool = False
    timeout: float = 120.0


class RAGHttpClient:
    """Pure-stdlib HTTP client for rag/src/server.py (bypasses HTTP proxy for loopback hosts)."""

    def __init__(self, base_url: str = DEFAULT_RAG_URL, timeout: float = 120.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = float(timeout)
        host = (urlparse(self.base_url).hostname or "").lower()
        self._opener = build_opener(ProxyHandler({})) if host in {"localhost", "127.0.0.1", "::1"} else build_opener()

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers = {"Accept": "application/json"}
        data: bytes | None = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"

        req = Request(url, data=data, headers=headers, method=method)
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            detail = ""
            try:
                body = json.loads(exc.read().decode("utf-8"))
                detail = body.get("detail") or str(body)
            except Exception:
                detail = exc.reason
            raise RuntimeError(f"HTTP {exc.code}: {detail}") from None
        except (URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(
                f"Không kết nối được dịch vụ RAG tại {self.base_url} ({exc}). "
                "Hãy đảm bảo Docker stack đang chạy: `docker compose up -d`."
            ) from None

    def health_ready(self) -> dict[str, Any]:
        return self._request("GET", "/health/ready")

    def stats(self) -> dict[str, Any]:
        return self._request("GET", "/stats")

    def query(
        self,
        query_text: str,
        *,
        mode: str = "hybrid",
        top_k: int = 3,
        rerank: bool = True,
        topic_id: str | None = None,
        group_id: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "query": query_text,
            "mode": mode,
            "top_k": top_k,
            "rerank": rerank,
        }
        if topic_id:
            payload["topic_id"] = topic_id
        if group_id:
            payload["group_id"] = group_id
        return self._request("POST", "/query", payload)

    def ask(
        self,
        question: str,
        *,
        mode: str = "hybrid",
        top_k: int = 3,
        rerank: bool = True,
        topic_id: str | None = None,
        group_id: str | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "question": question,
            "mode": mode,
            "top_k": top_k,
            "rerank": rerank,
        }
        if topic_id:
            payload["topic_id"] = topic_id
        if group_id:
            payload["group_id"] = group_id
        if model:
            payload["model"] = model
        return self._request("POST", "/ask", payload)


def _format_status_line(state: ChatSessionState) -> str:
    parts = [
        f"mode={state.mode}",
        f"rerank={'on' if state.rerank else 'off'}",
        f"top_k={state.top_k}",
        f"sources={'on' if state.show_sources else 'off'}",
    ]
    if state.topic_id:
        parts.append(f"topic={state.topic_id}")
    if state.group_id:
        parts.append(f"group={state.group_id}")
    if state.model:
        parts.append(f"model={state.model}")
    return " | ".join(parts)


def print_help(out=None) -> None:
    out = out or sys.stdout
    print(
        "\nCác lệnh nhanh trong phiên chat:\n"
        "  /help                       Xem danh sách lệnh\n"
        "  /sources                    Bật/tắt hiển thị đoạn nguồn & điểm số\n"
        "  /mode <hybrid|bm25|dense>   Đổi chế độ truy xuất\n"
        "  /rerank <on|off>            Bật/tắt Cross-Encoder Rerank\n"
        "  /top <1..10>                Đổi số chunk đưa vào Gemini (top_k)\n"
        "  /topic <TOPIC_ID|off>       Lọc theo 1 chủ đề (vd: /topic TOPIC013)\n"
        "  /group <GROUP_ID|off>       Lọc theo 1 nhóm (vd: /group GROUP03)\n"
        "  /model <tên_model|default>  Đổi model Gemini (vd: gemini-3.5-flash-lite)\n"
        "  /search <câu truy vấn>      Chỉ test retrieval (POST /query, không gọi Gemini)\n"
        "  /stats                      Xem trạng thái PostgreSQL / Qdrant / Gemini\n"
        "  /demo                       Chạy 3 câu test mẫu (trong + ngoài bảo tàng)\n"
        "  /exit hoặc /quit            Thoát\n",
        file=out,
    )


def print_stats(client: RAGHttpClient, out=None) -> None:
    out = out or sys.stdout
    ready = client.health_ready()
    stats = client.stats()
    pg = stats.get("postgres", {})
    qd = stats.get("qdrant", {})
    gm = stats.get("gemini", {})
    print(
        f"Trạng thái: {ready.get('status')} | PostgreSQL: {pg.get('chunks', '?')} chunks / "
        f"{pg.get('topics', '?')} topics (BM25 {pg.get('bm25_postings', '?')} postings) | "
        f"Qdrant: {qd.get('points_count', '?')} vectors ({qd.get('status', '?')}) | "
        f"Gemini: {gm.get('model', ready.get('gemini_model', '?'))} ({ready.get('gemini', '?')})",
        file=out,
    )


def print_ask_response(data: dict[str, Any], elapsed_s: float, show_sources: bool, out=None) -> None:
    out = out or sys.stdout
    print(f"\nTrợ lý > {data.get('answer', '')}", file=out)
    usage = data.get("usage") or {}
    tok_info = f" | tokens={usage.get('total_tokens')}" if usage.get("total_tokens") else ""
    print(
        f"  [answered={data.get('answered')} | model={data.get('model')} | "
        f"mode={data.get('retrieval_mode')} | time={elapsed_s:.2f}s{tok_info}]",
        file=out,
    )
    sources = data.get("sources") or []
    if show_sources and sources:
        print("  Nguồn liên quan:", file=out)
        for idx, src in enumerate(sources, 1):
            rerank_part = f" rerank={src['rerank']:.4f}" if src.get("rerank") is not None else ""
            print(
                f"    {idx}. {src['chunk_id']} ({src['topic_id']}) "
                f"score={src['score']:.4f}{rerank_part} cos={src['cosine']:.4f} bm25={src['bm25']:.2f} | "
                f"{src['breadcrumb']}",
                file=out,
            )


def print_search_response(data: dict[str, Any], elapsed_s: float, out=None) -> None:
    out = out or sys.stdout
    results = data.get("results") or []
    print(
        f"\n[Retrieval mode={data.get('mode')} | count={len(results)} | time={elapsed_s:.2f}s]",
        file=out,
    )
    if not results:
        print("  Không tìm thấy đoạn phù hợp.", file=out)
        return
    for idx, row in enumerate(results, 1):
        preview = str(row.get("text", "")).replace("\n", " ")
        if len(preview) > 220:
            preview = preview[:220] + "..."
        print(
            f"  {idx}. {row['chunk_id']} ({row['topic_id']}) "
            f"score={row['score']:.4f} (cos={row['cosine']:.4f}, bm25={row['bm25']:.2f})",
            file=out,
        )
        print(f"     {row['breadcrumb']}", file=out)
        print(f"     {preview}", file=out)


def run_demo(client: RAGHttpClient, state: ChatSessionState, out=None) -> int:
    out = out or sys.stdout
    print(f"\n=== Chạy smoke test RAG ({len(DEMO_CASES)} câu mẫu | {_format_status_line(state)}) ===", file=out)
    passed = 0
    for idx, case in enumerate(DEMO_CASES, 1):
        print(f"\n[{idx}/{len(DEMO_CASES)}] {case['label']}", file=out)
        print(f"Bạn > {case['question']}", file=out)
        t0 = time.perf_counter()
        data = client.ask(
            case["question"],
            mode=state.mode,
            top_k=state.top_k,
            rerank=state.rerank,
            model=state.model,
        )
        elapsed = time.perf_counter() - t0
        print_ask_response(data, elapsed, show_sources=True, out=out)

        ok_answered = bool(data.get("answered")) is case["expect_answered"]
        expected_topic = case["expect_topic"]
        if expected_topic:
            got_topics = [s.get("topic_id") for s in (data.get("sources") or [])]
            ok_topic = expected_topic in got_topics
        else:
            ok_topic = not (data.get("sources") or [])

        ok = ok_answered and ok_topic
        if ok:
            passed += 1
        status_label = "PASS" if ok else "FAIL"
        print(f"  => Kết quả kiểm tra: {status_label}", file=out)

    print(f"\n=== Tổng kết demo: {passed}/{len(DEMO_CASES)} PASS ===", file=out)
    return 0 if passed == len(DEMO_CASES) else 1


def handle_slash_command(line: str, client: RAGHttpClient, state: ChatSessionState, out=None) -> bool:
    """Handle interactive slash commands. Returns False when the user requests to exit."""
    out = out or sys.stdout
    parts = line.strip().split(maxsplit=1)
    cmd = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if cmd in {"/exit", "/quit", "/q"}:
        print("Tạm biệt!", file=out)
        return False
    if cmd == "/help":
        print_help(out=out)
        return True
    if cmd == "/sources":
        if arg.lower() in {"on", "1", "true"}:
            state.show_sources = True
        elif arg.lower() in {"off", "0", "false"}:
            state.show_sources = False
        else:
            state.show_sources = not state.show_sources
        print(f"Hiển thị nguồn: {'BẬT' if state.show_sources else 'TẮT'} ({_format_status_line(state)})", file=out)
        return True
    if cmd == "/mode":
        if arg.lower() not in {"hybrid", "bm25", "dense"}:
            print("Chọn chế độ hợp lệ: /mode hybrid | /mode bm25 | /mode dense", file=out)
            return True
        state.mode = arg.lower()
        print(f"Đã đổi cấu hình: {_format_status_line(state)}", file=out)
        return True
    if cmd == "/rerank":
        if arg.lower() in {"on", "1", "true"}:
            state.rerank = True
        elif arg.lower() in {"off", "0", "false"}:
            state.rerank = False
        else:
            print("Dùng: /rerank on hoặc /rerank off", file=out)
            return True
        print(f"Đã đổi cấu hình: {_format_status_line(state)}", file=out)
        return True
    if cmd == "/top":
        try:
            val = int(arg)
            if not 1 <= val <= 10:
                raise ValueError
            state.top_k = val
            print(f"Đã đổi cấu hình: {_format_status_line(state)}", file=out)
        except ValueError:
            print("Dùng: /top <số từ 1 đến 10>", file=out)
        return True
    if cmd == "/topic":
        state.topic_id = None if (not arg or arg.lower() in {"off", "none", "all"}) else arg.upper()
        print(f"Đã đổi cấu hình: {_format_status_line(state)}", file=out)
        return True
    if cmd == "/group":
        state.group_id = None if (not arg or arg.lower() in {"off", "none", "all"}) else arg.upper()
        print(f"Đã đổi cấu hình: {_format_status_line(state)}", file=out)
        return True
    if cmd == "/model":
        state.model = None if (not arg or arg.lower() in {"default", "off", "none"}) else arg
        print(f"Đã đổi cấu hình: {_format_status_line(state)}", file=out)
        return True
    if cmd == "/stats":
        print_stats(client, out=out)
        return True
    if cmd == "/search":
        if len(arg) < 2:
            print("Dùng: /search <câu truy vấn ít nhất 2 ký tự>", file=out)
            return True
        t0 = time.perf_counter()
        data = client.query(
            arg,
            mode=state.mode,
            top_k=state.top_k,
            rerank=state.rerank,
            topic_id=state.topic_id,
            group_id=state.group_id,
        )
        print_search_response(data, time.perf_counter() - t0, out=out)
        return True
    if cmd == "/demo":
        run_demo(client, state, out=out)
        return True

    print(f"Không nhận diện được lệnh '{cmd}'. Gõ /help để xem hướng dẫn.", file=out)
    return True


def run_interactive(client: RAGHttpClient, state: ChatSessionState, out=None) -> int:
    out = out or sys.stdout
    print("=" * 72, file=out)
    print("  TRỢ LÝ BẢO TÀNG ĐÀ NẴNG — TERMINAL CHAT & RAG TEST", file=out)
    print("=" * 72, file=out)
    try:
        print_stats(client, out=out)
    except RuntimeError as exc:
        print(f"Lỗi khởi tạo: {exc}", file=out)
        return 1

    print(f"Cấu hình: {_format_status_line(state)}", file=out)
    print("Nhập câu hỏi để chat, gõ /help để xem lệnh test RAG, hoặc /exit để thoát.\n", file=out)

    while True:
        try:
            raw = input("Bạn > ")
        except (EOFError, KeyboardInterrupt):
            print("\nTạm biệt!", file=out)
            return 0

        text = raw.strip()
        if not text:
            continue
        if text.startswith("/"):
            try:
                should_continue = handle_slash_command(text, client, state, out=out)
                if not should_continue:
                    return 0
            except RuntimeError as exc:
                print(f"Lỗi: {exc}", file=out)
            continue

        try:
            t0 = time.perf_counter()
            data = client.ask(
                text,
                mode=state.mode,
                top_k=state.top_k,
                rerank=state.rerank,
                topic_id=state.topic_id,
                group_id=state.group_id,
                model=state.model,
            )
            print_ask_response(data, time.perf_counter() - t0, show_sources=state.show_sources, out=out)
        except RuntimeError as exc:
            print(f"\nLỗi: {exc}", file=out)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Chat thử & test trực tiếp hệ thống RAG Bảo tàng Đà Nẵng (HTTP :8003)."
    )
    parser.add_argument("--url", default=DEFAULT_RAG_URL, help=f"URL dịch vụ RAG (mặc định {DEFAULT_RAG_URL})")
    parser.add_argument("--q", help="Hỏi nhanh 1 câu rồi thoát (không vào vòng lặp tương tác)")
    parser.add_argument("--demo", action="store_true", help="Chạy 3 câu smoke test mẫu (trong + ngoài bảo tàng)")
    parser.add_argument("--mode", choices=["hybrid", "bm25", "dense"], default="hybrid")
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--no-rerank", action="store_true", help="Tắt bước rerank của DUT AI")
    parser.add_argument("--topic", help="Lọc theo topic_id (vd: TOPIC013)")
    parser.add_argument("--group", help="Lọc theo group_id (vd: GROUP03)")
    parser.add_argument("--model", help="Ghi đè model Gemini (vd: gemini-3.5-flash-lite)")
    parser.add_argument("--sources", action="store_true", help="Hiển thị nguồn chunks & điểm retrieval")
    parser.add_argument("--timeout", type=float, default=120.0, help="HTTP timeout (giây, mặc định 120)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    state = ChatSessionState(
        base_url=args.url.rstrip("/"),
        mode=args.mode,
        top_k=args.top_k,
        rerank=not args.no_rerank,
        topic_id=args.topic.upper() if args.topic else None,
        group_id=args.group.upper() if args.group else None,
        model=args.model.strip() if args.model else None,
        show_sources=args.sources,
        timeout=args.timeout,
    )
    client = RAGHttpClient(base_url=state.base_url, timeout=state.timeout)

    try:
        if args.demo:
            return run_demo(client, state)
        if args.q:
            t0 = time.perf_counter()
            data = client.ask(
                args.q.strip(),
                mode=state.mode,
                top_k=state.top_k,
                rerank=state.rerank,
                topic_id=state.topic_id,
                group_id=state.group_id,
                model=state.model,
            )
            print_ask_response(data, time.perf_counter() - t0, show_sources=state.show_sources)
            return 0
        return run_interactive(client, state)
    except RuntimeError as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
