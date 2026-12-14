"""PostgreSQL store for RAG chunks and Vietnamese BM25 inverted index (unigram + bigram)."""
from collections import Counter
import hashlib
import json
from typing import Any

from rag.src.retrieval.bm25 import BM25_SCHEMA_VERSION, fold_vietnamese, tokenize_terms

_CHUNK_COLUMNS = (
    "chunk_id",
    "topic_id",
    "group_id",
    "group_title",
    "topic_title",
    "catalog_number",
    "source_file",
    "section_index",
    "chunk_index",
    "h2_title",
    "h3_title",
    "section_title",
    "breadcrumb",
    "language",
    "token_count",
    "content_sha256",
    "text",
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS rag_chunks (
    chunk_id TEXT PRIMARY KEY,
    topic_id TEXT NOT NULL,
    group_id TEXT NOT NULL,
    group_title TEXT NOT NULL,
    topic_title TEXT NOT NULL,
    catalog_number INTEGER,
    source_file TEXT NOT NULL,
    section_index INTEGER NOT NULL,
    chunk_index INTEGER NOT NULL,
    h2_title TEXT NOT NULL,
    h3_title TEXT,
    section_title TEXT NOT NULL,
    breadcrumb TEXT NOT NULL,
    language TEXT NOT NULL,
    token_count INTEGER NOT NULL,
    content_sha256 TEXT NOT NULL,
    text TEXT NOT NULL,
    body_acc_len INTEGER NOT NULL DEFAULT 0,
    body_fld_len INTEGER NOT NULL DEFAULT 0,
    meta_acc_len INTEGER NOT NULL DEFAULT 0,
    meta_fld_len INTEGER NOT NULL DEFAULT 0,
    search_tsv TSVECTOR,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_rag_chunks_topic_id ON rag_chunks (topic_id);
CREATE INDEX IF NOT EXISTS ix_rag_chunks_group_id ON rag_chunks (group_id);
CREATE INDEX IF NOT EXISTS ix_rag_chunks_search_tsv ON rag_chunks USING GIN (search_tsv);

CREATE TABLE IF NOT EXISTS rag_bm25_postings (
    field TEXT NOT NULL,
    term TEXT NOT NULL,
    chunk_id TEXT NOT NULL REFERENCES rag_chunks(chunk_id) ON DELETE CASCADE,
    tf INTEGER NOT NULL,
    PRIMARY KEY (field, term, chunk_id)
);

CREATE INDEX IF NOT EXISTS ix_rag_bm25_postings_field_term ON rag_bm25_postings (field, term);
CREATE INDEX IF NOT EXISTS ix_rag_bm25_postings_chunk_id ON rag_bm25_postings (chunk_id);

CREATE TABLE IF NOT EXISTS rag_index_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


def _chunk_meta_text(chunk: dict[str, Any]) -> str:
    parts = [
        chunk.get("breadcrumb", ""),
        chunk.get("topic_title", ""),
        chunk.get("section_title", ""),
        chunk.get("topic_id", ""),
    ]
    return " ".join(p for p in parts if p)


def compute_chunks_signature(chunks: list[dict[str, Any]]) -> str:
    canonical = [
        {"chunk_id": c["chunk_id"], "content_sha256": c["content_sha256"], "breadcrumb": c["breadcrumb"]}
        for c in sorted(chunks, key=lambda r: r["chunk_id"])
    ]
    return hashlib.sha256(json.dumps(canonical, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _row_to_chunk(row: tuple) -> dict[str, Any]:
    return dict(zip(_CHUNK_COLUMNS, row))


class PostgresIndexStore:
    """Stores Markdown chunks and executes Okapi BM25 directly in PostgreSQL."""

    def __init__(self, dsn: str, connect_fn=None):
        self.dsn = dsn
        self._connect_fn = connect_fn

    def _connect(self):
        if self._connect_fn is not None:
            return self._connect_fn(self.dsn)
        try:
            import psycopg  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "Thiếu thư viện `psycopg` để kết nối PostgreSQL. "
                "Hãy chạy trong Docker (`docker compose exec rag ...`) hoặc cài `pip install -r rag/requirements.txt`."
            ) from exc
        return psycopg.connect(self.dsn)

    def health(self) -> bool:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                return cur.fetchone() is not None

    def ensure_schema(self) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(_SCHEMA_SQL)
            conn.commit()

    def _set_meta(self, cur, items: dict[str, str]) -> None:
        for key, value in items.items():
            cur.execute(
                """
                INSERT INTO rag_index_meta (key, value, updated_at)
                VALUES (%s, %s, NOW())
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()
                """,
                (key, str(value)),
            )

    def get_meta(self) -> dict[str, str]:
        self.ensure_schema()
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT key, value FROM rag_index_meta")
                return {k: v for k, v in cur.fetchall()}

    def sync_chunks(
        self,
        chunks: list[dict[str, Any]],
        chunk_size_tokens: int = 500,
        chunk_overlap_tokens: int = 80,
    ) -> dict[str, int]:
        """Upsert all chunks into rag_chunks and prune deleted chunk_ids in one transaction."""
        if not chunks:
            raise ValueError("Danh sách chunks không được trống.")
        self.ensure_schema()
        chunk_ids = [c["chunk_id"] for c in chunks]
        signature = compute_chunks_signature(chunks)

        upsert_sql = """
        INSERT INTO rag_chunks (
            chunk_id, topic_id, group_id, group_title, topic_title, catalog_number,
            source_file, section_index, chunk_index, h2_title, h3_title, section_title,
            breadcrumb, language, token_count, content_sha256, text, search_tsv, updated_at
        )
        VALUES (
            %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            to_tsvector('simple', %s), NOW()
        )
        ON CONFLICT (chunk_id) DO UPDATE SET
            topic_id = EXCLUDED.topic_id,
            group_id = EXCLUDED.group_id,
            group_title = EXCLUDED.group_title,
            topic_title = EXCLUDED.topic_title,
            catalog_number = EXCLUDED.catalog_number,
            source_file = EXCLUDED.source_file,
            section_index = EXCLUDED.section_index,
            chunk_index = EXCLUDED.chunk_index,
            h2_title = EXCLUDED.h2_title,
            h3_title = EXCLUDED.h3_title,
            section_title = EXCLUDED.section_title,
            breadcrumb = EXCLUDED.breadcrumb,
            language = EXCLUDED.language,
            token_count = EXCLUDED.token_count,
            content_sha256 = EXCLUDED.content_sha256,
            text = EXCLUDED.text,
            search_tsv = EXCLUDED.search_tsv,
            updated_at = NOW()
        """

        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM rag_chunks WHERE NOT (chunk_id = ANY(%s))", (chunk_ids,))
                deleted = cur.rowcount or 0
                for c in chunks:
                    tsv_text = f"{c['breadcrumb']} {c['text']} {fold_vietnamese(c['breadcrumb'])} {fold_vietnamese(c['text'])}"
                    cur.execute(
                        upsert_sql,
                        (
                            c["chunk_id"],
                            c["topic_id"],
                            c["group_id"],
                            c["group_title"],
                            c["topic_title"],
                            c.get("catalog_number"),
                            c["source_file"],
                            c["section_index"],
                            c["chunk_index"],
                            c["h2_title"],
                            c.get("h3_title"),
                            c["section_title"],
                            c["breadcrumb"],
                            c["language"],
                            c["token_count"],
                            c["content_sha256"],
                            c["text"],
                            tsv_text,
                        ),
                    )
                self._set_meta(
                    cur,
                    {
                        "chunks_signature": signature,
                        "doc_count": str(len(chunks)),
                        "chunk_size_tokens": str(chunk_size_tokens),
                        "chunk_overlap_tokens": str(chunk_overlap_tokens),
                    },
                )
            conn.commit()
        return {"upserted": len(chunks), "deleted": deleted}

    def list_chunks(self) -> list[dict[str, Any]]:
        self.ensure_schema()
        cols = ", ".join(_CHUNK_COLUMNS)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(f"SELECT {cols} FROM rag_chunks ORDER BY chunk_id")
                return [_row_to_chunk(r) for r in cur.fetchall()]

    def get_chunks_by_ids(self, chunk_ids: list[str]) -> dict[str, dict[str, Any]]:
        if not chunk_ids:
            return {}
        cols = ", ".join(_CHUNK_COLUMNS)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(f"SELECT {cols} FROM rag_chunks WHERE chunk_id = ANY(%s)", (chunk_ids,))
                return {row[0]: _row_to_chunk(row) for row in cur.fetchall()}

    def build_bm25_index(self, k1: float = 1.5, b: float = 0.75) -> dict[str, Any]:
        """Rebuild the relational Vietnamese BM25 inverted index inside PostgreSQL."""
        chunks = self.list_chunks()
        if not chunks:
            raise ValueError("Bảng rag_chunks đang trống; hãy chạy `ingest` trước.")

        signature = compute_chunks_signature(chunks)
        n_docs = len(chunks)
        len_sums = {"body_acc": 0, "body_fld": 0, "meta_acc": 0, "meta_fld": 0}
        chunk_lengths: list[tuple[int, int, int, int, str]] = []
        postings: list[tuple[str, str, str, int]] = []
        vocab_acc: set[str] = set()

        for c in chunks:
            cid = c["chunk_id"]
            text = c["text"]
            meta = _chunk_meta_text(c)
            field_terms = {
                "body_acc": tokenize_terms(text, folded=False),
                "body_fld": tokenize_terms(text, folded=True),
                "meta_acc": tokenize_terms(meta, folded=False),
                "meta_fld": tokenize_terms(meta, folded=True),
            }
            chunk_lengths.append(
                (
                    len(field_terms["body_acc"]),
                    len(field_terms["body_fld"]),
                    len(field_terms["meta_acc"]),
                    len(field_terms["meta_fld"]),
                    cid,
                )
            )
            for fname, terms in field_terms.items():
                len_sums[fname] += len(terms)
                tf = Counter(terms)
                if fname == "body_acc":
                    vocab_acc.update(tf.keys())
                for term, count in tf.items():
                    postings.append((fname, term, cid, count))

        avgdl = {fname: (total / n_docs if n_docs else 0.0) for fname, total in len_sums.items()}

        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("TRUNCATE TABLE rag_bm25_postings")
                for b_acc, b_fld, m_acc, m_fld, cid in chunk_lengths:
                    cur.execute(
                        """
                        UPDATE rag_chunks
                        SET body_acc_len = %s, body_fld_len = %s, meta_acc_len = %s, meta_fld_len = %s
                        WHERE chunk_id = %s
                        """,
                        (b_acc, b_fld, m_acc, m_fld, cid),
                    )
                if hasattr(cur, "copy"):
                    with cur.copy("COPY rag_bm25_postings (field, term, chunk_id, tf) FROM STDIN") as copy:
                        for row in postings:
                            copy.write_row(row)
                else:
                    cur.executemany(
                        "INSERT INTO rag_bm25_postings (field, term, chunk_id, tf) VALUES (%s, %s, %s, %s)",
                        postings,
                    )
                self._set_meta(
                    cur,
                    {
                        "bm25_schema_version": BM25_SCHEMA_VERSION,
                        "bm25_signature": signature,
                        "bm25_k1": str(k1),
                        "bm25_b": str(b),
                        "bm25_doc_count": str(n_docs),
                        "bm25_vocab_size": str(len(vocab_acc)),
                        "bm25_postings_count": str(len(postings)),
                        "avgdl_body_acc": f"{avgdl['body_acc']:.6f}",
                        "avgdl_body_fld": f"{avgdl['body_fld']:.6f}",
                        "avgdl_meta_acc": f"{avgdl['meta_acc']:.6f}",
                        "avgdl_meta_fld": f"{avgdl['meta_fld']:.6f}",
                    },
                )
            conn.commit()

        return {
            "docs": n_docs,
            "vocab": len(vocab_acc),
            "postings": len(postings),
            "schema_version": BM25_SCHEMA_VERSION,
        }

    def search(
        self,
        question: str,
        topic_id: str | None = None,
        group_id: str | None = None,
        top_k: int = 20,
    ) -> list[dict[str, Any]]:
        """Execute multi-field Okapi BM25 with Vietnamese bigram boost directly inside PostgreSQL."""
        if top_k <= 0 or not question.strip():
            return []

        q_acc = list(dict.fromkeys(tokenize_terms(question, folded=False)))
        q_fld = list(dict.fromkeys(tokenize_terms(question, folded=True)))
        if not q_acc and not q_fld:
            return []

        meta = self.get_meta()
        n_total = int(meta.get("bm25_doc_count", "0"))
        if n_total <= 0:
            return []

        k1 = float(meta.get("bm25_k1", "1.5"))
        b = float(meta.get("bm25_b", "0.75"))
        avg_body_acc = max(float(meta.get("avgdl_body_acc", "1.0")), 1e-6)
        avg_body_fld = max(float(meta.get("avgdl_body_fld", "1.0")), 1e-6)
        avg_meta_acc = max(float(meta.get("avgdl_meta_acc", "1.0")), 1e-6)
        avg_meta_fld = max(float(meta.get("avgdl_meta_fld", "1.0")), 1e-6)

        cols = ", ".join(f"c.{col}" for col in _CHUNK_COLUMNS)
        sql = f"""
        WITH query_terms(field, term, field_weight, term_weight, avgdl) AS (
            SELECT 'body_acc', t, 1.0::double precision,
                   CASE WHEN position('_' in t) > 0 THEN 2.0::double precision ELSE 1.0::double precision END,
                   %s::double precision
            FROM unnest(%s::text[]) AS t
            UNION ALL
            SELECT 'body_fld', t, 0.65::double precision,
                   CASE WHEN position('_' in t) > 0 THEN 2.0::double precision ELSE 1.0::double precision END,
                   %s::double precision
            FROM unnest(%s::text[]) AS t
            UNION ALL
            SELECT 'meta_acc', t, 1.5::double precision,
                   CASE WHEN position('_' in t) > 0 THEN 2.0::double precision ELSE 1.0::double precision END,
                   %s::double precision
            FROM unnest(%s::text[]) AS t
            UNION ALL
            SELECT 'meta_fld', t, 0.9::double precision,
                   CASE WHEN position('_' in t) > 0 THEN 2.0::double precision ELSE 1.0::double precision END,
                   %s::double precision
            FROM unnest(%s::text[]) AS t
        ),
        term_df AS (
            SELECT p.field, p.term, COUNT(*)::double precision AS df
            FROM rag_bm25_postings p
            JOIN query_terms qt ON qt.field = p.field AND qt.term = p.term
            GROUP BY p.field, p.term
        ),
        scored AS (
            SELECT
                p.chunk_id,
                SUM(
                    qt.field_weight
                    * qt.term_weight
                    * LN(1.0 + (%s::double precision - td.df + 0.5) / (td.df + 0.5))
                    * (
                        p.tf::double precision * (%s::double precision + 1.0)
                        / (
                            p.tf::double precision
                            + %s::double precision * (
                                1.0 - %s::double precision + %s::double precision * (
                                    CASE p.field
                                        WHEN 'body_acc' THEN c.body_acc_len
                                        WHEN 'body_fld' THEN c.body_fld_len
                                        WHEN 'meta_acc' THEN c.meta_acc_len
                                        ELSE c.meta_fld_len
                                    END::double precision / qt.avgdl
                                )
                            )
                        )
                    )
                ) AS bm25_score
            FROM rag_bm25_postings p
            JOIN query_terms qt ON qt.field = p.field AND qt.term = p.term
            JOIN term_df td ON td.field = p.field AND td.term = p.term
            JOIN rag_chunks c ON c.chunk_id = p.chunk_id
            WHERE (%s::text IS NULL OR c.topic_id = %s::text)
              AND (%s::text IS NULL OR c.group_id = %s::text)
            GROUP BY p.chunk_id
        )
        SELECT {cols}, s.bm25_score
        FROM scored s
        JOIN rag_chunks c ON c.chunk_id = s.chunk_id
        WHERE s.bm25_score > 0
        ORDER BY s.bm25_score DESC, c.chunk_id ASC
        LIMIT %s
        """
        params = (
            avg_body_acc,
            q_acc,
            avg_body_fld,
            q_fld,
            avg_meta_acc,
            q_acc,
            avg_meta_fld,
            q_fld,
            float(n_total),
            k1,
            k1,
            b,
            b,
            topic_id,
            topic_id,
            group_id,
            group_id,
            top_k,
        )

        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()

        results = []
        for row in rows:
            chunk = _row_to_chunk(row[:-1])
            score = float(row[-1])
            results.append({"chunk": chunk, "score": score})
        return results

    def stats(self) -> dict[str, Any]:
        self.ensure_schema()
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT COUNT(*), COUNT(DISTINCT topic_id),
                           COALESCE(MIN(token_count), 0),
                           COALESCE(AVG(token_count), 0),
                           COALESCE(MAX(token_count), 0)
                    FROM rag_chunks
                    """
                )
                count, topics, min_t, avg_t, max_t = cur.fetchone()
                cur.execute("SELECT COUNT(*) FROM rag_bm25_postings")
                postings_count = cur.fetchone()[0]
                cur.execute("SELECT key, value FROM rag_index_meta")
                meta = {k: v for k, v in cur.fetchall()}

        synced = bool(meta.get("chunks_signature")) and meta.get("chunks_signature") == meta.get("bm25_signature")
        return {
            "chunks": int(count),
            "topics": int(topics),
            "min_tokens": int(min_t),
            "avg_tokens": round(float(avg_t), 1),
            "max_tokens": int(max_t),
            "bm25_postings": int(postings_count),
            "bm25_vocab": int(meta.get("bm25_vocab_size", "0")),
            "bm25_schema": meta.get("bm25_schema_version", "NOT BUILT"),
            "bm25_synced": synced,
            "chunks_signature": meta.get("chunks_signature", ""),
        }
