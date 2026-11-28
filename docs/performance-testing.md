# Đo hiệu năng toàn ứng dụng — Phase 1K.2B

## Phạm vi và môi trường

Baseline ở commit `ecc6bd4f591be5df9975c4ec8e48d1f856846d34`. Trước
khi sửa, preflight MySQL đạt và hồi quy đạt **531/531**, 162,85 giây,
exit code 0. Handoff Phase 1K.2A đưa K1-05 sang Phase 1K.2B. Mã K1-05
không có mô tả chi tiết trong các tài liệu đang được theo dõi trong Git.
Các kết luận bên dưới dựa vào số liệu đo trong phase này.

Máy Windows 11 build 22000, Intel Core i7-9750H @ 2,60 GHz,
12 CPU logic, 15,86 GiB RAM khả dụng cho hệ điều hành. Python 3.14.5,
MySQL 26.7.0 và Connector/Python 26.10.0. Benchmark dùng
`event_management_test`, tài khoản `event_test` và xác minh đúng bốn
quyền DML trên mỗi bảng. Timeout mở kết nối là 5 giây. Connector không
được cấu hình timeout đọc/ghi riêng trong ứng dụng.

## Cách đo

- SQL đo từ `cursor.execute()` tới khi lấy hết kết quả trên kết nối đã
  xác minh. Kèm `EXPLAIN` thông thường cho SELECT đại diện. Benchmark
  không dùng `EXPLAIN ANALYZE`.
- Service đo toàn bộ lời gọi, gồm xác thực phiên, mở và xác minh
  kết nối test, truy vấn, ánh xạ dữ liệu và đóng kết nối. API Admin dùng
  chính lớp kiểm tra quyền của ứng dụng. API User dùng phiên User thật.
  PBKDF2, salt, throttle, kiểm tra quyền, transaction và khóa giữ nguyên.
- GUI tạo và hiển thị widget Tkinter ở 1180×720, đo tới khi nội dung
  đã xuất hiện. Cửa sổ được map với alpha 0 để tránh lấy focus. Kết quả
  không đo thời gian compositor đưa khung hình ra màn hình. Timer worker
  đo phần tác vụ chạy nền, timer callback đo xử lý kết quả trên main
  thread. Nhiều worker có thể chạy đồng thời nên các timer không cộng
  thành thời gian GUI.
- Heartbeat dùng `after(20, ...)`. Độ trễ là thời gian giữa hai nhịp trừ
  20 ms, giữ mọi mẫu. Mục tiêu nội bộ là p95 ≤ 100 ms và giảm các khoảng
  gián đoạn vượt 250 ms.
- Đọc có 3 warm-up và 30 mẫu. Lưu từng mẫu, min, max, mean, median
  và p95 theo nearest rank `ceil(0,95 × n)`. Không xóa outlier.
  Thử với cache đang ấm, không xóa cache MySQL hay cache hệ điều hành.
  GUI có 1 warm-up và 5 mẫu vì cần lặp chi phí dựng và hủy cửa sổ.
  Ghi có 6 mẫu, chuẩn bị và xác minh dữ liệu bên ngoài timer. Các nhóm
  5 hoặc 6 mẫu có p95 bằng mẫu lớn nhất.
- Mỗi tổ hợp 2, 5 và 10 worker đo một batch có barrier và timeout hữu
  hạn cho đọc, đủ chỗ, tranh chỗ cuối và tranh cùng cặp. Throughput là
  số yêu cầu chia thời gian cả batch. Từ chối đúng nghiệp vụ hiển thị riêng.

## Fixture, kết quả thô và chạy lại

Seed mặc định 1302, đồng hồ nghiệp vụ cố định ở 08:00 ngày 12/04/2035
theo giờ Việt Nam. Các dịch vụ đọc và ghi đều dùng cùng mốc; timeout
phiên và thời gian đo dùng đồng hồ đơn điệu thật. Lịch giữa các sự kiện
được tách theo ngày và phòng. Có bốn trạng thái sự kiện, bốn trạng thái
đăng ký, sự kiện đầy và gần đầy, tài khoản khóa và địa điểm ngừng hoạt
động. Tiền dùng `Decimal`. Bản ghi email đủ trường theo từng trạng thái.
Fixture tài khoản dùng lại một hash PBKDF2 thật trong lúc seed. Các ca
đăng ký tài khoản và đổi mật khẩu thực hiện băm thật với từng lần gọi.

