from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: str = Field(min_length=2, max_length=2000)
    topic_id: str | None = Field(default=None, max_length=64)
    group_id: str | None = Field(default=None, max_length=64)
    top_k: int | None = Field(default=None, ge=1, le=10)
    mode: Literal["hybrid", "bm25", "dense"] | None = None


class ChatSourceOut(BaseModel):
    chunk_id: str
    topic_id: str
    title: str
    section_title: str = ""
    breadcrumb: str = ""
    score: float = 0.0
    image_urls: list[str] = Field(default_factory=list)
    image_names: list[str] = Field(default_factory=list)


class ChatResponse(BaseModel):
    answer: str
    answered: bool
    model: str = ""
    sources: list[ChatSourceOut] = Field(default_factory=list)
