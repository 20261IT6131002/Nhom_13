# Backend tài khoản — Phase 1L.1

Phase 1L.2 yêu cầu đăng nhập trước khi mở giao diện Admin hoặc User.
Phase 1L.3 bảo vệ các API quản trị và bổ sung màn hình quản lý tài khoản.
Xem [kiến trúc phân quyền](authorization.md).
Người có thể sửa client hoặc đọc credentials
MySQL có thể bỏ qua lớp kiểm tra của ứng dụng. Môi trường máy không tin cậy
cần backend API giữ thông tin kết nối MySQL ở server.

## Schema, migration và quyền

`accounts` có khóa chính `account_id`, username và email duy nhất.
`attendee_id` là `INT UNSIGNED` duy nhất, tham chiếu `attendees.attendee_id`.
InnoDB dùng hành vi mặc định `NO ACTION`, tương đương `RESTRICT`. User
phải có attendee và đọc tên, điện
thoại từ hồ sơ đó. Admin chưa liên kết dùng `display_name`. `auth_version`
tăng khi khóa, mở khóa hoặc đổi mật khẩu. Mọi chức năng đổi vai trò sau
này cũng phải tăng phiên bản trong cùng transaction.

Cài mới chạy 001 rồi 002 trong cùng phiên MySQL. Với database đã có dữ
liệu, sao lưu và xác nhận `SELECT DATABASE()` trước khi chạy riêng 002.
Script 002 chỉ tạo bảng tài khoản, không tự chọn database. Đối chiếu cấu
trúc và dữ liệu chín bảng cũ trước và sau migration. DDL MySQL không được
hoàn tác bằng transaction thông thường. Nếu phải lùi, dừng triển khai và
bảo toàn bảng tài khoản cùng dữ liệu mới trước khi khôi phục từ bản sao lưu.

Tài khoản ứng dụng cần SELECT, INSERT, UPDATE trên `accounts`. Tài khoản
test cần thêm DELETE để dọn fixture. Tài khoản chuẩn bị schema cần quyền
tạo bảng và REFERENCES trên bảng cha. Không cấp quyền DDL cho ứng dụng
hoặc runner.

### Nâng cấp database đang sử dụng

Phạm vi của lần nâng cấp là `event_management` hiện có chín bảng
trên cổng 3306. Người vận hành phê duyệt lịch ngừng ghi và đích
sao lưu trước khi thực hiện. Đóng ứng dụng và tạm dừng các công
việc ghi, gửi email hoặc thay đổi schema cho đến khi đối chiếu
sau migration. Kiểm tra listener hiện tại, rồi xác nhận
`@@server_uuid`, `@@port`, `@@datadir`, `DATABASE()` và
`CURRENT_USER()` qua kết nối TCP đã chỉ rõ đích. Ghi số dòng và
checksum của từng bảng cũ. Kiểm tra đủ chín bảng InnoDB, cột
`attendees.attendee_id` và xác nhận `accounts` chưa tồn tại.

Người quản trị xác nhận phạm vi backup gồm đủ bảng, view, trigger,
routine và event hiện có. Nếu xác nhận schema chỉ có chín bảng
InnoDB như migration 001, dùng bản dump dưới đây với tài khoản
đọc đủ chín bảng. Nếu có thêm đối tượng, điều chỉnh phạm vi và
quyền trước khi chạy. Tạo thư mục backup ngoài repository, chỉ
cấp quyền đọc cho người vận hành. Dump có thể chứa dữ liệu thật.

```powershell
$dumpTool = 'C:/Program Files/MySQL/MySQL Server 26.7/bin/mysqldump.exe'
$backupAccount = Read-Host 'Tên tài khoản MySQL được phép sao lưu'
$backupFolder = Read-Host 'Đường dẫn tuyệt đối tới thư mục backup riêng'
if (-not (Test-Path -LiteralPath $backupFolder -PathType Container)) {
    throw 'Chưa có thư mục backup riêng.'
}
$backup = Join-Path $backupFolder ("event_management-before-002-{0}.sql" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
if (Test-Path -LiteralPath $backup) { throw 'Tệp backup đã tồn tại.' }
& $dumpTool --no-defaults --no-login-paths --protocol=TCP --host=127.0.0.1 --port=3306 `
    --ssl-mode=REQUIRED "--user=$backupAccount" --password --default-character-set=utf8mb4 `
    --single-transaction --no-tablespaces --set-gtid-purged=OFF --skip-lock-tables `
    --skip-add-drop-table --skip-add-locks --skip-triggers --skip-routines --skip-events `
    "--result-file=$backup" event_management
if ($LASTEXITCODE -ne 0) { throw 'mysqldump thất bại. Dừng trước migration.' }
if ((Get-Item -LiteralPath $backup).Length -eq 0 -or
    -not (Get-Content -LiteralPath $backup -Tail 5 | Select-String '^-- Dump completed')) {
    throw 'Dump thiếu nội dung hoặc dấu kết thúc. Dừng trước migration.'
}
Get-FileHash -LiteralPath $backup -Algorithm SHA256
```

