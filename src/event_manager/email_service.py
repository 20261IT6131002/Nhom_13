"""Lập nội dung, gửi email sự kiện và lưu kết quả."""

from collections.abc import Callable, Sequence
from datetime import datetime

from event_manager.attendee import AttendeeNotFoundError
from event_manager.attendee_repository import AttendeeRepository
from event_manager.database import DatabaseClient, DatabaseError
from event_manager.email_log import (
    EmailContent,
    EmailDuplicateError,
    EmailEligibilityError,
    EmailError,
    EmailLog,
    EmailLogStatus,
    EmailNotFoundError,
    EmailRecipient,
    EmailSendResult,
    EmailType,
    EmailValidationError,
)
from event_manager.email_log_repository import EmailLogRepository
from event_manager.event import Event, EventNotFoundError
from event_manager.event_repository import EventRepository
from event_manager.registration_repository import RegistrationRepository
from event_manager.registration_service import VIETNAM_TIME
from event_manager.smtp_sender import (
    EmailSender, SMTPResult, SMTPSender, is_mailbox, load_smtp_config,
)
from event_manager.venue_service import MAX_UNSIGNED_INT


EMAIL_TYPES = ("invitation", "reminder")
HISTORY_STATUSES = ("pending", "sent", "failed")


def _now_vietnam() -> datetime:
    return datetime.now(VIETNAM_TIME).replace(tzinfo=None, microsecond=0)


def _validate_id(value: int, label: str) -> None:
    if type(value) is not int or not 1 <= value <= MAX_UNSIGNED_INT:
        raise EmailValidationError(f"{label} phải là số nguyên dương hợp lệ.")


def _validate_type(email_type: EmailType) -> None:
    if email_type not in EMAIL_TYPES:
        raise EmailValidationError("Loại email không hợp lệ.")


def _validate_content(content: EmailContent) -> EmailContent:
    if not isinstance(content, EmailContent):
        raise EmailValidationError("Dữ liệu phải là EmailContent.")
    subject, body = content.subject, content.body
    if not isinstance(subject, str) or not subject.strip():
        raise EmailValidationError("Tiêu đề email không được để trống.")
    if any(ord(char) < 32 or ord(char) == 127 for char in subject):
        raise EmailValidationError("Tiêu đề chứa ký tự điều khiển.")
    subject = subject.strip()
    if len(subject) > 255:
        raise EmailValidationError("Tiêu đề email tối đa 255 ký tự.")
    if not isinstance(body, str) or not body.strip():
        raise EmailValidationError("Nội dung email không được để trống.")
    try:
        subject.encode("utf-8")
        body.encode("utf-8")
    except UnicodeEncodeError:
        raise EmailValidationError(
            "Email chứa văn bản không hợp lệ."
        ) from None
    return EmailContent(subject, body)


def _require_event(event: Event | None) -> Event:
    if event is None:
        raise EventNotFoundError("Sự kiện không tồn tại hoặc đã bị xóa.")
    return event


SEND_WINDOW_MESSAGE = "Chỉ được gửi trước giờ bắt đầu của sự kiện đã lên lịch."


def _require_send_window(event: Event, now: datetime) -> None:
    if event.status != "scheduled" or now >= event.start_at:
        raise EmailEligibilityError(SEND_WINDOW_MESSAGE)


