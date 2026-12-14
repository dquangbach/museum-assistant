"""HTTP client bridging FastAPI backend (`api`) to the standalone Docker RAG service (`rag`)."""
import json
import socket
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

_INTERNAL_HOSTS = {"localhost", "127.0.0.1", "::1", "rag"}


class RAGClientError(RuntimeError):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def ask_rag(base_url: str, payload: dict[str, Any], timeout: float = 120.0) -> dict[str, Any]:
    """Call POST {base_url}/ask on the RAG service and return the parsed JSON payload."""
    clean_base = (base_url or "").strip().rstrip("/")
    parsed = urlparse(clean_base)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise RAGClientError(503, "Cấu hình RAG_SERVICE_URL không hợp lệ.")

    handlers: list[Any] = [_NoRedirect()]
    if parsed.hostname.lower() in _INTERNAL_HOSTS:
        handlers.append(ProxyHandler({}))
    opener = build_opener(*handlers)

    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = Request(
        f"{clean_base}/ask",
        data=encoded,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
            "User-Agent": "museum-assistant-backend/0.1",
        },
        method="POST",
    )

    try:
        with opener.open(req, timeout=float(timeout)) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        detail = ""
        try:
            body = json.loads(exc.read().decode("utf-8"))
            detail = str(body.get("detail") or "")
        except Exception:
            detail = ""
        if exc.code == 422:
            raise RAGClientError(422, detail or "Câu hỏi không hợp lệ.") from None
        if exc.code == 503:
            raise RAGClientError(503, detail or "Dịch vụ trợ lý AI chưa sẵn sàng.") from None
        raise RAGClientError(502, detail or f"Dịch vụ RAG trả lỗi HTTP {exc.code}.") from None
    except (TimeoutError, socket.timeout):
        raise RAGClientError(504, "Trợ lý AI phản hồi quá lâu, vui lòng thử lại.") from None
    except URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise RAGClientError(504, "Trợ lý AI phản hồi quá lâu, vui lòng thử lại.") from None
        raise RAGClientError(503, "Không kết nối được tới dịch vụ RAG nội bộ.") from None
    except ValueError:
        raise RAGClientError(502, "Dịch vụ RAG trả về JSON không hợp lệ.") from None

    if not isinstance(data, dict) or "answer" not in data or "answered" not in data:
        raise RAGClientError(502, "Phản hồi từ dịch vụ RAG thiếu trường dữ liệu bắt buộc.")
    return data
