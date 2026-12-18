# Museum Guide App

Ứng dụng Flutter hỗ trợ tham quan Bảo tàng Đà Nẵng. Danh mục nhóm, mục trưng bày, mô tả và ảnh được tải từ FastAPI/PostgreSQL. Checkpoint xác nhận vị trí vẫn là dữ liệu mẫu trên điện thoại; chưa có sơ đồ chỉ đường thật.

## CI tự động trên GitHub

Workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) tự chạy khi có **push lên bất kỳ nhánh nào**, khi mở/cập nhật Pull Request vào `main`, hoặc khi được chạy thủ công trong tab **Actions**. Các job chạy song song để:

- chạy `flutter analyze`, `flutter test` và build APK Android debug;
- chạy pytest cho backend và unittest cho RAG (không cần database, API key hay dịch vụ bên ngoài);
- kiểm tra Docker Compose và build image `api` + `rag`.

Khi job Flutter thành công, APK `museum-assistant-android-debug` được lưu thành artifact của lần chạy workflow trong 7 ngày; tải trong **Actions → chọn lần chạy → Artifacts**. APK CI trỏ tới backend của Android Emulator (`http://10.0.2.2:8002`), không phải địa chỉ để cài lên điện thoại thật. Workflow chỉ kiểm tra và tạo artifact; **không đăng nhập server, không triển khai ứng dụng và không cần secrets**.

Để bắt buộc CI xanh trước khi gộp PR vào `main`, quản trị viên repo cần bật rule bảo vệ nhánh `main` trong GitHub **Settings → Branches/Rulesets** và chọn các status checks của job `Flutter checks and Android APK`, `Backend tests`, `RAG tests` và `Docker configuration and builds`. Chọn các check sau khi workflow chạy thành công ít nhất một lần.

## Tính năng thuyết minh và Android

- **Thuyết minh TTS:** app có 38 bản narration tiếng Việt gắn với `TOPIC001`–`TOPIC038` trong `assets/narration/narrations.json`; các bản hiện có mang `review_status: approved`. Đây là nội dung cho chủ đề trưng bày, chưa phải narration riêng cho từng hiện vật. App chỉ tải bản được đánh dấu duyệt.
- **Giọng đọc:** dùng TTS tích hợp trên thiết bị qua `flutter_tts`; không gọi API TTS bên ngoài. Màn hình chi tiết có **Nghe**, **Tạm dừng**, **Tiếp tục**, **Dừng**. Ngôn ngữ và giọng đọc phụ thuộc narration/voice mà hệ điều hành cung cấp; dữ liệu hiện chỉ có tiếng Việt. Nếu máy thiếu giọng tiếng Việt, cài hoặc tải voice trong cài đặt Text-to-Speech của thiết bị rồi mở lại màn hình chi tiết.
- **Android:** đã cấu hình quyền Internet/camera và khai báo khả năng truy vấn dịch vụ TTS. Build Android debug đã được kiểm tra thành công bằng Flutter 3.50.3, Android SDK 36, NDK 28.2.13676358 và JDK 17. Build đó tạo APK cục bộ; chưa xác nhận luồng trên điện thoại Android thật.

TTS đọc nội dung narration đã đóng gói trong app; catalog/ảnh/QR/chat cần backend đang chạy. Chat cần khóa Gemini trong `.env`; narration không cần khóa API.

## Chạy backend

Mở Docker Desktop hoặc OrbStack, sau đó từ thư mục gốc dự án:

```bash
docker compose up --build -d
docker compose exec api python -m scripts.import_dataset
```

API mặc định ở `http://localhost:8002`; kiểm tra `http://localhost:8002/health/ready`. Xem [backend/README.md](backend/README.md) để biết thêm về database và import dữ liệu.

## Chạy và demo app trên Mac

Đảm bảo Flutter hoạt động và Android toolchain sẵn sàng. Với Android, kiểm tra `flutter doctor -v`; cài Android SDK Platform/Build Tools 36, NDK 28.2.13676358, Android command-line tools và chấp nhận license nếu Flutter yêu cầu:

```bash
flutter --version
flutter doctor -v
flutter doctor --android-licenses
flutter pub get
```

Khởi động backend từ thư mục gốc repo (cần Docker Desktop/OrbStack). Nếu demo chat, đặt `GEMINI_API_KEY` trong `.env` cục bộ; không gửi hoặc commit file `.env`:

