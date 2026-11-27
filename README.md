# Nhom_13
Ứng dụng Quản lý Sự kiện với Tkinter và MySQL

## Trạng thái hiện tại - Phase 1L.5

Ứng dụng mở tại màn hình đăng nhập. Admin vào Dashboard và có mục
Quản lý tài khoản để tìm kiếm, lọc, xem chi tiết, khóa và mở khóa.
Các API nghiệp vụ quản trị kiểm tra phiên và quyền Admin trước khi
thực thi. User có trang chủ cá nhân, có thể khám phá sự kiện công khai,
đăng ký, hủy, đăng ký lại, xem lịch sử và quản lý hồ sơ, mật khẩu.
Xem [cổng người tham gia](docs/user-portal.md).
Xem [tài liệu tài khoản](docs/accounts-backend.md) và
[ma trận phân quyền](docs/authorization.md).
Xem [kiểm thử xác thực qua launcher](docs/authentication-e2e-testing.md)
để biết phạm vi nghiệm thu và cách chạy lại.

Ứng dụng có bộ khung desktop bằng Tkinter/ttk, thanh điều hướng và lớp kết nối
MySQL. Lệnh kiểm tra database đọc cấu hình, kết nối server và đối chiếu tên các
bảng với danh sách yêu cầu của schema SQL. Backend Venues đã có model,
repository, service và transaction cho CRUD địa điểm. Mục Địa điểm đã tích hợp
backend vào giao diện Tkinter để thêm, sửa, tìm kiếm, lọc, đổi trạng thái và xóa.
Bộ kiểm thử hồi quy chạy unit test, integration test và GUI automation bằng
một lệnh. Màn hình Sự kiện đã tích hợp tìm kiếm, lọc, xem chi tiết, CRUD và
chuyển trạng thái. Xem [bàn giao EventService](docs/events-backend.md) để biết
các quy tắc lịch, địa điểm và sức chứa. Màn hình Người tham dự hỗ trợ tìm
kiếm, xem chi tiết, thêm, sửa và xóa hồ sơ.
Xem [bàn giao AttendeeService](docs/attendees-backend.md) để biết ràng buộc
email và dữ liệu tham chiếu. Màn hình Đăng ký / Check-in hỗ trợ lọc, đăng ký,
hủy, đăng ký lại và check-in.
Xem [bàn giao RegistrationService](docs/registrations-backend.md).
Màn hình Chi phí hỗ trợ CRUD danh mục và khoản chi, lọc theo sự kiện và danh
mục, và tính tổng thực chi. Xem [bàn giao backend Chi phí](docs/expenses-backend.md).
Mục Quản lý tài trợ có hai tab Nhà tài trợ và Khoản tài trợ. Khi lọc theo
sự kiện, giao diện hiển thị tổng cam kết, thực nhận và phần chưa nhận.
Xem [bàn giao backend Tài trợ](docs/sponsorships-backend.md).
Mục Quản lý email cho phép soạn và xem trước thư mời hoặc nhắc lịch, chọn
người nhận hợp lệ và gửi sau khi xác nhận. Kết quả gửi hiển thị riêng cho
từng người. Tab Lịch sử gửi hỗ trợ lọc và xem chi tiết theo địa chỉ đã dùng
khi gửi. Lịch sử lưu tiêu đề và kết quả gửi, không lưu nội dung thư.
Có thể soạn thư và xem lịch sử khi chưa cấu hình SMTP.
Xem [bàn giao backend email](docs/email-backend.md).
Backend Dashboard cung cấp tổng quan, dữ liệu biểu đồ và báo cáo chi tiết
sự kiện bằng truy vấn chỉ đọc. Xem
[bàn giao backend Dashboard](docs/dashboard-backend.md) để biết API, phạm
vi lọc và định nghĩa chỉ số.
Ứng dụng mở mục Tổng quan khi có cấu hình MySQL. Mục này có ba tab
Tổng quan, Tài chính và Báo cáo sự kiện. Bộ lọc ở hai tab đầu dùng ngày
bắt đầu sự kiện. Tab Báo cáo sự kiện có bộ chọn riêng.

## Yêu cầu môi trường

- Windows 10/11.
- Python 3.11 trở lên. Bản cài Python trên Windows cần bao gồm Tkinter.

## Chuẩn bị môi trường

Mở PowerShell tại thư mục dự án và chạy:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Lệnh trên cài MySQL Connector/Python và `python-dotenv` theo phiên bản đã cố
định trong `requirements.txt`.

