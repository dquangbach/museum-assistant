"""Offline unit tests for rag/scripts/{ingest,index,rebuild,stats,search}.py."""
from io import StringIO
import unittest
from unittest.mock import patch

from rag.scripts import index as index_script
from rag.scripts import ingest as ingest_script
from rag.scripts import rebuild as rebuild_script
from rag.scripts import search as search_script
from rag.scripts import stats as stats_script


class RagScriptsTests(unittest.TestCase):
    def test_ingest_script_forwards_arguments(self) -> None:
        with patch("rag.scripts.ingest.run_rag_cli", return_value=0) as mock_run:
            code = ingest_script.main(["--chunk-size", "480", "--chunk-overlap", "60", "--storage", "local"])
        self.assertEqual(code, 0)
        mock_run.assert_called_once_with(
            ["ingest", "--chunk-size", "480", "--chunk-overlap", "60"],
            storage="local",
            direct=False,
        )

    def test_index_script_forwards_arguments(self) -> None:
        with patch("rag.scripts.index.run_rag_cli", return_value=0) as mock_run:
            code = index_script.main(["--bm25-only", "--batch-size", "16", "--direct"])
        self.assertEqual(code, 0)
        mock_run.assert_called_once_with(
            ["index", "--bm25-only", "--batch-size", "16"],
            storage=None,
            direct=True,
        )

    def test_rebuild_script_runs_ingest_index_stats_in_order(self) -> None:
        calls: list[list[str]] = []

        def _fake_run(cli_args, storage=None, direct=False):
            calls.append(cli_args)
            return 0

        with patch("rag.scripts.rebuild.run_rag_cli", side_effect=_fake_run):
            code = rebuild_script.main(["--force", "--chunk-size", "500"])
        self.assertEqual(code, 0)
        self.assertEqual(
            calls,
            [
                ["ingest", "--chunk-size", "500"],
                ["index", "--force"],
                ["stats"],
            ],
        )

    def test_rebuild_script_stops_on_first_failure(self) -> None:
        with patch("rag.scripts.rebuild.run_rag_cli", side_effect=[1, 0, 0]) as mock_run:
            code = rebuild_script.main([])
        self.assertEqual(code, 1)
        self.assertEqual(mock_run.call_count, 1)

    def test_stats_script_http_output(self) -> None:
        class FakeClient:
            def __init__(self, base_url, timeout):
                pass

            def health_ready(self):
                return {"status": "ok"}

            def stats(self):
                return {
                    "postgres": {
                        "chunks": 294,
                        "topics": 38,
                        "min_tokens": 50,
                        "avg_tokens": 395.2,
                        "max_tokens": 500,
                        "bm25_schema": "bm25_vi_v2",
                        "bm25_vocab": 37854,
                        "bm25_postings": 275251,
                        "bm25_synced": True,
                    },
                    "qdrant": {
                        "collection": "museum_chunks",
                        "points_count": 294,
                        "vector_size": 1024,
                        "distance": "Cosine",
                        "status": "green",
                    },
                    "gemini": {
                        "configured": True,
                        "model": "gemini-4-hydrogen",
                        "thinking_level": "low",
                    },
                }

        buf = StringIO()
        with patch("rag.scripts.stats.RAGHttpClient", FakeClient), patch("sys.stdout", buf):
            code = stats_script.main([])
        self.assertEqual(code, 0)
        out = buf.getvalue()
        self.assertIn("294 chunks", out)
        self.assertIn("museum_chunks", out)
        self.assertIn("gemini-4-hydrogen", out)

    def test_search_script_queries_http_endpoint(self) -> None:
        captured: dict = {}

        class FakeClient:
            def __init__(self, base_url, timeout):
                captured["base_url"] = base_url

            def query(self, query_text, **kwargs):
                captured["query"] = query_text
                captured["kwargs"] = kwargs
                return {
                    "mode": "bm25",
                    "count": 1,
                    "results": [
                        {
                            "chunk_id": "TOPIC013_S05_C01",
                            "topic_id": "TOPIC013",
                            "breadcrumb": "Lịch sử > Súng thần công",
                            "score": 67.9,
                            "cosine": 0.0,
                            "bm25": 67.9,
                            "text": "Khẩu súng thần công bằng đồng.",
                        }
                    ],
                }

        buf = StringIO()
        with patch("rag.scripts.search.RAGHttpClient", FakeClient), patch("sys.stdout", buf):
            code = search_script.main(["--q", "sung than cong", "--mode", "bm25", "--topic", "topic013"])
        self.assertEqual(code, 0)
        self.assertEqual(captured["kwargs"]["topic_id"], "TOPIC013")
        self.assertIn("TOPIC013_S05_C01", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
