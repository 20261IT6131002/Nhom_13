"""Điểm vào của User, dùng danh tính đã xác thực và dữ liệu giới hạn."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from event_manager.account import PermissionDeniedError
from event_manager.auth_service import AuthService
from event_manager.database import DatabaseClient
from event_manager.event import EventNotFoundError
from event_manager.registration import (
    RegistrationNotFoundError, RegistrationValidationError, RegistrationWindowError,
)
from event_manager.registration_service import (
    RegistrationService, _now_vietnam, _validate_id,
)
from event_manager.user_event_repository import (
    MyRegistration, PublicEvent, UserEventRepository,
)
from event_manager.venue_service import MAX_UNSIGNED_INT


@dataclass(frozen=True, slots=True)
class UserHomeData:
    registered: int
    upcoming: int
    attended: int
    events: tuple[PublicEvent, ...]


class UserEventService:
    def __init__(
        self, database: DatabaseClient, auth: AuthService, token: str,
        *, clock: Callable[[], datetime] = _now_vietnam,
    ) -> None:
        self._database = database
        self._auth = auth
        self._token = token
        self._clock = clock
        self._bookings = RegistrationService(database, clock=clock)

    def _attendee(self) -> int:
        account = self._auth.require_session(self._token, role="user", touch=False)
        attendee_id = account.attendee_id
        if type(attendee_id) is not int or not 1 <= attendee_id <= MAX_UNSIGNED_INT:
            raise PermissionDeniedError("Tài khoản chưa có hồ sơ người tham dự hợp lệ.")
        return attendee_id

    def get_home(self) -> UserHomeData:
        attendee_id = self._attendee()
        with self._database.connection() as connection:
            now = self._clock()
            repository = UserEventRepository(connection)
            rows = repository.registrations(attendee_id, now)
            upcoming = repository.public_events(attendee_id, now, limit=4)
        return UserHomeData(
            sum(row.registration_status == "registered" for row in rows),
            sum(row.can_cancel for row in rows),
            sum(row.registration_status == "attended" for row in rows),
            tuple(upcoming),
        )

    def list_public_events(
        self, search: str = "", *, days: int | None = None,
    ) -> list[PublicEvent]:
        attendee_id = self._attendee()
        if not isinstance(search, str) or len(search) > 200:
            raise RegistrationValidationError("Tên tìm kiếm tối đa 200 ký tự.")
        if days is not None and (type(days) is not int or not 1 <= days <= 365):
            raise RegistrationValidationError("Khoảng thời gian lọc không hợp lệ.")
        with self._database.connection() as connection:
            now = self._clock()
            until = now + timedelta(days=days) if days is not None else None
            return UserEventRepository(connection).public_events(
                attendee_id, now, search=search.strip(), until=until,
            )

    def get_public_event(self, event_id: int) -> PublicEvent:
        attendee_id = self._attendee()
        _validate_id(event_id, "Mã sự kiện")
        with self._database.connection() as connection:
            rows = UserEventRepository(connection).public_events(
                attendee_id, self._clock(), event_id=event_id,
            )
        if not rows:
            raise EventNotFoundError("Không tìm thấy sự kiện công khai này.")
        return rows[0]

    def list_my_registrations(self) -> list[MyRegistration]:
        attendee_id = self._attendee()
        with self._database.connection() as connection:
            return UserEventRepository(connection).registrations(
                attendee_id, self._clock(),
            )

    def get_my_registration(self, registration_id: int) -> MyRegistration:
        attendee_id = self._attendee()
        _validate_id(registration_id, "Mã đăng ký")
        with self._database.connection() as connection:
            rows = UserEventRepository(connection).registrations(
                attendee_id, self._clock(), registration_id,
            )
        if not rows:
            raise RegistrationNotFoundError("Không tìm thấy đăng ký tham dự.")
        return rows[0]

    def register_for_event(self, event_id: int) -> int:
        attendee_id = self._attendee()
        try:
            booking = self._bookings._book_event(
                event_id, attendee_id, reactivate_cancelled=True,
            )
        except (EventNotFoundError, RegistrationWindowError):
            raise RegistrationWindowError("Sự kiện không còn mở đăng ký.") from None
        return booking.registration_id

    def cancel_my_registration(self, registration_id: int) -> int:
        attendee_id = self._attendee()
        booking = self._bookings._change_booking(
            registration_id, "registered", "cancelled", attendee_id=attendee_id,
        )
        return booking.registration_id