## Chạy ứng dụng

Cách nhanh nhất trên Windows:

```powershell
.\run.bat
```

Hoặc, sau khi đã kích hoạt môi trường ảo:

```powershell
python main.py
```

Sau khi đăng nhập Admin, cửa sổ chính hiển thị các mục Tổng quan, Sự kiện,
Địa điểm, Người tham dự, Đăng ký / Check-in, Quản lý chi phí, Quản lý tài trợ,
Quản lý email và Quản lý tài khoản.

## Cấu hình kết nối MySQL

Ứng dụng đọc cấu hình từ biến môi trường. Khi phát triển cục bộ, sao chép file
mẫu thành `.env` nếu chưa có file cấu hình cục bộ:

```powershell
if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
}
```

Sau đó điền `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` và `DB_PASSWORD` trong
file `.env` cục bộ. File này đã được Git bỏ qua và không được commit.

Không sử dụng tài khoản `root`. Nhờ người quản trị MySQL tạo một tài khoản riêng
cho ứng dụng và chỉ cấp các quyền `SELECT`, `INSERT`, `UPDATE`, `DELETE` trên
`event_management.*`. Tài khoản ứng dụng không cần quyền `CREATE`, `ALTER`,
`DROP` hoặc `GRANT`.

## Kiểm tra kết nối database

Sau khi đã cài dependency và cấu hình `.env`, chạy:

```powershell
python check_database.py
```

Chương trình chỉ thực hiện `SELECT VERSION(), DATABASE()` và truy vấn tên bảng
cơ sở (`BASE TABLE`) trong `information_schema.tables` của database hiện tại.
Kết quả hiển thị phiên bản server, tên database, số lượng và tên các bảng.
Chương trình không tạo database, không sửa schema và không thêm dữ liệu.

Danh sách phải khớp đúng 10 bảng trong schema 001 và migration 002.
Xem [backend tài khoản](docs/accounts-backend.md) để nâng cấp schema.

- `accounts`
- `attendees`
- `email_logs`
- `events`
- `expense_categories`
- `expenses`
- `registrations`
- `sponsors`
- `sponsorships`
- `venues`

Nếu thiếu bảng, sai tên hoặc có bảng cơ sở ngoài danh sách, chương trình báo
rõ các tên thiếu/thừa và trả mã lỗi, kể cả khi tổng số vẫn là 9. View không được
tính là bảng cơ sở. Kiểm tra này chỉ xác nhận tên bảng, chưa kiểm tra cột, khóa
ngoại, chỉ mục hoặc các ràng buộc bên trong bảng.

| Mã thoát | Ý nghĩa |
| --- | --- |
| `0` | Kết nối thành công và đúng danh sách bảng |
| `1` | Lỗi driver, kết nối hoặc truy vấn database |
| `2` | Cấu hình database không hợp lệ |
| `3` | Kết nối thành công nhưng danh sách bảng không khớp |

Trong PowerShell, xem mã thoát bằng `$LASTEXITCODE` ngay sau khi chạy lệnh.

Các lỗi sai tài khoản/mật khẩu, server chưa chạy, sai host/port hoặc database
không tồn tại sẽ được chuyển thành thông báo tiếng Việt, không in mật khẩu.

## Chạy kiểm thử

Sau khi kích hoạt môi trường ảo, chạy toàn bộ bộ kiểm thử hồi quy bằng một lệnh:

```powershell
python run_all_tests.py
```

Cần Python có Tcl/Tk hoạt động và MySQL đang chạy với cấu hình riêng
`.env.test`. Cách chuẩn bị database và tài khoản kiểm thử được mô tả trong
[hướng dẫn MySQL](docs/mysql-integration.md).

Runner chạy từng nhóm trong tiến trình riêng và tổng hợp `Passed`, `Failed`,
`Errors`, `Skipped`, thời gian và mã thoát. Mã thoát `0` nghĩa là mọi nhóm
bắt buộc đều chạy và đạt. Mã `1` nghĩa là có lỗi, test bị bỏ qua, nhóm thiếu
kết quả hoặc quá thời gian. Runner giới hạn mỗi nhóm ở 60 giây hoặc 120 giây
đối với nhóm dùng MySQL. Trong PowerShell, xem mã thoát bằng `$LASTEXITCODE`.

