"""Hộp thoại đăng ký tham dự và xem chi tiết đăng ký."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk, messagebox
from typing import Callable, Final

from event_manager.attendee import Attendee, AttendeeNotFoundError
from event_manager.attendee_service import AttendeeService
from event_manager.database import DatabaseError
from event_manager.event import (
    Event,
    EventChangedError,
    EventNotFoundError,
)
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
    COLOR_APP_BG,
    COLOR_CARD_BG,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_PAGE_TITLE,
    FONT_SECTION,
    FONT_SMALL,
)
from event_manager.ui.worker import run_async


REGISTRATION_STATUS_DISPLAY: Final[dict[str, str]] = {
    "registered": "Đã đăng ký",
    "cancelled": "Đã hủy",
    "attended": "Đã tham dự",
    "absent": "Vắng mặt",
}


class RegistrationDialog(tk.Toplevel):
    """Cửa sổ modal đăng ký người tham dự vào sự kiện."""

    def __init__(
        self,
        parent: tk.Misc,
        service: RegistrationService,
        events: list[Event],
        attendees: list[Attendee],
        on_success: Callable[[Registration], None] | None = None,
        default_event_id: int | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._events = events
        self._attendees = attendees
        self._on_success = on_success
        self._availability_request = 0

        self.title("Đăng ký tham dự sự kiện")
        self.configure(background=COLOR_APP_BG)
        self.resizable(False, False)

        self._event_var = tk.StringVar(value="")
        self._attendee_var = tk.StringVar(value="")
        self._event_info_var = tk.StringVar(value="")
        self._error_var = tk.StringVar(value="")

        self._build_ui()
        self._populate_options(default_event_id)
        self._setup_window(parent)

    def destroy(self) -> None:
        super().destroy()
        # Worker đọc sức chứa có thể còn giữ dialog sau khi cửa sổ đã đóng.
        del self._event_var, self._attendee_var, self._event_info_var, self._error_var

    def _setup_window(self, parent: tk.Misc) -> None:
        self.transient(parent.winfo_toplevel())
        self.grab_set()
        self.update_idletasks()

        width = 540
        height = 540
        parent_root = parent.winfo_toplevel()
        pos_x = parent_root.winfo_rootx() + max(0, (parent_root.winfo_width() - width) // 2)
        pos_y = parent_root.winfo_rooty() + max(0, (parent_root.winfo_height() - height) // 2)
        self.geometry(f"{width}x{height}+{pos_x}+{pos_y}")

        self.bind("<Escape>", lambda _: self._on_cancel())
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

    def _build_ui(self) -> None:
        container = ttk.Frame(self, style="Content.TFrame", padding=(24, 16))
        container.pack(fill=tk.BOTH, expand=True)

        card = ttk.Frame(container, style="Card.TFrame", padding=(20, 16))
        card.pack(fill=tk.BOTH, expand=True)

        # 1. Chọn sự kiện
        event_box = ttk.Frame(card, style="CardInner.TFrame")
        event_box.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(event_box, text="Chọn sự kiện", style="FormLabel.TLabel").pack(side=tk.LEFT)
        ttk.Label(event_box, text=" *", style="FormRequired.TLabel").pack(side=tk.LEFT)

        self._event_combo = ttk.Combobox(
            card,
            textvariable=self._event_var,
            state="readonly",
            font=FONT_BODY,
        )
        self._event_combo.pack(fill=tk.X, pady=(4, 6))
        self._event_combo.bind("<<ComboboxSelected>>", self._on_event_selected)

        # Thông tin sự kiện được chọn
        self._event_info_label = ttk.Label(
            card,
            textvariable=self._event_info_var,
            style="Status.TLabel",
            font=FONT_SMALL,
            wraplength=460,
            justify=tk.LEFT,
        )
        self._event_info_label.pack(fill=tk.X, pady=(0, 10))

        # 2. Chọn người tham dự
        att_box = ttk.Frame(card, style="CardInner.TFrame")
        att_box.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(att_box, text="Chọn người tham dự", style="FormLabel.TLabel").pack(side=tk.LEFT)
        ttk.Label(att_box, text=" *", style="FormRequired.TLabel").pack(side=tk.LEFT)

        self._attendee_combo = ttk.Combobox(
            card,
            textvariable=self._attendee_var,
            state="readonly",
            font=FONT_BODY,
        )
        self._attendee_combo.pack(fill=tk.X, pady=(4, 10))

        # 3. Ghi chú
        ttk.Label(card, text="Ghi chú đăng ký", style="FormLabel.TLabel").pack(anchor=tk.W)
        self._notes_text = tk.Text(
            card,
            height=3,
            font=FONT_BODY,
            wrap=tk.WORD,
            borderwidth=1,
            relief="solid",
            background=COLOR_CARD_BG,
            foreground=COLOR_TEXT_PRIMARY,
        )
        self._notes_text.pack(fill=tk.X, pady=(4, 8))

        # 4. Thông báo lỗi
        self._error_label = ttk.Label(
            card,
            textvariable=self._error_var,
            style="FormError.TLabel",
            wraplength=460,
            justify=tk.LEFT,
        )
        self._error_label.pack(fill=tk.X, pady=(0, 4))

        # 5. Nút bấm
        btn_panel = ttk.Frame(container, style="Content.TFrame")
        btn_panel.pack(fill=tk.X, pady=(8, 0))

        self._btn_cancel = ttk.Button(
            btn_panel,
            text="Hủy bỏ",
            style="Outline.TButton",
            command=self._on_cancel,
            cursor="hand2",
        )
        self._btn_cancel.pack(side=tk.RIGHT, padx=(8, 0))

        self._btn_save = ttk.Button(
            btn_panel,
            text="Xác nhận đăng ký",
            style="Primary.TButton",
            command=self._on_save,
            cursor="hand2",
        )
        self._btn_save.pack(side=tk.RIGHT)

    def _populate_options(self, default_event_id: int | None) -> None:
        # Lọc sự kiện scheduled (hoặc cho phép chọn các sự kiện)
        event_options = [
            f"[{e.event_id}] {e.title} ({e.start_at.strftime('%Y-%m-%d %H:%M')})"
            for e in self._events
        ]
        self._event_combo["values"] = event_options
        if event_options:
            selected_idx = 0
            if default_event_id is not None:
                for idx, e in enumerate(self._events):
                    if e.event_id == default_event_id:
                        selected_idx = idx
                        break
            self._event_combo.current(selected_idx)
            self._update_event_info(self._events[selected_idx])

        attendee_options = [
            f"[{a.attendee_id}] {a.full_name} ({a.email})"
            for a in self._attendees
        ]
        self._attendee_combo["values"] = attendee_options
        if attendee_options:
            self._attendee_combo.current(0)

    def _on_event_selected(
        self, _event: tk.Event[ttk.Combobox] | None = None,
    ) -> None:
        idx = self._event_combo.current()
        if 0 <= idx < len(self._events):
            self._update_event_info(self._events[idx])

    def _update_event_info(self, event: Event) -> None:
        self._availability_request += 1
        request = self._availability_request
        status_vi = "Đã lên lịch" if event.status == "scheduled" else event.status
        summary = (
            f"Thời gian: {event.start_at.strftime('%Y-%m-%d %H:%M')} – "
            f"{event.end_at.strftime('%Y-%m-%d %H:%M')} | "
            f"Trạng thái: {status_vi}"
        )
        self._event_info_var.set(f"{summary} | Đang tải số chỗ...")

        def on_success(counts: tuple[int, int]) -> None:
            if request == self._availability_request:
                capacity, remaining = counts
                self._event_info_var.set(
                    f"{summary} | Sức chứa: {capacity:,} người"
                    f" | Còn {remaining:,} chỗ"
                )

        def on_error(_exc: Exception) -> None:
            if request == self._availability_request:
                self._event_info_var.set(f"{summary} | Chưa tải được số chỗ")

        service = self._service
        run_async(
            self, lambda: service.get_availability(event.event_id),
            on_success, on_error,
        )

    def _show_error(self, message: str) -> None:
        self._error_var.set(message)

    def _clear_error(self) -> None:
        self._error_var.set("")

    def _validate_client(self) -> tuple[int, int, str | None] | None:
        e_str = self._event_var.get().strip()
        if not e_str:
            self._show_error("Vui lòng chọn sự kiện.")
            self._event_combo.focus_set()
            return None

        event: Event | None = None
        e_idx = self._event_combo.current()
        if 0 <= e_idx < len(self._events):
            event = self._events[e_idx]
        else:
            for e in self._events:
                if (
                    e_str == e.title
                    or e_str.startswith(f"[{e.event_id}]")
                    or e_str == f"[{e.event_id}] {e.title}"
                ):
                    event = e
                    break
        if event is None:
            self._show_error("Vui lòng chọn sự kiện hợp lệ.")
            self._event_combo.focus_set()
            return None

        a_str = self._attendee_var.get().strip()
        if not a_str:
            self._show_error("Vui lòng chọn người tham dự.")
            self._attendee_combo.focus_set()
            return None

        attendee: Attendee | None = None
        a_idx = self._attendee_combo.current()
        if 0 <= a_idx < len(self._attendees):
            attendee = self._attendees[a_idx]
        else:
            for a in self._attendees:
                if (
                    a_str == a.full_name
                    or a_str.startswith(f"[{a.attendee_id}]")
                    or a.email in a_str
                ):
                    attendee = a
                    break
        if attendee is None:
            self._show_error("Vui lòng chọn người tham dự hợp lệ.")
            self._attendee_combo.focus_set()
            return None

        notes = self._notes_text.get("1.0", tk.END).strip() or None
        if notes and len(notes) > 500:
            self._show_error("Ghi chú tối đa 500 ký tự.")
            self._notes_text.focus_set()
            return None

        return event.event_id, attendee.attendee_id, notes

    def _on_save(self) -> None:
        if self._btn_save.instate(["disabled"]):
            return

        self._clear_error()
        data = self._validate_client()
        if data is None:
            return

        event_id, attendee_id, notes = data
        self._set_loading(True)
        service = self._service

        def task() -> Registration:
            return service.register(event_id, attendee_id, notes)

        def on_success(saved: Registration) -> None:
            if self._on_success:
                self._on_success(saved)
            self.destroy()

        def on_error(exc: Exception) -> None:
            self._set_loading(False)
            if isinstance(exc, RegistrationCapacityError):
                self._show_error(str(exc))
            elif isinstance(exc, RegistrationDuplicateError):
                self._show_error(str(exc))
            elif isinstance(exc, RegistrationWindowError):
                self._show_error(str(exc))
            elif isinstance(exc, (AttendeeNotFoundError, EventNotFoundError, EventChangedError)):
                self._show_error(str(exc))
            elif isinstance(exc, (RegistrationValidationError, RegistrationError)):
                self._show_error(str(exc))
            elif isinstance(exc, DatabaseError):
                self._show_error("Lỗi cơ sở dữ liệu. Hãy thử lại.")
            else:
                self._show_error("Không thể lưu đăng ký. Hãy thử lại.")
            self._on_event_selected()

        run_async(self, task, on_success, on_error, track_write=True)

    def _set_loading(self, loading: bool) -> None:
        combo_state = "disabled" if loading else "readonly"
        self._event_combo.configure(state=combo_state)
        self._attendee_combo.configure(state=combo_state)
        self._notes_text.configure(state="disabled" if loading else "normal")
        if loading:
            self._btn_save.configure(state="disabled", text="Đang lưu...")
            self._btn_cancel.configure(state="disabled")
        else:
            self._btn_save.configure(state="normal", text="Xác nhận đăng ký")
            self._btn_cancel.configure(state="normal")

    def _on_cancel(self) -> None:
        if self._btn_cancel.instate(["!disabled"]):
            self.destroy()


class RegistrationDetailDialog(tk.Toplevel):
    """Cửa sổ modal hiển thị đầy đủ thông tin chi tiết một đăng ký tham dự."""

    def __init__(
        self,
        parent: tk.Misc,
        registration: Registration,
        event: Event | None = None,
        attendee: Attendee | None = None,
        on_checkin_request: Callable[[Registration], None] | None = None,
        on_cancel_request: Callable[[Registration], None] | None = None,
        on_reactivate_request: Callable[[Registration], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._registration = registration
        self._event = event
        self._attendee = attendee
        self._on_checkin_request = on_checkin_request
        self._on_cancel_request = on_cancel_request
        self._on_reactivate_request = on_reactivate_request

        self.title("Chi tiết đăng ký tham dự")
        self.configure(background=COLOR_APP_BG)
        self.resizable(False, False)

        self._build_ui()
        self._setup_window(parent)

    def _setup_window(self, parent: tk.Misc) -> None:
        self.transient(parent.winfo_toplevel())
        self.grab_set()
        self.update_idletasks()

        width = 520
        height = 540
        parent_root = parent.winfo_toplevel()
        pos_x = parent_root.winfo_rootx() + max(0, (parent_root.winfo_width() - width) // 2)
        pos_y = parent_root.winfo_rooty() + max(0, (parent_root.winfo_height() - height) // 2)
        self.geometry(f"{width}x{height}+{pos_x}+{pos_y}")

        self.bind("<Escape>", lambda _: self.destroy())

    def _build_ui(self) -> None:
        container = ttk.Frame(self, style="Content.TFrame", padding=(24, 20))
        container.pack(fill=tk.BOTH, expand=True)

        card = ttk.Frame(container, style="Card.TFrame", padding=(20, 18))
        card.pack(fill=tk.BOTH, expand=True)

        event_title = self._event.title if self._event else f"Sự kiện #{self._registration.event_id}"
        ttk.Label(
            card,
            text=event_title,
            style="CardTitle.TLabel",
            font=FONT_PAGE_TITLE,
            wraplength=460,
        ).pack(anchor=tk.W)

        status_vi = REGISTRATION_STATUS_DISPLAY.get(
            self._registration.status, self._registration.status
        )
        ttk.Label(
            card,
            text=f"Mã đăng ký: #{self._registration.registration_id} · Trạng thái: {status_vi}",
            style="Status.TLabel",
            font=FONT_BODY_BOLD,
        ).pack(anchor=tk.W, pady=(4, 12))

        ttk.Separator(card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 12))

        grid_frame = ttk.Frame(card, style="CardInner.TFrame")
        grid_frame.pack(fill=tk.X)
        grid_frame.columnconfigure(1, weight=1)

        att_name = (
            f"{self._attendee.full_name} ({self._attendee.email})"
            if self._attendee
            else f"Mã #{self._registration.attendee_id}"
        )
        phone_val = self._attendee.phone if self._attendee and self._attendee.phone else "(Chưa có)"
        org_val = self._attendee.organization if self._attendee and self._attendee.organization else "(Chưa có)"
        check_in_str = (
            self._registration.check_in_at.strftime("%Y-%m-%d %H:%M:%S")
            if self._registration.check_in_at
            else "Chưa check-in"
        )

        rows = [
            ("Người tham dự:", att_name),
            ("Số điện thoại:", phone_val),
            ("Cơ quan / Tổ chức:", org_val),
            ("Thời điểm đăng ký:", self._registration.registered_at.strftime("%Y-%m-%d %H:%M:%S")),
            ("Thời điểm check-in:", check_in_str),
            ("Cập nhật lần cuối:", self._registration.updated_at.strftime("%Y-%m-%d %H:%M:%S")),
        ]

        for idx, (label, val) in enumerate(rows):
            ttk.Label(
                grid_frame,
                text=label,
                style="FormLabel.TLabel",
                font=FONT_BODY_BOLD,
            ).grid(row=idx, column=0, sticky="w", pady=3, padx=(0, 12))
            ttk.Label(
                grid_frame,
                text=val,
                style="FormLabel.TLabel",
                font=FONT_BODY,
            ).grid(row=idx, column=1, sticky="w", pady=3)

        ttk.Separator(card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(12, 10))

        ttk.Label(
            card,
            text="Ghi chú đăng ký:",
            style="FormLabel.TLabel",
            font=FONT_BODY_BOLD,
        ).pack(anchor=tk.W)
        notes_val = self._registration.notes or "(Không có ghi chú)"
        ttk.Label(
            card,
            text=notes_val,
            style="Description.TLabel",
            font=FONT_BODY,
            wraplength=460,
            justify=tk.LEFT,
        ).pack(anchor=tk.W, pady=(4, 0))

        btn_panel = ttk.Frame(container, style="Content.TFrame")
        btn_panel.pack(fill=tk.X, pady=(16, 0))

        ttk.Button(
            btn_panel,
            text="Đóng",
            style="Outline.TButton",
            command=self.destroy,
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        self._btn_cancel: ttk.Button | None = None
        self._btn_checkin: ttk.Button | None = None
        self._btn_reactivate: ttk.Button | None = None

        if self._registration.status == "registered":
            if self._on_cancel_request:
                self._btn_cancel = ttk.Button(
                    btn_panel,
                    text="Hủy đăng ký",
                    style="Danger.TButton",
                    command=self._handle_cancel,
                    cursor="hand2",
                )
                self._btn_cancel.pack(side=tk.RIGHT, padx=(0, 8))
            if self._on_checkin_request:
                self._btn_checkin = ttk.Button(
                    btn_panel,
                    text="Check-in",
                    style="Primary.TButton",
                    command=self._handle_checkin,
                    cursor="hand2",
                )
                self._btn_checkin.pack(side=tk.RIGHT, padx=(0, 8))

        elif self._registration.status == "cancelled":
            if self._on_reactivate_request:
                self._btn_reactivate = ttk.Button(
                    btn_panel,
                    text="Đăng ký lại",
                    style="Primary.TButton",
                    command=self._handle_reactivate,
                    cursor="hand2",
                )
                self._btn_reactivate.pack(side=tk.RIGHT, padx=(0, 8))

    def _handle_checkin(self) -> None:
        self.destroy()
        if self._on_checkin_request:
            self._on_checkin_request(self._registration)

    def _handle_cancel(self) -> None:
        self.destroy()
        if self._on_cancel_request:
            self._on_cancel_request(self._registration)

    def _handle_reactivate(self) -> None:
        self.destroy()
        if self._on_reactivate_request:
            self._on_reactivate_request(self._registration)
