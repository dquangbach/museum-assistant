# Museum Guide App

Ứng dụng Flutter hỗ trợ tham quan Bảo tàng Đà Nẵng. Danh mục nhóm, mục trưng bày, mô tả và ảnh được tải từ FastAPI/PostgreSQL. Checkpoint xác nhận vị trí vẫn là dữ liệu mẫu trên điện thoại; chưa có sơ đồ chỉ đường thật.

## Chạy backend

Mở Docker Desktop hoặc OrbStack, sau đó từ thư mục gốc dự án:

```bash
docker compose up --build -d
docker compose exec api python -m scripts.import_dataset
```

API mặc định ở `http://localhost:8002`; kiểm tra `http://localhost:8002/health/ready`. Xem [backend/README.md](backend/README.md) để biết thêm về database và import dữ liệu.

## Chạy Flutter

Trên iOS Simulator, `localhost` là máy chạy backend:

```bash
flutter pub get
flutter run -d <IOS_SIMULATOR_ID>
```

Trên iPhone thật, dùng IP LAN của máy chạy backend. Cả iPhone và máy chủ cần ở cùng mạng; thay `IP_CUA_MAY` bằng địa chỉ thật (có thể xem bằng `ipconfig getifaddr en0` trên Mac):

```bash
flutter run -d 00008020-001D045001D8002E --dart-define=API_BASE_URL=http://IP_CUA_MAY:8002
```

Trên Android Emulator, dùng `--dart-define=API_BASE_URL=http://10.0.2.2:8002`. Khi đưa backend lên cloud, dùng URL HTTPS thay cho HTTP LAN. Bản Android debug/profile cho phép HTTP nội bộ; bản release cần HTTPS. Khi iOS hỏi quyền Mạng cục bộ và Camera, hãy cho phép để tải dữ liệu và quét QR.

Trang chủ tải `/api/v1/groups` và `/api/v1/topics`. Chạm một mục để xem mô tả và ảnh từ `/api/v1/topics/{id}` cùng `/api/v1/topics/{id}/assets`.

## Quét QR

Mã QR chủ đề có nội dung ví dụ `museum://topic/TOPIC005`. App gửi nội dung tới `/api/v1/qr/resolve`, sau đó mở chi tiết mục. Mã hiện vật đã xuất bản cũng được phân giải; app mở chủ đề chứa hiện vật đó. Các ảnh QR `exhibit-EX01` đến `EX03` trong `docs/qr-samples` là dữ liệu demo cũ, không có trong database nên không dùng để thử API.

Checkpoint mẫu `museum-demo://checkpoint/CP01` vẫn có thể thử bằng [ảnh QR cửa vào](docs/qr-samples/checkpoint-CP01.png). Checkpoint chỉ được kiểm tra cục bộ, không lưu vào PostgreSQL.

---

## Cấu trúc thư mục phần RAG

Hệ thống RAG của dự án gồm 3 phần chính: kho tư liệu (`Dataset/`), dịch vụ/script xử lý phía backend (`backend/`), và giao diện hỏi đáp trên ứng dụng di động (`lib/`).

