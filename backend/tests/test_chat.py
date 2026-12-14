from app.services.rag_client import RAGClientError


def test_chat_bridges_rag_and_joins_topic_photos(context):
    client = context["client"]
    captured = {}

    def fake_rag_asker(base_url, payload, timeout=120.0):
        captured["base_url"] = base_url
        captured["payload"] = payload
        return {
            "question": payload["question"],
            "answer": "Người xưa tại Bàu Dũ sinh sống bằng săn bắt và hái lượm.",
            "answered": True,
            "model": "gemini-4-hydrogen",
            "sources": [
                {
                    "chunk_id": "TOPIC001_S01_C01",
                    "topic_id": "TOPIC001",
                    "topic_title": "Fallback title",
                    "section_title": "Đời sống",
                    "breadcrumb": "Nhóm 1 > Chủ đề 1 > Đời sống",
                    "score": 0.91,
                },
                {
                    "chunk_id": "TOPIC001_S02_C01",
                    "topic_id": "TOPIC001",
                    "topic_title": "Fallback title",
                    "section_title": "Công cụ",
                    "breadcrumb": "Nhóm 1 > Chủ đề 1 > Công cụ",
                    "score": 0.45,
                },
                {
                    "chunk_id": "TOPIC002_S01_C01",
                    "topic_id": "TOPIC002",
                    "topic_title": "Fallback title 2",
                    "section_title": "Giới thiệu",
                    "breadcrumb": "Nhóm 1 > Chủ đề 2",
                    "score": 0.32,
                },
            ],
        }

    client.app.state.rag_asker = fake_rag_asker
    resp = client.post("/api/v1/chat", json={"question": "Người xưa sống thế nào?"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["answered"] is True
    assert body["answer"] == "Người xưa tại Bàu Dũ sinh sống bằng săn bắt và hái lượm."
    assert body["model"] == "gemini-4-hydrogen"
    # Deduplicated by topic_id while preserving highest-scoring chunk per topic
    assert len(body["sources"]) == 2
    assert body["sources"][0]["topic_id"] == "TOPIC001"
    assert body["sources"][0]["chunk_id"] == "TOPIC001_S01_C01"
    assert body["sources"][0]["title"] == "Chủ đề 1"
    assert body["sources"][0]["image_urls"] == ["/api/v1/assets/asset-1/file"]
    assert body["sources"][0]["image_names"] == ["IMG_1.JPG"]
    assert captured["payload"] == {"question": "Người xưa sống thế nào?"}


def test_chat_validates_topic_filter_and_handles_refusal(context):
    client = context["client"]

    # Unknown topic_id rejected before hitting RAG
    resp = client.post("/api/v1/chat", json={"question": "Chi tiết?", "topic_id": "TOPIC999"})
    assert resp.status_code == 404

    captured = {}

    def fake_refusal(base_url, payload, timeout=120.0):
        captured["payload"] = payload
        return {
            "question": payload["question"],
            "answer": "Hiện tại tư liệu trưng bày của Bảo tàng Đà Nẵng chưa có thông tin để trả lời câu hỏi này.",
            "answered": False,
            "model": "gemini-4-hydrogen",
            "sources": [{"chunk_id": "TOPIC001_S01_C01", "topic_id": "TOPIC001"}],
        }

    client.app.state.rag_asker = fake_refusal
    resp = client.post("/api/v1/chat", json={"question": "Thời tiết hôm nay?", "topic_id": "TOPIC001"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["answered"] is False
    assert body["sources"] == []
    assert captured["payload"]["topic_id"] == "TOPIC001"


def test_chat_maps_rag_upstream_errors(context):
    client = context["client"]

    def fake_unavailable(base_url, payload, timeout=120.0):
        raise RAGClientError(503, "Không kết nối được tới dịch vụ RAG nội bộ.")

    client.app.state.rag_asker = fake_unavailable
    resp = client.post("/api/v1/chat", json={"question": "Thành Điện Hải ở đâu?"})
    assert resp.status_code == 503
    assert "RAG" in resp.json()["detail"]

    def fake_timeout(base_url, payload, timeout=120.0):
        raise RAGClientError(504, "Trợ lý AI phản hồi quá lâu, vui lòng thử lại.")

    client.app.state.rag_asker = fake_timeout
    resp = client.post("/api/v1/chat", json={"question": "Thành Điện Hải ở đâu?"})
    assert resp.status_code == 504
