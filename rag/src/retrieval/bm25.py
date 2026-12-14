"""Persistent Okapi BM25 index supporting accented & unaccented Vietnamese unigrams + bigrams."""
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
import unicodedata
from typing import Any

BM25_SCHEMA_VERSION = "bm25_vi_v2"

STOP_WORDS = {
    "là", "gì", "của", "và", "có", "ở", "được", "những", "các", "một",
    "nào", "cho", "về", "trong", "tại", "với", "từ", "đến", "như", "khi",
}


def fold_vietnamese(text: str) -> str:
    """Lowercase and strip Vietnamese diacritics (including đ -> d)."""
    normalized = unicodedata.normalize("NFD", text.lower())
    without_marks = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    return without_marks.replace("đ", "d")


_FOLDED_STOP_WORDS = {fold_vietnamese(w) for w in STOP_WORDS}


def tokenize_terms(text: str, folded: bool = False, include_bigrams: bool = True) -> list[str]:
    """Tokenize into Unicode words + adjacent syllable bigrams for Vietnamese compound precision."""
    cleaned = fold_vietnamese(text) if folded else unicodedata.normalize("NFC", text.lower())
    raw_words = re.findall(r"\w+", cleaned, flags=re.UNICODE)
    stops = _FOLDED_STOP_WORDS if folded else STOP_WORDS
    unigrams = [w for w in raw_words if w not in stops]
    if not include_bigrams or len(raw_words) < 2:
        return unigrams
    bigrams = [
        f"{raw_words[i]}_{raw_words[i + 1]}"
        for i in range(len(raw_words) - 1)
        if not (raw_words[i] in stops and raw_words[i + 1] in stops)
    ]
    return unigrams + bigrams


def _chunk_meta_text(chunk: dict[str, Any]) -> str:
    parts = [
        chunk.get("breadcrumb", ""),
        chunk.get("topic_title", ""),
        chunk.get("section_title", ""),
        chunk.get("topic_id", ""),
    ]
    return " ".join(p for p in parts if p)


def _build_field_stats(term_lists: list[list[str]]) -> dict[str, Any]:
    n_docs = len(term_lists)
    lengths = [len(terms) for terms in term_lists]
    avgdl = (sum(lengths) / n_docs) if n_docs else 0.0
    doc_freq: Counter[str] = Counter()
    tfs: list[dict[str, int]] = []
    for terms in term_lists:
        tf = Counter(terms)
        tfs.append(dict(tf))
        for term in tf:
            doc_freq[term] += 1
    return {
        "avgdl": avgdl,
        "lengths": lengths,
        "df": dict(doc_freq),
        "tfs": tfs,
    }


def _score_field(
    query_terms: list[str],
    field_stats: dict[str, Any],
    eligible_indices: list[int],
    n_total: int,
    k1: float,
    b: float,
) -> dict[int, float]:
    avgdl = field_stats["avgdl"]
    if not query_terms or avgdl <= 0 or n_total == 0:
        return {}
    df_map = field_stats["df"]
    lengths = field_stats["lengths"]
    tfs = field_stats["tfs"]

    scores: dict[int, float] = {}
    for q in dict.fromkeys(query_terms):
        df = df_map.get(q, 0)
        if df == 0:
            continue
        # Boost Vietnamese compound bigrams (contain '_') over isolated syllables.
        term_weight = 2.0 if "_" in q else 1.0
        idf = math.log(1.0 + (n_total - df + 0.5) / (df + 0.5)) * term_weight
        for idx in eligible_indices:
            freq = tfs[idx].get(q, 0)
            if freq == 0:
                continue
            dl = lengths[idx]
            denom = freq + k1 * (1.0 - b + b * (dl / avgdl))
            scores[idx] = scores.get(idx, 0.0) + idf * (freq * (k1 + 1.0) / denom)
    return scores


