"""Qdrant REST vector store (standard library only, deterministic UUID5 point IDs)."""
import json
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import uuid

from rag.src.clients.dut_ai import DIMENSIONS, MODEL, normalize
from rag.src.retrieval.dense import (
    EMBEDDED_FIELD_CONTEXTUAL,
    EMBEDDED_FIELD_TEXT,
    build_embedding_text,
    sha256_bytes,
)

_POINT_NAMESPACE = uuid.UUID("7f3b5c12-4e7e-4b3b-9c88-8b2f1f14e9a1")


def chunk_id_to_point_id(chunk_id: str) -> str:
    """Map arbitrary chunk_id strings to deterministic Qdrant UUID point IDs."""
    return str(uuid.uuid5(_POINT_NAMESPACE, f"museum-rag:{chunk_id}"))


def load_seed_vectors(
    embedded_field: str,
    seed_paths: list[Path],
) -> dict[str, list[float]]:
    """Load precomputed vectors keyed by text_sha256 from local cache/embeddings files if present."""
    vectors: dict[str, list[float]] = {}
    for path in seed_paths:
        p = Path(path)
        if not p.exists():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if data.get("model") != MODEL or data.get("embedded_field") != embedded_field:
            continue
        if isinstance(data.get("vectors"), dict):
            for h, vec in data["vectors"].items():
                if isinstance(vec, list) and len(vec) == DIMENSIONS:
                    vectors[h] = vec
        elif isinstance(data.get("records"), list):
            for rec in data["records"]:
                h, vec = rec.get("text_sha256"), rec.get("embedding")
                if isinstance(h, str) and isinstance(vec, list) and len(vec) == DIMENSIONS:
                    vectors[h] = vec
    return vectors


