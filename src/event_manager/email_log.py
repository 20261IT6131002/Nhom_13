"""Dữ liệu và lỗi nghiệp vụ gửi email sự kiện."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


EmailType = Literal["invitation", "reminder"]
EmailLogStatus = Literal["pending", "sent", "failed"]
EmailSendStatus = Literal["sent", "failed", "unknown", "not_sent"]


@dataclass(frozen=True, slots=True)
class EmailContent:
    subject: str
    body: str


@dataclass(frozen=True, slots=True)
class EmailRecipient:
    attendee_id: int
    full_name: str
    email: str


@dataclass(frozen=True, slots=True)
class EmailLog:
    email_log_id: int
    event_id: int
    attendee_id: int
    email_type: EmailType
    recipient_email: str
    subject: str
    status: EmailLogStatus
    error_message: str | None
    sent_at: datetime | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class EmailSendResult:
    attendee_id: int
    email_log_id: int | None
    status: EmailSendStatus
    history_updated: bool
    message: str | None = None


class EmailError(ValueError):
    """Lỗi nghiệp vụ có thể hiển thị cho người dùng."""


class EmailValidationError(EmailError):
    """Dữ liệu nhập chưa hợp lệ."""


class EmailNotFoundError(EmailError):
    """Không tìm thấy bản ghi lịch sử email."""


class EmailEligibilityError(EmailError):
    """Sự kiện hoặc người nhận chưa đủ điều kiện gửi."""


class EmailDuplicateError(EmailError):
    """Lịch sử gửi hiện tại chặn một lần gửi mới."""
