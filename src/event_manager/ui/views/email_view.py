"""Soạn, gửi và xem lịch sử email sự kiện."""

from collections.abc import Callable
from datetime import datetime
import tkinter as tk
from tkinter import messagebox, ttk

from event_manager.attendee_service import AttendeeService
from event_manager.config import ConfigurationError
from event_manager.email_log import (
    EmailContent,
    EmailEligibilityError,
    EmailRecipient,
    EmailSendResult,
    EmailType,
)
from event_manager.email_service import EmailService
from event_manager.event import Event
from event_manager.event_service import EventService
from event_manager.registration import Registration
from event_manager.registration_service import (
    VIETNAM_TIME,
    RegistrationService,
)
from event_manager.ui.theme import (
    COLOR_APP_BG, COLOR_BORDER, COLOR_CARD_BG, COLOR_PRIMARY,
    COLOR_TEXT_PRIMARY, FONT_BODY, FONT_BODY_BOLD,
)
from event_manager.ui.views.email_dialog import (
    EMAIL_TYPES, scrolling_table, show_email_text, show_send_results,
)
from event_manager.ui.views.email_history_view import EmailHistoryView
from event_manager.ui.worker import run_async


EVENT_LABELS = {
    "draft": "Bản nháp",
    "scheduled": "Đã lên lịch",
    "completed": "Đã hoàn thành",
    "cancelled": "Đã hủy",
}
REGISTRATION_LABELS = {
    "registered": "Đã đăng ký",
    "attended": "Đã tham dự",
    "absent": "Vắng mặt",
    "cancelled": "Đã hủy",
}
EMPTY_DRAFT = EmailContent("", "")


