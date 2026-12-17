# AGENTS.md — Persistent Cross-Agent Memory

Single shared source of project instructions and persistent memory between **Codex** and **Antigravity**. Do not create additional memory files or directories.

## Cross-Agent Memory Protocol

### Session Recovery
Before implementing any task:
1. Read `AGENTS.md`.
2. Check `git status` and relevant source files.
3. Recover the current project context.
4. Resume unfinished work without repeating completed tasks.

When the user says `"continue"`, `"resume"`, or `"tiếp tục"`, automatically resume from the **Last Checkpoint** below.

### Continuous Checkpointing
Update `AGENTS.md` at all of the following points (do not wait until the end of the session):
- Before starting a significant task.
- After completing each significant implementation step.
- After modifying important files.
- After running tests.
- When encountering errors or blockers.
- Before ending a coding session.

Always record: timestamp, current agent, progress, test results, and exact next action.

### Memory Rules
- Keep `AGENTS.md` concise and up to date; replace outdated progress instead of accumulating history.
- Preserve permanent instructions (`Requirements & Constraints`, `Coding Conventions`, `Cross-Agent Memory Protocol`).
- Never fabricate progress or test results; treat actual source code as the source of truth.
- Never store credentials, tokens, or API keys in `AGENTS.md`.
- Do not commit or push without explicit user authorization.
- Do not modify project files for simple informational questions.

---

## Project Overview

**Museum Guide App (`museum-assistant`)** — Hệ thống hướng dẫn tham quan Bảo tàng Đà Nẵng gồm:
1. **Ứng dụng di động Flutter (`lib/`)**
2. **Backend Catalog/Media/QR (`backend/`)**: FastAPI + SQLAlchemy + Alembic + PostgreSQL (`api`, cổng `8002`) phục vụ danh mục 5 nhóm, 38 chủ đề, 236 ảnh gốc (`Dataset/`) và hiện vật xuất bản.
3. **Hệ thống RAG độc lập chạy trong Docker (`rag/`)**: Tách hoàn toàn khỏi `Dataset/` và `backend/`, sử dụng nguồn raw là **38 file Markdown (`rag/data/raw/TOPIC001.md`–`TOPIC038.md`)**, bỏ hoàn toàn OCR. Toàn bộ **chunks & chỉ mục BM25 tiếng Việt** lưu trong **PostgreSQL (`db`)**, toàn bộ **vector `BAAI/bge-m3` (1024d, `contextual_v1`)** lưu trong **Qdrant (`qdrant`, cổng `6333`)**, và phục vụ qua container **`rag` (cổng `8003`)**.

---

## Architecture & Tech Stack

- **Mobile App (Flutter / Dart)**: `lib/` (`museum_api.dart`, `home_screen.dart`, `exhibit_detail_screen.dart`, `chat_screen.dart`, `qr_scanner_screen.dart`, `navigation_screen.dart`, `location_picker_screen.dart`).
- **Docker Stack (`docker-compose.yml`)**:
  - `db` (`postgres:17-alpine`, volume `postgres_data`): lưu cả bảng Catalog/Exhibits (`backend/`) và bảng RAG (`rag_chunks`, `rag_bm25_postings`, `rag_index_meta`).
  - `qdrant` (`qdrant/qdrant:v1.13.4`, volume `qdrant_data`, port `6333`): lưu collection `museum_chunks` (`1024d`, `Cosine`, payload index `topic_id`, `group_id`, `chunk_id`).
  - `migrate` + `api` (`backend/`, port `8002` -> `8000`, mount `./Dataset:/data/Dataset:ro`): phục vụ Catalog/Media/QR/Exhibits và endpoint FastAPI `POST /api/v1/chat` gọi sang `http://rag:8003/ask` rồi join tiêu đề & ảnh thật từ PostgreSQL theo `topic_id`.
  - `rag` (`rag/Dockerfile`, port `8003` -> `8003`, mount `./rag/data/raw:/app/rag/data/raw:ro` và `./rag/data/index:/app/rag/data/index`): chạy `rag/src/server.py` (`/health/live`, `/health/ready`, `/stats`, `POST /query`, `POST /ask`) và CLI `rag/src/cli.py`.
