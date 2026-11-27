# Cổng người tham gia — Phase 1L.4

## Quyền truy cập

| Chức năng | Admin | User |
|---|---|---|
| Đăng nhập, đăng xuất, sửa hồ sơ và đổi mật khẩu của chính mình | Có | Có |
| Khám phá sự kiện công khai và xem chi tiết qua cổng User | Qua giao diện quản trị | Có |
| Đăng ký, hủy và đăng ký lại cho chính mình qua cổng User | Qua giao diện quản trị | Có |
| Xem đăng ký và check-in của mình ở chế độ chỉ đọc | Qua giao diện quản trị | Có |
| Quản lý sự kiện, địa điểm, người tham dự, đăng ký và check-in | Có | Không |
| Quản lý tài khoản, chi phí, tài trợ, email, tổng quan và báo cáo | Có | Không |

## Điểm vào nghiệp vụ

`SessionController` tạo `UserEventService(database, auth, token)` sau khi
xác minh đăng nhập User. View chỉ nhận service này. Mỗi lệnh gọi
`AuthService.require_session(token, role="user", touch=False)` trước khi
thực thi. `attendee_id` đến từ `Account` đã xác minh. API từ chối phiên thiếu,
hết hạn hoặc bị thu hồi, tài khoản bị khóa và lỗi xác minh. Giao diện chỉ
truyền tham số tìm kiếm, mã sự kiện hoặc mã đăng ký.

| Chữ ký | Trả về và hành vi |
|---|---|
| `get_home() -> UserHomeData` | Thống kê cá nhân và tối đa 4 sự kiện công khai gần nhất. |
| `list_public_events(search: str = "", *, days: int \| None = None) -> list[PublicEvent]` | Tìm theo tên, lọc trong 1–365 ngày tính từ lúc truy vấn. `None` xem toàn bộ sự kiện công khai. |
| `get_public_event(event_id: int) -> PublicEvent` | Áp dụng cùng điều kiện công khai theo mã sự kiện. |
| `list_my_registrations() -> list[MyRegistration]` | Trả tất cả đăng ký của chính phiên, gồm lịch sử. |
| `get_my_registration(registration_id: int) -> MyRegistration` | Chỉ trả bản ghi thuộc người tham dự của phiên hiện tại. |
| `register_for_event(event_id: int) -> int` | Trả mã đã tạo hoặc mã cũ được kích hoạt lại. |
| `cancel_my_registration(registration_id: int) -> int` | Hủy đăng ký thuộc chính User và trả mã. |

Các API báo `SessionExpiredError` khi phiên mất hiệu lực,
`PermissionDeniedError` khi sai vai trò hoặc thiếu hồ sơ hợp lệ, và
`SessionVerificationError` khi không xác minh được phiên qua MySQL.
Mã hoặc bộ lọc không hợp lệ báo `RegistrationValidationError`.
`get_public_event` dùng `EventNotFoundError` cho sự kiện không thể xem.
`get_my_registration` và `cancel_my_registration` dùng
`RegistrationNotFoundError` cho mã không tồn tại hoặc thuộc người khác.
Thao tác ghi có thể báo `RegistrationWindowError` khi sự kiện không còn
mở, `RegistrationDuplicateError` khi đã có đăng ký, `RegistrationCapacityError`
khi hết chỗ, hoặc `RegistrationStatusError` khi trạng thái không cho hủy.
Lỗi thay đổi địa điểm, thiếu bản ghi liên quan hoặc lỗi MySQL khi đọc và
ghi vẫn được xử lý qua các exception nghiệp vụ và database hiện có.

`PublicEvent` gồm mã, tên, mô tả, giờ bắt đầu và kết thúc, tên và địa chỉ
địa điểm, sức chứa hiệu lực, số chỗ còn lại và trạng thái đăng ký của
chính User. Sự kiện phải `scheduled` và có `start_at` lớn hơn giờ hiện
tại tại Việt Nam. Sự kiện hết chỗ vẫn hiển thị. Sức chứa dùng
`capacity_limit` nếu có, nếu trống thì dùng sức chứa địa điểm. Mọi đăng
ký khác `cancelled` đều chiếm chỗ. Số chỗ đọc được có thể thay đổi trước
khi ghi.

