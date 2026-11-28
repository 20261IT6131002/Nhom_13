# Rà soát giao diện Tkinter — Phase 1K.2C

## Mốc trước khi sửa

Git ở `057264a907ef4f39c41f25f2af30b45907b160c2`, working tree và index
sạch. Preflight dùng `event_management_test` với `event_test` và 10 bảng
trống. Đã đối chiếu SHA-256 của ba JSON Phase 1K.2B. Hồi quy trước sửa
đạt 532/532 trong 145,29 giây, exit code 0, đủ năm nhóm với 0 Failed,
0 Errors và 0 Skipped.

## Vấn đề ghi nhận trước khi sửa

| Mã | Màn hình và điều kiện | Hiện tượng, ảnh hưởng và hướng xử lý |
|---|---|---|
| UI-01 | Đăng ký → Người tham dự, 1.180×720, 25.000 đăng ký và 5.000 người tham dự | Heartbeat p95 204,7 ms. Phép đo tách pha chỉ ra lượt chèn 5.000 dòng liên tiếp trên main thread chiếm phần lớn thời gian callback. Chia lượt chèn và hủy phần còn lại khi thoát view. |
| UI-02 | Người tham dự, thông báo lỗi đọc/lưu/xóa | Một số nhánh hiển thị nguyên văn ngoại lệ trong UI. Dùng thông báo thao tác an toàn và giữ thông báo nghiệp vụ cụ thể từ các lớp lỗi kiểm soát được. |
| UI-03 | Khoản chi, 1.180×720 | Cụm lọc và thêm khoản chi tranh chiều ngang, làm nút Thêm chạm vùng cắt. Nhóm nút vào hàng riêng để giữ đủ ô lọc và thao tác ở cửa sổ hẹp. |
| UI-04 | Thêm sự kiện, cửa sổ cha 960×600 và Tk scaling 150% | Hai gợi ý định dạng ngày bị cắt. Chiều cao dialog cố định làm phần nhập cạnh tranh chỗ với nút khi thực sự tăng cỡ chữ. Rút gọn gợi ý, cho phần nhập cuộn và giữ nút ở cuối. |
| UI-05 | Sidebar Admin, cửa sổ thấp hoặc font lớn | Danh sách menu và tài khoản dùng chung một vùng xếp dọc cố định. Trang cuối và đăng xuất không có vùng dự phòng khi cao hơn viewport. Cho menu cuộn và dành vùng cố định cho thông tin tài khoản và đăng xuất. |
| UI-06 | Danh sách đăng ký, 960×600 | Ba bộ lọc chen với hai nút, làm nhãn người tham dự bị cắt. Tách nút thao tác xuống hàng dưới và dành đủ chiều ngang cho tiêu đề cột. |
| UI-07 | Đăng ký tài khoản, 960×600, tạo mới widget ở Tk scaling 150% | Focus bàn phím tới nút quay lại nhưng nút nằm dưới viewport. Gắn cuộn theo focus cho nút và ô nhập. |
| UI-08 | Dialog Đăng ký, đóng lúc truy vấn sức chứa còn chạy | Lượt hồi quy đầu sau sửa có 535 bài đạt nhưng ghi cảnh báo khi `Variable.__del__` chạy ngoài main thread. Dấu vết tạo biến chỉ tới bốn biến của dialog. Giải phóng chúng trong `destroy()` trên main thread và để worker giữ service thay vì giữ dialog. |

## Phạm vi rà soát và thay đổi

Launcher `app.main` mở các màn hình thật với adapter MySQL test. Dùng
fixture tổng hợp đã seed. Thao tác GUI không chạy SMTP và không gửi mail.

| Nhóm | Màn hình rà soát |
|---|---|
| Xác thực | Đăng nhập, đăng ký, hồ sơ cá nhân, đổi mật khẩu |
| Admin | Tổng quan, tài chính, báo cáo sự kiện, địa điểm, sự kiện, người tham dự, đăng ký và check-in, khoản chi, danh mục chi phí, nhà tài trợ, khoản tài trợ, email, lịch sử gửi, tài khoản |
| User | Trang chủ, khám phá, chi tiết sự kiện, sự kiện của tôi, lịch sử và hồ sơ cá nhân |
| Dialog | Ảnh và đo riêng form thêm sự kiện. Hồi quy có các luồng mở, lưu, hủy, xem chi tiết, xác nhận và lỗi cho các phân hệ đang có test. |

