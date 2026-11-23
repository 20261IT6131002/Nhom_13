"""Kiểm tra đầu vào và điều phối transaction quản lý sự kiện."""

from dataclasses import replace
from datetime import datetime
from decimal import Context, Decimal, localcontext

from event_manager.database import DatabaseClient, DatabaseReferenceError
from event_manager.event import (
    EVENT_STATUSES,
    Event,
    EventCapacityError,
    EventChangedError,
    EventInput,
    EventInUseError,
    EventNotFoundError,
    EventScheduleConflictError,
    EventStatus,
    EventStatusError,
    EventValidationError,
)
from event_manager.event_repository import EventRepository
from event_manager.venue import Venue, VenueInactiveError, VenueNotFoundError
from event_manager.venue_repository import VenueRepository
from event_manager.venue_service import MAX_UNSIGNED_INT


MAX_BUDGET = Decimal("9999999999999.99")
CENT = Decimal("0.01")
STATUS_TRANSITIONS = {
    "draft": ("scheduled", "cancelled"),
    "scheduled": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}


def _validate_id(value: int, label: str) -> None:
    if type(value) is not int or not 1 <= value <= MAX_UNSIGNED_INT:
        raise EventValidationError(f"{label} phải là số nguyên dương hợp lệ.")


def _validate_datetime(value: datetime, label: str) -> None:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is not None
        or value.year < 1000
        or value.microsecond
    ):
        raise EventValidationError(
            f"{label} phải là datetime giờ Việt Nam, chính xác đến giây."
        )


def _validate_budget(value: Decimal) -> Decimal:
    if (
        not isinstance(value, Decimal)
        or not value.is_finite()
        or not 0 <= value <= MAX_BUDGET
    ):
        raise EventValidationError("Ngân sách phải là Decimal trong giới hạn.")
    with localcontext(Context(prec=15)):
        rounded = value.quantize(CENT)
    if value != rounded:
        raise EventValidationError("Ngân sách có tối đa hai chữ số thập phân.")
    return rounded


def _validate_input(data: EventInput) -> EventInput:
    if not isinstance(data, EventInput):
        raise EventValidationError("Dữ liệu sự kiện phải là EventInput.")
    _validate_id(data.venue_id, "Mã địa điểm")
    if not isinstance(data.title, str):
        raise EventValidationError("Tên sự kiện phải là chuỗi ký tự.")
    title = data.title.strip()
    if not 1 <= len(title) <= 200:
        raise EventValidationError("Tên sự kiện phải có từ 1 đến 200 ký tự.")
    description = data.description
    if description is not None:
        if not isinstance(description, str):
            raise EventValidationError("Mô tả phải là chuỗi ký tự.")
        description = description.strip() or None
    try:
        title.encode("utf-8")
        description_size = len((description or "").encode("utf-8"))
    except UnicodeEncodeError:
        raise EventValidationError(
            "Tên hoặc mô tả chứa ký tự không hợp lệ."
        ) from None
    if description_size > 65_535:
        raise EventValidationError("Mô tả vượt quá giới hạn của cột TEXT.")
    _validate_datetime(data.start_at, "Giờ bắt đầu")
    _validate_datetime(data.end_at, "Giờ kết thúc")
    if data.end_at <= data.start_at:
        raise EventValidationError("Giờ kết thúc phải sau giờ bắt đầu.")
    if data.capacity_limit is not None:
        _validate_id(data.capacity_limit, "Giới hạn sức chứa")
    return replace(
        data,
        title=title,
        description=description,
        budget=_validate_budget(data.budget),
    )


def _require_event(event: Event | None) -> Event:
    if event is None:
        raise EventNotFoundError("Sự kiện không tồn tại hoặc đã bị xóa.")
    return event


def _require_venue(venue: Venue | None) -> Venue:
    if venue is None:
        raise VenueNotFoundError("Địa điểm không tồn tại hoặc đã bị xóa.")
    return venue


def _check_active_venue(venue: Venue) -> None:
    if not venue.is_active:
        raise VenueInactiveError("Địa điểm đã ngừng hoạt động.")


def _check_capacity(
    venue: Venue, limit: int | None, registration_count: int = 0,
) -> None:
    effective_limit = venue.capacity if limit is None else limit
    if effective_limit > venue.capacity:
        raise EventCapacityError("Giới hạn vượt quá sức chứa địa điểm.")
    if effective_limit < registration_count:
        raise EventCapacityError("Giới hạn thấp hơn số đăng ký chưa hủy.")


def _check_schedule(
    repository: EventRepository,
    data: EventInput | Event,
    exclude_event_id: int | None = None,
) -> None:
    if repository.has_schedule_conflict(
        data.venue_id, data.start_at, data.end_at, exclude_event_id
    ):
        raise EventScheduleConflictError(
            "Địa điểm đã có sự kiện lên lịch trong khoảng thời gian này."
        )


