# Kế hoạch hoàn thiện dự án Museum Assistant

**Dự án:** Phần mềm trợ lý ảo và thuyết minh thông minh tại Bảo tàng Đà Nẵng  
**Môn học:** Công nghệ phần mềm  
**Nhóm:** Bùi Khắc Bình, Đinh Quang Bách, Bùi Đoàn Anh Khoa  
**Ngày tổng hợp:** 13/12/2026

## 1. Mục tiêu

Hoàn thiện một bản demo đầu cuối: khách tham quan mở ứng dụng, xem nội dung bảo tàng, quét QR để tới đúng chủ đề/hiện vật, đặt câu hỏi và nhận câu trả lời dựa trên tư liệu có dẫn nguồn. Sau khi luồng cốt lõi ổn định, nhóm mở rộng sang Android, QR mở app từ camera điện thoại, thuyết minh TTS và hỏi đáp bằng giọng nói.

Phạm vi chia thành:

- **Bản demo cốt lõi:** catalog, chi tiết nội dung, QR trong app, chat văn bản có nguồn, chạy trên iOS và Android.
- **Mở rộng:** Universal Links/App Links, thuyết minh thành tiếng, hỏi đáp giọng nói, giao diện quản trị và đa ngôn ngữ đầu cuối.

## 2. Hiện trạng theo source đã kiểm tra

Lần kiểm tra gần nhất cho thấy nhánh `main` đồng bộ với `origin/main` tại commit `8991c6e` (`Updating RAG`, ngày 07/12/2026); working tree sạch tại thời điểm kiểm tra.

| Hạng mục | Hiện trạng |
|---|---|
| Flutter app | Có màn hình trang chủ, nhóm/chủ đề, chi tiết, QR, chat, chọn vị trí và điều hướng. Cần kiểm thử riêng trên iOS và Android thật. |
| Catalog và assets | Backend FastAPI có API đọc nhóm, chủ đề, hiện vật, ảnh và file ảnh. PostgreSQL lưu dữ liệu vận hành. |
| QR trong ứng dụng | App quét QR và gọi backend phân giải QR chủ đề/hiện vật. QR checkpoint còn có luồng demo cục bộ. |
| Mở app từ Camera điện thoại | Chưa có cấu hình Universal Links/App Links để Camera mở app trực tiếp. |
| Chat/RAG | Flutter gọi API chat. Backend truy xuất nội dung đã duyệt, tạo câu trả lời và trả nguồn. Chat hiện hỏi trên toàn kho thay vì bắt buộc chọn topic. |
| Kho tư liệu | `Dataset/curated/documents.json` có 122 tài liệu đã duyệt thuộc 38 topic; `Dataset/processed/chunks.json` có 240 đoạn đã duyệt. |
| Embedding đã duyệt | Chỉ mục có 240 vector; hash nguồn khớp với `chunks.json` ở lần kiểm tra. |
| Đánh giá RAG | Báo cáo đánh giá mở rộng gần nhất có 10 câu, trong đó 8 câu được gắn nhãn có đáp án. Reranking đạt Hit@1 5/8, Hit@3 8/8. Quy mô này còn nhỏ. |
| Dữ liệu review | `review_embeddings.json` có 255 vector trong khi `review_chunks.json` có 241 đoạn và hash nguồn không khớp. Cần tạo lại trước khi dùng chỉ mục review. Luồng trả lời chính dùng kho verified. |
| Admin | Có API quản trị hiện vật dùng khóa `X-Admin-Key`; chưa có giao diện Admin đầy đủ để quản lý toàn bộ nội dung. |
| Điều hướng | Có màn hình chọn điểm và hướng dẫn mẫu; chưa có định tuyến thực, bản đồ/đồ thị đường đi đầy đủ. |
| Voice/TTS | Chưa có bằng chứng về luồng STT/TTS đã hoàn thiện trong app. |
| Deploy | Backend đã được chạy trong Docker ở môi trường phát triển và API health/chat đã được thử. Cần kiểm thử tích hợp app trên thiết bị và thiết lập môi trường demo ổn định. |

## 3. Backlog cần hoàn thành

### 3.1. RAG và chất lượng tư liệu