| Nhóm | Phạm vi |
| --- | --- |
| Unit | Cấu hình, kiểm tra database, nghiệp vụ địa điểm, sự kiện, người tham dự, đăng ký, chi phí và an toàn runner. Dùng mock hoặc connector giả ở ranh giới I/O. |
| Integration MySQL | CRUD, tìm/lọc, ràng buộc và transaction trên MySQL thật, gồm cả tranh suất đăng ký cuối, gửi đăng ký trùng đồng thời và tổng thực chi bằng `Decimal`. |
| GUI thành phần | Các test Tkinter hiện có cho theme, worker, kiểm tra dữ liệu form, bảng và điều hướng. Service được giả lập khi cần. |
| GUI luồng thao tác (mock) | Kiểm tra form, xử lý lỗi và thử lại, chặn thao tác lặp và vòng đời worker. Luồng email kiểm tra bản nháp, xem trước, xác nhận và phản hồi đến sai thứ tự. |
| GUI luồng thao tác (MySQL) | Thao tác qua widget, worker và service thật. Luồng email dùng sender giả và đối chiếu lựa chọn người nhận, kết quả gửi nhóm, chống gửi trùng và lịch sử trong MySQL test. Hộp thoại hệ điều hành được giả lập để tự trả lời xác nhận. |

Mọi kết nối ghi của integration và GUI đều dùng `event_management_test` với
`event_test`. Runner kiểm tra schema trước khi chạy và kiểm tra database,
tài khoản, role và quyền trên mỗi kết nối. Các test dọn fixture theo tiền tố
riêng. Tiền tố fixture GUI được in trong log để truy vết nếu tiến trình bị
dừng cưỡng bức hoặc mất kết nối trong lúc dọn. Bộ kiểm thử không gửi email.
Runner chặn đọc cấu hình SMTP thật và kết nối SMTP trong cả năm nhóm.
Các luồng GUI email dùng địa chỉ `example.com` và thêm chốt chặn SMTP để
chạy riêng an toàn với `unittest`. Fixture MySQL của luồng
email có tiền tố `emailgui1i3-`. Sau mỗi test, cleanup chỉ xóa bản ghi
thuộc fixture đó và kiểm tra số bản ghi còn lại.

Kiểm thử luồng Dashboard thao tác qua widget và worker Tkinter. Nhóm mock
bao phủ lỗi tải riêng từng phần, đổi bộ lọc, đổi tab và vòng đời worker.
Nhóm MySQL đối chiếu bộ lọc, số liệu và báo cáo với fixture có tiền tố
`dashboard-gui-1j3-`, dùng lại kiểm tra kết nối và dọn fixture hiện có.

Phần lớn test widget dùng cửa sổ Tkinter ẩn. Test phím Enter cần phiên desktop
có thể cấp focus cho widget. Cần kiểm tra trực quan bố cục ở các mức DPI,
thứ tự tab, hộp thoại hệ điều hành và thao tác chuột thực tế. Với các phase
sau, bổ sung unit test cho quy tắc nghiệp vụ, integration
test cho ràng buộc hoặc transaction mới, và luồng GUI cho thao tác người dùng
mới. Chạy lại cùng lệnh để phát hiện hồi quy.

Có thể chạy riêng unit test và test thành phần GUI hiện có bằng lệnh sau.
Nhóm này không cần database thật:

```powershell
$env:PYTHONPATH = "$PWD\src"
python -m unittest discover -s tests -v
```

Các test kiểm tra cấu hình, chuyển đổi lỗi connector, đóng connection/cursor
khi truy vấn hoặc đọc kết quả lỗi, bảng thiếu/sai tên/thừa và các mã thoát của
lệnh kiểm tra. Một test đối chiếu danh sách tên yêu cầu trong Python với các
lệnh `CREATE TABLE` trong file SQL để phát hiện hai nơi bị lệch nhau.

## Kết quả xác minh Phase 1B.3

Kiểm tra tại môi trường phát triển ngày 17/11/2026:

- Python thực thi: 3.14.5 trong `.venv` (đáp ứng yêu cầu Python 3.11 trở lên).
- Toàn bộ 25 unit test đạt.
- MySQL Server thực tế trả về phiên bản `26.7.0`.
- Database đang kết nối: `event_management`.
- Đối chiếu bằng truy vấn chỉ đọc: đúng 9 tên bảng trong file SQL, không có
  bảng thiếu hoặc bảng cơ sở ngoài danh sách.
