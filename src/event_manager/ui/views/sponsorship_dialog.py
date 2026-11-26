"""Form và chi tiết nhà tài trợ, khoản tài trợ."""

from collections.abc import Callable
from datetime import datetime
from decimal import Context, Decimal, localcontext
import re
import tkinter as tk
from tkinter import ttk

from event_manager.attendee_service import EMAIL_SHAPE
from event_manager.database import DatabaseError
from event_manager.event import Event, EventNotFoundError
from event_manager.registration_service import VIETNAM_TIME
from event_manager.sponsorship import (
    Sponsor,
    SponsorInput,
    Sponsorship,
    SponsorshipError,
    SponsorshipInput,
    SponsorshipValidationError,
)
from event_manager.sponsorship_service import (
    CENT,
    MAX_AMOUNT,
    SponsorshipService,
    SponsorService,
)
from event_manager.ui.theme import COLOR_CARD_BG, FONT_BODY
from event_manager.ui.worker import run_async


STATUS_LABELS = {
    "pledged": "Đã cam kết",
    "received": "Đã nhận",
    "cancelled": "Đã hủy",
}
RECEIVED_FORMAT = "%Y-%m-%d %H:%M:%S"
AMOUNT_PATTERN = re.compile(
    r"(?:[0-9]+|[1-9][0-9]{0,2}(?:,[0-9]{3})+)(?:\.[0-9]+)?"
)


def error_message(error: Exception, operation: str) -> str:
    if isinstance(error, (SponsorshipError, EventNotFoundError)):
        return str(error)
    if isinstance(error, DatabaseError):
        return f"{operation} do lỗi cơ sở dữ liệu. Vui lòng thử lại."
    return f"{operation}. Đã xảy ra lỗi. Vui lòng thử lại."


def _optional(value: str, label: str, limit: int) -> str | None:
    value = value.strip()
    if len(value) > limit:
        raise SponsorshipValidationError(f"{label} tối đa {limit} ký tự.")
    return value or None


def _parse_amount(value: str) -> Decimal:
    value = value.strip()
    if not AMOUNT_PATTERN.fullmatch(value):
        raise SponsorshipValidationError(
            "Nhập số tiền theo dạng 1500000.50 hoặc 1,500,000.50."
        )
    amount = Decimal(value.replace(",", ""))
    if not CENT <= amount <= MAX_AMOUNT:
        raise SponsorshipValidationError(
            "Số tiền phải từ 0.01 đến 9,999,999,999,999.99 VNĐ."
        )
    with localcontext(Context(prec=15)):
        exact_amount = amount.quantize(CENT)
    if amount != exact_amount:
        raise SponsorshipValidationError(
            "Số tiền có tối đa hai chữ số thập phân."
        )
    return exact_amount


def _parse_received_at(value: str) -> datetime:
    value = value.strip()
    try:
        received_at = datetime.strptime(value, RECEIVED_FORMAT)
        if (
            received_at.year < 1000
            or received_at.strftime(RECEIVED_FORMAT) != value
        ):
            raise ValueError
    except ValueError:
        raise SponsorshipValidationError(
            "Nhập ngày nhận theo dạng YYYY-MM-DD HH:MM:SS (giờ Việt Nam)."
        ) from None
    return received_at


