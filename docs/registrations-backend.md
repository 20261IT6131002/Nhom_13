# Bàn giao backend đăng ký tham dự và check-in — Phase 1F.1

Import `RegistrationService` từ `event_manager.registration_service` và khởi
tạo bằng `DatabaseClient` của ứng dụng. Kiểu trả về `Registration`, kiểu trạng
thái `RegistrationStatus` và các lỗi nghiệp vụ nằm trong
`event_manager.registration`.

## Interface cho Antigravity

| Chữ ký | Kết quả |
| --- | --- |
| `list_registrations(event_id: int \| None = None, attendee_id: int \| None = None, status: RegistrationStatus \| None = None) -> list[Registration]` | Kết hợp các bộ lọc có giá trị. Sắp xếp theo `registered_at` rồi `registration_id`. Không có kết quả trả `[]`. |
| `get_registration(registration_id: int) -> Registration` | Đọc một đăng ký bằng mã. |
| `register(event_id: int, attendee_id: int, notes: str \| None = None) -> Registration` | Tạo đăng ký mới ở trạng thái `registered`. |
| `cancel_registration(registration_id: int) -> Registration` | Chuyển một đăng ký `registered` sang `cancelled`. |
| `reactivate_registration(registration_id: int) -> Registration` | Chuyển một đăng ký `cancelled` về `registered` nếu còn chỗ. |
| `check_in(event_id: int, attendee_id: int) -> Registration` | Tìm đúng cặp sự kiện và người tham dự rồi ghi nhận check-in. |
| `count_checked_in(event_id: int) -> int` | Đếm đăng ký `attended` có `check_in_at` của sự kiện. |
| `get_availability(event_id: int) -> tuple[int, int]` | Đọc sức chứa hiệu lực và số chỗ còn lại, theo thứ tự đó. Báo `EventNotFoundError` nếu sự kiện không còn tồn tại. |

`Registration` là dataclass bất biến gồm `registration_id`, `event_id`,
`attendee_id`, `status`, `registered_at`, `check_in_at`, `notes` và
`updated_at`. Các mã là `int`; các mốc thời gian là `datetime` theo giờ Việt
Nam, riêng `check_in_at` có thể là `None`. `notes` là `str | None`.

## Quy tắc nghiệp vụ

- Đăng ký, hủy và đăng ký lại chỉ áp dụng cho sự kiện `scheduled` và trước
  `start_at`. Đăng ký mới yêu cầu người tham dự tồn tại. Ngừng hoạt động địa
  điểm vẫn giữ nguyên lịch hiện hữu của sự kiện đã lên lịch.
- Mỗi cặp `(event_id, attendee_id)` có tối đa một dòng. Với dòng đã hủy, dùng
  `reactivate_registration`. Thao tác này giữ nguyên mã, `registered_at` và
  ghi chú, đồng thời kiểm tra lại cửa sổ đăng ký và số chỗ.
- Khi có `events.capacity_limit`, dùng giá trị đó. Nếu giá trị là `NULL`,
  dùng `venues.capacity`. Mọi dòng có trạng thái khác `cancelled` đều chiếm
  chỗ. Ghi chú dài tối đa 500 ký tự sau khi bỏ khoảng trắng ở hai đầu.
- Check-in chỉ áp dụng cho đăng ký `registered` của sự kiện `scheduled`, từ
  đúng 30 phút trước `start_at` đến trước `end_at`. Một lần lưu ghi đồng thời
  `attended` và `check_in_at`. Các lần check-in lại bị từ chối và giữ nguyên
  thời điểm check-in đã lưu.
- Service dùng đồng hồ Việt Nam UTC+7, lưu đến giây. Tham số tùy chọn `clock`
  ở constructor dùng cho test và phải trả về `datetime` giờ Việt Nam không
  kèm múi giờ. Màn hình gọi service bằng đồng hồ mặc định.

Các thao tác ghi khóa địa điểm rồi sự kiện, sau đó khóa người tham dự khi
tạo mới và các bản ghi đăng ký cần đọc. Kiểm tra chỗ và ghi thay đổi chạy
trong cùng transaction. Kết quả chỉ được trả sau khi commit. Nếu địa điểm
của sự kiện thay đổi giữa lúc đọc và khóa, người dùng cần tải lại và thử lại.

Form đọc số chỗ bằng `get_availability` khi chọn sự kiện và sau khi lưu lỗi.
Số chỗ là ảnh chụp tại thời điểm truy vấn. Backend kiểm tra lại trong
transaction khi đăng ký hoặc đăng ký lại.

## Exception và tích hợp Tkinter

| Exception | Trường hợp |
| --- | --- |
| `RegistrationValidationError` | Mã, bộ lọc hoặc ghi chú không hợp lệ. |
| `RegistrationNotFoundError` | Đăng ký không còn tồn tại hoặc người tham dự chưa đăng ký sự kiện đó. |
| `RegistrationDuplicateError` | Cặp sự kiện và người tham dự đã có một dòng. Nếu đã hủy, hiển thị thao tác đăng ký lại. |
| `RegistrationCapacityError` | Đã hết chỗ khi đăng ký hoặc đăng ký lại. |
| `RegistrationStatusError` | Trạng thái đăng ký từ chối thao tác, gồm cả check-in lặp. |
| `RegistrationWindowError` | Sự kiện chưa lên lịch, đã kết thúc hoặc ngoài khung giờ cho phép. |
| `EventNotFoundError`, `EventChangedError` | Sự kiện mất hoặc vừa đổi địa điểm. Import từ `event_manager.event`. |
| `AttendeeNotFoundError`, `VenueNotFoundError` | Người tham dự hoặc địa điểm không tồn tại. Import từ `event_manager.attendee` và `event_manager.venue`. |
| `DatabaseError` | Lỗi MySQL hoặc transaction. Import từ `event_manager.database`. |

Màn hình có thể nạp sự kiện qua `EventService`, tìm hồ sơ qua `AttendeeService`
và lưu mã của các dòng được chọn. Đọc widget trên main thread. Chạy service
qua `run_async`, khóa nút trong lúc chờ, rồi tải lại danh sách và số đã
check-in khi callback thành công.

```python
from event_manager.registration_service import RegistrationService
from event_manager.ui.worker import run_async

service = RegistrationService(database)
notes = notes_widget.get("1.0", "end-1c")
run_async(
    parent,
    lambda: service.register(selected_event_id, selected_attendee_id, notes),
    on_saved,
    on_error,
)
```

Backend hỗ trợ đọc trạng thái `absent` từ dữ liệu có sẵn. Việc đánh dấu vắng,
mã QR và thiết bị check-in nằm ngoài phạm vi. Service chưa tự thử lại khi
MySQL báo deadlock hoặc quá thời gian chờ khóa.
