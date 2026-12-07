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

**Museum Guide App (`museum-assistant`)** — Hệ thống hướng dẫn tham quan Bảo tàng Đà Nẵng gồm ứng dụng di động Flutter, backend FastAPI + PostgreSQL, và pipeline RAG (Retrieval-Augmented Generation) hỏi đáp trên kho tư liệu đã xác minh thuộc **5 nhóm, 38 chủ đề, 236 ảnh gốc** (`Dataset/`).

---

## Architecture & Tech Stack

- **Mobile App (Flutter / Dart)**: `lib/` (`museum_api.dart`, `home_screen.dart`, `exhibit_detail_screen.dart`, `chat_screen.dart`, `qr_scanner_screen.dart`, `navigation_screen.dart`, `location_picker_screen.dart`).
- **Backend API (Python 3.12 / FastAPI / SQLAlchemy / Alembic / PostgreSQL)**:
  - `backend/app/main.py`, `backend/app/core/config.py`, `backend/app/api/{catalog,chat,exhibits}.py`, `backend/app/models/catalog.py`.
  - Docker Compose (`compose.yaml`): PostgreSQL 17 (`db`), Alembic migration (`migrate`), FastAPI API (`api`, port `8002` -> `8000`). `Dataset/` được mount `:ro` vào `/data/Dataset`.
- **RAG Pipeline (`backend/app/services/rag/`, `backend/scripts/`, `Dataset/`)**:
  - **Ingestion** (`ingestion.py`): Token-based chunking cấu hình qua `.env` (`RAG_CHUNK_SIZE_TOKENS=500`, `RAG_CHUNK_OVERLAP_TOKENS=80`).
  - **Embedding & Reranking** (`dut_client.py`, `vector_retrieval.py`, `build_embeddings.py`): DUT AI native TEI endpoints (`/embed`, `/rerank`) sử dụng `BAAI/bge-m3` (1024 chiều), `contextual_v1` embedding + Hybrid Retrieval (Dense Cosine + BM25 tiếng Việt có dấu/không dấu gộp bằng Weighted RRF) + Cross-Encoder Reranking.
  - **Answer Generation** (`answer.py`, `chat.py`): Lọc ngưỡng `RAG_MIN_RERANK_SCORE` trước khi gọi Google Gemini (`google-genai`, mặc định `gemini-3.1-flash-lite`) với `GenerateContentConfig(system_instruction=..., temperature=0.2, max_output_tokens=700)`.

---

## Requirements & Constraints

- **Metadata integrity**: Tuyệt đối không sửa `Dataset/metadata/{groups,topics,assets,topic_assets}.json` ngoài luồng chuẩn để tránh lệch `import_dataset.py` và PostgreSQL.
- **Preserved manual docs**: Giữ nguyên `DOC001`–`DOC004` trong `Dataset/curated/documents.json`; giữ `source_filenames` khớp đúng 1-1 và đúng thứ tự với `source_asset_ids`.
- **Special assets**: `IMG_9035.JPG` dùng chung cho `TOPIC030` và `TOPIC031`; `IMG_8991.JPG` giữ trạng thái `unassigned` trong `Dataset/unassigned/`, không đưa vào curated retrieval.
- **Verified-only boundary**: Public `/api/v1/chat` chỉ đọc `Dataset/processed/chunks.json` và `verified_embeddings.json` (`review_status == "verified"`), không trộn OCR `needs_review` hay `catalog_chunks.json`.
- **Dependencies**: Các module RAG core (`ingestion.py`, `retrieval.py`, `vector_retrieval.py`, `dut_client.py`, `build_embeddings.py`, `evaluate_vector_retrieval.py`) chỉ dùng Python standard library; không thêm dependency ngoài `backend/requirements.txt` nếu không cần thiết.
- **Secrets**: Không commit `.env` hoặc đưa `GEMINI_API_KEY`, `DUT_AI_API_KEY`, `ADMIN_API_KEY` vào code, Flutter hay `AGENTS.md`.

---

## Coding Conventions

