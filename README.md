# Nhom_13
Ứng dụng Quản lý Sự kiện với Tkinter và MySQL

## Trạng thái hiện tại - Phase 1B.3

Ứng dụng có bộ khung desktop bằng Tkinter/ttk, thanh điều hướng và lớp kết nối
MySQL. Lệnh kiểm tra database đọc cấu hình, kết nối server và đối chiếu tên các
bảng với danh sách yêu cầu của schema SQL. Chưa triển khai CRUD, gửi email hoặc
tích hợp truy vấn database vào giao diện.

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
- Chưa có chức năng CRUD.
- Chưa gửi email thật.
- Chưa có dữ liệu mẫu hoặc số liệu thống kê giả lập.