Công cụ từ chối seed nếu 10 bảng test chưa trống. Dữ liệu seed commit
trong một transaction. Mỗi quy mô dùng run ID riêng và đếm chính xác
các ID của mười bảng. Cleanup chọn ID theo tiền tố của đối tượng cha,
ghép cả hai khóa ngoại để xác định bản ghi con, rồi xóa theo thứ tự
khóa ngoại với mệnh đề `WHERE`. Hãy chạy benchmark và regression nối
tiếp trên database test. Khóa MySQL có tên ngăn hai benchmark chạy
cùng lúc. Hai runner hồi quy và benchmark giữ chốt SMTP.

```powershell
python benchmarks/performance_benchmark.py --check
python benchmarks/performance_benchmark.py --run --size all --output D:/Temp/phase-1k2b.json
python run_integration_tests.py --run
python run_all_tests.py
```

Để đối chứng riêng phần render, chạy
`python benchmarks/performance_benchmark.py --run --gui-only --size all --output D:/Temp/phase-1k2b-gui.json`
ở mỗi phiên bản mã nguồn, dùng đường dẫn JSON mới cho từng lượt.

Đầu ra JSON phải là đường dẫn mới. Nếu tiến trình dừng đột ngột, xem
`run_id` được in trước khi seed rồi chạy
`python benchmarks/performance_benchmark.py --cleanup RUN_ID`. Xác nhận
lại bằng `--check`. Cleanup chỉ áp dụng cho run ID đã nhập. Giữ các file
JSON, log và dữ liệu tạm ngoài Git.

## Quy mô thực tế

| Bảng | Nhỏ | Trung bình | Lớn |
|---|---:|---:|---:|
| Địa điểm | 10 | 30 | 100 |
| Sự kiện | 20 | 100 | 500 |
| Người tham dự | 200 | 1.000 | 5.000 |
| Đăng ký | 500 | 5.000 | 25.000 |
| User | 100 | 500 | 2.500 |
| Admin | 1 | 1 | 1 |
| Danh mục chi | 10 | 10 | 10 |
| Khoản chi | 100 | 500 | 2.500 |
| Nhà tài trợ | 20 | 50 | 200 |
| Khoản tài trợ | 40 | 250 | 1.000 |
| Lịch sử email | 200 | 1.000 | 5.000 |
| Seed, ms | 539,0 | 907,9 | 2.058,0 |

## Kết quả backend

P95 tính bằng mili giây. Các dòng gộp nhóm dùng p95 cao nhất trong nhóm
để đối chiếu mục tiêu. JSON có từng thao tác và từng quan sát, gồm
min, max, mean, p50, p95, số thành công, lỗi và timeout. Cả ba quy mô
đều không có lỗi hay timeout trong lần đo đầy đủ.