- Backend chạy các module/script từ thư mục `backend/` (`python3 -m app.services.rag...`, `python3 -m scripts...`, `python3 -m unittest discover -s tests/rag -v`).
- Ghi file JSON/index phải atomic qua file tạm cùng thư mục rồi `os.replace` / `Path.replace` để tránh hỏng index khi lỗi giữa chừng.
- Unit tests RAG trong `backend/tests/rag/` và `backend/tests/test_chat.py` phải dùng client giả (`FakeClient` / `FakeDUTClient` / `generator` mock), không gửi request mạng thật hay tiêu tốn quota.
- Kết nối DUT AI từ `backend/` có thể đọc `.env` ở cả gốc repo (`ROOT/.env`) lẫn `cwd/.env`, trong đó `os.environ` luôn ưu tiên cao nhất.

---

## Technical Decisions

1. **Làm giàu dữ liệu từ ảnh gốc + web (`Dataset/curated/`)**:
   - Đã xem trực tiếp toàn bộ ảnh gốc của 38 chủ đề và tra cứu nguồn lịch sử chính thống, tạo bản biên tập sạch theo từng chủ đề tại `Dataset/curated/topics/TOPIC001.json`..`TOPIC038.json` và hợp nhất vào `Dataset/curated/documents.json`.
   - Loại bỏ 201 bản `OCR_*` thô khỏi `curated/documents.json` (bản OCR gốc vẫn giữ nguyên trong `Dataset/ocr/draft_documents.json`). Kết quả: **122 tài liệu `verified`** (~67.274 từ, 121 `vi` + 1 `en`), phủ 38/38 chủ đề và 234/235 ảnh đã gán chủ đề.
2. **Token-based Ingestion (`ingestion.py`)**:
   - Đọc `RAG_CHUNK_SIZE_TOKENS=500`, `RAG_CHUNK_OVERLAP_TOKENS=80` từ `.env` via `load_rag_env()`.
   - Dùng `tiktoken` (`cl100k_base`) nếu có, hoặc `estimate_tokens()` hiệu chuẩn cho tiếng Việt (`BAAI/bge-m3`).
   - `split_text_by_tokens()` gộp tiêu đề ngắn với đoạn ngay sau, gom đoạn/câu không vượt 500 tokens và gối đầu câu cuối theo overlap 80 tokens. Mỗi chunk lưu thêm `token_count`, `topic_title`, `group_title`.
   - Sửa lỗi `ocr_search_text()`: chỉ chạy trên tài liệu chưa `verified` (`review_status != "verified"`).
3. **Contextual Embedding & Hybrid Retrieval**:
   - `build_embedding_text(chunk, include_context=True)` tạo chuỗi `contextual_v1` gồm `Chủ đề`, `Nhóm`, `Tiêu đề`, `Nội dung`; `.cache.json` tách cache theo `(model, embedded_field)`.
   - `bm25_search_chunks()` tính BM25 trên cả tiếng Việt có dấu và không dấu (`fold_vietnamese()`) kèm boost `title`/`topic_title`.
   - `VectorRetriever.retrieve()` gộp Dense Cosine + BM25 bằng Weighted RRF (`RAG_HYBRID_ALPHA=0.7`), hỗ trợ query LRU cache (256 mục). `rerank()` gửi `title\ntext` sang DUT AI `/rerank`.
4. **Resilience & Answer Generation (`dut_client.py`, `answer.py`, `chat.py`)**:
   - `DUTClient._post()` retry tối đa 3 lần với exponential backoff cho `HTTP 429/502/503/504`, `URLError`, `TimeoutError`.
   - `answer_question()` cache `VectorRetriever` theo `(chunks_path, index_path, mtime_ns, size)` và instance/cấu hình client; dùng `candidate_k=10` để tối ưu độ trễ `/rerank`; lọc `score >= RAG_MIN_RERANK_SCORE (0.05)` trước khi gọi Gemini.
   - `chat.py` kiểm tra cả `GEMINI_API_KEY` và `DUT_AI_API_KEY` (trả `503` nếu thiếu).

---

## Completed Tasks

