"""Điểm vào nghiệp vụ Admin được ràng buộc với một phiên đăng nhập."""

from collections.abc import Callable
from types import SimpleNamespace
from typing import ParamSpec, TypeVar

from event_manager.account import Account, AccountRole
from event_manager.attendee_service import AttendeeService
from event_manager.auth_service import AuthService
from event_manager.dashboard_service import DashboardService
from event_manager.database import DatabaseClient
from event_manager.email_service import EmailService
from event_manager.event_service import EventService
from event_manager.expense_service import ExpenseCategoryService, ExpenseService
from event_manager.registration_service import RegistrationService
from event_manager.sponsorship_service import SponsorshipService, SponsorService
from event_manager.venue_service import VenueService


ADMIN_SERVICES = (
    ("venue_service", VenueService, (
        "list_venues", "get_venue", "get_for_new_event", "create_venue",
        "update_venue", "set_active", "delete_venue",
    )),
    ("event_service", EventService, (
        "list_events", "get_event", "create_event", "update_event",
        "set_status", "delete_event",
    )),
    ("attendee_service", AttendeeService, (
        "list_attendees", "get_attendee", "create_attendee",
        "update_attendee", "delete_attendee",
    )),
    ("registration_service", RegistrationService, (
        "list_registrations", "get_registration", "count_checked_in",
        "get_availability", "register", "cancel_registration",
        "reactivate_registration", "check_in",
    )),
    ("expense_category_service", ExpenseCategoryService, (
        "list_categories", "get_category", "create_category",
        "update_category", "delete_category",
    )),
    ("expense_service", ExpenseService, (
        "list_expenses", "get_expense", "create_expense", "update_expense",
        "delete_expense", "total_for_event",
    )),
    ("sponsor_service", SponsorService, (
        "list_sponsors", "get_sponsor", "create_sponsor", "update_sponsor",
        "delete_sponsor",
    )),
    ("sponsorship_service", SponsorshipService, (
        "list_sponsorships", "get_sponsorship", "create_sponsorship",
        "update_sponsorship", "delete_sponsorship", "totals_for_event",
    )),
    ("email_service", EmailService, (
        "list_recipients", "build_email", "list_logs", "get_log",
        "send_email", "send_batch",
    )),
    ("dashboard_service", DashboardService, (
        "get_overview", "get_chart_data", "get_event_report",
    )),
)

P = ParamSpec("P")
T = TypeVar("T")


def _require_admin_call(
    auth: AuthService, token: str, operation: Callable[P, T],
) -> Callable[P, T]:
    def call(*args: P.args, **kwargs: P.kwargs) -> T:
        auth.require_session(token, role="admin", touch=False)
        return operation(*args, **kwargs)

    return call


def build_admin_services(
    database: DatabaseClient, auth: AuthService, token: str,
) -> dict[str, SimpleNamespace]:
    """Chỉ cấp các phương thức đã khai báo, không chuyển tiếp thuộc tính khác."""
    services = {}
    for name, service_type, methods in ADMIN_SERVICES:
        service = service_type(database)
        services[name] = SimpleNamespace(**{
            method: _require_admin_call(auth, token, getattr(service, method))
            for method in methods
        })
    return services


class AdminAccounts:
    """API quản lý tài khoản dành cho phiên hiện tại."""

    def __init__(self, auth: AuthService, token: str) -> None:
        self._auth = auth
        self._token = token

    def list_accounts(
        self, *, search: str = "", role: AccountRole | None = None,
        is_active: bool | None = None,
    ) -> list[Account]:
        return self._auth.list_accounts(
            self._token, search=search, role=role, is_active=is_active,
        )

    def get_account(self, account_id: int) -> Account:
        return self._auth.get_account(self._token, account_id)

    def set_account_active(self, account_id: int, is_active: bool) -> Account:
        return self._auth.set_account_active(self._token, account_id, is_active)
