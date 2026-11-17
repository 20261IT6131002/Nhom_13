# Bàn giao Backend Venues - Phase 1C.1

## Phạm vi

Backend quản lý địa điểm đã có model, repository, service, unit test và
integration test trên MySQL thực tế.
Không có thay đổi giao diện Tkinter, schema SQL hoặc dependency.

## Khởi tạo

```python
from event_manager.config import load_database_config
from event_manager.database import DatabaseClient
from event_manager.venue_service import VenueService

service = VenueService(DatabaseClient(load_database_config()))
```

Khởi tạo service chưa truy vấn MySQL. Lỗi cấu hình có thể phát sinh khi gọi
`load_database_config()` và cần được xử lý ở bước khởi tạo ứng dụng.

## Dữ liệu đầu vào và đầu ra

Import model và lỗi nghiệp vụ từ `event_manager.venue`.

`VenueInput` là dataclass bất biến với các trường:

| Trường | Kiểu | Quy tắc |
| --- | --- | --- |
| `name` | `str` | Bắt buộc, tối đa 150 ký tự sau khi strip |
| `address` | `str` | Bắt buộc, tối đa 255 ký tự sau khi strip |
| `capacity` | `int` | Từ 1 đến 4.294.967.295; không nhận bool, float hoặc chuỗi |
| `contact_phone` | `str \| None` | Mặc định None, tối đa 20 ký tự |
| `description` | `str \| None` | Mặc định None, tối đa 500 ký tự |

Các trường chuỗi được strip; chuỗi trống của trường tùy chọn chuyển thành None.
Không tự đổi chữ hoa/thường, bỏ dấu tiếng Việt hoặc áp đặt định dạng điện thoại.
Không đưa `is_active` vào VenueInput: thêm mới dùng mặc định TRUE của database;
thay đổi trạng thái qua `set_active()`.

`Venue` là dataclass bất biến, có tất cả các trường sau:

- `venue_id: int`
- `name: str`, `address: str`, `capacity: int`
- `contact_phone: str | None`, `description: str | None`
- `is_active: bool`
- `created_at: datetime`, `updated_at: datetime`

Thời điểm do database tạo/cập nhật. Dự án hiểu DATETIME theo giờ Việt Nam;
không tự chuyển UTC trong giao diện. Model không giữ connection hoặc cursor.

## Interface VenueService

| Phương thức | Trả về | Hành vi |
| --- | --- | --- |
| `list_venues(search: str = "", is_active: bool \| None = None)` | `list[Venue]` | Tìm chuỗi con trong tên/địa chỉ; lọc trạng thái |
| `get_venue(venue_id: int)` | `Venue` | Đọc chi tiết, kể cả địa điểm ngừng hoạt động |
| `get_for_new_event(venue_id: int)` | `Venue` | Đọc và từ chối địa điểm ngừng hoạt động |
| `create_venue(data: VenueInput)` | `Venue` | Thêm mới và trả bản ghi đã lưu |
| `update_venue(venue_id: int, data: VenueInput)` | `Venue` | Thay toàn bộ trường nhập, giữ nguyên ID và trạng thái |
| `set_active(venue_id: int, is_active: bool)` | `Venue` | False: ngừng sử dụng; True: kích hoạt lại |
| `delete_venue(venue_id: int)` | `None` | Xóa nếu không có sự kiện tham chiếu |

`venue_id` phải là int từ 1 đến 4.294.967.295, không nhận bool hoặc chuỗi.
`set_active` chỉ nhận bool; gọi lại trạng thái hiện tại vẫn hợp lệ.

`list_venues()` mặc định lấy tất cả trạng thái. True chỉ lấy đang hoạt động,
False chỉ lấy ngừng hoạt động. Không có kết quả thì trả `[]`. Từ khóa được
strip; `%`, `_`, `!` được hiểu là ký tự tìm kiếm thông thường, không phải mẫu
wildcard do người dùng cung cấp. Kết quả sắp xếp theo tên, sau đó ID. So sánh
chuỗi theo collation hiện tại của MySQL; chưa có phân trang.