Giữ màu, Segoe UI, ttk, trạng thái nghiệp vụ bằng chữ và các style
đang có. Bảng dùng chiều cao dòng tối thiểu hiện có, tăng theo chiều cao
font nếu cần. Sidebar Admin chia vùng menu cuộn và cụm tài khoản cố định.
Form xác thực cuộn đến ô hoặc nút vừa nhận focus. Form tạo/sửa sự kiện
có phần nhập cuộn và thanh nút riêng. Khoản chi và đăng ký dùng hàng nút
riêng bên dưới bộ lọc. Dashboard dùng cùng khung cuộn như sidebar và form
sự kiện, tiếp tục dùng bố cục, dữ liệu và phép tính sẵn có.

Các thao tác từ màn hình cũ bị loại bằng cơ chế hủy worker đã có và
hủy timer render khi view bị đóng. Bảng Người tham dự giữ thứ tự và
đủ dữ liệu trả về, chỉ bật thao tác dòng và báo tổng sau đợt cuối. Các
luồng Đăng ký và Check-in tiếp tục dùng đợt 500 dòng của Phase 1K.2B.
Kiểm tra nghiệm thu bổ sung đối chiếu 1.201 ID theo thứ tự ở mỗi bảng,
gồm số thứ tự cột, khóa thao tác sau đợt đầu 500 dòng, tổng cuối và
timer đã dọn. Hai ca độc lập đều đạt, dùng widget Tkinter thật và
service giả lập. Xem
[render-acceptance.log](D:/Desktop/Nhom_13/phase-1k2c-evidence/render-acceptance.log).

## Phân tích chuyển màn hình

Lượt profile riêng chứng minh khi đóng view Đăng ký ngay lúc worker
đang đọc, tạo view Người tham dự mất khoảng 6–8 ms. Hủy view Đăng ký
mất 3–5 ms và hủy timer đã đo dưới 0,04 ms mỗi lượt. Callback nhận
5.000 người tham dự mất khoảng 200–275 ms trong tình huống này, gồm
190–260 ms trong các lượt gọi chèn Treeview. Khi mở Người tham dự riêng,
callback chèn cùng số dòng mất khoảng 49–52 ms. Các mốc profile là
wall time. Chênh lệch khi I/O nền còn hoạt động chưa được phân rã tiếp
thành thời gian chờ bộ lập lịch và thời gian thực thi Tcl.

Độ trễ được xử lý ở view Người tham dự bằng đợt tối đa 500 dòng,
nhường event loop giữa hai đợt. Luồng chuyển màn hình của runner
đối chứng dùng cùng một widget cũ bị hủy và một widget mới được dựng
trên cùng root. Kiểm tra launcher riêng sử dụng các nút sidebar thật
qua toàn bộ vòng đời ứng dụng.

## Đối chứng hiệu năng GUI

Mỗi cặp dùng cùng máy, seed, số dòng, kịch bản, một warm-up và năm lần
đo. P95 thời gian hoàn thành bằng mẫu lớn nhất trong năm lượt. Heartbeat
đo độ trễ cộng thêm ngoài nhịp 20 ms. Đếm khoảng gián đoạn >250 ms theo
toàn bộ khoảng giữa hai nhịp. Không ghi nhận lỗi hay timeout ở hai lượt
GUI. Số liệu này đo event loop và lúc dữ liệu xuất hiện trong widget,
chưa đo thời điểm compositor hiển thị khung hình.

Mốc 221,27 ms thuộc lượt sau tối ưu của Phase 1K.2B. Mốc 204,74 ms
thuộc lượt trước sửa của đối chứng 1K.2C. Tỷ lệ giảm heartbeat 69,00%
và tăng thời gian hiện đủ 30,78% đều tính từ cặp 1K.2C.

