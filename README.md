# Nhom_13
Ứng dụng Quản lý Sự kiện với Tkinter và MySQL

## Trạng thái hiện tại - Phase 1C.1

Ứng dụng có bộ khung desktop bằng Tkinter/ttk, thanh điều hướng và lớp kết nối
MySQL. Lệnh kiểm tra database đọc cấu hình, kết nối server và đối chiếu tên các
bảng với danh sách yêu cầu của schema SQL. Backend Venues đã có model,
repository, service và transaction cho CRUD địa điểm. Chưa tích hợp backend
vào giao diện, chưa triển khai nghiệp vụ sự kiện hoặc gửi email.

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

Cửa sổ chính sẽ hiển thị các mục Tổng quan, Sự kiện, Người tham dự, Chi phí,
Tài trợ, Email và Thống kê/Báo cáo. Những chức năng chưa được triển khai đều
được ghi rõ là **Chức năng đang phát triển**.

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

Danh sách phải khớp đúng 9 bảng trong `sql/001_create_schema.sql`:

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

Unit test không cần database thật vì sử dụng connector giả:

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

## Phạm vi chưa triển khai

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
