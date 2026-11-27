"""Nghiệp vụ đăng ký tham dự và check-in."""

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from event_manager.attendee import AttendeeNotFoundError
from event_manager.attendee_repository import AttendeeRepository
from event_manager.database import DatabaseClient, DatabaseDuplicateError
from event_manager.event import Event, EventChangedError, EventNotFoundError
from event_manager.event_repository import EventRepository
from event_manager.registration import (
    REGISTRATION_STATUSES,
    Registration,
    RegistrationCapacityError,
    RegistrationDuplicateError,
    RegistrationNotFoundError,
    RegistrationStatus,
    RegistrationStatusError,
    RegistrationValidationError,
    RegistrationWindowError,
)
from event_manager.registration_repository import RegistrationRepository
from event_manager.venue import Venue, VenueNotFoundError
from event_manager.venue_repository import VenueRepository
from event_manager.venue_service import MAX_UNSIGNED_INT


VIETNAM_TIME = timezone(timedelta(hours=7))
CHECK_IN_LEAD_TIME = timedelta(minutes=30)


def _now_vietnam() -> datetime:
    return datetime.now(VIETNAM_TIME).replace(tzinfo=None, microsecond=0)


def _validate_id(value: int, label: str) -> None:
    if type(value) is not int or not 1 <= value <= MAX_UNSIGNED_INT:
        raise RegistrationValidationError(
            f"{label} phải là số nguyên dương hợp lệ."
        )


def _require_event(event: Event | None) -> Event:
    if event is None:
        raise EventNotFoundError("Sự kiện không tồn tại hoặc đã bị xóa.")
    return event


def _require_registration(registration: Registration | None) -> Registration:
    if registration is None:
        raise RegistrationNotFoundError("Không tìm thấy đăng ký tham dự.")
    return registration


def _validate_notes(notes: str | None) -> str | None:
    if notes is None:
        return None
    if not isinstance(notes, str):
        raise RegistrationValidationError("Ghi chú phải là chuỗi ký tự.")
    notes = notes.strip()
    if len(notes) > 500:
        raise RegistrationValidationError("Ghi chú tối đa 500 ký tự.")
    try:
        notes.encode("utf-8")
    except UnicodeEncodeError:
        raise RegistrationValidationError(
            "Ghi chú chứa ký tự không hợp lệ."
        ) from None
    return notes or None


def _lock_event(connection: Any, event_id: int) -> tuple[Event, Venue]:
    events = EventRepository(connection)
    original = _require_event(events.get(event_id))
    venue = VenueRepository(connection).get(original.venue_id, for_update=True)
    event = _require_event(events.get(event_id, for_update=True))
    if event.venue_id != original.venue_id:
        raise EventChangedError(
            "Địa điểm vừa thay đổi. Hãy tải lại và thử lại."
        )
    if venue is None:
        raise VenueNotFoundError("Địa điểm không tồn tại hoặc đã bị xóa.")
    return event, venue


def _require_scheduled(event: Event) -> None:
    if event.status != "scheduled":
        raise RegistrationWindowError(
            "Thao tác chỉ áp dụng cho sự kiện đã lên lịch."
        )


def _require_before_start(event: Event, now: datetime) -> None:
    _require_scheduled(event)
    if now >= event.start_at:
        raise RegistrationWindowError(
            "Đăng ký và hủy đăng ký chỉ thực hiện trước giờ bắt đầu."
        )


def _require_available_seat(
    events: EventRepository, event: Event, venue: Venue,
) -> None:
    limit = event.capacity_limit
    effective_capacity = venue.capacity if limit is None else limit
    if events.count_active_registrations(event.event_id) >= effective_capacity:
        raise RegistrationCapacityError("Sự kiện đã hết chỗ đăng ký.")


