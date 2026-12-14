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

Trang chủ tải `/api/v1/groups` và `/api/v1/topics`. Chạm một mục để xem mô tả và ảnh từ `/api/v1/topics/{id}` cùng `/api/v1/topics/{id}/assets`. Màn hình **Trợ lý bảo tàng** gọi `POST /api/v1/chat` trên FastAPI backend (`:8002`) → chuyển tiếp sang dịch vụ RAG (`http://rag:8003/ask`) và ghép sẵn tiêu đề + ảnh trưng bày theo `topic_id` để chạm mở thẳng chi tiết chủ đề.

## Quét QR

Mã QR chủ đề có nội dung ví dụ `museum://topic/TOPIC005`. App gửi nội dung tới `/api/v1/qr/resolve`, sau đó mở chi tiết mục. Mã hiện vật đã xuất bản cũng được phân giải; app mở chủ đề chứa hiện vật đó. Các ảnh QR `exhibit-EX01` đến `EX03` trong `docs/qr-samples` là dữ liệu demo cũ, không có trong database nên không dùng để thử API.

Checkpoint mẫu `museum-demo://checkpoint/CP01` vẫn có thể thử bằng [ảnh QR cửa vào](docs/qr-samples/checkpoint-CP01.png). Checkpoint chỉ được kiểm tra cục bộ, không lưu vào PostgreSQL.

---

## Tách biệt dữ liệu hiển thị (`Dataset/`) và hệ thống RAG (`rag/`)

- **`Dataset/`**: Chỉ lưu **ảnh gốc trưng bày** (`topics/`, `shared/`, `unassigned/`) và **metadata danh mục** (`metadata/`) phục vụ PostgreSQL và API hiển thị ảnh cho app Flutter (`GET /api/v1/assets/{id}/file`). Không còn chứa OCR hay dữ liệu RAG.
- **`rag/`**: Hệ thống RAG được tách độc lập khỏi `Dataset/` và `backend/`, sử dụng nguồn raw là **38 file Markdown (`rag/data/raw/TOPIC001.md`–`TOPIC038.md`)**, bỏ hoàn toàn OCR. Toàn bộ chạy trong **Docker**:
  - **PostgreSQL (`db`)**: lưu 294 chunks (`rag_chunks`, có `tsvector` GIN) và chỉ mục ngược BM25 tiếng Việt unigram + bigram (`rag_bm25_postings`, `rag_index_meta`).
  - **Qdrant (`qdrant`, cổng `6333`)**: lưu 294 vector `BAAI/bge-m3` (`1024d`, `Cosine`, `contextual_v1`) trong collection `museum_chunks` (Dashboard: `http://localhost:6333/dashboard`).
  - **RAG Service (`rag`, cổng `8003`)**: container Python nhẹ (`rag/Dockerfile`) phục vụ CLI (`ingest`/`index`/`query`/`ask`/`stats`) và HTTP API (`/health/ready`, `/stats`, `POST /query`, `POST /ask`) tích hợp Gemini (`google-genai`, Interactions API).

