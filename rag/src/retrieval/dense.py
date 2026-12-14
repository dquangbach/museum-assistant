"""Contextual dense embedding builder & cosine index (BAAI/bge-m3 via DUT AI)."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any

from rag.src.clients.dut_ai import DIMENSIONS, MODEL, normalize

EMBEDDED_FIELD_CONTEXTUAL = "contextual_v1"
EMBEDDED_FIELD_TEXT = "text.strip()"
SUPPORTED_EMBEDDED_FIELDS = {EMBEDDED_FIELD_CONTEXTUAL, EMBEDDED_FIELD_TEXT}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_embedding_text(chunk: dict[str, Any], include_context: bool = True) -> str:
    """Format chunk text with Markdown breadcrumb context before embedding."""
    body = chunk["text"].strip()
    if not include_context:
        return body
    lines: list[str] = []
    breadcrumb = (chunk.get("breadcrumb") or "").strip()
    if breadcrumb:
        lines.append(f"Đường dẫn: {breadcrumb}")
    topic_title = (chunk.get("topic_title") or "").strip()
    topic_id = (chunk.get("topic_id") or "").strip()
    if topic_title and topic_id:
        lines.append(f"Chủ đề: {topic_title} ({topic_id})")
    elif topic_title:
        lines.append(f"Chủ đề: {topic_title}")
    elif topic_id:
        lines.append(f"Chủ đề: {topic_id}")
    section_title = (chunk.get("section_title") or "").strip()
    if section_title:
        lines.append(f"Mục: {section_title}")
    lines.append(f"Nội dung: {body}")
    return "\n".join(lines)


def _validate_chunks(raw: bytes) -> list[dict[str, Any]]:
    rows = json.loads(raw)
    if not isinstance(rows, list) or not rows or any(not isinstance(r, dict) for r in rows):
        raise ValueError("File chunks.json phải là danh sách object không rỗng.")
    seen: set[str] = set()
    for row in rows:
        cid, text = row.get("chunk_id"), row.get("text")
        if not isinstance(cid, str) or not cid or cid in seen or not isinstance(text, str) or not text.strip():
            raise ValueError("Chunk thiếu mã/nội dung hoặc bị trùng chunk_id.")
        seen.add(cid)
    return rows


def build_embeddings_index(
    chunks_path: Path,
    output_path: Path,
    client: Any,
    batch_size: int = 8,
    force: bool = False,
    include_context: bool = True,
    chunk_size_tokens: int = 500,
    chunk_overlap_tokens: int = 80,
) -> int:
    """Build dense embeddings with incremental content-hash cache and atomic write."""
    chunks_path, output_path = Path(chunks_path), Path(output_path)
    if not 1 <= batch_size <= 32:
        raise ValueError("batch_size phải từ 1 đến 32.")
    if output_path.exists() and not force:
        raise ValueError("Chỉ mục embeddings đã tồn tại. Dùng --force để tạo lại.")

    raw = chunks_path.read_bytes()
    chunks = _validate_chunks(raw)
    embedded_field = EMBEDDED_FIELD_CONTEXTUAL if include_context else EMBEDDED_FIELD_TEXT

    cache_path = output_path.with_suffix(".cache.json")
    cache: dict[str, list[float]] = {}
    if cache_path.exists():
        saved = json.loads(cache_path.read_text(encoding="utf-8"))
        if saved.get("model") == MODEL and saved.get("embedded_field") == embedded_field:
            cache = saved.get("vectors", {})

    records: list[dict[str, Any]] = []
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        texts = [build_embedding_text(c, include_context=include_context) for c in batch]
        hashes = [sha256_bytes(t.encode("utf-8")) for t in texts]
        missing = list(dict.fromkeys(h for h in hashes if h not in cache))
        if missing:
            text_by_hash = dict(zip(hashes, texts))
            fresh = client.embed([text_by_hash[h] for h in missing])
            if len(fresh) != len(missing):
                raise ValueError("Số vector trả về không khớp batch.")
            cache.update(zip(missing, fresh))
            cache_tmp = cache_path.with_suffix(".tmp")
            cache_tmp.write_text(
                json.dumps(
                    {"model": MODEL, "embedded_field": embedded_field, "vectors": cache},
                    allow_nan=False,
                ),
                encoding="utf-8",
            )
            cache_tmp.replace(cache_path)
        vectors = [normalize(cache[h]) for h in hashes]
        print(f"Embedding: {min(start + batch_size, len(chunks))}/{len(chunks)}", flush=True)
        for chunk, text_hash, vector in zip(batch, hashes, vectors):
            records.append(
                {
                    "chunk_id": chunk["chunk_id"],
                    "text_sha256": text_hash,
                    "embedding": vector,
                }
            )

    if chunks_path.read_bytes() != raw:
        raise ValueError("File chunks.json đã thay đổi trong lúc tạo embedding.")

    index_payload = {
        "model": MODEL,
        "dimensions": DIMENSIONS,
        "normalized": True,
        "embedded_field": embedded_field,
        "include_context": include_context,
        "chunk_size_tokens": chunk_size_tokens,
        "chunk_overlap_tokens": chunk_overlap_tokens,
        "source_file": chunks_path.name,
        "source_sha256": sha256_bytes(raw),
        "records": records,
    }
    serialized = json.dumps(index_payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=output_path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(serialized)
        if force:
            os.replace(temporary, output_path)
        else:
            os.link(temporary, output_path)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return len(records)


class DenseIndex:
    """In-memory cosine similarity index verified against chunks.json."""

    def __init__(self, chunks: list[dict[str, Any]], index_data: dict[str, Any], vectors: dict[str, list[float]]):
        self.chunks = chunks
        self.index = index_data
        self.vectors = vectors

    @classmethod
    def load(cls, chunks_path: Path, index_path: Path) -> "DenseIndex":
        raw = Path(chunks_path).read_bytes()
        chunks = _validate_chunks(raw)
        index_data = json.loads(Path(index_path).read_text(encoding="utf-8"))
        embedded_field = index_data.get("embedded_field")
        if (
            index_data.get("model") != MODEL
            or index_data.get("dimensions") != DIMENSIONS
            or index_data.get("source_sha256") != sha256_bytes(raw)
            or embedded_field not in SUPPORTED_EMBEDDED_FIELDS
        ):
            raise ValueError("Chỉ mục embeddings cũ hoặc không khớp chunks.json; hãy chạy lại `index --force`.")

        include_context = embedded_field == EMBEDDED_FIELD_CONTEXTUAL
        by_id = {c["chunk_id"]: c for c in chunks}
        vectors: dict[str, list[float]] = {}
        for row in index_data.get("records", []):
            cid = row["chunk_id"]
            if cid not in by_id or cid in vectors:
                raise ValueError("Mã chunk trong embeddings.json không hợp lệ.")
            expected = build_embedding_text(by_id[cid], include_context=include_context)
            if row["text_sha256"] != sha256_bytes(expected.encode("utf-8")):
                raise ValueError(f"Nội dung chunk {cid} không khớp vector đã lưu.")
            vectors[cid] = normalize(row["embedding"])
        if set(vectors) != set(by_id):
            raise ValueError("Chỉ mục embeddings bị thiếu chunk.")
        return cls(chunks, index_data, vectors)

    def search(
        self,
        query_vector: list[float],
        topic_id: str | None = None,
        group_id: str | None = None,
        top_k: int = 20,
    ) -> list[dict[str, Any]]:
        if top_k <= 0:
            return []
        eligible = [
            c
            for c in self.chunks
            if (not topic_id or c.get("topic_id") == topic_id)
            and (not group_id or c.get("group_id") == group_id)
        ]
        rows = [
            {
                "chunk": c,
                "cosine": sum(a * b for a, b in zip(query_vector, self.vectors[c["chunk_id"]])),
            }
            for c in eligible
        ]
        rows.sort(key=lambda r: (-r["cosine"], r["chunk"]["chunk_id"]))
        return rows[:top_k]