class BM25Index:
    """Serializable multi-field Okapi BM25 index over Markdown chunks."""

    def __init__(self, chunks: list[dict[str, Any]], index_data: dict[str, Any]):
        self.chunks = chunks
        self.index = index_data
        self.k1 = float(index_data.get("k1", 1.5))
        self.b = float(index_data.get("b", 0.75))

    @classmethod
    def build(
        cls,
        chunks: list[dict[str, Any]],
        source_sha256: str = "",
        k1: float = 1.5,
        b: float = 0.75,
    ) -> "BM25Index":
        if not chunks:
            raise ValueError("Không có chunk nào để xây dựng chỉ mục BM25.")
        body_acc = [tokenize_terms(c.get("text", ""), folded=False) for c in chunks]
        body_fld = [tokenize_terms(c.get("text", ""), folded=True) for c in chunks]
        meta_texts = [_chunk_meta_text(c) for c in chunks]
        meta_acc = [tokenize_terms(m, folded=False) for m in meta_texts]
        meta_fld = [tokenize_terms(m, folded=True) for m in meta_texts]

        index_data = {
            "schema_version": BM25_SCHEMA_VERSION,
            "source_sha256": source_sha256,
            "doc_count": len(chunks),
            "k1": k1,
            "b": b,
            "chunk_ids": [c["chunk_id"] for c in chunks],
            "fields": {
                "body_acc": _build_field_stats(body_acc),
                "body_fld": _build_field_stats(body_fld),
                "meta_acc": _build_field_stats(meta_acc),
                "meta_fld": _build_field_stats(meta_fld),
            },
        }
        return cls(chunks, index_data)

    @classmethod
    def build_from_chunks_file(
        cls,
        chunks_path: Path,
        output_path: Path,
        k1: float = 1.5,
        b: float = 0.75,
    ) -> "BM25Index":
        raw = Path(chunks_path).read_bytes()
        chunks = json.loads(raw)
        if not isinstance(chunks, list) or not chunks:
            raise ValueError("File chunks.json trống hoặc không hợp lệ.")
        sha = hashlib.sha256(raw).hexdigest()
        instance = cls.build(chunks, source_sha256=sha, k1=k1, b=b)
        instance.save(output_path)
        return instance

    def save(self, output_path: Path) -> None:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(self.index, ensure_ascii=False, allow_nan=False) + "\n"
        fd, temporary = tempfile.mkstemp(dir=output_path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(serialized)
            os.replace(temporary, output_path)
        finally:
            Path(temporary).unlink(missing_ok=True)

    @classmethod
    def load(cls, chunks_path: Path, index_path: Path) -> "BM25Index":
        raw = Path(chunks_path).read_bytes()
        chunks = json.loads(raw)
        index_data = json.loads(Path(index_path).read_text(encoding="utf-8"))
        sha = hashlib.sha256(raw).hexdigest()
        if (
            index_data.get("schema_version") != BM25_SCHEMA_VERSION
            or index_data.get("source_sha256") != sha
            or index_data.get("chunk_ids") != [c["chunk_id"] for c in chunks]
        ):
            raise ValueError("Chỉ mục BM25 cũ hoặc không khớp với chunks.json; hãy chạy lại `index`.")
        return cls(chunks, index_data)

    def vocab_size(self) -> int:
        return len(self.index["fields"]["body_acc"]["df"])

    def search(
        self,
        question: str,
        topic_id: str | None = None,
        group_id: str | None = None,
        top_k: int = 20,
    ) -> list[dict[str, Any]]:
        if top_k <= 0 or not question.strip():
            return []
        eligible_indices = [
            idx
            for idx, c in enumerate(self.chunks)
            if (not topic_id or c.get("topic_id") == topic_id)
            and (not group_id or c.get("group_id") == group_id)
        ]
        if not eligible_indices:
            return []

        q_acc = tokenize_terms(question, folded=False)
        q_fld = tokenize_terms(question, folded=True)
        if not q_acc and not q_fld:
            return []

        fields = self.index["fields"]
        n_total = len(self.chunks)
        s_body_acc = _score_field(q_acc, fields["body_acc"], eligible_indices, n_total, self.k1, self.b)
        s_body_fld = _score_field(q_fld, fields["body_fld"], eligible_indices, n_total, self.k1, self.b)
        s_meta_acc = _score_field(q_acc, fields["meta_acc"], eligible_indices, n_total, self.k1, self.b)
        s_meta_fld = _score_field(q_fld, fields["meta_fld"], eligible_indices, n_total, self.k1, self.b)

        candidate_ids = set(s_body_acc) | set(s_body_fld) | set(s_meta_acc) | set(s_meta_fld)
        results: list[dict[str, Any]] = []
        for idx in candidate_ids:
            score = (
                1.0 * s_body_acc.get(idx, 0.0)
                + 0.65 * s_body_fld.get(idx, 0.0)
                + 1.5 * s_meta_acc.get(idx, 0.0)
                + 0.9 * s_meta_fld.get(idx, 0.0)
            )
            if score > 0:
                results.append({"chunk": self.chunks[idx], "score": score})

        results.sort(key=lambda item: (-item["score"], item["chunk"]["chunk_id"]))
        return results[:top_k]