```text
museum-assistant/
├── .env / .env.example                       # Cấu hình API key (Gemini, DUT AI) và tham số RAG (chunk size, overlap, hybrid alpha, threshold)
├── compose.yaml                              # Mount Dataset/:ro vào /data/Dataset và truyền biến RAG_* vào container api
├── Dataset/
│   ├── metadata/                             # Nguồn chuẩn 5 nhóm, 38 chủ đề, 236 ảnh (groups, topics, assets, topic_assets.json) — KHÔNG sửa tay ngoài luồng chuẩn
│   ├── topics/                               # Ảnh gốc trưng bày theo 5 nhóm / 38 chủ đề (235 ảnh đã gán)
│   ├── unassigned/                           # Ảnh chưa gán chủ đề (IMG_8991.JPG — không đưa vào RAG)
│   ├── ocr/                                  # Kết quả OCR Tesseract thô (draft_documents.json, records/, review_queue.json) — chỉ để đối chiếu
│   ├── review/                               # Hồ sơ rà soát theo tài liệu và checklist từng chủ đề (TOPIC001.md..TOPIC038.md)
│   ├── curated/
│   │   ├── topics/TOPIC001.json..TOPIC038.json # Dữ liệu biên tập sạch từng chủ đề (xem ảnh gốc + tra cứu lịch sử)
│   │   └── documents.json                    # Kho tài liệu đã xác minh hợp nhất (122 tài liệu verified, gồm DOC001–DOC004 + CUR_TOPIC*)
│   ├── processed/
│   │   ├── chunks.json                       # 240 chunks từ tài liệu verified (~500 tokens/chunk, overlap 80) — NGUỒN CHÍNH cho /api/v1/chat
│   │   ├── verified_embeddings.json          # 240 vector BAAI/bge-m3 (1024 chiều, contextual_v1) khớp SHA-256 với chunks.json
│   │   ├── verified_embeddings.cache.json    # Cache vector theo (model, embedded_field) để tái sử dụng khi rebuild
│   │   ├── review_chunks.json                # Chỉ mục đối chiếu gồm cả bản nháp OCR chưa duyệt (KHÔNG dùng cho khách)
│   │   └── catalog_chunks.json               # Metadata 38 chủ đề ở trạng thái needs_review (chỉ tra cứu đối chiếu)
│   └── evaluation/
│       ├── questions.json                    # Bộ 10 câu hỏi đánh giá (TOPIC005: 7 có đáp án, 3 không có đáp án)
│       ├── questions_expanded.json           # Bộ 10 câu hỏi mở rộng đa chủ đề (gồm cả truy vấn không dấu và không có đáp án)
│       └── retrieval_comparison_*.json       # Báo cáo định lượng Hit@1 / Hit@3 theo timestamp UTC
├── backend/
│   ├── app/
│   │   ├── core/config.py                    # Settings đọc biến môi trường (GEMINI_*, DUT_AI_*, RAG_*)
│   │   ├── api/chat.py                       # Endpoint công khai POST /api/v1/chat (kiểm tra key, gọi answer_question)
│   │   └── services/rag/
│   │       ├── ingestion.py                  # Token-based chunking (500 tokens, overlap 80), gắn topic_title/group_title/token_count
│   │       ├── dut_client.py                 # HTTP client gọi DUT AI (/embed, /rerank) có retry exponential backoff
│   │       ├── retrieval.py                  # Keyword baseline + BM25 tiếng Việt hỗ trợ cả có dấu & không dấu (fold_vietnamese)
│   │       ├── vector_retrieval.py           # Contextual embedding builder, Hybrid RRF (Dense + BM25), Query LRU cache, Reranker kèm tiêu đề
│   │       └── answer.py                     # Điều phối RAG online: cache VectorRetriever, lọc ngưỡng rerank, gọi Gemini sinh câu trả lời có trích dẫn
│   ├── scripts/
│   │   ├── check_knowledge.py                # Kiểm tra toàn vẹn mapping ảnh/chủ đề và ranh giới verified-only
│   │   ├── build_embeddings.py               # Tạo chỉ mục verified_embeddings.json (ghi atomic, resume từ cache)
│   │   ├── evaluate_retrieval.py             # Đánh giá baseline từ khóa trên questions.json
│   │   ├── evaluate_vector_retrieval.py      # So sánh định lượng keyword vs embedding vs hybrid vs reranking
│   │   ├── ocr_dataset.py                    # Chạy OCR cục bộ bằng Tesseract (tạo bản nháp)
│   │   ├── export_review.py                  # Xuất checklist và file JSON biên tập ra Dataset/review/
│   │   └── import_reviewed.py                # Kiểm duyệt và nhập tài liệu biên tập vào curated/documents.json
│   └── tests/
│       ├── test_chat.py                      # Test endpoint /api/v1/chat và logic answer_question (dùng mock/FakeDUTClient)
│       └── rag/
│           ├── test_pipeline.py              # Unit test ingestion, token chunking, overlap, .env, BM25 không dấu, validation
│           └── test_vector_retrieval.py      # Unit test contextual embedding, hybrid RRF, rerank, cache isolation, retry DUTClient
└── lib/
    ├── data/museum_api.dart                  # Gọi POST /api/v1/chat từ Flutter
    └── screens/chat_screen.dart              # Giao diện trò chuyện với trợ lý bảo tàng
```