| Lời gọi hoặc nhóm lời gọi | Nhỏ | Trung bình | Lớn | Mục tiêu service |
|---|---:|---:|---:|---:|
| Login bằng username | 584,31 | 582,75 | 594,96 | 1.500 |
| Login bằng email | 551,65 | 548,43 | 557,20 | 1.500 |
| Xác minh phiên nền | 37,14 | 31,70 | 31,83 | — |
| Tạo tài khoản | 503,46 | 582,14 | 548,50 | — |
| Đổi mật khẩu | 1.041,13 | 1.012,94 | 1.089,40 | — |
| Dashboard tổng quan | 67,32 | 87,18 | 162,98 | 2.000 |
| Dashboard biểu đồ | 62,80 | 63,05 | 83,06 | 2.000 |
| Dashboard lọc sự kiện, trạng thái, ngày | 69,47 | 79,08 | 96,14 | 1.000 |
| Dashboard báo cáo tài chính sự kiện | 62,79 | 64,20 | 63,43 | 2.000 |
| Địa điểm, tìm/lọc/chi tiết | 61,27 | 62,73 | 63,41 | 1.000 cho tìm/lọc |
| Sự kiện, tải/tìm/trạng thái/chi tiết/sức chứa | 62,97 | 64,71 | 63,56 | 1.000 |
| Danh sách người tham dự | 62,68 | 63,69 | 111,34 | 2.000 |
| Tìm theo tên hoặc email và xem chi tiết người tham dự | 61,41 | 63,32 | 66,12 | 1.000 cho tìm |
| Danh sách đăng ký | 62,42 | 97,48 | 354,29 | 3.000 |
| Lọc đăng ký theo sự kiện hoặc trạng thái | 63,14 | 62,81 | 105,99 | 1.000 |
| Admin đăng ký, hủy, kích hoạt lại | 70,26 | 66,32 | 66,37 | 1.000 |
| Check-in | 65,36 | 66,96 | 49,95 | — |
| Chi phí, lọc và tổng thực chi | 62,71 | 63,31 | 84,13 | 2.000 cho tổng |
| Nhà tài trợ, tài trợ, lọc và tổng | 62,36 | 64,82 | 64,53 | 2.000 cho tổng |
| Người nhận email | 64,41 | 98,75 | 316,60 | — |
| Lịch sử email, lọc và xem trước thư | 62,74 | 66,42 | 119,82 | 1.000 cho lọc |
| Tài khoản, tìm/lọc/chi tiết | 63,70 | 66,40 | 85,99 | 1.000 cho tìm/lọc |
| Trang chủ User | 47,51 | 67,24 | 62,77 | — |
| User khám phá, tìm, lọc thời gian và chi tiết | 61,80 | 63,77 | 63,53 | 1.000 |
| User danh sách và chi tiết lịch sử | 62,66 | 62,51 | 63,02 | 1.000 |
| User đăng ký, hủy và đăng ký lại | 66,61 | 83,05 | 66,61 | 1.000 |

Mọi service có mục tiêu đều đạt ở cả ba quy mô. API Admin Events hiện
có lọc trạng thái. Phép đo khoảng ngày chạy qua Dashboard và User Portal
vì Events Admin chưa có tham số này. Các ca email chỉ đo đọc và xem trước.
Độ trễ SMTP và xử lý lô gửi không nằm trong số liệu.

`EXPLAIN` ở 25.000 đăng ký cho thấy danh sách đầy đủ quét bảng và sắp
xếp theo `registered_at, registration_id`. Truy vấn lọc sự kiện dùng
`uq_registrations_event_attendee` rồi sort. P95 SQL lần lượt 154,61
và 0,73 ms. Tìm người tham dự theo chuỗi con trên năm cột quét 5.000
dòng, p95 SQL 6,18 ms. Không có bằng chứng endpoint này cần thêm index
ở quy mô đã đo. Không đề xuất sửa schema trong phase này.

## Concurrency

Mỗi hàng ở quy mô lớn là một batch. Cột p95 và throughput lần lượt
theo 2, 5 và 10 worker.

| Kịch bản | P95, ms | Throughput, yêu cầu/giây | Thành công | Từ chối đúng nghiệp vụ |
|---|---:|---:|---:|---:|
| Đọc chi tiết | 53,6 / 68,4 / 57,1 | 36,6 / 70,2 / 161,7 | 2 / 5 / 10 | 0 / 0 / 0 |
| Đăng ký còn đủ chỗ | 70,3 / 73,6 / 88,1 | 27,9 / 63,4 / 107,7 | 2 / 5 / 10 | 0 / 0 / 0 |
| Tranh chỗ cuối | 67,4 / 60,2 / 60,8 | 29,1 / 79,7 / 155,9 | 1 / 1 / 1 | 1 / 4 / 9 |
| Tranh cùng cặp | 63,1 / 61,3 / 64,7 | 31,1 / 78,5 / 144,8 | 1 / 1 / 1 | 1 / 4 / 9 |

Cả ba quy mô có cùng số thành công và từ chối đúng cho từng mức worker.
Tổng cộng 36 batch, 204 yêu cầu, 120 thành công, 84 từ chối theo
nghiệp vụ, 0 lỗi hệ thống, deadlock hoặc lock timeout ghi nhận. Số dòng
trong MySQL được đọc độc lập sau batch và đều khớp. JSON ghi thời gian
hoàn thành và từng yêu cầu cho cả 36 batch.

