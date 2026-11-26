"""Màn hình quản lý khoản tài trợ và nhà tài trợ."""

from collections.abc import Callable
from datetime import datetime
from decimal import Context, localcontext
import tkinter as tk
from tkinter import messagebox, ttk

from event_manager.event import Event
from event_manager.event_service import EventService
from event_manager.sponsorship import (
    Sponsor,
    SponsorInput,
    Sponsorship,
    SponsorshipInput,
    SponsorshipStatus,
    SponsorshipTotals,
)
from event_manager.sponsorship_service import (
    SponsorshipService, SponsorService,
)
from event_manager.ui.theme import (
    COLOR_APP_BG,
    COLOR_BORDER,
    COLOR_CARD_BG,
    COLOR_PRIMARY,
    COLOR_ROW_SELECTED_BG,
    COLOR_TEXT_PRIMARY,
    FONT_BODY,
    FONT_BODY_BOLD,
)
from event_manager.ui.views.expense_dialog import format_currency
from event_manager.ui.views.sponsorship_dialog import (
    RECEIVED_FORMAT,
    STATUS_LABELS,
    SponsorDialog,
    SponsorshipDialog,
    error_message,
)
from event_manager.ui.worker import run_async


ACTIVITY = ("Tất cả", "Đang hoạt động", "Đã ngừng hoạt động")
STATUS_FILTERS: tuple[SponsorshipStatus | None, ...] = (
    None, "pledged", "received", "cancelled",
)
SPONSOR_COLUMNS = (
    ("order", "STT", 44),
    ("name", "Tên nhà tài trợ", 180),
    ("contact", "Người liên hệ", 130),
    ("email", "Email", 175),
    ("phone", "Điện thoại", 120),
    ("active", "Trạng thái", 155),
)
SPONSORSHIP_COLUMNS = (
    ("order", "STT", 44),
    ("event", "Sự kiện", 200),
    ("sponsor", "Nhà tài trợ", 190),
    ("amount", "Số tiền (VNĐ)", 140),
    ("status", "Trạng thái", 120),
    ("received", "Ngày nhận", 165),
    ("benefits", "Quyền lợi", 180),
)
SponsorshipList = tuple[
    dict[int, Event], dict[int, Sponsor],
    list[Sponsorship], SponsorshipTotals | None,
]


def _display_date(value: datetime | None) -> str:
    return value.strftime(RECEIVED_FORMAT) if value else "—"


def _selected_id(tree: ttk.Treeview) -> int | None:
    selection = tree.selection()
    return int(selection[0]) if selection else None


