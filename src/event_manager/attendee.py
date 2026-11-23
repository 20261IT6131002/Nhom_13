"""Dữ liệu và lỗi nghiệp vụ quản lý người tham dự."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class AttendeeInput:
    full_name: str
    email: str
    phone: str | None = None
    organization: str | None = None
    notes: str | None = None


@dataclass(frozen=True, slots=True)
class Attendee:
    attendee_id: int
    full_name: str
    email: str
    phone: str | None
    organization: str | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class AttendeeError(ValueError):
    """Lỗi nghiệp vụ có thể hiển thị cho người dùng."""


class AttendeeValidationError(AttendeeError):
    """Dữ liệu người tham dự không hợp lệ."""


class AttendeeNotFoundError(AttendeeError):
    """Không tìm thấy người tham dự."""


class AttendeeDuplicateError(AttendeeError):
    """Email đã được dùng trong một hồ sơ khác."""


class AttendeeInUseError(AttendeeError):
    """Người tham dự có đăng ký hoặc lịch sử email tham chiếu."""
