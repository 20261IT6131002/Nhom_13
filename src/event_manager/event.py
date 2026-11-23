"""Dữ liệu và lỗi nghiệp vụ quản lý sự kiện."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal


EventStatus = Literal["draft", "scheduled", "completed", "cancelled"]
EVENT_STATUSES = ("draft", "scheduled", "completed", "cancelled")


@dataclass(frozen=True, slots=True)
class EventInput:
    venue_id: int
    title: str
    start_at: datetime
    end_at: datetime
    description: str | None = None
    capacity_limit: int | None = None
    budget: Decimal = Decimal("0.00")


@dataclass(frozen=True, slots=True)
class Event:
    event_id: int
    venue_id: int
    title: str
    description: str | None
    start_at: datetime
    end_at: datetime
    capacity_limit: int | None
    budget: Decimal
    status: EventStatus
    created_at: datetime
    updated_at: datetime


class EventError(ValueError):
    """Lỗi nghiệp vụ có thể hiển thị cho người dùng."""


class EventValidationError(EventError):
    """Dữ liệu sự kiện không hợp lệ."""


class EventNotFoundError(EventError):
    """Sự kiện không tồn tại."""


class EventCapacityError(EventError):
    """Giới hạn không phù hợp với địa điểm hoặc số đăng ký."""


class EventScheduleConflictError(EventError):
    """Khung giờ bị trùng với sự kiện đã lên lịch."""


class EventStatusError(EventError):
    """Trạng thái sự kiện không cho phép thao tác yêu cầu."""


class EventInUseError(EventError):
    """Có dữ liệu tham chiếu đến sự kiện."""


class EventChangedError(EventError):
    """Sự kiện đã đổi địa điểm trong lúc thao tác."""
