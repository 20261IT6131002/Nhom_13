# Bàn giao backend Attendees — Phase 1E.1

Khởi tạo `AttendeeService(database: DatabaseClient)` từ
`event_manager.attendee_service`. Truyền `DatabaseClient` đã cấu hình của ứng
dụng vào service. Import `Attendee`, `AttendeeInput` và các lỗi nghiệp vụ từ
`event_manager.attendee`.

## Interface cho Antigravity

| Chữ ký | Hành vi |
| --- | --- |
| `list_attendees(search: str = "") -> list[Attendee]` | Tìm chuỗi con theo họ tên, email, điện thoại, tổ chức hoặc ghi chú. Chuỗi rỗng lấy toàn bộ. Sắp xếp theo họ tên rồi mã. |
| `get_attendee(attendee_id: int) -> Attendee` | Đọc một hồ sơ theo mã. |
| `create_attendee(data: AttendeeInput) -> Attendee` | Tạo hồ sơ và trả về bản ghi sau khi commit. |
| `update_attendee(attendee_id: int, data: AttendeeInput) -> Attendee` | Thay thông tin của hồ sơ được chỉ định. Giữ nguyên mã và thời điểm tạo. |
| `delete_attendee(attendee_id: int) -> None` | Xóa vật lý nếu không có đăng ký hoặc lịch sử email tham chiếu. |

`AttendeeInput` nhận `full_name: str` và `email: str`. Ba trường tùy chọn
`phone`, `organization` và `notes` có kiểu `str | None` và mặc định `None`.
`Attendee` có cùng các trường, thêm `attendee_id: int`,
`created_at: datetime` và `updated_at: datetime` do MySQL quản lý.

## Quy tắc lưu dữ liệu

- Họ tên bắt buộc, tối đa 150 ký tự. Email tối đa 254 ký tự và phải có dạng
  cơ bản `tên@miền` với hai phần khác rỗng, không chứa khoảng trắng.
- Điện thoại tối đa 20 ký tự, tổ chức 150 ký tự và ghi chú 500 ký tự. Bỏ
  khoảng trắng ở hai đầu. Chuỗi tùy chọn trống được lưu thành `NULL`. Số
  điện thoại là chuỗi nên giữ được dấu `+` hoặc số 0 đầu.
- MySQL kiểm tra email trùng bằng `uq_attendees_email` và collation
  `utf8mb4_0900_ai_ci`. Email có thể bị coi là trùng dù khác hoa/thường hoặc
  dấu. Service giữ nguyên cách viết sau khi bỏ khoảng trắng ở hai đầu.
- Truyền đầy đủ dữ liệu form khi sửa. Trường tùy chọn truyền `None` sẽ xóa
  giá trị cũ. Đăng ký và lịch sử email vẫn giữ liên kết bằng mã người tham dự.
  Đổi email hồ sơ không cập nhật `email_logs.recipient_email`.
- Mọi đăng ký, kể cả đã hủy, và mọi bản ghi lịch sử email đều chặn xóa qua
  khóa ngoại MySQL. Service giữ nguyên dữ liệu liên quan khi thao tác thất bại.
- Từ khóa tìm kiếm coi `%`, `_` và `!` là ký tự thường.

## Xử lý lỗi và gọi từ Tkinter

| Exception | Khi nào xuất hiện |
| --- | --- |
| `AttendeeValidationError` | Thiếu trường bắt buộc, trường sai kiểu, quá giới hạn hoặc sai dạng email. |
| `AttendeeDuplicateError` | Email đã được hồ sơ khác sử dụng. |
| `AttendeeNotFoundError` | Hồ sơ không còn tồn tại. Tải lại danh sách trước khi thử lại. |
| `AttendeeInUseError` | Hồ sơ có đăng ký hoặc lịch sử email tham chiếu. |
| `DatabaseError` | Lỗi MySQL, gồm cả lỗi kết nối. Import từ `event_manager.database`. |

Tạo `AttendeeInput` từ widget trên main thread. Gọi service trong worker
bằng `event_manager.ui.worker.run_async`, dùng callback thành công hoặc lỗi
để cập nhật Tkinter trên main thread.

```python
from event_manager.attendee import AttendeeInput
from event_manager.attendee_service import AttendeeService
from event_manager.ui.worker import run_async

service = AttendeeService(database)
data = AttendeeInput(full_name=name_entry.get(), email=email_entry.get())
run_async(parent, lambda: service.create_attendee(data), on_saved, on_error)
```

Phạm vi hiện tại là backend hồ sơ. Kiểm tra email chỉ xét dạng cơ bản, chưa
xác minh địa chỉ có thể nhận thư. Danh sách chưa phân trang. Nếu hai người
cùng mở một hồ sơ để sửa, lần lưu sau có thể thay thế dữ liệu đã lưu trước
đó. Giao diện, đăng ký và check-in sẽ được xử lý ở các phase riêng.