def _lock_event_and_venues(
    repository: EventRepository,
    venues: VenueRepository,
    event_id: int,
    target_venue_id: int | None = None,
) -> tuple[Event, Venue]:
    # Đọc ID trước, sau đó khóa địa điểm theo ID rồi mới khóa sự kiện.
    original = _require_event(repository.get(event_id))
    target = original.venue_id if target_venue_id is None else target_venue_id
    locked = {
        venue_id: venues.get(venue_id, for_update=True)
        for venue_id in sorted({original.venue_id, target})
    }
    event = _require_event(repository.get(event_id, for_update=True))
    if event.venue_id != original.venue_id:
        raise EventChangedError(
            "Địa điểm của sự kiện vừa thay đổi. Hãy tải lại và thử lại."
        )
    return event, _require_venue(locked[target])


class EventService:
    def __init__(self, database: DatabaseClient) -> None:
        self._database = database

    def list_events(
        self, search: str = "", status: EventStatus | None = None,
    ) -> list[Event]:
        if not isinstance(search, str):
            raise EventValidationError("Từ khóa tìm kiếm phải là chuỗi ký tự.")
        if status is not None and status not in EVENT_STATUSES:
            raise EventStatusError("Trạng thái lọc sự kiện không hợp lệ.")
        with self._database.connection() as connection:
            repository = EventRepository(connection)
            return repository.list_events(search.strip(), status)

    def get_event(self, event_id: int) -> Event:
        _validate_id(event_id, "Mã sự kiện")
        with self._database.connection() as connection:
            return _require_event(EventRepository(connection).get(event_id))

    def create_event(
        self, data: EventInput, status: EventStatus = "draft",
    ) -> Event:
        data = _validate_input(data)
        if status not in ("draft", "scheduled"):
            raise EventStatusError("Chỉ tạo sự kiện nháp hoặc đã lên lịch.")
        with self._database.transaction() as connection:
            repository = EventRepository(connection)
            venues = VenueRepository(connection)
            venue = _require_venue(venues.get(data.venue_id, for_update=True))
            _check_active_venue(venue)
            _check_capacity(venue, data.capacity_limit)
            if status == "scheduled":
                _check_schedule(repository, data)
            event_id = repository.create(data, status)
            return _require_event(repository.get(event_id, for_update=True))

    def update_event(self, event_id: int, data: EventInput) -> Event:
        _validate_id(event_id, "Mã sự kiện")
        data = _validate_input(data)
        with self._database.transaction() as connection:
            repository = EventRepository(connection)
            venues = VenueRepository(connection)
            event, venue = _lock_event_and_venues(
                repository, venues, event_id, data.venue_id,
            )
            if event.status in ("completed", "cancelled"):
                raise EventStatusError(
                    "Không thể sửa thông tin sự kiện đã kết thúc."
                )
            venue_changed = event.venue_id != data.venue_id
            schedule_changed = (
                event.status == "scheduled" and (
                    venue_changed or event.start_at != data.start_at
                    or event.end_at != data.end_at
                )
            )
            if venue_changed or schedule_changed:
                _check_active_venue(venue)
            _check_capacity(
                venue, data.capacity_limit,
                repository.count_active_registrations(event_id),
            )
            if schedule_changed:
                _check_schedule(repository, data, event_id)
            repository.update(event_id, data)
            return _require_event(repository.get(event_id, for_update=True))

    def set_status(self, event_id: int, status: EventStatus) -> Event:
        _validate_id(event_id, "Mã sự kiện")
        if status not in EVENT_STATUSES:
            raise EventStatusError("Trạng thái sự kiện không hợp lệ.")
        with self._database.transaction() as connection:
            repository = EventRepository(connection)
            event, venue = _lock_event_and_venues(
                repository, VenueRepository(connection), event_id,
            )
            if status == event.status:
                return event
            if status not in STATUS_TRANSITIONS[event.status]:
                raise EventStatusError(
                    f"Không thể chuyển từ {event.status} sang {status}."
                )
            if status == "scheduled":
                _check_active_venue(venue)
                _check_capacity(
                    venue, event.capacity_limit,
                    repository.count_active_registrations(event_id),
                )
                _check_schedule(repository, event, event_id)
            repository.set_status(event_id, status)
            return _require_event(repository.get(event_id, for_update=True))

    def delete_event(self, event_id: int) -> None:
        _validate_id(event_id, "Mã sự kiện")
        try:
            with self._database.transaction() as connection:
                repository = EventRepository(connection)
                _lock_event_and_venues(
                    repository, VenueRepository(connection), event_id,
                )
                repository.delete(event_id)
        except DatabaseReferenceError:
            raise EventInUseError(
                "Không thể xóa sự kiện đã có đăng ký, chi phí, tài trợ "
                "hoặc lịch sử email."
            ) from None