```bash
cp -n .env.example .env
docker compose up --build -d
docker compose exec api python -m scripts.import_dataset
curl -fsS http://localhost:8002/health/ready
```

Lệnh import có thể chạy lại an toàn để cập nhật database theo metadata. Chờ `health/ready` trả thành công trước khi chạy app. Xem [backend/README.md](backend/README.md) nếu Docker hoặc API chưa khởi động.

Chọn đúng URL backend cho thiết bị. `localhost` dùng được trên iOS Simulator; Android Emulator dùng `10.0.2.2` để truy cập máy Mac. Điện thoại thật phải cùng mạng Wi-Fi với Mac và dùng IP LAN của Mac.

Trên iOS Simulator, `localhost` là máy chạy backend:

```bash
flutter pub get
flutter run -d <IOS_SIMULATOR_ID>
```

Trên iPhone thật, dùng IP LAN của máy chạy backend. Cả iPhone và máy chủ cần ở cùng mạng; thay `IP_CUA_MAY` bằng địa chỉ thật (có thể xem bằng `ipconfig getifaddr en0` trên Mac):

```bash
flutter run -d 00008020-001D045001D8002E --dart-define=API_BASE_URL=http://IP_CUA_MAY:8002
```

Trên Android Emulator, lấy ID từ `flutter devices` rồi chạy:

```bash
flutter run -d <ANDROID_EMULATOR_ID> --dart-define=API_BASE_URL=http://10.0.2.2:8002
```

Trên điện thoại Android thật, bật **Developer options → USB debugging**, nối USB và xác nhận máy hiện trong `adb devices`. Thay `192.168.1.10` bằng IP LAN thật của Mac:

```bash
flutter run -d <ANDROID_DEVICE_ID> --dart-define=API_BASE_URL=http://192.168.1.10:8002
```

Giữ điện thoại và Mac cùng Wi-Fi, cho phép cổng `8002` qua firewall. Nếu iOS hỏi quyền Mạng cục bộ hoặc Android/iOS hỏi quyền Camera, cấp quyền khi dùng quét QR. Khi triển khai ngoài mạng phát triển, dùng HTTPS thay cho HTTP LAN.

### Build và cài APK Android debug

Đảm bảo backend đang chạy và thiết bị/emulator đã hiện trong `adb devices`. Android Emulator truy cập backend qua `10.0.2.2`; điện thoại thật cần IP LAN của Mac (cùng Wi-Fi, cổng `8002` được phép qua firewall).

```bash
# Android Emulator
flutter build apk --debug --dart-define=API_BASE_URL=http://10.0.2.2:8002

# Cài lên thiết bị/emulator đang kết nối ADB
adb install -r build/app/outputs/flutter-apk/app-debug.apk
```

Với điện thoại thật, thay URL bằng IP LAN của Mac rồi build lại, ví dụ `--dart-define=API_BASE_URL=http://192.168.1.10:8002`. Cài APK lên thiết bị đang kết nối:

```bash
adb install -r build/app/outputs/flutter-apk/app-debug.apk
```

APK debug phù hợp kiểm thử nội bộ; phát hành rộng cần HTTPS và ký bản release. Có thể dùng `flutter run -d <ANDROID_DEVICE_ID> --dart-define=...` để vừa cài vừa chạy debug.

### Kịch bản demo nhanh

1. **Catalog và ảnh:** mở trang chủ, chọn một nhóm/chủ đề, mở chi tiết và kiểm tra ảnh tải được.
2. **Thuyết minh:** ở màn hình chi tiết, kéo tới thẻ **Thuyết minh**; bấm **Nghe**, **Tạm dừng**, **Tiếp tục**, rồi **Dừng**. Thử với `TOPIC001` hoặc một topic khác. Bộ dữ liệu hiện chỉ có narration tiếng Việt; lựa chọn giọng đọc chỉ xuất hiện nếu máy cung cấp nhiều voice phù hợp.
3. **Thiếu voice:** nếu thẻ báo chưa có giọng đọc tiếng Việt, cài/tải voice tiếng Việt trong cài đặt TTS của máy, sau đó đóng và mở lại chi tiết topic.
4. **QR:** vào chức năng quét QR trong app và quét mã có payload `museum://topic/TOPIC005`; mã chủ đề được phân giải qua API backend.
5. **Chat:** mở Trợ lý bảo tàng, hỏi một câu về nội dung trưng bày, ví dụ “Người xưa tại Bàu Dũ kiếm thức ăn bằng cách nào?”. Chức năng này cần `GEMINI_API_KEY` hợp lệ trong `.env`; lần đầu có thể mất thời gian khởi tạo.

