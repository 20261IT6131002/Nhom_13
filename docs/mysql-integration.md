# Kiểm thử tích hợp MySQL cho Venues

Từ Phase 1L.1, runner yêu cầu đủ 10 bảng. Dùng
[hướng dẫn migration tài khoản](accounts-backend.md) để nâng cấp database
test đã có chín bảng. Kết quả 16 test bên dưới là mốc bàn giao trước đây.

## Trạng thái bàn giao

Đã có 16 integration test và bộ kiểm tra an toàn bằng mock. Ngày 17/11/2026,
người dùng xác nhận 95/95 unit test và 16/16 integration test trên MySQL thực tế
đạt; thời gian integration test 2.433 giây, mã thoát `0`.
Lần cập nhật tài liệu này không chạy lại test ghi hoặc thay đổi MySQL.

Database test: `event_management_test`. Tài khoản: `'event_test'@'localhost'`.
Cấu hình: `.env.test`, độc lập hoàn toàn với `.env` của ứng dụng.

## 1. Chuẩn bị file SQL trên máy

Mở PowerShell tại thư mục repository, nơi có `prepare_test_database.py`.
Sau khi đã tạo `.venv` theo [README](../README.md), chạy:

```powershell
& .\.venv\Scripts\python.exe -X utf8 prepare_test_database.py
```

Script ghi ba file cục bộ, không kết nối MySQL:

- `work/mysql-test/create_schema.sql`: sao chép schema hiện tại, đổi tên
  database sang `event_management_test`, giữ nguyên định nghĩa chín bảng
  của 001 và áp dụng 002 để tạo bảng `accounts`.
- `work/mysql-test/migrate_accounts.sql`: áp dụng riêng 002 cho database
  test đang có đủ chín bảng cũ và chưa có `accounts`.
- `work/mysql-test/grant_test_user.sql`: cấp bốn quyền dữ liệu trên từng bảng
  của database test, không cấp quyền trên database chính.

File nguồn `sql/001_create_schema.sql` không bị thay đổi. Bản test dùng
`CREATE DATABASE` không có `IF NOT EXISTS`, để báo lỗi nếu database đã tồn tại.
Không dùng `DROP DATABASE`, không ghi đè hoặc xóa database test cũ tự động.

## 2. Tạo database test bằng MySQL CLI

Thay `TEN_QUAN_TRI` trong lệnh bằng tài khoản MySQL có quyền tạo database,
tài khoản và cấp quyền. Người quản trị nhập mật khẩu trực tiếp trên máy;
không gửi mật khẩu quản trị/root qua chat và không ghi vào script.
Nếu bạn không có tài khoản đủ quyền, nhờ người quản trị thực hiện bước 2–3.

Giữ PowerShell tại thư mục repository để `SOURCE` tìm đúng file tương đối.
Nếu `mysql.exe` chưa có trong PATH, đặt `$mysql` thành đường dẫn tệp
thực thi trên máy và thay `mysql.exe` trong lệnh bằng `& $mysql`.

```powershell
mysql.exe --no-defaults --protocol=TCP --host=127.0.0.1 --port=3306 --user=TEN_QUAN_TRI --password --default-character-set=utf8mb4
```

Trong MySQL, xác minh đúng instance và xác nhận database test chưa tồn tại:

```sql
SELECT @@server_uuid, @@port;
SELECT SCHEMA_NAME FROM information_schema.SCHEMATA
WHERE SCHEMA_NAME = 'event_management_test';
```

Khi truy vấn trả 0 dòng và đúng instance, chạy
`SOURCE work/mysql-test/create_schema.sql;`. Sau khi chạy, kiểm tra
`SELECT DATABASE();` và danh sách 10 bảng ở bước 3. Dừng nếu có lỗi.
Không thêm `--force` hay tự xóa database đang có để chạy lại hướng dẫn.

## 3. Tạo tài khoản test và cấp quyền

Mở MySQL CLI tương tác bằng tài khoản quản trị:

```powershell
mysql --protocol=TCP --host=127.0.0.1 --port=3306 --user=TEN_QUAN_TRI --password --default-character-set=utf8mb4
```