## GUI Tkinter trước khi tối ưu

P95 từ mở hoặc thao tác widget tới khi dữ liệu xuất hiện, đơn vị ms.

| Luồng | Nhỏ | Trung bình | Lớn |
|---|---:|---:|---:|
| Dashboard | 361,4 | 323,0 | 355,9 |
| Danh sách người tham dự | 107,7 | 114,5 | 193,7 |
| Mở danh sách và tìm người tham dự | 197,8 | 219,5 | 310,2 |
| Danh sách đăng ký | 248,6 | 367,0 | 958,7 |
| Mở danh sách và lọc đăng ký | 462,8 | 642,0 | 1.357,5 |
| Danh sách tài khoản | 109,2 | 115,1 | 168,3 |
| Trang chủ User | 114,2 | 110,6 | 114,6 |
| Đóng màn hình đăng ký đang tải và mở người tham dự | 122,9 | 169,8 | 433,3 |

Ở 25.000 đăng ký, SQL danh sách p95 154,6 ms, service 354,3 ms,
worker trên màn hình 424,2 ms và callback Tkinter 492,4 ms. Callback
chèn cả 25.000 dòng trong một lượt xử lý. Heartbeat p95 476,8 ms,
lớn nhất 489,5 ms. Luồng mở rồi lọc cũng có lúc trễ 505,9 ms.

## Đối chứng sau khi chia đợt render

Chạy `--gui-only` trước và sau thay đổi. Hai lượt dùng chung máy, seed,
phân bố, quy mô, widget, điều kiện đủ dòng và số vòng lặp. P95 theo ms,
phần trăm dương là giảm thời gian. Luồng lọc gồm mở danh sách đầy đủ rồi
chọn một sự kiện, nên thời gian có cả hai lượt tải.

| Chức năng hoặc chỉ số | Quy mô | P95 trước | P95 sau | Thay đổi | Kết luận |
|---|---|---:|---:|---:|---|
| Hiện đủ danh sách | Nhỏ | 210,79 | 207,49 | +1,56% | Gần như tương đương |
| Hiện đủ danh sách | Trung bình | 375,81 | 454,58 | −20,96% | Chậm hơn |
| Hiện đủ danh sách | Lớn | 977,45 | 1.649,73 | −68,78% | Chậm hơn |
| Heartbeat khi tải danh sách | Nhỏ | 12,52 | 12,81 | −2,32% | Đạt |
| Heartbeat khi tải danh sách | Trung bình | 76,87 | 12,26 | +84,05% | Đạt |
| Heartbeat khi tải danh sách | Lớn | 461,88 | 16,72 | +96,38% | Đạt |
| Mở danh sách rồi lọc | Lớn | 1.431,08 | 1.932,26 | −35,02% | Chậm hơn |
| Heartbeat khi mở rồi lọc | Lớn | 98,23 | 20,39 | +79,24% | Đạt |
| Heartbeat khi chuyển màn hình lúc I/O | Lớn | 209,25 | 221,27 | −5,75% | Còn vượt 100 ms |

Phân bố của hai chỉ số chính ở 25.000 đăng ký, đơn vị ms.

| Chỉ số | Min | Mean | Median | P95 | Max |
|---|---:|---:|---:|---:|---:|
| Hiện đủ danh sách trước sửa | 900,05 | 934,04 | 922,13 | 977,45 | 977,45 |
| Hiện đủ danh sách sau sửa | 1.612,54 | 1.625,92 | 1.624,42 | 1.649,73 | 1.649,73 |
| Heartbeat trước sửa | 0,15 | 32,88 | 1,05 | 461,88 | 491,91 |
| Heartbeat sau sửa | 0,05 | 4,06 | 2,02 | 16,72 | 62,41 |

Màn hình đăng ký chèn tối đa 500 dòng mỗi callback, hủy đợt chèn còn
lại nếu có yêu cầu lọc mới hoặc view bị đóng, và mở thao tác trên dòng
khi lượt tải hoàn thành. Số lượng, thứ tự và nội dung hiển thị giữ nguyên.
Regression test mới xác minh giao diện có thể nhận bộ lọc mới khi đang
chèn dở, kết quả cũ dừng chèn và hủy view dọn callback chờ. Test này thất
bại trên code cũ và đạt sau khi sửa.

