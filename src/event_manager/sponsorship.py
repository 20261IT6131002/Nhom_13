"""Dữ liệu và lỗi nghiệp vụ quản lý tài trợ."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal


SponsorshipStatus = Literal["pledged", "received", "cancelled"]
SPONSORSHIP_STATUSES = ("pledged", "received", "cancelled")


@dataclass(frozen=True, slots=True)
class SponsorInput:
    name: str
    contact_person: str | None = None
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    notes: str | None = None
    is_active: bool = True


@dataclass(frozen=True, slots=True)
class Sponsor:
    sponsor_id: int
    name: str
    contact_person: str | None
    email: str | None
    phone: str | None
    address: str | None
    notes: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class SponsorshipInput:
    event_id: int
    sponsor_id: int
    amount: Decimal
    status: SponsorshipStatus = "pledged"
    benefits: str | None = None
    received_at: datetime | None = None
    notes: str | None = None


@dataclass(frozen=True, slots=True)
class Sponsorship:
    sponsorship_id: int
    event_id: int
    sponsor_id: int
    amount: Decimal
    status: SponsorshipStatus
    benefits: str | None
    received_at: datetime | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class SponsorshipTotals:
    committed: Decimal
    received: Decimal


class SponsorshipError(ValueError):
    """Lỗi nghiệp vụ có thể hiển thị cho người dùng."""


class SponsorshipValidationError(SponsorshipError):
    """Dữ liệu hoặc bộ lọc không hợp lệ."""


class SponsorNotFoundError(SponsorshipError):
    """Nhà tài trợ không tồn tại."""


class SponsorDuplicateError(SponsorshipError):
    """Tên nhà tài trợ đã được sử dụng."""


class SponsorInUseError(SponsorshipError):
    """Nhà tài trợ đang được khoản tài trợ tham chiếu."""


class SponsorInactiveError(SponsorshipError):
    """Nhà tài trợ đã ngừng hoạt động."""


class SponsorshipNotFoundError(SponsorshipError):
    """Khoản tài trợ không tồn tại."""


class SponsorshipDuplicateError(SponsorshipError):
    """Cặp sự kiện và nhà tài trợ đã có bản ghi."""


class SponsorshipStatusError(SponsorshipError):
    """Trạng thái sự kiện hoặc khoản tài trợ từ chối thao tác."""


class SponsorshipChangedError(SponsorshipError):
    """Khoản tài trợ vừa chuyển sang sự kiện khác trong lúc xử lý."""