Lưu exit code, dung lượng và SHA-256 cạnh tệp backup. Kiểm tra
dump có đủ chín định nghĩa bảng bằng cách chỉ in tên bảng, không
in bản ghi. Nếu thấy sai đích, backup thiếu hoặc checksum thay
đổi khi vẫn đang ngừng ghi, dừng trước DDL.
[Tài liệu mysqldump](https://dev.mysql.com/doc/refman/26.10/en/mysqldump.html).

Sau khi backup đạt, dùng tài khoản migration non-root có quyền
CREATE cần thiết và REFERENCES trên `attendees`. Chọn rõ
`--database=event_management`, xác nhận lại đích trong phiên SQL,
rồi chạy riêng `SOURCE sql/002_create_accounts.sql` từ thư mục
repository. Đối chiếu định nghĩa `accounts` với 002 và kiểm tra
chín bảng cũ giữ nguyên số dòng và checksum. Người quản trị cấp
riêng SELECT, INSERT, UPDATE trên `accounts` cho đúng tài khoản
ứng dụng hiện có, rồi thu hồi quyền migration tạm. Chạy
`check_database.py` bằng tài khoản ứng dụng trước khi Bootstrap
Admin và khởi động giao diện.

Nếu tài khoản ứng dụng đang có DML trên `event_management.*`,
quyền đó cũng áp dụng cho bảng mới. Trong thời gian ngừng ghi,
cấp quyền tương đương theo từng bảng trong chín bảng cũ, cấp
SELECT, INSERT, UPDATE riêng trên `accounts`, rồi thu hồi grant
cấp schema. Đối chiếu các grant thực tế trước khi mở ứng dụng.

Nếu 002 thành công nhưng cấp quyền thất bại, giữ bảng mới, kiểm
tra lại tài khoản đích và xử lý quyền trước khi mở ứng dụng.
Nếu dữ liệu hoặc schema sau migration lệch mốc, giữ trạng thái
ngừng ghi và bảo toàn backup cùng dữ liệu hiện tại. Chỉ phục hồi
sau khi xác nhận nguyên nhân, phạm vi và đích phục hồi. DDL đã
commit không thể hoàn tác bằng `ROLLBACK`.
[Tài liệu MySQL về DDL](https://dev.mysql.com/doc/refman/26.10/en/atomic-ddl.html).

### Chuẩn bị MySQL test

Chạy `python prepare_test_database.py`. File
`work/mysql-test/create_schema.sql` dùng cho môi trường mới. Với
`event_management_test` có chín bảng, sao lưu và dùng tài khoản MySQL
non-root đủ quyền chạy `work/mysql-test/migrate_accounts.sql`. Người quản
trị cấp thêm đúng quyền trên bảng mới cho tài khoản test hiện có.

```sql
GRANT SELECT, INSERT, UPDATE, DELETE
ON `event_management_test`.`accounts` TO 'event_test'@'localhost';
```

Chạy `python run_integration_tests.py --check`, sau đó chạy
`python run_integration_tests.py --run` và `python run_all_tests.py`.
Runner từ chối schema hoặc quyền sai. Kiểm chứng DDL trên hai môi trường
test riêng, một có schema cũ và fixture, một trống để thử cài mới.

## API public

`AuthService(database: DatabaseClient, *, clock=monotonic)` nhận đồng hồ
đơn điệu theo giây. Dùng chung một instance cho các worker trong ứng dụng.

| Phương thức | Kết quả và quyền |
|---|---|
| `register(username: str, email: str, full_name: str, password: str, confirmation: str, *, phone: str \| None = None) -> Account` | Tạo attendee và tài khoản `user` trong một transaction. |
| `login(identifier: str, password: str) -> LoginSession` | Xác thực bằng username hoặc email. Trả `token`, `user_id`, `role`. |
| `require_session(token: str, *, role: AccountRole \| None = None, touch: bool = True) -> Account` | Kiểm tra phiên, role, trạng thái và phiên bản trong MySQL. Dùng `touch=False` cho kiểm tra nền. |
| `admin_exists() -> bool` | Đọc trạng thái khởi tạo Admin. Không trả thông tin tài khoản. |
| `logout(token: str) -> None` | Thu hồi phiên trong tiến trình. Có thể gọi lại. |
| `update_profile(token: str, full_name: str, phone: str \| None) -> Account` | Sửa hồ sơ của phiên. `phone=None` xóa số đã lưu. Admin chưa liên kết chỉ sửa tên. |
| `change_password(token: str, current_password: str, new_password: str, confirmation: str) -> None` | Kiểm tra mật khẩu hiện tại, đổi mật khẩu và thu hồi phiên cũ. |
| `list_accounts(token: str, *, search: str = "", role: AccountRole \| None = None, is_active: bool \| None = None) -> list[Account]` | Admin tìm theo username, tên hoặc email và lọc theo vai trò, trạng thái. |
| `get_account(token: str, account_id: int) -> Account` | Admin xem chi tiết. |
| `set_account_active(token: str, account_id: int, is_active: bool) -> Account` | Admin khóa hoặc mở khóa. Chặn tự khóa và khóa Admin hoạt động cuối cùng. |

`Account` không chứa hash. Username có 3–50 ký tự ASCII, chuẩn hóa chữ
thường. Username và email chỉ đọc. Tự đăng ký gặp email attendee đã có
sẽ thất bại và hướng dẫn liên hệ Ban tổ chức. CRUD attendee chặn thay
email hoặc xóa hồ sơ đã liên kết. Lịch sử gửi thư giữ nguyên địa chỉ nhận.

## Mật khẩu, phiên và lỗi

- Mật khẩu 15–128 ký tự Unicode, giữ nguyên khoảng trắng. PBKDF2 dùng
  HMAC-SHA256, 600.000 vòng, salt ngẫu nhiên 16 byte và
  `hmac.compare_digest`. Trình đọc hash từ chối định dạng hoặc work factor
  không được hỗ trợ.
- Sai mật khẩu, tài khoản khóa và định danh không tồn tại dùng chung thông
  báo. Sau 5 lần sai trong 5 phút, tạm hoãn 30 giây. Username và email của
  cùng tài khoản dùng chung bộ đếm. Bộ đếm có tối đa 1.024 mục trong tiến
  trình và mất khi khởi động lại.
- Phiên chỉ lưu trong bộ nhớ. Hết hạn sau 30 phút không hoạt động hoặc 8
  giờ kể từ đăng nhập. Thay đổi trạng thái hoặc phiên bản có hiệu lực ở
  yêu cầu được bảo vệ kế tiếp. Tác vụ đã bắt đầu có thể hoàn tất.
- Xử lý `AccountValidationError` cho lỗi nhập, `AccountConflictError`
  cho trùng hoặc xung đột, `AuthenticationError` cho lỗi xác thực,
  `SessionExpiredError` để quay lại đăng nhập, `PermissionDeniedError`
  cho thiếu quyền và `AccountNotFoundError` khi không tìm thấy tài khoản.
  `AccountStateError` là một loại `PermissionDeniedError` cho quy tắc khóa
  tài khoản. `SessionVerificationError` là một loại `DatabaseError` khi
  không xác minh được phiên. Với lỗi truy vấn nghiệp vụ, dùng thông báo
  an toàn và cho thử lại.

## Khởi tạo Admin

Người vận hành chạy `python bootstrap_admin.py --database event_management`
sau khi được phê duyệt triển khai schema. Lệnh đối chiếu `DB_NAME`, database
thực tế và danh sách bảng. Nhập lại tên đích rồi nhập mật khẩu hai
lần. CLI ẩn nội dung theo mặc định và báo số ký tự sau mỗi lần nhập.
Nếu cần, thêm `--show-password` để terminal tương tác hiện cả hai
trường. Chỉ dùng tùy chọn này khi transcript đã tắt. Lệnh dừng nếu
terminal không hỗ trợ chế độ đã chọn. Khóa MySQL theo
schema giữ đến khi transaction hoàn tất và kết nối đóng, nên hai lệnh
bootstrap được tuần tự hóa. Mọi Admin hiện có, kể cả đã khóa, đều chặn
khởi tạo lần nữa.

## Tích hợp Tkinter ở Phase 1L.2

Đọc widget trên main thread, rồi gọi worker. Controller giữ một AuthService
cho cả các màn hình đăng nhập và đăng ký để duy trì giới hạn thử sai.

```python
identifier = username_entry.get()
password = password_entry.get()
run_async(view, lambda: auth.login(identifier, password), on_login, on_error)
```

Dùng `session.token` cho yêu cầu được bảo vệ. Controller kiểm tra phiên
trước khi mở màn hình cần xác thực. Kiểm tra nền dùng `touch=False`, còn
thao tác bàn phím hoặc chuột của người dùng có thể làm mới thời gian hoạt
động. Token chỉ lưu trong bộ nhớ. Đăng xuất chờ tác vụ ghi hoặc gửi email
hoàn tất rồi hủy màn hình và callback cũ. Đổi mật khẩu thành công thu hồi
phiên và đưa người dùng về đăng nhập. Login đến muộn bị thu hồi.

Launcher kiểm tra schema qua MySQL mà không thực hiện migration. Nếu thiếu
bảng `accounts`, màn hình đăng nhập hướng dẫn chuẩn bị schema và có nút thử
lại. Database chính đang ở schema cũ cần migration được phê duyệt riêng.