class _RecordDialog(tk.Toplevel):
    def __init__(
        self, parent: tk.Misc, title: str, on_saved: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self.withdraw()
        self.title(title)
        self.transient(parent.winfo_toplevel())
        self._on_saved = on_saved
        self._saving = False
        self._fields: list[tk.Widget] = []

        container = ttk.Frame(self, padding=16, style="Content.TFrame")
        container.pack(fill=tk.BOTH, expand=True)
        ttk.Label(container, text=title, style="PageTitle.TLabel").pack(
            anchor="w", pady=(0, 10),
        )
        self._body = ttk.Frame(
            container, padding=(14, 10), style="CardInner.TFrame",
        )
        self._body.pack(fill=tk.BOTH, expand=True)
        self._body.columnconfigure((0, 1), weight=1, uniform="field")
        self._error = ttk.Label(
            container, style="FormError.TLabel", wraplength=490,
            justify="left",
        )
        self._error.pack(fill=tk.X, pady=(4, 6))
        self._footer = ttk.Frame(container, style="Content.TFrame")
        self._footer.pack(fill=tk.X)
        self.cancel_button = ttk.Button(
            self._footer, text="Đóng", style="Outline.TButton",
            command=self._close,
        )
        self.cancel_button.pack(side=tk.RIGHT)
        self.save_button: ttk.Button | None = None
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Escape>", self._close)

    def _place(
        self, widget: tk.Widget, label: str, row: int, column: int,
        span: int = 1,
    ) -> None:
        ttk.Label(self._body, text=label, style="FormLabel.TLabel").grid(
            row=row * 2, column=column, columnspan=span, sticky="w", padx=5,
        )
        widget.grid(
            row=row * 2 + 1, column=column, columnspan=span,
            sticky="ew", padx=5, pady=(3, 8),
        )
        self._fields.append(widget)

    def _entry(
        self, label: str, value: str, row: int, column: int = 0,
        span: int = 1, locked: bool = False,
    ) -> ttk.Entry:
        widget = ttk.Entry(self._body, width=12, font=FONT_BODY)
        widget.insert(0, value)
        if locked:
            widget.configure(state="readonly")
        self._place(widget, label, row, column, span)
        return widget

    def _text(
        self, label: str, value: str, row: int, locked: bool,
    ) -> tk.Text:
        widget = tk.Text(
            self._body, width=1, height=3, wrap="word", font=FONT_BODY,
            background=COLOR_CARD_BG, borderwidth=1, relief="solid",
        )
        widget.insert("1.0", value)
        if locked:
            widget.configure(state="disabled")
        self._place(widget, label, row, 0, 2)
        return widget

    def _open(self, submit: Callable[[], None] | None, caption: str) -> None:
        if submit is not None:
            self.save_button = ttk.Button(
                self._footer, text=caption, style="Primary.TButton",
                command=submit,
            )
            self.save_button.pack(side=tk.RIGHT, padx=(0, 8))
            self.bind("<Return>", lambda event: self._enter(event, submit))
        self.update_idletasks()
        parent = self.master.winfo_toplevel()
        width = max(540, self.winfo_reqwidth())
        # Chừa chỗ cho thông báo để footer vẫn hiện khi form báo lỗi.
        height = self.winfo_reqheight() + 40
        x = max(0, parent.winfo_rootx() + (parent.winfo_width() - width) // 2)
        y = max(
            0, parent.winfo_rooty() + (parent.winfo_height() - height) // 2,
        )
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(width, height)
        self.deiconify()
        self.grab_set()

    def _enter(
        self, event: tk.Event, submit: Callable[[], None],
    ) -> str | None:
        if self._saving:
            return "break"
        if isinstance(event.widget, (tk.Text, ttk.Button)):
            return None
        submit()
        return "break"

    def _close(self, _event: tk.Event | None = None) -> str:
        if not self._saving:
            self.destroy()
        return "break"

    def _save(self, task: Callable[[], object]) -> None:
        if self._saving or self.save_button is None:
            return
        self._saving = True
        controls = [*self._fields, self.save_button, self.cancel_button]
        states = [str(widget.cget("state")) for widget in controls]
        for widget in controls:
            widget.configure(state="disabled")
        self._error.configure(text="Đang lưu…")

        def saved(_value: object) -> None:
            self.destroy()
            self._on_saved()

        def failed(error: Exception) -> None:
            self._saving = False
            for widget, state in zip(controls, states):
                widget.configure(state=state)
            self._error.configure(text=error_message(error, "Không thể lưu"))

        run_async(self, task, saved, failed, track_write=True)


class SponsorDialog(_RecordDialog):
    def __init__(
        self, parent: tk.Misc, service: SponsorService,
        on_saved: Callable[[], None], sponsor: Sponsor | None = None,
        *, read_only: bool = False,
    ) -> None:
        title = (
            "Chi tiết nhà tài trợ" if read_only else
            "Chỉnh sửa nhà tài trợ" if sponsor else "Thêm nhà tài trợ"
        )
        super().__init__(parent, title, on_saved)
        self._service = service
        self._sponsor = sponsor
        self.name_entry = self._entry(
            "Tên nhà tài trợ *", sponsor.name if sponsor else "", 0, span=2,
            locked=read_only,
        )
        self.contact_entry = self._entry(
            "Người liên hệ", (sponsor.contact_person or "") if sponsor else "",
            1, locked=read_only,
        )
        self.phone_entry = self._entry(
            "Điện thoại", (sponsor.phone or "") if sponsor else "",
            1, 1, locked=read_only,
        )
        self.email_entry = self._entry(
            "Email", (sponsor.email or "") if sponsor else "", 2,
            span=2, locked=read_only,
        )
        self.address_entry = self._entry(
            "Địa chỉ", (sponsor.address or "") if sponsor else "", 3,
            span=2, locked=read_only,
        )
        self.notes_text = self._text(
            "Ghi chú", (sponsor.notes or "") if sponsor else "", 4, read_only,
        )
        self.active = tk.BooleanVar(
            self, value=sponsor.is_active if sponsor else True,
        )
        active = ttk.Checkbutton(
            self._body, text="Đang hoạt động", variable=self.active,
            state="disabled" if read_only else "normal",
        )
        active.grid(row=10, column=0, sticky="w", padx=5)
        self._fields.append(active)
        self._open(None if read_only else self._submit, "Lưu nhà tài trợ")
        self.name_entry.focus_set()

    def _submit(self) -> None:
        if self._saving:
            return
        try:
            name = _optional(self.name_entry.get(), "Tên nhà tài trợ", 150)
            if name is None:
                raise SponsorshipValidationError(
                    "Vui lòng nhập tên nhà tài trợ."
                )
            email = _optional(self.email_entry.get(), "Email", 254)
            if email and not EMAIL_SHAPE.fullmatch(email):
                raise SponsorshipValidationError(
                    "Email phải có dạng tên@miền."
                )
            data = SponsorInput(
                name=name, email=email, is_active=self.active.get(),
                contact_person=_optional(
                    self.contact_entry.get(), "Người liên hệ", 150,
                ),
                phone=_optional(self.phone_entry.get(), "Điện thoại", 20),
                address=_optional(self.address_entry.get(), "Địa chỉ", 255),
                notes=_optional(
                    self.notes_text.get("1.0", "end-1c"), "Ghi chú", 500,
                ),
            )
        except SponsorshipValidationError as error:
            self._error.configure(text=str(error))
            return
        sponsor = self._sponsor
        if sponsor is None:
            self._save(lambda: self._service.create_sponsor(data))
        else:
            self._save(
                lambda: self._service.update_sponsor(sponsor.sponsor_id, data)
            )


class SponsorshipDialog(_RecordDialog):
    def __init__(
        self, parent: tk.Misc, service: SponsorshipService,
        events: dict[int, Event], sponsors: dict[int, Sponsor],
        on_saved: Callable[[], None], item: Sponsorship | None = None,
        *, read_only: bool = False, receive: bool = False,
        event_id: int | None = None, sponsor_id: int | None = None,
    ) -> None:
        source = events.get(item.event_id) if item else None
        if item and (source is None or source.status == "cancelled"):
            read_only, receive = True, False
        title = (
            "Chi tiết khoản tài trợ" if read_only else
            "Xác nhận đã nhận" if receive else
            "Chỉnh sửa khoản tài trợ" if item else "Thêm khoản tài trợ"
        )
        super().__init__(parent, title, on_saved)
        self._service = service
        self._item = item
        self._receive = receive
        self._fixed = (
            read_only or receive
            or (item is not None and item.status != "pledged")
        )
        self._event_labels = {
            key: f"{event.title} [#{key}]"
            for key, event in events.items()
            if event.status != "cancelled" or (item and key == item.event_id)
        }
        self._sponsor_labels = {
            key: f"{sponsor.name} [#{key}]" + (
                "" if sponsor.is_active else " (đã ngừng hoạt động)"
            )
            for key, sponsor in sponsors.items()
            if sponsor.is_active or (item and key == item.sponsor_id)
        }
        self.event_combo = self._choice(
            "Sự kiện *", self._event_labels,
            item.event_id if item else event_id, 0, self._fixed,
        )
        self.sponsor_combo = self._choice(
            "Nhà tài trợ *", self._sponsor_labels,
            item.sponsor_id if item else sponsor_id, 1, self._fixed,
        )
        self.amount_entry = self._entry(
            "Số tiền tài trợ (VNĐ) *", f"{item.amount:.2f}" if item else "",
            2, locked=self._fixed,
        )
        status = "received" if receive else item.status if item else "pledged"
        self._entry("Trạng thái", STATUS_LABELS[status], 2, 1, locked=True)
        if receive:
            date_value = datetime.now(VIETNAM_TIME).strftime(RECEIVED_FORMAT)
        else:
            date_value = (
                item.received_at.strftime(RECEIVED_FORMAT)
                if item and item.received_at else ""
            )
        self.received_entry = self._entry(
            "Ngày nhận (YYYY-MM-DD HH:MM:SS, giờ Việt Nam)", date_value, 3,
            span=2, locked=not receive,
        )
        self.benefits_text = self._text(
            "Quyền lợi", (item.benefits or "") if item else "", 4,
            read_only or receive,
        )
        self.notes_text = self._text(
            "Ghi chú", (item.notes or "") if item else "", 5,
            read_only or receive,
        )
        self._open(
            None if read_only else self._submit,
            "Xác nhận đã nhận" if receive else "Lưu khoản tài trợ",
        )
        (self.received_entry if receive else self.amount_entry).focus_set()

    def _choice(
        self, label: str, entries: dict[int, str], selected_id: int | None,
        row: int, locked: bool,
    ) -> ttk.Combobox:
        widget = ttk.Combobox(
            self._body, values=tuple(entries.values()), width=16,
            font=FONT_BODY, state="disabled" if locked else "readonly",
        )
        widget.set(entries.get(selected_id, ""))
        self._place(widget, label, row, 0, 2)
        return widget

    def _submit(self) -> None:
        if self._saving:
            return
        item = self._item
        try:
            if self._fixed and item is not None:
                event_id, sponsor_id = item.event_id, item.sponsor_id
                amount = item.amount
            else:
                event_index = self.event_combo.current()
                sponsor_index = self.sponsor_combo.current()
                if event_index < 0 or sponsor_index < 0:
                    raise SponsorshipValidationError(
                        "Vui lòng chọn sự kiện và nhà tài trợ."
                    )
                event_id = tuple(self._event_labels)[event_index]
                sponsor_id = tuple(self._sponsor_labels)[sponsor_index]
                amount = _parse_amount(self.amount_entry.get())
            status = item.status if item else "pledged"
            received_at = item.received_at if item else None
            if self._receive:
                status = "received"
                received_at = _parse_received_at(self.received_entry.get())
            if self._receive and item is not None:
                benefits, notes = item.benefits, item.notes
            else:
                benefits = _optional(
                    self.benefits_text.get("1.0", "end-1c"), "Quyền lợi", 500,
                )
                notes = _optional(
                    self.notes_text.get("1.0", "end-1c"), "Ghi chú", 500,
                )
            data = SponsorshipInput(
                event_id=event_id, sponsor_id=sponsor_id, amount=amount,
                status=status, received_at=received_at, benefits=benefits,
                notes=notes,
            )
        except SponsorshipValidationError as error:
            self._error.configure(text=str(error))
            return
        if item is None:
            self._save(lambda: self._service.create_sponsorship(data))
        else:
            self._save(lambda: self._service.update_sponsorship(
                item.sponsorship_id, data,
            ))