`MyRegistration` chứa mã đăng ký, mã và tên sự kiện, thời gian, tên và địa
chỉ địa điểm, trạng thái sự kiện, giai đoạn theo thời gian, trạng thái đăng
ký, ngày đăng ký và check-in của chính User. Cả hai kiểu dữ liệu đều loại
ngân sách, khoản tiền, ghi chú nội bộ và dữ liệu của người khác.

Thẻ **Đã đăng ký** đếm các dòng `registered`. **Sắp diễn ra** đếm phần
trong số đó có sự kiện `scheduled` chưa tới giờ bắt đầu. **Đã tham gia**
chỉ đếm `attended`. Sự kiện của tôi hiển thị đăng ký `registered` còn
sắp diễn ra hoặc đang diễn ra. Lịch sử hiển thị các dòng còn lại, gồm
`cancelled`, `attended`, `absent` và đăng ký của sự kiện kết thúc/hủy.
Một sự kiện kết thúc không làm thay đổi trạng thái đăng ký.

## Đăng ký, hủy và cạnh tranh

Luồng User sử dụng cùng transaction của `RegistrationService` với luồng
Admin. Thứ tự khóa khi đăng ký là địa điểm, sự kiện, người tham dự rồi
dòng đăng ký theo cặp. Kiểm tra trạng thái `scheduled`, thời hạn và sức
chứa diễn ra trong transaction. Kiểm tra giờ được lặp lại sau khi kiểm
tra sức chứa. Cặp chưa có dòng thì tạo mới. Cặp đã hủy thì kích hoạt
lại đúng dòng đó, giữ mã, giờ đăng ký gốc và ghi chú. Dòng đang hoạt
động bị từ chối. Khóa và UNIQUE dùng chung cho cả Admin và User.

Hủy đăng ký truy vấn theo cả mã đăng ký và `attendee_id` ngay trong
transaction. Sau khi khóa địa điểm và sự kiện, truy vấn lại với cả hai
mã và `FOR UPDATE`. Mã sai và mã của người khác trả cùng lỗi không tìm
thấy. Chỉ dòng `registered` của sự kiện `scheduled` trước giờ bắt đầu
được chuyển thành `cancelled`. Lỗi hoặc xung đột khiến transaction rollback.

## Tkinter và kiểm thử

Worker gọi API và trả kết quả về main thread. Giao diện chặn nhấn lặp
trong lúc xác nhận hoặc ghi, bỏ kết quả của lần tải cũ và nạp lại dữ liệu
sau thay đổi. Lỗi xác minh phiên đi qua controller, hủy màn hình và dữ
liệu của phiên cũ. Đăng xuất chủ động chờ thao tác ghi kết thúc. Thu hồi
phiên không hoàn tác thao tác đã commit.

- Unit kiểm tra điểm vào, projection, bộ lọc, thống kê, truyền danh tính
  và rollback khi quyền sở hữu hoặc sức chứa thay đổi.
- Integration MySQL kiểm tra dữ liệu trực tiếp, quyền sở hữu, thời hạn,
  hủy và kích hoạt lại, tranh chỗ cuối User/User và Admin/User, trạng
  thái phiên thay đổi trước worker và báo cáo Admin.
- GUI dùng Tkinter thật để kiểm tra tìm kiếm, chi tiết, xác nhận, nhấn
  lặp, lỗi và kết quả đến muộn. Luồng MySQL kiểm chứng đăng ký, hủy và
  đăng ký lại qua widget. Chốt SMTP của runner vẫn hoạt động.

Chạy `python run_integration_tests.py --run` và `python run_all_tests.py`
với schema test 10 bảng. Cấu trúc desktop kết nối MySQL trực tiếp chỉ phù
hợp môi trường tin cậy. Người có thể sửa client hoặc dùng thông tin
kết nối trực tiếp có thể đi vòng qua phân quyền ứng dụng.

Nghiệm thu xác thực xuyên suốt launcher với MySQL thật thuộc Phase 1L.5.
Chưa kiểm thử toàn diện các mức DPI khác hoặc tình huống driver MySQL
treo mà không trả lỗi. Database chính chưa migration bảng `accounts`.
Chưa kiểm chứng cài đặt sạch chạy lần lượt migration 001 và 002.