Các hàm thêm/sửa/trạng thái chỉ trả kết quả sau khi commit thành công.
Nếu cập nhật cùng giá trị hiện có, vẫn được coi là thao tác hợp lệ.

## Lỗi nghiệp vụ và lỗi hạ tầng

Tất cả lỗi nghiệp vụ kế thừa `VenueError`:

| Lỗi | Tình huống |
| --- | --- |
| `VenueValidationError` | Sai kiểu, rỗng, vượt độ dài/giới hạn, ID hoặc bộ lọc sai |
| `VenueNotFoundError` | ID không tồn tại hoặc đã bị xóa |
| `VenueDuplicateError` | Trùng cặp tên và địa chỉ theo unique constraint của MySQL |
| `VenueInUseError` | Xóa địa điểm có sự kiện tham chiếu, kể cả lịch sử |
| `VenueCapacityError` | Giảm sức chứa dưới yêu cầu của sự kiện draft/scheduled |
| `VenueInactiveError` | Chọn địa điểm ngừng hoạt động qua get_for_new_event |

Lỗi driver, xác thực, mất kết nối và lỗi thao tác khác kế thừa `DatabaseError`
trong `event_manager.database`. Frontend bắt riêng `VenueError` và
`DatabaseError`, hiển thị `str(error)`; không hiển thị traceback hoặc cấu hình.
`ConfigurationError` thuộc `event_manager.config` và xử lý lúc khởi tạo.

Nếu mất kết nối trong lúc commit, kết quả ghi có thể chưa xác định từ phía
client. Không tự động retry thao tác ghi; tải lại dữ liệu trước khi thử lại.

## Luồng xử lý và transaction

1. Service kiểm tra/chuẩn hóa đầu vào trước khi kết nối.
2. Thao tác đọc mở connection riêng; thao tác ghi mở transaction riêng.
3. Repository chạy SQL có tham số trên connection do service truyền vào.
4. Service xét quy tắc nghiệp vụ và yêu cầu repository ghi dữ liệu.
5. Thành công thì commit; lỗi thì rollback; đóng cursor/connection.

Repository không tự commit, rollback hoặc đóng connection của service.
Lỗi rollback từ connector không che lỗi ban đầu; connection vẫn được đóng.

Sửa/xóa/trạng thái khóa bản ghi địa điểm trước. Khi giảm sức chứa, tiếp tục
khóa sự kiện draft/scheduled theo ID tăng dần, rồi đọc khóa các đăng ký có
trạng thái khác cancelled. Giá trị mới phải lớn hơn hoặc bằng cả capacity_limit
(nếu có) và số đăng ký chưa hủy của từng sự kiện. Không cộng số đăng ký của
nhiều sự kiện thành một giới hạn chung. Completed/cancelled không cản giảm
sức chứa, nhưng mọi sự kiện tham chiếu đều ngăn xóa vật lý.

Các truy vấn có khóa dùng FOR UPDATE để đọc dữ liệu hiện tại trong transaction.
Chưa có test MySQL nhiều connection để xác minh tranh chấp khóa/deadlock.
Không tự động retry khi lỗi khóa; service báo DatabaseError.

## Quy tắc tích hợp sự kiện sau này

`get_for_new_event()` chỉ là kiểm tra lựa chọn tại thời điểm gọi, không giữ
khóa qua thao tác người dùng. Khi triển khai lưu sự kiện, service sự kiện phải
khóa và kiểm tra lại `is_active` trên cùng connection/transaction ghi sự kiện.
Không được coi kết quả đọc trước đó là bảo đảm trạng thái vẫn còn hiệu lực.

Các nghiệp vụ thay đổi địa điểm/sự kiện/đăng ký cần thống nhất thứ tự khóa:
địa điểm trước, sự kiện sau, rồi đăng ký; khi có nhiều ID thì khóa tăng dần.
Kiểm tra sức chứa phải đọc sau khi đã lấy khóa cần thiết. Quy tắc này cần được
áp dụng khi các service tiếp theo được xây dựng.