Trong dấu nhắc `mysql>`, chạy từng lệnh:

```sql
SELECT TABLE_NAME
FROM information_schema.tables
WHERE table_schema = 'event_management_test'
  AND table_type = 'BASE TABLE'
ORDER BY TABLE_NAME;

CREATE USER 'event_test'@'localhost' IDENTIFIED BY RANDOM PASSWORD;
```

MySQL hiển thị mật khẩu test được sinh ngẫu nhiên. Lưu mật khẩu này cục bộ
để điền vào `.env.test` ở bước 4, không chụp/gửi kết quả chứa mật khẩu.
Nếu tài khoản đã tồn tại, dừng để kiểm tra tài khoản đó; không tự đổi mật khẩu
hoặc dùng lại tài khoản có quyền rộng hơn hướng dẫn.

Sau khi tạo tài khoản thành công:

```sql
SOURCE work/mysql-test/grant_test_user.sql;
SHOW GRANTS FOR 'event_test'@'localhost';
EXIT;
```

Quyền mong đợi: `USAGE ON *.*` (không cấp quyền dữ liệu toàn cục) và
`SELECT, INSERT, UPDATE, DELETE` trên từng bảng trong 10 bảng test. Không có
quyền CREATE/DROP/ALTER/GRANT OPTION, không có role, không có quyền trên
`event_management`. Không cần `FLUSH PRIVILEGES` khi dùng CREATE USER/GRANT.

