"""API chỉ đọc cho Dashboard, biểu đồ và báo cáo sự kiện."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime

from event_manager.dashboard import (
    DashboardCharts,
    DashboardFilter,
    DashboardOverview,
    DashboardValidationError,
    EventReport,
)
from event_manager.dashboard_repository import DashboardRepository
from event_manager.database import DatabaseClient
from event_manager.event import EVENT_STATUSES, Event, EventNotFoundError
from event_manager.event_repository import EventRepository
from event_manager.registration_service import VIETNAM_TIME
from event_manager.venue_service import MAX_UNSIGNED_INT


def _now_vietnam() -> datetime:
    return datetime.now(VIETNAM_TIME).replace(tzinfo=None)


def _validate_event_id(event_id: int) -> None:
    if type(event_id) is not int or not 1 <= event_id <= MAX_UNSIGNED_INT:
        raise DashboardValidationError("Mã sự kiện không hợp lệ.")


def _validate_filter(filters: DashboardFilter | None) -> DashboardFilter:
    if filters is None:
        return DashboardFilter()
    if not isinstance(filters, DashboardFilter):
        raise DashboardValidationError("Bộ lọc phải là DashboardFilter.")
    if filters.event_id is not None:
        _validate_event_id(filters.event_id)
    start, end = filters.start_from, filters.start_to
    for value in (start, end):
        if value is not None and (
            type(value) is not date or value.year < 1000
        ):
            raise DashboardValidationError(
                "Ngày bắt đầu sự kiện phải là date từ năm 1000 trở đi."
            )
    if start is not None and end is not None and start > end:
        raise DashboardValidationError("Ngày đầu không được sau ngày cuối.")
    if filters.status is not None and filters.status not in EVENT_STATUSES:
        raise DashboardValidationError("Trạng thái sự kiện không hợp lệ.")
    return filters


class DashboardService:
    def __init__(
        self, database: DatabaseClient, *,
        clock: Callable[[], datetime] = _now_vietnam,
    ) -> None:
        self._database = database
        self._clock = clock

    @contextmanager
    def _snapshot(
        self, filters: DashboardFilter,
    ) -> Iterator[tuple[DashboardRepository, Event | None]]:
        with self._database.connection() as connection:
            connection.start_transaction(
                readonly=True, isolation_level="REPEATABLE READ",
                consistent_snapshot=True,
            )
            event = None
            if filters.event_id is not None:
                event = EventRepository(connection).get(filters.event_id)
                if event is None:
                    raise EventNotFoundError("Sự kiện không tồn tại.")
            yield DashboardRepository(connection, filters), event

    def get_overview(
        self, filters: DashboardFilter | None = None, *,
        upcoming_limit: int = 10,
    ) -> DashboardOverview:
        scope = _validate_filter(filters)
        if type(upcoming_limit) is not int or not 1 <= upcoming_limit <= 100:
            raise DashboardValidationError(
                "Giới hạn sự kiện sắp diễn ra phải từ 1 đến 100."
            )
        now = self._clock()
        with self._snapshot(scope) as (repo, _):
            return DashboardOverview(
                system=repo.system_counts(),
                events=repo.event_counts(),
                registrations=repo.registration_stats(),
                finance=repo.financial_totals(),
                emails=repo.email_stats(),
                upcoming=repo.upcoming(now, upcoming_limit),
            )

    def get_chart_data(
        self, filters: DashboardFilter | None = None,
    ) -> DashboardCharts:
        scope = _validate_filter(filters)
        with self._snapshot(scope) as (repo, _):
            return DashboardCharts(
                events_by_status=repo.event_counts(),
                events_by_month=repo.events_by_month(),
                expenses_by_category=repo.expenses_by_category(),
                finance_by_event=repo.finance_by_event(),
            )

    def get_event_report(self, event_id: int) -> EventReport:
        _validate_event_id(event_id)
        scope = DashboardFilter(event_id=event_id)
        with self._snapshot(scope) as (repo, event):
            assert event is not None
            return EventReport(
                event=event,
                registrations=repo.registration_stats(),
                finance=repo.financial_totals(),
                emails=repo.email_stats(),
                expenses_by_category=repo.expenses_by_category(),
            )
