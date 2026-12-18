# QR các chủ đề Museo Danang

Được tạo từ `Dataset/metadata/topics.json`. Mỗi PNG chứa `museum://topic/TOPICxxx`, có viền trắng và không phụ thuộc IP hoặc tên miền backend.

Mở [trang xem/in QR](index.html) bằng trình duyệt để xem toàn bộ và in. Quét trong ứng dụng Museo Danang; camera mặc định của điện thoại có thể không mở ứng dụng vì chưa đăng ký deep link. App cần kết nối được backend và topic phải đã được import.

Tạo lại trên macOS từ thư mục gốc project bằng `swift scripts/generate_topic_qr.swift`. Script dùng Core Image để tạo PNG, sau đó dùng Vision đọc lại từng file để xác minh nội dung. Không cài thêm thư viện hoặc sửa Dataset/database. [Manifest](manifest.json) ghi ID, tên và payload của từng mã.

| Topic | Tên chủ đề | Ảnh QR |
| --- | --- | --- |
| TOPIC001 | Khái quát Bảo tàng Đà Nẵng | [PNG](TOPIC001.png) |
| TOPIC002 | Thiên nhiên | [PNG](TOPIC002.png) |
| TOPIC003 | Hệ sinh thái biển | [PNG](TOPIC003.png) |
| TOPIC004 | Địa chất khoáng sản | [PNG](TOPIC004.png) |
| TOPIC005 | Đà Nẵng thời tiền – sơ sử; văn hóa Sa Huỳnh | [PNG](TOPIC005.png) |
| TOPIC006 | Đà Nẵng thời kỳ văn hóa Champa | [PNG](TOPIC006.png) |
| TOPIC007 | Làng xã | [PNG](TOPIC007.png) |
| TOPIC008 | Đà Nẵng – thương cảng sầm uất thời Nguyễn | [PNG](TOPIC008.png) |
| TOPIC009 | Đà Nẵng thời phong kiến | [PNG](TOPIC009.png) |
| TOPIC010 | Đô thị Đà Nẵng thời thuộc Pháp (1888–1945) | [PNG](TOPIC010.png) |
| TOPIC011 | Văn hóa xã hội thời thuộc Pháp | [PNG](TOPIC011.png) |
| TOPIC012 | Đà Nẵng 1945–1975: đời sống đô thị | [PNG](TOPIC012.png) |
| TOPIC013 | Cuộc chiến với liên quân Pháp – Tây Ban Nha (1858–1860) | [PNG](TOPIC013.png) |
| TOPIC014 | Các phong trào yêu nước tại Đà Nẵng trước 1930 | [PNG](TOPIC014.png) |
| TOPIC015 | Phong trào cách mạng tại Đà Nẵng 1930–1945 | [PNG](TOPIC015.png) |
| TOPIC016 | Đà Nẵng trong kháng chiến chống thực dân Pháp (1945–1954) | [PNG](TOPIC016.png) |
| TOPIC017 | Đà Nẵng trong kháng chiến chống đế quốc Mỹ (1954–1975) | [PNG](TOPIC017.png) |
| TOPIC018 | Biệt động thành Đà Nẵng | [PNG](TOPIC018.png) |
| TOPIC019 | Căn cứ Mõm Nỏ | [PNG](TOPIC019.png) |
| TOPIC020 | Khuất Thúc Cự – Chủ tịch Ủy ban kháng chiến huyện Tam Kỳ | [PNG](TOPIC020.png) |
| TOPIC021 | Trong cánh cửa lao tù | [PNG](TOPIC021.png) |
| TOPIC022 | Chiến công của Mẹ Nhu và bảy dũng sĩ Thanh Khê (26/12/1968) | [PNG](TOPIC022.png) |
| TOPIC023 | Căn cứ cách mạng K20 | [PNG](TOPIC023.png) |
| TOPIC024 | 76 ngày đêm sôi sục đấu tranh của Đà Nẵng (1966) | [PNG](TOPIC024.png) |
| TOPIC025 | Phong trào đấu tranh của học sinh, sinh viên | [PNG](TOPIC025.png) |
| TOPIC026 | Đặc khu ủy Quảng Đà | [PNG](TOPIC026.png) |
| TOPIC027 | Chiến dịch giải phóng Đà Nẵng (29/3/1975) | [PNG](TOPIC027.png) |
| TOPIC028 | Chứng tích chiến tranh; Đà Nẵng – kho bom đạn khổng lồ | [PNG](TOPIC028.png) |
| TOPIC029 | Chất khai quang và hiểm họa “da cam”; khắc phục hậu quả chiến tranh | [PNG](TOPIC029.png) |
| TOPIC030 | Đà Nẵng thời “bao cấp” (1975–1986) | [PNG](TOPIC030.png) |
| TOPIC031 | Đà Nẵng những năm đầu “đổi mới” (1987–1997) | [PNG](TOPIC031.png) |
| TOPIC032 | Đà Nẵng tương lai | [PNG](TOPIC032.png) |
| TOPIC033 | Văn hóa người Việt xứ Quảng; sinh hoạt cộng đồng làng xã | [PNG](TOPIC033.png) |
| TOPIC034 | Văn hóa biển | [PNG](TOPIC034.png) |
| TOPIC035 | Nghề nông truyền thống | [PNG](TOPIC035.png) |
| TOPIC036 | Nghề thủ công truyền thống | [PNG](TOPIC036.png) |
| TOPIC037 | Nghệ thuật trình diễn | [PNG](TOPIC037.png) |
| TOPIC038 | Đèn cổ | [PNG](TOPIC038.png) |
