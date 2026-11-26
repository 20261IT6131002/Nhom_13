"""Dữ liệu thống kê Dashboard và báo cáo sự kiện."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

from event_manager.event import Event, EventStatus


class DashboardValidationError(ValueError):
    """Bộ lọc hoặc tham số báo cáo không hợp lệ."""


@dataclass(frozen=True, slots=True)
class DashboardFilter:
    event_id: int | None = None
    start_from: date | None = None
    start_to: date | None = None
    status: EventStatus | None = None


@dataclass(frozen=True, slots=True)
class SystemCounts:
    venues: int
    active_venues: int
    attendees: int
    sponsors: int
    active_sponsors: int


@dataclass(frozen=True, slots=True)
class EventCounts:
    draft: int
    scheduled: int
    completed: int
    cancelled: int

    @property
    def total(self) -> int:
        return self.draft + self.scheduled + self.completed + self.cancelled


@dataclass(frozen=True, slots=True)
class RegistrationStats:
    total: int
    registered: int
    attended: int
    cancelled: int
    absent: int
    checked_in: int
    unique_attendees: int

    @property
    def valid(self) -> int:
        return self.total - self.cancelled

    @property
    def check_in_rate(self) -> Decimal | None:
        if self.valid == 0:
            return None
        return (Decimal(self.checked_in) * 100 / self.valid).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP,
        )


@dataclass(frozen=True, slots=True)
class FinancialTotals:
    budget: Decimal
    expenses: Decimal
    committed: Decimal
    received: Decimal

    @property
    def budget_difference(self) -> Decimal:
        return self.budget - self.expenses

    @property
    def outstanding(self) -> Decimal:
        return self.committed - self.received


@dataclass(frozen=True, slots=True)
class EmailStats:
    total: int
    unique_recipients: int
    invitation: int
    reminder: int
    sent: int
    failed: int
    pending: int


@dataclass(frozen=True, slots=True)
class UpcomingEvent:
    event_id: int
    title: str
    start_at: datetime
    end_at: datetime
    venue_name: str


@dataclass(frozen=True, slots=True)
class MonthlyEventCount:
    year: int
    month: int
    total: int


@dataclass(frozen=True, slots=True)
class CategoryExpense:
    category_id: int
    name: str
    amount: Decimal


@dataclass(frozen=True, slots=True)
class EventFinance:
    event_id: int
    title: str
    status: EventStatus
    finance: FinancialTotals


@dataclass(frozen=True, slots=True)
class DashboardOverview:
    system: SystemCounts
    events: EventCounts
    registrations: RegistrationStats
    finance: FinancialTotals
    emails: EmailStats
    upcoming: list[UpcomingEvent]


@dataclass(frozen=True, slots=True)
class DashboardCharts:
    events_by_status: EventCounts
    events_by_month: list[MonthlyEventCount]
    expenses_by_category: list[CategoryExpense]
    finance_by_event: list[EventFinance]


@dataclass(frozen=True, slots=True)
class EventReport:
    event: Event
    registrations: RegistrationStats
    finance: FinancialTotals
    emails: EmailStats
    expenses_by_category: list[CategoryExpense]
