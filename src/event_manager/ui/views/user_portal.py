"""Trang chủ, khám phá sự kiện và đăng ký cá nhân trong phiên User."""

import tkinter as tk
from tkinter import messagebox, ttk

from event_manager.event import EventError
from event_manager.registration import RegistrationError
from event_manager.user_event_repository import PublicEvent
from event_manager.user_event_service import UserEventService, UserHomeData
from event_manager.ui.worker import run_async


PAGES = {
    "home": "Trang chủ", "discover": "Khám phá sự kiện",
    "mine": "Sự kiện của tôi", "history": "Lịch sử tham gia",
}
REGISTRATION = {
    None: "Chưa đăng ký", "registered": "Đã đăng ký", "cancelled": "Đã hủy",
    "attended": "Đã tham gia", "absent": "Vắng mặt",
}
EVENT_PHASE = {
    "upcoming": "Sắp diễn ra", "running": "Đang diễn ra",
    "ended": "Đã kết thúc", "completed": "Đã kết thúc",
    "cancelled": "Sự kiện đã hủy", "draft": "Đang chuẩn bị",
}
PERIODS = {"Mọi thời gian": None, "7 ngày tới": 7, "30 ngày tới": 30}


def _time(value):
    return value.strftime("%d/%m/%Y %H:%M")