**Mục tiêu:** chatbot chỉ trả lời dựa trên tư liệu có nguồn gốc, đúng chủ đề và đã được duyệt; nếu thiếu bằng chứng thì nói rõ chưa đủ tư liệu.

1. Rà soát khoảng trống theo từng topic bằng danh sách câu hỏi khách tham quan có thể đặt.
2. Tìm bổ sung tài liệu có chọn lọc từ nguồn đáng tin cậy: bảo tàng, cơ quan văn hóa, cơ quan nhà nước, trường/viện nghiên cứu và tài liệu học thuật.
3. Ghi metadata nguồn cho từng tài liệu: URL/tên tài liệu, đơn vị xuất bản, ngày xuất bản nếu có, ngày truy cập, ngôn ngữ, điều kiện sử dụng, topic và trạng thái kiểm duyệt.
4. Duy trì pipeline tách biệt giữa bản thu thập, bản chờ duyệt và bản được phép trả lời:

   ```text
   source → extracted_draft → needs_review → verified → chunks → embeddings
   ```

5. Chỉ crawl các nguồn đã chọn; lưu tiêu đề/đề mục/trang PDF, loại trùng, giới hạn tốc độ tải và tôn trọng điều kiện sử dụng của website. Không mặc định nội dung công khai thì có thể sao chép hoặc tái xuất bản.
6. Mở rộng bộ đánh giá trên nhiều topic, gồm câu hỏi trực tiếp, cách diễn đạt lại, câu gõ không dấu, câu không có đáp án và câu hỏi đa ngôn ngữ.
7. Đo riêng retrieval và answer quality: Hit@1, Hit@3, tỷ lệ từ chối đúng, tỷ lệ citation đúng và câu trả lời có khẳng định ngoài nguồn hay không.
8. Điều chỉnh retrieval/hybrid/reranking bằng dữ liệu đánh giá; không dùng một ngưỡng điểm chung nếu nó gây từ chối quá nhiều hoặc trả lời thiếu căn cứ.
9. Tạo lại chỉ mục review và xác nhận số record/hash khớp với file chunks review. Không trộn review vào luồng chatbot chính thức.

**Tiêu chí hoàn thành:** mọi chunk dùng trả lời có provenance và trạng thái `verified`; câu hỏi không có bằng chứng được từ chối đúng; kết quả được báo cáo trên bộ câu hỏi phân bố nhiều topic, không chỉ TOPIC005.

### 3.2. Flutter app cho iOS và Android

**Mục tiêu:** dùng chung Flutter source, tạo được bản chạy trên cả hai nền tảng và kiểm thử trên thiết bị thật.

1. Kiểm tra build iOS và Android từ source hiện tại; ghi lại phiên bản Flutter/SDK cần thiết.
2. Cấu hình URL backend theo môi trường dev/demo; không để điện thoại gọi `localhost` của chính điện thoại.
3. Kiểm tra quyền camera, truy cập mạng, tải ảnh và cách hiển thị lỗi khi backend mất kết nối.
4. Kiểm thử layout trên nhiều kích thước màn hình, xoay màn hình và kết nối mạng khác nhau.
5. Chuẩn bị hướng dẫn cài bản test cho thành viên và người chấm: iOS qua phương án phân phối phù hợp; Android qua APK/AAB hoặc kênh test.

**Tiêu chí hoàn thành:** cùng một phiên bản demo chạy được các luồng catalog, chi tiết, QR và chat trên iPhone thật lẫn Android thật.

### 3.3. QR và mở đúng nội dung

Hiện QR được quét từ bên trong app. Nếu muốn khách dùng Camera iPhone/Android để mở app, cần bổ sung đường dẫn ứng dụng:

- iOS: Universal Links.
- Android: App Links.
- QR chứa URL HTTPS theo dạng ví dụ `https://<domain>/topic/TOPIC005` hoặc `https://<domain>/exhibit/EX001`.
- App nhận và xác thực đường dẫn, sau đó điều hướng tới đúng màn hình.
- Khi app chưa cài, website dự phòng cung cấp thông tin hoặc hướng dẫn cài app.

**Tiêu chí hoàn thành:** camera hệ thống mở đúng nội dung trong app đã cài; mã sai/không tồn tại có thông báo; trường hợp chưa cài app có trang dự phòng. Liên kết không tự cài app và hệ điều hành có thể yêu cầu người dùng chạm liên kết.

