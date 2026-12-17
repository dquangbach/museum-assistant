"""Gemini text generation client built on the official google-genai Interactions API."""
import time
from typing import Any

from rag.src.config import RAGConfig
from rag.src.schemas import LLMResponse

DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"
DEFAULT_THINKING_LEVEL = "low"
DEFAULT_MAX_OUTPUT_TOKENS = 2048
_VALID_THINKING_LEVELS = {"", "minimal", "low", "medium", "high", "xhigh"}
_TRANSIENT_STATUS_CODES = {429, 500, 502, 503, 504}


def _extract_status_code(error: Exception) -> int | None:
    for attr in ("status_code", "code"):
        val = getattr(error, attr, None)
        if isinstance(val, int):
            return val
    resp = getattr(error, "response", None)
    if resp is not None:
        val = getattr(resp, "status_code", None)
        if isinstance(val, int):
            return val
    return None


def _is_transient_error(error: Exception) -> bool:
    code = _extract_status_code(error)
    if code in _TRANSIENT_STATUS_CODES:
        return True
    if isinstance(error, (TimeoutError, ConnectionError, OSError)):
        return True
    name = type(error).__name__.lower()
    return any(token in name for token in ("timeout", "connect", "ratelimit", "unavailable"))


def _extract_output_text(interaction: Any) -> str:
    text = getattr(interaction, "output_text", None)
    if isinstance(text, str) and text.strip():
        return text.strip()
    steps = getattr(interaction, "steps", None) or []
    parts: list[str] = []
    for step in steps:
        step_type = getattr(step, "type", None) if not isinstance(step, dict) else step.get("type")
        if step_type != "model_output":
            continue
        content = getattr(step, "content", None) if not isinstance(step, dict) else step.get("content")
        for item in content or []:
            item_type = getattr(item, "type", None) if not isinstance(item, dict) else item.get("type")
            item_text = getattr(item, "text", None) if not isinstance(item, dict) else item.get("text")
            if item_type == "text" and isinstance(item_text, str) and item_text:
                parts.append(item_text)
    return "".join(parts).strip()


def _extract_usage(interaction: Any) -> dict[str, int]:
    usage = getattr(interaction, "usage", None)
    if usage is None:
        return {}
    mapping = {
        "input_tokens": "total_input_tokens",
        "output_tokens": "total_output_tokens",
        "thought_tokens": "total_thought_tokens",
        "total_tokens": "total_tokens",
    }
    out: dict[str, int] = {}
    for out_key, src_key in mapping.items():
        val = usage.get(src_key) if isinstance(usage, dict) else getattr(usage, src_key, None)
        if isinstance(val, int):
            out[out_key] = val
    return out


