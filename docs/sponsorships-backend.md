# Bàn giao backend Nhà tài trợ và Tài trợ

Khởi tạo `SponsorService(database: DatabaseClient)` và
`SponsorshipService(database: DatabaseClient)` từ
`event_manager.sponsorship_service`. Model và lỗi nghiệp vụ của hai service
nằm trong `event_manager.sponsorship`.

## Model

```text
SponsorInput(
    name: str,
    contact_person: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    address: str | None = None,
    notes: str | None = None,
    is_active: bool = True,
)

SponsorshipInput(
    event_id: int,
    sponsor_id: int,
    amount: Decimal,
    status: SponsorshipStatus = "pledged",
    benefits: str | None = None,
    received_at: datetime | None = None,
    notes: str | None = None,
)
```

- `Sponsor` có các trường của `SponsorInput` cùng `sponsor_id: int`,
  `created_at: datetime` và `updated_at: datetime`.
- `Sponsorship` có các trường của `SponsorshipInput` cùng
  `sponsorship_id: int`, `created_at: datetime` và `updated_at: datetime`.
- `SponsorshipStatus` là `Literal["pledged", "received", "cancelled"]`.
- `SponsorshipTotals` có `committed: Decimal` và `received: Decimal`.

## Phương thức công khai

### SponsorService

| Chữ ký | Kết quả |
| --- | --- |
| `list_sponsors(search: str = "", is_active: bool \| None = None) -> list[Sponsor]` | Tìm theo tên, người liên hệ, email hoặc điện thoại. Có thể kết hợp với bộ lọc hoạt động. Sắp theo tên rồi mã. |
| `get_sponsor(sponsor_id: int) -> Sponsor` | Chi tiết nhà tài trợ. |
| `create_sponsor(data: SponsorInput) -> Sponsor` | Nhà tài trợ vừa tạo. |
| `update_sponsor(sponsor_id: int, data: SponsorInput) -> Sponsor` | Nhà tài trợ sau khi cập nhật. Gửi đủ các trường cần giữ. |
| `delete_sponsor(sponsor_id: int) -> None` | Xóa nhà tài trợ chưa có khoản tài trợ tham chiếu. |

### SponsorshipService

| Chữ ký | Kết quả |
| --- | --- |
| `list_sponsorships(event_id: int \| None = None, sponsor_id: int \| None = None, status: SponsorshipStatus \| None = None) -> list[Sponsorship]` | Kết hợp các bộ lọc đã chọn bằng AND. Sắp mới nhất trước theo thời điểm tạo rồi mã. |
| `get_sponsorship(sponsorship_id: int) -> Sponsorship` | Chi tiết khoản tài trợ. |
| `create_sponsorship(data: SponsorshipInput) -> Sponsorship` | Khoản tài trợ vừa tạo ở trạng thái `pledged`. |
| `update_sponsorship(sponsorship_id: int, data: SponsorshipInput) -> Sponsorship` | Khoản tài trợ sau khi cập nhật. Gửi đầy đủ dữ liệu, kể cả giá trị cần giữ. |
| `delete_sponsorship(sponsorship_id: int) -> None` | Xóa khoản tài trợ đang cam kết của sự kiện cho phép ghi. |
| `totals_for_event(event_id: int) -> SponsorshipTotals` | Trả tổng cam kết và thực nhận của một sự kiện hiện hữu. |

Truyền `None` để bỏ qua bộ lọc tương ứng. Danh sách trả `[]` khi không có dòng
khớp. Tìm kiếm nhà tài trợ dùng chuỗi con và coi `%`, `_`, `!` là ký tự
thông thường. Thao tác ghi chỉ trả kết quả sau commit.

## Validation và lịch sử

- Tên nhà tài trợ bắt buộc, tối đa 150 ký tự. Người liên hệ tối đa 150,
  email 254, điện thoại 20, địa chỉ 255, ghi chú 500 ký tự. Email tùy chọn
  phải có dạng `tên@miền` khi nhập. Điện thoại là chuỗi để giữ số 0 đầu,
  mã quốc gia và dấu phân cách. Chuỗi được bỏ khoảng trắng hai đầu. Trường
  tùy chọn để trống được lưu thành `NULL`.
- MySQL kiểm tra tên nhà tài trợ duy nhất theo collation
  `utf8mb4_0900_ai_ci`, bỏ qua khác biệt hoa thường và dấu. Email và điện
  thoại có thể trùng. Các mã là số nguyên dương trong phạm vi `INT UNSIGNED`.
- Một cặp sự kiện và nhà tài trợ có tối đa một dòng, kể cả khi khoản tài
  trợ đã hủy. Xóa nhà tài trợ còn tham chiếu bị MySQL chặn. Để ngừng sử dụng
  và giữ lịch sử, gọi `update_sponsor` với `is_active=False`.