class EmailService:
    def __init__(
        self, database: DatabaseClient, sender: EmailSender | None = None,
        *, clock: Callable[[], datetime] = _now_vietnam,
    ) -> None:
        self._database = database
        self._sender = sender
        self._clock = clock

    def list_recipients(
        self, event_id: int, email_type: EmailType,
    ) -> list[EmailRecipient]:
        _validate_id(event_id, "Mã sự kiện")
        _validate_type(email_type)
        with self._database.connection() as connection:
            event = _require_event(EventRepository(connection).get(event_id))
            _require_send_window(event, self._clock())
            logs = EmailLogRepository(connection)
            return [
                recipient
                for recipient in logs.list_recipients(event_id, email_type)
                if is_mailbox(recipient.email)
            ]

    def build_email(
        self, event_id: int, email_type: EmailType,
    ) -> EmailContent:
        _validate_id(event_id, "Mã sự kiện")
        _validate_type(email_type)
        with self._database.connection() as connection:
            event = _require_event(EventRepository(connection).get(event_id))
        label = "Thư mời" if email_type == "invitation" else "Nhắc lịch"
        title = " ".join(event.title.split())
        subject = f"{label} - {title}"
        body = (
            f"Xin chào,\n\n{label} tham dự sự kiện {title}.\n"
            f"Bắt đầu lúc {event.start_at:%H:%M %d/%m/%Y}.\n"
            f"Kết thúc lúc {event.end_at:%H:%M %d/%m/%Y} (giờ Việt Nam).\n\n"
            "Trân trọng,\nBan tổ chức"
        )
        return _validate_content(EmailContent(subject, body))

    def list_logs(
        self, event_id: int | None = None, attendee_id: int | None = None,
        status: EmailLogStatus | None = None,
        email_type: EmailType | None = None,
    ) -> list[EmailLog]:
        if event_id is not None:
            _validate_id(event_id, "Mã sự kiện")
        if attendee_id is not None:
            _validate_id(attendee_id, "Mã người tham dự")
        if status is not None and status not in HISTORY_STATUSES:
            raise EmailValidationError("Trạng thái gửi không hợp lệ.")
        if email_type is not None:
            _validate_type(email_type)
        with self._database.connection() as connection:
            logs = EmailLogRepository(connection)
            return logs.list_logs(event_id, attendee_id, status, email_type)

    def get_log(self, email_log_id: int) -> EmailLog:
        _validate_id(email_log_id, "Mã lịch sử email")
        with self._database.connection() as connection:
            log = EmailLogRepository(connection).get(email_log_id)
        if log is None:
            raise EmailNotFoundError("Không tìm thấy bản ghi lịch sử email.")
        return log

    def send_email(
        self, event_id: int, attendee_id: int, email_type: EmailType,
        content: EmailContent,
    ) -> EmailSendResult:
        _validate_id(event_id, "Mã sự kiện")
        _validate_id(attendee_id, "Mã người tham dự")
        _validate_type(email_type)
        content = _validate_content(content)
        sender = self._sender_for_request()
        return self._send_one(
            sender, event_id, attendee_id, email_type, content,
        )

    def send_batch(
        self, event_id: int, attendee_ids: Sequence[int],
        email_type: EmailType, content: EmailContent,
    ) -> list[EmailSendResult]:
        _validate_id(event_id, "Mã sự kiện")
        _validate_type(email_type)
        content = _validate_content(content)
        if not attendee_ids:
            raise EmailValidationError("Cần chọn ít nhất một người nhận.")
        for attendee_id in attendee_ids:
            _validate_id(attendee_id, "Mã người tham dự")
        sender = self._sender_for_request()
        results = []
        for attendee_id in dict.fromkeys(attendee_ids):
            try:
                result = self._send_one(
                    sender, event_id, attendee_id, email_type, content,
                )
            except (
                EmailError, AttendeeNotFoundError, EventNotFoundError,
            ) as error:
                result = EmailSendResult(
                    attendee_id, None, "not_sent", False, str(error),
                )
            except DatabaseError:
                result = EmailSendResult(
                    attendee_id, None, "not_sent", False,
                    "Chưa tạo được lịch sử gửi. Vui lòng kiểm tra lịch sử.",
                )
            results.append(result)
        return results

    def _sender_for_request(self) -> EmailSender:
        if self._sender is not None:
            return self._sender
        return SMTPSender(load_smtp_config())

    def _send_one(
        self, sender: EmailSender, event_id: int, attendee_id: int,
        email_type: EmailType, content: EmailContent,
    ) -> EmailSendResult:
        # Khóa sự kiện để hai lần gửi cùng cặp không cùng tạo dòng pending.
        with self._database.transaction() as connection:
            events = EventRepository(connection)
            event = _require_event(events.get(event_id, for_update=True))
            _require_send_window(event, self._clock())
            attendees = AttendeeRepository(connection)
            attendee = attendees.get(attendee_id, for_update=True)
            if attendee is None:
                raise AttendeeNotFoundError("Người tham dự không tồn tại.")
            registrations = RegistrationRepository(connection)
            registration = registrations.get_for_attendee(
                event_id, attendee_id,
            )
            if registration is None:
                if email_type == "reminder":
                    raise EmailEligibilityError(
                        "Chỉ nhắc lịch người đang có đăng ký hợp lệ."
                    )
            elif registration.status != "registered":
                raise EmailEligibilityError(
                    "Trạng thái đăng ký hiện tại không cho phép gửi email."
                )
            if not is_mailbox(attendee.email):
                raise EmailValidationError("Địa chỉ người nhận không hợp lệ.")
            logs = EmailLogRepository(connection)
            if logs.has_blocking_log(event_id, attendee_id, email_type):
                raise EmailDuplicateError(
                    "Đã gửi hoặc đang chờ đối soát email cùng loại "
                    "cho người này trong sự kiện."
                )
            _require_send_window(event, self._clock())
            log_id = logs.create_pending(
                event_id, attendee_id, email_type, attendee.email,
                content.subject,
            )
        if self._clock() >= event.start_at:
            return self._finish_delivery(
                attendee_id, log_id, accepted=False,
                failure_message=SEND_WINDOW_MESSAGE,
            )
        return self._deliver(
            sender, attendee_id, log_id, attendee.email, content,
        )

    def _deliver(
        self, sender: EmailSender, attendee_id: int, log_id: int,
        recipient: str, content: EmailContent,
    ) -> EmailSendResult:
        try:
            outcome = sender.send(recipient, content)
        except Exception:
            outcome = SMTPResult.UNKNOWN
        if not isinstance(outcome, SMTPResult):
            outcome = SMTPResult.UNKNOWN
        if outcome is SMTPResult.UNKNOWN:
            return EmailSendResult(
                attendee_id, log_id, "unknown", False,
                f"{outcome.value} Không gửi lại khi chưa đối soát.",
            )

        return self._finish_delivery(
            attendee_id, log_id, accepted=outcome is SMTPResult.ACCEPTED,
            failure_message=outcome.value,
        )

    def _finish_delivery(
        self, attendee_id: int, log_id: int, *, accepted: bool,
        failure_message: str,
    ) -> EmailSendResult:
        status = "sent" if accepted else "failed"
        message = None if accepted else failure_message
        try:
            with self._database.transaction() as connection:
                logs = EmailLogRepository(connection)
                updated = logs.finish(
                    log_id, status, self._clock() if accepted else None,
                    message,
                )
        except DatabaseError:
            updated = False
        if not updated:
            detail = "SMTP đã chấp nhận thư." if accepted else failure_message
            message = (
                f"{detail} Chưa xác nhận cập nhật lịch sử. "
                "Không gửi lại khi chưa đối soát."
            )
        return EmailSendResult(attendee_id, log_id, status, updated, message)
