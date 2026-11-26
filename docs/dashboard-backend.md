# Backend Dashboard, thống kê và báo cáo

## API

Import `DashboardService` từ `event_manager.dashboard_service` và các model
từ `event_manager.dashboard`. Constructor nhận `database: DatabaseClient`
và tùy chọn chỉ truyền bằng tên `clock: Callable[[], datetime]`. Đồng hồ
mặc định dùng giờ Việt Nam. Đồng hồ test trả `datetime` giờ Việt Nam
không kèm múi giờ.

| Chữ ký | Kết quả |
| --- | --- |
| `get_overview(filters: DashboardFilter \| None = None, *, upcoming_limit: int = 10) -> DashboardOverview` | Chỉ số hệ thống, chỉ số theo phạm vi sự kiện và danh sách sắp diễn ra. |
| `get_chart_data(filters: DashboardFilter \| None = None) -> DashboardCharts` | Số sự kiện theo trạng thái và tháng, thực chi theo danh mục, tài chính từng sự kiện. |
| `get_event_report(event_id: int) -> EventReport` | Hồ sơ `Event`, đăng ký, check-in, tài chính, email và thực chi theo danh mục của một sự kiện. |

## Bộ lọc

`DashboardFilter(event_id: int | None = None, start_from: date | None = None,
start_to: date | None = None, status: EventStatus | None = None)`.

- `None` hoặc bộ lọc trống lấy toàn bộ sự kiện ở cả bốn trạng thái.
  Kết hợp mã sự kiện, khoảng ngày và trạng thái bằng AND.
- Khoảng ngày áp dụng cho `events.start_at` theo giờ Việt Nam. Tính từ
  `00:00:00` của ngày đầu đến hết `23:59:59` của ngày cuối vì cột
  `DATETIME` lưu tới giây. Có thể bỏ một trong hai đầu. Ngày nhập là
  `date` từ năm 1000 trở đi và ngày đầu không được sau ngày cuối.
- Đăng ký, chi phí, tài trợ và email được tính theo sự kiện khớp bộ lọc.
  Ngày đăng ký, ngày chi, thời điểm nhận tài trợ và thời điểm gửi email
  có thể nằm ngoài khoảng ngày sự kiện.
- `event_id` phải là số nguyên dương trong phạm vi `INT UNSIGNED`
  và phải tồn tại. Một mã tồn tại nhưng không khớp bộ lọc khác cho kết quả
  phạm vi rỗng.
- Các chỉ số trong `SystemCounts` luôn tính trên toàn hệ thống.

## Model và chỉ số

Các model là dataclass. Trường đếm dùng `int`, trường tiền dùng `Decimal`.

| Model | Trường và ý nghĩa |
| --- | --- |
| `SystemCounts` | `venues`, `active_venues`, `attendees`, `sponsors`, `active_sponsors`. `attendees` đếm hồ sơ toàn hệ thống. Trạng thái hoạt động lấy từ `is_active`. |
| `EventCounts` | `draft`, `scheduled`, `completed`, `cancelled`. Thuộc tính `total` cộng bốn nhóm. |
| `RegistrationStats` | `total`, `registered`, `attended`, `cancelled`, `absent`, `checked_in`, `unique_attendees`. `total` đếm tất cả dòng. `unique_attendees` đếm mã hồ sơ khác nhau có ít nhất một lượt đăng ký chưa hủy trong phạm vi. |
| `FinancialTotals` | `budget`, `expenses`, `committed`, `received` và hai thuộc tính tính từ các giá trị này là `budget_difference`, `outstanding`. |
| `EmailStats` | `total`, `unique_recipients`, `invitation`, `reminder`, `sent`, `failed`, `pending`. `total` đếm dòng lịch sử, kể cả một người có nhiều lần gửi. `unique_recipients` đếm theo mã hồ sơ. |
| `UpcomingEvent` | `event_id: int`, `title: str`, `start_at: datetime`, `end_at: datetime`, `venue_name: str`. |
| `MonthlyEventCount` | `year: int`, `month: int`, `total: int`. |
| `CategoryExpense` | `category_id: int`, `name: str`, `amount: Decimal`. |
| `EventFinance` | `event_id: int`, `title: str`, `status: EventStatus`, `finance: FinancialTotals`. |

- `DashboardOverview` có `system: SystemCounts`, `events: EventCounts`,
  `registrations: RegistrationStats`, `finance: FinancialTotals`,
  `emails: EmailStats`, `upcoming: list[UpcomingEvent]`.
- `DashboardCharts` có `events_by_status: EventCounts`,
  `events_by_month: list[MonthlyEventCount]`,
  `expenses_by_category: list[CategoryExpense]`,
  `finance_by_event: list[EventFinance]`.
