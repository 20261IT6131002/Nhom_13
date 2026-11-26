# Backend email sự kiện

Backend tạo nội dung tiếng Việt, gửi qua SMTP và lưu lịch sử trong
`email_logs`. Cấu hình SMTP chỉ cần khi gửi. Việc đọc lịch sử và tạo bản
nháp chỉ cần kết nối MySQL.

## Dữ liệu

| Model | Trường |
| --- | --- |
| `EmailContent` | `subject: str`, `body: str`. |
| `EmailRecipient` | `attendee_id: int`, `full_name: str`, `email: str`. |
| `EmailLog` | `email_log_id: int`, `event_id: int`, `attendee_id: int`, `email_type: EmailType`, `recipient_email: str`, `subject: str`, `status: EmailLogStatus`, `error_message: str \| None`, `sent_at: datetime \| None`, `created_at: datetime`, `updated_at: datetime`. |
| `EmailSendResult` | `attendee_id: int`, `email_log_id: int \| None`, `status: EmailSendStatus`, `history_updated: bool`, `message: str \| None`. |

`EmailType` gồm `invitation` và `reminder`. `EmailLogStatus` gồm
`pending`, `sent` và `failed`. Hai khóa ngoại bắt buộc trỏ đến đúng một
sự kiện và một người tham dự. Lịch sử giữ địa chỉ thực tế đã dùng, kể cả
khi email hồ sơ thay đổi. Schema lưu tiêu đề tối đa 255 ký tự và thông báo
lỗi tối đa 1.000 ký tự. Nội dung thư nằm trong bộ nhớ khi gửi.

## API và người nhận

Import `EmailService` từ `event_manager.email_service` và các model từ
`event_manager.email_log`. Khởi tạo bằng
`EmailService(database: DatabaseClient, sender: EmailSender | None = None, *, clock: Callable[[], datetime] = _now_vietnam)`.
`sender` thay thế SMTP thật trong test. Nếu truyền `clock`, hàm phải trả
giờ Việt Nam không kèm múi giờ, chính xác đến giây.

| Phương thức | Kết quả |
| --- | --- |
| `list_recipients(event_id: int, email_type: EmailType) -> list[EmailRecipient]` | Người nhận đủ điều kiện tại thời điểm đọc, sắp theo tên rồi mã hồ sơ. |
| `build_email(event_id: int, email_type: EmailType) -> EmailContent` | Bản nháp tiếng Việt để chỉnh trước khi gửi. Có thể xem trước với mọi sự kiện tồn tại. |
| `send_email(event_id: int, attendee_id: int, email_type: EmailType, content: EmailContent) -> EmailSendResult` | Gửi cho một người, dùng địa chỉ hiện tại của hồ sơ. |
| `send_batch(event_id: int, attendee_ids: Sequence[int], email_type: EmailType, content: EmailContent) -> list[EmailSendResult]` | Gửi tuần tự, mỗi người một thư và một kết quả. Mã trùng trong danh sách chỉ xử lý ở lần xuất hiện đầu tiên. |
| `list_logs(event_id: int \| None = None, attendee_id: int \| None = None, status: EmailLogStatus \| None = None, email_type: EmailType \| None = None) -> list[EmailLog]` | Kết hợp các bộ lọc bằng AND. Kết quả mới nhất trước. |
| `get_log(email_log_id: int) -> EmailLog` | Chi tiết một dòng lịch sử gửi. |

- Cả hai loại thư chỉ gửi trước giờ bắt đầu của sự kiện `scheduled`.
  Thư mời gửi cho người chưa đăng ký hoặc đang `registered`. Nhắc lịch
  chỉ gửi cho người đang `registered`. Đăng ký ở trạng thái khác bị loại.
- Danh sách người nhận bỏ qua địa chỉ không hợp lệ và hồ sơ đã có
  `pending` hoặc `sent` cho cùng sự kiện, người tham dự và loại thư.
  Service kiểm tra lại trong transaction trước từng lần gửi.
- Cặp đã có `sent` hoặc `pending` bị chặn gửi trùng. Sau lỗi SMTP đã
  xác định và đã ghi `failed`, một yêu cầu gửi mới tạo dòng lịch sử mới.
  Service không tự động retry.
- Tiêu đề và nội dung bắt buộc. Nội dung có thể chỉnh từ bản nháp và không
  bị cắt ngắn để ghi database vì schema không có cột nội dung.

## Cấu hình SMTP

Điền các biến trong `.env` cục bộ theo cấu hình của máy chủ. Mẫu trong repo
để trống địa chỉ gửi và thông tin xác thực.

| Biến | Giá trị |
| --- | --- |
| `SMTP_HOST` | Máy chủ SMTP. |
| `SMTP_PORT` | Cổng theo máy chủ. Nếu bỏ biến, mặc định 587 với STARTTLS và 465 với TLS trực tiếp. |
| `SMTP_SECURITY` | `starttls` hoặc `ssl` cho TLS trực tiếp. Cấu hình cũ `SMTP_USE_TLS=true` chọn STARTTLS khi thiếu `SMTP_SECURITY`. |
| `EMAIL_FROM` | Một địa chỉ gửi mà máy chủ cho phép. |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | Điền cả hai khi máy chủ yêu cầu xác thực. Với relay được phép truy cập qua TLS mà không cần xác thực, để cả hai trống. |

