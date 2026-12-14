"""DUT AI HTTP client (TEI /embed and /rerank) with retry backoff. Standard library only."""
import json
import math
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from rag.src.config import RAGConfig

MODEL = "BAAI/bge-m3"
DIMENSIONS = 1024
_TRANSIENT_HTTP_CODES = {429, 502, 503, 504}


def normalize(vector: list[float]) -> list[float]:
    if (
        not isinstance(vector, list)
        or len(vector) != DIMENSIONS
        or not all(type(v) in (int, float) and math.isfinite(v) for v in vector)
    ):
        raise ValueError(f"Vector phải có {DIMENSIONS} giá trị hữu hạn.")
    norm = math.hypot(*vector)
    if not math.isfinite(norm) or norm == 0:
        raise ValueError("Độ dài vector không hợp lệ.")
    return [v / norm for v in vector]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Never forward credentials on redirect.


class DUTClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://textembedding.dutai.io.vn",
        timeout: int = 120,
        max_retries: int = 3,
    ):
        parsed = urlparse(base_url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("DUT_AI_BASE_URL phải là HTTPS URL hợp lệ.")
        if not api_key:
            raise ValueError("Thiếu DUT_AI_API_KEY.")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        if self.base_url.endswith("/v1"):
            self.base_url = self.base_url[:-3]
        self.timeout = timeout
        self.max_retries = max(1, int(max_retries))

    @classmethod
    def from_config(cls, config: RAGConfig, timeout: int = 120, max_retries: int = 3) -> "DUTClient":
        return cls(
            api_key=config.dut_ai_api_key,
            base_url=config.dut_ai_base_url,
            timeout=timeout,
            max_retries=max_retries,
        )

    def _post(self, endpoint: str, payload: dict) -> list:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "museum-assistant-rag/0.2",
        }
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            req = Request(self.base_url + endpoint, data=encoded, headers=headers, method="POST")
            try:
                with build_opener(_NoRedirect()).open(req, timeout=self.timeout) as resp:
                    return json.load(resp)
            except HTTPError as error:
                if error.code in _TRANSIENT_HTTP_CODES and attempt + 1 < self.max_retries:
                    last_error = error
                    time.sleep(float(2**attempt))
                    continue
                if error.code == 404:
                    raise RuntimeError(
                        f"DUT AI HTTP 404 tại {endpoint}; kiểm tra DUT_AI_BASE_URL."
                    ) from None
                raise RuntimeError(
                    f"DUT AI HTTP {error.code}; kiểm tra API key hoặc trạng thái dịch vụ."
                ) from None
            except (URLError, TimeoutError, OSError) as error:
                if attempt + 1 < self.max_retries:
                    last_error = error
                    time.sleep(float(2**attempt))
                    continue
                raise RuntimeError("Không kết nối được DUT AI hoặc hết thời gian chờ.") from None
            except ValueError:
                raise ValueError("DUT AI trả JSON không hợp lệ.") from None

        if isinstance(last_error, HTTPError):
            raise RuntimeError(
                f"DUT AI HTTP {last_error.code}; kiểm tra API key hoặc trạng thái dịch vụ."
            ) from None
        raise RuntimeError("Không kết nối được DUT AI hoặc hết thời gian chờ.") from None

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if any(not isinstance(t, str) or not t.strip() for t in texts):
            raise ValueError("Nội dung embedding không được trống.")
        data = self._post("/embed", {"inputs": texts, "normalize": True, "truncate": False})
        if not isinstance(data, list) or len(data) != len(texts):
            raise ValueError("Số vector trả về không khớp.")
        return [normalize(v) for v in data]

    def rerank(self, question: str, texts: list[str]) -> list[dict]:
        if not texts:
            return []
        data = self._post(
            "/rerank",
            {"query": question, "texts": texts, "return_text": False, "truncate": False},
        )
        if not isinstance(data, list):
            raise ValueError("Reranking phải trả danh sách.")
        seen: set[int] = set()
        for row in data:
            if not isinstance(row, dict):
                raise ValueError("Kết quả reranking không hợp lệ.")
            idx, score = row.get("index"), row.get("score")
            if (
                type(idx) is not int
                or not 0 <= idx < len(texts)
                or idx in seen
                or type(score) not in (int, float)
                or not math.isfinite(score)
            ):
                raise ValueError("Index/score reranking không hợp lệ.")
            seen.add(idx)
        if len(seen) != len(texts):
            raise ValueError("Reranking không trả đủ ứng viên.")
        return sorted(data, key=lambda r: (-r["score"], r["index"]))