| Kịch bản | Số đăng ký | Heartbeat p95, ms | Heartbeat max, ms | Hiện đủ p95, ms | Gián đoạn >250 ms |
|---|---:|---:|---:|---:|---:|
| Chuyển màn hình lúc I/O | 500 | 9,61 → 10,04 | 10,02 → 10,04 | 122,58 → 85,37 | 0 → 0 |
| Chuyển màn hình lúc I/O | 5.000 | 11,44 → 9,17 | 14,57 → 10,60 | 138,42 → 146,47 | 0 → 0 |
| Chuyển màn hình lúc I/O | 25.000 | 204,74 → 63,47 | 259,24 → 84,33 | 440,21 → 575,71 | 1 → 0 |
| Mở Đăng ký | 500 | 10,68 → 10,40 | 12,78 → 13,96 | 197,13 → 168,11 | 0 → 0 |
| Mở Đăng ký | 5.000 | 12,08 → 16,78 | 18,48 → 17,42 | 442,04 → 415,39 | 0 → 0 |
| Mở Đăng ký | 25.000 | 16,33 → 19,67 | 40,95 → 63,47 | 1.491,69 → 1.695,99 | 0 → 0 |
| Mở rồi lọc Đăng ký | 500 | 8,42 → 9,89 | 12,23 → 13,03 | 420,46 → 335,73 | 0 → 0 |
| Mở rồi lọc Đăng ký | 5.000 | 16,72 → 15,90 | 18,81 → 17,18 | 675,36 → 636,53 | 0 → 0 |
| Mở rồi lọc Đăng ký | 25.000 | 18,41 → 20,26 | 88,76 → 96,99 | 1.848,57 → 1.923,30 | 0 → 0 |

Mục tiêu heartbeat khi chuyển màn hình đạt cả ba quy mô. Ở 25.000
đăng ký, thời gian hiện đủ màn hình mới dài hơn 135,50 ms và thời gian
hiện đủ bảng Đăng ký dài hơn 204,30 ms. Khi mở riêng Người tham dự ở
quy mô lớn, heartbeat p95 giảm từ 41,29 xuống 14,75 ms, thời gian hiện
đủ tăng từ 162,88 lên 271,45 ms. Đây là chi phí của việc nhường lượt cho
event loop trong lúc dựng bảng.

## Bố cục và DPI

Màn hình máy đo là 1.536×864, DPI thật của cửa sổ Windows là 96
(100%). Cửa sổ đạt kích thước yêu cầu tại 960×600, 1.180×720 và
1.366×768. Yêu cầu 1.920×1.080 bị hệ thống giới hạn còn 1.540×845
trong phép đo client, nên chưa nghiệm thu 1.920×1.080 thực.

Mỗi lượt launcher có 277 quan sát geometry, gồm 23 màn hình hoặc tab
ở ma trận bốn kích thước yêu cầu và ba mức Tk scaling mô phỏng 100%,
125% và 150%, cùng một phép đo dialog Sự kiện. Ma trận đổi scaling trên
widget đang mở. Test bổ sung tạo widget mới ở scaling 150% để kiểm tra
trường hợp font và kích thước được tính ngay lúc khởi tạo. Với cửa sổ
960×600 ở phép thử này, baseline có nút Đăng xuất bị ẩn và focus
của nút quay lại form đăng ký nằm ngoài viewport. Sau sửa, cả hai đều
truy cập được. Nút Thêm khoản chi nằm gọn trong cửa sổ 960×600 và
1.180×720 ở audit sau sửa. Các nút sâu trong tab Dashboard vẫn nằm
trong nội dung cuộn, có thể cuộn tới cùng các biểu đồ.

Nội dung Việt, điều khiển chính, khoảng trống, thanh cuộn và các
trạng thái được đối chiếu bằng ảnh và test widget. Dữ liệu dài trong
bảng vẫn xem qua cuộn ngang và màn hình chi tiết. Chưa kiểm chứng DPI
Windows thật 125% và 150%, màn hình nhiều monitor hoặc mọi dialog ở
tất cả các mức scaling.

## Vòng đời widget và bộ nhớ

Mỗi lượt launcher thực hiện 40 lần chuyển qua Dashboard, Đăng ký,
Người tham dự và Tài khoản. Sau phiên Admin, ba phiên User lần lượt
mở trang chủ, khám phá, sự kiện của tôi và lịch sử, rồi đăng xuất. Lượt
có mở và đóng form Sự kiện, hồ sơ và đổi mật khẩu. Phép đo switch riêng
kiểm tra trường hợp worker còn chạy. Regression test kiểm tra timer
render đã hủy khi rời view. Các test phiên sẵn có kiểm tra callback
cũ khi đổi phiên hoặc thu hồi quyền.