class QdrantVectorStore:
    """Lightweight Qdrant HTTP client for collection setup, incremental sync, and filtered cosine search."""

    def __init__(
        self,
        base_url: str = "http://localhost:6333",
        collection: str = "museum_chunks",
        api_key: str = "",
        timeout: int = 30,
        chunk_loader=None,
    ):
        self.base_url = base_url.rstrip("/")
        self.collection = collection
        self.api_key = api_key
        self.timeout = timeout
        self._chunk_loader = chunk_loader

    def _request(self, method: str, path: str, payload: dict | None = None) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers = {"Accept": "application/json"}
        body = None
        if payload is not None:
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if self.api_key:
            headers["api-key"] = self.api_key
        req = Request(url, data=body, headers=headers, method=method)
        try:
            with urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8").strip()
                return json.loads(raw) if raw else {}
        except HTTPError as err:
            detail = ""
            try:
                detail = err.read().decode("utf-8", errors="ignore")[:300]
            except Exception:
                pass
            raise RuntimeError(f"Qdrant HTTP {err.code} tại {method} {path}: {detail}") from None
        except (URLError, TimeoutError, OSError) as err:
            raise RuntimeError(f"Không kết nối được Qdrant tại {self.base_url}: {err}") from None

    def health(self) -> bool:
        try:
            req = Request(f"{self.base_url}/readyz", method="GET")
            with urlopen(req, timeout=5) as resp:
                return resp.status == 200
        except Exception:
            return False

    def collection_exists(self) -> bool:
        try:
            data = self._request("GET", f"/collections/{self.collection}/exists")
            return bool(data.get("result", {}).get("exists"))
        except RuntimeError:
            return False

    def ensure_collection(self, vector_size: int = DIMENSIONS, distance: str = "Cosine") -> None:
        if not self.collection_exists():
            self._request(
                "PUT",
                f"/collections/{self.collection}",
                {"vectors": {"size": vector_size, "distance": distance}},
            )
        for field_name in ("topic_id", "group_id", "chunk_id"):
            self._request(
                "PUT",
                f"/collections/{self.collection}/index?wait=true",
                {"field_name": field_name, "field_schema": "keyword"},
            )

    def scroll_existing_metadata(self) -> dict[str, dict[str, Any]]:
        """Return {chunk_id: {'point_id', 'text_sha256', 'embedded_field'}} for all stored points."""
        if not self.collection_exists():
            return {}
        existing: dict[str, dict[str, Any]] = {}
        next_offset = None
        while True:
            payload: dict[str, Any] = {
                "limit": 256,
                "with_payload": ["chunk_id", "text_sha256", "embedded_field"],
                "with_vector": False,
            }
            if next_offset is not None:
                payload["offset"] = next_offset
            data = self._request("POST", f"/collections/{self.collection}/points/scroll", payload)
            result = data.get("result", {})
            for pt in result.get("points", []):
                pl = pt.get("payload") or {}
                cid = pl.get("chunk_id")
                if isinstance(cid, str):
                    existing[cid] = {
                        "point_id": pt.get("id"),
                        "text_sha256": pl.get("text_sha256"),
                        "embedded_field": pl.get("embedded_field"),
                    }
            next_offset = result.get("next_page_offset")
            if next_offset is None:
                break
        return existing

    def upsert_points(self, points: list[dict[str, Any]], batch_size: int = 64) -> None:
        for start in range(0, len(points), batch_size):
            batch = points[start : start + batch_size]
            self._request(
                "PUT",
                f"/collections/{self.collection}/points?wait=true",
                {"points": batch},
            )

    def delete_points(self, point_ids: list[str]) -> None:
        if not point_ids:
            return
        self._request(
            "POST",
            f"/collections/{self.collection}/points/delete?wait=true",
            {"points": point_ids},
        )

    def sync_embeddings(
        self,
        chunks: list[dict[str, Any]],
        client: Any = None,
        include_context: bool = True,
        batch_size: int = 8,
        force: bool = False,
        seed_paths: list[Path] | None = None,
        cache_path: Path | None = None,
    ) -> dict[str, int]:
        """Incrementally sync chunk vectors into Qdrant, reusing Qdrant state and optional local seed cache."""
        if not chunks:
            raise ValueError("Không có chunk nào để đẩy lên Qdrant.")
        if not 1 <= batch_size <= 32:
            raise ValueError("batch_size phải từ 1 đến 32.")

        self.ensure_collection(vector_size=DIMENSIONS, distance="Cosine")
        embedded_field = EMBEDDED_FIELD_CONTEXTUAL if include_context else EMBEDDED_FIELD_TEXT

        existing = self.scroll_existing_metadata()
        seed_vectors = load_seed_vectors(embedded_field, seed_paths or [])

        # Determine which chunks need embedding/upserting and which stale points must be deleted.
        target_ids = {c["chunk_id"] for c in chunks}
        stale_point_ids = [
            info["point_id"]
            for cid, info in existing.items()
            if cid not in target_ids and info.get("point_id") is not None
        ]

        to_upsert_chunks: list[tuple[dict[str, Any], str, str]] = []
        skipped_qdrant = 0
        for c in chunks:
            embed_text = build_embedding_text(c, include_context=include_context)
            text_hash = sha256_bytes(embed_text.encode("utf-8"))
            prev = existing.get(c["chunk_id"])
            if (
                not force
                and prev is not None
                and prev.get("text_sha256") == text_hash
                and prev.get("embedded_field") == embedded_field
            ):
                skipped_qdrant += 1
                continue
            to_upsert_chunks.append((c, embed_text, text_hash))

        reused_seed = 0
        embedded_api = 0
        upserted_points: list[dict[str, Any]] = []

        for start in range(0, len(to_upsert_chunks), batch_size):
            batch = to_upsert_chunks[start : start + batch_size]
            missing_hashes = list(dict.fromkeys(h for _, _, h in batch if h not in seed_vectors))
            if missing_hashes:
                if client is None:
                    raise ValueError(
                        "Thiếu DUTClient (DUT_AI_API_KEY) để tạo vector cho các chunk chưa có trong cache/Qdrant."
                    )
                text_by_hash = {h: txt for _, txt, h in batch}
                fresh = client.embed([text_by_hash[h] for h in missing_hashes])
                if len(fresh) != len(missing_hashes):
                    raise ValueError("Số vector trả về không khớp batch.")
                seed_vectors.update(zip(missing_hashes, fresh))
                embedded_api += len(missing_hashes)
                if cache_path is not None:
                    try:
                        cache_path.parent.mkdir(parents=True, exist_ok=True)
                        tmp = cache_path.with_suffix(".tmp")
                        tmp.write_text(
                            json.dumps(
                                {"model": MODEL, "embedded_field": embedded_field, "vectors": seed_vectors},
                                allow_nan=False,
                            ),
                            encoding="utf-8",
                        )
                        tmp.replace(cache_path)
                    except OSError:
                        pass

            batch_points = []
            for c, _, text_hash in batch:
                if text_hash not in missing_hashes:
                    reused_seed += 1
                vec = normalize(seed_vectors[text_hash])
                batch_points.append(
                    {
                        "id": chunk_id_to_point_id(c["chunk_id"]),
                        "vector": vec,
                        "payload": {
                            "chunk_id": c["chunk_id"],
                            "topic_id": c["topic_id"],
                            "group_id": c["group_id"],
                            "topic_title": c.get("topic_title", ""),
                            "section_title": c.get("section_title", ""),
                            "breadcrumb": c.get("breadcrumb", ""),
                            "source_file": c.get("source_file", ""),
                            "language": c.get("language", "vi"),
                            "token_count": c.get("token_count", 0),
                            "text_sha256": text_hash,
                            "embedded_field": embedded_field,
                            "model": MODEL,
                        },
                    }
                )
            self.upsert_points(batch_points, batch_size=len(batch_points))
            upserted_points.extend(batch_points)
            print(
                f"Qdrant sync: {skipped_qdrant + len(upserted_points)}/{len(chunks)} "
                f"(api={embedded_api}, seed={reused_seed}, unchanged={skipped_qdrant})",
                flush=True,
            )

        if stale_point_ids:
            self.delete_points(stale_point_ids)

        return {
            "total_chunks": len(chunks),
            "upserted": len(upserted_points),
            "embedded_via_api": embedded_api,
            "reused_from_seed": reused_seed,
            "unchanged_in_qdrant": skipped_qdrant,
            "deleted_stale": len(stale_point_ids),
        }

    def search(
        self,
        query_vector: list[float],
        topic_id: str | None = None,
        group_id: str | None = None,
        top_k: int = 20,
    ) -> list[dict[str, Any]]:
        if top_k <= 0:
            return []
        must = []
        if topic_id:
            must.append({"key": "topic_id", "match": {"value": topic_id}})
        if group_id:
            must.append({"key": "group_id", "match": {"value": group_id}})
        payload: dict[str, Any] = {
            "vector": normalize(query_vector),
            "limit": top_k,
            "with_payload": True,
        }
        if must:
            payload["filter"] = {"must": must}

        data = self._request("POST", f"/collections/{self.collection}/points/search", payload)
        hits = data.get("result", [])
        if not hits:
            return []

        chunk_ids = [h["payload"]["chunk_id"] for h in hits if (h.get("payload") or {}).get("chunk_id")]
        hydrated: dict[str, dict[str, Any]] = {}
        if self._chunk_loader is not None and chunk_ids:
            hydrated = self._chunk_loader(chunk_ids)

        rows: list[dict[str, Any]] = []
        for hit in hits:
            pl = hit.get("payload") or {}
            cid = pl.get("chunk_id")
            if not cid:
                continue
            chunk = hydrated.get(cid)
            if chunk is None:
                chunk = {
                    "chunk_id": cid,
                    "topic_id": pl.get("topic_id", ""),
                    "group_id": pl.get("group_id", ""),
                    "topic_title": pl.get("topic_title", ""),
                    "section_title": pl.get("section_title", ""),
                    "breadcrumb": pl.get("breadcrumb", ""),
                    "source_file": pl.get("source_file", ""),
                    "language": pl.get("language", "vi"),
                    "token_count": pl.get("token_count", 0),
                    "text": pl.get("text", ""),
                }
            rows.append({"chunk": chunk, "cosine": float(hit.get("score", 0.0))})
        return rows

    def stats(self) -> dict[str, Any]:
        if not self.collection_exists():
            return {"collection": self.collection, "exists": False, "points_count": 0}
        data = self._request("GET", f"/collections/{self.collection}")
        res = data.get("result", {})
        vec_cfg = res.get("config", {}).get("params", {}).get("vectors", {})
        return {
            "collection": self.collection,
            "exists": True,
            "status": res.get("status"),
            "points_count": int(res.get("points_count") or 0),
            "indexed_vectors_count": int(res.get("indexed_vectors_count") or 0),
            "vector_size": vec_cfg.get("size"),
            "distance": vec_cfg.get("distance"),
        }