class UserHome(ttk.Frame):
    def __init__(
        self, master, full_name, profile, password, logout,
        service: UserEventService, *, on_session_error=None,
    ) -> None:
        super().__init__(master, style="App.TFrame")
        self._full_name = full_name
        self._service = service
        self.on_session_error = on_session_error
        self._version = 0
        self._busy = False
        self._search = ""
        self._period = "Mọi thời gian"
        self._rows = {}
        self._loader = None
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        sidebar = ttk.Frame(self, style="Sidebar.TFrame", padding=(12, 18))
        sidebar.grid(row=0, column=0, sticky="ns")
        ttk.Label(sidebar, text="NHÓM 13", style="Brand.TLabel").pack(anchor="w")
        ttk.Label(
            sidebar, text="Cổng người tham gia", style="BrandSubtitle.TLabel",
        ).pack(anchor="w", pady=(2, 16))
        self.navigation = {
            page: self._sidebar_button(sidebar, title, lambda p=page: self.show(p))
            for page, title in PAGES.items()
        }
        self.buttons = {
            "Tài khoản cá nhân": self._sidebar_button(
                sidebar, "Tài khoản cá nhân", profile,
            ),
            "Đăng xuất": self._sidebar_button(
                sidebar, "Đăng xuất", logout, side="bottom",
            ),
        }

        body = ttk.Frame(self, style="Content.TFrame", padding=(20, 14))
        body.grid(row=0, column=1, sticky="nsew")
        header = ttk.Frame(body, style="Content.TFrame")
        header.pack(fill="x", pady=(0, 8))
        self.buttons["Đổi mật khẩu"] = ttk.Button(
            header, text="Đổi mật khẩu", command=password, style="Outline.TButton",
        )
        self.buttons["Đổi mật khẩu"].pack(side="right")
        self.heading = ttk.Label(header, style="PageTitle.TLabel", wraplength=510)
        self.heading.pack(side="left", anchor="w")
        footer = ttk.Frame(body, style="Content.TFrame")
        footer.pack(side="bottom", fill="x", pady=(8, 0))
        self.refresh_button = ttk.Button(
            footer, text="Làm mới", command=self._refresh, style="Outline.TButton",
        )
        self.refresh_button.pack(side="right")
        self.status = ttk.Label(footer, style="Status.TLabel", wraplength=490)
        self.status.pack(side="left", fill="x", expand=True)
        self.content = ttk.Frame(body, style="Content.TFrame")
        self.content.pack(fill="both", expand=True)
        self.show("home")

    @staticmethod
    def _sidebar_button(parent, text, command, side="top"):
        button = ttk.Button(
            parent, text=text, command=command, style="Navigation.TButton",
        )
        button.pack(side=side, fill="x", pady=2)
        return button

    def _clear(self):
        for widget in self.content.winfo_children():
            widget.destroy()

    def show(self, page, notice=""):
        if self._busy:
            return
        self.page = page
        self.heading.configure(text=(
            f"Xin chào, {self._full_name}" if page == "home" else PAGES[page]
        ))
        for key, button in self.navigation.items():
            button.configure(style=(
                "Selected.Navigation.TButton" if key == page else "Navigation.TButton"
            ))
        if page == "home":
            self._loader = lambda notice: self._load(
                self._service.get_home, self._home, notice,
            )
        elif page == "discover":
            self._loader = self._discover
        else:
            self._loader = lambda notice: self._load(
                self._service.list_my_registrations, self._registrations, notice,
            )
        self._loader(notice)

    def _refresh(self):
        if self._loader is not None and not self._busy:
            self._loader("")

    def _load(self, operation, display, notice="", *, keep=False):
        self._version += 1
        version = self._version
        if not keep:
            self._clear()
        self.status.configure(text="Đang tải dữ liệu…")

        def loaded(result):
            if version == self._version:
                self.status.configure(text=notice)
                display(result)

        def failed(error):
            if version == self._version:
                if keep:
                    self._show_public_rows([])
                self.status.configure(text=" ".join(filter(None, (
                    notice, self._error(error, "Không thể tải dữ liệu. Hãy thử lại."),
                ))))

        run_async(self, operation, loaded, failed)

    @staticmethod
    def _error(error, fallback):
        if isinstance(error, (EventError, RegistrationError)):
            return str(error)
        return fallback

    def _table(self, columns):
        frame = ttk.Frame(self.content, style="Card.TFrame")
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            frame, columns=tuple(range(len(columns))), show="headings",
            selectmode="browse", height=5,
        )
        self.tree.grid(row=0, column=0, sticky="nsew")
        for index, (title, width) in enumerate(columns):
            self.tree.heading(index, text=title)
            self.tree.column(index, width=width, minwidth=width, stretch=index == 0)
        vertical = ttk.Scrollbar(frame, command=self.tree.yview)
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=self.tree.xview)
        horizontal.grid(row=1, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.tree.bind("<Double-1>", lambda _: self._open_selected())

    def _action(self, text, action, *, primary=False):
        button = ttk.Button(
            self.content, text=text, command=action,
            style="Primary.TButton" if primary else "Outline.TButton",
        )
        button.pack(side="bottom", anchor="e", pady=(7, 0))
        return button

    def _home(self, result: UserHomeData):
        self._clear()
        cards = ttk.Frame(self.content, style="Content.TFrame")
        cards.pack(fill="x", pady=(0, 12))
        for index, (label, count) in enumerate((
            ("Đã đăng ký", result.registered), ("Sắp diễn ra", result.upcoming),
            ("Đã tham gia", result.attended),
        )):
            cards.columnconfigure(index, weight=1, uniform="counts")
            card = ttk.Frame(cards, style="Card.TFrame", padding=10)
            card.grid(row=0, column=index, sticky="ew", padx=(0, 5))
            ttk.Label(card, text=label, style="CardCount.TLabel").pack(anchor="w")
            ttk.Label(card, text=str(count), style="CardTitle.TLabel").pack(anchor="w")
        ttk.Label(
            self.content, text="Đếm theo trạng thái đăng ký của bạn.",
            style="PageSubtitle.TLabel",
        ).pack(anchor="w", pady=(0, 7))
        links = ttk.Frame(self.content, style="Content.TFrame")
        links.pack(side="bottom", fill="x", pady=(8, 0))
        for page in ("discover", "mine"):
            ttk.Button(
                links, text=PAGES[page], command=lambda p=page: self.show(p),
                style="Primary.TButton" if page == "discover" else "Outline.TButton",
            ).pack(side="left", padx=(0, 7))
        ttk.Label(
            self.content, text="Sự kiện công khai sắp tới", style="PageSubtitle.TLabel",
        ).pack(anchor="w", pady=(0, 4))
        self._public_table()
        self._show_public_rows(result.events)

    def _discover(self, notice):
        self._clear()
        filters = ttk.Frame(self.content, style="Content.TFrame")
        filters.pack(fill="x", pady=(0, 8))
        self.search = ttk.Entry(filters)
        self.search.insert(0, self._search)
        self.search.pack(side="left", fill="x", expand=True, padx=(0, 7))
        self.search.bind("<Return>", lambda _: self._filter())
        self.period = ttk.Combobox(filters, state="readonly", values=tuple(PERIODS), width=16)
        self.period.set(self._period)
        self.period.pack(side="left", padx=(0, 7))
        self.period.bind("<<ComboboxSelected>>", lambda _: self._filter())
        self.search_button = ttk.Button(filters, text="Tìm theo tên", command=self._filter)
        self.search_button.pack(side="right")
        self.detail_button = self._action("Xem chi tiết", self._open_selected)
        self._public_table()
        self._filter(notice)

    def _filter(self, notice=""):
        self._search, self._period = self.search.get(), self.period.get()
        search, days = self._search, PERIODS[self._period]
        query = self._service.list_public_events
        self._load(lambda: query(search, days=days), self._show_public_rows, notice, keep=True)

    def _public_table(self):
        self._table((("Sự kiện", 220), ("Bắt đầu", 125), ("Địa điểm", 135), ("Chỗ", 80)))

    def _show_public_rows(self, rows):
        self._rows = {str(item.event_id): item for item in rows}
        self.tree.delete(*self.tree.get_children())
        for key, item in self._rows.items():
            self.tree.insert("", "end", iid=key, values=(
                item.title, _time(item.start_at), item.venue_name,
                f"Còn {item.remaining}" if item.remaining else "Đã hết chỗ",
            ))
        if not rows and not self.status.cget("text"):
            self.status.configure(text="Không có sự kiện phù hợp.")

    def _registrations(self, rows):
        self._clear()
        rows = [row for row in rows if row.is_current == (self.page == "mine")]
        self._rows = {str(item.registration_id): item for item in rows}
        self.detail_button = self._action("Xem chi tiết", self._open_selected)
        self._table((("Sự kiện", 210), ("Bắt đầu", 125), ("Lịch sự kiện", 125),
                     ("Đăng ký", 110)))
        for key, item in self._rows.items():
            self.tree.insert("", "end", iid=key, values=(
                item.title, _time(item.start_at), EVENT_PHASE[item.event_phase],
                REGISTRATION[item.registration_status],
            ))
        if not rows and not self.status.cget("text"):
            self.status.configure(text="Chưa có đăng ký trong mục này.")

    def _open_selected(self):
        selection = self.tree.selection()
        if not selection or self._busy:
            return
        row = self._rows[selection[0]]
        origin = self.page
        if isinstance(row, PublicEvent):
            get, item_id = self._service.get_public_event, row.event_id
        else:
            get, item_id = self._service.get_my_registration, row.registration_id
        self._loader = lambda notice: self._load(
            lambda: get(item_id), lambda item: self._detail(item, origin), notice,
        )
        self._loader("")

    def _detail(self, item, origin):
        self._clear()
        self._action("Quay lại", lambda: self.show(origin))
        self.heading.configure(text="Chi tiết sự kiện")
        fields = (
            item.title, f"{_time(item.start_at)} – {_time(item.end_at)}",
            f"{item.venue_name} · {item.venue_address}",
            REGISTRATION[item.registration_status],
        )
        if isinstance(item, PublicEvent):
            fields += (
                f"Sức chứa {item.capacity} · "
                + (f"Còn {item.remaining} chỗ" if item.remaining else "Đã hết chỗ"),
                "Số chỗ có thể thay đổi trước khi bạn xác nhận đăng ký.",
                item.description or "",
            )
            active = item.registration_status in (None, "cancelled") and item.remaining > 0
            text = "Đăng ký lại" if item.registration_status == "cancelled" else "Đăng ký"
            self.booking_button = self._action(text, lambda: self._mutate(item), primary=True)
            if not active:
                self.booking_button.state(["disabled"])
        else:
            fields += (EVENT_PHASE[item.event_phase], f"Ngày đăng ký · {_time(item.registered_at)}")
            if item.check_in_at is not None:
                fields += (f"Check-in của bạn · {_time(item.check_in_at)}",)
            if item.can_cancel:
                self.booking_button = self._action(
                    "Hủy đăng ký", lambda: self._mutate(item),
                )
        panel = ttk.Frame(self.content, style="Card.TFrame")
        panel.pack(fill="both", expand=True)
        text = tk.Text(
            panel, wrap="word", font=("Segoe UI", 11), borderwidth=0,
            padx=12, pady=12, foreground="#0F172A", background="#FFFFFF",
        )
        bar = ttk.Scrollbar(panel, command=text.yview)
        bar.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        text.configure(yscrollcommand=bar.set)
        text.insert("1.0", "\n\n".join(fields))
        text.configure(state="disabled")
        self.detail_text = text

    def _mutate(self, item):
        if self._busy:
            return
        if isinstance(item, PublicEvent):
            action = "Đăng ký lại" if item.registration_status == "cancelled" else "Đăng ký"
            operation, item_id = self._service.register_for_event, item.event_id
            destination = "mine"
        else:
            action = "Hủy đăng ký"
            operation, item_id = self._service.cancel_my_registration, item.registration_id
            destination = "history"
        self._busy = True
        self.booking_button.state(["disabled"])
        confirmed = messagebox.askyesno(
            f"Xác nhận {action.lower()}", f"{action} sự kiện “{item.title}”?",
            parent=self,
        )
        if not self.winfo_exists():
            return
        if not confirmed:
            self._busy = False
            self.booking_button.state(["!disabled"])
            return
        self.status.configure(text=f"Đang {action.lower()}…")

        def saved(_registration_id):
            self._busy = False
            self.show(destination, f"{action} thành công.")

        def failed(error):
            self._busy = False
            self._loader(self._error(error, "Không thể cập nhật đăng ký. Hãy thử lại."))

        run_async(self, lambda: operation(item_id), saved, failed, track_write=True)
