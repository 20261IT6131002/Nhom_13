"""Hộp thoại thêm, chỉnh sửa, xem chi tiết và chuyển trạng thái sự kiện."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Callable, Final

from event_manager.event import (
    Event,
    EventCapacityError,
    EventChangedError,
    EventError,
    EventInput,
    EventInUseError,
    EventNotFoundError,
    EventScheduleConflictError,
    EventStatus,
    EventStatusError,
    EventValidationError,
)
from event_manager.event_service import EventService, MAX_BUDGET, STATUS_TRANSITIONS
from event_manager.ui.scroll_panel import ScrollPanel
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
from event_manager.venue import (
    Venue,
    VenueError,
    VenueInactiveError,
    VenueNotFoundError,
)
from event_manager.venue_service import MAX_UNSIGNED_INT, VenueService


STATUS_DISPLAY: Final[dict[str, str]] = {
    "draft": "Bản nháp",
    "scheduled": "Đã lên lịch",
    "completed": "Đã hoàn thành",
    "cancelled": "Đã hủy",
}

STATUS_FROM_DISPLAY: Final[dict[str, EventStatus]] = {
    "Bản nháp": "draft",
    "Đã lên lịch": "scheduled",
    "Đã hoàn thành": "completed",
    "Đã hủy": "cancelled",
}


def _format_form_datetime(value: datetime) -> str:
    precision = "seconds" if value.second else "minutes"
    return value.isoformat(sep=" ", timespec=precision)


def parse_vietnam_datetime(value: str, label: str) -> datetime:
    """Chuyển chuỗi ngày giờ sang datetime chuẩn không múi giờ và không microsecond."""
    cleaned = value.strip()
    if not cleaned:
        raise EventValidationError(f"Vui lòng nhập {label.lower()}.")
    formats = (
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y %H:%M:%S",
    )
    for fmt in formats:
        try:
            dt = datetime.strptime(cleaned, fmt)
            if dt.year < 1000:
                raise EventValidationError(f"{label} có năm không hợp lệ.")
            return dt.replace(microsecond=0)
        except ValueError:
            continue
    raise EventValidationError(
        f"{label} không đúng định dạng YYYY-MM-DD HH:MM (ví dụ: 2030-03-15 09:00)."
    )


def parse_budget(value: str) -> Decimal:
    """Kiểm tra và chuẩn hóa ngân sách sự kiện sang Decimal có tối đa 2 số thập phân."""
    cleaned = value.strip().replace(",", "")
    if not cleaned:
        return Decimal("0.00")
    try:
        budget = Decimal(cleaned)
    except Exception:
        raise EventValidationError("Ngân sách phải là số hợp lệ.")
    if not budget.is_finite() or budget < 0 or budget > MAX_BUDGET:
        raise EventValidationError("Ngân sách phải là số từ 0 đến 9,999,999,999,999.99.")
    quantized = budget.quantize(Decimal("0.01"))
    if budget != quantized:
        raise EventValidationError("Ngân sách có tối đa hai chữ số thập phân.")
    return quantized


def parse_capacity_limit(value: str) -> int | None:
    """Chuyển giới hạn sức chứa từ form thành số nguyên hoặc None nếu để trống."""
    cleaned = value.strip().replace(",", "")
    if not cleaned:
        return None
    try:
        limit = int(cleaned)
    except ValueError:
        raise EventValidationError("Giới hạn sức chứa phải là số nguyên.")
    if not 1 <= limit <= MAX_UNSIGNED_INT:
        raise EventValidationError(
            f"Giới hạn sức chứa phải từ 1 đến {MAX_UNSIGNED_INT:,}."
        )
    return limit


class EventDialog(tk.Toplevel):
    """Cửa sổ modal thêm hoặc cập nhật thông tin sự kiện."""

    def __init__(
        self,
        parent: tk.Misc,
        service: EventService,
        venue_service: VenueService | None = None,
        event: Event | None = None,
        initial_venues: list[Venue] | None = None,
        on_success: Callable[[Event], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._venue_service = venue_service
        self._event = event
        self._on_success = on_success
        self._venues: list[Venue] = []

        is_edit = event is not None
        self.title("Chỉnh sửa sự kiện" if is_edit else "Thêm sự kiện mới")
        self.configure(background=COLOR_APP_BG)
        self.resizable(False, False)

        # Biến form
        self._title_var = tk.StringVar(value=event.title if event else "")
        self._start_at_var = tk.StringVar(
            value=_format_form_datetime(event.start_at) if event else ""
        )
        self._end_at_var = tk.StringVar(
            value=_format_form_datetime(event.end_at) if event else ""
        )
        self._capacity_var = tk.StringVar(
            value=str(event.capacity_limit) if event and event.capacity_limit else ""
        )
        self._budget_var = tk.StringVar(
            value=f"{event.budget:.2f}" if event else "0.00"
        )
        self._status_var = tk.StringVar(
            value=STATUS_DISPLAY.get(event.status, "Bản nháp") if event else "Bản nháp"
        )
        self._error_var = tk.StringVar(value="")

        self._build_ui()
        if initial_venues and (
            event is None or venue_service is None
            or any(venue.venue_id == event.venue_id for venue in initial_venues)
        ):
            self._populate_venues(initial_venues)
        elif self._venue_service:
            self._load_venues()

        self._setup_window(parent)

    def _setup_window(self, parent: tk.Misc) -> None:
        self.transient(parent.winfo_toplevel())
        self.grab_set()
        self.update_idletasks()

        width = min(580, self.winfo_screenwidth() - 24)
        height = min(640, self.winfo_screenheight() - 72)
        parent_root = parent.winfo_toplevel()
        x = parent_root.winfo_rootx() + (parent_root.winfo_width() - width) // 2
        y = parent_root.winfo_rooty() + (parent_root.winfo_height() - height) // 2
        pos_x = max(0, min(x, self.winfo_screenwidth() - width - 16))
        pos_y = max(0, min(y, self.winfo_screenheight() - height - 64))
        self.geometry(f"{width}x{height}+{pos_x}+{pos_y}")

        self.bind("<Escape>", lambda _: self._on_cancel())
        self._title_entry.focus_set()

    def _build_ui(self) -> None:
        container = ttk.Frame(self, style="Content.TFrame", padding=(24, 16))
        container.pack(fill=tk.BOTH, expand=True)

        self._form_scroll = ScrollPanel(
            container, style="CardInner.TFrame", background=COLOR_CARD_BG,
            padding=(20, 16),
        )
        card = self._form_scroll.content

        # 1. Tên sự kiện
        title_box = ttk.Frame(card, style="CardInner.TFrame")
        title_box.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(title_box, text="Tên sự kiện", style="FormLabel.TLabel").pack(side=tk.LEFT)
        ttk.Label(title_box, text=" *", style="FormRequired.TLabel").pack(side=tk.LEFT)

        self._title_entry = ttk.Entry(card, textvariable=self._title_var, font=FONT_BODY)
        self._title_entry.pack(fill=tk.X, pady=(4, 10))

        # 2. Địa điểm tổ chức
        venue_box = ttk.Frame(card, style="CardInner.TFrame")
        venue_box.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(venue_box, text="Địa điểm tổ chức", style="FormLabel.TLabel").pack(side=tk.LEFT)
        ttk.Label(venue_box, text=" *", style="FormRequired.TLabel").pack(side=tk.LEFT)

        self._venue_combo = ttk.Combobox(card, state="readonly", font=FONT_BODY)
        self._venue_combo.pack(fill=tk.X, pady=(4, 10))

        # 3. Thời gian bắt đầu và kết thúc (2 cột)
        time_row = ttk.Frame(card, style="CardInner.TFrame")
        time_row.pack(fill=tk.X, pady=(0, 10))
        time_row.columnconfigure(0, weight=1)
        time_row.columnconfigure(1, weight=1)

        start_col = ttk.Frame(time_row, style="CardInner.TFrame")
        start_col.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        start_box = ttk.Frame(start_col, style="CardInner.TFrame")
        start_box.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(start_box, text="Thời gian bắt đầu", style="FormLabel.TLabel").pack(side=tk.LEFT)
        ttk.Label(start_box, text=" *", style="FormRequired.TLabel").pack(side=tk.LEFT)
        self._start_at_entry = ttk.Entry(start_col, textvariable=self._start_at_var, font=FONT_BODY)
        self._start_at_entry.pack(fill=tk.X, pady=(4, 2))
        ttk.Label(
            start_col,
            text="yyyy-mm-dd hh:mm",
            style="Status.TLabel",
            font=FONT_SMALL,
        ).pack(anchor=tk.W)

        end_col = ttk.Frame(time_row, style="CardInner.TFrame")
        end_col.grid(row=0, column=1, sticky="ew", padx=(8, 0))
        end_box = ttk.Frame(end_col, style="CardInner.TFrame")
        end_box.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(end_box, text="Thời gian kết thúc", style="FormLabel.TLabel").pack(side=tk.LEFT)
        ttk.Label(end_box, text=" *", style="FormRequired.TLabel").pack(side=tk.LEFT)
        self._end_at_entry = ttk.Entry(end_col, textvariable=self._end_at_var, font=FONT_BODY)
        self._end_at_entry.pack(fill=tk.X, pady=(4, 2))
        ttk.Label(
            end_col,
            text="yyyy-mm-dd hh:mm",
            style="Status.TLabel",
            font=FONT_SMALL,
        ).pack(anchor=tk.W)

        # 4. Sức chứa và Ngân sách (2 cột)
        limit_row = ttk.Frame(card, style="CardInner.TFrame")
        limit_row.pack(fill=tk.X, pady=(0, 10))
        limit_row.columnconfigure(0, weight=1)
        limit_row.columnconfigure(1, weight=1)

        cap_col = ttk.Frame(limit_row, style="CardInner.TFrame")
        cap_col.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ttk.Label(cap_col, text="Giới hạn sức chứa (người)", style="FormLabel.TLabel").pack(anchor=tk.W)
        self._capacity_entry = ttk.Entry(cap_col, textvariable=self._capacity_var, font=FONT_BODY)
        self._capacity_entry.pack(fill=tk.X, pady=(4, 2))
        ttk.Label(
            cap_col,
            text="Để trống nếu dùng sức chứa địa điểm",
            style="Status.TLabel",
            font=FONT_SMALL,
        ).pack(anchor=tk.W)

        budget_col = ttk.Frame(limit_row, style="CardInner.TFrame")
        budget_col.grid(row=0, column=1, sticky="ew", padx=(8, 0))
        ttk.Label(budget_col, text="Ngân sách dự kiến (VNĐ)", style="FormLabel.TLabel").pack(anchor=tk.W)
        self._budget_entry = ttk.Entry(budget_col, textvariable=self._budget_var, font=FONT_BODY)
        self._budget_entry.pack(fill=tk.X, pady=(4, 2))
        ttk.Label(
            budget_col,
            text="Tối đa 2 số thập phân (vd: 1500000.00)",
            style="Status.TLabel",
            font=FONT_SMALL,
        ).pack(anchor=tk.W)

        # 5. Trạng thái (khi tạo: chọn Bản nháp/Đã lên lịch; khi sửa: hiển thị cố định)
        status_box = ttk.Frame(card, style="CardInner.TFrame")
        status_box.pack(fill=tk.X, pady=(0, 10))
        if self._event is None:
            ttk.Label(status_box, text="Trạng thái khởi tạo", style="FormLabel.TLabel").pack(anchor=tk.W)
            self._status_combo = ttk.Combobox(
                status_box,
                textvariable=self._status_var,
                values=("Bản nháp", "Đã lên lịch"),
                state="readonly",
                font=FONT_BODY,
            )
            self._status_combo.pack(fill=tk.X, pady=(4, 2))
            ttk.Label(
                status_box,
                text="Trạng thái 'Đã lên lịch' sẽ kiểm tra và giữ lịch địa điểm ngay",
                style="Status.TLabel",
                font=FONT_SMALL,
            ).pack(anchor=tk.W)
        else:
            ttk.Label(status_box, text="Trạng thái hiện tại", style="FormLabel.TLabel").pack(anchor=tk.W)
            status_entry = ttk.Entry(
                status_box,
                textvariable=self._status_var,
                state="disabled",
                font=FONT_BODY,
            )
            status_entry.pack(fill=tk.X, pady=(4, 2))
            ttk.Label(
                status_box,
                text="Chuyển trạng thái được thực hiện bằng nút 'Chuyển trạng thái' ở danh sách",
                style="Status.TLabel",
                font=FONT_SMALL,
            ).pack(anchor=tk.W)

        # 6. Mô tả
        ttk.Label(card, text="Mô tả sự kiện", style="FormLabel.TLabel").pack(anchor=tk.W)
        self._desc_text = tk.Text(
            card,
            height=3,
            font=FONT_BODY,
            wrap=tk.WORD,
            borderwidth=1,
            relief="solid",
            background=COLOR_CARD_BG,
            foreground=COLOR_TEXT_PRIMARY,
        )
        self._desc_text.pack(fill=tk.X, pady=(4, 8))
        if self._event and self._event.description:
            self._desc_text.insert("1.0", self._event.description)

        # 7. Thông báo lỗi
        self._error_label = ttk.Label(
            card,
            textvariable=self._error_var,
            style="FormError.TLabel",
            justify=tk.LEFT,
        )
        self._error_label.bind(
            "<Configure>",
            lambda event: self._error_label.configure(
                wraplength=max(1, event.width - 2),
            ),
        )
        self._error_label.pack(fill=tk.X, pady=(0, 4))

        # 8. Cụm nút thao tác
        btn_panel = ttk.Frame(container, style="Content.TFrame")
        btn_panel.pack(side=tk.BOTTOM, fill=tk.X, pady=(8, 0))
        self._form_scroll.pack(fill=tk.BOTH, expand=True)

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
            text="Lưu sự kiện",
            style="Primary.TButton",
            command=self._on_save,
            cursor="hand2",
        )
        self._btn_save.pack(side=tk.RIGHT)

        # Phím tắt Enter lưu
        self._title_entry.bind("<Return>", lambda _: self._on_save())
        self._start_at_entry.bind("<Return>", lambda _: self._on_save())
        self._end_at_entry.bind("<Return>", lambda _: self._on_save())
        self._capacity_entry.bind("<Return>", lambda _: self._on_save())
        self._budget_entry.bind("<Return>", lambda _: self._on_save())
        for field in (
            self._title_entry, self._venue_combo, self._start_at_entry,
            self._end_at_entry, self._capacity_entry, self._budget_entry,
            self._desc_text, *status_box.winfo_children(),
        ):
            if isinstance(field, (ttk.Entry, ttk.Combobox, tk.Text)):
                field.bind("<FocusIn>", self._form_scroll.reveal)
            if not isinstance(field, tk.Text):
                field.bind("<MouseWheel>", self._form_scroll.scroll)

    def _populate_venues(self, venues: list[Venue]) -> None:
        """Nạp danh sách địa điểm vào combobox."""
        self._venues = venues
        display_values = [
            f"{v.name} (Sức chứa: {v.capacity:,}{' - Ngừng hoạt động' if not v.is_active else ''})"
            for v in venues
        ]
        self._venue_combo["values"] = display_values
        if self._event:
            for idx, v in enumerate(venues):
                if v.venue_id == self._event.venue_id:
                    self._venue_combo.current(idx)
                    break
        elif display_values:
            self._venue_combo.current(0)

    def _load_venues(self) -> None:
        """Tải danh sách địa điểm từ VenueService trong luồng phụ."""
        if self._venue_service is None:
            return

        is_edit = self._event is not None
        target_venue_id = self._event.venue_id if self._event else None

        def task() -> list[Venue]:
            assert self._venue_service is not None
            active_venues = self._venue_service.list_venues(is_active=True)
            if is_edit and target_venue_id is not None:
                if not any(v.venue_id == target_venue_id for v in active_venues):
                    current_venue = self._venue_service.get_venue(
                        target_venue_id
                    )
                    return [current_venue, *active_venues]
            return active_venues

        def on_success(venues: list[Venue]) -> None:
            self._populate_venues(venues)

        def on_error(_exc: Exception) -> None:
            self._show_error("Không thể tải danh sách địa điểm. Hãy thử lại.")

        run_async(self, task, on_success, on_error)

    def _show_error(self, message: str) -> None:
        self._error_var.set(message)

    def _clear_error(self) -> None:
        self._error_var.set("")

    def _validate_client(self) -> tuple[EventInput, EventStatus] | None:
        """Kiểm tra tính hợp lệ cơ bản của dữ liệu nhập phía giao diện."""
        title = self._title_var.get().strip()
        if not title:
            self._show_error("Vui lòng nhập tên sự kiện.")
            self._title_entry.focus_set()
            return None
        if len(title) > 200:
            self._show_error("Tên sự kiện tối đa 200 ký tự.")
            self._title_entry.focus_set()
            return None

        combo_idx = self._venue_combo.current()
        if combo_idx < 0 or combo_idx >= len(self._venues):
            self._show_error("Vui lòng chọn địa điểm tổ chức hợp lệ.")
            self._venue_combo.focus_set()
            return None
        selected_venue = self._venues[combo_idx]

        try:
            start_at = parse_vietnam_datetime(
                self._start_at_var.get(), "Thời gian bắt đầu"
            )
        except EventValidationError as exc:
            self._show_error(str(exc))
            self._start_at_entry.focus_set()
            return None

        try:
            end_at = parse_vietnam_datetime(
                self._end_at_var.get(), "Thời gian kết thúc"
            )
        except EventValidationError as exc:
            self._show_error(str(exc))
            self._end_at_entry.focus_set()
            return None

        if end_at <= start_at:
            self._show_error("Thời gian kết thúc phải sau thời gian bắt đầu.")
            self._end_at_entry.focus_set()
            return None

        try:
            capacity_limit = parse_capacity_limit(self._capacity_var.get())
        except EventValidationError as exc:
            self._show_error(str(exc))
            self._capacity_entry.focus_set()
            return None

        if capacity_limit is not None and capacity_limit > selected_venue.capacity:
            self._show_error(
                f"Giới hạn sức chứa ({capacity_limit:,}) không được vượt quá "
                f"sức chứa địa điểm ({selected_venue.capacity:,})."
            )
            self._capacity_entry.focus_set()
            return None

        try:
            budget = parse_budget(self._budget_var.get())
        except EventValidationError as exc:
            self._show_error(str(exc))
            self._budget_entry.focus_set()
            return None

        description = self._desc_text.get("1.0", tk.END).strip() or None
        if description and len(description.encode("utf-8")) > 65535:
            self._show_error("Mô tả sự kiện vượt quá giới hạn dung lượng cho phép.")
            self._desc_text.focus_set()
            return None

        status: EventStatus = "draft"
        if self._event is None:
            chosen = self._status_var.get()
            status = STATUS_FROM_DISPLAY.get(chosen, "draft")

        event_input = EventInput(
            venue_id=selected_venue.venue_id,
            title=title,
            start_at=start_at,
            end_at=end_at,
            description=description,
            capacity_limit=capacity_limit,
            budget=budget,
        )
        return event_input, status

    def _on_save(self) -> None:
        """Xử lý sự kiện lưu sự kiện qua EventService."""
        if self._btn_save.instate(["disabled"]):
            return

        self._clear_error()
        validated = self._validate_client()
        if validated is None:
            return

        data, initial_status = validated
        self._set_loading(True)

        is_edit = self._event is not None
        event_id = self._event.event_id if self._event else 0

        def task() -> Event:
            if is_edit:
                return self._service.update_event(event_id, data)
            return self._service.create_event(data, status=initial_status)

        def on_success(saved_event: Event) -> None:
            if self._on_success:
                self._on_success(saved_event)
            self.destroy()

        def on_error(exc: Exception) -> None:
            self._set_loading(False)
            if isinstance(exc, (EventCapacityError, EventScheduleConflictError, EventStatusError, EventValidationError)):
                self._show_error(str(exc))
            elif isinstance(exc, (VenueInactiveError, VenueNotFoundError, EventNotFoundError, EventChangedError)):
                self._show_error(str(exc))
            elif isinstance(exc, (EventError, VenueError)):
                self._show_error(str(exc))
            else:
                self._show_error("Không thể lưu sự kiện. Hãy thử lại.")

        run_async(self, task, on_success, on_error, track_write=True)

    def _set_loading(self, loading: bool) -> None:
        if loading:
            self._btn_save.configure(state="disabled", text="Đang lưu...")
            self._btn_cancel.configure(state="disabled")
        else:
            self._btn_save.configure(state="normal", text="Lưu sự kiện")
            self._btn_cancel.configure(state="normal")

    def _on_cancel(self) -> None:
        self.destroy()


class EventDetailDialog(tk.Toplevel):
    """Cửa sổ modal hiển thị đầy đủ thông tin chi tiết của một sự kiện."""

    def __init__(
        self,
        parent: tk.Misc,
        event: Event,
        venue: Venue | None = None,
        on_edit_request: Callable[[Event], None] | None = None,
        on_status_request: Callable[[Event], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._event = event
        self._venue = venue
        self._on_edit_request = on_edit_request
        self._on_status_request = on_status_request

        self.title("Chi tiết sự kiện")
        self.configure(background=COLOR_APP_BG)
        self.resizable(False, False)

        self._build_ui()
        self._setup_window(parent)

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

        self.bind("<Escape>", lambda _: self.destroy())

    def _build_ui(self) -> None:
        container = ttk.Frame(self, style="Content.TFrame", padding=(24, 20))
        container.pack(fill=tk.BOTH, expand=True)

        card = ttk.Frame(container, style="Card.TFrame", padding=(20, 18))
        card.pack(fill=tk.BOTH, expand=True)

        # Header: Tên sự kiện và trạng thái
        ttk.Label(
            card,
            text=self._event.title,
            style="CardTitle.TLabel",
            font=FONT_PAGE_TITLE,
            wraplength=480,
        ).pack(anchor=tk.W)

        status_text = STATUS_DISPLAY.get(self._event.status, self._event.status)
        ttk.Label(
            card,
            text=f"Trạng thái: {status_text} · Mã sự kiện: #{self._event.event_id}",
            style="Status.TLabel",
            font=FONT_BODY_BOLD,
        ).pack(anchor=tk.W, pady=(4, 12))

        ttk.Separator(card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 12))

        # Chi tiết theo bảng lưới
        grid_frame = ttk.Frame(card, style="CardInner.TFrame")
        grid_frame.pack(fill=tk.X)
        grid_frame.columnconfigure(1, weight=1)

        venue_name = self._venue.name if self._venue else f"Mã #{self._event.venue_id}"
        venue_address = f" ({self._venue.address})" if self._venue and self._venue.address else ""
        capacity_info = (
            f"{self._event.capacity_limit:,} người (giới hạn riêng)"
            if self._event.capacity_limit
            else (
                f"{self._venue.capacity:,} người (theo địa điểm)"
                if self._venue
                else "Theo địa điểm"
            )
        )

        rows = [
            ("Địa điểm:", f"{venue_name}{venue_address}"),
            ("Bắt đầu:", self._event.start_at.strftime("%Y-%m-%d %H:%M")),
            ("Kết thúc:", self._event.end_at.strftime("%Y-%m-%d %H:%M")),
            ("Sức chứa:", capacity_info),
            ("Ngân sách dự kiến:", f"{self._event.budget:,.2f} VNĐ"),
            ("Thời điểm tạo:", self._event.created_at.strftime("%Y-%m-%d %H:%M:%S")),
            ("Cập nhật lần cuối:", self._event.updated_at.strftime("%Y-%m-%d %H:%M:%S")),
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

        # Mô tả
        ttk.Label(
            card,
            text="Mô tả / Ghi chú:",
            style="FormLabel.TLabel",
            font=FONT_BODY_BOLD,
        ).pack(anchor=tk.W)
        desc_content = self._event.description or "(Chưa có mô tả)"
        ttk.Label(
            card,
            text=desc_content,
            style="Description.TLabel",
            font=FONT_BODY,
            wraplength=480,
            justify=tk.LEFT,
        ).pack(anchor=tk.W, pady=(4, 0))

        # Cụm nút bấm
        btn_panel = ttk.Frame(container, style="Content.TFrame")
        btn_panel.pack(fill=tk.X, pady=(16, 0))

        ttk.Button(
            btn_panel,
            text="Đóng",
            style="Outline.TButton",
            command=self.destroy,
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        if self._event.status in ("draft", "scheduled") and self._on_status_request:
            ttk.Button(
                btn_panel,
                text="Chuyển trạng thái...",
                style="Secondary.TButton",
                command=self._handle_status,
                cursor="hand2",
            ).pack(side=tk.RIGHT, padx=(0, 8))

        if self._event.status in ("draft", "scheduled") and self._on_edit_request:
            ttk.Button(
                btn_panel,
                text="Chỉnh sửa",
                style="Primary.TButton",
                command=self._handle_edit,
                cursor="hand2",
            ).pack(side=tk.RIGHT, padx=(0, 8))

    def _handle_edit(self) -> None:
        self.destroy()
        if self._on_edit_request:
            self._on_edit_request(self._event)

    def _handle_status(self) -> None:
        self.destroy()
        if self._on_status_request:
            self._on_status_request(self._event)


class EventStatusDialog(tk.Toplevel):
    """Cửa sổ modal chuyển đổi trạng thái sự kiện theo đúng vòng đời nghiệp vụ."""

    def __init__(
        self,
        parent: tk.Misc,
        event: Event,
        service: EventService,
        on_success: Callable[[Event], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._event = event
        self._service = service
        self._on_success = on_success

        self.title("Chuyển trạng thái sự kiện")
        self.configure(background=COLOR_APP_BG)
        self.resizable(False, False)

        allowed_raw = STATUS_TRANSITIONS.get(event.status, ())
        self._allowed_statuses = [
            STATUS_DISPLAY[st] for st in allowed_raw if st in STATUS_DISPLAY
        ]
        self._status_var = tk.StringVar(
            value=self._allowed_statuses[0] if self._allowed_statuses else ""
        )
        self._error_var = tk.StringVar(value="")

        self._build_ui()
        self._setup_window(parent)

    def _setup_window(self, parent: tk.Misc) -> None:
        self.transient(parent.winfo_toplevel())
        self.grab_set()
        self.update_idletasks()

        width = 480
        height = 360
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

        ttk.Label(
            card,
            text=f"Sự kiện: {self._event.title}",
            style="CardTitle.TLabel",
            font=FONT_SECTION,
            wraplength=420,
        ).pack(anchor=tk.W)

        curr_text = STATUS_DISPLAY.get(self._event.status, self._event.status)
        ttk.Label(
            card,
            text=f"Trạng thái hiện tại: {curr_text}",
            style="Status.TLabel",
            font=FONT_BODY_BOLD,
        ).pack(anchor=tk.W, pady=(4, 12))

        ttk.Separator(card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 12))

        ttk.Label(
            card,
            text="Chọn trạng thái mới:",
            style="FormLabel.TLabel",
            font=FONT_BODY_BOLD,
        ).pack(anchor=tk.W)

        self._combo = ttk.Combobox(
            card,
            textvariable=self._status_var,
            values=self._allowed_statuses,
            state="readonly",
            font=FONT_BODY,
        )
        self._combo.pack(fill=tk.X, pady=(6, 10))

        ttk.Label(
            card,
            text=(
                "Lưu ý: Chuyển sang 'Đã lên lịch' sẽ kiểm tra xung đột thời gian tại địa điểm. "
                "Trạng thái 'Đã hoàn thành' và 'Đã hủy' là trạng thái kết thúc."
            ),
            style="Description.TLabel",
            font=FONT_SMALL,
            wraplength=400,
            justify=tk.LEFT,
        ).pack(anchor=tk.W, pady=(0, 10))

        self._error_label = ttk.Label(
            card,
            textvariable=self._error_var,
            style="FormError.TLabel",
            wraplength=400,
            justify=tk.LEFT,
        )
        self._error_label.pack(fill=tk.X, pady=(0, 4))

        btn_panel = ttk.Frame(container, style="Content.TFrame")
        btn_panel.pack(fill=tk.X, pady=(12, 0))

        self._btn_cancel = ttk.Button(
            btn_panel,
            text="Hủy bỏ",
            style="Outline.TButton",
            command=self.destroy,
            cursor="hand2",
        )
        self._btn_cancel.pack(side=tk.RIGHT, padx=(8, 0))

        self._btn_confirm = ttk.Button(
            btn_panel,
            text="Xác nhận chuyển",
            style="Primary.TButton",
            command=self._on_confirm,
            cursor="hand2",
        )
        self._btn_confirm.pack(side=tk.RIGHT)

    def _on_confirm(self) -> None:
        chosen_display = self._status_var.get()
        target_status = STATUS_FROM_DISPLAY.get(chosen_display)
        if target_status is None:
            self._error_var.set("Vui lòng chọn trạng thái mới hợp lệ.")
            return

        confirm = messagebox.askyesno(
            "Xác nhận chuyển trạng thái",
            f"Bạn có chắc chắn muốn chuyển sự kiện '{self._event.title}' sang '{chosen_display}'?",
            parent=self,
        )
        if not confirm:
            return

        self._btn_confirm.configure(state="disabled", text="Đang xử lý...")
        self._btn_cancel.configure(state="disabled")
        self._error_var.set("")

        event_id = self._event.event_id

        def task() -> Event:
            return self._service.set_status(event_id, target_status)

        def on_success(updated_event: Event) -> None:
            messagebox.showinfo(
                "Thành công",
                f"Đã chuyển sự kiện sang trạng thái '{chosen_display}'.",
                parent=self.master,
            )
            if self._on_success:
                self._on_success(updated_event)
            self.destroy()

        def on_error(exc: Exception) -> None:
            self._btn_confirm.configure(state="normal", text="Xác nhận chuyển")
            self._btn_cancel.configure(state="normal")
            if isinstance(exc, (EventScheduleConflictError, EventCapacityError, EventStatusError)):
                self._error_var.set(str(exc))
            elif isinstance(exc, (VenueInactiveError, VenueNotFoundError, EventNotFoundError, EventChangedError)):
                self._error_var.set(str(exc))
            elif isinstance(exc, (EventError, VenueError)):
                self._error_var.set(str(exc))
            else:
                self._error_var.set("Không thể cập nhật trạng thái. Hãy thử lại.")

        run_async(self, task, on_success, on_error, track_write=True)
