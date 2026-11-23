"""Khởi tạo ứng dụng Tkinter."""

from __future__ import annotations

import tkinter as tk

from event_manager.config import ConfigurationError, load_database_config
from event_manager.database import DatabaseClient
from event_manager.ui.main_window import MainWindow
from event_manager.venue_service import VenueService


APP_TITLE = "Hệ thống Quản lý Sự kiện – Nhóm 13"


def main() -> int:
    """Tạo cửa sổ gốc và bắt đầu Tkinter main loop."""
    root = tk.Tk()
    root.title(APP_TITLE)
    root.geometry("1180x720")
    root.minsize(960, 600)

    service: VenueService | None = None
    service_error: str | None = None

    try:
        config = load_database_config()
        client = DatabaseClient(config)
        service = VenueService(client)
    except ConfigurationError as exc:
        service_error = str(exc)
    except Exception as exc:
        service_error = f"Lỗi nạp cấu hình: {exc}"

    main_window = MainWindow(
        root,
        venue_service=service,
        service_error=service_error,
    )
    main_window.pack(fill=tk.BOTH, expand=True)

    root.mainloop()
    return 0