### 3.4. Thuyết minh bằng giọng nói

Đây là tính năng đọc nội dung đã có, không đồng nghĩa với voicebot.

1. Bổ sung nội dung narration đã biên tập, xác minh theo topic/hiện vật và theo ngôn ngữ, ví dụ `narration.vi`, `narration.en`.
2. Thêm nút **Nghe thuyết minh**, **Tạm dừng/Tiếp tục**, **Dừng** và chọn ngôn ngữ/giọng đọc.
3. Dùng TTS trên thiết bị cho bản MVP; báo khi ngôn ngữ/giọng đọc chưa có sẵn.
4. Chỉ đọc nội dung đã duyệt, không tự đọc OCR nháp.

**Tiêu chí hoàn thành:** khách mở chi tiết hiện vật, chọn nghe/dừng và nghe đúng bản thuyết minh được duyệt.

### 3.5. Voicebot: hỏi bằng giọng nói và nghe câu trả lời

Luồng đề xuất:

```text
Visitor bấm micro
  → iPhone/Android nhận dạng lời nói thành text
  → hiển thị text để khách xem và sửa
  → gửi text tới API chat/RAG hiện tại
  → hiện câu trả lời và nguồn
  → tùy chọn dùng TTS để đọc câu trả lời
```

1. Bắt đầu với thao tác bấm để nói một câu, không nghe liên tục.
2. Xin quyền micro/nhận dạng lời nói đúng trên iOS và Android; xử lý từ chối quyền, im lặng, lỗi nhận dạng và timeout.
3. Hiển thị bản chép lời cho khách xác nhận trước khi gửi để tránh gửi nhầm câu hỏi.
4. Dùng lại API chat văn bản; bổ sung trường ngôn ngữ đầu ra khi triển khai đa ngôn ngữ.
5. Kiểm thử tiếng Việt trong môi trường ồn và trên thiết bị thật. Xác minh riêng khả năng nhận dạng từng ngôn ngữ và việc xử lý online/offline trên thiết bị.

**Tiêu chí hoàn thành:** khách nói, xem/sửa transcript, nhận câu trả lời có nguồn và tùy chọn nghe câu trả lời; lỗi quyền hoặc nhận dạng được xử lý dễ hiểu.

### 3.6. Admin và nội dung

- Quyết định phạm vi: môn học có thể dùng script nhập liệu được tài liệu hóa; nếu cần demo quản trị, làm giao diện Admin tối thiểu.
- Nếu làm giao diện, ưu tiên danh sách/chỉnh sửa topic, exhibit và asset; trạng thái duyệt tài liệu phải hiển thị rõ.
- Không đưa khóa Admin hoặc khóa AI vào app Flutter hay Git.
- Ghi audit tối thiểu cho thao tác biên tập: người thực hiện, thời gian, phiên bản và nguồn thay đổi.

### 3.7. Điều hướng trong bảo tàng

- Xác nhận có dữ liệu bản đồ, vị trí tủ/khu vực và tuyến đi thực hay không.
- Nếu chưa có, giới hạn tính năng thành chọn checkpoint và hướng dẫn minh họa; không mô tả là điều hướng chính xác.
- Nếu triển khai, xây đồ thị checkpoint/đường đi, lưu vị trí exhibit và tạo tuyến từ checkpoint hiện tại.
- Kiểm thử tuyến với sơ đồ thực và nhân sự bảo tàng.

### 3.8. Triển khai, bảo mật và vận hành

- Có môi trường demo/staging có HTTPS để iOS/Android truy cập ổn định.
- Quản lý secrets bằng biến môi trường phía backend; giữ file `.env` cá nhân ngoài Git.
- Thiết lập health check, log lỗi, timeout/retry hợp lý và hướng dẫn khởi động lại dịch vụ.
- Kiểm tra giới hạn/quota dịch vụ AI trước buổi demo; không để lỗi dịch vụ ngoài làm app treo không phản hồi.
- Đóng gói Dataset và index tương thích với code; kiểm tra hash của chunks/embeddings khi khởi động hoặc trước khi phát hành.

## 4. Kế hoạch ưu tiên theo giai đoạn

### Giai đoạn 1 — Khóa bản demo cốt lõi

