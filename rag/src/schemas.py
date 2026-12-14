"""Typed data models for Markdown ingestion, indexing, and retrieval."""
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class MarkdownSection:
    topic_id: str
    group_id: str
    group_title: str
    topic_title: str
    catalog_number: int | None
    source_file: str
    section_index: int
    h2_title: str
    h3_title: str | None
    section_title: str
    breadcrumb: str
    language: str
    text: str


@dataclass(frozen=True)
class RawTopicDocument:
    topic_id: str
    group_id: str
    group_title: str
    topic_title: str
    catalog_number: int | None
    source_file: str
    summary: str
    sections: list[MarkdownSection] = field(default_factory=list)


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    topic_id: str
    group_id: str
    group_title: str
    topic_title: str
    catalog_number: int | None
    source_file: str
    section_index: int
    chunk_index: int
    h2_title: str
    h3_title: str | None
    section_title: str
    breadcrumb: str
    language: str
    token_count: int
    content_sha256: str
    text: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Chunk":
        return cls(**{k: data[k] for k in cls.__dataclass_fields__})


@dataclass(frozen=True)
class SearchHit:
    chunk: dict[str, Any]
    score: float
    bm25: float = 0.0
    cosine: float = 0.0
    rerank: float | None = None
    mode: str = "hybrid"


@dataclass(frozen=True)
class LLMResponse:
    text: str
    model: str
    usage: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class AskResult:
    question: str
    answer: str
    answered: bool
    model: str
    prompt_version: str
    retrieval_mode: str
    sources: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