class EmailView(ttk.Frame):
    def __init__(
        self, parent: tk.Misc, email_service: EmailService | None = None,
        event_service: EventService | None = None,
        attendee_service: AttendeeService | None = None,
        registration_service: RegistrationService | None = None,
    ) -> None:
        super().__init__(parent, style="Content.TFrame")
        self._service = email_service
        self._event_service = event_service
        self._registrations = registration_service
        self._events: dict[int, Event] = {}
        self._recipients: dict[int, EmailRecipient] = {}
        self._drafts: dict[tuple[int, EmailType], EmailContent] = {}
        self._context: tuple[int, EmailType] | None = None
        self._recipient_request = 0
        self._template_request = 0
        self._confirming = False
        self._sending = False
        self._available = False

        ttk.Label(self, text="Quản lý email", style="PageTitle.TLabel").pack(
            anchor="w", pady=(0, 10),
        )
        style = ttk.Style(self)
        style.configure(
            "Email.TNotebook", background=COLOR_APP_BG, borderwidth=0,
        )
        style.configure(
            "Email.TNotebook.Tab", background=COLOR_BORDER,
            foreground=COLOR_TEXT_PRIMARY, font=FONT_BODY_BOLD,
            padding=(14, 7),
        )
        style.map(
            "Email.TNotebook.Tab",
            background=[("selected", COLOR_CARD_BG)],
            foreground=[("selected", COLOR_PRIMARY)],
        )
        self.notebook = ttk.Notebook(self, style="Email.TNotebook")
        self.notebook.pack(fill=tk.BOTH, expand=True)
        self.compose_tab = ttk.Frame(
            self.notebook, padding=10, style="Content.TFrame",
        )
        self.history = EmailHistoryView(
            self.notebook, email_service, event_service, attendee_service,
        )
        self.notebook.add(self.compose_tab, text="Soạn và gửi email")
        self.notebook.add(self.history, text="Lịch sử gửi")
        self._build_compose()
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab)
        self._sync_controls()
        self._load_events()

    def _build_compose(self) -> None:
        tab = self.compose_tab
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(1, weight=1)

        filters = ttk.Frame(tab, padding=8, style="CardInner.TFrame")
        filters.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        filters.columnconfigure(0, weight=3)
        filters.columnconfigure(1, weight=1)
        ttk.Label(filters, text="Sự kiện", style="FormLabel.TLabel").grid(
            row=0, column=0, padx=(0, 8), sticky="w",
        )
        ttk.Label(filters, text="Loại thư", style="FormLabel.TLabel").grid(
            row=0, column=1, sticky="w",
        )
        self.event_combo = ttk.Combobox(
            filters, state="disabled", width=18, font=FONT_BODY,
        )
        self.event_combo.grid(row=1, column=0, sticky="ew", padx=(0, 8))
        self.type_combo = ttk.Combobox(
            filters, values=tuple(EMAIL_TYPES.values()), state="readonly",
            width=14, font=FONT_BODY,
        )
        self.type_combo.current(0)
        self.type_combo.grid(row=1, column=1, sticky="ew")
        for combo in (self.event_combo, self.type_combo):
            combo.bind("<<ComboboxSelected>>", self._change_context)
        self.event_info = tk.StringVar(self, value="Đang tải sự kiện…")
        ttk.Label(
            filters, textvariable=self.event_info, style="FormLabel.TLabel",
            wraplength=545,
        ).grid(row=2, column=0, columnspan=2, sticky="ew", pady=(4, 0))

        work = ttk.Frame(tab, style="Content.TFrame")
        work.grid(row=1, column=0, sticky="nsew")
        work.columnconfigure(0, weight=1, uniform="email_compose")
        work.columnconfigure(1, weight=1, uniform="email_compose")
        work.rowconfigure(0, weight=1)
        self._build_recipients(work)
        self._build_editor(work)

        footer = ttk.Frame(tab, style="Content.TFrame")
        footer.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        footer.columnconfigure(0, weight=1)
        self.send_note = tk.StringVar(self)
        ttk.Label(
            footer, textvariable=self.send_note, style="Status.TLabel",
            wraplength=380,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.send_button = ttk.Button(
            footer, text="Gửi email", style="Primary.TButton",
            command=self._send,
        )
        self.send_button.grid(row=0, column=1, sticky="e")

    def _build_recipients(self, parent: ttk.Frame) -> None:
        card = ttk.Frame(parent, padding=8, style="CardInner.TFrame")
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        card.columnconfigure(0, weight=1)
        card.rowconfigure(2, weight=1)
        ttk.Label(card, text="Người nhận", style="CardTitle.TLabel").grid(
            row=0, column=0, sticky="w",
        )
        tools = ttk.Frame(card, style="CardInner.TFrame")
        tools.grid(row=1, column=0, sticky="ew", pady=(4, 3))
        self.select_all_button = self._small_button(
            tools, "Chọn tất cả", self._select_all,
        )
        self.clear_button = self._small_button(
            tools, "Bỏ chọn", self._clear_selection,
        )
        self.reload_button = self._small_button(
            tools, "Làm mới", self._load_recipients,
        )
        table = ttk.Frame(card, style="CardInner.TFrame")
        table.grid(row=2, column=0, sticky="nsew")
        self.recipient_tree = scrolling_table(table, (
            ("order", "STT", 36),
            ("name", "Họ tên", 110),
            ("email", "Email", 145),
            ("registration", "Đăng ký", 105),
        ), selectmode="extended")
        self.recipient_tree.bind("<<TreeviewSelect>>", self._sync_controls)
        for event in ("<Button-1>", "<KeyPress>"):
            self.recipient_tree.bind(event, self._block_selection)
        self.recipient_note = tk.StringVar(
            self, value="Chọn sự kiện để nạp danh sách.",
        )
        self.selected_note = tk.StringVar(self, value="Đã chọn 0 người")
        for row, variable in enumerate(
            (self.recipient_note, self.selected_note), start=3,
        ):
            ttk.Label(
                card, textvariable=variable, style="CardCount.TLabel",
                wraplength=240, justify="left",
            ).grid(row=row, column=0, sticky="w", pady=(3, 0))

    def _build_editor(self, parent: ttk.Frame) -> None:
        card = ttk.Frame(parent, padding=8, style="CardInner.TFrame")
        card.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        card.columnconfigure(0, weight=1)
        card.rowconfigure(3, weight=1)
        ttk.Label(card, text="Tiêu đề", style="FormLabel.TLabel").grid(
            row=0, column=0, sticky="w",
        )
        self.subject = ttk.Entry(card, width=12, font=FONT_BODY)
        self.subject.grid(row=1, column=0, sticky="ew", pady=(3, 8))
        ttk.Label(card, text="Nội dung", style="FormLabel.TLabel").grid(
            row=2, column=0, sticky="w",
        )
        body = ttk.Frame(card, style="CardInner.TFrame")
        body.grid(row=3, column=0, sticky="nsew", pady=(3, 5))
        scrollbar = ttk.Scrollbar(body, orient="vertical")
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.body = tk.Text(
            body, font=FONT_BODY, wrap="word", width=1, height=3,
            padx=6, pady=5, yscrollcommand=scrollbar.set,
        )
        self.body.pack(fill=tk.BOTH, expand=True)
        scrollbar.configure(command=self.body.yview)
        actions = ttk.Frame(card, style="CardInner.TFrame")
        actions.grid(row=4, column=0, sticky="ew")
        self.template_button = self._small_button(
            actions, "Tạo lại mẫu", self._replace_template,
        )
        self.preview_button = self._small_button(
            actions, "Xem trước", self._preview,
        )

    def _small_button(
        self, parent: ttk.Frame, label: str, command: Callable[[], None],
    ) -> ttk.Button:
        button = ttk.Button(
            parent, text=label, command=command, width=0,
            style="Outline.TButton",
        )
        button.pack(side=tk.LEFT, padx=(0, 4))
        return button

    def _on_tab(self, _event: tk.Event) -> None:
        if self.notebook.select() == str(self.history):
            self.history.open()

    def _load_events(self) -> None:
        events = self._event_service
        if events is None or self._service is None:
            self.event_info.set("Chưa kết nối cơ sở dữ liệu.")
            return

        def loaded(rows: list[Event]) -> None:
            self._events = {event.event_id: event for event in rows}
            labels = tuple(
                f"{event.title} [#{event.event_id}]" for event in rows
            )
            self.event_combo.configure(values=labels)
            self._available = bool(labels)
            self.event_info.set(
                "Chọn sự kiện để soạn thư." if rows else "Chưa có sự kiện."
            )
            self._sync_controls()

        def failed(_error: Exception) -> None:
            self.event_info.set("Không thể tải sự kiện. Hãy mở lại màn hình.")

        run_async(self, events.list_events, loaded, failed)

    def _read_draft(self) -> EmailContent:
        return EmailContent(self.subject.get(), self.body.get("1.0", "end-1c"))

    def _show_draft(self, draft: EmailContent) -> None:
        self.subject.configure(state="normal")
        self.body.configure(state="normal")
        self.subject.delete(0, tk.END)
        self.subject.insert(0, draft.subject)
        self.body.delete("1.0", tk.END)
        self.body.insert("1.0", draft.body)
        self._sync_controls()

    def _change_context(self, _event: tk.Event | None = None) -> None:
        if self._sending or self._confirming:
            return
        previous = self._context
        draft = self._read_draft()
        if previous is not None and (
            draft != EMPTY_DRAFT or previous in self._drafts
        ):
            self._drafts[previous] = draft
        index = self.event_combo.current()
        self._template_request += 1
        self.send_note.set("")
        if index < 0:
            self._context = None
            self._show_draft(EMPTY_DRAFT)
            self._load_recipients()
            return
        event_id = tuple(self._events)[index]
        email_type = tuple(EMAIL_TYPES)[self.type_combo.current()]
        self._context = (event_id, email_type)
        event = self._events[event_id]
        self.event_info.set(
            f"{EVENT_LABELS[event.status]} · Bắt đầu "
            f"{event.start_at:%H:%M %d/%m/%Y} (giờ Việt Nam)"
        )
        self._show_draft(self._drafts.get(self._context, EMPTY_DRAFT))
        self._load_recipients()
        if self._context not in self._drafts:
            self._load_template()

    def _event_can_send(self) -> bool:
        if self._context is None:
            return False
        event = self._events[self._context[0]]
        now = datetime.now(VIETNAM_TIME).replace(tzinfo=None)
        return event.status == "scheduled" and now < event.start_at

    def _load_recipients(self) -> None:
        self._recipient_request += 1
        request = self._recipient_request
        self._recipients = {}
        self.recipient_tree.delete(*self.recipient_tree.get_children())
        self._sync_controls()
        if self._context is None:
            self.recipient_note.set("Chọn sự kiện để nạp danh sách.")
            return
        if not self._event_can_send():
            self.recipient_note.set(
                "Chỉ gửi trước giờ bắt đầu của sự kiện đã lên lịch."
            )
            return
        service, registrations = self._service, self._registrations
        if service is None:
            return
        event_id, email_type = self._context
        self.recipient_note.set("Đang tải người nhận…")

        def fetch() -> tuple[list[EmailRecipient], list[Registration]]:
            rows = service.list_recipients(event_id, email_type)
            records = (
                registrations.list_registrations(event_id)
                if registrations else []
            )
            return rows, records

        def loaded(
            result: tuple[list[EmailRecipient], list[Registration]],
        ) -> None:
            if request != self._recipient_request:
                return
            rows, records = result
            by_attendee = {
                record.attendee_id: record.status for record in records
            }
            self._recipients = {row.attendee_id: row for row in rows}
            for order, row in enumerate(rows, 1):
                status = (
                    REGISTRATION_LABELS.get(
                        by_attendee.get(row.attendee_id, ""), "Chưa đăng ký",
                    ) if registrations else "—"
                )
                self.recipient_tree.insert(
                    "", tk.END, iid=str(row.attendee_id),
                    values=(order, row.full_name, row.email, status),
                )
            self.recipient_note.set(
                f"{len(rows)} người nhận hợp lệ" if rows
                else "Không có người nhận hợp lệ."
            )
            self._sync_controls()

        def failed(error: Exception) -> None:
            if request != self._recipient_request:
                return
            message = "Không thể tải người nhận. Vui lòng làm mới."
            if isinstance(error, EmailEligibilityError):
                message = "Sự kiện không còn đủ điều kiện gửi email."
            self.recipient_note.set(message)
            self._sync_controls()

        run_async(self, fetch, loaded, failed)

    def _replace_template(self) -> None:
        if self._sending or self._confirming or self._context is None:
            return
        if self._read_draft() != EMPTY_DRAFT and not messagebox.askyesno(
            "Tạo lại mẫu", "Thay nội dung đang soạn bằng mẫu của sự kiện này?",
            parent=self,
        ):
            return
        self._load_template()

    def _load_template(self) -> None:
        service, context = self._service, self._context
        if service is None or context is None:
            return
        self._template_request += 1
        request = self._template_request
        original = self._read_draft()

        def completed(draft: EmailContent) -> None:
            if (
                request == self._template_request and not self._sending
                and not self._confirming and self._read_draft() == original
            ):
                self._drafts[context] = draft
                self._show_draft(draft)

        def failed(_error: Exception) -> None:
            if request == self._template_request and not self._sending:
                self.send_note.set(
                    "Không thể tạo mẫu. Bạn có thể soạn nội dung."
                )

        run_async(
            self, lambda: service.build_email(*context), completed, failed,
        )

    def _block_selection(self, _event: tk.Event) -> str | None:
        return "break" if self._sending or self._confirming else None

    def _select_all(self) -> None:
        if not self._sending and not self._confirming:
            self.recipient_tree.selection_set(
                self.recipient_tree.get_children()
            )
            self._sync_controls()

    def _clear_selection(self) -> None:
        if not self._sending and not self._confirming:
            self.recipient_tree.selection_remove(
                self.recipient_tree.selection()
            )
            self._sync_controls()

    def _selected_ids(self) -> tuple[int, ...]:
        return tuple(
            int(key) for key in self.recipient_tree.selection()
            if int(key) in self._recipients
        )

    def _sync_controls(self, _event: tk.Event | None = None) -> None:
        ready = not (self._sending or self._confirming)
        has_context = self._context is not None
        eligible = self._event_can_send()
        selected = self._selected_ids()
        self.selected_note.set(f"Đã chọn {len(selected)} người")
        self.event_combo.configure(
            state="readonly" if ready and self._available else "disabled",
        )
        self.type_combo.configure(state="readonly" if ready else "disabled")
        editor_state = "normal" if ready and has_context else "disabled"
        for widget in (self.subject, self.body):
            widget.configure(state=editor_state)
        for widget, enabled in (
            (self.select_all_button, bool(self._recipients)),
            (self.clear_button, bool(selected)),
            (self.reload_button, has_context),
            (self.template_button, has_context),
            (self.preview_button, has_context),
            (self.send_button, eligible and bool(selected)),
        ):
            state = "normal" if ready and enabled else "disabled"
            widget.configure(state=state)

    def _preview(self) -> None:
        draft = self._read_draft()
        text = f"Tiêu đề: {draft.subject}\n\n{draft.body}"
        show_email_text(self, "Xem trước bản nháp", text)

    def _send(self) -> None:
        service, context = self._service, self._context
        if (
            self._sending or self._confirming or service is None
            or context is None or not self._event_can_send()
        ):
            self._sync_controls()
            return
        ids = self._selected_ids()
        if not ids:
            return
        event_id, email_type = context
        draft = self._read_draft()
        subject = draft.subject.strip()
        if (
            not subject or len(subject) > 255
            or any(
                ord(char) < 32 or ord(char) == 127 for char in draft.subject
            )
        ):
            self.send_note.set(
                "Tiêu đề bắt buộc, tối đa 255 ký tự và không có xuống dòng."
            )
            return
        if not draft.body.strip():
            self.send_note.set("Nội dung email không được để trống.")
            return
        content = EmailContent(subject, draft.body)
        names = {key: self._recipients[key].full_name for key in ids}
        self._confirming = True
        self._sync_controls()
        try:
            confirmed = messagebox.askyesno(
                "Xác nhận gửi email",
                f"Sự kiện: {self._events[event_id].title}\n"
                f"Loại thư: {EMAIL_TYPES[email_type]}\n"
                f"Số người nhận: {len(ids)}\nTiêu đề: {subject}\n\n"
                "Nếu SMTP đã được cấu hình, thao tác này sẽ gửi email thật. "
                "Rời màn hình không hủy thao tác đang gửi.",
                parent=self,
            )
        finally:
            self._confirming = False
        if not self.winfo_exists():
            return
        if not confirmed or not self._event_can_send():
            self._sync_controls()
            return
        self._sending = True
        self._sync_controls()
        self.send_note.set(f"Đang gửi cho {len(ids)} người…")

        def completed(results: list[EmailSendResult]) -> None:
            self._sending = False
            confirmed_count = sum(
                item.status == "sent" and item.history_updated
                for item in results
            )
            self.send_note.set(
                f"Đã gửi và ghi lịch sử: {confirmed_count}/{len(ids)}. "
                "Xem kết quả từng người."
            )
            self._load_recipients()
            self.history.refresh()
            show_send_results(self, results, names)

        def failed(error: Exception) -> None:
            self._sending = False
            self._sync_controls()
            if isinstance(error, ConfigurationError):
                message = (
                    "SMTP chưa được cấu hình hoặc cấu hình chưa hợp lệ. "
                    "Kiểm tra SMTP_HOST, SMTP_PORT, SMTP_SECURITY "
                    "và EMAIL_FROM trong .env."
                )
            else:
                message = (
                    "Không thể xác nhận kết quả gửi. Hãy kiểm tra lịch sử "
                    "trước khi gửi lại."
                )
                self._load_recipients()
                self.history.refresh()
            self.send_note.set(message)
            messagebox.showerror("Quản lý email", message, parent=self)

        run_async(
            self,
            lambda: service.send_batch(event_id, ids, email_type, content),
            completed, failed,
            track_write=True,
        )
