"""Cửa sổ chính và thanh điều hướng của ứng dụng."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Final


NAVIGATION_ITEMS: Final[tuple[tuple[str, str], ...]] = (
    ("overview", "Tổng quan"),
    ("events", "Sự kiện"),
    ("attendees", "Người tham dự"),
    ("expenses", "Chi phí"),
    ("sponsors", "Tài trợ"),
    ("email", "Email"),
    ("reports", "Thống kê/Báo cáo"),
)


class MainWindow(ttk.Frame):
    """Khung giao diện chính chứa điều hướng và vùng nội dung."""

    BACKGROUND: Final[str] = "#F3F4F6"
    SIDEBAR: Final[str] = "#1F2937"
    SIDEBAR_ACTIVE: Final[str] = "#374151"
    PRIMARY: Final[str] = "#2563EB"
    TEXT: Final[str] = "#111827"
    MUTED_TEXT: Final[str] = "#6B7280"
    BORDER: Final[str] = "#E5E7EB"
    WARNING: Final[str] = "#B45309"

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master, style="App.TFrame")
        self._navigation_buttons: dict[str, ttk.Button] = {}
        self._page_titles = dict(NAVIGATION_ITEMS)
        self._content_panel: ttk.Frame

        self._configure_styles()
        self._build_layout()
        self.show_page("overview")

    def _configure_styles(self) -> None:
        """Cấu hình màu sắc và kiểu chữ dùng trong toàn bộ cửa sổ."""
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")

        style.configure("App.TFrame", background=self.BACKGROUND)
        style.configure("Sidebar.TFrame", background=self.SIDEBAR)
        style.configure("Content.TFrame", background=self.BACKGROUND)
        style.configure(
            "Card.TFrame",
            background="#FFFFFF",
            bordercolor=self.BORDER,
            borderwidth=1,
            relief="solid",
        )

        style.configure(
            "Brand.TLabel",
            background=self.SIDEBAR,
            foreground="#FFFFFF",
            font=("Segoe UI Semibold", 18),
        )
        style.configure(
            "BrandSubtitle.TLabel",
            background=self.SIDEBAR,
            foreground="#9CA3AF",
            font=("Segoe UI", 9),
        )
        style.configure(
            "Navigation.TButton",
            background=self.SIDEBAR,
            foreground="#D1D5DB",
            borderwidth=0,
            anchor="w",
            padding=(18, 12),
            font=("Segoe UI", 10),
        )
        style.map(
            "Navigation.TButton",
            background=[("active", self.SIDEBAR_ACTIVE)],
            foreground=[("active", "#FFFFFF")],
        )
        style.configure(
            "Selected.Navigation.TButton",
            background=self.PRIMARY,
            foreground="#FFFFFF",
            borderwidth=0,
            anchor="w",
            padding=(18, 12),
            font=("Segoe UI Semibold", 10),
        )
        style.map(
            "Selected.Navigation.TButton",
            background=[("active", self.PRIMARY)],
            foreground=[("active", "#FFFFFF")],
        )

        style.configure(
            "AppTitle.TLabel",
            background=self.BACKGROUND,
            foreground=self.TEXT,
            font=("Segoe UI Semibold", 20),
        )
        style.configure(
            "Phase.TLabel",
            background=self.BACKGROUND,
            foreground=self.MUTED_TEXT,
            font=("Segoe UI", 9),
        )
        style.configure(
            "PageTitle.TLabel",
            background="#FFFFFF",
            foreground=self.TEXT,
            font=("Segoe UI Semibold", 22),
        )
        style.configure(
            "Development.TLabel",
            background="#FFFFFF",
            foreground=self.WARNING,
            font=("Segoe UI Semibold", 14),
        )
        style.configure(
            "Description.TLabel",
            background="#FFFFFF",
            foreground=self.MUTED_TEXT,
            font=("Segoe UI", 10),
        )
        style.configure(
            "Status.TLabel",
            background=self.BACKGROUND,
            foreground=self.MUTED_TEXT,
            font=("Segoe UI", 9),
        )

    def _build_layout(self) -> None:
        """Tạo sidebar, header, vùng nội dung và thanh trạng thái."""
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        sidebar = ttk.Frame(self, style="Sidebar.TFrame", width=245)
        sidebar.grid(row=0, column=0, rowspan=2, sticky="nsew")
        sidebar.grid_propagate(False)

        brand_panel = ttk.Frame(sidebar, style="Sidebar.TFrame", padding=(20, 24))
        brand_panel.pack(fill=tk.X)
        ttk.Label(brand_panel, text="NHÓM 13", style="Brand.TLabel").pack(anchor=tk.W)
        ttk.Label(
            brand_panel,
            text="QUẢN LÝ SỰ KIỆN",
            style="BrandSubtitle.TLabel",
        ).pack(anchor=tk.W, pady=(4, 0))

        navigation_panel = ttk.Frame(sidebar, style="Sidebar.TFrame")
        navigation_panel.pack(fill=tk.X, pady=(14, 0))

        for page_key, title in NAVIGATION_ITEMS:
            button = ttk.Button(
                navigation_panel,
                text=title,
                style="Navigation.TButton",
                command=lambda key=page_key: self.show_page(key),
                cursor="hand2",
            )
            button.pack(fill=tk.X, padx=12, pady=2)
            self._navigation_buttons[page_key] = button

        main_area = ttk.Frame(self, style="Content.TFrame", padding=(32, 24, 32, 16))
        main_area.grid(row=0, column=1, sticky="nsew")
        main_area.columnconfigure(0, weight=1)
        main_area.rowconfigure(1, weight=1)

        header = ttk.Frame(main_area, style="Content.TFrame")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 22))
        ttk.Label(
            header,
            text="Hệ thống Quản lý Sự kiện – Nhóm 13",
            style="AppTitle.TLabel",
        ).pack(anchor=tk.W)
        ttk.Label(
            header,
            text="Giai đoạn 1A · Khởi tạo nền tảng ứng dụng",
            style="Phase.TLabel",
        ).pack(anchor=tk.W, pady=(5, 0))

        self._content_panel = ttk.Frame(
            main_area,
            style="Card.TFrame",
            padding=(36, 32),
        )
        self._content_panel.grid(row=1, column=0, sticky="nsew")

        status_bar = ttk.Frame(self, style="Content.TFrame", padding=(32, 0, 32, 12))
        status_bar.grid(row=1, column=1, sticky="ew")
        ttk.Label(
            status_bar,
            text="Sẵn sàng · Chưa kết nối cơ sở dữ liệu",
            style="Status.TLabel",
        ).pack(anchor=tk.W)

    def show_page(self, page_key: str) -> None:
        """Hiển thị trang giữ chỗ trung thực cho mục điều hướng được chọn."""
        if page_key not in self._page_titles:
            raise ValueError(f"Mục điều hướng không hợp lệ: {page_key}")

        for key, button in self._navigation_buttons.items():
            style_name = (
                "Selected.Navigation.TButton"
                if key == page_key
                else "Navigation.TButton"
            )
            button.configure(style=style_name)

        for child in self._content_panel.winfo_children():
            child.destroy()

        ttk.Label(
            self._content_panel,
            text=self._page_titles[page_key],
            style="PageTitle.TLabel",
        ).pack(anchor=tk.W)

        ttk.Separator(self._content_panel, orient=tk.HORIZONTAL).pack(
            fill=tk.X,
            pady=(18, 34),
        )

        ttk.Label(
            self._content_panel,
            text="Chức năng đang phát triển",
            style="Development.TLabel",
        ).pack(anchor=tk.W)
        ttk.Label(
            self._content_panel,
            text=(
                "Giai đoạn 1A chỉ khởi tạo nền tảng giao diện và điều hướng. "
                "Dữ liệu cùng nghiệp vụ của mục này chưa được triển khai."
            ),
            style="Description.TLabel",
            wraplength=720,
            justify=tk.LEFT,
        ).pack(anchor=tk.W, pady=(10, 0))