```text
rag/
├── Dockerfile                # Image Python 3.12 nhẹ cho service rag (psycopg[binary] + google-genai)
├── requirements.txt          # psycopg[binary]==3.3.6, google-genai==3.9.0
├── scripts/                  # Bộ script vận hành & test chạy trực tiếp trên máy host hoặc trong Docker
│   ├── _runner.py            # Tự động chuyển lệnh sang `docker compose exec rag` khi chạy trên host
│   ├── ingest.py             # Parse rag/data/raw/*.md -> cập nhật chunks vào PostgreSQL
│   ├── index.py              # Build BM25 (PostgreSQL) & đồng bộ vector incremental lên Qdrant
│   ├── rebuild.py            # 1 lệnh trọn gói (ingest -> index -> stats) sau khi sửa/thêm raw .md
│   ├── stats.py              # Kiểm tra nhanh trạng thái raw .md, PostgreSQL BM25, Qdrant & Gemini
│   ├── search.py             # Test nhanh retrieval (BM25 / Dense / Hybrid + Rerank) qua POST /query
│   └── chat.py               # Chat tương tác & smoke-test (--demo) qua POST /ask
├── data/
│   ├── raw/                  # 38 file .md nguồn theo chủ đề (YAML frontmatter + heading ## / ###)
│   ├── index/                # Chỉ giữ cache tạm embeddings.cache.json (gitignored); index & vector chạy trên Postgres + Qdrant
│   └── eval/reports/         # Bộ câu hỏi & báo cáo đánh giá
├── src/
│   ├── config.py             # Đọc biến cấu hình từ .env (POSTGRES_*, QDRANT_*, RAG_*, DUT_AI_*, GEMINI_*)
│   ├── schemas.py            # Dataclasses: MarkdownSection, RawTopicDocument, Chunk, SearchHit, LLMResponse, AskResult
│   ├── ingestion/
│   │   ├── markdown_loader.py # Parse frontmatter + cây heading, gom tóm tắt chủ đề, nhận diện ngôn ngữ
│   │   └── chunker.py        # Heading-Aware Token Chunker (~500 tokens, overlap 80, bảo toàn bullet/câu & breadcrumb)
│   ├── storage/
│   │   ├── postgres_store.py # Lưu rag_chunks + chỉ mục ngược rag_bm25_postings & thực thi Okapi BM25 trực tiếp bằng SQL
│   │   └── qdrant_store.py   # Client REST thuần Python đồng bộ incremental & tìm Cosine vector trên Qdrant
│   ├── clients/
│   │   └── dut_ai.py         # Client DUT AI (/embed, /rerank) có retry exponential backoff
│   ├── retrieval/
│   │   ├── bm25.py           # Tokenizer tiếng Việt (unigram + bigram, có/không dấu) & fallback local BM25
│   │   ├── dense.py          # Format contextual_v1 & fallback local dense index
│   │   └── hybrid.py         # Weighted RRF (Qdrant Cosine + PostgreSQL BM25) + Query LRU cache + Cross-Encoder Rerank
│   ├── generation/
│   │   ├── prompts.py        # System prompt khóa nguồn, phân tách XML, làm sạch văn bản thuần & phát hiện từ chối
│   │   ├── gemini_client.py  # Client Gemini Interactions API (google-genai, mặc định gemini-4-hydrogen, thinking_level=low, store=False)
│   │   └── generator.py      # Pipeline RAGGenerator: Retrieve -> Rerank -> Abstention Gate 2 lớp -> Gemini -> Clean Text
│   ├── server.py             # HTTP server cổng 8003 (/health/live, /health/ready, /stats, POST /query, POST /ask)
│   └── cli.py                # CLI thống nhất: ingest / index / query / ask / stats
└── tests/                    # 43 unit tests độc lập (không gọi mạng thật)
```

### Lệnh chạy RAG & cập nhật dữ liệu raw `.md` (từ thư mục gốc dự án)

```bash
# 1) Khởi động toàn bộ stack (PostgreSQL, Qdrant, Backend FastAPI :8002, RAG :8003)
docker compose up --build -d

# 2) Khi bạn sửa hoặc thêm file trong rag/data/raw/*.md — chạy 1 lệnh đồng bộ trọn gói:
python3 rag/scripts/rebuild.py            # ingest -> BM25 Postgres -> incremental Qdrant -> stats
# Hoặc chạy rời từng bước:
python3 rag/scripts/ingest.py             # chỉ parse .md -> bảng rag_chunks (PostgreSQL)
python3 rag/scripts/index.py              # chỉ build BM25 & đồng bộ vector mới/đổi lên Qdrant
python3 rag/scripts/index.py --bm25-only  # chỉ cập nhật BM25 (không gọi DUT AI)

# 3) Xem trạng thái hệ thống & test tìm kiếm (không tốn quota Gemini)
python3 rag/scripts/stats.py
python3 rag/scripts/search.py --q "sung than cong thanh dien hai" --mode bm25 --top-k 3
python3 rag/scripts/search.py --q "Người xưa tại Bàu Dũ kiếm thức ăn bằng cách nào?" --top-k 3

# 4) Chat thử & smoke-test RAG trực tiếp trên terminal
python3 rag/scripts/chat.py               # Mở giao diện chat tương tác (/help, /sources, /search, /demo)
python3 rag/scripts/chat.py --sources     # Chat kèm hiển thị nguồn & điểm retrieval
python3 rag/scripts/chat.py --demo        # Chạy nhanh 3 câu smoke test (trong + ngoài bảo tàng)
python3 rag/scripts/chat.py --q "Người xưa tại Bàu Dũ kiếm thức ăn bằng cách nào?" --sources

# 5) Test luồng FastAPI Backend (:8002) <-> RAG (:8003) <-> Ảnh PostgreSQL (giống app Flutter gọi)
curl -sS -X POST http://localhost:8002/api/v1/chat \
  -H 'Content-Type: application/json' \
  -d '{"question":"Người xưa tại Bàu Dũ kiếm thức ăn bằng cách nào?"}'

# 6) Chạy toàn bộ unit tests (43 tests RAG trong Docker)
docker compose exec rag python -m unittest discover -s rag/tests -v
```
