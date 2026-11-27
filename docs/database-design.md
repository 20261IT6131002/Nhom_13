# Thiết kế cơ sở dữ liệu

## 1. Phạm vi

Thiết kế phục vụ sáu nhóm chức năng của ứng dụng Quản lý Sự kiện: quản lý sự
kiện và địa điểm, người tham dự, chi phí, tài trợ, email và báo cáo. Schema sử
dụng MySQL 8.0.16 trở lên, InnoDB, `utf8mb4` và `DECIMAL(15,2)` cho tiền tệ.

Script `sql/001_create_schema.sql` chỉ tạo database `event_management` và chín
bảng. Script không chứa `DROP`, dữ liệu mẫu, trigger, stored procedure hoặc
logic CRUD. Các bảng không dùng `IF NOT EXISTS` để lần chạy lặp lại không che
giấu việc schema đã tồn tại hoặc khác với thiết kế mong đợi.

## 2. Vai trò của các bảng

| Bảng | Vai trò | Ràng buộc đáng chú ý |
|---|---|---|
| `venues` | Lưu địa điểm dùng lại cho nhiều sự kiện | Sức chứa dương; tên và địa chỉ không trùng |
| `events` | Lưu lịch, địa điểm, trạng thái và ngân sách dự kiến | Kết thúc sau bắt đầu; ngân sách không âm |
| `attendees` | Hồ sơ người tham dự | Email duy nhất |
| `registrations` | Liên kết sự kiện với người tham dự | Không đăng ký trùng; trạng thái check-in nhất quán |
| `expense_categories` | Phân loại các khoản chi | Tên danh mục duy nhất |
| `expenses` | Lưu chi phí thực chi của sự kiện | Số tiền dương |
| `sponsors` | Hồ sơ nhà tài trợ | Tên nhà tài trợ duy nhất |
| `sponsorships` | Liên kết tài trợ với từng sự kiện | Một bản ghi cho mỗi cặp sự kiện-nhà tài trợ |
| `email_logs` | Theo dõi kết quả gửi thư mời và nhắc nhở | Trạng thái, thời điểm gửi và lỗi phải nhất quán |

Các cột `created_at` và `updated_at` phục vụ truy vết thời điểm tạo, sửa. Các
cột `is_active` cho phép ngừng sử dụng địa điểm, danh mục hoặc nhà tài trợ mà
không xóa lịch sử.

## 3. Quan hệ

- `venues` 1-n `events`.
- `events` n-n `attendees` qua `registrations`.
- `events` 1-n `expenses`.
- `expense_categories` 1-n `expenses`.
- `events` n-n `sponsors` qua `sponsorships`.
- `events` 1-n `email_logs`.
- `attendees` 1-n `email_logs`.

Tất cả khóa ngoại dùng `ON DELETE RESTRICT`. Dữ liệu cha không thể bị xóa khi
vẫn còn dữ liệu lịch sử tham chiếu đến nó. Khóa chính không được thay đổi nên
`ON UPDATE RESTRICT` cũng được sử dụng.

## 4. Trách nhiệm của database và service

Database trực tiếp bảo đảm:

- Khóa chính, khóa ngoại và tính duy nhất.
- Thời gian kết thúc sự kiện lớn hơn thời gian bắt đầu.
- Các giá trị trạng thái thuộc tập cho phép.
- Sức chứa, chi phí và tài trợ là số dương; ngân sách không âm.
- Người tham dự không đăng ký trùng cùng một sự kiện.
- Check-in, tiền tài trợ thực nhận và kết quả gửi email nhất quán với trạng thái.

Các quy tắc cần đọc hoặc khóa nhiều bảng phải được xử lý trong service và
transaction. Không dùng callback Tkinter, trigger hoặc `CHECK` liên bảng cho
các quy tắc này.

## 5. Lập lịch sự kiện

Sự kiện `draft` chỉ là bản chuẩn bị và không chiếm lịch địa điểm. Xung đột lịch
chỉ được kiểm tra với các sự kiện có `status = 'scheduled'`.

Trước khi tạo sự kiện ở trạng thái `scheduled`, chuyển từ `draft` sang
`scheduled`, hoặc sửa thời gian/địa điểm của sự kiện đã lên lịch, service phải:

1. Bắt đầu transaction.
2. Khóa bản ghi địa điểm bằng `SELECT ... FOR UPDATE` để các thao tác lên lịch
   tại cùng địa điểm được xử lý tuần tự.
3. Kiểm tra thời gian kết thúc lớn hơn thời gian bắt đầu.
4. Tìm sự kiện `scheduled` khác tại cùng địa điểm thỏa điều kiện chồng lấn:
   `existing.start_at < new.end_at` và `existing.end_at > new.start_at`.
5. Khi chỉnh sửa, loại chính sự kiện đang sửa khỏi kết quả kiểm tra.
6. Nếu không xung đột, lưu thay đổi và commit; nếu có thì rollback.

Chỉ mục `idx_events_venue_schedule` hỗ trợ truy vấn này. Sự kiện `completed`
và `cancelled` không được xem là lịch đang hoạt động.

## 6. Giới hạn sức chứa

Giới hạn hiệu lực của sự kiện là:

```text
capacity_limit nếu events.capacity_limit có giá trị
venues.capacity nếu capacity_limit là NULL
```