---

## Kiến trúc tổng thể của hệ thống RAG

Hệ thống được tách chặt chẽ thành **2 luồng độc lập** với nguyên tắc cốt lõi là **Verified-Only Boundary**: API công khai `/api/v1/chat` chỉ truy xuất từ `chunks.json` + `verified_embeddings.json` (`review_status == "verified"`), không trộn OCR thô hay metadata chưa duyệt.

```mermaid
flowchart TB
    subgraph Offline["1. Luồng Offline (Xây dựng kho tri thức & chỉ mục)"]
        A["Ảnh trưng bày gốc (236 ảnh / 38 chủ đề)<br/>+ Tra cứu nguồn lịch sử"] --> B["Dataset/curated/topics/*.json<br/>→ Dataset/curated/documents.json<br/>(122 tài liệu verified)"]
        B --> C["ingestion.py<br/>Token Chunking (500 tokens, overlap 80)<br/>+ gắn topic_title, group_title"]
        C --> D["Dataset/processed/chunks.json<br/>(240 chunks)"]
        D --> E["build_embeddings.py<br/>Contextual text (contextual_v1)<br/>→ DUT AI /embed (BAAI/bge-m3, 1024d)"]
        E --> F["Dataset/processed/verified_embeddings.json<br/>+ .cache.json"]
    end

    subgraph Online["2. Luồng Online (Hỏi đáp thời gian thực)"]
        U["Flutter ChatScreen / Client<br/>POST /api/v1/chat (question, topic_id?)"] --> API["backend/app/api/chat.py<br/>Validate input & API keys"]
        API --> RET["VectorRetriever (cached theo mtime/size)<br/>Query LRU Cache (256)"]
        F -. "Nạp & kiểm tra SHA-256" .-> RET
        D -. "Nạp chunks verified" .-> RET
        RET --> DENSE["Dense Search<br/>Cosine Similarity (BAAI/bge-m3)"]
        RET --> BM25["Lexical Search<br/>BM25 tiếng Việt (có dấu + không dấu)"]
        DENSE --> RRF["Weighted RRF Fusion<br/>(RAG_HYBRID_ALPHA=0.7)<br/>→ Top 10 ứng viên"]
        BM25 --> RRF
        RRF --> RERANK["DUT AI /rerank (Cross-Encoder)<br/>Gửi title + text → Top 3"]
        RERANK --> GATE{"score >= RAG_MIN_RERANK_SCORE<br/>(0.05)?"}
        GATE -- "Không" --> NOEV["Trả NO_EVIDENCE<br/>(answered: false, không gọi Gemini)"]
        GATE -- "Có" --> LLM["Google Gemini (google-genai)<br/>system_instruction + temperature=0.2<br/>Chỉ dùng ngữ cảnh + trích dẫn [chunk_id]"]
        LLM --> RESP["JSON Response<br/>{answer, answered, sources}"]
    end
```

### Các kỹ thuật chính đang áp dụng
1. **Token-based Chunking cấu hình qua `.env`** ([ingestion.py](backend/app/services/rag/ingestion.py)):
   - Tự động gộp dòng tiêu đề ngắn với đoạn ngay sau, gom đoạn/câu không vượt `RAG_CHUNK_SIZE_TOKENS` (`500` tokens) và giữ câu gối đầu `RAG_CHUNK_OVERLAP_TOKENS` (`80` tokens) để không đứt mạch ngữ cảnh.
2. **Contextual Embedding (`contextual_v1`)** ([vector_retrieval.py](backend/app/services/rag/vector_retrieval.py), [build_embeddings.py](backend/scripts/build_embeddings.py)):
   - Trước khi đưa vào `BAAI/bge-m3`, mỗi đoạn được bọc ngữ cảnh `Chủ đề / Nhóm / Tiêu đề / Nội dung`, giúp vector không bị mất ngữ cảnh ở các đoạn ngắn. Cache `.cache.json` tách riêng theo `(model, embedded_field)`.
