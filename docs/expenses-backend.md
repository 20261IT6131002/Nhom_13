# Bàn giao backend Chi phí

Khởi tạo `ExpenseCategoryService(database: DatabaseClient)` và
`ExpenseService(database: DatabaseClient)` từ `event_manager.expense_service`.
Các model và exception về chi phí nằm trong `event_manager.expense`.

## Phương thức công khai

### ExpenseCategoryService

| Chữ ký | Kết quả |
| --- | --- |
| `list_categories(is_active: bool \| None = None) -> list[ExpenseCategory]` | Sắp theo tên và mã. `None` lấy tất cả, `True` lấy danh mục đang hoạt động, `False` lấy danh mục đã ngừng hoạt động. |
| `get_category(category_id: int) -> ExpenseCategory` | Chi tiết danh mục. |
| `create_category(data: ExpenseCategoryInput) -> ExpenseCategory` | Danh mục vừa tạo. |
| `update_category(category_id: int, data: ExpenseCategoryInput) -> ExpenseCategory` | Danh mục sau khi cập nhật. Gửi đủ các trường cần giữ. |
| `delete_category(category_id: int) -> None` | Xóa danh mục chưa có khoản chi tham chiếu. |

`ExpenseCategoryInput(name: str, description: str | None = None, is_active: bool = True)`.
`ExpenseCategory` có các trường trên cùng `category_id: int`,
`created_at: datetime` và `updated_at: datetime`.

### ExpenseService

| Chữ ký | Kết quả |
| --- | --- |
| `list_expenses(event_id: int \| None = None, category_id: int \| None = None) -> list[Expense]` | Kết hợp các bộ lọc bằng AND. Sắp ngày chi rồi mã giảm dần. Trả `[]` nếu không có khoản chi khớp. |
| `get_expense(expense_id: int) -> Expense` | Chi tiết khoản chi. |
| `create_expense(data: ExpenseInput) -> Expense` | Khoản chi vừa tạo. |
| `update_expense(expense_id: int, data: ExpenseInput) -> Expense` | Khoản chi sau khi cập nhật. Gửi đủ các trường cần giữ, kể cả mã sự kiện và danh mục. |
| `delete_expense(expense_id: int) -> None` | Xóa khoản chi hiện hữu. Schema hiện tại không có bảng tham chiếu đến khoản chi. |
| `total_for_event(event_id: int) -> Decimal` | Tổng tiền thực chi của sự kiện. Sự kiện có tồn tại và chưa có khoản chi trả về `Decimal("0.00")`. |

```text
ExpenseInput(
    event_id: int,
    category_id: int,
    description: str,
    amount: Decimal,
    expense_date: date,
    payee: str | None = None,
    notes: str | None = None,
)
```

`Expense` có các trường trên cùng `expense_id: int`, `created_at: datetime`
và `updated_at: datetime`.

## Quy tắc nghiệp vụ

- Tên danh mục và nội dung chi là bắt buộc. Giới hạn lần lượt là 100 và
  255 ký tự. Mô tả danh mục và ghi chú tối đa 500 ký tự. Người nhận tối đa
  150 ký tự. Service bỏ khoảng trắng ở hai đầu và chuyển chuỗi tùy chọn
  rỗng thành `None`.
- Tên danh mục duy nhất theo collation MySQL `utf8mb4_0900_ai_ci`, bỏ qua
  khác biệt hoa thường và dấu. Ràng buộc áp dụng cả danh mục đã ngừng hoạt động.
- Khoản chi phải có sự kiện và danh mục tồn tại. Danh mục phải đang hoạt động
  khi thêm khoản chi hoặc đổi danh mục. Khoản chi cũ giữ nguyên danh mục đã
  ngừng hoạt động vẫn sửa được. Dùng `update_category` với `is_active=False`
  để ngừng sử dụng danh mục và giữ lịch sử.
- Dùng `Decimal` từ chuỗi, ví dụ `Decimal("125000.50")`. Khoảng hợp lệ từ
  `0.01` đến `9999999999999.99`. Service từ chối giá trị cần làm tròn để lưu
  hai chữ số thập phân. Ngày chi dùng `date` từ năm 1000 đến năm 9999.
- Ngày chi có thể nằm ngoài lịch sự kiện. Các thao tác chi phí không phụ
  thuộc vào trạng thái sự kiện. Schema và thiết kế không đặt các điều kiện đó.
- `Event.budget` là ngân sách dự kiến. `total_for_event` tính tổng
  `expenses.amount` bằng `SUM` trong MySQL. Khoản chi có thể vượt ngân sách
  và việc ghi chi phí không cập nhật `Event.budget`.
- Thao tác ghi kiểm tra dữ liệu trong transaction và trả kết quả sau commit.
  Khi thêm hoặc sửa khoản chi, transaction khóa sự kiện và danh mục đích
  để giữ ràng buộc tồn tại và trạng thái danh mục trong lúc lưu.

## Exception cho giao diện

| Exception | Trường hợp |
| --- | --- |
| `ExpenseValidationError` | Mã, trường nhập hoặc bộ lọc sai kiểu hay vượt giới hạn. |
| `ExpenseCategoryDuplicateError` | Tên danh mục đã được dùng. |
| `ExpenseCategoryInUseError` | Danh mục có khoản chi tham chiếu. |
| `ExpenseCategoryInactiveError` | Đang gán danh mục đã ngừng hoạt động. |
| `ExpenseCategoryNotFoundError` | Danh mục đã bị xóa hoặc không tồn tại. |
| `ExpenseNotFoundError` | Khoản chi đã bị xóa hoặc không tồn tại. |
| `EventNotFoundError` | Sự kiện đã bị xóa hoặc không tồn tại. Import từ `event_manager.event`. |
| `DatabaseError` | Lỗi kết nối hoặc truy vấn, gồm lỗi chờ khóa. Import từ `event_manager.database`. |

## Tích hợp worker Tkinter

Lấy sự kiện qua `EventService.list_events()` và danh mục đang hoạt động qua
`ExpenseCategoryService.list_categories(is_active=True)`. Lưu mã từ bản ghi
đã chọn. Khi sửa khoản chi, có thể đọc riêng danh mục hiện tại bằng
`get_category` để hiển thị lựa chọn nếu danh mục đó đã ngừng hoạt động.
Dùng `date.fromisoformat` và `Decimal` để chuyển dữ liệu nhập, xử lý lỗi
chuyển đổi ngay tại form. Đọc widget ở main thread rồi truyền dữ liệu thuần
vào worker. Khóa nút Lưu trong lúc chờ và mở lại nút trong callback.

```python
from datetime import date
from decimal import Decimal

from event_manager.expense import ExpenseInput
from event_manager.expense_service import ExpenseService
from event_manager.ui.worker import run_async

service = ExpenseService(database)
data = ExpenseInput(
    event_id=selected_event_id,
    category_id=selected_category_id,
    description=description_text,
    amount=Decimal(amount_text),
    expense_date=date.fromisoformat(expense_date_text),
)
run_async(parent, lambda: service.create_expense(data), on_saved, on_error)
```

Sau khi lưu hoặc xóa thành công, gọi `list_expenses(event_id=...)` và
`total_for_event(event_id)` qua worker để cập nhật bảng và tổng thực chi.
Nếu có lọc danh mục, tổng thực chi vẫn bao gồm mọi khoản chi của sự kiện.