class GeminiClient:
    """Stateless wrapper over google.genai.Client.interactions.create (Interactions API v1)."""

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_GEMINI_MODEL,
        thinking_level: str = DEFAULT_THINKING_LEVEL,
        max_output_tokens: int | None = DEFAULT_MAX_OUTPUT_TOKENS,
        timeout: float = 30.0,
        max_retries: int = 2,
        sdk_client: Any = None,
    ):
        if sdk_client is None and not (api_key or "").strip():
            raise ValueError("Thiếu GEMINI_API_KEY.")
        clean_model = (model or DEFAULT_GEMINI_MODEL).strip()
        clean_level = (thinking_level or "").strip().lower()
        if clean_level not in _VALID_THINKING_LEVELS:
            raise ValueError(
                f"GEMINI_THINKING_LEVEL không hợp lệ: '{thinking_level}'. "
                "Chọn một trong: minimal, low, medium, high, xhigh hoặc để trống."
            )
        if clean_level == "minimal" and clean_model.startswith("gemini-4-"):
            raise ValueError("Model Gemini 4 không hỗ trợ thinking_level='minimal'; hãy dùng 'low' trở lên.")
        if max_output_tokens is not None and max_output_tokens < 64:
            raise ValueError("GEMINI_MAX_OUTPUT_TOKENS phải >= 64.")

        self.api_key = (api_key or "").strip()
        self.model = clean_model
        self.thinking_level = clean_level
        self.max_output_tokens = max_output_tokens
        if float(timeout) <= 0:
            raise ValueError("GEMINI_TIMEOUT_SECONDS phải > 0.")
        self.timeout = float(timeout)
        self.max_retries = max(1, int(max_retries))
        self._sdk_client = sdk_client

    @classmethod
    def from_config(
        cls,
        config: RAGConfig,
        model: str | None = None,
        thinking_level: str | None = None,
        max_output_tokens: int | None = None,
        max_retries: int = 2,
    ) -> "GeminiClient":
        return cls(
            api_key=config.gemini_api_key,
            model=model or config.gemini_model,
            thinking_level=config.gemini_thinking_level if thinking_level is None else thinking_level,
            max_output_tokens=config.gemini_max_output_tokens if max_output_tokens is None else max_output_tokens,
            timeout=config.gemini_timeout_seconds,
            max_retries=max_retries,
        )

    def _get_sdk_client(self) -> Any:
        if self._sdk_client is not None:
            return self._sdk_client
        try:
            from google import genai
        except ImportError as exc:
            raise RuntimeError(
                "Chưa cài thư viện google-genai. Hãy chạy trong Docker hoặc cài `pip install -r rag/requirements.txt`."
            ) from exc
        # One HTTP attempt inside SDK; retries are owned only by this wrapper.
        self._sdk_client = genai.Client(
            api_key=self.api_key,
            http_options={"retry_options": {"attempts": 1}},
        )
        return self._sdk_client

    def _safe_error_message(self, error: Exception) -> str:
        code = _extract_status_code(error)
        if code is not None:
            return f"Gemini API lỗi HTTP {code}; kiểm tra GEMINI_API_KEY, quota hoặc tên model '{self.model}'."
        msg = str(error)
        if self.api_key and self.api_key in msg:
            msg = msg.replace(self.api_key, "***")
        return f"Không gọi được Gemini API ({type(error).__name__}): {msg[:240]}"

    def generate(
        self,
        prompt: str,
        system_instruction: str | None = None,
        model: str | None = None,
    ) -> LLMResponse:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Prompt gửi tới Gemini không được trống.")

        target_model = (model or self.model).strip()
        if self.thinking_level == "minimal" and target_model.startswith("gemini-4-"):
            raise ValueError("Model Gemini 4 không hỗ trợ thinking_level='minimal'; hãy dùng 'low' trở lên.")

        generation_config: dict[str, Any] = {}
        if self.thinking_level:
            generation_config["thinking_level"] = self.thinking_level
        if self.max_output_tokens is not None:
            generation_config["max_output_tokens"] = self.max_output_tokens

        kwargs: dict[str, Any] = {
            "model": target_model,
            "input": prompt,
            "store": False,
            "timeout": self.timeout,
        }
        if system_instruction:
            kwargs["system_instruction"] = system_instruction
        if generation_config:
            kwargs["generation_config"] = generation_config

        client = self._get_sdk_client()
        last_error: Exception | None = None
        deadline = time.monotonic() + self.timeout
        for attempt in range(self.max_retries):
            kwargs["timeout"] = max(0.001, deadline - time.monotonic())
            try:
                interaction = client.interactions.create(**kwargs)
                status = getattr(interaction, "status", None)
                if status == "failed":
                    raise RuntimeError(f"Gemini trả trạng thái 'failed' cho model '{target_model}'.")
                text = _extract_output_text(interaction)
                usage = _extract_usage(interaction)
                used_model = getattr(interaction, "model", None) or target_model
                return LLMResponse(text=text, model=str(used_model), usage=usage)
            except RuntimeError:
                raise
            except Exception as error:
                if _is_transient_error(error) and attempt + 1 < self.max_retries:
                    last_error = error
                    delay = float(2**attempt)
                    if time.monotonic() + delay < deadline:
                        time.sleep(delay)
                        continue
                raise RuntimeError(self._safe_error_message(error)) from None

        raise RuntimeError(self._safe_error_message(last_error or RuntimeError("Unknown error"))) from None
