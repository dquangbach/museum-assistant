import json
import tempfile
import unittest
from pathlib import Path

from rag.src.retrieval.bm25 import BM25Index, fold_vietnamese


class BM25Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.chunks_path = Path(self.tmp.name) / "chunks.json"
        self.bm25_path = Path(self.tmp.name) / "bm25_index.json"
        self.chunks = [
            {
                "chunk_id": "TOPIC013_S01_C01",
                "topic_id": "TOPIC013",
                "group_id": "GROUP03",
                "topic_title": "Cuộc chiến với liên quân Pháp – Tây Ban Nha (1858–1860)",
                "section_title": "Súng thần công và Thành Điện Hải",
                "breadcrumb": "Lịch sử đấu tranh > Cuộc chiến 1858–1860 > Súng thần công",
                "text": "Khẩu súng thần công bằng đồng phát hiện tại Xuân Thiều và đạn thần công tại Thành Điện Hải năm 2008.",
            },
            {
                "chunk_id": "TOPIC005_S01_C01",
                "topic_id": "TOPIC005",
                "group_id": "GROUP02",
                "topic_title": "Đà Nẵng thời tiền – sơ sử; văn hóa Sa Huỳnh",
                "section_title": "Mộ chum Sa Huỳnh",
                "breadcrumb": "Khảo cổ > Văn hóa Sa Huỳnh > Mộ chum",
                "text": "Đặc trưng cơ bản của Văn hóa Sa Huỳnh là táng thức bằng mộ chum và đồ trang sức thủy tinh.",
            },
            {
                "chunk_id": "TOPIC022_S01_C01",
                "topic_id": "TOPIC022",
                "group_id": "GROUP03",
                "topic_title": "Chiến công của Mẹ Nhu và bảy dũng sĩ Thanh Khê (26/12/1968)",
                "section_title": "Trận đánh ngày 26/12/1968",
                "breadcrumb": "Lịch sử đấu tranh > Mẹ Nhu và bảy dũng sĩ Thanh Khê > Trận đánh 26/12/1968",
                "text": "Mẹ Nhu và bảy dũng sĩ Thanh Khê chiến đấu anh dũng chống hai tiểu đoàn địch ngày 26/12/1968.",
            },
        ]
        self.chunks_path.write_text(json.dumps(self.chunks, ensure_ascii=False), encoding="utf-8")
        BM25Index.build_from_chunks_file(self.chunks_path, self.bm25_path)

    def test_fold_vietnamese(self):
        self.assertEqual(fold_vietnamese("Đà Nẵng — Thành Điện Hải"), "da nang — thanh dien hai")

    def test_bm25_save_load_and_unaccented_search(self):
        idx = BM25Index.load(self.chunks_path, self.bm25_path)
        res_acc = idx.search("súng thần công Thành Điện Hải", top_k=2)
        self.assertEqual(res_acc[0]["chunk"]["chunk_id"], "TOPIC013_S01_C01")

        res_unacc = idx.search("me nhu bay dung si thanh khe", top_k=2)
        self.assertEqual(res_unacc[0]["chunk"]["chunk_id"], "TOPIC022_S01_C01")

        # Unaccented compound query must rank Thành Điện Hải above distractor containing "chiến công", "Thanh Khê", "hai tiểu đoàn"
        res_disambig = idx.search("sung than cong thanh dien hai", top_k=2)
        self.assertEqual(res_disambig[0]["chunk"]["chunk_id"], "TOPIC013_S01_C01")

    def test_bm25_topic_and_group_filters(self):
        idx = BM25Index.load(self.chunks_path, self.bm25_path)
        res_group = idx.search("mộ chum", group_id="GROUP03", top_k=3)
        self.assertEqual(res_group, [])
        res_topic = idx.search("mộ chum", topic_id="TOPIC005", top_k=3)
        self.assertEqual(res_topic[0]["chunk"]["chunk_id"], "TOPIC005_S01_C01")

    def test_stale_chunks_rejected(self):
        self.chunks_path.write_text(self.chunks_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
        with self.assertRaises(ValueError):
            BM25Index.load(self.chunks_path, self.bm25_path)


if __name__ == "__main__":
    unittest.main()