class SponsorshipView(ttk.Frame):
    def __init__(
        self,
        parent: tk.Misc,
        sponsor_service: SponsorService | None = None,
        sponsorship_service: SponsorshipService | None = None,
        event_service: EventService | None = None,
    ) -> None:
        super().__init__(parent, style="Content.TFrame")
        self._sponsors = sponsor_service
        self._sponsorships = sponsorship_service
        self._events = event_service
        self._event_options: dict[int, Event] = {}
        self._sponsor_options: dict[int, Sponsor] = {}
        self._sponsor_rows: dict[int, Sponsor] = {}
        self._sponsorship_rows: dict[int, Sponsorship] = {}
        self._sponsor_request = 0
        self._sponsorship_request = 0
        self._loading_sponsors = False
        self._loading_sponsorships = False
        self._writing = False

        ttk.Label(self, text="Quản lý tài trợ", style="PageTitle.TLabel").pack(
            anchor="w", pady=(0, 10),
        )
        style = ttk.Style(self)
        style.configure(
            "Sponsorship.TNotebook", background=COLOR_APP_BG, borderwidth=0,
        )
        style.configure(
            "Sponsorship.TNotebook.Tab", background=COLOR_BORDER,
            foreground=COLOR_TEXT_PRIMARY, font=FONT_BODY_BOLD,
            padding=(14, 7),
        )
        style.map(
            "Sponsorship.TNotebook.Tab",
            background=[("selected", COLOR_CARD_BG),
                        ("active", COLOR_ROW_SELECTED_BG)],
            foreground=[("selected", COLOR_PRIMARY)],
        )
        self.notebook = ttk.Notebook(self, style="Sponsorship.TNotebook")
        self.notebook.pack(fill=tk.BOTH, expand=True)
        sponsorship_tab = ttk.Frame(
            self.notebook, padding=10, style="Content.TFrame",
        )
        sponsor_tab = ttk.Frame(
            self.notebook, padding=10, style="Content.TFrame",
        )
        self.notebook.add(sponsorship_tab, text="Khoản tài trợ")
        self.notebook.add(sponsor_tab, text="Nhà tài trợ")
        self._build_sponsorship_tab(sponsorship_tab)
        self._build_sponsor_tab(sponsor_tab)
        self._refresh_after_write()

    def _button(
        self, parent: ttk.Frame, label: str, command: Callable[[], None],
        style: str = "Outline.TButton",
    ) -> ttk.Button:
        button = ttk.Button(
            parent, text=label, command=command, style=style, width=0,
        )
        button.pack(side=tk.LEFT, padx=(0, 6))
        return button

    def _table(
        self, parent: ttk.Frame, columns: tuple[tuple[str, str, int], ...],
    ) -> ttk.Treeview:
        card = ttk.Frame(parent, padding=8, style="Card.TFrame")
        card.pack(fill=tk.BOTH, expand=True)
        card.columnconfigure(0, weight=1)
        card.rowconfigure(0, weight=1)
        tree = ttk.Treeview(
            card, columns=tuple(key for key, _, _ in columns),
            show="headings", selectmode="browse", height=3,
        )
        vertical = ttk.Scrollbar(card, orient="vertical", command=tree.yview)
        horizontal = ttk.Scrollbar(
            card, orient="horizontal", command=tree.xview,
        )
        tree.configure(
            yscrollcommand=vertical.set, xscrollcommand=horizontal.set,
        )
        tree.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        for key, title, width in columns:
            anchor = {"order": "center", "amount": "e"}.get(key, "w")
            tree.heading(key, text=title, anchor=anchor)
            tree.column(
                key, width=width, minwidth=width,
                stretch=key != "order", anchor=anchor,
            )
        return tree

    def _actions(
        self, parent: ttk.Frame, count: tk.StringVar,
    ) -> ttk.Frame:
        footer = ttk.Frame(parent, style="Content.TFrame")
        footer.pack(side=tk.BOTTOM, fill=tk.X)
        ttk.Label(footer, textvariable=count, style="Status.TLabel").pack(
            anchor="w", pady=(5, 2),
        )
        actions = ttk.Frame(footer, style="Content.TFrame")
        actions.pack(fill=tk.X)
        return actions

    def _build_sponsor_tab(self, parent: ttk.Frame) -> None:
        filters = ttk.Frame(parent, padding=8, style="CardInner.TFrame")
        filters.pack(fill=tk.X, pady=(0, 8))
        filters.columnconfigure(0, weight=1)
        ttk.Label(
            filters, text="Tên, người liên hệ, email hoặc điện thoại",
            style="FormLabel.TLabel",
        ).grid(row=0, column=0, sticky="w")
        ttk.Label(filters, text="Trạng thái", style="FormLabel.TLabel").grid(
            row=0, column=1, sticky="w", padx=8,
        )
        self.search_entry = ttk.Entry(filters, width=18, font=FONT_BODY)
        self.search_entry.grid(row=1, column=0, sticky="ew")
        self.search_entry.bind("<Return>", lambda _: self._load_sponsors())
        self.activity_filter = ttk.Combobox(
            filters, values=ACTIVITY, state="readonly", width=19,
            font=FONT_BODY,
        )
        self.activity_filter.current(0)
        self.activity_filter.grid(row=1, column=1, padx=8)
        self.activity_filter.bind("<<ComboboxSelected>>", self._load_sponsors)
        ttk.Button(
            filters, text="Tìm kiếm", style="Outline.TButton",
            command=self._load_sponsors,
        ).grid(row=1, column=2, padx=(0, 6))
        ttk.Button(
            filters, text="Làm mới", style="Outline.TButton",
            command=self._reset_sponsor_filters,
        ).grid(row=1, column=3)
        self.sponsor_count = tk.StringVar(self)
        actions = self._actions(parent, self.sponsor_count)
        self.add_sponsor_button = self._button(
            actions, "Thêm nhà tài trợ", self._open_sponsor, "Primary.TButton",
        )
        self.detail_sponsor_button = self._button(
            actions, "Chi tiết", lambda: self._open_sponsor(read_only=True),
        )
        self.edit_sponsor_button = self._button(
            actions, "Chỉnh sửa", lambda: self._open_sponsor(edit=True),
        )
        self.toggle_sponsor_button = self._button(
            actions, "Ngừng hoạt động", self._toggle_sponsor,
        )
        self.delete_sponsor_button = self._button(
            actions, "Xóa", self._delete_sponsor, "Danger.TButton",
        )
        self.sponsor_tree = self._table(parent, SPONSOR_COLUMNS)
        self.sponsor_tree.bind("<<TreeviewSelect>>", self._sync_actions)

    def _build_sponsorship_tab(self, parent: ttk.Frame) -> None:
        summary = ttk.Frame(parent, padding=(8, 6), style="CardInner.TFrame")
        summary.pack(fill=tk.X, pady=(0, 8))
        self.summary_context = tk.StringVar(
            self, value="Chọn một sự kiện để xem tổng.",
        )
        context_label = ttk.Label(
            summary, textvariable=self.summary_context,
            style="CardTitle.TLabel", wraplength=540,
        )
        context_label.grid(row=0, column=0, columnspan=3, sticky="ew", padx=4)
        self.summary_values = tuple(
            tk.StringVar(self, value="—") for _ in range(3)
        )
        value_labels = []
        for column, (label, value) in enumerate(zip(
            ("Tổng cam kết", "Tổng thực nhận", "Cam kết chưa nhận"),
            self.summary_values,
        )):
            summary.columnconfigure(column, weight=1, uniform="summary")
            ttk.Label(summary, text=label, style="CardCount.TLabel").grid(
                row=1, column=column, sticky="w", padx=4, pady=(4, 0),
            )
            value_label = ttk.Label(
                summary, textvariable=value, style="CardTitle.TLabel",
                wraplength=160,
            )
            value_label.grid(row=2, column=column, sticky="w", padx=4)
            value_labels.append(value_label)

        def wrap_summary(event: tk.Event) -> None:
            context_label.configure(wraplength=max(1, event.width - 24))
            for label in value_labels:
                label.configure(wraplength=max(1, (event.width - 40) // 3))

        summary.bind("<Configure>", wrap_summary)
        filters = ttk.Frame(parent, padding=8, style="CardInner.TFrame")
        filters.pack(fill=tk.X, pady=(0, 8))
        self.event_filter = self._filter(filters, "Sự kiện", 0, ("Tất cả",))
        self.sponsor_filter = self._filter(
            filters, "Nhà tài trợ", 1, ("Tất cả",),
        )
        self.status_filter = self._filter(
            filters, "Trạng thái", 2, ("Tất cả", *STATUS_LABELS.values()),
        )
        ttk.Button(
            filters, text="Làm mới", style="Outline.TButton",
            command=self._reset_sponsorship_filters,
        ).grid(row=1, column=3, padx=(5, 0))
        self.sponsorship_count = tk.StringVar(self)
        actions = self._actions(parent, self.sponsorship_count)
        self.add_sponsorship_button = self._button(
            actions, "Thêm khoản tài trợ", self._open_sponsorship,
            "Primary.TButton",
        )
        self.detail_sponsorship_button = self._button(
            actions, "Chi tiết",
            lambda: self._open_sponsorship(read_only=True),
        )
        self.edit_sponsorship_button = self._button(
            actions, "Chỉnh sửa", lambda: self._open_sponsorship(edit=True),
        )
        self.receive_button = self._button(
            actions, "Xác nhận đã nhận",
            lambda: self._open_sponsorship(receive=True),
        )
        self.cancel_button = self._button(
            actions, "Hủy tài trợ", self._cancel_sponsorship,
        )
        self.delete_sponsorship_button = self._button(
            actions, "Xóa", self._delete_sponsorship, "Danger.TButton",
        )
        self.sponsorship_tree = self._table(parent, SPONSORSHIP_COLUMNS)
        self.sponsorship_tree.bind("<<TreeviewSelect>>", self._sync_actions)

    def _filter(
        self, parent: ttk.Frame, label: str, column: int,
        values: tuple[str, ...],
    ) -> ttk.Combobox:
        parent.columnconfigure(column, weight=1)
        ttk.Label(parent, text=label, style="FormLabel.TLabel").grid(
            row=0, column=column, sticky="w", padx=(0, 5),
        )
        combo = ttk.Combobox(
            parent, values=values, state="readonly", width=12, font=FONT_BODY,
        )
        combo.current(0)
        combo.grid(row=1, column=column, sticky="ew", padx=(0, 5))
        combo.bind("<<ComboboxSelected>>", self._load_sponsorships)
        return combo

    def _filter_id(
        self, widget: ttk.Combobox, ids: dict[int, Event] | dict[int, Sponsor],
    ) -> int | None:
        index = widget.current() - 1
        if 0 <= index < len(ids):
            return tuple(ids)[index]
        return None

    def _reset_sponsor_filters(self) -> None:
        self.search_entry.delete(0, tk.END)
        self.activity_filter.current(0)
        self._load_sponsors()

    def _reset_sponsorship_filters(self) -> None:
        for combo in (
            self.event_filter, self.sponsor_filter, self.status_filter,
        ):
            combo.current(0)
        self._load_sponsorships()

    def _refresh_after_write(self) -> None:
        self._load_sponsors()
        self._load_sponsorships()

    def _load_sponsors(self, _event: tk.Event | None = None) -> None:
        service = self._sponsors
        if service is None:
            self.sponsor_count.set("Chưa kết nối cơ sở dữ liệu.")
            self._sync_actions()
            return
        self._sponsor_request += 1
        request = self._sponsor_request
        self._loading_sponsors = True
        self.sponsor_count.set("Đang tải nhà tài trợ…")
        self._sync_actions()
        search = self.search_entry.get()
        active = (None, True, False)[max(0, self.activity_filter.current())]

        def loaded(rows: list[Sponsor]) -> None:
            if request != self._sponsor_request:
                return
            self._loading_sponsors = False
            self._render_sponsors(rows)
            self._sync_actions()

        def failed(error: Exception) -> None:
            if request != self._sponsor_request:
                return
            self._loading_sponsors = False
            self._render_sponsors([])
            self.sponsor_count.set("Không thể tải nhà tài trợ.")
            self._sync_actions()
            self._show_error(error, "Không thể tải nhà tài trợ")

        run_async(
            self, lambda: service.list_sponsors(search, active),
            loaded, failed,
        )

    def _load_sponsorships(self, _event: tk.Event | None = None) -> None:
        service, sponsors, events = (
            self._sponsorships, self._sponsors, self._events,
        )
        if service is None or sponsors is None or events is None:
            self.sponsorship_count.set("Chưa kết nối cơ sở dữ liệu.")
            self._sync_actions()
            return
        self._sponsorship_request += 1
        request = self._sponsorship_request
        self._loading_sponsorships = True
        self.sponsorship_count.set("Đang tải khoản tài trợ…")
        self._render_summary("Đang tải tổng tài trợ…")
        self._sync_actions()
        event_id = self._filter_id(self.event_filter, self._event_options)
        sponsor_id = self._filter_id(
            self.sponsor_filter, self._sponsor_options,
        )
        status = STATUS_FILTERS[max(0, self.status_filter.current())]

        def task() -> SponsorshipList:
            event_options = {
                event.event_id: event for event in events.list_events()
            }
            sponsor_options = {
                sponsor.sponsor_id: sponsor
                for sponsor in sponsors.list_sponsors()
            }
            # Bộ lọc có thể trỏ đến mục vừa bị xóa ở một phiên khác.
            selected_event = event_id if event_id in event_options else None
            selected_sponsor = (
                sponsor_id if sponsor_id in sponsor_options else None
            )
            rows = service.list_sponsorships(
                selected_event, selected_sponsor, status,
            )
            totals = (
                service.totals_for_event(selected_event)
                if selected_event is not None else None
            )
            return event_options, sponsor_options, rows, totals

        def loaded(result: SponsorshipList) -> None:
            if request != self._sponsorship_request:
                return
            self._loading_sponsorships = False
            self._event_options, self._sponsor_options, rows, totals = result
            self._set_filter_options(
                self.event_filter,
                {key: e.title for key, e in self._event_options.items()},
                event_id,
            )
            self._set_filter_options(
                self.sponsor_filter,
                {key: s.name for key, s in self._sponsor_options.items()},
                sponsor_id,
            )
            self._render_sponsorships(rows)
            event = self._event_options.get(event_id)
            context = (
                f"Tổng toàn sự kiện · {event.title}" if event
                else "Chọn một sự kiện để xem tổng."
            )
            self._render_summary(context, totals)
            self._sync_actions()

        def failed(error: Exception) -> None:
            if request != self._sponsorship_request:
                return
            self._loading_sponsorships = False
            self._render_sponsorships([])
            self.sponsorship_count.set("Không thể tải khoản tài trợ.")
            self._render_summary("Không thể tải tổng tài trợ.")
            self._sync_actions()
            self._show_error(error, "Không thể tải khoản tài trợ")

        run_async(self, task, loaded, failed)

    def _set_filter_options(
        self, widget: ttk.Combobox, options: dict[int, str],
        item_id: int | None,
    ) -> None:
        labels = (f"{name} [#{key}]" for key, name in options.items())
        widget.configure(values=("Tất cả", *labels))
        index = tuple(options).index(item_id) + 1 if item_id in options else 0
        widget.current(index)

    def _render_summary(
        self, context: str, totals: SponsorshipTotals | None = None,
    ) -> None:
        self.summary_context.set(context)
        if totals is None:
            values = ("—", "—", "—")
        else:
            # SUM của MySQL có thể rộng hơn DECIMAL(15, 2) của từng dòng.
            with localcontext(Context(prec=65)):
                outstanding = totals.committed - totals.received
            values = tuple(format_currency(value) for value in (
                totals.committed, totals.received, outstanding,
            ))
        for variable, value in zip(self.summary_values, values):
            variable.set(value)

    def _render_sponsors(self, rows: list[Sponsor]) -> None:
        self.sponsor_tree.delete(*self.sponsor_tree.get_children())
        self._sponsor_rows = {s.sponsor_id: s for s in rows}
        for index, sponsor in enumerate(rows, 1):
            self.sponsor_tree.insert(
                "", tk.END, iid=str(sponsor.sponsor_id),
                values=(
                    index, sponsor.name, sponsor.contact_person or "—",
                    sponsor.email or "—", sponsor.phone or "—",
                    ACTIVITY[1 if sponsor.is_active else 2],
                ),
            )
        self.sponsor_count.set(
            f"Tổng số: {len(rows)} nhà tài trợ" if rows
            else "Không có nhà tài trợ."
        )

    def _render_sponsorships(self, rows: list[Sponsorship]) -> None:
        self.sponsorship_tree.delete(*self.sponsorship_tree.get_children())
        self._sponsorship_rows = {row.sponsorship_id: row for row in rows}
        for index, row in enumerate(rows, 1):
            event = self._event_options.get(row.event_id)
            sponsor = self._sponsor_options.get(row.sponsor_id)
            benefits = " ".join(row.benefits.split()) if row.benefits else "—"
            self.sponsorship_tree.insert(
                "", tk.END, iid=str(row.sponsorship_id),
                values=(
                    index, event.title if event else "—",
                    sponsor.name if sponsor else "—",
                    f"{row.amount:,.2f}", STATUS_LABELS[row.status],
                    _display_date(row.received_at), benefits,
                ),
            )
        self.sponsorship_count.set(
            f"Tổng số: {len(rows)} khoản tài trợ" if rows
            else "Không có khoản tài trợ."
        )

    def _sync_actions(self, _event: tk.Event | None = None) -> None:
        sponsor = self._sponsor_rows.get(_selected_id(self.sponsor_tree))
        item = self._sponsorship_rows.get(_selected_id(self.sponsorship_tree))
        event = self._event_options.get(item.event_id) if item else None
        sponsors_ready = (
            self._sponsors is not None and not self._loading_sponsors
        )
        rows_ready = (
            self._sponsorships is not None and not self._loading_sponsorships
        )
        can_view_sponsor = sponsors_ready and sponsor is not None
        can_edit_sponsor = can_view_sponsor and not self._writing
        can_edit = (
            rows_ready and not self._writing
            and event is not None and event.status != "cancelled"
        )
        pledged = bool(can_edit and item and item.status == "pledged")
        self.toggle_sponsor_button.configure(
            text=("Kích hoạt lại" if sponsor and not sponsor.is_active
                  else "Ngừng hoạt động"),
        )
        has_options = (
            any(e.status != "cancelled" for e in self._event_options.values())
            and any(s.is_active for s in self._sponsor_options.values())
        )
        for button, enabled in (
            (self.add_sponsor_button, sponsors_ready and not self._writing),
            (self.detail_sponsor_button, can_view_sponsor),
            (self.edit_sponsor_button, can_edit_sponsor),
            (self.toggle_sponsor_button, can_edit_sponsor),
            (self.delete_sponsor_button, can_edit_sponsor),
            (self.add_sponsorship_button,
             rows_ready and has_options and not self._writing),
            (self.detail_sponsorship_button, rows_ready and item is not None),
            (self.edit_sponsorship_button, can_edit),
            (self.receive_button, pledged),
            (self.cancel_button, pledged),
            (self.delete_sponsorship_button, pledged),
        ):
            button.configure(state="normal" if enabled else "disabled")

    def _open_sponsor(
        self, *, edit: bool = False, read_only: bool = False,
    ) -> None:
        if self._sponsors is not None:
            sponsor = self._sponsor_rows.get(_selected_id(self.sponsor_tree))
            SponsorDialog(
                self, self._sponsors, self._refresh_after_write,
                sponsor if edit or read_only else None, read_only=read_only,
            )

    def _open_sponsorship(
        self, *, edit: bool = False, read_only: bool = False,
        receive: bool = False,
    ) -> None:
        if self._sponsorships is not None:
            selection = _selected_id(self.sponsorship_tree)
            item = self._sponsorship_rows.get(selection)
            SponsorshipDialog(
                self, self._sponsorships, self._event_options,
                self._sponsor_options, self._refresh_after_write,
                item if edit or read_only or receive else None,
                read_only=read_only, receive=receive,
                event_id=self._filter_id(
                    self.event_filter, self._event_options,
                ),
                sponsor_id=self._filter_id(
                    self.sponsor_filter, self._sponsor_options,
                ),
            )

    def _show_error(self, error: Exception, operation: str) -> None:
        messagebox.showerror(
            "Quản lý tài trợ", error_message(error, operation), parent=self,
        )

    def _mutate(self, task: Callable[[], object], operation: str) -> None:
        if self._writing:
            return
        self._writing = True
        self._sync_actions()

        def saved(_value: object) -> None:
            self._writing = False
            self._refresh_after_write()

        def failed(error: Exception) -> None:
            self._writing = False
            self._sync_actions()
            self._show_error(error, operation)

        run_async(self, task, saved, failed, track_write=True)

    def _toggle_sponsor(self) -> None:
        service = self._sponsors
        sponsor = self._sponsor_rows.get(_selected_id(self.sponsor_tree))
        if service is None or sponsor is None:
            return
        action = "Ngừng hoạt động" if sponsor.is_active else "Kích hoạt lại"
        if not messagebox.askyesno(
            action, f"{action} nhà tài trợ “{sponsor.name}”?", parent=self,
        ):
            return
        data = SponsorInput(
            name=sponsor.name, contact_person=sponsor.contact_person,
            email=sponsor.email, phone=sponsor.phone, address=sponsor.address,
            notes=sponsor.notes, is_active=not sponsor.is_active,
        )
        self._mutate(
            lambda: service.update_sponsor(sponsor.sponsor_id, data),
            "Không thể cập nhật nhà tài trợ",
        )

    def _delete_sponsor(self) -> None:
        service = self._sponsors
        sponsor = self._sponsor_rows.get(_selected_id(self.sponsor_tree))
        if service and sponsor and messagebox.askyesno(
            "Xác nhận xóa nhà tài trợ", f"Xóa nhà tài trợ “{sponsor.name}”?",
            parent=self,
        ):
            self._mutate(
                lambda: service.delete_sponsor(sponsor.sponsor_id),
                "Không thể xóa nhà tài trợ",
            )

    def _cancel_sponsorship(self) -> None:
        service = self._sponsorships
        item = self._sponsorship_rows.get(_selected_id(self.sponsorship_tree))
        if service and item and messagebox.askyesno(
            "Xác nhận hủy tài trợ",
            f"Hủy khoản tài trợ {format_currency(item.amount)}? "
            "Sau khi hủy, chỉ có thể sửa quyền lợi và ghi chú.",
            parent=self,
        ):
            data = SponsorshipInput(
                item.event_id, item.sponsor_id, item.amount,
                status="cancelled",
                benefits=item.benefits, notes=item.notes,
            )
            self._mutate(
                lambda: service.update_sponsorship(item.sponsorship_id, data),
                "Không thể hủy khoản tài trợ",
            )

    def _delete_sponsorship(self) -> None:
        service = self._sponsorships
        item = self._sponsorship_rows.get(_selected_id(self.sponsorship_tree))
        if service and item and messagebox.askyesno(
            "Xác nhận xóa khoản tài trợ",
            f"Xóa khoản tài trợ {format_currency(item.amount)}?", parent=self,
        ):
            self._mutate(
                lambda: service.delete_sponsorship(item.sponsorship_id),
                "Không thể xóa khoản tài trợ",
            )