`capacity_limit` không được lớn hơn sức chứa địa điểm. Đây là ràng buộc liên
bảng nên service phải kiểm tra.

### Khi đăng ký

Service phải chạy trong transaction, khóa sự kiện, đọc sức chứa hiệu lực và
đếm các đăng ký không có trạng thái `cancelled`. Chỉ tạo hoặc kích hoạt lại
đăng ký nếu số chỗ còn lại lớn hơn 0. Ràng buộc
`UNIQUE(event_id, attendee_id)` là lớp bảo vệ cuối cùng chống đăng ký trùng.

### Khi sửa sự kiện

Khi giảm `capacity_limit`, đổi địa điểm hoặc thay đổi sự kiện đã lên lịch,
service phải bảo đảm giới hạn mới:

- Không vượt quá sức chứa địa điểm mới.
- Không thấp hơn số đăng ký chưa hủy hiện có.
- Không gây xung đột lịch tại địa điểm mới nếu sự kiện là `scheduled`.

### Khi sửa địa điểm

Không cho giảm `venues.capacity` nếu giá trị mới nhỏ hơn `capacity_limit` hoặc
số đăng ký chưa hủy của bất kỳ sự kiện `draft`/`scheduled` nào tại địa điểm đó.
Sự kiện đã hoàn thành được giữ như dữ liệu lịch sử và không làm thay đổi sức
chứa hiện tại của địa điểm.

## 7. Đăng ký và tham dự thực tế

Các số liệu phải được trình bày riêng:

- Đang đăng ký và chưa check-in: `status = 'registered'`.
- Tổng lượt đăng ký hợp lệ: các bản ghi có trạng thái khác `cancelled`; số này
  vẫn bao gồm người sau đó được đánh dấu `attended` hoặc `absent`.
- Đã hủy: `status = 'cancelled'`.
- Thực sự tham dự: `status = 'attended'` và có `check_in_at`.
- Vắng mặt: `status = 'absent'`.

Không dùng số đăng ký làm số người thực sự tham dự. Khi check-in, service cập
nhật đồng thời `status = 'attended'` và `check_in_at`. Khi chuyển sang trạng
thái khác, `check_in_at` phải được đưa về `NULL`.

## 8. Ngân sách, chi phí và tài trợ

Bốn số liệu có ý nghĩa khác nhau:

- Ngân sách dự kiến: `events.budget`.
- Chi phí thực chi: tổng `expenses.amount` của sự kiện.
- Tài trợ đã cam kết: tổng `sponsorships.amount` có trạng thái `pledged` hoặc
  `received`, không tính `cancelled`.
- Tài trợ thực nhận: tổng `sponsorships.amount` có trạng thái `received`.

Một tài trợ chuyển sang `received` phải có `received_at`. Bản ghi `pledged` hoặc
`cancelled` không được có `received_at`.

Khi lập báo cáo, cần tổng hợp đăng ký, chi phí và tài trợ trong các truy vấn con
riêng rồi mới ghép với sự kiện. Join trực tiếp nhiều quan hệ 1-n trước khi `SUM`
hoặc `COUNT` có thể làm nhân bản dòng và cho kết quả sai.

## 9. Lịch sử email

Trước khi gửi, service tạo một `email_logs` ở trạng thái `pending`. Sau khi gửi:

- Thành công: cập nhật `sent`, điền `sent_at`, không có `error_message`.
- Thất bại: cập nhật `failed`, giữ `sent_at` là `NULL`, điền `error_message`.

`recipient_email` là ảnh chụp địa chỉ thực tế đã dùng. Giá trị này không thay
đổi nếu email trong hồ sơ người tham dự được sửa sau đó. Việc chống bấm gửi
trùng và retry có kiểm soát thuộc trách nhiệm của email service; thiết kế hiện
tại chưa bổ sung bảng hàng đợi hoặc khóa chống trùng phức tạp.

## 10. Thời gian và xóa dữ liệu

Trong phạm vi bài tập, các giá trị `DATETIME` được hiểu thống nhất theo giờ Việt
Nam. Service phải định dạng và kiểm tra thời gian trước khi ghi; không trộn giờ
UTC với giờ địa phương trong cùng database.

Nên xóa vật lý chỉ khi bản ghi chưa có dữ liệu liên quan. Sự kiện đã phát sinh
đăng ký, chi phí, tài trợ hoặc email nên chuyển sang `cancelled`; địa điểm, danh
mục chi phí và nhà tài trợ nên chuyển `is_active` thành `FALSE`.

## 11. Bảng tài khoản từ Phase 1L.1

`sql/002_create_accounts.sql` thêm bảng thứ mười. Chín bảng baseline giữ
nguyên. `accounts.attendee_id` là khóa ngoại duy nhất. User phải có một
attendee. Admin chưa liên kết có thể dùng tên hiển thị riêng. Trạng thái và
phiên bản xác thực dùng để thu hồi phiên của tài khoản.
Xem [backend tài khoản](accounts-backend.md) để chuẩn bị schema và cấp quyền.

## 12. Phạm vi chưa triển khai

Thiết kế chưa bổ sung vé, thanh toán online, sự kiện lặp,
nhiều đợt giải ngân tài trợ, mẫu email riêng, file đính kèm hoặc audit log tổng
quát. Báo cáo được tính từ các bảng hiện có nên không cần bảng `reports`.
