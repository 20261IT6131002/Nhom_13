"""Cửa sổ chính và thanh điều hướng của ứng dụng."""

from __future__ import annotations

from collections.abc import Callable
import tkinter as tk
from tkinter import ttk
from typing import Final

from event_manager.account import Account
from event_manager.authorization import AdminAccounts
from event_manager.attendee_service import AttendeeService
from event_manager.dashboard_service import DashboardService
from event_manager.email_service import EmailService
from event_manager.event_service import EventService
from event_manager.expense_service import (
    ExpenseCategoryService,
    ExpenseService,
)
from event_manager.registration_service import RegistrationService
from event_manager.sponsorship_service import SponsorshipService, SponsorService
from event_manager.ui.scroll_panel import ScrollPanel
from event_manager.ui.theme import (
    COLOR_APP_BG,
    COLOR_BORDER,
    COLOR_PRIMARY,
    COLOR_SIDEBAR,
    COLOR_SIDEBAR_ACTIVE,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_WARNING,
    setup_theme,
)
from event_manager.ui.views.account_view import AccountView
from event_manager.ui.views.attendee_view import AttendeeView
from event_manager.ui.views.dashboard_view import DashboardView
from event_manager.ui.views.email_view import EmailView
from event_manager.ui.views.event_view import EventView
from event_manager.ui.views.expense_view import ExpenseView
from event_manager.ui.views.registration_view import RegistrationView
from event_manager.ui.views.sponsorship_view import SponsorshipView
from event_manager.ui.views.venue_view import VenueView
from event_manager.venue_service import VenueService


NAVIGATION_ITEMS: Final[tuple[tuple[str, str], ...]] = (
    ("overview", "Tổng quan"),
    ("events", "Sự kiện"),
    ("venues", "Địa điểm"),
    ("attendees", "Người tham dự"),
    ("registrations", "Đăng ký / Check-in"),
    ("expenses", "Quản lý chi phí"),
    ("sponsors", "Quản lý tài trợ"),
    ("email", "Quản lý email"),
)