- Chạy `python check_database.py` sau khi sửa: thành công, mã thoát `0`.

Các tình huống thiếu/sai tên bảng và lỗi kết nối được kiểm tra bằng mock,
không thay đổi database thật để tạo lỗi. Quyền `SELECT`, `INSERT`, `UPDATE`,
`DELETE` của tài khoản `event_app` đã được người cấu hình xác nhận; lượt kiểm
tra này không thử ghi dữ liệu để xác minh các quyền ghi.

## Phạm vi chưa triển khai ở Phase 1C.1

- Lớp kết nối MySQL chưa được gọi từ giao diện Tkinter.
- Chưa có CRUD trên giao diện; backend hiện chỉ có nghiệp vụ địa điểm.
- Chưa gửi email thật.
- Chưa có dữ liệu mẫu hoặc số liệu thống kê giả lập.

## Backend Venues - Phase 1C.1

- `Venue` và `VenueInput` là dataclass bất biến; dữ liệu nhập được chuẩn hóa
  khoảng trắng và kiểm tra kiểu, độ dài, giới hạn số theo schema hiện tại.
- `VenueRepository` chứa SQL có tham số, sử dụng connection do service cấp.
- `VenueService` hỗ trợ xem chi tiết/danh sách, tìm theo tên hoặc địa chỉ,
  lọc trạng thái, thêm, sửa, xóa có điều kiện và ngừng/kích hoạt địa điểm.
- `DatabaseClient.transaction()` commit khi thành công, rollback khi lỗi và
  đóng connection. Cursor do repository quản lý và đóng sau từng truy vấn.
- Không cho xóa địa điểm có sự kiện tham chiếu ở bất kỳ trạng thái nào.
- Khi giảm sức chứa, khóa địa điểm và các sự kiện `draft`/`scheduled`, đọc các
  đăng ký chưa hủy bằng truy vấn khóa rồi kiểm tra trước khi cập nhật.
- Ngừng hoạt động chỉ thay đổi địa điểm, không sửa các sự kiện đã tồn tại.
  Service có bước kiểm tra lựa chọn địa điểm cho sự kiện mới; khi xây dựng
  nghiệp vụ sự kiện, phải kiểm tra lại trạng thái trong transaction lưu.

Interface, lỗi nghiệp vụ và hướng dẫn tích hợp được ghi tại
[Bàn giao backend Venues](docs/venues-backend.md).

Kết quả kiểm thử Phase 1C.1 do người dùng xác nhận ngày 17/11/2026:

- 95/95 unit test đạt, gồm 76 test backend và 19 test bổ sung cho bộ kiểm tra
  an toàn và runner integration.
- 16/16 integration test trên MySQL thực tế đạt trong 2.433 giây; mã thoát `0`.
- Integration test dùng database riêng `event_management_test` và tài khoản
  `event_test`; bao phủ CRUD, tìm kiếm/lọc, trạng thái, unique/FK/CHECK,
  quy tắc giảm sức chứa, commit/rollback và dọn fixture.
- Không chạy test ghi trên database chính `event_management`.
- Chưa kiểm thử tranh chấp khóa/deadlock giữa nhiều transaction đồng thời.

Giao diện Tkinter và schema SQL được giữ nguyên trong Phase 1C.1.

## Integration test MySQL cho Venues

Đã có 16 integration test, cấu hình `.env.test.example`, script sinh
schema/grant cho database riêng và runner có kiểm tra an toàn. Người dùng đã
xác nhận chạy thành công toàn bộ integration test trên MySQL thực tế.

Làm theo [hướng dẫn MySQL CLI từng bước](docs/mysql-integration.md) để chuẩn bị
`event_management_test` và tài khoản riêng `event_test`. Cấu hình thật lưu tại
`.env.test` được Git bỏ qua, không sử dụng `.env` chính.

Sau khi chuẩn bị xong, chạy lần lượt:

```powershell
.\.venv\Scripts\python.exe run_integration_tests.py --check
.\.venv\Scripts\python.exe run_integration_tests.py --run
```

Chỉ chạy `--run` khi `--check` đạt. Runner kiểm tra database/account thực tế,
quyền trên từng bảng test và schema; cleanup chỉ xóa fixture riêng của mỗi test.
Unit test thông thường không tự chạy integration test ghi.

Kết quả lần chạy được người dùng xác nhận: 95/95 unit test và 16/16 integration
test đạt; integration test mất 2.433 giây, mã thoát `0`.
