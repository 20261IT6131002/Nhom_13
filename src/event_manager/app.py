"""Khởi tạo ứng dụng Tkinter."""

from __future__ import annotations

import tkinter as tk

from event_manager.auth_service import AuthService
from event_manager.authorization import AdminAccounts, build_admin_services
from event_manager.config import load_database_config
from event_manager.database import DatabaseClient
from event_manager.ui.main_window import MainWindow
from event_manager.ui.session_controller import SessionController


APP_TITLE = "Hệ thống Quản lý Sự kiện – Nhóm 13"


def _make_admin(
    root: tk.Misc, client: DatabaseClient, *, auth: AuthService,
    session_token: str, **session,
) -> MainWindow:
    return MainWindow(
        root,
        account_service=AdminAccounts(auth, session_token),
        **build_admin_services(client, auth, session_token),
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
