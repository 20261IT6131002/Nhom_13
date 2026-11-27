"""Dữ liệu tài khoản an toàn để trao đổi với giao diện."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal


AccountRole = Literal["admin", "user"]


@dataclass(frozen=True, slots=True)
class Account:
    account_id: int
    username: str
    email: str
    role: AccountRole
    is_active: bool
    attendee_id: int | None
    full_name: str
    phone: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class LoginSession:
    token: str = field(repr=False)
    user_id: int
    role: AccountRole


class AccountError(ValueError):
    """Lỗi nghiệp vụ có thông báo an toàn cho giao diện."""


class AccountValidationError(AccountError):
    """Dữ liệu đầu vào chưa hợp lệ."""


class AccountConflictError(AccountError):
    """Tài khoản trùng hoặc xung đột với hồ sơ đã có."""


class AuthenticationError(AccountError):
    """Không thể xác thực thông tin đăng nhập hoặc mật khẩu."""


class SessionExpiredError(AccountError):
    """Phiên đã hết hạn, bị thu hồi hoặc không tồn tại."""


class PermissionDeniedError(AccountError):
    """Tài khoản không có quyền thực hiện thao tác."""


class AccountStateError(PermissionDeniedError):
    """Thao tác khóa vi phạm quy tắc bảo vệ tài khoản Admin."""


class AccountNotFoundError(AccountError):
    """Không tìm thấy tài khoản."""