Kiểm tra nghiệm thu riêng bằng Tkinter và service giả lập đã đối chiếu
1.201 ID theo đúng thứ tự qua ba đợt render. Các nút xem, check-in và
hủy bị khóa khi render dở. Sau đổi bộ lọc, giao diện hiển thị đúng ba
dòng trả về và xóa lựa chọn trước đó.

Ở quy mô lớn, heartbeat lớn nhất khi mở danh sách giảm từ 491,91 xuống
62,41 ms. Khi mở rồi lọc, số này giảm từ 546,26 xuống 85,81 ms. Callback
trả kết quả ban đầu giảm từ 491,61 xuống 29,98 ms p95. Timer callback
sau sửa chỉ bao gồm đợt đầu. Các đợt sau và thời gian chờ giữa đợt nằm
trong số đo toàn màn hình. Vì vậy lợi ích là vòng lặp nhận sự kiện sớm
hơn trong lúc dựng bảng, đi kèm thời gian chờ đủ dữ liệu dài hơn.

Trong ca chuyển màn hình quy mô lớn sau sửa, callback nhận dữ liệu của
màn hình người tham dự đạt p95 243,63 ms. Heartbeat p95 là 221,27 ms,
vượt mục tiêu nội bộ 100 ms. Heartbeat lớn nhất là 245,42 ms dư so
với nhịp 20 ms, tức khoảng giữa hai nhịp gần 265,42 ms. Các phép đo chưa
xác định nguyên nhân gốc của độ trễ trong luồng này.

## Dữ liệu đo và giới hạn

Bản sao dữ liệu đo nằm ngoài repository trong
`D:/Desktop/Nhom_13/phase-1k2b-evidence`. Đã đối chiếu SHA-256 với
bản gốc và tính lại toàn bộ 474 bộ thống kê theo mẫu thô.

- [Baseline đầy đủ](D:/Desktop/Nhom_13/phase-1k2b-evidence/baseline.json)
- [Đối chứng GUI trước sửa](D:/Desktop/Nhom_13/phase-1k2b-evidence/gui-before.json)
- [Đối chứng GUI sau sửa](D:/Desktop/Nhom_13/phase-1k2b-evidence/gui-after.json)
- [Danh sách SHA-256](D:/Desktop/Nhom_13/phase-1k2b-evidence/SHA256SUMS.txt)

JSON lưu tất cả mẫu thời gian, thống kê, kết quả và số dòng đã dọn. Lượt
baseline đầy đủ dọn thêm 12 đăng ký sinh ra trong các batch concurrency
mỗi quy mô. Hai lượt chỉ đo GUI dọn đúng số dòng đã seed.
Không ghi nhận lỗi hay timeout ở cả ba lượt benchmark được báo cáo.

Phép đo dùng một máy Windows và MySQL cục bộ, cache ấm, một batch mỗi tổ
hợp concurrency. Kết quả chưa xác định mức tải bền vững, ảnh hưởng độ trễ
mạng hay hành vi khi driver treo lúc đọc/ghi. Chưa đo RSS theo thời gian
hoặc độ trễ khung hình của compositor. Đối chứng sau sửa tập trung vào
GUI. Các số đo SQL và service đến từ baseline vì thay đổi sản phẩm chỉ
nằm trong cách render danh sách.

## Hồi quy và an toàn dữ liệu

| Nhóm | Baseline đạt | Nghiệm thu đạt | Thời gian nghiệm thu |
|---|---:|---:|---:|
| Unit | 196 | 196 | 5,96 giây |
| Integration MySQL | 90 | 90 | 54,94 giây |
| GUI component | 149 | 149 | 9,89 giây |
| GUI flow mock | 52 | 53 | 16,67 giây |
| GUI flow MySQL | 44 | 44 | 57,54 giây |
| **Tổng** | **531** | **532** | **145,01 giây** |

