# Bàn giao backend Events — Phase 1D.1

`EventService` nhận một `DatabaseClient`. Service dùng cùng cơ chế mở kết nối,
commit và rollback với Venues. Import service từ `event_manager.event_service`.
Import `Event`, `EventInput`, `EventStatus` và nhóm lỗi `EventError` từ
`event_manager.event`.

## Interface cho Antigravity

| Phương thức | Trả về | Hành vi |
| --- | --- | --- |
| `list_events(search="", status=None)` | `list[Event]` | Tìm chuỗi con trong tiêu đề. Lọc theo trạng thái nếu có. Sắp xếp theo giờ bắt đầu rồi mã sự kiện. |
| `get_event(event_id)` | `Event` | Đọc đủ các cột của sự kiện theo mã. |
| `create_event(data, status="draft")` | `Event` | Tạo bản nháp hoặc tạo trực tiếp ở trạng thái `scheduled`. |
| `update_event(event_id, data)` | `Event` | Thay toàn bộ trường nhập từ `EventInput`, giữ nguyên mã và trạng thái. |
| `set_status(event_id, status)` | `Event` | Chuyển theo vòng đời bên dưới. Gọi lại với cùng trạng thái trả về bản ghi hiện tại. |
| `delete_event(event_id)` | `None` | Xóa vật lý khi không có bản ghi tham chiếu. |

Ví dụ tạo dữ liệu cho form và gọi service khi tác vụ nền được thực thi:

```python
from datetime import datetime
from decimal import Decimal

from event_manager.event import EventInput
from event_manager.event_service import EventService

service = EventService(database)
data = EventInput(
    venue_id=selected_venue_id,
    title="Hội thảo Python",
    start_at=datetime(2030, 3, 15, 9),
    end_at=datetime(2030, 3, 15, 11),
    capacity_limit=None,
    budget=Decimal("1500000.00"),
)
event = service.create_event(data)
```

`database` là `DatabaseClient` đã cấu hình. Form chuyển thời gian sang
`datetime` giờ Việt Nam, bỏ thông tin múi giờ và phần nhỏ hơn giây trước khi
truyền. Nếu đầu vào có múi giờ, quy đổi sang giờ Việt Nam trước khi bỏ
`tzinfo`. Giờ kết thúc phải sau giờ bắt đầu. Ngân sách nhận `Decimal` không
âm, tối đa hai chữ số thập phân theo `DECIMAL(15,2)`. Giới hạn trống truyền
`None` để dùng sức chứa địa điểm. Form có thể dùng
`VenueService.list_venues(is_active=True)` để nạp địa điểm cho sự kiện mới.
Khi sửa, hiển thị cả địa điểm hiện tại dù địa điểm đó đã ngừng hoạt động.

Chạy các lệnh service trong worker và cập nhật Tkinter trên main thread
qua `after()`. Hiển thị thay đổi sau khi service trả kết quả đã commit.
Với `EventNotFoundError` hoặc `EventChangedError`, tải lại dữ liệu trước khi
cho người dùng thao tác lại.

## Trạng thái và ràng buộc

- `draft` chuyển được sang `scheduled` hoặc `cancelled`.
- `scheduled` chuyển được sang `completed` hoặc `cancelled`.
- `completed` và `cancelled` chỉ được xem. Vẫn có thể xóa vật lý nếu không có
  đăng ký, chi phí, tài trợ hoặc lịch sử email tham chiếu. Khi có tham chiếu,
  service trả `EventInUseError` và MySQL giữ nguyên các bản ghi.
- Chỉ `scheduled` chiếm lịch. Hai khung giờ liền nhau được phép. Khi lên lịch
  hoặc dời lịch, service kiểm tra sự kiện khác tại địa điểm đích.
- Địa điểm phải hoạt động khi tạo, đổi địa điểm, lên lịch hoặc dời lịch đã
  chốt. Sự kiện hiện hữu ở địa điểm ngừng hoạt động vẫn giữ lịch cũ và có thể
  sửa thông tin thông thường trước khi kết thúc.
- Giới hạn sức chứa phải phù hợp với địa điểm và không thấp hơn số đăng ký
  chưa hủy khi sửa hoặc lên lịch. Các thao tác ghi khóa địa điểm trước, sau đó
  khóa sự kiện và các hàng đọc để xét sức chứa hoặc lịch trong transaction.

| Lỗi | Khi nào xuất hiện |
| --- | --- |
| `EventValidationError` | Sai kiểu hoặc giá trị của trường nhập. |
| `EventStatusError` | Trạng thái không hợp lệ hoặc không cho phép thao tác. |
| `EventCapacityError` | Giới hạn vượt sức chứa hoặc thấp hơn số đăng ký chưa hủy. |
| `EventScheduleConflictError` | Trùng khung giờ đã lên lịch. |
| `EventNotFoundError`, `EventChangedError` | Sự kiện bị xóa hoặc đổi địa điểm giữa lúc đọc và khóa. |
| `EventInUseError` | Xóa sự kiện có dữ liệu tham chiếu. |
| `VenueNotFoundError`, `VenueInactiveError` | Địa điểm không tồn tại hoặc ngừng hoạt động. Import từ `event_manager.venue`. |
| `DatabaseError` | Lỗi kết nối hoặc giao dịch MySQL. Import từ `event_manager.database`. |

Phase này cung cấp backend và kiểm thử. Màn hình Events, đăng ký, chi phí, tài
trợ và gửi email chưa được triển khai. Test tích hợp có kiểm tra hai yêu cầu
đặt cùng địa điểm đồng thời. Service báo lỗi nếu phát hiện sự kiện đổi địa
điểm khi đang thao tác. Các lần lưu form cùng địa điểm không có cơ chế kiểm
tra phiên bản để phát hiện dữ liệu form đã cũ.
