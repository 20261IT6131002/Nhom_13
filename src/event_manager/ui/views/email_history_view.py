"""Xem và lọc nhật ký email đã lưu."""

import tkinter as tk
from tkinter import ttk

from event_manager.attendee_service import AttendeeService
from event_manager.email_log import EmailLog
from event_manager.email_service import EmailService
from event_manager.event_service import EventService
from event_manager.ui.theme import FONT_BODY
from event_manager.ui.views.email_dialog import (
    EMAIL_TYPES,
    LOG_STATUSES,
    format_email_time,
    safe_log_error,
    scrolling_table,
    show_email_text,
)
from event_manager.ui.worker import run_async


def _filter_id(combo: ttk.Combobox, options: dict[int, str]) -> int | None:
    index = combo.current() - 1
    return tuple(options)[index] if 0 <= index < len(options) else None


def _set_options(
    combo: ttk.Combobox, options: dict[int, str], selected: int | None,
) -> None:
    labels = tuple(f"{label} [#{key}]" for key, label in options.items())
    combo.configure(values=("Tất cả", *labels))
    index = tuple(options).index(selected) + 1 if selected in options else 0
    combo.current(index)


class EmailHistoryView(ttk.Frame):
    def __init__(
        self, parent: tk.Misc, service: EmailService | None,
        events: EventService | None, attendees: AttendeeService | None,
    ) -> None:
        super().__init__(parent, padding=10, style="Content.TFrame")
        self._service = service
        self._events = events
        self._attendees = attendees
        self._event_names: dict[int, str] = {}
        self._attendee_names: dict[int, str] = {}
        self._request = 0
        self._loading = False
        self._reading_detail = False
        self.rowconfigure(1, weight=1)
        self.columnconfigure(0, weight=1)

        filters = ttk.Frame(self, padding=8, style="CardInner.TFrame")
        filters.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.event_filter = self._filter(filters, 0, "Sự kiện", ())
        self.attendee_filter = self._filter(filters, 1, "Người tham dự", ())
        self.type_filter = self._filter(
            filters, 2, "Loại thư", tuple(EMAIL_TYPES.values()),
        )
        self.status_filter = self._filter(
            filters, 3, "Trạng thái", tuple(LOG_STATUSES.values()),
        )
        self.filters = (
            self.event_filter, self.attendee_filter,
            self.type_filter, self.status_filter,
        )
        table = ttk.Frame(self, style="CardInner.TFrame")
        table.grid(row=1, column=0, sticky="nsew")
        self.tree = scrolling_table(table, (
            ("order", "STT", 40),
            ("event", "Sự kiện", 105),
            ("attendee", "Người tham dự", 117),
            ("email", "Địa chỉ đã gửi", 142),
            ("type", "Loại thư", 76),
            ("subject", "Tiêu đề", 103),
            ("time", "Thời điểm gửi", 133),
            ("status", "Trạng thái", 174),
        ))
        self.tree.bind("<<TreeviewSelect>>", self._sync_detail)
        self.tree.bind("<Double-1>", self._open_detail)

        footer = ttk.Frame(self, style="Content.TFrame")
        footer.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        self.note = tk.StringVar(self)
        ttk.Label(
            footer, textvariable=self.note, style="Status.TLabel",
        ).pack(side=tk.LEFT)
        self.detail_button = ttk.Button(
            footer, text="Xem chi tiết", style="Outline.TButton",
            command=self._open_detail, state="disabled",
        )
        self.detail_button.pack(side=tk.RIGHT)
        ttk.Button(
            footer, text="Làm mới", style="Outline.TButton",
            command=self._reset,
        ).pack(side=tk.RIGHT, padx=6)

    def _filter(
        self, parent: ttk.Frame, column: int, label: str,
        values: tuple[str, ...],
    ) -> ttk.Combobox:
        parent.columnconfigure(column, weight=1, uniform="email_filter")
        ttk.Label(parent, text=label, style="FormLabel.TLabel").grid(
            row=0, column=column, padx=4, sticky="w",
        )
        combo = ttk.Combobox(
            parent, width=9, state="readonly", font=FONT_BODY,
            values=("Tất cả", *values),
        )
        combo.current(0)
        combo.grid(row=1, column=column, sticky="ew", padx=4, pady=(4, 0))
        combo.bind("<<ComboboxSelected>>", self.refresh)
        return combo

    def open(self) -> None:
        if not self._request:
            self.refresh()

    def _reset(self) -> None:
        for combo in self.filters:
            combo.current(0)
        self.refresh()

    def refresh(self, _event: tk.Event | None = None) -> None:
        service = self._service
        events, attendees = self._events, self._attendees
        if service is None or events is None or attendees is None:
            self.note.set("Chưa kết nối cơ sở dữ liệu.")
            return
        self._request += 1
        request = self._request
        self._loading = True
        self._reading_detail = False
        self._sync_detail()
        self.note.set("Đang tải lịch sử…")
        event_id = _filter_id(self.event_filter, self._event_names)
        attendee_id = _filter_id(self.attendee_filter, self._attendee_names)
        email_type = (None, *EMAIL_TYPES)[max(0, self.type_filter.current())]
        status = (None, *LOG_STATUSES)[max(0, self.status_filter.current())]

        def fetch() -> tuple[list[EmailLog], dict[int, str], dict[int, str]]:
            rows = service.list_logs(
                event_id, attendee_id, status=status, email_type=email_type,
            )
            event_names = {e.event_id: e.title for e in events.list_events()}
            attendee_names = {
                a.attendee_id: a.full_name for a in attendees.list_attendees()
            }
            return rows, event_names, attendee_names

        def success(
            result: tuple[list[EmailLog], dict[int, str], dict[int, str]],
        ) -> None:
            if request != self._request:
                return
            rows, self._event_names, self._attendee_names = result
            _set_options(self.event_filter, self._event_names, event_id)
            _set_options(
                self.attendee_filter, self._attendee_names, attendee_id,
            )
            self._render(rows)
            self._loading = False
            self._sync_detail()

        def failed(_error: Exception) -> None:
            if request != self._request:
                return
            self._loading = False
            self._render([])
            self.note.set("Không thể tải lịch sử. Vui lòng làm mới.")
            self._sync_detail()

        run_async(self, fetch, success, failed)

    def _render(self, rows: list[EmailLog]) -> None:
        self.tree.delete(*self.tree.get_children())
        for index, row in enumerate(rows, 1):
            self.tree.insert("", tk.END, iid=str(row.email_log_id), values=(
                index, self._event_name(row.event_id),
                self._attendee_name(row.attendee_id), row.recipient_email,
                EMAIL_TYPES.get(row.email_type, row.email_type), row.subject,
                format_email_time(row.sent_at),
                LOG_STATUSES.get(row.status, "Không rõ"),
            ))
        self.note.set(
            f"{len(rows)} bản ghi" if rows else "Chưa có lịch sử phù hợp."
        )

    def _event_name(self, event_id: int) -> str:
        return self._event_names.get(event_id, f"Sự kiện #{event_id}")

    def _attendee_name(self, attendee_id: int) -> str:
        return self._attendee_names.get(attendee_id, f"Hồ sơ #{attendee_id}")

    def _sync_detail(self, _event: tk.Event | None = None) -> None:
        ready = bool(self.tree.selection()) and not (
            self._loading or self._reading_detail
        )
        self.detail_button.configure(state="normal" if ready else "disabled")

    def _open_detail(self, _event: tk.Event | None = None) -> None:
        service = self._service
        selected = self.tree.selection()
        if (
            service is None or not selected
            or self._loading or self._reading_detail
        ):
            return
        self._reading_detail = True
        self._sync_detail()
        request = self._request

        def finished(row: EmailLog) -> None:
            if request != self._request:
                return
            self._reading_detail = False
            self._sync_detail()
            if selected != self.tree.selection():
                return
            details = [
                f"Mã lịch sử: {row.email_log_id}",
                f"Sự kiện: {self._event_name(row.event_id)}",
                f"Người tham dự: {self._attendee_name(row.attendee_id)}",
                f"Địa chỉ nhận: {row.recipient_email}",
                f"Loại thư: {EMAIL_TYPES.get(row.email_type, row.email_type)}",
                f"Tiêu đề: {row.subject}",
                f"Trạng thái: {LOG_STATUSES.get(row.status, 'Không rõ')}",
                f"Tạo lúc: {format_email_time(row.created_at)}",
                f"Cập nhật: {format_email_time(row.updated_at)}",
                f"Thời điểm gửi: {format_email_time(row.sent_at)}",
                f"Lỗi gửi: {safe_log_error(row.error_message)}",
                "",
                "Lịch sử chỉ lưu tiêu đề và kết quả gửi. "
                "Nội dung thư không được lưu.",
            ]
            show_email_text(self, "Chi tiết lịch sử gửi", "\n".join(details))

        def failed(_error: Exception) -> None:
            if request != self._request:
                return
            self._reading_detail = False
            self.note.set("Không thể tải chi tiết bản ghi.")
            self._sync_detail()

        log_id = int(selected[0])
        run_async(self, lambda: service.get_log(log_id), finished, failed)
