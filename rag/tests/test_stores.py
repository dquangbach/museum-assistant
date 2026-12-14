import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rag.src.clients.dut_ai import DIMENSIONS, MODEL
from rag.src.config import build_postgres_dsn
from rag.src.retrieval.dense import EMBEDDED_FIELD_CONTEXTUAL, build_embedding_text, sha256_bytes
from rag.src.retrieval.hybrid import HybridRetriever
from rag.src.storage.postgres_store import PostgresIndexStore, compute_chunks_signature
from rag.src.storage.qdrant_store import QdrantVectorStore, chunk_id_to_point_id, load_seed_vectors


def _sample_chunks() -> list[dict]:
    return [
        {
            "chunk_id": "TOPIC013_S01_C01",
            "topic_id": "TOPIC013",
            "group_id": "GROUP03",
            "group_title": "Lịch sử đấu tranh và cách mạng",
            "topic_title": "Cuộc chiến với liên quân Pháp – Tây Ban Nha (1858–1860)",
            "catalog_number": 13,
            "source_file": "TOPIC013.md",
            "section_index": 1,
            "chunk_index": 1,
            "h2_title": "Danh sách cổ vật",
            "h3_title": None,
            "section_title": "Súng thần công",
            "breadcrumb": "Lịch sử đấu tranh > Thành Điện Hải > Súng thần công",
            "language": "vi",
            "token_count": 20,
            "content_sha256": sha256_bytes(b"sung than cong thanh dien hai"),
            "text": "Súng thần công bằng đồng và đạn thần công tại thành Điện Hải.",
        },
        {
            "chunk_id": "TOPIC005_S01_C01",
            "topic_id": "TOPIC005",
            "group_id": "GROUP02",
            "group_title": "Khảo cổ, làng xã và đô thị",
            "topic_title": "Đà Nẵng thời tiền – sơ sử; văn hóa Sa Huỳnh",
            "catalog_number": 5,
            "source_file": "TOPIC005.md",
            "section_index": 1,
            "chunk_index": 1,
            "h2_title": "Táng thức",
            "h3_title": None,
            "section_title": "Mộ chum",
            "breadcrumb": "Khảo cổ > Văn hóa Sa Huỳnh > Mộ chum",
            "language": "vi",
            "token_count": 18,
            "content_sha256": sha256_bytes(b"mo chum sa huynh"),
            "text": "Người Sa Huỳnh mai táng bằng mộ chum gốm tại Tam Mỹ.",
        },
    ]


class FakeCopy:
    def __init__(self, sink: list):
        self.sink = sink

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def write_row(self, row):
        self.sink.append(row)


class FakeCursor:
    def __init__(self, state: dict):
        self.state = state
        self.rowcount = 0
        self._result: list = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql: str, params=None):
        self.state["executed"].append((sql.strip().splitlines()[0], params))
        s = sql.strip().upper()
        if s.startswith("SELECT 1"):
            self._result = [(1,)]
        elif s.startswith("SELECT KEY, VALUE FROM RAG_INDEX_META"):
            self._result = list(self.state["meta"].items())
        elif "INSERT INTO RAG_INDEX_META" in s and params:
            self.state["meta"][params[0]] = params[1]
        elif s.startswith("DELETE FROM RAG_CHUNKS"):
            self.rowcount = 0
        elif s.startswith("TRUNCATE TABLE RAG_BM25_POSTINGS"):
            self.state["postings"].clear()
        elif "FROM SCORED S" in s:
            self._result = list(self.state.get("search_rows", []))
        elif s.startswith("SELECT COUNT(*), COUNT(DISTINCT TOPIC_ID)"):
            self._result = [(2, 2, 18, 19.0, 20)]
        elif s.startswith("SELECT COUNT(*) FROM RAG_BM25_POSTINGS"):
            self._result = [(len(self.state["postings"]),)]

    def copy(self, sql: str):
        return FakeCopy(self.state["postings"])

    def fetchall(self):
        return self._result

    def fetchone(self):
        return self._result[0] if self._result else None


class FakeConnection:
    def __init__(self, state: dict):
        self.state = state

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def cursor(self):
        return FakeCursor(self.state)

    def commit(self):
        self.state["commits"] += 1


