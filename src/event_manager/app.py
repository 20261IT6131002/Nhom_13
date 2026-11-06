"""Khởi tạo ứng dụng Tkinter."""

from __future__ import annotations

import tkinter as tk

from event_manager.ui.main_window import MainWindow


APP_TITLE = "Hệ thống Quản lý Sự kiện – Nhóm 13"


def main() -> int:
    """Tạo cửa sổ gốc và bắt đầu Tkinter main loop."""
    root = tk.Tk()
    root.title(APP_TITLE)
    root.geometry("1180x720")
    root.minsize(960, 600)

    main_window = MainWindow(root)
    main_window.pack(fill=tk.BOTH, expand=True)

    root.mainloop()
    return 0
