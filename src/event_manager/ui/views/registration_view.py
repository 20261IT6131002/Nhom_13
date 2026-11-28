"""Màn hình quản lý đăng ký tham dự và check-in."""

from __future__ import annotations

from collections.abc import Callable
from itertools import islice

from event_manager.auth_service import SESSION_ACCESS_ERRORS

import tkinter as tk
from tkinter import ttk, messagebox
from typing import Final

from event_manager.attendee import Attendee
from event_manager.attendee_service import AttendeeService
from event_manager.database import DatabaseError
from event_manager.event import Event
from event_manager.event_service import EventService
from event_manager.registration import (
    Registration,
    RegistrationCapacityError,
    RegistrationDuplicateError,
    RegistrationError,
    RegistrationNotFoundError,
    RegistrationStatus,
    RegistrationStatusError,
    RegistrationValidationError,
    RegistrationWindowError,
)
from event_manager.registration_service import RegistrationService
from event_manager.ui.theme import (
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_PAGE_SUBTITLE,
    FONT_PAGE_TITLE,
    FONT_SECTION,
    FONT_SMALL,
)
from event_manager.ui.views.registration_dialog import (
    REGISTRATION_STATUS_DISPLAY,
    RegistrationDetailDialog,
    RegistrationDialog,
)
from event_manager.ui.worker import run_async


FILTER_ALL_EVENTS: Final[str] = "Tất cả sự kiện"
FILTER_ALL_ATTENDEES: Final[str] = "Tất cả người tham dự"
FILTER_ALL_STATUSES: Final[str] = "Tất cả trạng thái"
FILTER_ALL: Final[str] = FILTER_ALL_STATUSES
ROWS_PER_BATCH = 500

STATUS_FILTER_OPTIONS: Final[tuple[str, ...]] = (
    FILTER_ALL_STATUSES,
    "Đã đăng ký",
    "Đã tham dự",
    "Đã hủy",
    "Vắng mặt",
)

STATUS_MAP_FROM_DISPLAY: Final[dict[str, RegistrationStatus]] = {
    "Đã đăng ký": "registered",
    "Đã tham dự": "attended",
    "Đã hủy": "cancelled",
    "Vắng mặt": "absent",
}