- Kiểm tra toàn diện phần RAG và xác định các điểm thiếu (dữ liệu OCR thô, chunking chưa theo token/overlap, embedding thiếu ngữ cảnh, chưa hybrid, lỗi test).
- Làm giàu dữ liệu cho đủ 38 chủ đề (`TOPIC001`–`TOPIC038`) từ ảnh gốc + tìm kiếm lịch sử trực tuyến (`Dataset/curated/topics/` và `Dataset/curated/documents.json`).
- Cấu hình `.env`, `.env.example`, `backend/.env.example`, `compose.yaml`, `backend/app/core/config.py` với `RAG_CHUNK_SIZE_TOKENS=500`, `RAG_CHUNK_OVERLAP_TOKENS=80`, `RAG_EMBEDDING_INCLUDE_CONTEXT=true`, `RAG_HYBRID_ALPHA=0.7`, `RAG_MIN_RERANK_SCORE=0.05`.
- Nâng cấp `ingestion.py`, `dut_client.py`, `retrieval.py`, `vector_retrieval.py`, `build_embeddings.py`, `answer.py`, `chat.py`, `evaluate_vector_retrieval.py`.
- Chạy lại ingestion (`chunks.json`: 240 chunks, avg `342.4` tokens, max `500` tokens) và build lại `verified_embeddings.json` (`240` vectors `contextual_v1`).
- Cập nhật `Dataset/evaluation/questions.json`, tạo `Dataset/evaluation/questions_expanded.json`, chạy đánh giá qua DUT AI và cập nhật các unit test (`test_pipeline.py`, `test_vector_retrieval.py`, `test_chat.py`).
- Tạo `AGENTS.md` làm bộ nhớ chung cho Codex và Antigravity.
- Bổ sung tài liệu cấu trúc thư mục RAG, sơ đồ kiến trúc tổng thể (Mermaid), bảng biến `.env` và hướng dẫn chạy các script kiểm thử/đánh giá RAG vào `README.md`.

---

## Current Task

- Đã hoàn tất cập nhật `README.md` về cấu trúc, kiến trúc và script test RAG; không có tác vụ coding nào đang dang dở.

---

## Modified Files

- **Config & Docker**: `.env` (local, gitignored), `.env.example`, `backend/.env.example`, `compose.yaml`, `backend/app/core/config.py`
- **Backend RAG & API**: `backend/app/api/chat.py`, `backend/app/services/rag/{ingestion,dut_client,retrieval,vector_retrieval,answer}.py`, `backend/scripts/{build_embeddings,evaluate_vector_retrieval}.py`
- **Tests**: `backend/tests/test_chat.py`, `backend/tests/rag/{test_pipeline,test_vector_retrieval}.py`
- **Dataset & Evaluation**: `Dataset/curated/{documents.json,topics/*.json}`, `Dataset/processed/{chunks.json,review_chunks.json,verified_embeddings.json}`, `Dataset/evaluation/{questions.json,questions_expanded.json,retrieval_comparison_20261130T152626661492Z.json,retrieval_comparison_20261130T152932670711Z.json}`
- **Docs & Memory**: `README.md`, `AGENTS.md`
- *(Lưu ý: working tree còn có thay đổi trước đó ở `Dataset/review/documents/`, `Dataset/review/topics/TOPIC038.md`, `lib/data/museum_api.dart`, `lib/screens/{chat,exhibit_detail,home}_screen.dart`, `Dataset/processed/review_embeddings.json`.)*

---

## Known Issues & Blockers

- **Host Python environment**: `pytest` và `fastapi` chưa cài trong Python trên máy host (`backend/.venv` không tồn tại trên host; Docker image mới cài đầy đủ). Vì vậy các test `TestClient` trong `backend/tests/test_chat.py` và `backend/tests/test_backend.py` cần chạy trong Docker container hoặc virtualenv cài `requirements-dev.txt`.
- **`review_embeddings.json` chưa đồng bộ với `contextual_v1`**: Đã chạy lại `ingestion --review` (`review_chunks.json`: 241 chunks), nhưng mới build lại `verified_embeddings.json`; nếu muốn test CLI `vector_retrieval.py --review`, cần chạy `python3 -m scripts.build_embeddings --review --force`.
- **Các cải tiến RAG/UX còn có thể làm tiếp** (chưa triển khai trong scope vừa rồi):
  - Multi-turn chat memory / query rewriting trong `/api/v1/chat`.
  - Citation verification & lọc `sources` theo mã `[chunk_id]` thực sự xuất hiện trong câu trả lời.
  - Rate limiting & structured observability cho `/api/v1/chat`.
  - Đồng bộ bảng `exhibits` từ PostgreSQL sang RAG khi xuất bản hiện vật qua Admin API.
  - Hiển thị ảnh nguồn, tên chủ đề và lọc `topic_id` trực tiếp trong Flutter `ChatScreen` / `TopicDetailScreen`.
  - Cập nhật `docs/rag-workflow.md`, `docs/dut-vector-retrieval.md`, `backend/README.md` cho khớp kiến trúc hiện tại.