| Mốc | Working set trước, MiB | Working set sau, MiB | Widget trước/sau | Job `after` trước/sau |
|---|---:|---:|---:|---:|
| Trang Sự kiện trước vòng lặp | 64,45 | 63,86 | 54 / 57 | 1 / 1 |
| Sau 12 lần chuyển | 65,08 | 64,44 | 58 / 61 | 1 / 1 |
| Sau 24 lần chuyển | 65,25 | 64,61 | 58 / 61 | 1 / 1 |
| Sau 40 lần chuyển | 65,84 | 65,73 | 58 / 61 | 1 / 1 |
| Sau đăng xuất Admin | 65,84 | 65,73 | 21 / 21 | 0 / 0 |
| Sau phiên User thứ ba | 65,76 | 66,32 | 21 / 21 | 0 / 0 |

Chỉ còn thread chính tại tám checkpoint ở mỗi lượt. Chênh lệch ba
widget Admin là khung, canvas và thanh cuộn của sidebar. Các lần lấy
mẫu gọi GC trên main thread. Working set do Windows báo bao gồm
Python và tài nguyên native, chịu ảnh hưởng của allocator và hệ điều
hành. Vòng hữu hạn này chưa đủ để kết luận về bộ nhớ khi chạy nhiều giờ.

## Minh chứng

Đã lưu 28 ảnh trước và 28 ảnh sau từ cửa sổ Tkinter thực trên launcher
và fixture MySQL test. Ảnh so sánh dùng cùng kích thước và dữ liệu
tổng hợp. ID tự tăng và thời điểm tạo của từng lượt seed có thể khác
giữa hai ảnh. Không lưu mật khẩu hay token trong ảnh.

- [Ảnh trước sửa](D:/Desktop/Nhom_13/phase-1k2c-evidence/before)
- [Ảnh sau sửa](D:/Desktop/Nhom_13/phase-1k2c-evidence/after)
- [Geometry và vòng đời trước](D:/Desktop/Nhom_13/phase-1k2c-evidence/before/audit.json)
- [Geometry và vòng đời sau](D:/Desktop/Nhom_13/phase-1k2c-evidence/after/audit.json)
- [GUI benchmark trước](D:/Desktop/Nhom_13/phase-1k2c-evidence/gui-before.json)
- [GUI benchmark sau](D:/Desktop/Nhom_13/phase-1k2c-evidence/gui-after.json)
- [Dữ liệu profile theo pha](D:/Desktop/Nhom_13/phase-1k2c-evidence/profile-before.trace.json)
- [Danh sách SHA-256](D:/Desktop/Nhom_13/phase-1k2c-evidence/SHA256SUMS.txt)

## Kiểm thử hồi quy

- GUI component thêm một ca focus form đăng ký và sidebar Admin ở scaling
  150%. GUI flow mock thêm ba ca, gồm bảo toàn thứ tự và hủy lượt render
  Người tham dự, form Sự kiện cuộn với thanh nút cố định và giải phóng
  biến Tk của dialog Đăng ký trong lúc worker còn chạy. Mở rộng ca
  lỗi đọc Người tham dự để kiểm tra ngoại lệ database có nội dung nội bộ.
- Hai kiểm thử tái hiện render đồng bộ và lộ thông báo kỹ thuật đều thất
  bại trên code gốc, sau đó đạt với bản sửa. Bộ kiểm tra Tkinter mục tiêu
  đạt 8/8 với mock. Audit launcher và hai benchmark dùng MySQL test thật.
- Ca giải phóng biến Tk thất bại trên dialog cũ và đạt sau sửa. Lượt
  hồi quy phát hiện cảnh báo được giữ ở
  [regression-render-warning.log](D:/Desktop/Nhom_13/phase-1k2c-evidence/regression-render-warning.log).
- Integration chạy riêng sau sửa vòng đời đạt 90/90 trong 61,88 giây
  tính cả preflight, exit code 0. Xem
  [integration-final.log](D:/Desktop/Nhom_13/phase-1k2c-evidence/integration-final.log).
- AST tương thích cú pháp Python 3.11 trên 111 file, import trên Python
  3.14.5 và `pip check` đạt. Đây là phép kiểm tra cú pháp Python 3.11.
  Toàn bộ suite chạy bằng Python 3.14.5.