- **Media & Catalog Dataset (`Dataset/`)**:
  - Giữ nguyên 236 ảnh gốc (`topics/`, `shared/IMG_9035.JPG`, `unassigned/IMG_8991.JPG`) và `metadata/{groups,topics,assets,topic_assets,...}.json`.
- **Standalone RAG (`rag/`, chỉ phụ thuộc `psycopg[binary]==3.3.6` và `google-genai==3.9.0`)**:
  - `rag/data/raw/`: 38 file `.md` (`TOPIC001.md`–`TOPIC038.md`, ~84.279 từ).
  - `rag/data/index/`: chỉ giữ `embeddings.cache.json` (gitignored, seed cache tùy chọn); đã xóa các file JSON index local (`chunks.json`, `bm25_index.json`, `embeddings.json`).
  - `rag/scripts/`: bộ script vận hành & test chạy trực tiếp trên host Mac (tự chuyển qua `docker compose exec rag` khi cần) hoặc trong container: `_runner.py`, `ingest.py`, `index.py`, `rebuild.py` (1 lệnh đồng bộ trọn gói sau khi sửa raw `.md`), `stats.py`, `search.py`, `chat.py`.
  - `rag/src/{config,schemas,cli,server}.py`, `rag/src/ingestion/{markdown_loader,chunker}.py`, `rag/src/storage/{postgres_store,qdrant_store}.py`, `rag/src/clients/dut_ai.py`, `rag/src/retrieval/{bm25,dense,hybrid}.py`, `rag/src/generation/{prompts,gemini_client,generator}.py`.
  - `rag/tests/{test_ingestion,test_bm25,test_hybrid,test_stores,test_generation,test_chat_cli,test_scripts}.py`.

---

## Requirements & Constraints

- **Metadata & raw image integrity**: Tuyệt đối không xóa/di chuyển `Dataset/metadata/*`, `Dataset/topics/`, `Dataset/shared/IMG_9035.JPG`, `Dataset/unassigned/IMG_8991.JPG`.
- **RAG separation**: Nguồn raw của RAG chỉ là file `.md` trong `rag/data/raw/`, liên kết với Catalog/Media qua `group_id`/`topic_id` (không OCR, không ảnh raw trong `rag/`).
- **Minimal dependencies**: `rag/requirements.txt` chỉ cài `psycopg[binary]==3.3.6` và `google-genai==3.9.0`; Qdrant client, DUT AI client và HTTP server đều dùng Python standard library.
- **Secrets**: Không commit `.env` hoặc đưa `GEMINI_API_KEY`, `DUT_AI_API_KEY`, `ADMIN_API_KEY`, `QDRANT_API_KEY` vào code, Flutter hay `AGENTS.md`.
- **Git hygiene**: Không commit hoặc push khi chưa được người dùng cho phép.

---

## Coding Conventions

- Vận hành RAG trong Docker từ gốc repo: `docker compose exec rag python -m rag.src.cli {ingest|index|query|ask|stats}` và `docker compose exec rag python -m unittest discover -s rag/tests -v`.
- Unit tests trong `rag/tests/` dùng `FakeConnection`, `FakeClient`, `patch.object` và `tempfile.TemporaryDirectory()`, chạy offline không tốn quota và không phụ thuộc DB/Qdrant thật.

---

## Technical Decisions

1. **PostgreSQL làm kho Chunks + Inverted Index BM25 (`rag/src/storage/postgres_store.py`)**:
   - Tạo schema độc lập (`rag_chunks` có GIN `tsvector`, `rag_bm25_postings`, `rag_index_meta`) để không ảnh hưởng Alembic migration của `backend/`.
   - Dùng `COPY` bulk-insert `275.251` postings (`bm25_vi_v2`: unigram + syllable bigram `2.0x`, có dấu & không dấu) vào PostgreSQL và chấm điểm Okapi BM25 trực tiếp bằng SQL (khớp 6 chữ số thập phân với bản local).
2. **Qdrant làm Vector Database (`rag/src/storage/qdrant_store.py`)**:
   - Collection `museum_chunks` (`1024d`, `Cosine`) kèm keyword payload index (`topic_id`, `group_id`, `chunk_id`); ánh xạ `chunk_id` sang UUID5 cố định để upsert idempotent.
   - Đồng bộ incremental dựa theo `(text_sha256, embedded_field)` lưu trên Qdrant + tái sử dụng `embeddings.cache.json` nếu có, tự xóa point cũ không còn trong PostgreSQL. Khi tìm kiếm trên Qdrant, hydrate đầy đủ text/metadata từ `rag_chunks` của PostgreSQL.