- Sự kiện và nhà tài trợ phải tồn tại. Khi tạo hoặc đổi nhà tài trợ,
  nhà tài trợ được chọn phải đang hoạt động. Khoản cũ có thể giữ nhà tài trợ
  đã ngừng hoạt động. Sự kiện đã hủy chỉ cho đọc. Sự kiện đã hoàn thành
  vẫn cho ghi và đối soát theo các quy tắc của từng trạng thái tài trợ.
- Khoản mới bắt đầu ở `pledged`. Khoản `pledged` có thể sửa, chuyển sang
  `received` hoặc `cancelled`, hoặc xóa. Khi đã `received` hoặc
  `cancelled`, chỉ sửa `benefits` và `notes`. Trạng thái, sự kiện,
  nhà tài trợ, số tiền và ngày nhận được giữ nguyên.
- Số tiền dùng `Decimal`, từ `0.01` đến `9999999999999.99`. Giá trị
  cần làm tròn để lưu hai chữ số thập phân bị từ chối. Quyền lợi và ghi chú
  khoản tài trợ tối đa 500 ký tự mỗi trường.
- `received_at` bắt buộc ở trạng thái `received` và phải là `None` ở
  hai trạng thái còn lại. Giá trị là `datetime` giờ Việt Nam, từ năm
  1000, chính xác đến giây, không kèm múi giờ.

## Tổng hợp theo sự kiện

`totals_for_event` dùng một truy vấn `SUM` trong MySQL. `committed` gồm
`pledged` và `received`. `received` chỉ gồm `received`. Mỗi tổng trả về
`Decimal("0.00")` nếu không có dòng đủ điều kiện. Khoản lịch sử của nhà
tài trợ đã ngừng hoạt động vẫn được tính theo trạng thái của khoản đó.
`Event.budget` tiếp tục là ngân sách dự kiến.

Schema chỉ lưu giá trị tiền tệ `amount` và một dòng cho mỗi cặp. Việc
phân loại hiện vật, định giá hiện vật và lưu nhiều đợt giải ngân nằm ngoài
phạm vi API này.

## Exception cho giao diện

| Exception | Trường hợp |
| --- | --- |
| `SponsorshipValidationError` | Mã, bộ lọc, trường nhập, số tiền hoặc ngày nhận không hợp lệ. |
| `SponsorNotFoundError` | Nhà tài trợ không tồn tại. |
| `SponsorDuplicateError` | Tên nhà tài trợ đã được sử dụng. |
| `SponsorInUseError` | Nhà tài trợ có khoản tài trợ tham chiếu. |
| `SponsorInactiveError` | Đang tạo hoặc đổi sang nhà tài trợ đã ngừng hoạt động. |
| `SponsorshipNotFoundError` | Khoản tài trợ không tồn tại. |
| `SponsorshipDuplicateError` | Đã có dòng cho cặp sự kiện và nhà tài trợ. |
| `SponsorshipStatusError` | Trạng thái sự kiện hoặc khoản tài trợ không cho phép thao tác. |
| `SponsorshipChangedError` | Khoản tài trợ vừa đổi sự kiện trong lúc xử lý. Tải lại rồi thử lại. |
| `EventNotFoundError` | Sự kiện không tồn tại. Import từ `event_manager.event`. |
| `DatabaseError` | Lỗi kết nối hoặc thao tác MySQL. Import từ `event_manager.database`. |

Các lỗi nghiệp vụ của phân hệ kế thừa `SponsorshipError`. Dùng thông báo của
lỗi đã biết cho người dùng và xử lý lỗi bất ngờ bằng thông báo chung.

## Gọi từ worker Tkinter

Lấy danh sách sự kiện qua `EventService.list_events()`. Khi chọn nhà tài trợ
cho khoản mới, gọi `SponsorService.list_sponsors(is_active=True)`. Khi sửa,
có thể đọc thêm nhà tài trợ hiện tại bằng `get_sponsor` để giữ lựa chọn cũ.
Đọc widget và chuyển kiểu ở main thread trước khi đưa tác vụ vào worker.

```python
from decimal import Decimal

from event_manager.sponsorship import SponsorshipInput
from event_manager.sponsorship_service import SponsorshipService
from event_manager.ui.worker import run_async

service = SponsorshipService(database)
data = SponsorshipInput(
    event_id=selected_event_id,
    sponsor_id=selected_sponsor_id,
    amount=Decimal(amount_text),
    notes=notes_text,
)
run_async(parent, lambda: service.create_sponsorship(data), on_saved, on_error)
```

Khóa nút Lưu khi tác vụ đang chạy. Sau khi lưu, chạy đọc danh sách và
`totals_for_event(selected_event_id)` qua worker rồi cập nhật bảng và tổng
trong callback trên main thread.
