# Phân quyền nghiệp vụ và quản lý tài khoản Admin

## Luồng kiểm tra quyền

Launcher dùng một `AuthService` chung và hai màn hình theo vai trò xác minh
từ MySQL. `SessionController` xác minh phiên trước khi mở màn hình Admin.
`app._make_admin` chỉ cấp các API đã ràng buộc với token của phiên hiện tại.
User có cổng người tham gia với API riêng cho sự kiện công khai và đăng
ký cá nhân, cùng hồ sơ, đổi mật khẩu và đăng xuất.

`build_admin_services(database, auth, token)` dùng danh sách phương thức
`ADMIN_SERVICES`. Mỗi phương thức được cấp kiểm tra
`auth.require_session(token, role="admin", touch=False)` ngay khi worker gọi,
trước khi đi vào service lõi. Tham số và kết quả nghiệp vụ được giữ nguyên.
Widget truyền mã đối tượng cần xử lý, ví dụ `event_id`. Vai trò và người
thực hiện đến từ phiên. Thuộc tính hoặc phương thức mới trong service lõi
cần được liệt kê tường minh trước khi đưa vào launcher.

## Ma trận API và điểm gọi

Tất cả phương thức dưới đây yêu cầu phiên **Admin** hợp lệ. User bị từ chối
khi gọi trực tiếp API, kể cả khi truyền bộ lọc vai trò Admin. Hai vai trò đều
có thể đăng nhập, đăng xuất, cập nhật hồ sơ và đổi mật khẩu của chính phiên.
Đăng ký công khai tạo tài khoản User. Chỉ CLI vận hành riêng có thể tạo Admin
đầu tiên.

| Service | API được bảo vệ | Điểm gọi trong Tkinter |
|---|---|---|
| Venue | `list_venues`, `get_venue`, `get_for_new_event`, `create_venue`, `update_venue`, `set_active`, `delete_venue` | `VenueView`, `VenueDialog`, chọn địa điểm trong `EventView` và `EventDialog` |
| Event | `list_events`, `get_event`, `create_event`, `update_event`, `set_status`, `delete_event` | `EventView`, `EventDialog`, hộp thoại đổi trạng thái, bộ chọn sự kiện ở Dashboard, Đăng ký, Chi phí, Tài trợ và Email |
| Attendee | `list_attendees`, `get_attendee`, `create_attendee`, `update_attendee`, `delete_attendee` | `AttendeeView`, `AttendeeDialog`, bộ chọn hồ sơ ở Đăng ký và Email |
| Registration | `list_registrations`, `get_registration`, `count_checked_in`, `get_availability`, `register`, `cancel_registration`, `reactivate_registration`, `check_in` | `RegistrationView`, `RegistrationDialog` |
| ExpenseCategory | `list_categories`, `get_category`, `create_category`, `update_category`, `delete_category` | `ExpenseView`, form danh mục và bộ chọn danh mục khoản chi |
| Expense | `list_expenses`, `get_expense`, `create_expense`, `update_expense`, `delete_expense`, `total_for_event` | `ExpenseView`, form khoản chi |
| Sponsor | `list_sponsors`, `get_sponsor`, `create_sponsor`, `update_sponsor`, `delete_sponsor` | `SponsorshipView`, form nhà tài trợ và bộ chọn nhà tài trợ |
| Sponsorship | `list_sponsorships`, `get_sponsorship`, `create_sponsorship`, `update_sponsorship`, `delete_sponsorship`, `totals_for_event` | `SponsorshipView`, form khoản tài trợ |
| Email | `list_recipients`, `build_email`, `list_logs`, `get_log`, `send_email`, `send_batch` | `EmailView`, `EmailHistoryView`. Gửi lại sau lỗi đi qua API gửi hiện có |
| Dashboard | `get_overview`, `get_chart_data`, `get_event_report` | `DashboardView`, báo cáo sự kiện |
| Tài khoản | `list_accounts`, `get_account`, `set_account_active` | `AccountView`, chi tiết chỉ đọc và xác nhận khóa/mở khóa |

Unit test đối chiếu danh sách public thực tế của từng service với danh sách
được cấp. Mọi API nghiệp vụ được kiểm thử cho cả Admin hợp lệ và các trường
hợp thiếu token, token lạ, User, giả mạo vai trò và lỗi kết nối khi xác minh.
Integration MySQL kiểm tra các đường gọi thực và đối chiếu độc lập dữ liệu
sự kiện, đăng ký, tài khoản, khoản chi, tài trợ và email sau khi từ chối.