3. **Hybrid Weighted RRF + Rerank + HTTP Service (`hybrid.py`, `server.py`)**:
   - Kết hợp điểm Qdrant Cosine + PostgreSQL BM25 qua Weighted RRF (`RAG_HYBRID_ALPHA=0.7`), Query LRU cache (256), gửi `breadcrumb\ntext` sang DUT AI `/rerank`.
   - Container `rag` chạy `rag/src/server.py` (cổng `8003`) với `/health/live`, `/health/ready`, `/stats`, `POST /query`, `POST /ask`.
4. **Generation với Gemini Interactions API (`rag/src/generation/`)**:
   - Dùng SDK chính thức `google-genai==3.9.0` gọi `client.interactions.create(...)` (v1), mặc định `gemini-4-hydrogen`, `thinking_level="low"`, `max_output_tokens=2048`, `store=False`, không truyền tham số sampling deprecated (`temperature`/`top_p`/`top_k`).
   - Prompt `museum_clean_v1`: định vai thuyết minh viên Bảo tàng Đà Nẵng, khóa nguồn nghiêm ngặt theo thẻ XML (`<context>/<passage>/<question>`, escape XML chống prompt injection, ẩn `chunk_id`), đầu ra văn bản thuần sạch không chèn trích dẫn rườm rà và không Markdown, kết hợp hậu xử lý `clean_answer_text` + cơ chế từ chối 2 lớp (Pre-LLM ngưỡng `RAG_MIN_RERANK_SCORE` + Post-LLM `is_refusal_answer`). Thông tin `sources` (`topic_id`, `chunk_id`, `breadcrumb`, `score`) trả riêng trong JSON để `backend/` ghép ảnh.
   - Cơ chế fallback tự động (`bm25_fallback` / `hybrid_fallback` trong `RAGGenerator.ask`): khi chế độ `hybrid` gặp lỗi tạm thời từ DUT AI (như Cloudflare HTTP 530), tự động chuyển sang PostgreSQL BM25 cục bộ để chat không bị gián đoạn.
5. **FastAPI Backend Bridge & Flutter Chat (`backend/` + `lib/`)**:
   - `backend/app/services/rag_client.py` (thuần stdlib, bỏ proxy nội bộ cho host `rag`/`localhost`) + `backend/app/schemas/chat.py` + `backend/app/api/chat.py` (`POST /api/v1/chat`) nối FastAPI (`:8002`) sang `http://rag:8003/ask`, khử trùng lặp nguồn theo `topic_id` và join 2 truy vấn batch lấy `Topic.title` + tối đa 4 ảnh trưng bày (`/api/v1/assets/{id}/file`) từ PostgreSQL.
   - Flutter `lib/data/museum_api.dart` (tăng timeout chat lên 120s, thêm `topicId`, `sectionTitle`, `imageUrls`, `assetFileUrl`) & `lib/screens/chat_screen.dart` (hiển thị câu trả lời văn bản sạch + thẻ "Chủ đề liên quan" kèm ảnh thu nhỏ có thể chạm mở thẳng `TopicDetailScreen`, ẩn mã kỹ thuật `chunk_id`/`IMG_`).

---

## Completed Tasks