| Nhóm | Baseline | Thêm | Đạt cuối | Thời gian |
|---|---:|---:|---:|---:|
| Unit | 196 | 0 | 196 | 6,78 giây |
| Integration MySQL | 90 | 0 | 90 | 62,47 giây |
| GUI component | 149 | 1 | 150 | 10,92 giây |
| GUI flow mock | 53 | 3 | 56 | 18,54 giây |
| GUI flow MySQL | 44 | 0 | 44 | 63,12 giây |
| **Tổng** | **532** | **4** | **536** | **161,85 giây** |

Hai runner cuối có 0 Failed, 0 Errors, 0 Skipped, exit code 0 và không
ghi nhận cảnh báo Tcl/Tkinter. Xem
[regression-final.log](D:/Desktop/Nhom_13/phase-1k2c-evidence/regression-final.log).
`git diff --check` và kiểm tra whitespace file mới đạt. Mốc Git tại
thời điểm chạy bộ kiểm thử này là
`057264a907ef4f39c41f25f2af30b45907b160c2`.

Preflight cuối xác nhận đúng quyền DML của `event_test` và 0 dòng
trên cả 10 bảng test. Fingerprint định nghĩa chín bảng test cũ khớp mốc
trước đó. Database chính vẫn có chín bảng, kiểm tra bằng metadata chỉ
đọc. Schema, quyền và cấu hình được giữ nguyên. Hai runner, từng lượt
benchmark và audit launcher đều bật chốt SMTP.

## Kết quả nghiệm thu trước commit

Integration riêng đạt 90/90 trong 60,32 giây tính cả preflight.
Hồi quy đạt 536/536 trong 159,13 giây, gồm 196 Unit, 90 Integration
MySQL, 150 GUI component, 56 GUI flow mock và 44 GUI flow MySQL.
Cả hai runner có 0 Failed, 0 Errors, 0 Skipped và exit code 0.
Kiểm tra log không ghi nhận cảnh báo Tcl/Tkinter. Preflight và audit
sau chạy xác nhận 10 bảng test trống, đúng quyền DML và database
chính còn 9 bảng. Hai tệp cấu hình giữ nguyên SHA-256 qua lượt chạy.

Đã tính lại 192 bộ thống kê từ hai JSON GUI, đối chiếu 28 cặp ảnh và
xác minh SHA-256 của 71 tệp minh chứng. Các log nghiệm thu được lưu ở
[integration-acceptance.log](D:/Desktop/Nhom_13/phase-1k2c-evidence/integration-acceptance.log)
và [regression-acceptance.log](D:/Desktop/Nhom_13/phase-1k2c-evidence/regression-acceptance.log).

## Bàn giao Phase 1K.3

Dùng ma trận geometry và ảnh làm mốc cho bản đóng gói. Khi có máy
phù hợp, đo lại 1.920×1.080, DPI Windows thật 125%/150% và dialog
trên nhiều monitor. Chạy lâu hơn để theo dõi working set, số widget,
timer và worker. Chỉ đo thời điểm khung hình nếu có công cụ quan sát
compositor. Tình huống driver MySQL treo thực tế, chạy ứng dụng trên
Python 3.11 và cài đặt sạch với migration 001 đến 002 còn cần kiểm
chứng. Database chính vẫn dùng schema chín bảng trước migration.

## Tệp thay đổi

- Mới `src/event_manager/ui/scroll_panel.py` và tài liệu này.
- Khung ứng dụng `main_window.py` và `theme.py`.
- Các view và dialog `attendee_dialog.py`, `attendee_view.py`,
  `auth_view.py`, `dashboard_view.py`, `dashboard_widgets.py`,
  `event_dialog.py`, `expense_view.py`, `registration_dialog.py`
  và `registration_view.py` trong `src/event_manager/ui/views`.
- Kiểm thử `tests/test_auth_ui.py`, `tests/gui/test_attendees_gui.py`,
  `tests/gui/test_events_gui.py` và `tests/gui/test_registrations_gui.py`.
- Tài liệu `docs/performance-testing.md` bổ sung số liệu Phase 1K.2C
  và giữ nguyên mục Phase 1K.2B.