- Xác nhận các luồng catalog, chi tiết, QR trong app, chat có nguồn.
- Tạo bộ câu hỏi kiểm thử đa topic và sửa lỗi retrieval quan trọng.
- Chạy Flutter trên iOS và Android thật; sửa lỗi quyền, URL backend và hiển thị nguồn.
- Viết hướng dẫn chạy demo từ đầu.

### Giai đoạn 2 — Bổ sung tư liệu và QR mở app

- Chọn nguồn bổ sung theo topic, nhập qua pipeline có provenance và duyệt.
- Rebuild chunks/embeddings, chạy đánh giá lại.
- Cấu hình Universal Links/App Links và trang dự phòng.

### Giai đoạn 3 — Âm thanh

- Thêm TTS cho thuyết minh đã duyệt.
- Sau khi TTS ổn định, thêm STT cho câu hỏi, transcript có thể sửa, gửi tới RAG và TTS tùy chọn cho câu trả lời.
- Đánh giá riêng từng ngôn ngữ; chỉ công bố ngôn ngữ đã kiểm thử.

### Giai đoạn 4 — Ổn định và nghiệm thu

- Kiểm thử API, RAG, iOS, Android, QR, quyền camera/micro, mất mạng và trạng thái lỗi.
- Kiểm tra secrets, dữ liệu verified và trích dẫn nguồn.
- Chuẩn bị dữ liệu demo, khóa quản trị nếu cần, kịch bản thuyết trình và video dự phòng.

## 5. Phân công gợi ý cho nhóm ba người

| Vai trò | Trọng tâm | Kết quả bàn giao |
|---|---|---|
| Thành viên phụ trách RAG/dữ liệu | Bổ sung nguồn, kiểm duyệt, chuẩn hóa chunks, embedding và đánh giá | Kho dữ liệu có provenance, báo cáo retrieval/answer quality, danh sách khoảng trống |
| Thành viên phụ trách Flutter | iOS/Android, giao diện, QR, STT/TTS và trạng thái lỗi | Bản app chạy trên thiết bị thật, luồng khách tham quan đầu cuối |
| Thành viên phụ trách backend/tích hợp | API, cấu hình, quản trị, deep links/backend routing, môi trường demo | Backend ổn định, API tài liệu hóa, deploy demo và kiểm thử tích hợp |

Nhóm có thể hoán đổi vai trò theo năng lực; mỗi hạng mục nên có một người chịu trách nhiệm chính và một người review.

## 6. Definition of Done cho bản demo môn học

- Khách mở app trên iOS và Android, xem được nhóm/chủ đề/ảnh.
- Khách quét QR trong app và mở đúng nội dung.
- Khách gửi câu hỏi văn bản, nhận câu trả lời dựa trên dữ liệu đã duyệt và xem được nguồn.
- Câu hỏi ngoài phạm vi/thiếu tư liệu được trả lời theo hướng từ chối an toàn.
- Các lỗi mạng, API, QR không hợp lệ và thiếu quyền có thông báo.
- Có hướng dẫn build/chạy, cấu hình môi trường không chứa secrets và kịch bản demo.
- Các tính năng chưa hoàn thành như định tuyến thực, voicebot hoặc Universal/App Links được ghi rõ trong báo cáo, không trình bày như đã triển khai.

## 7. Checklist trước buổi nghiệm thu

- [ ] `git status` sạch và đúng nhánh/commit dùng cho demo.
- [ ] Kiểm tra dữ liệu verified, hash chunks/embeddings và không dùng review corpus làm nguồn chính thức.
- [ ] Chạy kiểm tra integrity dữ liệu và test backend/RAG.
- [ ] Chạy phân tích/test Flutter và build iOS/Android.
- [ ] Thử toàn bộ kịch bản trên thiết bị thật.
- [ ] Thử câu hỏi có đáp án, không có đáp án, có dấu/không dấu và theo nhiều topic.
- [ ] Thử QR hợp lệ, QR lỗi, trường hợp app chưa cài nếu đã làm deep link.
- [ ] Thử từ chối quyền camera/micro và mất mạng.
- [ ] Xác nhận không có API key trong source, log, ảnh chụp hoặc file đưa lên Git.
- [ ] Chuẩn bị demo dự phòng nếu Internet hoặc dịch vụ AI không khả dụng.
