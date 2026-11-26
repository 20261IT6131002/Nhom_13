"""Khởi tạo ứng dụng Tkinter."""

from __future__ import annotations

import tkinter as tk

from event_manager.attendee_service import AttendeeService
from event_manager.config import ConfigurationError, load_database_config
from event_manager.dashboard_service import DashboardService
from event_manager.database import DatabaseClient
from event_manager.email_service import EmailService
from event_manager.event_service import EventService
from event_manager.expense_service import (
    ExpenseCategoryService,
    ExpenseService,
)
from event_manager.registration_service import RegistrationService
from event_manager.sponsorship_service import SponsorshipService, SponsorService
from event_manager.ui.main_window import MainWindow
from event_manager.ui.worker import request_window_close
from event_manager.venue_service import VenueService


APP_TITLE = "Hệ thống Quản lý Sự kiện – Nhóm 13"


def main() -> int:
    """Tạo cửa sổ gốc và bắt đầu Tkinter main loop."""
    root = tk.Tk()
    root.title(APP_TITLE)
    root.geometry("1180x720")
    root.minsize(960, 600)

    venue_service: VenueService | None = None
    event_service: EventService | None = None
    attendee_service: AttendeeService | None = None
    registration_service: RegistrationService | None = None
    expense_service: ExpenseService | None = None
    expense_category_service: ExpenseCategoryService | None = None
    sponsor_service: SponsorService | None = None
    sponsorship_service: SponsorshipService | None = None
    email_service: EmailService | None = None
    dashboard_service: DashboardService | None = None
    service_error: str | None = None

    try:
        config = load_database_config()
        client = DatabaseClient(config)
        venue_service = VenueService(client)
        event_service = EventService(client)
        attendee_service = AttendeeService(client)
        registration_service = RegistrationService(client)
        expense_category_service = ExpenseCategoryService(client)
        expense_service = ExpenseService(client)
        sponsor_service = SponsorService(client)
        sponsorship_service = SponsorshipService(client)
        email_service = EmailService(client)
        dashboard_service = DashboardService(client)
    except ConfigurationError as exc:
        service_error = str(exc)
    except Exception:
        service_error = "Không thể khởi tạo kết nối cơ sở dữ liệu."

    main_window = MainWindow(
        root,
        venue_service=venue_service,
        event_service=event_service,
        attendee_service=attendee_service,
        registration_service=registration_service,
        expense_service=expense_service,
        expense_category_service=expense_category_service,
        sponsor_service=sponsor_service,
        sponsorship_service=sponsorship_service,
        email_service=email_service,
        dashboard_service=dashboard_service,
        service_error=service_error,
    )
    main_window.pack(fill=tk.BOTH, expand=True)
    root.protocol("WM_DELETE_WINDOW", lambda: request_window_close(root))

    root.mainloop()
    return 0
