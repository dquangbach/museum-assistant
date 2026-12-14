"""Offline unit tests for rag/scripts/chat.py interactive chat & smoke-test CLI."""
from io import StringIO
import unittest
from unittest.mock import patch

from rag.scripts import chat


class FakeRAGHttpClient:
    def __init__(self, ask_map=None, query_resp=None):
        self.ask_map = ask_map or {}
        self.query_resp = query_resp or {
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
                    "text": "Khẩu súng thần công bằng đồng xuất xứ Hà Lan.",
                }
            ],
        }
        self.ask_calls: list[dict] = []
        self.query_calls: list[dict] = []

    def health_ready(self) -> dict:
        return {"status": "ok", "postgres": "ok", "qdrant": "ok", "gemini": "configured", "gemini_model": "gemini-4-hydrogen"}

    def stats(self) -> dict:
        return {
            "postgres": {"chunks": 294, "topics": 38, "bm25_postings": 275251},
            "qdrant": {"points_count": 294, "status": "green"},
            "gemini": {"model": "gemini-4-hydrogen", "configured": True},
        }

    def query(self, query_text: str, **kwargs) -> dict:
        self.query_calls.append({"query": query_text, **kwargs})
        return self.query_resp

    def ask(self, question: str, **kwargs) -> dict:
        self.ask_calls.append({"question": question, **kwargs})
        if question in self.ask_map:
            return self.ask_map[question]
        return {
            "question": question,
            "answer": "Người cổ tại Bàu Dũ kiếm thức ăn bằng săn bắt và hái lượm.",
            "answered": True,
            "model": kwargs.get("model") or "gemini-4-hydrogen",
            "retrieval_mode": f"{kwargs.get('mode', 'hybrid')}+rerank",
            "sources": [
                {
                    "chunk_id": "TOPIC005_S02_C01",
                    "topic_id": "TOPIC005",
                    "breadcrumb": "Khảo cổ > Bàu Dũ",
                    "score": 0.78,
                    "cosine": 0.50,
                    "bm25": 46.5,
                    "rerank": 0.78,
                }
            ],
            "usage": {"total_tokens": 1200},
        }


class ChatCLITests(unittest.TestCase):
    def test_slash_commands_update_state_and_run_search(self) -> None:
        client = FakeRAGHttpClient()
        state = chat.ChatSessionState()
        buf = StringIO()

        self.assertTrue(chat.handle_slash_command("/sources", client, state, out=buf))
        self.assertTrue(state.show_sources)

        self.assertTrue(chat.handle_slash_command("/mode bm25", client, state, out=buf))
        self.assertEqual(state.mode, "bm25")

        self.assertTrue(chat.handle_slash_command("/rerank off", client, state, out=buf))
        self.assertFalse(state.rerank)

        self.assertTrue(chat.handle_slash_command("/top 5", client, state, out=buf))
        self.assertEqual(state.top_k, 5)

        self.assertTrue(chat.handle_slash_command("/topic topic013", client, state, out=buf))
        self.assertEqual(state.topic_id, "TOPIC013")

        self.assertTrue(chat.handle_slash_command("/model gemini-3.5-flash-lite", client, state, out=buf))
        self.assertEqual(state.model, "gemini-3.5-flash-lite")

        self.assertTrue(chat.handle_slash_command("/search sung than cong", client, state, out=buf))
        self.assertEqual(len(client.query_calls), 1)
        self.assertEqual(client.query_calls[0]["mode"], "bm25")
        self.assertEqual(client.query_calls[0]["topic_id"], "TOPIC013")
        self.assertIn("TOPIC013_S05_C01", buf.getvalue())

        self.assertFalse(chat.handle_slash_command("/exit", client, state, out=buf))

    def test_run_demo_passes_expected_in_and_out_of_domain_cases(self) -> None:
        ask_map = {
            chat.DEMO_CASES[0]["question"]: {
                "answer": "Người cổ săn bắt và hái lượm.",
                "answered": True,
                "model": "gemini-4-hydrogen",
                "retrieval_mode": "hybrid+rerank",
                "sources": [
                    {
                        "chunk_id": "TOPIC005_S02_C01",
                        "topic_id": "TOPIC005",
                        "breadcrumb": "Khảo cổ > Bàu Dũ",
                        "score": 0.78,
                        "cosine": 0.5,
                        "bm25": 46.5,
                        "rerank": 0.78,
                    }
                ],
                "usage": {"total_tokens": 1100},
            },
            chat.DEMO_CASES[1]["question"]: {
                "answer": "Khẩu súng thần công bằng đồng xuất xứ Hà Lan.",
                "answered": True,
                "model": "gemini-4-hydrogen",
                "retrieval_mode": "hybrid+rerank",
                "sources": [
                    {
                        "chunk_id": "TOPIC013_S05_C01",
                        "topic_id": "TOPIC013",
                        "breadcrumb": "Lịch sử > Súng thần công",
                        "score": 0.99,
                        "cosine": 0.71,
                        "bm25": 250.0,
                        "rerank": 0.99,
                    }
                ],
                "usage": {"total_tokens": 1500},
            },
            chat.DEMO_CASES[2]["question"]: {
                "answer": "Hiện tại tư liệu trưng bày của Bảo tàng Đà Nẵng chưa có thông tin để trả lời câu hỏi này.",
                "answered": False,
                "model": "gemini-4-hydrogen",
                "retrieval_mode": "hybrid+rerank",
                "sources": [],
                "usage": {},
            },
        }
        client = FakeRAGHttpClient(ask_map=ask_map)
        buf = StringIO()
        code = chat.run_demo(client, chat.ChatSessionState(), out=buf)
        self.assertEqual(code, 0)
        self.assertIn("3/3 PASS", buf.getvalue())

    def test_interactive_loop_handles_question_and_exit(self) -> None:
        client = FakeRAGHttpClient()
        state = chat.ChatSessionState(show_sources=True)
        buf = StringIO()
        inputs = iter(["Người xưa tại Bàu Dũ kiếm thức ăn bằng cách nào?", "/exit"])
        with patch("builtins.input", side_effect=lambda _: next(inputs)):
            code = chat.run_interactive(client, state, out=buf)
        self.assertEqual(code, 0)
        output = buf.getvalue()
        self.assertIn("Người cổ tại Bàu Dũ kiếm thức ăn bằng săn bắt và hái lượm.", output)
        self.assertIn("TOPIC005_S02_C01", output)


if __name__ == "__main__":
    unittest.main()