Chọn quyền theo từng bảng vì dấu `_` có thể là wildcard trong quyền cấp ở
cấp database; khi database là phần định danh của một bảng, dấu `_` là ký tự
thông thường. Bộ kiểm tra chủ động từ chối quyền `database.*` để giữ cấu hình
đơn giản và chính xác. Xem [MySQL GRANT](https://dev.mysql.com/doc/refman/8.0/en/grant.html).

## 4. Tạo cấu hình test riêng

Quay lại PowerShell ở thư mục dự án:

```powershell
if (-not (Test-Path .env.test)) {
    Copy-Item .env.test.example .env.test
}
notepad .env.test
```

File mẫu có nội dung:

```dotenv
TEST_DB_HOST=127.0.0.1
TEST_DB_PORT=3306
TEST_DB_NAME=event_management_test
TEST_DB_USER=event_test
TEST_DB_PASSWORD=
```

Điền mật khẩu test được MySQL sinh vào giá trị TEST_DB_PASSWORD, rồi lưu file.
Nếu mật khẩu có ký tự đặc biệt, bao bằng dấu nháy đơn theo cú pháp dotenv;
ký tự nháy đơn trong giá trị cần escape thành `\'`.
Không thay `.env` chính, không dùng thông tin đăng nhập `event_app` hoặc root.

Loader chỉ đọc TEST_DB_* trong `.env.test`; không lấy DB_* từ `.env` chính,
không lấy biến môi trường hệ điều hành để ghi đè, và không nội suy `${...}`.
Git bỏ qua `.env.test`; chỉ `.env.test.example` không chứa mật khẩu được theo dõi.

Kiểm tra quy tắc bỏ qua, không in nội dung file:

```powershell
git check-ignore .env.test
git status --short
```

## 5. Kiểm tra an toàn trước khi cho phép ghi

```powershell
.\.venv\Scripts\python.exe run_integration_tests.py --check
$LASTEXITCODE
```

`--check` chỉ đọc thông tin kết nối/quyền/schema; không tạo fixture hoặc chạy
test ghi. Kết quả cần là mã `0` và thông báo preflight thành công.

Bộ kiểm tra từ chối trước khi bắt đầu transaction ghi nếu:

- Cấu hình không phải `event_management_test` / `event_test`.
- `SELECT DATABASE()` không trả đúng tên database test.
- `CURRENT_USER()` không phải `event_test@localhost`, hoặc có role đang hoạt động.
- `SHOW GRANTS` có quyền rộng hơn danh sách cho phép, role, hoặc thiếu quyền.
- Schema test không có đúng 10 tên bảng dự kiến.

Identity và quyền được kiểm tra trên từng connection, kể cả connection dùng
để dọn fixture. Không bỏ kiểm tra để chạy với tài khoản quản trị.

## 6. Chạy integration test sau khi preflight đạt

Đây là bước bắt đầu ghi/xóa dữ liệu trên database test:

```powershell
.\.venv\Scripts\python.exe run_integration_tests.py --run
$LASTEXITCODE
```

Mã thoát: `0` = test và cleanup đạt; `1` = test hoặc cleanup thất bại;
`2` = thiếu tham số hoặc cấu hình/preflight bị từ chối.

16 test bao phủ:

1. Thêm và đọc địa điểm qua connection khác.
2. Sửa dữ liệu và cập nhật không thay đổi giá trị.
3. Tìm theo tên/địa chỉ, lọc trạng thái, ký tự `%`, `_`, `!` và chuỗi có dấu nháy.
4. Ngừng/kích hoạt, từ chối địa điểm ngừng hoạt động cho sự kiện mới và giữ
   nguyên thông tin sự kiện đã tồn tại.
5. Trùng tên–địa chỉ lúc thêm/sửa, rollback và không tạo bản ghi thừa.
6. Xóa địa điểm chưa được tham chiếu.
7. Từ chối xóa địa điểm có sự kiện ở mọi trạng thái; kiểm tra FK thật.
8. Giảm sức chứa theo capacity_limit/số đăng ký chưa hủy, giá trị biên,
   sự kiện lịch sử, CHECK sức chứa dương, commit và rollback toàn bộ transaction.

Các test dùng service/repository/DatabaseClient thật với MySQL. Dữ liệu event,
attendee và registration chỉ là fixture để kiểm tra nghiệp vụ địa điểm.
Không triển khai CRUD giao diện hoặc service sự kiện ở bước này.

## 7. Dọn dữ liệu và chạy lại

Mỗi test dùng tiền tố `venue_it_<UUID>_` riêng và đăng ký cleanup trước khi
thêm dữ liệu. Cleanup chạy cả khi test assertion lỗi và xóa theo thứ tự:
registrations → events → attendees → venues, chỉ với tiền tố của test đó.
Không TRUNCATE, không tắt khóa ngoại, không xóa toàn bộ bảng.

Cleanup kiểm tra không còn fixture trước khi commit; lỗi cleanup làm lần
chạy thất bại. Không đặt lại AUTO_INCREMENT, vì ID tăng sau test là bình thường.

Nếu tiến trình bị kill/máy tắt hoặc MySQL mất kết nối, cleanup không thể được
bảo đảm hoàn tất. Giữ thông báo lỗi và kiểm tra các dòng có tiền tố test trên
database test để dọn đúng fixture; không dùng lệnh xóa toàn bảng. Bộ test không
tự xóa dữ liệu của lần chạy khác hoặc dữ liệu bạn nhập thủ công.

Unit test thường vẫn không kết nối database:

```powershell
& .\.venv\Scripts\python.exe -X utf8 run_all_tests.py --group unit
```

Nhóm `unit` chỉ tải các test không cần database. Dùng runner integration
ở trên để thực thi các test ghi sau preflight.

## Kết quả xác minh Phase 1C.1

- Theo xác nhận của người dùng ngày 17/11/2026, 95/95 unit test đạt
  (gồm 76 test backend và 19 test bổ sung).
- 16/16 integration test trên MySQL thực tế đạt trong 2.433 giây, mã thoát `0`.
- Bộ test sử dụng `event_management_test` / `event_test`, độc lập với database
  chính; runner coi lỗi test hoặc cleanup là thất bại.
- Chưa kiểm thử tranh chấp khóa giữa nhiều transaction chạy đồng thời.

Tài liệu tham khảo:

- [MySQL sinh mật khẩu ngẫu nhiên](https://dev.mysql.com/doc/refman/26.7/en/password-management.html)
- [Chạy SQL từ file với MySQL CLI](https://dev.mysql.com/doc/refman/8.4/en/mysql-batch-commands.html)