- Xóa sạch RAG/OCR cũ, giữ nguyên toàn vẹn 236 ảnh raw + metadata trong `Dataset/`.
- Triển khai tầng Markdown Ingestion (~500 tokens, overlap 80), BM25 v2 (unigram + bigram có/không dấu), Contextual Embedding (`BAAI/bge-m3`, `contextual_v1`) và Hybrid RRF + Rerank.
- Đưa toàn bộ chunks & BM25 inverted index vào **PostgreSQL (`db`)**, đưa toàn bộ 294 vector vào **Qdrant (`qdrant`)**, đóng gói container **`rag`** (`rag/Dockerfile`, `rag/src/server.py`) và chạy toàn bộ stack trong **Docker Compose** (`docker-compose.yml`, đã đổi tên từ `compose.yaml`, OrbStack).
- Nạp 38 file `.md` → 294 chunks + 275.251 postings BM25 vào PostgreSQL và 294 vector vào Qdrant (`api=0`, tái sử dụng 294/294 vector từ seed cache), xóa các file JSON index cũ ở `rag/data/index/`.
- Xác minh toàn bộ 4 container healthy (`db`, `qdrant`, `api`, `rag`), triển khai tầng Generation (`rag/src/generation/`) dùng Gemini Interactions API (`google-genai==3.9.0`, `gemini-4-hydrogen`, prompt `museum_clean_v1`, có `bm25_fallback`), thêm `POST /ask`, CLI `ask` và đầy đủ bộ script `rag/scripts/{_runner,ingest,index,rebuild,stats,search,chat}.py`.
- Nối RAG qua FastAPI `backend/` (`POST /api/v1/chat`, join `Topic` + ảnh từ PostgreSQL theo `topic_id`) và cập nhật Flutter (`lib/data/museum_api.dart`, `lib/screens/chat_screen.dart`) hiển thị text sạch + thẻ chủ đề liên quan có ảnh chạm mở chi tiết; pass 43/43 RAG tests, 12/12 backend pytest, 5/5 Flutter tests và xác minh live end-to-end.

---

## Current Task

- Đã tối ưu latency RAG: 5 ứng viên, rerank preview tối đa 1200 ký tự, RAG_USE_RERANK để bật/tắt trên HTTP và CLI chính, timeout Gemini 30s, tắt retry SDK và tối đa 2 lần gọi ở wrapper chia ngân sách timeout còn lại. Docker RAG trên Mac đã build/apply. Model hiện tại của người dùng gemini-2.5-flash-lite trả HTTP 404 qua Interactions; đang chờ lựa chọn model, chưa đổi cấu hình model.

---

## Modified Files

- **Created (`rag/`)**: `rag/Dockerfile`, `rag/requirements.txt`, `rag/__init__.py`, `rag/scripts/{__init__,_runner,ingest,index,rebuild,stats,search,chat}.py`, `rag/src/{__init__,config,schemas,cli,server}.py`, `rag/src/ingestion/{__init__,markdown_loader,chunker}.py`, `rag/src/storage/{__init__,postgres_store,qdrant_store}.py`, `rag/src/clients/{__init__,dut_ai}.py`, `rag/src/retrieval/{__init__,bm25,dense,hybrid}.py`, `rag/src/generation/{__init__,prompts,gemini_client,generator}.py`, `rag/tests/{__init__,test_ingestion,test_bm25,test_hybrid,test_stores,test_generation,test_chat_cli,test_scripts}.py`
- **Created (`backend/`)**: `backend/app/schemas/chat.py`, `backend/app/services/rag_client.py`, `backend/app/api/chat.py`, `backend/tests/test_chat.py`
- **Removed superseded local indices**: `rag/data/index/{chunks.json,bm25_index.json,embeddings.json}` (giữ `embeddings.cache.json` gitignored)
- **Renamed**: `compose.yaml` → `docker-compose.yml`
- **Updated**: `docker-compose.yml`, `.env` (local, gitignored), `.env.example`, `backend/.env.example`, `backend/app/core/config.py`, `backend/app/main.py`, `lib/data/museum_api.dart`, `lib/screens/chat_screen.dart`, `test/museum_api_test.dart`, `test/widget_test.dart`, `README.md`, `AGENTS.md`

---

## Known Issues & Blockers

- Bộ đánh giá tự động (`rag/data/eval/questions.json`) chưa được tạo.
- Server DUT AI (`textembedding.dutai.io.vn`) đôi khi có lúc chập chờn (đã ghi nhận Cloudflare HTTP 530); tầng `RAGGenerator` đã có tự động fallback sang PostgreSQL BM25 (`bm25_fallback`) để không làm gián đoạn chat trên Flutter.
- Lệnh `docker compose ...`, `flutter test` và gọi API ngoài sandbox cần chạy với `BypassSandbox: true` (OrbStack đang chạy).

---

## Test Results

