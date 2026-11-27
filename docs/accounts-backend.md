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
thực tế và danh sách bảng. Nhập lại tên đích và dùng `getpass` nhập mật
khẩu hai lần. Lệnh dừng nếu terminal không hỗ trợ nhập kín. Khóa MySQL theo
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