Ngừng địa điểm chỉ cập nhật venues.is_active; không đổi lịch, hủy hoặc chỉnh
sửa bất kỳ sự kiện hiện hữu nào.

## Hướng dẫn cho Antigravity

- Chỉ gọi service, không đặt SQL hoặc đọc `.env` trong callback widget.
- Đọc dữ liệu Entry trên main thread, chuyển sức chứa sang int có xử lý lỗi,
  tạo VenueInput rồi chuyển tác vụ sang worker.
- Gọi service trên worker; mỗi lời gọi mở connection riêng. Không chia sẻ
  connection/cursor giữa các thread.
- Worker đưa kết quả/lỗi vào queue. Main thread dùng vòng kiểm tra `after()`
  để nhận kết quả và cập nhật widget; worker không gọi Tkinter, kể cả after.
- Khóa nút đang xử lý để tránh gửi trùng; hiển thị trạng thái đang tải/lỗi/rỗng.
- Xóa yêu cầu xác nhận ở giao diện trước khi gọi delete_venue.
- Xử lý trường hợp trang đã đóng hoặc bị thay thế trước khi nhận kết quả.

Phase 1C.1 chưa triển khai các widget hoặc worker này.

## Kiểm thử đã chạy và giới hạn

Kết quả do người dùng xác nhận ngày 17/11/2026:

- 95/95 unit test đạt: 76 test backend và 19 test bổ sung cho bộ kiểm tra
  an toàn và runner integration. Phạm vi gồm validation, model, SQL tham số,
  CRUD, nghiệp vụ, đóng tài nguyên, commit/rollback và các test Phase 1B.3.
- 16/16 integration test trên MySQL thực tế đạt trong 2.433 giây; mã thoát `0`.
- Bộ integration kiểm tra CRUD và đọc bản ghi qua connection riêng, tìm kiếm,
  lọc, ngừng/kích hoạt, unique/FK/CHECK, giảm sức chứa, commit/rollback và
  dọn fixture trên `event_management_test` bằng tài khoản `event_test`.
- Không chạy test ghi/xóa trên database chính `event_management`.
- Chưa kiểm thử tranh chấp khóa/deadlock giữa các transaction đồng thời;
  việc đọc qua connection khác không thay thế kiểm thử đồng thời.

## Database kiểm thử riêng và integration test

Người dùng đã xác nhận chạy thành công 16 integration test trên MySQL thực tế.
Bộ mã và [hướng dẫn MySQL CLI](mysql-integration.md) sử dụng cấu hình sau để
chuẩn bị hoặc chạy lại trên môi trường kiểm thử riêng:

1. Người quản trị tạo database `event_management_test` riêng trên server thử
   nghiệm hoặc cùng server, giữ nguyên cấu trúc 9 bảng từ schema hiện tại.
   Không chạy nguyên script hiện có vào database chính vì script chỉ định
   `event_management`; dùng bản sao dành cho test đổi duy nhất tên database.
2. Dùng `event_test@localhost`, chỉ cấp SELECT/INSERT/UPDATE/DELETE trên từng
   bảng test. Tài khoản ứng dụng không cần quyền tạo schema.
3. Test chỉ nhận cấu hình test riêng, kiểm tra DATABASE() đúng tên test và
   từ chối chạy ghi nếu trỏ tới database chính. Không sửa `.env` chính.
4. Chạy vòng CRUD, unique/FK, giảm sức chứa và commit/rollback qua connection
   riêng; chưa bao gồm tranh chấp khóa giữa các transaction chạy đồng thời.
   Tạo dữ liệu fixture của test và dọn theo ID sau khi chạy.

Kết quả integration được ghi nhận từ lần chạy do người dùng xác nhận; lần
cập nhật tài liệu bàn giao này không chạy lại test ghi hoặc thay đổi MySQL.