Hồi quy cuối có 0 Failed, 0 Errors, 0 Skipped, exit code 0.
`run_integration_tests.py --run` chạy riêng đạt 90/90, 54,94 giây
tính cả preflight, exit code 0, không có test bị bỏ qua. Không ghi nhận
cảnh báo Tcl/Tkinter trong kết quả kiểm thử. Kiểm tra cú pháp theo
Python 3.11, import trên Python 3.14.5, `pip check` và
`git diff --check` đều đạt.

Preflight cuối kiểm tra `event_test` có đúng các quyền DML trên database
test và đếm 0 dòng trên cả 10 bảng. Fingerprint định nghĩa chín bảng
test cũ khớp mốc trước đó. Database chính vẫn có chín bảng, được kiểm tra
bằng metadata chỉ đọc. Phase này giữ nguyên schema, quyền, các file
cấu hình và chốt SMTP của hai runner. Benchmark cũng bật chốt SMTP.

Mã sản phẩm chỉ sửa `registration_view.py`. Thay đổi còn lại là
`test_registrations_gui.py`, ba file trong `benchmarks/` và báo cáo này.

## Bàn giao Phase 1K.2C

Dùng ba JSON làm mốc, ưu tiên xác minh luồng chuyển từ đăng ký sang người
tham dự với dữ liệu lớn và cửa sổ hiện trên màn hình. Đo riêng thời gian
hủy widget, xóa Treeview, chạy callback, xử lý `after` và các thao tác
khác trên main thread để xác định nguyên nhân độ trễ. Kiểm tra thao tác
bằng bàn phím, DPI và cuộn bảng trong lúc chèn từng đợt. Nếu cần giảm
thời gian hiện đủ danh sách, đo thời gian từng đợt trước khi đổi kích
thước đợt hoặc cân nhắc phân trang. Giữ tiêu chí tổng số, lọc, sắp xếp,
lựa chọn dòng và quyền truy cập chính xác.

## Đo bổ sung Phase 1K.2C

So sánh riêng với hai lượt GUI của Phase 1K.2C, cùng seed 1302,
ba quy mô, 1 warm-up và 5 lượt mỗi kịch bản. Giữ nguyên số liệu
Phase 1K.2B ở trên.

| Số đăng ký | Heartbeat p95 khi chuyển, trước → sau | Heartbeat max, trước → sau | Hiện đủ màn hình mới p95, trước → sau | Khoảng giữa nhịp > 250 ms |
|---:|---:|---:|---:|---:|
| 500 | 9,61 → 10,04 ms | 10,02 → 10,04 ms | 122,58 → 85,37 ms | 0 → 0 |
| 5.000 | 11,44 → 9,17 ms | 14,57 → 10,60 ms | 138,42 → 146,47 ms | 0 → 0 |
| 25.000 | 204,74 → 63,47 ms | 259,24 → 84,33 ms | 440,21 → 575,71 ms | 1 → 0 |

Ở quy mô lớn, heartbeat đạt mục tiêu nội bộ 100 ms với thời gian hiện
đủ màn hình mới tăng 30,8%. Profile trước sửa đo được khoảng 200–275 ms
trong lượt render 5.000 người tham dự, trong đó phần lớn là chèn
Treeview. Hủy màn hình cũ mất 3–5 ms. Sau sửa, Người tham dự chèn theo
đợt 500 dòng và nhường main loop giữa các đợt.

Heartbeat p95 khi mở và lọc Đăng ký ở quy mô lớn lần lượt từ 16,33
và 18,41 ms thành 19,67 và 20,26 ms. P95 hiện đủ bảng lần lượt từ
1.491,69 và 1.848,57 ms thành 1.695,99 và 1.923,30 ms. Các sample GUI
có 0 lỗi và 0 timeout. Heartbeat là độ trễ cộng thêm trên nhịp 20 ms.
Đếm gián đoạn theo khoảng giữa hai nhịp, nên dùng số đo heartbeat cộng
20 ms để so với 250 ms.

- [GUI trước sửa](D:/Desktop/Nhom_13/phase-1k2c-evidence/gui-before.json)
- [GUI sau sửa](D:/Desktop/Nhom_13/phase-1k2c-evidence/gui-after.json)
- [Profile tách pha trước sửa](D:/Desktop/Nhom_13/phase-1k2c-evidence/profile-before.trace.json)
- [Rà soát giao diện](ui-quality-review.md)
