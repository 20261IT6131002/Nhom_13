# Hướng dẫn làm việc trong repository Nhom_13

File này áp dụng cho toàn bộ repository.

## Phạm vi dự án

- Ứng dụng desktop quản lý sự kiện bằng Python, Tkinter/ttk và MySQL.
- Mã nguồn ứng dụng đặt trong `src/event_manager`.
- Chỉ tạo module khi có chức năng thực tế cần sử dụng; không tạo hàng loạt file
  hoặc lớp rỗng để giữ chỗ.

## Nguyên tắc kiến trúc

- View Tkinter chỉ hiển thị dữ liệu và chuyển thao tác của người dùng cho lớp
  điều phối/nghiệp vụ khi các lớp đó được bổ sung.
- Không đặt câu lệnh SQL hoặc thông tin SMTP trong callback của widget.
- Khi có database, truy vấn phải nằm trong repository và nghiệp vụ nằm trong
  service. Kết nối/transaction phải được đóng hoặc rollback an toàn.
- Tác vụ database hoặc email có thể kéo dài không được chặn Tkinter main loop.
  Chỉ main thread được cập nhật widget; dùng `after()` để nhận kết quả từ worker.
- Không dùng dữ liệu giả để tạo cảm giác một chức năng đã hoàn thành. Màn hình
  chưa có nghiệp vụ phải ghi rõ `Chức năng đang phát triển`.

## Quy ước mã nguồn

- Dùng UTF-8, tên định danh Python bằng tiếng Anh và nội dung giao diện bằng
  tiếng Việt rõ ràng.
- Ưu tiên type hints, hàm ngắn, tên mô tả đúng trách nhiệm.
- Không nhúng mật khẩu, token hoặc dữ liệu người tham dự thật trong source.
- Cấu hình cục bộ đặt trong `.env`; chỉ cập nhật `.env.example` bằng giá trị mẫu.
- Không sửa README ban đầu theo cách làm mất tên nhóm hoặc tên đề tài.

## Kiểm tra trước khi bàn giao

- Kiểm tra cú pháp/import bằng đúng phiên bản Python được ghi trong README.
- Chạy test của module bị ảnh hưởng khi test đã tồn tại.
- Chạy `git diff --check` và xem `git status --short`.
- Báo rõ kiểm tra nào chưa chạy được và lý do.
- Không commit hoặc push nếu người dùng chưa yêu cầu rõ ràng.