- `docker compose config --quiet` & `docker compose up --build -d api rag` → **PASS**, **4/4 services healthy** (`db`, `qdrant`, `api` `:8002`, `rag` `:8003`).
- `docker compose exec rag python -m unittest discover -s rag/tests -v` → **43/43 PASS** (`0.044s`), gồm tests cho ingestion, BM25, hybrid, Postgres/Qdrant stores, generation (kèm `bm25_fallback`), `chat.py` và `rag/scripts/*`.
- Backend FastAPI `pytest` (`tests/test_backend.py` + `tests/test_chat.py`) → **12/12 PASS** (`1.61s`).
- Flutter `/Users/bach/flutter/bin/flutter test` → **5/5 PASS** (gồm `museum_api_test.dart`, `museum_qr_test.dart`, `HomeScreen` và `ChatScreen`).
- Live operational scripts trên host Mac:
  - `python3 rag/scripts/rebuild.py` (sau khi thêm `rag/data/raw/general.md` với frontmatter `topic_id: GENERAL`, `group_id: GROUP00`) → **PASS** (`39 topics -> 701 chunks`, `BM25 605.777 postings / vocab=40.516 / synced=True`, `Qdrant points=701 / status=green`).
  - `python3 rag/scripts/stats.py` & `python3 rag/scripts/search.py --q "sung than cong thanh dien hai" --mode bm25 --top-k 2` → **PASS** (`0.07s`, `#1 TOPIC013_S05_C01`).
- Live FastAPI Bridge `POST http://localhost:8002/api/v1/chat`:
  - `"Người xưa tại Bàu Dũ kiếm thức ăn bằng cách nào?"` → **PASS** (`HTTP 200`, `answered=True`, `model=gemini-4-hydrogen`, text thuần sạch, join thành công `TOPIC005` + 4 ảnh `/api/v1/assets/.../file` từ PostgreSQL; đồng thời xác minh `bm25_fallback` hoạt động mượt khi DUT AI trả 530).
  - `"Thời tiết ở Tokyo hôm nay bao nhiêu độ?"` → **PASS** (`HTTP 200`, `answered=False`, `sources=[]`).

---

## Next Steps

1. Người dùng kết nối điện thoại Android qua USB (bật USB debugging), hoặc giải phóng thêm dung lượng để khởi động AVD; emulator hiện cần thêm khoảng 1.3 GB trống ngoài mức 6.1 GB có sẵn.
2. Cài APK đã build, xác nhận backend đang chạy và kiểm tra catalog, chi tiết/ảnh, QR, chat, narration.
3. Build APK trỏ IP LAN cho điện thoại thật sau khi xác nhận IP/backend; lệnh hướng dẫn đã thêm trong README.

---

## Last Checkpoint

- **Timestamp**: `2026-12-17T17:19:51+07:00`
- **Agent**: Codex
- **Status**: Hoàn tất tối ưu RAG, build container rag trên Mac. Giữ rerank true mặc định, candidate=5, max_chars=1200; nguyên văn chunks cho Gemini được giữ. DUT query timeout=15s/max_retries=1; ingestion/index vẫn dùng timeout/retry gốc. Gemini timeout=30s, SDK attempts=1, wrapper tối đa 2 lần và timeout còn lại. .env/example và Compose đã đồng bộ, giữ key.
- **Modified Files**: `.env` (ignored), `.env.example`, `docker-compose.yml`, `README.md`, `rag/src/config.py`, `rag/src/cli.py`, `rag/src/server.py`, `rag/src/retrieval/hybrid.py`, `rag/src/generation/{generator,gemini_client}.py`, `rag/tests/test_latency.py`, `AGENTS.md`.
- **Test Results**: 49/49 tests PASS, Compose config/check diff PASS. Baseline Bàu Dũ retrieve=4.52s/rerank10=16.80s; optimized retrieve=0.74s/rerank5=5.47s/cached retrieve=0.09s. Một mẫu duy nhất, chưa đánh giá recall toàn kho. HTTP chat ngoài phạm vi trả answered=false. Chat hiện dùng gemini-2.5-flash-lite trả HTTP 404 qua Interactions. Model list có 3.5-flash-lite; kiểm tra tạm bằng model3.5/minimal PASS, full RAG trả lời đúng Bàu Dũ trong 12.65s. Không đổi model server. Timeout SDK theo thao tác mạng nên không hứa hard wall-clock deadline.
- **Exact Next Action**: Chờ người dùng chọn sửa model qua câu hỏi async. Khuyến nghị gemini-3.5-flash-lite/minimal đã xác minh. Sau đó cập nhật .env và recreate rag, test chat bridge. Không cần re-ingest/index hay nạp Flutter.