class RegistrationService:
    def __init__(
        self,
        database: DatabaseClient,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._database = database
        self._clock = _now_vietnam if clock is None else clock

    def list_registrations(
        self,
        event_id: int | None = None,
        attendee_id: int | None = None,
        status: RegistrationStatus | None = None,
    ) -> list[Registration]:
        if event_id is not None:
            _validate_id(event_id, "Mã sự kiện")
        if attendee_id is not None:
            _validate_id(attendee_id, "Mã người tham dự")
        if status is not None and status not in REGISTRATION_STATUSES:
            raise RegistrationValidationError("Trạng thái lọc không hợp lệ.")
        with self._database.connection() as connection:
            return RegistrationRepository(connection).list_registrations(
                event_id, attendee_id, status,
            )

    def get_registration(self, registration_id: int) -> Registration:
        _validate_id(registration_id, "Mã đăng ký")
        with self._database.connection() as connection:
            return _require_registration(
                RegistrationRepository(connection).get(registration_id)
            )

    def count_checked_in(self, event_id: int) -> int:
        _validate_id(event_id, "Mã sự kiện")
        with self._database.connection() as connection:
            _require_event(EventRepository(connection).get(event_id))
            repository = RegistrationRepository(connection)
            return repository.count_checked_in(event_id)

    def get_availability(self, event_id: int) -> tuple[int, int]:
        """Trả về sức chứa hiệu lực và số chỗ còn lại tại thời điểm đọc."""
        _validate_id(event_id, "Mã sự kiện")
        with self._database.connection() as connection:
            repository = RegistrationRepository(connection)
            counts = repository.get_seat_counts(event_id)
            if counts is None:
                raise EventNotFoundError(
                    "Sự kiện không tồn tại hoặc đã bị xóa."
                )
            capacity, occupied = counts
            return capacity, max(0, capacity - occupied)

    def register(
        self, event_id: int, attendee_id: int, notes: str | None = None,
    ) -> Registration:
        return self._book_event(event_id, attendee_id, notes)

    def _book_event(
        self, event_id: int, attendee_id: int, notes: str | None = None,
        *, reactivate_cancelled: bool = False,
    ) -> Registration:
        _validate_id(event_id, "Mã sự kiện")
        _validate_id(attendee_id, "Mã người tham dự")
        notes = _validate_notes(notes)
        try:
            with self._database.transaction() as connection:
                event, venue = _lock_event(connection, event_id)
                _require_before_start(event, self._clock())
                attendees = AttendeeRepository(connection)
                if attendees.get(attendee_id, for_update=True) is None:
                    raise AttendeeNotFoundError("Người tham dự không tồn tại.")
                repository = RegistrationRepository(connection)
                existing = repository.get_for_attendee(
                    event_id, attendee_id, for_update=True,
                )
                if existing is not None:
                    if existing.status != "cancelled":
                        raise RegistrationDuplicateError(
                            "Người tham dự đã đăng ký sự kiện này."
                        )
                    if not reactivate_cancelled:
                        raise RegistrationDuplicateError(
                            "Đăng ký đã hủy. Hãy dùng thao tác đăng ký lại."
                        )
                _require_available_seat(
                    EventRepository(connection), event, venue
                )
                now = self._clock()
                _require_before_start(event, now)
                if existing is None:
                    registration_id = repository.create(
                        event_id, attendee_id, now, notes,
                    )
                else:
                    registration_id = existing.registration_id
                    repository.set_status(registration_id, "registered")
                return _require_registration(
                    repository.get(registration_id, for_update=True)
                )
        except DatabaseDuplicateError:
            raise RegistrationDuplicateError(
                "Người tham dự đã có đăng ký cho sự kiện này."
            ) from None

    def cancel_registration(self, registration_id: int) -> Registration:
        return self._change_booking(registration_id, "registered", "cancelled")

    def reactivate_registration(self, registration_id: int) -> Registration:
        return self._change_booking(registration_id, "cancelled", "registered")

    def _change_booking(
        self,
        registration_id: int,
        expected: RegistrationStatus,
        target: RegistrationStatus,
        *,
        attendee_id: int | None = None,
    ) -> Registration:
        _validate_id(registration_id, "Mã đăng ký")
        owner = {} if attendee_id is None else {"attendee_id": attendee_id}
        with self._database.transaction() as connection:
            repository = RegistrationRepository(connection)
            original = _require_registration(
                repository.get(registration_id, **owner)
            )
            event, venue = _lock_event(connection, original.event_id)
            registration = _require_registration(
                repository.get(registration_id, for_update=True, **owner)
            )
            _require_before_start(event, self._clock())
            if registration.status != expected:
                raise RegistrationStatusError(
                    "Trạng thái đăng ký hiện tại không cho phép thao tác."
                )
            if target == "registered":
                _require_available_seat(
                    EventRepository(connection), event, venue
                )
                _require_before_start(event, self._clock())
            repository.set_status(registration_id, target)
            return _require_registration(
                repository.get(registration_id, for_update=True, **owner)
            )

    def check_in(self, event_id: int, attendee_id: int) -> Registration:
        _validate_id(event_id, "Mã sự kiện")
        _validate_id(attendee_id, "Mã người tham dự")
        with self._database.transaction() as connection:
            event, _ = _lock_event(connection, event_id)
            repository = RegistrationRepository(connection)
            registration = _require_registration(
                repository.get_for_attendee(
                    event_id, attendee_id, for_update=True,
                )
            )
            _require_scheduled(event)
            if registration.status == "attended":
                raise RegistrationStatusError("Đăng ký này đã check-in.")
            if registration.status != "registered":
                raise RegistrationStatusError("Đăng ký không thể check-in.")
            now = self._clock()
            if not event.start_at - CHECK_IN_LEAD_TIME <= now < event.end_at:
                raise RegistrationWindowError(
                    "Check-in mở trước giờ bắt đầu 30 phút "
                    "và đóng khi sự kiện kết thúc."
                )
            repository.set_status(
                registration.registration_id, "attended", now
            )
            return _require_registration(
                repository.get(registration.registration_id, for_update=True)
            )