class MainWindow(ttk.Frame):
    """Khung giao diện chính chứa điều hướng và vùng nội dung."""

    BACKGROUND: Final[str] = COLOR_APP_BG
    SIDEBAR: Final[str] = COLOR_SIDEBAR
    SIDEBAR_ACTIVE: Final[str] = COLOR_SIDEBAR_ACTIVE
    PRIMARY: Final[str] = COLOR_PRIMARY
    TEXT: Final[str] = COLOR_TEXT_PRIMARY
    MUTED_TEXT: Final[str] = COLOR_TEXT_MUTED
    BORDER: Final[str] = COLOR_BORDER
    WARNING: Final[str] = COLOR_WARNING

    def __init__(
        self,
        master: tk.Misc,
        venue_service: VenueService | None = None,
        event_service: EventService | None = None,
        attendee_service: AttendeeService | None = None,
        registration_service: RegistrationService | None = None,
        expense_service: ExpenseService | None = None,
        expense_category_service: ExpenseCategoryService | None = None,
        service_error: str | None = None,
        *,
        sponsor_service: SponsorService | None = None,
        sponsorship_service: SponsorshipService | None = None,
        email_service: EmailService | None = None,
        dashboard_service: DashboardService | None = None,
        account: Account | None = None,
        account_service: AdminAccounts | None = None,
        on_profile: Callable[[], None] | None = None,
        on_logout: Callable[[], None] | None = None,
        authorize_navigation: Callable[[Callable[[], None]], None] | None = None,
        on_session_error: Callable[[Exception], None] | None = None,
    ) -> None:
        super().__init__(master, style="App.TFrame")
        self._venue_service = venue_service
        self._event_service = event_service
        self._attendee_service = attendee_service
        self._registration_service = registration_service
        self._expense_service = expense_service
        self._expense_category_service = expense_category_service
        self._sponsor_service = sponsor_service
        self._sponsorship_service = sponsorship_service
        self._email_service = email_service
        self._dashboard_service = dashboard_service
        self._service_error = service_error
        self._account = account
        self._account_service = account_service
        self._on_profile = on_profile
        self._on_logout = on_logout
        self._authorize_navigation = authorize_navigation
        self.on_session_error = on_session_error

        self._navigation_buttons: dict[str, ttk.Button] = {}
        self._page_titles = dict(NAVIGATION_ITEMS)
        if account_service is not None and account is not None and account.role == "admin":
            self._page_titles["accounts"] = "Quản lý tài khoản"
        self._content_panel: ttk.Frame
        self._status_var = tk.StringVar()

        self._configure_styles()
        self._build_layout()

        if self._dashboard_service is not None:
            initial_page = "overview"
        elif self._event_service is not None:
            initial_page = "events"
        elif self._venue_service is not None:
            initial_page = "venues"
        elif self._attendee_service is not None:
            initial_page = "attendees"
        elif self._registration_service is not None:
            initial_page = "registrations"
        elif self._expense_service is not None or self._expense_category_service is not None:
            initial_page = "expenses"
        else:
            initial_page = "overview"
        self._show_page(initial_page)

    def _configure_styles(self) -> None:
        """Cấu hình màu sắc và kiểu chữ dùng trong toàn bộ ứng dụng."""
        style = ttk.Style(self)
        setup_theme(style)

    def _build_layout(self) -> None:
        """Tạo sidebar, header, vùng nội dung và thanh trạng thái."""
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        # 1. Sidebar bên trái
        sidebar = ttk.Frame(self, style="Sidebar.TFrame", width=192)
        sidebar.grid(row=0, column=0, rowspan=2, sticky="nsew")
        sidebar.pack_propagate(False)

        brand_panel = ttk.Frame(
            sidebar, style="Sidebar.TFrame", padding=(20, 16)
        )
        brand_panel.pack(fill=tk.X)
        ttk.Label(
            brand_panel, text="NHÓM 13", style="Brand.TLabel"
        ).pack(anchor=tk.W)
        ttk.Label(
            brand_panel,
            text="QUẢN LÝ SỰ KIỆN",
            style="BrandSubtitle.TLabel",
        ).pack(anchor=tk.W, pady=(4, 0))

        if self._account is not None:
            self._build_account_controls(sidebar, self._account)

        self._navigation_panel = ScrollPanel(
            sidebar, style="Sidebar.TFrame", background=COLOR_SIDEBAR,
            padding=(8, 4, 4, 4),
        )
        self._navigation_panel.pack(fill=tk.BOTH, expand=True)

        for page_key, title in self._page_titles.items():
            button = ttk.Button(
                self._navigation_panel.content,
                text=title,
                style="Navigation.TButton",
                padding=(12, 8),
                command=lambda key=page_key: self.show_page(key),
                cursor="hand2",
            )
            button.pack(fill=tk.X, pady=2)
            button.bind("<MouseWheel>", self._navigation_panel.scroll)
            button.bind("<FocusIn>", self._navigation_panel.reveal)
            self._navigation_buttons[page_key] = button
        sidebar.configure(width=max(
            192, 38 + max(button.winfo_reqwidth() for button in self._navigation_buttons.values()),
        ))

        # 2. Vùng làm việc chính
        main_area = ttk.Frame(
            self, style="Content.TFrame", padding=(20, 16, 20, 10)
        )
        main_area.grid(row=0, column=1, sticky="nsew")
        main_area.columnconfigure(0, weight=1)
        main_area.rowconfigure(1, weight=1)

        # Header trên cùng
        header = ttk.Frame(main_area, style="Content.TFrame")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        ttk.Label(
            header,
            text="Hệ thống Quản lý Sự kiện – Nhóm 13",
            style="PageTitle.TLabel",
            font=("Segoe UI Semibold", 16),
        ).pack(anchor=tk.W)
        ttk.Label(
            header,
            text="Quản lý sự kiện, người tham dự và nguồn lực",
            style="PageSubtitle.TLabel",
        ).pack(anchor=tk.W, pady=(2, 0))

        # Container nội dung chính
        self._content_panel = ttk.Frame(main_area, style="Content.TFrame")
        self._content_panel.grid(row=1, column=0, sticky="nsew")
        self._content_panel.columnconfigure(0, weight=1)
        self._content_panel.rowconfigure(0, weight=1)

        # 3. Thanh trạng thái dưới cùng
        status_bar = ttk.Frame(
            self, style="Content.TFrame", padding=(20, 0, 20, 8)
        )
        status_bar.grid(row=1, column=1, sticky="ew")

        if self._service_error:
            status_text = f"Cấu hình chưa hoàn tất: {self._service_error}"
        elif (
            self._venue_service is not None
            or self._event_service is not None
            or self._attendee_service is not None
            or self._registration_service is not None
            or self._expense_service is not None
            or self._expense_category_service is not None
            or self._sponsor_service is not None
            or self._sponsorship_service is not None
            or self._email_service is not None
            or self._dashboard_service is not None
        ):
            status_text = "Sẵn sàng · Đã cấu hình cơ sở dữ liệu MySQL"
        else:
            status_text = "Sẵn sàng · Chưa kết nối cơ sở dữ liệu"

        self._status_var.set(status_text)
        ttk.Label(
            status_bar,
            textvariable=self._status_var,
            style="Status.TLabel",
        ).pack(anchor=tk.W)

    def show_page(self, page_key: str) -> None:
        """Hiển thị màn hình tương ứng với mục điều hướng được chọn."""
        if page_key not in self._page_titles:
            raise ValueError(f"Mục điều hướng không hợp lệ: {page_key}")
        if self._authorize_navigation is not None:
            self._authorize_navigation(lambda: self._show_page(page_key))
        else:
            self._show_page(page_key)

    def _build_account_controls(self, sidebar: ttk.Frame, account: Account) -> None:
        panel = ttk.Frame(sidebar, style="Sidebar.TFrame", padding=(12, 6))
        panel.pack(side="bottom", fill="x")
        name = account.full_name
        if len(name) > 28:
            name = name[:27] + "…"
        ttk.Label(panel, text=name, style="BrandSubtitle.TLabel").pack(anchor="w")
        ttk.Label(
            panel, text="Quản trị viên", style="BrandSubtitle.TLabel",
        ).pack(anchor="w", pady=(2, 4))
        for label, command in (
            ("Tài khoản cá nhân", self._on_profile),
            ("Đăng xuất", self._on_logout),
        ):
            ttk.Button(
                panel, text=label, command=command, style="Navigation.TButton",
                padding=(12, 5),
            ).pack(fill="x")

    def _show_page(self, page_key: str) -> None:

        for key, button in self._navigation_buttons.items():
            style_name = (
                "Selected.Navigation.TButton"
                if key == page_key
                else "Navigation.TButton"
            )
            button.configure(style=style_name)

        for child in self._content_panel.winfo_children():
            child.destroy()

        if page_key == "events":
            self._render_events_page()
        elif page_key == "venues":
            self._render_venues_page()
        elif page_key == "attendees":
            self._render_attendees_page()
        elif page_key == "registrations":
            self._render_registrations_page()
        elif page_key == "expenses":
            self._render_expenses_page()
        elif page_key == "sponsors":
            self._render_sponsors_page()
        elif page_key == "email":
            self._render_email_page()
        elif page_key == "accounts":
            assert self._account is not None and self._account_service is not None
            AccountView(
                self._content_panel, self._account_service,
                self._account.account_id,
            ).pack(fill=tk.BOTH, expand=True)
        else:
            view = DashboardView(
                self._content_panel, self._dashboard_service, self._event_service,
            )
            view.pack(fill=tk.BOTH, expand=True)

    def _render_email_page(self) -> None:
        view = EmailView(
            self._content_panel,
            email_service=self._email_service,
            event_service=self._event_service,
            attendee_service=self._attendee_service,
            registration_service=self._registration_service,
        )
        view.pack(fill=tk.BOTH, expand=True)

    def _render_sponsors_page(self) -> None:
        view = SponsorshipView(
            self._content_panel,
            sponsor_service=self._sponsor_service,
            sponsorship_service=self._sponsorship_service,
            event_service=self._event_service,
        )
        view.pack(fill=tk.BOTH, expand=True)

    def _render_expenses_page(self) -> None:
        """Hiển thị màn hình Quản lý chi phí kết nối với backend."""
        expense_view = ExpenseView(
            self._content_panel,
            expense_service=self._expense_service,
            expense_category_service=self._expense_category_service,
            event_service=self._event_service,
        )
        expense_view.pack(fill=tk.BOTH, expand=True)

    def _render_registrations_page(self) -> None:
        """Hiển thị màn hình Quản lý đăng ký tham dự và check-in."""
        registration_view = RegistrationView(
            self._content_panel,
            registration_service=self._registration_service,
            event_service=self._event_service,
            attendee_service=self._attendee_service,
        )
        registration_view.pack(fill=tk.BOTH, expand=True)

    def _render_attendees_page(self) -> None:
        """Hiển thị màn hình Quản lý người tham dự kết nối với backend."""
        attendee_view = AttendeeView(
            self._content_panel,
            service=self._attendee_service,
        )
        attendee_view.pack(fill=tk.BOTH, expand=True)

    def _render_events_page(self) -> None:
        """Hiển thị màn hình Quản lý sự kiện kết nối với backend."""
        event_view = EventView(
            self._content_panel,
            event_service=self._event_service,
            venue_service=self._venue_service,
        )
        event_view.pack(fill=tk.BOTH, expand=True)

    def _render_venues_page(self) -> None:
        """Hiển thị màn hình Quản lý địa điểm kết nối với backend."""
        venue_view = VenueView(
            self._content_panel,
            service=self._venue_service,
        )
        venue_view.pack(fill=tk.BOTH, expand=True)
