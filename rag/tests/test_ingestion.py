import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rag.src.config import RAGConfig
from rag.src.ingestion.chunker import (
    chunk_documents,
    estimate_tokens,
    ingest_markdown_directory,
    split_section_by_tokens,
)
from rag.src.ingestion.markdown_loader import load_raw_markdown_dir, parse_markdown_file


SAMPLE_MD = """---
topic_id: TOPIC013
group_id: GROUP03
group_title: "Lịch sử đấu tranh và cách mạng"
catalog_number: 13
title: "Cuộc chiến với liên quân Pháp – Tây Ban Nha (1858–1860)"
documents_count: 2
---

# TOPIC013: Cuộc chiến với liên quân Pháp – Tây Ban Nha (1858–1860)

- **Mã chủ đề:** `TOPIC013` | **Nhóm trưng bày:** Nhóm 3

## Tóm tắt chủ đề

Gồm hệ thống phòng thủ triều Nguyễn và tư liệu về Nguyễn Tri Phương.

## Danh sách cổ vật, hiện vật và tư liệu trưng bày

- **Súng thần công bằng đồng:** Phát hiện tại bờ biển Xuân Thiều – Nam Ô ngày 22/5/2019.
- **Đạn súng thần công:** Phát hiện tại thành Điện Hải năm 2008.

## Bối cảnh lịch sử và nội dung chi tiết

### Diễn biến cuộc chiến (1858–1860)

Ngày 01/9/1858, liên quân Pháp – Tây Ban Nha nổ súng tấn công cửa biển Đà Nẵng.

Quân đội triều Nguyễn dưới sự chỉ huy của danh tướng Nguyễn Tri Phương đã cầm chân địch gần hai năm.

### English Reference Panel (Bản tiếng Anh đối chiếu)

On September 1, 1858, the Franco-Spanish coalition attacked the port of Da Nang and was resisted by Nguyen forces.
"""


class IngestionTests(unittest.TestCase):
    def test_parse_markdown_frontmatter_sections_and_summary_merge(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "TOPIC013.md"
            p.write_text(SAMPLE_MD, encoding="utf-8")
            doc = parse_markdown_file(p)
            self.assertEqual(doc.topic_id, "TOPIC013")
            self.assertEqual(doc.group_id, "GROUP03")
            self.assertEqual(doc.catalog_number, 13)
            # Summary folded into first inventory section -> 3 sections total (inventory + 2 H3s)
            self.assertEqual(len(doc.sections), 3)
            self.assertIn("Tóm tắt chủ đề:", doc.sections[0].text)
            self.assertIn("Súng thần công bằng đồng", doc.sections[0].text)
            self.assertEqual(
                doc.sections[1].breadcrumb,
                "Lịch sử đấu tranh và cách mạng > Cuộc chiến với liên quân Pháp – Tây Ban Nha (1858–1860) > Diễn biến cuộc chiến (1858–1860)",
            )
            self.assertEqual(doc.sections[1].language, "vi")
            self.assertEqual(doc.sections[2].language, "en")

    def test_split_section_by_tokens_respects_limit_and_overlap(self):
        sentences = [
            f"Đây là câu tư liệu số {i} mô tả về hệ thống thành Điện Hải và súng thần công tại Đà Nẵng."
            for i in range(1, 35)
        ]
        long_text = " ".join(sentences)
        pieces = split_section_by_tokens(long_text, chunk_size_tokens=150, chunk_overlap_tokens=40)
        self.assertGreaterEqual(len(pieces), 2)
        self.assertTrue(all(estimate_tokens(p) <= 150 for p in pieces))
        # Trailing sentence from chunk 0 should appear at start of chunk 1
        last_sent = pieces[0].split(". ")[-1].strip()
        self.assertIn(last_sent, pieces[1])

    def test_split_bullet_list_keeps_items_intact(self):
        bullets = "\n".join(
            f"- **Hiện vật số {i}:** Mô tả chi tiết về hiện vật lịch sử tại Bảo tàng Đà Nẵng năm {1900 + i}."
            for i in range(1, 20)
        )
        pieces = split_section_by_tokens(bullets, chunk_size_tokens=120, chunk_overlap_tokens=30)
        self.assertGreaterEqual(len(pieces), 2)
        self.assertTrue(all(estimate_tokens(p) <= 120 for p in pieces))
        self.assertTrue(all(p.startswith("- ") for p in pieces))

    def test_ingest_directory_writes_valid_chunks_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw_dir = Path(tmp) / "raw"
            raw_dir.mkdir()
            (raw_dir / "TOPIC013.md").write_text(SAMPLE_MD, encoding="utf-8")
            out = Path(tmp) / "index" / "chunks.json"
            chunks = ingest_markdown_directory(raw_dir, out, chunk_size_tokens=500, chunk_overlap_tokens=80)
            self.assertEqual(len(chunks), 3)
            self.assertEqual([c.chunk_id for c in chunks], ["TOPIC013_S01_C01", "TOPIC013_S02_C01", "TOPIC013_S03_C01"])
            saved = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(len(saved), 3)
            self.assertTrue(all(c["token_count"] <= 500 for c in saved))

    def test_config_reads_env_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = Path(tmp) / ".env"
            env.write_text(
                "RAG_CHUNK_SIZE_TOKENS=480\nRAG_CHUNK_OVERLAP_TOKENS=60\nRAG_HYBRID_ALPHA=0.65\n",
                encoding="utf-8",
            )
            with patch.dict("os.environ", {}, clear=True):
                cfg = RAGConfig.from_env(env)
            self.assertEqual(cfg.chunk_size_tokens, 480)
            self.assertEqual(cfg.chunk_overlap_tokens, 60)
            self.assertAlmostEqual(cfg.hybrid_alpha, 0.65)

    def test_duplicate_topic_id_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw_dir = Path(tmp)
            (raw_dir / "a.md").write_text(SAMPLE_MD, encoding="utf-8")
            (raw_dir / "b.md").write_text(SAMPLE_MD, encoding="utf-8")
            with self.assertRaises(ValueError):
                load_raw_markdown_dir(raw_dir)


if __name__ == "__main__":
    unittest.main()
