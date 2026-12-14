from collections import defaultdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_session
from app.models.catalog import Asset, Topic, TopicAsset
from app.schemas.chat import ChatRequest, ChatResponse, ChatSourceOut
from app.services.rag_client import RAGClientError, ask_rag

router = APIRouter()
DB = Annotated[Session, Depends(get_session)]
MAX_IMAGES_PER_TOPIC = 4


def _enrich_sources(db: Session, rag_sources: list[dict[str, Any]]) -> list[ChatSourceOut]:
    """Deduplicate RAG hits by topic_id (keeping best chunk) and attach real PostgreSQL topic/photos."""
    deduped: list[dict[str, Any]] = []
    seen_topics: set[str] = set()
    for src in rag_sources:
        if not isinstance(src, dict):
            continue
        topic_id = str(src.get("topic_id") or "").strip()
        if not topic_id or topic_id in seen_topics:
            continue
        seen_topics.add(topic_id)
        deduped.append(src)

    if not deduped:
        return []

    topic_ids = [str(s["topic_id"]) for s in deduped]
    topics_by_id = {
        topic.id: topic
        for topic in db.scalars(select(Topic).where(Topic.id.in_(topic_ids))).all()
    }

    asset_rows = db.execute(
        select(TopicAsset.topic_id, Asset)
        .join(Asset, Asset.id == TopicAsset.asset_id)
        .where(TopicAsset.topic_id.in_(topic_ids))
        .order_by(TopicAsset.topic_id, TopicAsset.sort_order, Asset.id)
    ).all()

    assets_by_topic: dict[str, list[Asset]] = defaultdict(list)
    for topic_id, asset in asset_rows:
        if len(assets_by_topic[topic_id]) < MAX_IMAGES_PER_TOPIC:
            assets_by_topic[topic_id].append(asset)

    out: list[ChatSourceOut] = []
    for src in deduped:
        topic_id = str(src["topic_id"])
        topic = topics_by_id.get(topic_id)
        topic_assets = assets_by_topic.get(topic_id, [])
        title = (
            topic.title
            if topic is not None
            else str(src.get("topic_title") or src.get("title") or topic_id)
        )
        out.append(
            ChatSourceOut(
                chunk_id=str(src.get("chunk_id") or topic_id),
                topic_id=topic_id,
                title=title,
                section_title=str(src.get("section_title") or ""),
                breadcrumb=str(src.get("breadcrumb") or ""),
                score=float(src.get("score") or 0.0),
                image_urls=[f"/api/v1/assets/{asset.id}/file" for asset in topic_assets],
                image_names=[asset.original_filename for asset in topic_assets],
            )
        )
    return out


@router.post("/chat", response_model=ChatResponse, tags=["Chat"])
def chat_with_museum(payload: ChatRequest, request: Request, db: DB) -> ChatResponse:
    if payload.topic_id and db.get(Topic, payload.topic_id) is None:
        raise HTTPException(404, "Topic not found")

    rag_payload: dict[str, Any] = {"question": payload.question}
    if payload.topic_id:
        rag_payload["topic_id"] = payload.topic_id
    if payload.group_id:
        rag_payload["group_id"] = payload.group_id
    if payload.top_k is not None:
        rag_payload["top_k"] = payload.top_k
    if payload.mode is not None:
        rag_payload["mode"] = payload.mode

    settings = request.app.state.settings
    rag_asker = getattr(request.app.state, "rag_asker", ask_rag)

    try:
        raw = rag_asker(settings.rag_service_url, rag_payload, timeout=settings.rag_timeout_seconds)
    except RAGClientError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None

    answered = bool(raw.get("answered", False))
    answer = str(raw.get("answer") or "").strip()
    model = str(raw.get("model") or "")
    sources = _enrich_sources(db, raw.get("sources") or []) if answered else []

    return ChatResponse(answer=answer, answered=answered, model=model, sources=sources)
