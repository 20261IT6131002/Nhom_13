"""Khởi tạo ứng dụng Tkinter."""

from __future__ import annotations

import tkinter as tk

from event_manager.attendee_service import AttendeeService
from event_manager.config import load_database_config
from event_manager.dashboard_service import DashboardService
from event_manager.database import DatabaseClient
from event_manager.email_service import EmailService
from event_manager.event_service import EventService
from event_manager.expense_service import (
    ExpenseCategoryService,
    ExpenseService,
)
from event_manager.registration_service import RegistrationService
from event_manager.sponsorship_service import (
    SponsorshipService, SponsorService,
)
from event_manager.ui.main_window import MainWindow
from event_manager.ui.session_controller import SessionController
from event_manager.venue_service import VenueService


APP_TITLE = "Hệ thống Quản lý Sự kiện – Nhóm 13"


def _make_admin(
    root: tk.Misc, client: DatabaseClient, **session,
) -> MainWindow:
    return MainWindow(
        root,
        venue_service=VenueService(client),
        event_service=EventService(client),
        attendee_service=AttendeeService(client),
        registration_service=RegistrationService(client),
        expense_service=ExpenseService(client),
        expense_category_service=ExpenseCategoryService(client),
        sponsor_service=SponsorService(client),
        sponsorship_service=SponsorshipService(client),
        email_service=EmailService(client),
        dashboard_service=DashboardService(client),
        **session,
    )


def main() -> int:
    """Tạo cửa sổ gốc và bắt đầu Tkinter main loop."""
    root = tk.Tk()
    root.title(APP_TITLE)
    root.geometry("1180x720")
    root.minsize(960, 600)

    config_loader = load_database_config
    SessionController(
        root, lambda: DatabaseClient(config_loader()), _make_admin,
    )
    root.mainloop()
    return 0
