# Sơ đồ quan hệ cơ sở dữ liệu

Sơ đồ dưới đây mô tả chín bảng baseline và bảng tài khoản. Các quan hệ
nhiều-nhiều được tách qua bảng trung gian `registrations` và `sponsorships`.

```mermaid
erDiagram
    VENUES ||--o{ EVENTS : "tổ chức tại"
    EVENTS ||--o{ REGISTRATIONS : "có đăng ký"
    ATTENDEES ||--o{ REGISTRATIONS : "thực hiện"
    EVENTS ||--o{ EXPENSES : "phát sinh"
    EXPENSE_CATEGORIES ||--o{ EXPENSES : "phân loại"
    EVENTS ||--o{ SPONSORSHIPS : "nhận tài trợ"
    SPONSORS ||--o{ SPONSORSHIPS : "tài trợ"
    EVENTS ||--o{ EMAIL_LOGS : "liên quan"
    ATTENDEES ||--o{ EMAIL_LOGS : "nhận email"
    ATTENDEES o|--o| ACCOUNTS : "liên kết hồ sơ"

    ACCOUNTS {
        int account_id PK
        varchar username UK
        varchar email UK
        varchar password_hash
        varchar role
        boolean is_active
        int attendee_id FK,UK "User bắt buộc có liên kết"
        varchar display_name "Tên cho Admin chưa liên kết"
        bigint auth_version
        datetime created_at
        datetime updated_at
    }

    VENUES {
        int venue_id PK
        varchar name "UQ cùng address"
        varchar address "UQ cùng name"
        int capacity
        varchar contact_phone
        varchar description
        boolean is_active
        datetime created_at
        datetime updated_at
    }

    EVENTS {
        int event_id PK
        int venue_id FK
        varchar title
        text description
        datetime start_at
        datetime end_at
        int capacity_limit "có thể NULL"
        decimal budget "DECIMAL(15,2)"
        varchar status
        datetime created_at
        datetime updated_at
    }

    ATTENDEES {
        int attendee_id PK
        varchar full_name
        varchar email UK
        varchar phone
        varchar organization
        varchar notes
        datetime created_at
        datetime updated_at
    }

    REGISTRATIONS {
        int registration_id PK
        int event_id FK "UQ cùng attendee_id"
        int attendee_id FK "UQ cùng event_id"
        varchar status
        datetime registered_at
        datetime check_in_at "có thể NULL"
        varchar notes
        datetime updated_at
    }

    EXPENSE_CATEGORIES {
        int category_id PK
        varchar name UK
        varchar description
        boolean is_active
        datetime created_at
        datetime updated_at
    }

    EXPENSES {
        int expense_id PK
        int event_id FK
        int category_id FK
        varchar description
        decimal amount "DECIMAL(15,2)"
        date expense_date
        varchar payee
        varchar notes
        datetime created_at
        datetime updated_at
    }

    SPONSORS {
        int sponsor_id PK
        varchar name UK
        varchar contact_person
        varchar email
        varchar phone
        varchar address
        varchar notes
        boolean is_active
        datetime created_at
        datetime updated_at
    }

    SPONSORSHIPS {
        int sponsorship_id PK
        int event_id FK "UQ cùng sponsor_id"
        int sponsor_id FK "UQ cùng event_id"
        decimal amount "DECIMAL(15,2)"
        varchar status
        varchar benefits
        datetime received_at "có thể NULL"
        varchar notes
        datetime created_at
        datetime updated_at
    }

    EMAIL_LOGS {
        int email_log_id PK
        int event_id FK
        int attendee_id FK
        varchar email_type
        varchar recipient_email
        varchar subject
        varchar status
        varchar error_message
        datetime sent_at "có thể NULL"
        datetime created_at
        datetime updated_at
    }
```

## Bội số quan hệ

- Một địa điểm có thể tổ chức không hoặc nhiều sự kiện; mỗi sự kiện thuộc đúng
  một địa điểm.
- Sự kiện và người tham dự có quan hệ nhiều-nhiều thông qua `registrations`.
- Một sự kiện có nhiều chi phí; mỗi chi phí thuộc một danh mục.
- Sự kiện và nhà tài trợ có quan hệ nhiều-nhiều thông qua `sponsorships`.
- Mỗi email log thuộc đúng một sự kiện và một người tham dự.

- Một attendee có tối đa một tài khoản. User phải có một attendee.
  Admin có thể chưa liên kết.