---

## Test Results

- `cd backend && python3 -m scripts.check_knowledge` → **PASS** (`chunks.json`: 240 chunks / 38 topics; `review_chunks.json`: 241 chunks / 38 topics; `catalog_chunks.json`: 38 chunks / 38 topics).
- `cd backend && python3 -m unittest discover -s tests/rag -v` → **29/29 PASS** (`test_pipeline.py`, `test_vector_retrieval.py`).
- `test_answer_uses_only_verified_chunks_and_returns_backend_sources` (`backend/tests/test_chat.py`, chạy trực tiếp bằng Python) → **PASS**.
- `cd backend && python3 -m scripts.evaluate_vector_retrieval` (`Dataset/evaluation/questions.json`, báo cáo `retrieval_comparison_20261130T152626661492Z.json`):
  - `keyword`: Hit@1 `4/7 (57.1%)`, Hit@3 `7/7 (100.0%)`
  - `embedding` / `hybrid` / `reranking`: Hit@1 **`7/7 (100.0%)`**, Hit@3 **`7/7 (100.0%)`**
- `cd backend && python3 -m scripts.evaluate_vector_retrieval --questions Dataset/evaluation/questions_expanded.json --candidate-k 10` (báo cáo `retrieval_comparison_20261130T152932670711Z.json`):
  - `keyword`: Hit@1 `4/8 (50.0%)`, Hit@3 `6/8 (75.0%)`
  - `embedding`: Hit@1 `6/8 (75.0%)`, Hit@3 `7/8 (87.5%)`
  - `hybrid`: Hit@1 `5/8 (62.5%)`, Hit@3 `7/8 (87.5%)`
  - `reranking`: Hit@1 `5/8 (62.5%)`, Hit@3 **`8/8 (100.0%)`**
- CLI spot-check (`vector_retrieval.py --candidate-k 10`):
  - `"Súng thần công Thành Điện Hải"` → `#1 CUR_TOPIC013_04_v1_001` (`0.985664`)
  - `"me nhu bay dung si thanh khe"` → `#1 CUR_TOPIC021_04_v1_001` (`0.966942`), `#2 CUR_TOPIC022_02_v1_001` (`0.937605`), `#3 CUR_TOPIC022_01_v1_003` (`0.869107`)

---

## Next Steps

1. (Nếu cần kiểm tra full FastAPI + DB + Docker) Chạy `docker compose up --build -d api` và chạy `pytest -q` trong container `api` hoặc virtualenv `backend/.venv`.
2. (Nếu muốn) Tùy chọn triển khai tiếp các hạng mục còn mở: multi-turn chat, lọc `sources` theo citation, rate limit `/api/v1/chat`, hiển thị nguồn/ảnh trên Flutter `ChatScreen`, hoặc cập nhật `docs/`.
3. Rà soát `git status` và chỉ commit khi người dùng yêu cầu.

---

## Last Checkpoint

- **Timestamp**: `2026-12-01T11:11:15+07:00`
- **Agent**: Antigravity
- **Status**: Đã cập nhật `README.md` với cấu trúc thư mục RAG, sơ đồ kiến trúc tổng thể (Offline + Online), bảng cấu hình `.env` và đầy đủ lệnh chạy test/đánh giá RAG.
- **Exact Next Action**: Chờ yêu cầu tiếp theo từ người dùng (hoặc tự động đọc `AGENTS.md` và thực hiện từ `Next Steps` nếu người dùng nói `continue`/`resume`/`tiếp tục`).