class RegistrationView(ttk.Frame):
    """Giao diện quản lý đăng ký và check-in sự kiện."""

    def __init__(
        self,
        parent: tk.Misc,
        registration_service: RegistrationService | None = None,
        event_service: EventService | None = None,
        attendee_service: AttendeeService | None = None,
    ) -> None:
        super().__init__(parent, style="Content.TFrame")
        self._registration_service = registration_service
        self._event_service = event_service
        self._attendee_service = attendee_service

        self._registrations_by_id: dict[int, Registration] = {}
        self._events_by_id: dict[int, Event] = {}
        self._attendees_by_id: dict[int, Attendee] = {}
        self._selected_registration: Registration | None = None
        self._is_loading = False
        self._render_job: str | None = None
        self._load_request: tuple[int | None, int | None, str | None] | None = (
            None
        )

        # Biến lọc và đếm
        self._event_filter_var = tk.StringVar(value=FILTER_ALL_EVENTS)
        self._attendee_filter_var = tk.StringVar(value=FILTER_ALL_ATTENDEES)
        self._status_filter_var = tk.StringVar(value=FILTER_ALL_STATUSES)
        self._count_var = tk.StringVar(value="Đang tải dữ liệu...")

        self._build_ui()
        if self._registration_service is not None:
            self.refresh()
        else:
            self._count_var.set("Chưa kết nối cơ sở dữ liệu. Hãy kiểm tra cấu hình .env.")

    def _build_ui(self) -> None:
        """Xây dựng header, bộ lọc, bảng đăng ký và thanh tác vụ."""
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        # 1. Header
        header_frame = ttk.Frame(self, style="Content.TFrame")
        header_frame.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        header_frame.columnconfigure(0, weight=1)

        title_box = ttk.Frame(header_frame, style="Content.TFrame")
        title_box.grid(row=0, column=0, sticky="w")
        ttk.Label(
            title_box,
            text="Quản lý đăng ký tham dự",
            style="PageTitle.TLabel",
        ).pack(anchor=tk.W)
        ttk.Label(
            title_box,
            text="Xem danh sách, tiếp nhận đăng ký tham dự sự kiện và thực hiện check-in.",
            style="PageSubtitle.TLabel",
        ).pack(anchor=tk.W, pady=(4, 0))

        self._btn_add = ttk.Button(
            header_frame,
            text="+ Đăng ký tham dự",
            style="Primary.TButton",
            command=self._on_add,
            cursor="hand2",
        )
        self._btn_add.grid(row=0, column=1, sticky="e")

        # 2. Card Bộ lọc
        filter_card = ttk.Frame(self, style="Card.TFrame", padding=(18, 14))
        filter_card.grid(row=1, column=0, sticky="ew", pady=(0, 16))
        filter_card.columnconfigure(0, weight=1)
        filter_card.columnconfigure(1, weight=1)
        filter_card.columnconfigure(2, weight=1)

        # Lọc theo Sự kiện
        event_filter_box = ttk.Frame(filter_card, style="CardInner.TFrame")
        event_filter_box.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        ttk.Label(
            event_filter_box,
            text="Sự kiện:",
            style="CardTitle.TLabel",
            font=FONT_BODY_BOLD,
        ).pack(anchor=tk.W)
        self._event_combo = ttk.Combobox(
            event_filter_box,
            textvariable=self._event_filter_var,
            state="readonly",
            width=12,
            font=FONT_BODY,
        )
        self._event_combo.pack(fill=tk.X, pady=(4, 0))
        self._event_combo.bind("<<ComboboxSelected>>", lambda _: self._on_search())

        # Lọc theo Người tham dự
        att_filter_box = ttk.Frame(filter_card, style="CardInner.TFrame")
        att_filter_box.grid(row=0, column=1, sticky="ew", padx=(0, 10))
        ttk.Label(
            att_filter_box,
            text="Người tham dự:",
            style="CardTitle.TLabel",
            font=FONT_BODY_BOLD,
        ).pack(anchor=tk.W)
        self._attendee_combo = ttk.Combobox(
            att_filter_box,
            textvariable=self._attendee_filter_var,
            state="readonly",
            width=12,
            font=FONT_BODY,
        )
        self._attendee_combo.pack(fill=tk.X, pady=(4, 0))
        self._attendee_combo.bind("<<ComboboxSelected>>", lambda _: self._on_search())

        # Lọc theo Trạng thái
        status_filter_box = ttk.Frame(filter_card, style="CardInner.TFrame")
        status_filter_box.grid(row=0, column=2, sticky="ew")
        ttk.Label(
            status_filter_box,
            text="Trạng thái:",
            style="CardTitle.TLabel",
            font=FONT_BODY_BOLD,
        ).pack(anchor=tk.W)
        self._status_combo = ttk.Combobox(
            status_filter_box,
            textvariable=self._status_filter_var,
            values=STATUS_FILTER_OPTIONS,
            state="readonly",
            width=12,
            font=FONT_BODY,
        )
        self._status_combo.pack(fill=tk.X, pady=(4, 0))
        self._status_combo.bind("<<ComboboxSelected>>", lambda _: self._on_search())

        # Cụm nút tìm kiếm & làm mới
        btn_box = ttk.Frame(filter_card, style="CardInner.TFrame")
        btn_box.grid(row=1, column=0, columnspan=3, sticky="e", pady=(8, 0))

        self._btn_search = ttk.Button(
            btn_box,
            text="Tìm kiếm",
            style="Secondary.TButton",
            command=self._on_search,
            cursor="hand2",
        )
        self._btn_search.pack(side=tk.LEFT, padx=(0, 8))

        self._btn_refresh = ttk.Button(
            btn_box,
            text="Làm mới",
            style="Outline.TButton",
            command=self._on_refresh,
            cursor="hand2",
        )
        self._btn_refresh.pack(side=tk.LEFT)

        # 3. Card Bảng danh sách
        table_card = ttk.Frame(self, style="Card.TFrame", padding=(20, 18))
        table_card.grid(row=2, column=0, sticky="nsew")
        table_card.columnconfigure(0, weight=1)
        table_card.rowconfigure(1, weight=1)

        # Header bảng
        table_header = ttk.Frame(table_card, style="CardInner.TFrame")
        table_header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        table_header.columnconfigure(0, weight=1)

        ttk.Label(
            table_header,
            text="Danh sách đăng ký",
            style="CardTitle.TLabel",
            font=FONT_SECTION,
        ).grid(row=0, column=0, sticky="w")

        self._count_label = ttk.Label(
            table_header,
            textvariable=self._count_var,
            style="CardCount.TLabel",
            font=FONT_SMALL,
        )
        self._count_label.grid(row=0, column=1, sticky="e")

        # Treeview và scrollbar
        tree_container = ttk.Frame(table_card, style="CardInner.TFrame")
        tree_container.grid(row=1, column=0, sticky="nsew")
        tree_container.columnconfigure(0, weight=1)
        tree_container.rowconfigure(0, weight=1)

        columns = (
            "stt",
            "event_title",
            "attendee_name",
            "registered_at",
            "status",
            "check_in_at",
        )
        self._tree = ttk.Treeview(
            tree_container,
            columns=columns,
            show="headings",
            selectmode="browse",
        )
        self._tree.grid(row=0, column=0, sticky="nsew")

        scrollbar_y = ttk.Scrollbar(
            tree_container,
            orient=tk.VERTICAL,
            command=self._tree.yview,
        )
        scrollbar_y.grid(row=0, column=1, sticky="ns")
        self._tree.configure(yscrollcommand=scrollbar_y.set)

        scrollbar_x = ttk.Scrollbar(
            tree_container,
            orient=tk.HORIZONTAL,
            command=self._tree.xview,
        )
        scrollbar_x.grid(row=1, column=0, sticky="ew")
        self._tree.configure(xscrollcommand=scrollbar_x.set)

        self._tree.heading("stt", text="STT", anchor="center")
        self._tree.heading("event_title", text="Tên sự kiện", anchor="w")
        self._tree.heading("attendee_name", text="Người tham dự", anchor="w")
        self._tree.heading("registered_at", text="Thời gian đăng ký", anchor="center")
        self._tree.heading("status", text="Trạng thái", anchor="center")
        self._tree.heading("check_in_at", text="Thời gian check-in", anchor="center")

        self._tree.column("stt", width=52, minwidth=52, anchor="center")
        self._tree.column("event_title", width=240, minwidth=160, anchor="w")
        self._tree.column("attendee_name", width=200, minwidth=140, anchor="w")
        self._tree.column("registered_at", width=165, minwidth=150, anchor="center")
        self._tree.column("status", width=120, minwidth=100, anchor="center")
        self._tree.column("check_in_at", width=165, minwidth=150, anchor="center")

        self._tree.tag_configure("registered", foreground="#2563EB")
        self._tree.tag_configure("attended", foreground="#16A34A")
        self._tree.tag_configure("cancelled", foreground="#DC2626")
        self._tree.tag_configure("absent", foreground="#64748B")

        self._tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self._tree.bind("<Double-1>", lambda _: self._on_view_detail())

        # 4. Thanh tác vụ dưới bảng
        action_bar = ttk.Frame(table_card, style="CardInner.TFrame")
        action_bar.grid(row=2, column=0, sticky="ew", pady=(14, 0))

        self._btn_view = ttk.Button(
            action_bar,
            text="Xem chi tiết",
            style="Secondary.TButton",
            command=self._on_view_detail,
            state="disabled",
            cursor="hand2",
        )
        self._btn_view.pack(side=tk.LEFT, padx=(0, 8))

        self._btn_checkin = ttk.Button(
            action_bar,
            text="Check-in",
            style="Primary.TButton",
            command=self._on_checkin,
            state="disabled",
            cursor="hand2",
        )
        self._btn_checkin.pack(side=tk.LEFT, padx=(0, 8))

        self._btn_cancel = ttk.Button(
            action_bar,
            text="Hủy đăng ký",
            style="Danger.TButton",
            command=self._on_cancel,
            state="disabled",
            cursor="hand2",
        )
        self._btn_cancel.pack(side=tk.LEFT, padx=(0, 8))

        self._btn_reactivate = ttk.Button(
            action_bar,
            text="Đăng ký lại",
            style="Secondary.TButton",
            command=self._on_reactivate,
            state="disabled",
            cursor="hand2",
        )
        self._btn_reactivate.pack(side=tk.LEFT)

    def _parse_filter_event_id(self) -> int | None:
        val = self._event_filter_var.get()
        if not val or val == FILTER_ALL_EVENTS:
            return None
        try:
            # Dạng "[12] Tên sự kiện"
            if val.startswith("[") and "]" in val:
                return int(val[1:val.index("]")])
        except ValueError:
            pass
        return None

    def _parse_filter_attendee_id(self) -> int | None:
        val = self._attendee_filter_var.get()
        if not val or val == FILTER_ALL_ATTENDEES:
            return None
        try:
            # Dạng "[34] Nguyễn Văn A (email)"
            if val.startswith("[") and "]" in val:
                return int(val[1:val.index("]")])
        except ValueError:
            pass
        return None

    def refresh(self) -> None:
        """Tải dữ liệu đăng ký cùng danh mục sự kiện và người tham dự trong luồng phụ."""
        if self._registration_service is None or (
            self._is_loading and self._load_request is None
        ):
            return

        event_id = self._parse_filter_event_id()
        attendee_id = self._parse_filter_attendee_id()
        status_disp = self._status_filter_var.get()
        status = STATUS_MAP_FROM_DISPLAY.get(status_disp)
        request = (event_id, attendee_id, status)
        if request == self._load_request:
            return

        self._cancel_render()
        self._load_request = request
        self._is_loading = True
        self._set_ui_busy(True, allow_filtering=True)
        self._count_var.set("Đang tải dữ liệu...")

        def task() -> tuple[
            list[Registration],
            dict[int, Event],
            dict[int, Attendee],
            int | None,
            list[str],
        ]:
            assert self._registration_service is not None
            registrations = self._registration_service.list_registrations(
                event_id=event_id,
                attendee_id=attendee_id,
                status=status,
            )

            unavailable = []
            events_map: dict[int, Event] = {}
            if self._event_service is not None:
                try:
                    events = self._event_service.list_events()
                    events_map = {e.event_id: e for e in events}
                except SESSION_ACCESS_ERRORS:
                    raise
                except Exception:
                    unavailable.append("tên sự kiện")

            attendees_map: dict[int, Attendee] = {}
            if self._attendee_service is not None:
                try:
                    attendees = self._attendee_service.list_attendees()
                    attendees_map = {a.attendee_id: a for a in attendees}
                except SESSION_ACCESS_ERRORS:
                    raise
                except Exception:
                    unavailable.append("tên người tham dự")

            checked_in_cnt: int | None = None
            if event_id is not None:
                try:
                    checked_in_cnt = (
                        self._registration_service.count_checked_in(event_id)
                    )
                except SESSION_ACCESS_ERRORS:
                    raise
                except Exception:
                    unavailable.append("số check-in")

            return (
                registrations, events_map, attendees_map, checked_in_cnt,
                unavailable,
            )

        def on_success(
            result: tuple[
                list[Registration],
                dict[int, Event],
                dict[int, Attendee],
                int | None,
                list[str],
            ]
        ) -> None:
            if self._load_request is not request:
                return
            (
                registrations, events_map, attendees_map, checked_in_cnt,
                unavailable,
            ) = result
            self._events_by_id = events_map
            self._attendees_by_id = attendees_map

            # Cập nhật danh sách trong combobox lọc nếu chưa có
            self._update_filter_combos()

            def finish() -> None:
                self._load_request = None
                self._is_loading = False
                self._set_ui_busy(False)
                self._update_action_buttons()
                if unavailable:
                    self._count_var.set(
                        f"{self._count_var.get()} · Chưa tải được "
                        f"{', '.join(unavailable)}."
                    )

            self._render_registrations(
                registrations, checked_in_cnt, on_complete=finish,
            )

        def on_error(exc: Exception) -> None:
            if self._load_request is not request:
                return
            self._load_request = None
            self._is_loading = False
            self._set_ui_busy(False)
            self._render_registrations([], None)
            self._count_var.set("Lỗi kết nối cơ sở dữ liệu.")
            if isinstance(exc, DatabaseError):
                messagebox.showerror(
                    "Lỗi cơ sở dữ liệu",
                    "Không thể tải danh sách đăng ký. Hãy thử lại.",
                    parent=self,
                )
            elif isinstance(exc, RegistrationError):
                messagebox.showerror(
                    "Lỗi dữ liệu",
                    f"Không thể xử lý yêu cầu:\n{exc}",
                    parent=self,
                )
            else:
                messagebox.showerror(
                    "Lỗi hệ thống",
                    "Không thể tải danh sách đăng ký. Hãy thử lại.",
                    parent=self,
                )

        run_async(self, task, on_success, on_error)

    def _update_filter_combos(self) -> None:
        event_id = self._parse_filter_event_id()
        event_vals = [FILTER_ALL_EVENTS] + [
            f"[{e.event_id}] {e.title}" for e in self._events_by_id.values()
        ]
        self._set_filter_values(
            self._event_combo, event_vals, event_id, "Sự kiện",
        )

        attendee_id = self._parse_filter_attendee_id()
        att_vals = [FILTER_ALL_ATTENDEES] + [
            f"[{a.attendee_id}] {a.full_name} ({a.email})"
            for a in self._attendees_by_id.values()
        ]
        self._set_filter_values(
            self._attendee_combo, att_vals, attendee_id, "Người tham dự",
        )

    @staticmethod
    def _set_filter_values(
        combo: ttk.Combobox, values: list[str], item_id: int | None, label: str,
    ) -> None:
        selected = values[0]
        if item_id is not None:
            prefix = f"[{item_id}] "
            selected = next(
                (value for value in values if value.startswith(prefix)),
                f"{prefix}{label} #{item_id}",
            )
            if selected not in values:
                values.append(selected)
        combo["values"] = values
        combo.set(selected)

    def _render_registrations(
        self, registrations: list[Registration], checked_in_cnt: int | None = None,
        *, on_complete: Callable[[], None] | None = None,
    ) -> None:
        self._cancel_render()
        self._tree.delete(*self._tree.get_children())
        self._registrations_by_id.clear()
        self._selected_registration = None
        self._update_action_buttons()

        total = len(registrations)
        count_text = (
            f"Tổng số: {total} đăng ký"
            if total > 0
            else "Tổng số: 0 đăng ký (Không có dữ liệu)"
        )
        if checked_in_cnt is not None:
            count_text += f" · Đã check-in: {checked_in_cnt} người"
        rows = iter(enumerate(registrations, start=1))

        def insert_batch() -> None:
            self._render_job = None
            index = 0
            for index, registration in islice(rows, ROWS_PER_BATCH):
                self._insert_registration_row(index, registration)
            if index < total:
                self._render_job = self.after(1, insert_batch)
                return
            self._count_var.set(count_text)
            if on_complete is not None:
                on_complete()

        insert_batch()

    def _insert_registration_row(self, index: int, reg: Registration) -> None:
        self._registrations_by_id[reg.registration_id] = reg
        event = self._events_by_id.get(reg.event_id)
        attendee = self._attendees_by_id.get(reg.attendee_id)
        self._tree.insert(
            "", "end", iid=str(reg.registration_id),
            values=(
                index,
                event.title if event else f"Sự kiện #{reg.event_id}",
                attendee.full_name if attendee else f"Người tham dự #{reg.attendee_id}",
                reg.registered_at.strftime("%Y-%m-%d %H:%M"),
                REGISTRATION_STATUS_DISPLAY.get(reg.status, reg.status),
                reg.check_in_at.strftime("%Y-%m-%d %H:%M") if reg.check_in_at else "-",
            ),
            tags=(reg.status,),
        )

    def _cancel_render(self) -> None:
        if self._render_job is not None:
            self.after_cancel(self._render_job)
            self._render_job = None

    def destroy(self) -> None:
        self._cancel_render()
        super().destroy()

    def _on_tree_select(self, _event: tk.Event[ttk.Treeview]) -> None:
        selected_items = self._tree.selection()
        if not selected_items:
            self._selected_registration = None
        else:
            try:
                reg_id = int(selected_items[0])
                self._selected_registration = self._registrations_by_id.get(reg_id)
            except ValueError:
                self._selected_registration = None

        self._update_action_buttons()

    def _update_action_buttons(self) -> None:
        if self._selected_registration is None or self._is_loading:
            self._btn_view.configure(state="disabled")
            self._btn_checkin.configure(state="disabled")
            self._btn_cancel.configure(state="disabled")
            self._btn_reactivate.configure(state="disabled")
            return

        self._btn_view.configure(state="normal")
        status = self._selected_registration.status

        if status == "registered":
            self._btn_checkin.configure(state="normal")
            self._btn_cancel.configure(state="normal")
            self._btn_reactivate.configure(state="disabled")
        elif status == "cancelled":
            self._btn_checkin.configure(state="disabled")
            self._btn_cancel.configure(state="disabled")
            self._btn_reactivate.configure(state="normal")
        else:  # attended hoặc absent
            self._btn_checkin.configure(state="disabled")
            self._btn_cancel.configure(state="disabled")
            self._btn_reactivate.configure(state="disabled")

    def _set_ui_busy(self, busy: bool, *, allow_filtering: bool = False) -> None:
        self._btn_add.configure(state="disabled" if busy else "normal")
        filters_locked = busy and not allow_filtering
        state = "disabled" if filters_locked else "normal"
        self._btn_search.configure(state=state)
        self._btn_refresh.configure(state=state)
        for combo in (self._event_combo, self._attendee_combo, self._status_combo):
            combo.configure(state="disabled" if filters_locked else "readonly")
        if busy:
            self._btn_view.configure(state="disabled")
            self._btn_checkin.configure(state="disabled")
            self._btn_cancel.configure(state="disabled")
            self._btn_reactivate.configure(state="disabled")

    def _on_search(self) -> None:
        self.refresh()

    def _on_refresh(self) -> None:
        self._event_filter_var.set(FILTER_ALL_EVENTS)
        self._attendee_filter_var.set(FILTER_ALL_ATTENDEES)
        self._status_filter_var.set(FILTER_ALL_STATUSES)
        self.refresh()

    def _on_add(self) -> None:
        """Mở hộp thoại đăng ký người tham dự."""
        if self._registration_service is None:
            messagebox.showwarning(
                "Chưa kết nối",
                "Dịch vụ đăng ký chưa sẵn sàng.",
                parent=self,
            )
            return

        events = list(self._events_by_id.values())
        attendees = list(self._attendees_by_id.values())
        default_event_id = self._parse_filter_event_id()

        RegistrationDialog(
            parent=self,
            service=self._registration_service,
            events=events,
            attendees=attendees,
            on_success=lambda _: self.refresh(),
            default_event_id=default_event_id,
        )

    def _on_view_detail(self) -> None:
        """Mở hộp thoại xem chi tiết đăng ký."""
        if self._selected_registration is None or self._is_loading:
            return

        reg = self._selected_registration
        event = self._events_by_id.get(reg.event_id)
        attendee = self._attendees_by_id.get(reg.attendee_id)

        RegistrationDetailDialog(
            parent=self,
            registration=reg,
            event=event,
            attendee=attendee,
            on_checkin_request=lambda _: self._on_checkin(),
            on_cancel_request=lambda _: self._on_cancel(),
            on_reactivate_request=lambda _: self._on_reactivate(),
        )

    def _reload_after_action(self) -> None:
        self._is_loading = False
        self.refresh()

    def _on_checkin(self) -> None:
        """Thực hiện check-in cho đăng ký đang chọn."""
        if (
            self._registration_service is None
            or self._selected_registration is None
            or self._is_loading
        ):
            return

        reg = self._selected_registration
        event = self._events_by_id.get(reg.event_id)
        event_name = event.title if event else f"Sự kiện #{reg.event_id}"
        attendee = self._attendees_by_id.get(reg.attendee_id)
        att_name = attendee.full_name if attendee else f"Người tham dự #{reg.attendee_id}"

        confirm = messagebox.askyesno(
            "Xác nhận Check-in",
            f"Xác nhận ghi nhận check-in cho '{att_name}' tại sự kiện '{event_name}'?",
            parent=self,
        )
        if not confirm:
            return

        self._is_loading = True
        self._set_ui_busy(True)
        self._count_var.set("Đang ghi nhận check-in...")

        def task() -> Registration:
            assert self._registration_service is not None
            return self._registration_service.check_in(reg.event_id, reg.attendee_id)

        def on_success(updated: Registration) -> None:
            time_str = (
                updated.check_in_at.strftime("%H:%M:%S")
                if updated.check_in_at
                else ""
            )
            messagebox.showinfo(
                "Check-in thành công",
                f"Đã check-in thành công cho '{att_name}' (lúc {time_str}).",
                parent=self,
            )
            self._reload_after_action()

        def on_error(exc: Exception) -> None:
            if isinstance(exc, (RegistrationWindowError, RegistrationStatusError)):
                messagebox.showerror(
                    "Lỗi Check-in",
                    str(exc),
                    parent=self,
                )
            elif isinstance(exc, RegistrationError):
                messagebox.showerror(
                    "Lỗi thao tác",
                    f"Không thể check-in:\n{exc}",
                    parent=self,
                )
            else:
                messagebox.showerror(
                    "Lỗi hệ thống",
                    "Không thể check-in. Hãy thử lại.",
                    parent=self,
                )
            self._reload_after_action()

        run_async(self, task, on_success, on_error, track_write=True)

    def _on_cancel(self) -> None:
        """Hủy đăng ký của bản ghi đang chọn."""
        if (
            self._registration_service is None
            or self._selected_registration is None
            or self._is_loading
        ):
            return

        reg = self._selected_registration
        event = self._events_by_id.get(reg.event_id)
        event_name = event.title if event else f"Sự kiện #{reg.event_id}"
        attendee = self._attendees_by_id.get(reg.attendee_id)
        att_name = attendee.full_name if attendee else f"Người tham dự #{reg.attendee_id}"

        confirm = messagebox.askyesno(
            "Xác nhận hủy đăng ký",
            f"Bạn có chắc chắn muốn hủy đăng ký của '{att_name}' cho sự kiện '{event_name}'?",
            parent=self,
        )
        if not confirm:
            return

        self._is_loading = True
        self._set_ui_busy(True)
        self._count_var.set("Đang hủy đăng ký...")

        def task() -> Registration:
            assert self._registration_service is not None
            return self._registration_service.cancel_registration(reg.registration_id)

        def on_success(_updated: Registration) -> None:
            messagebox.showinfo(
                "Thành công",
                f"Đã hủy đăng ký của '{att_name}' thành công.",
                parent=self,
            )
            self._reload_after_action()

        def on_error(exc: Exception) -> None:
            if isinstance(exc, (RegistrationWindowError, RegistrationStatusError)):
                messagebox.showerror(
                    "Không thể hủy",
                    str(exc),
                    parent=self,
                )
            elif isinstance(exc, RegistrationError):
                messagebox.showerror(
                    "Lỗi thao tác",
                    f"Không thể hủy đăng ký:\n{exc}",
                    parent=self,
                )
            else:
                messagebox.showerror(
                    "Lỗi hệ thống",
                    "Không thể hủy đăng ký. Hãy thử lại.",
                    parent=self,
                )
            self._reload_after_action()

        run_async(self, task, on_success, on_error, track_write=True)

    def _on_reactivate(self) -> None:
        """Kích hoạt lại đăng ký đã hủy."""
        if (
            self._registration_service is None
            or self._selected_registration is None
            or self._is_loading
        ):
            return

        reg = self._selected_registration
        event = self._events_by_id.get(reg.event_id)
        event_name = event.title if event else f"Sự kiện #{reg.event_id}"
        attendee = self._attendees_by_id.get(reg.attendee_id)
        att_name = attendee.full_name if attendee else f"Người tham dự #{reg.attendee_id}"

        confirm = messagebox.askyesno(
            "Xác nhận đăng ký lại",
            f"Bạn có chắc chắn muốn kích hoạt lại đăng ký của '{att_name}' cho sự kiện '{event_name}'?",
            parent=self,
        )
        if not confirm:
            return

        self._is_loading = True
        self._set_ui_busy(True)
        self._count_var.set("Đang đăng ký lại...")

        def task() -> Registration:
            assert self._registration_service is not None
            return self._registration_service.reactivate_registration(reg.registration_id)

        def on_success(_updated: Registration) -> None:
            messagebox.showinfo(
                "Thành công",
                f"Đã đăng ký lại thành công cho '{att_name}'.",
                parent=self,
            )
            self._reload_after_action()

        def on_error(exc: Exception) -> None:
            if isinstance(exc, RegistrationCapacityError):
                messagebox.showwarning(
                    "Hết chỗ",
                    str(exc),
                    parent=self,
                )
            elif isinstance(exc, (RegistrationWindowError, RegistrationStatusError)):
                messagebox.showerror(
                    "Không thể đăng ký lại",
                    str(exc),
                    parent=self,
                )
            elif isinstance(exc, RegistrationError):
                messagebox.showerror(
                    "Lỗi thao tác",
                    f"Không thể kích hoạt lại đăng ký:\n{exc}",
                    parent=self,
                )
            else:
                messagebox.showerror(
                    "Lỗi hệ thống",
                    "Không thể đăng ký lại. Hãy thử lại.",
                    parent=self,
                )
            self._reload_after_action()

        run_async(self, task, on_success, on_error, track_write=True)