## Tài khoản và lỗi

- `AdminAccounts.list_accounts(*, search="", role=None, is_active=None)`
  trả `list[Account]`. Tìm theo tên, tên đăng nhập hoặc email. Các bộ lọc
  kết hợp trong MySQL. Số liệu trên thẻ tính theo các dòng đã tải.
- `AdminAccounts.get_account(account_id)` trả `Account`.
- `AdminAccounts.set_account_active(account_id, is_active)` trả
  trạng thái `Account` đã lưu. Backend chặn tự khóa và bảo vệ Admin hoạt động
  cuối cùng. Hai API tác động lên tài khoản dùng đúng `account_id` đã chọn.

Ba phương thức gọi API tương ứng của `AuthService` với token đã giữ.
`AccountStateError` là một loại `PermissionDeniedError` dành riêng cho quy tắc
khóa tài khoản. UI giữ danh sách và hiển thị lý do. `AccountNotFoundError`
cho phép làm mới khi tài khoản đích đã mất. `SessionVerificationError` là một
loại `DatabaseError` dành cho lỗi đọc trạng thái phiên. Worker chuyển lỗi
phiên, vai trò và xác minh của màn hình Admin tới controller để quay lại
đăng nhập. Lỗi truy vấn nghiệp vụ dùng thông báo an toàn và có thể thử lại.

## Phiên và công việc bất đồng bộ

Thời hạn không hoạt động là 30 phút và tối đa 8 giờ. Kiểm tra nền và
kiểm tra quyền của API nghiệp vụ dùng `touch=False`. Hoạt động bàn phím,
chuột và điều hướng được controller ghi nhận. AuthService đối chiếu
`is_active`, vai trò và `auth_version` mỗi lần kiểm tra. Đăng xuất, đổi
mật khẩu hoặc khóa tài khoản làm phiên cũ mất hiệu lực. Mở khóa yêu cầu
đăng nhập lại.

Một yêu cầu đang đợi phải vượt qua xác minh ở worker trước khi bắt đầu.
Nếu phiên mất hiệu lực khi kiểm tra MySQL đang chạy, lần xác minh còn kiểm
tra lại trạng thái phiên trong bộ nhớ trước khi trả kết quả. Với một worker
gọi nhiều API, từng API được xác minh riêng. Với `send_batch`, điểm xác minh
là đầu lời gọi cho cả lô. Lô đã được cấp quyền có thể tiếp tục gửi theo
logic hiện có. Thu hồi phiên không hoàn tác transaction đã commit hoặc thư
đã tới SMTP. UI vẫn theo dõi tác vụ ghi/gửi để chặn đóng hoặc đăng xuất chủ
động trong khi tác vụ chạy.

Tkinter chỉ cập nhật ở main thread. Khi chuyển trang hoặc kết thúc phiên,
widget cũ bị hủy và kết quả của worker cũ bị bỏ. Danh sách tài khoản chỉ
nhận kết quả của lần tải mới nhất. Quy tắc xác thực và xác nhận áp dụng
cho cả khóa lẫn mở khóa.

## Cổng User và giới hạn

Phase 1L.4 dùng `UserEventService` gắn token cho danh sách và chi tiết sự
kiện công khai, đăng ký, hủy và lịch sử cá nhân. Service kiểm tra
`require_session(token, role="user", touch=False)` và lấy `attendee_id`
từ `Account` do phiên trả về. Quyền sở hữu được giới hạn trong truy vấn
và kiểm tra lại trong transaction khi hủy. Xem
[cổng người tham gia](user-portal.md) để biết ma trận User, projection và
quy tắc dùng chung với đăng ký Admin.

Ứng dụng Tkinter kết nối trực tiếp MySQL trong môi trường tin cậy. Phân
quyền ở đây bảo vệ các đường thực thi của ứng dụng. Người có thể sửa mã,
điều khiển tiến trình hoặc dùng trực tiếp thông tin kết nối MySQL có thể
đi vòng qua lớp này. Kiến trúc hiện tại chỉ phù hợp cho máy và người dùng
được tin cậy.

Kiểm thử đã bao phủ lỗi MySQL được driver trả về và ba kích thước cửa
sổ 960×600, 1180×720 và 1366×768. Chưa kiểm chứng trường hợp driver
MySQL treo mà không trả lỗi và chưa kiểm thử toàn diện ở các mức DPI
khác. Nút xác nhận của hộp thoại dùng ngôn ngữ Windows. Database chính
chưa migration bảng `accounts`.
