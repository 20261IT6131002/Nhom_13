# Nhom_13
Ứng dụng Quản lý Sự kiện với Tkinter và MySQL

## Giai đoạn 1A - Khởi tạo nền tảng

Phiên bản hiện tại cung cấp bộ khung ứng dụng desktop bằng Tkinter/ttk và thanh
điều hướng đến các phân hệ chính. Các chức năng nghiệp vụ, cơ sở dữ liệu và gửi
email chưa được triển khai trong giai đoạn này.

## Yêu cầu môi trường

- Windows 10/11.
- Python 3.11 trở lên. Bản cài Python trên Windows cần bao gồm Tkinter.

## Chuẩn bị môi trường

Mở PowerShell tại thư mục dự án và chạy:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Giai đoạn 1A chưa sử dụng thư viện bên thứ ba, nhưng lệnh cài đặt trên được giữ
để quy trình khởi tạo môi trường không thay đổi ở các giai đoạn sau.

## Chạy ứng dụng

Cách nhanh nhất trên Windows:

```powershell
.\run.bat
```

Hoặc, sau khi đã kích hoạt môi trường ảo:

```powershell
python main.py
```

Cửa sổ chính sẽ hiển thị các mục Tổng quan, Sự kiện, Người tham dự, Chi phí,
Tài trợ, Email và Thống kê/Báo cáo. Những chức năng chưa được triển khai đều
được ghi rõ là **Chức năng đang phát triển**.

## Phạm vi chưa triển khai

- Chưa kết nối hoặc tạo cơ sở dữ liệu MySQL.
- Chưa có chức năng CRUD.
- Chưa gửi email thật.
- Chưa có dữ liệu mẫu hoặc số liệu thống kê giả lập.
