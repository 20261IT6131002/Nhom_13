"""Dữ liệu và lỗi nghiệp vụ đăng ký tham dự."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


RegistrationStatus = Literal["registered", "cancelled", "attended", "absent"]
REGISTRATION_STATUSES = ("registered", "cancelled", "attended", "absent")


@dataclass(frozen=True, slots=True)
class Registration:
    registration_id: int
    event_id: int
    attendee_id: int
    status: RegistrationStatus
    registered_at: datetime
    check_in_at: datetime | None
    notes: str | None
    updated_at: datetime


class RegistrationError(ValueError):
    """Lỗi nghiệp vụ có thể hiển thị cho người dùng."""


class RegistrationValidationError(RegistrationError):
    """Tham số đăng ký không hợp lệ."""


class RegistrationNotFoundError(RegistrationError):
    """Không tìm thấy đăng ký."""


class RegistrationDuplicateError(RegistrationError):
    """Cặp sự kiện và người tham dự đã có đăng ký."""


class RegistrationCapacityError(RegistrationError):
    """Sự kiện đã hết chỗ."""


class RegistrationStatusError(RegistrationError):
    """Trạng thái đăng ký không cho phép thao tác."""


class RegistrationWindowError(RegistrationError):
    """Sự kiện chưa mở hoặc đã đóng thao tác yêu cầu."""