3. **Hybrid Retrieval (Dense + BM25 tiếng Việt) + Cross-Encoder Reranking**:
   - Kết hợp tìm kiếm ngữ nghĩa (`BAAI/bge-m3`) với `bm25_search_chunks` (hỗ trợ cả tiếng Việt có dấu và không dấu qua `fold_vietnamese()`, ưu tiên trọng số tiêu đề) bằng **Weighted Reciprocal Rank Fusion (RRF)** để bắt tốt cả câu hỏi diễn giải lẫn tên riêng, năm tháng, câu gõ không dấu.
   - 10 ứng viên đầu tiên được gửi kèm `title\ntext` sang DUT AI `/rerank` để chọn 3 đoạn tốt nhất.
4. **Chống bịa đặt (Grounding) & Chịu lỗi (Resilience)**:
   - Lọc ngưỡng `RAG_MIN_RERANK_SCORE` (`0.05`) trước khi gọi Gemini; dùng `GenerateContentConfig(system_instruction=..., temperature=0.2, max_output_tokens=700)`.
   - `DUTClient` tự retry tối đa 3 lần với exponential backoff khi gặp lỗi tạm thời (`429/502/503/504`, timeout/mạng). `VectorRetriever` được cache theo `(mtime_ns, size)` để không phải đọc lại JSON trên mỗi request.

### Biến môi trường RAG trong `.env`

| Biến | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `DUT_AI_API_KEY` | *(bắt buộc)* | API key dịch vụ embedding/reranking DUT AI |
| `DUT_AI_BASE_URL` | `https://textembedding.dutai.io.vn` | Endpoint gốc DUT AI (tự chuẩn hóa bỏ `/v1`) |
| `GEMINI_API_KEY` | *(bắt buộc)* | API key Google Gemini để sinh câu trả lời |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | Model Gemini mặc định |
| `RAG_CHUNK_SIZE_TOKENS` | `500` | Kích thước tối đa mỗi chunk (tính theo token) |
| `RAG_CHUNK_OVERLAP_TOKENS` | `80` | Số token gối đầu giữa 2 chunk liên tiếp |
| `RAG_EMBEDDING_INCLUDE_CONTEXT` | `true` | Bật `contextual_v1` (gắn Chủ đề/Nhóm/Tiêu đề khi embed) |
| `RAG_HYBRID_ALPHA` | `0.7` | Trọng số Dense trong Weighted RRF (`1.0` = thuần vector) |
| `RAG_MIN_RERANK_SCORE` | `0.05` | Ngưỡng điểm rerank tối thiểu trước khi gọi Gemini |

---

## Các script vận hành, kiểm thử & đánh giá RAG

Tất cả các lệnh Python bên dưới chạy từ thư mục `backend/` (trừ lệnh `docker compose` chạy từ thư mục gốc dự án).

### 1. Chạy Unit Tests & Kiểm tra toàn vẹn dữ liệu (không tốn quota, không gọi mạng)

```bash
cd backend

# 1) Kiểm tra toàn vẹn ánh xạ ảnh/chủ đề và ranh giới verified-only
python3 -m scripts.check_knowledge

# 2) Chạy toàn bộ unit test RAG (ingestion, BM25, contextual embedding, hybrid RRF, rerank, retry)
python3 -m unittest discover -s tests/rag -v

# 3) Chạy test logic answer_question trực tiếp (khi máy host chưa cài pytest/fastapi)
python3 -c '
import tempfile
from pathlib import Path
from tests.test_chat import test_answer_uses_only_verified_chunks_and_returns_backend_sources
with tempfile.TemporaryDirectory() as d:
    test_answer_uses_only_verified_chunks_and_returns_backend_sources(Path(d))
print("PASS")
'
```

Chạy đầy đủ toàn bộ test suite (`pytest`, bao gồm `test_chat.py` với FastAPI `TestClient` và `test_backend.py`) trong virtualenv cài `requirements-dev.txt` hoặc trong Docker:

```bash
# Nếu dùng virtualenv cục bộ trong backend/
cd backend
pip install -r requirements-dev.txt
pytest -q

# Hoặc chạy trong Docker container (từ thư mục gốc dự án)
docker compose exec api pytest -q
```

### 2. Tái tạo Chunk & Embedding (chạy khi cập nhật dữ liệu hoặc đổi `.env`)

```bash
cd backend

# Tạo lại Dataset/processed/chunks.json (đọc RAG_CHUNK_SIZE_TOKENS & RAG_CHUNK_OVERLAP_TOKENS từ .env)
python3 -m app.services.rag.ingestion

# (Tùy chọn) Tạo lại chỉ mục đối chiếu OCR chưa duyệt và metadata 38 chủ đề
python3 -m app.services.rag.ingestion --review
python3 -m app.services.rag.ingestion --catalog

# Tạo lại Dataset/processed/verified_embeddings.json qua DUT AI (dùng --force khi ghi đè chỉ mục cũ)
python3 -m scripts.build_embeddings --force
```

### 3. Test truy xuất trực tiếp qua CLI

```bash
cd backend

# Kiểm tra truy xuất Hybrid (Dense + BM25) + Reranking qua DUT AI
python3 -m app.services.rag.vector_retrieval --candidate-k 10 --query "Súng thần công Thành Điện Hải"

# Kiểm tra câu hỏi gõ không dấu tiếng Việt
python3 -m app.services.rag.vector_retrieval --candidate-k 10 --query "me nhu bay dung si thanh khe"

# Lọc trong một chủ đề cụ thể hoặc tắt rerank / chạy thuần vector để so sánh
python3 -m app.services.rag.vector_retrieval --topic TOPIC005 --query "Người cổ Bàu Dũ sinh sống bằng gì?"
python3 -m app.services.rag.vector_retrieval --dense-only --no-rerank --query "Văn hóa Sa Huỳnh"

# Kiểm tra baseline tìm kiếm từ khóa cục bộ (không gọi DUT AI)
python3 -m app.services.rag.retrieval --query "Thành Điện Hải" --top-k 3
```

### 4. Đánh giá định lượng (Hit@1 / Hit@3)

```bash
cd backend

# Baseline từ khóa trên Dataset/evaluation/questions.json
python3 -m scripts.evaluate_retrieval

# So sánh keyword vs embedding vs hybrid vs reranking trên bộ chuẩn (TOPIC005)
python3 -m scripts.evaluate_vector_retrieval

# So sánh trên bộ câu hỏi mở rộng đa chủ đề (gồm truy vấn không dấu và không có đáp án)
python3 -m scripts.evaluate_vector_retrieval \
  --questions Dataset/evaluation/questions_expanded.json \
  --candidate-k 10
```

Báo cáo chi tiết (kèm điểm cosine, BM25 và rerank của từng câu) được lưu tự động vào `Dataset/evaluation/retrieval_comparison_<UTC_TIMESTAMP>.json`.

### 5. Test End-to-End API `/api/v1/chat`

Sau khi khởi động backend bằng `docker compose up --build -d api` (từ thư mục gốc dự án):

```bash
# Hỏi trên toàn bộ kho tư liệu đã xác minh
curl -sS -X POST http://localhost:8002/api/v1/chat \
  -H 'Content-Type: application/json' \
  -d '{"question":"Súng thần công tại khu trưng bày 1858-1860 được phát hiện ở đâu?"}'

# Hỏi có lọc theo chủ đề cụ thể
curl -sS -X POST http://localhost:8002/api/v1/chat \
  -H 'Content-Type: application/json' \
  -d '{"question":"Người cổ Bàu Dũ sinh sống bằng gì?","topic_id":"TOPIC005"}'
```

Xem thêm chi tiết vận hành database/backend tại [backend/README.md](backend/README.md) và tài liệu chuyên sâu trong [docs/rag-workflow.md](docs/rag-workflow.md), [docs/dut-vector-retrieval.md](docs/dut-vector-retrieval.md).
