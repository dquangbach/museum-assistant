"""Configuration loader for standalone RAG (PostgreSQL + Qdrant + DUT AI + Gemini)."""
from dataclasses import dataclass
import os
from pathlib import Path
import shlex
from urllib.parse import quote_plus

REPO_ROOT = Path(__file__).resolve().parents[2]
RAG_ROOT = REPO_ROOT / "rag"

_ENV_KEYS = {
    "DATABASE_URL",
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_DB",
    "QDRANT_URL",
    "QDRANT_API_KEY",
    "RAG_QDRANT_COLLECTION",
    "RAG_STORAGE_BACKEND",
    "RAG_PORT",
    "DUT_AI_API_KEY",
    "DUT_AI_BASE_URL",
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "GEMINI_THINKING_LEVEL",
    "GEMINI_MAX_OUTPUT_TOKENS",
    "GEMINI_TIMEOUT_SECONDS",
    "RAG_CHUNK_SIZE_TOKENS",
    "RAG_CHUNK_OVERLAP_TOKENS",
    "RAG_EMBEDDING_INCLUDE_CONTEXT",
    "RAG_HYBRID_ALPHA",
    "RAG_MIN_RERANK_SCORE",
    "RAG_USE_RERANK",
    "RAG_RERANK_MAX_CHARS",
    "RAG_CANDIDATE_K",
    "RAG_TOP_K",
}


def load_env_values(env_file: Path | None = None) -> dict[str, str]:
    """Read RAG settings from .env files with process environment taking precedence."""
    values: dict[str, str] = {}
    candidates = [Path(env_file)] if env_file else [REPO_ROOT / ".env", RAG_ROOT / ".env", Path.cwd() / ".env"]
    seen: set[Path] = set()
    for path in candidates:
        resolved = path.resolve()
        if resolved in seen or not path.exists():
            continue
        seen.add(resolved)
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("export "):
                line = line[7:].strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, raw_val = line.split("=", 1)
            key = name.strip()
            if key not in _ENV_KEYS:
                continue
            parts = shlex.split(raw_val, comments=True)
            values[key] = " ".join(parts)
    for key in _ENV_KEYS:
        if key in os.environ and os.environ[key].strip():
            values[key] = os.environ[key].strip()
    return values


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def build_postgres_dsn(
    database_url: str,
    host: str,
    port: int,
    user: str,
    password: str,
    db: str,
) -> str:
    """Return a psycopg-compatible PostgreSQL DSN (stripping SQLAlchemy '+psycopg' driver prefix)."""
    if database_url.strip():
        dsn = database_url.strip()
        if dsn.startswith("postgresql+psycopg://"):
            return "postgresql://" + dsn[len("postgresql+psycopg://") :]
        return dsn
    u = quote_plus(user)
    p = quote_plus(password)
    return f"postgresql://{u}:{p}@{host}:{port}/{db}"


@dataclass(frozen=True)
class RAGConfig:
    raw_dir: Path = RAG_ROOT / "data" / "raw"
    index_dir: Path = RAG_ROOT / "data" / "index"
    eval_dir: Path = RAG_ROOT / "data" / "eval"
    storage_backend: str = "postgres_qdrant"
    database_url: str = ""
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "museum"
    postgres_password: str = "museum_dev"
    postgres_db: str = "museum"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""
    qdrant_collection: str = "museum_chunks"
    rag_port: int = 8003
    chunk_size_tokens: int = 500
    chunk_overlap_tokens: int = 80
    include_context: bool = True
    hybrid_alpha: float = 0.7
    min_rerank_score: float = 0.05
    use_rerank: bool = True
    rerank_max_chars: int = 1200
    candidate_k: int = 5
    top_k: int = 3
    dut_ai_api_key: str = ""
    dut_ai_base_url: str = "https://textembedding.dutai.io.vn"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-4-hydrogen"
    gemini_thinking_level: str = "low"
    gemini_max_output_tokens: int = 2048
    gemini_timeout_seconds: float = 30.0

    @property
    def postgres_dsn(self) -> str:
        return build_postgres_dsn(
            self.database_url,
            self.postgres_host,
            self.postgres_port,
            self.postgres_user,
            self.postgres_password,
            self.postgres_db,
        )

    @property
    def chunks_path(self) -> Path:
        return self.index_dir / "chunks.json"

    @property
    def bm25_index_path(self) -> Path:
        return self.index_dir / "bm25_index.json"

    @property
    def embeddings_path(self) -> Path:
        return self.index_dir / "embeddings.json"

    @property
    def embeddings_cache_path(self) -> Path:
        return self.index_dir / "embeddings.cache.json"

    @classmethod
    def from_env(cls, env_file: Path | None = None, **overrides) -> "RAGConfig":
        env = load_env_values(env_file)
        kwargs = {
            "storage_backend": env.get("RAG_STORAGE_BACKEND", "postgres_qdrant").strip().lower(),
            "database_url": env.get("DATABASE_URL", ""),
            "postgres_host": env.get("POSTGRES_HOST", "localhost"),
            "postgres_port": int(env.get("POSTGRES_PORT", "5432")),
            "postgres_user": env.get("POSTGRES_USER", "museum"),
            "postgres_password": env.get("POSTGRES_PASSWORD", "museum_dev"),
            "postgres_db": env.get("POSTGRES_DB", "museum"),
            "qdrant_url": env.get("QDRANT_URL", "http://localhost:6333").rstrip("/"),
            "qdrant_api_key": env.get("QDRANT_API_KEY", ""),
            "qdrant_collection": env.get("RAG_QDRANT_COLLECTION", "museum_chunks"),
            "rag_port": int(env.get("RAG_PORT", "8003")),
            "chunk_size_tokens": int(env.get("RAG_CHUNK_SIZE_TOKENS", "500")),
            "chunk_overlap_tokens": int(env.get("RAG_CHUNK_OVERLAP_TOKENS", "80")),
            "include_context": _parse_bool(env.get("RAG_EMBEDDING_INCLUDE_CONTEXT"), True),
            "hybrid_alpha": float(env.get("RAG_HYBRID_ALPHA", "0.7")),
            "min_rerank_score": float(env.get("RAG_MIN_RERANK_SCORE", "0.05")),
            "use_rerank": _parse_bool(env.get("RAG_USE_RERANK"), True),
            "rerank_max_chars": int(env.get("RAG_RERANK_MAX_CHARS", "1200")),
            "candidate_k": int(env.get("RAG_CANDIDATE_K", "5")),
            "top_k": int(env.get("RAG_TOP_K", "3")),
            "dut_ai_api_key": env.get("DUT_AI_API_KEY", ""),
            "dut_ai_base_url": env.get("DUT_AI_BASE_URL", "https://textembedding.dutai.io.vn"),
            "gemini_api_key": env.get("GEMINI_API_KEY", ""),
            "gemini_model": env.get("GEMINI_MODEL", "gemini-4-hydrogen").strip() or "gemini-4-hydrogen",
            "gemini_thinking_level": env.get("GEMINI_THINKING_LEVEL", "low").strip().lower(),
            "gemini_max_output_tokens": int(env.get("GEMINI_MAX_OUTPUT_TOKENS", "2048")),
            "gemini_timeout_seconds": float(env.get("GEMINI_TIMEOUT_SECONDS", "30")),
        }
        kwargs.update({k: v for k, v in overrides.items() if v is not None})
        return cls(**kwargs)