- `EventReport` có `event: Event`, `registrations: RegistrationStats`,
  `finance: FinancialTotals`, `emails: EmailStats`,
  `expenses_by_category: list[CategoryExpense]`.

### Check-in và thời gian

`valid = total - cancelled`. `checked_in` chỉ đếm `attended` có
`check_in_at` theo RegistrationService. `check_in_rate` là
`checked_in / valid × 100`, làm tròn hai chữ số với `ROUND_HALF_UP`.
Nếu `valid == 0`, thuộc tính trả `None` để hiển thị “Chưa có dữ liệu”.
`Decimal("0.00")` là tỷ lệ hợp lệ khi có đăng ký nhưng chưa có check-in.
Đây là tỷ lệ check-in theo phạm vi chọn và có thể gồm sự kiện chưa bắt đầu.

`upcoming` chỉ lấy `scheduled` có `start_at` sau thời điểm hiện tại,
sắp theo `start_at` rồi `event_id`. Giới hạn từ 1 đến 100, mặc định 10.
Biểu đồ theo tháng nhóm theo năm và tháng của `start_at`. Chỉ các tháng
có sự kiện được trả về, theo thứ tự thời gian.

### Tài chính và lịch sử email

- `budget` cộng ngân sách dự kiến của từng sự kiện, kể cả ngân sách 0.
  `expenses` cộng thực chi. `budget_difference = budget - expenses`,
  có thể âm. Tài trợ được trình bày riêng với ngân sách.
- `committed` gồm `pledged` và `received`. `received` chỉ gồm
  `received`. `outstanding = committed - received`. Khoản tài trợ
  `cancelled` không được cộng.
- Sự kiện đã hủy vẫn được tính tài chính nếu thuộc bộ lọc. Khoản chi của
  danh mục inactive và khoản tài trợ của nhà tài trợ inactive vẫn được
  tính theo dữ liệu lịch sử.
- Tổng ngân sách, chi phí và tài trợ được tổng hợp riêng. Dữ liệu theo
  sự kiện tổng hợp từng bảng con thành một dòng trên mỗi sự kiện trước
  khi ghép. `finance_by_event` gồm cả sự kiện chưa có khoản chi hoặc tài
  trợ, sắp theo thời gian bắt đầu và mã. Danh mục chưa phát sinh khoản chi
  không xuất hiện trong biểu đồ.
- Email chỉ đọc `email_logs`. `pending` có thể cần đối soát.
  `sent` ghi nhận trạng thái hệ thống lưu sau khi SMTP tiếp nhận thư.

Ví dụ một sự kiện có ngân sách 0, khoản chi 0,10 và 0,20, cam kết 7,30
trong đó đã nhận 2,20 sẽ trả:

```python
FinancialTotals(
    budget=Decimal("0.00"),
    expenses=Decimal("0.30"),
    committed=Decimal("7.30"),
    received=Decimal("2.20"),
)
```

`budget_difference` là `Decimal("-0.30")` và `outstanding` là
`Decimal("5.10")`. Phạm vi rỗng trả số đếm 0, tổng
`Decimal("0.00")`, danh sách rỗng và tỷ lệ check-in `None`.

## Exception và gọi từ Tkinter

| Exception | Cách xử lý |
| --- | --- |
| `DashboardValidationError` | Thông báo bộ lọc hoặc giới hạn sai. |
| `EventNotFoundError` từ `event_manager.event` | Làm mới bộ chọn sự kiện. |
| `DatabaseError` từ `event_manager.database` | Hiển thị lỗi an toàn và cho phép tải lại. Service không trả số 0 khi truy vấn lỗi. |

Đọc widget và chuyển chuỗi ngày sang `date` trên main thread trước khi
gọi worker. Đặt trạng thái đang tải rồi cập nhật widget trong callback.
Nếu bộ lọc đổi khi đang tải, so sánh mã lượt tải trước khi hiển thị kết quả.

```python
from datetime import date

from event_manager.dashboard import DashboardFilter
from event_manager.dashboard_service import DashboardService
from event_manager.ui.worker import run_async

service = DashboardService(database)
filters = DashboardFilter(start_from=date(2026, 11, 1), status="scheduled")
run_async(parent, lambda: service.get_overview(filters), on_loaded, on_error)
```

Mỗi lần gọi dùng một snapshot MySQL chỉ đọc ở mức `REPEATABLE READ` và
đóng kết nối khi hoàn tất. Hai phương thức gọi riêng có thể đọc hai thời
điểm khác nhau. Backend trả dữ liệu cho biểu đồ và báo cáo, chưa bao gồm
render biểu đồ, giao diện hoặc xuất file. Báo cáo hiện phản ánh dữ liệu
trong các bảng nghiệp vụ, không lưu chuỗi snapshot của các lần chạy trước.