class StoreUnitTests(unittest.TestCase):
    def test_build_postgres_dsn_strips_sqlalchemy_driver(self):
        self.assertEqual(
            build_postgres_dsn("postgresql+psycopg://u:p@db:5432/museum", "x", 5432, "a", "b", "c"),
            "postgresql://u:p@db:5432/museum",
        )
        self.assertEqual(
            build_postgres_dsn("", "db", 5432, "museum", "p@ss", "museum"),
            "postgresql://museum:p%40ss@db:5432/museum",
        )

    def test_postgres_store_sync_and_bm25_postings(self):
        chunks = _sample_chunks()
        state = {"executed": [], "meta": {}, "postings": [], "commits": 0}
        pg = PostgresIndexStore("postgresql://fake", connect_fn=lambda dsn: FakeConnection(state))

        res = pg.sync_chunks(chunks, chunk_size_tokens=500, chunk_overlap_tokens=80)
        self.assertEqual(res["upserted"], 2)
        self.assertEqual(state["meta"]["chunks_signature"], compute_chunks_signature(chunks))

        with patch.object(pg, "list_chunks", return_value=chunks):
            info = pg.build_bm25_index()
        self.assertEqual(info["docs"], 2)
        self.assertGreater(info["postings"], 10)
        # Verify Vietnamese syllable bigrams (accented + folded) were indexed into rag_bm25_postings
        terms_by_field = {(f, t) for f, t, _, _ in state["postings"]}
        self.assertIn(("body_fld", "thanh_dien"), terms_by_field)
        self.assertIn(("body_fld", "dien_hai"), terms_by_field)
        self.assertIn(("body_acc", "mộ_chum"), terms_by_field)
        self.assertTrue(pg.stats()["bm25_synced"])

    def test_qdrant_deterministic_point_id_and_incremental_sync(self):
        chunks = _sample_chunks()
        self.assertEqual(chunk_id_to_point_id("TOPIC013_S01_C01"), chunk_id_to_point_id("TOPIC013_S01_C01"))
        self.assertNotEqual(chunk_id_to_point_id("TOPIC013_S01_C01"), chunk_id_to_point_id("TOPIC005_S01_C01"))

        with tempfile.TemporaryDirectory() as tmp:
            seed_cache = Path(tmp) / "embeddings.cache.json"
            h0 = sha256_bytes(build_embedding_text(chunks[0], include_context=True).encode("utf-8"))
            h1 = sha256_bytes(build_embedding_text(chunks[1], include_context=True).encode("utf-8"))
            vec = [1.0] + [0.0] * (DIMENSIONS - 1)
            seed_cache.write_text(
                json.dumps({"model": MODEL, "embedded_field": EMBEDDED_FIELD_CONTEXTUAL, "vectors": {h0: vec}}),
                encoding="utf-8",
            )
            loaded = load_seed_vectors(EMBEDDED_FIELD_CONTEXTUAL, [seed_cache])
            self.assertIn(h0, loaded)

            store = QdrantVectorStore("http://qdrant:6333", "museum_chunks")
            upserted = []
            deleted = []
            api_calls = []

            class FakeDUT:
                def embed(self, texts):
                    api_calls.extend(texts)
                    return [vec for _ in texts]

            # Pretend chunk 1 is already up to date in Qdrant + one stale chunk exists
            existing_meta = {
                chunks[1]["chunk_id"]: {
                    "point_id": chunk_id_to_point_id(chunks[1]["chunk_id"]),
                    "text_sha256": h1,
                    "embedded_field": EMBEDDED_FIELD_CONTEXTUAL,
                },
                "STALE_CHUNK": {
                    "point_id": chunk_id_to_point_id("STALE_CHUNK"),
                    "text_sha256": "old",
                    "embedded_field": EMBEDDED_FIELD_CONTEXTUAL,
                },
            }

            with patch.object(store, "ensure_collection"), patch.object(
                store, "scroll_existing_metadata", return_value=existing_meta
            ), patch.object(store, "upsert_points", side_effect=lambda pts, **kw: upserted.extend(pts)), patch.object(
                store, "delete_points", side_effect=lambda ids: deleted.extend(ids)
            ):
                summary = store.sync_embeddings(
                    chunks=chunks,
                    client=FakeDUT(),
                    include_context=True,
                    seed_paths=[seed_cache],
                    cache_path=seed_cache,
                )

            # Chunk 1 skipped (already in Qdrant), Chunk 0 reused from seed cache -> 0 API calls!
            self.assertEqual(summary["unchanged_in_qdrant"], 1)
            self.assertEqual(summary["reused_from_seed"], 1)
            self.assertEqual(summary["embedded_via_api"], 0)
            self.assertEqual(summary["deleted_stale"], 1)
            self.assertEqual(len(api_calls), 0)
            self.assertEqual(len(upserted), 1)
            self.assertEqual(upserted[0]["payload"]["chunk_id"], "TOPIC013_S01_C01")
            self.assertEqual(deleted, [chunk_id_to_point_id("STALE_CHUNK")])

    def test_qdrant_search_hydrates_from_postgres_and_works_with_hybrid_rrf(self):
        chunks = _sample_chunks()
        by_id = {c["chunk_id"]: c for c in chunks}
        qdrant = QdrantVectorStore("http://qdrant:6333", "museum_chunks", chunk_loader=lambda ids: {i: by_id[i] for i in ids})

        captured_req = {}

        def fake_req(method, path, payload=None):
            captured_req["method"] = method
            captured_req["path"] = path
            captured_req["payload"] = payload
            return {
                "result": [
                    {"id": chunk_id_to_point_id("TOPIC005_S01_C01"), "score": 0.91, "payload": {"chunk_id": "TOPIC005_S01_C01"}},
                    {"id": chunk_id_to_point_id("TOPIC013_S01_C01"), "score": 0.89, "payload": {"chunk_id": "TOPIC013_S01_C01"}},
                ]
            }

        class FakeBM25Store:
            def search(self, question, topic_id=None, group_id=None, top_k=20):
                return [{"chunk": chunks[0], "score": 55.0}]

        class FakeDUT:
            def embed(self, texts):
                return [[1.0] + [0.0] * (DIMENSIONS - 1) for _ in texts]

            def rerank(self, question, texts):
                return [{"index": 0, "score": 0.95}, {"index": 1, "score": 0.12}]

        with patch.object(qdrant, "_request", side_effect=fake_req):
            retriever = HybridRetriever.from_stores(bm25_store=FakeBM25Store(), vector_store=qdrant, client=FakeDUT())
            hits = retriever.retrieve("sung than cong", mode="hybrid", topic_id="TOPIC013", candidate_k=5, hybrid_alpha=0.5)
            self.assertEqual(captured_req["path"], "/collections/museum_chunks/points/search")
            self.assertEqual(captured_req["payload"]["filter"]["must"][0]["match"]["value"], "TOPIC013")
            # TOPIC013 appears in BOTH dense (#2) and BM25 (#1), so RRF lifts it to #1!
            self.assertEqual(hits[0].chunk["chunk_id"], "TOPIC013_S01_C01")
            self.assertIn("Súng thần công bằng đồng", hits[0].chunk["text"])


if __name__ == "__main__":
    unittest.main()