Nếu app báo lỗi tải catalog/ảnh, kiểm tra `health/ready`, URL `API_BASE_URL`, Wi-Fi và firewall. Nếu narration hiển thị thiếu bản được duyệt, xác nhận file JSON có trong app bundle và `review_status` là `approved`; narration không phụ thuộc backend.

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

### Điều chỉnh độ trễ RAG

Trong `.env`, `RAG_CANDIDATE_K=5` giới hạn số ứng viên gửi rerank,
`RAG_RERANK_MAX_CHARS=1200` giới hạn ký tự mỗi đoạn dùng chấm điểm (giữ breadcrumb,
không rút gọn chunk gốc gửi Gemini). `RAG_TOP_K=3` giữ số đoạn đưa vào câu trả lời.
`RAG_USE_RERANK=true` giữ bước lọc độ liên quan; đặt `false` để bỏ gọi `/rerank`
trên `/query`, `/ask` và CLI `python -m rag.src.cli`. Các script HTTP
`chat.py`/`search.py` gửi lựa chọn riêng, dùng `--no-rerank` hoặc `/rerank off` trong chat.
Request HTTP có thể ghi đè bằng `"rerank": true/false`.
Khi bỏ rerank, ngưỡng `RAG_MIN_RERANK_SCORE` không áp dụng cho điểm RRF;
Gemini vẫn được hướng dẫn từ chối nếu context không đủ. Cần đánh giá chất lượng trước
khi dùng cấu hình này rộng rãi.

`GEMINI_TIMEOUT_SECONDS=30` giảm khoảng thời gian chờ và chia phần còn lại cho các lần thử
ở lớp bọc (tối đa 2 lần gọi); retry SDK bị tắt. Timeout không làm model sinh token nhanh hơn.
SDK/HTTP có thể áp dụng timeout theo từng thao tác mạng, nên đây không phải hard deadline
cho toàn bộ HTTP request. DUT AI trong luồng query dùng timeout 15s, một lần gọi mỗi bước;
CLI ingestion/index vẫn giữ retry dài để xử lý batch.

Áp dụng trên máy chạy server bằng `docker compose up -d --build rag`.
Không cần import lại catalog, embedding lại dữ liệu hoặc nạp lại Flutter.
Giảm số ứng viên và cắt preview có thể làm giảm recall, cần thử các câu hỏi thực tế.

### Thuyết minh tiếng Việt và tiếng Anh

Mỗi topic có bản thuyết minh tiếng Việt và bản dịch tiếng Anh đóng gói trong app.
Trong chi tiết topic, chọn Tiếng Việt hoặc English ở phần Thuyết minh rồi nhấn Nghe.
App ưu tiên tiếng Việt khi máy có giọng phù hợp; nếu thiếu, tự chọn English khi có
bản tiếng Anh và giọng Anh trên thiết bị. Đổi ngôn ngữ sẽ dừng bài đang đọc.
Giọng đọc dùng TTS hệ thống của thiết bị; bản tiếng Anh dịch từ 38 bản tiếng Việt
hiện có, tên riêng cần nghe thử trên thiết bị thật. Không cần gọi API dịch hoặc Gemini.
Build và cài lại Flutter để cập nhật nội dung; không cần rebuild Docker hay index RAG.

### QR cho toàn bộ topic

Bộ QR của 38 topic nằm tại [docs/qr-samples/topics](docs/qr-samples/topics/README.md).
Mở `docs/qr-samples/topics/index.html` trong trình duyệt để xem hoặc in các mã kèm tên topic.
Quét bằng chức năng Quét QR trong app; backend cần đang chạy và được app truy cập.
QR chứa ID topic nên không cần tạo lại khi đổi URL Cloudflare/IP.
Tạo lại trên macOS bằng `swift scripts/generate_topic_qr.swift`.
