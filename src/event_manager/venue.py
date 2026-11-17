"""Dữ liệu và lỗi nghiệp vụ quản lý địa điểm."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class VenueInput:
    name: str
    address: str
    capacity: int
    contact_phone: str | None = None
    description: str | None = None


@dataclass(frozen=True, slots=True)
class Venue:
    venue_id: int
    name: str
    address: str
    capacity: int
    contact_phone: str | None
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class VenueError(ValueError):
    """Lỗi nghiệp vụ có thể hiển thị cho người dùng."""


class VenueValidationError(VenueError):
    """Dữ liệu đầu vào không hợp lệ."""


class VenueNotFoundError(VenueError):
    """Địa điểm không còn tồn tại."""


class VenueDuplicateError(VenueError):
    """Tên và địa chỉ trùng với địa điểm đã có."""


class VenueInUseError(VenueError):
    """Địa điểm có sự kiện tham chiếu nên không thể xóa."""


class VenueCapacityError(VenueError):
    """Sức chứa mới không đáp ứng các sự kiện đang hoạt động."""


class VenueInactiveError(VenueError):
    """Địa điểm ngừng hoạt động không dùng cho sự kiện mới."""