SMTP dùng timeout 10 giây cho thao tác socket. Cả hai chế độ TLS xác minh
chứng chỉ và tên máy chủ. Mỗi lần gửi chỉ định một địa chỉ người nhận.
Địa chỉ dùng cú pháp mailbox ASCII. Tiêu đề và nội dung hỗ trợ Unicode;
tiêu đề từ chối ký tự điều khiển để tránh chèn header.

## Cách xác định kết quả gửi

`pending` được commit trước khi gọi SMTP. Kết nối và transaction MySQL
được giải phóng trước thao tác mạng. Kết quả SMTP được ghi bằng một
transaction riêng.

| Tình huống | Lịch sử |
| --- | --- |
| SMTP chấp nhận thư | `sent`, có `sent_at` theo giờ Việt Nam. Đây là xác nhận tiếp nhận từ máy chủ SMTP. |
| SMTP từ chối rõ ràng, hoặc lỗi xảy ra trước khi gửi | `failed`, có thông báo an toàn. |
| Hết hạn sau khi commit `pending`, trước khi gọi sender | Không gọi SMTP. Trả `failed`; nếu chưa xác nhận cập nhật lịch sử, dòng có thể còn `pending` và cần đối soát. |
| Mất kết nối trong lúc gửi và chưa biết máy chủ đã nhận hay chưa | Giữ `pending` để yêu cầu đối soát. |
| Kết quả SMTP đã biết nhưng không xác nhận được cập nhật MySQL | Trả kết quả SMTP kèm trạng thái cập nhật lịch sử chưa xác nhận. Dòng có thể còn `pending`. |

Kết quả `sent` hoặc `failed` phản ánh kết quả SMTP đã biết.
`history_updated=True` xác nhận trạng thái cuối đã được commit.
`unknown` nghĩa là đã gọi sender nhưng chưa biết SMTP có chấp nhận thư hay
không. `not_sent` chỉ có ở gửi nhóm, nghĩa là người nhận bị chặn trước
khi gọi sender. Có thể dùng `get_log` để kiểm tra lại khi có mã lịch sử.

Schema hiện tại chưa có cột trạng thái riêng cho kết quả chưa xác định,
cột mã thư của nhà cung cấp, nội dung thư hoặc mã nhóm gửi. MySQL và SMTP
cam kết độc lập nên không thể bảo đảm mỗi email được gửi đúng một lần.
Nếu kết quả chưa rõ, cần đối chiếu log SMTP trước khi xử lý tiếp.
Điều kiện sự kiện, đăng ký và địa chỉ được kiểm tra khi tạo `pending`.
Service kiểm tra lại mốc bắt đầu ngay trước khi tạo `pending` và sau khi
transaction đã đóng, trước khi gọi sender. Nếu hết hạn ở bước đầu thì không
tạo lịch sử. Gửi nhóm trả `not_sent` cho người bị chặn ở bước này. Khi việc
gửi đã bắt đầu trước thời hạn, SMTP vẫn có thể tiếp nhận thư sau mốc bắt
đầu. Ứng dụng không thể thu hồi thư hoặc bảo đảm giao thư trước mốc đó.
Nếu dữ liệu thay đổi sau commit đó, thư đang gửi dùng địa chỉ đã ghi và
không thể thu hồi từ MySQL.

## Exception và gọi từ Tkinter

| Exception | Trường hợp |
| --- | --- |
| `EmailValidationError` | Sai mã, loại thư, bộ lọc, tiêu đề, nội dung hoặc địa chỉ người nhận. |
| `EmailEligibilityError` | Sự kiện ngoài khoảng gửi hoặc trạng thái đăng ký không hợp lệ. |
| `EmailDuplicateError` | Cùng sự kiện, người tham dự và loại thư đã gửi hoặc đang chờ đối soát. |
| `EmailNotFoundError` | Không tìm thấy dòng lịch sử. |
| `EventNotFoundError`, `AttendeeNotFoundError` | Không còn sự kiện hoặc hồ sơ. Import từ module của mô hình tương ứng. |
| `ConfigurationError` | Thiếu hoặc sai cấu hình SMTP. Import từ `event_manager.config`. |
| `DatabaseError` | Lỗi MySQL. Import từ `event_manager.database`. |

Gửi một người có thể ném lỗi trước khi gọi SMTP. Gửi nhóm trả `not_sent`
cho lỗi trước gửi của từng người và tiếp tục các hồ sơ khác. Đầu vào chung
hoặc cấu hình SMTP sai sẽ dừng cả yêu cầu trước khi tạo log.

```python
from event_manager.email_log import EmailContent
from event_manager.email_service import EmailService
from event_manager.ui.worker import run_async

service = EmailService(database)
content = EmailContent(subject=subject_text, body=body_text)
recipient_ids = tuple(selected_attendee_ids)
run_async(
    parent,
    lambda: service.send_batch(event_id, recipient_ids, "reminder", content),
    on_results,
    on_error,
)
```

Đọc widget trên main thread trước khi gọi worker. Khóa nút Gửi trong khi
chờ, xử lý từng kết quả ở callback và tải lại lịch sử. Khi
`history_updated=False` với `sent`, hiển thị cả thông tin SMTP đã tiếp nhận
và trạng thái lịch sử chưa xác nhận. `pending` không có thao tác gửi lại.

## Kiểm thử

`python run_all_tests.py` chạy suite đầy đủ. Unit test thay các lớp SMTP
bằng mock. Integration test dùng `event_management_test` với sender giả.
Không cần máy chủ SMTP thật để chạy kiểm thử.
