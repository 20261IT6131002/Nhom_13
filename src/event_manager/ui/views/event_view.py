"""Màn hình quản lý danh sách sự kiện."""

from __future__ import annotations

from event_manager.auth_service import SESSION_ACCESS_ERRORS

from decimal import Decimal
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Final

from event_manager.database import DatabaseError
from event_manager.event import (
    Event,
    EventError,
    EventInUseError,
    EventStatus,
)
from event_manager.event_service import EventService
from event_manager.ui.theme import (
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_PAGE_SUBTITLE,
    FONT_PAGE_TITLE,
    FONT_SECTION,
    FONT_SMALL,
)
from event_manager.ui.views.event_dialog import (
    EventDetailDialog,
    EventDialog,
    EventStatusDialog,
    STATUS_DISPLAY,
    STATUS_FROM_DISPLAY,
)
from event_manager.ui.worker import run_async
from event_manager.venue import Venue, VenueError
from event_manager.venue_service import VenueService


FILTER_ALL: Final[str] = "Tất cả"
FILTER_DRAFT: Final[str] = "Bản nháp"
FILTER_SCHEDULED: Final[str] = "Đã lên lịch"
FILTER_COMPLETED: Final[str] = "Đã hoàn thành"
FILTER_CANCELLED: Final[str] = "Đã hủy"

STATUS_FILTERS: Final[tuple[str, ...]] = (
    FILTER_ALL,
    FILTER_DRAFT,
    FILTER_SCHEDULED,
    FILTER_COMPLETED,
    FILTER_CANCELLED,
)


class EventView(ttk.Frame):
    """Giao diện quản lý sự kiện: tìm kiếm, lọc, danh sách và các thao tác nghiệp vụ."""

    def __init__(
        self,
        parent: tk.Misc,
        event_service: EventService | None = None,
        venue_service: VenueService | None = None,
    ) -> None:
        super().__init__(parent, style="Content.TFrame")
        self._event_service = event_service
        self._venue_service = venue_service

        self._events_by_id: dict[int, Event] = {}
        self._venues_by_id: dict[int, Venue] = {}
        self._selected_event: Event | None = None
        self._is_loading = False

        # Biến tìm kiếm và bộ lọc
        self._search_var = tk.StringVar(value="")
        self._filter_var = tk.StringVar(value=FILTER_ALL)
        self._count_var = tk.StringVar(value="Đang tải dữ liệu...")

        self._build_ui()
        if self._event_service is not None:
            self.refresh()
        else:
            self._count_var.set(
                "Chưa kết nối cơ sở dữ liệu. Hãy kiểm tra cấu hình .env."
            )

    def _build_ui(self) -> None:
        """Khởi tạo toàn bộ các thành phần giao diện của màn hình Quản lý sự kiện."""
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        # 1. Header (Tiêu đề và nút thêm sự kiện)
        header_frame = ttk.Frame(self, style="Content.TFrame")
        header_frame.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        header_frame.columnconfigure(0, weight=1)

        title_box = ttk.Frame(header_frame, style="Content.TFrame")
        title_box.grid(row=0, column=0, sticky="w")
        ttk.Label(
            title_box,
            text="Quản lý sự kiện",
            style="PageTitle.TLabel",
        ).pack(anchor=tk.W)
        ttk.Label(
            title_box,
            text="Xem, tìm kiếm và quản lý thông tin, thời gian, địa điểm và trạng thái sự kiện.",
            style="PageSubtitle.TLabel",
        ).pack(anchor=tk.W, pady=(4, 0))

        self._btn_add = ttk.Button(
            header_frame,
            text="+ Thêm sự kiện",
            style="Primary.TButton",
            command=self._on_add,
            cursor="hand2",
        )
        self._btn_add.grid(row=0, column=1, sticky="e")

        # 2. Card Tìm kiếm và Bộ lọc
        filter_card = ttk.Frame(self, style="Card.TFrame", padding=(18, 14))
        filter_card.grid(row=1, column=0, sticky="ew", pady=(0, 16))
        filter_card.columnconfigure(1, weight=1)

        # Cột tìm kiếm
        ttk.Label(
            filter_card,
            text="Tìm kiếm:",
            style="CardTitle.TLabel",
            font=FONT_BODY_BOLD,
        ).grid(row=0, column=0, sticky="w", padx=(0, 8))

        self._search_entry = ttk.Entry(
            filter_card,
            textvariable=self._search_var,
            font=FONT_BODY,
        )
        self._search_entry.grid(row=0, column=1, sticky="ew", padx=(0, 16))
        self._search_entry.bind("<Return>", lambda _: self._on_search())

        # Cột lọc trạng thái
        ttk.Label(
            filter_card,
            text="Trạng thái:",
            style="CardTitle.TLabel",
            font=FONT_BODY_BOLD,
        ).grid(row=0, column=2, sticky="w", padx=(0, 8))

        self._filter_combo = ttk.Combobox(
            filter_card,
            textvariable=self._filter_var,
            values=STATUS_FILTERS,
            state="readonly",
            width=16,
            font=FONT_BODY,
        )
        self._filter_combo.grid(row=0, column=3, sticky="w", padx=(0, 16))
        self._filter_combo.bind(
            "<<ComboboxSelected>>", lambda _: self._on_search()
        )

        # Nút tìm kiếm & làm mới
        btn_box = ttk.Frame(filter_card, style="CardInner.TFrame")
        btn_box.grid(row=0, column=4, sticky="e")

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

        # 3. Card Bảng danh sách và các nút tác vụ
        table_card = ttk.Frame(self, style="Card.TFrame", padding=(20, 18))
        table_card.grid(row=2, column=0, sticky="nsew")
        table_card.columnconfigure(0, weight=1)
        table_card.rowconfigure(1, weight=1)

        # Header bảng: Tiêu đề và tổng số lượng
        table_header = ttk.Frame(table_card, style="CardInner.TFrame")
        table_header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        table_header.columnconfigure(0, weight=1)

        ttk.Label(
            table_header,
            text="Danh sách sự kiện",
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

        # Container bảng và thanh cuộn
        tree_container = ttk.Frame(table_card, style="CardInner.TFrame")
        tree_container.grid(row=1, column=0, sticky="nsew")
        tree_container.columnconfigure(0, weight=1)
        tree_container.rowconfigure(0, weight=1)

        columns = (
            "stt",
            "title",
            "venue",
            "start_at",
            "end_at",
            "capacity",
            "budget",
            "status",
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

        # Định nghĩa tiêu đề và độ rộng từng cột
        self._tree.heading("stt", text="STT", anchor="center")
        self._tree.heading("title", text="Tên sự kiện", anchor="w")
        self._tree.heading("venue", text="Địa điểm", anchor="w")
        self._tree.heading("start_at", text="Bắt đầu", anchor="center")
        self._tree.heading("end_at", text="Kết thúc", anchor="center")
        self._tree.heading("capacity", text="Giới hạn sức chứa", anchor="e")
        self._tree.heading("budget", text="Ngân sách (VNĐ)", anchor="e")
        self._tree.heading("status", text="Trạng thái", anchor="center")

        self._tree.column("stt", width=45, minwidth=35, anchor="center")
        self._tree.column("title", width=220, minwidth=140, anchor="w")
        self._tree.column("venue", width=180, minwidth=120, anchor="w")
        self._tree.column("start_at", width=135, minwidth=115, anchor="center")
        self._tree.column("end_at", width=135, minwidth=115, anchor="center")
        self._tree.column("capacity", width=120, minwidth=90, anchor="e")
        self._tree.column("budget", width=120, minwidth=95, anchor="e")
        self._tree.column("status", width=120, minwidth=100, anchor="center")

        # Màu sắc phân loại trạng thái
        self._tree.tag_configure("draft", foreground="#64748B")
        self._tree.tag_configure("scheduled", foreground="#2563EB")
        self._tree.tag_configure("completed", foreground="#16A34A")
        self._tree.tag_configure("cancelled", foreground="#DC2626")

        self._tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self._tree.bind("<Double-1>", self._on_double_click)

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

        self._btn_edit = ttk.Button(
            action_bar,
            text="Chỉnh sửa",
            style="Outline.TButton",
            command=self._on_edit,
            state="disabled",
            cursor="hand2",
        )
        self._btn_edit.pack(side=tk.LEFT, padx=(0, 8))

        self._btn_status = ttk.Button(
            action_bar,
            text="Chuyển trạng thái...",
            style="Outline.TButton",
            command=self._on_status,
            state="disabled",
            cursor="hand2",
        )
        self._btn_status.pack(side=tk.LEFT, padx=(0, 8))

        self._btn_delete = ttk.Button(
            action_bar,
            text="Xóa",
            style="Danger.TButton",
            command=self._on_delete,
            state="disabled",
            cursor="hand2",
        )
        self._btn_delete.pack(side=tk.LEFT)

    def refresh(self) -> None:
        """Tải lại danh sách sự kiện và địa điểm đồng thời trong luồng nền."""
        if self._event_service is None or self._is_loading:
            return

        self._is_loading = True
        self._set_ui_busy(True)
        self._count_var.set("Đang tải dữ liệu...")

        search_text = self._search_var.get().strip()
        filter_selection = self._filter_var.get()
        status_filter: EventStatus | None = (
            None if filter_selection == FILTER_ALL
            else STATUS_FROM_DISPLAY.get(filter_selection)
        )

        def task() -> tuple[list[Event], dict[int, Venue] | None]:
            assert self._event_service is not None
            events = self._event_service.list_events(
                search=search_text, status=status_filter
            )
            venues_map: dict[int, Venue] = {}
            if self._venue_service is not None:
                try:
                    all_venues = self._venue_service.list_venues()
                    venues_map = {v.venue_id: v for v in all_venues}
                except SESSION_ACCESS_ERRORS:
                    raise
                except Exception:
                    return events, None
            return events, venues_map

        def on_success(
            result: tuple[list[Event], dict[int, Venue] | None],
        ) -> None:
            self._is_loading = False
            self._set_ui_busy(False)
            events, venues_map = result
            self._venues_by_id = venues_map or {}
            self._render_events(events)
            if venues_map is None:
                self._count_var.set(
                    f"{self._count_var.get()} · Chưa tải được tên địa điểm."
                )

        def on_error(exc: Exception) -> None:
            self._is_loading = False
            self._set_ui_busy(False)
            self._render_events([])
            self._count_var.set("Lỗi kết nối cơ sở dữ liệu.")
            if isinstance(exc, DatabaseError):
                messagebox.showerror(
                    "Lỗi cơ sở dữ liệu",
                    "Không thể tải danh sách sự kiện. Hãy thử lại.",
                    parent=self,
                )
            elif isinstance(exc, (EventError, VenueError)):
                messagebox.showerror(
                    "Lỗi dữ liệu",
                    f"Không thể xử lý yêu cầu:\n{exc}",
                    parent=self,
                )
            else:
                messagebox.showerror(
                    "Lỗi hệ thống",
                    "Không thể tải danh sách sự kiện. Hãy thử lại.",
                    parent=self,
                )

        run_async(self, task, on_success, on_error)

    def _render_events(self, events: list[Event]) -> None:
        """Hiển thị danh sách sự kiện lên Treeview."""
        for item in self._tree.get_children():
            self._tree.delete(item)
        self._events_by_id.clear()
        self._selected_event = None
        self._update_action_buttons()

        total = len(events)
        if total == 0:
            self._count_var.set("Tổng số: 0 sự kiện (Không có dữ liệu)")
            return

        self._count_var.set(f"Tổng số: {total} sự kiện")

        for idx, event in enumerate(events, start=1):
            self._events_by_id[event.event_id] = event

            venue = self._venues_by_id.get(event.venue_id)
            venue_name = venue.name if venue else f"Mã #{event.venue_id}"
            start_str = event.start_at.strftime("%Y-%m-%d %H:%M")
            end_str = event.end_at.strftime("%Y-%m-%d %H:%M")

            if event.capacity_limit is not None:
                cap_str = f"{event.capacity_limit:,}"
            elif venue:
                cap_str = f"Theo ĐĐ ({venue.capacity:,})"
            else:
                cap_str = "Theo địa điểm"

            budget_str = f"{event.budget:,.2f}"
            status_text = STATUS_DISPLAY.get(event.status, event.status)
            tag = event.status

            self._tree.insert(
                "",
                "end",
                iid=str(event.event_id),
                values=(
                    idx,
                    event.title,
                    venue_name,
                    start_str,
                    end_str,
                    cap_str,
                    budget_str,
                    status_text,
                ),
                tags=(tag,),
            )

    def _on_tree_select(self, _event: tk.Event[ttk.Treeview]) -> None:
        """Xử lý khi người dùng chọn dòng trên bảng."""
        selected_items = self._tree.selection()
        if not selected_items:
            self._selected_event = None
        else:
            event_id_str = selected_items[0]
            try:
                event_id = int(event_id_str)
                self._selected_event = self._events_by_id.get(event_id)
            except ValueError:
                self._selected_event = None

        self._update_action_buttons()

    def _on_double_click(self, _event: tk.Event[ttk.Treeview]) -> None:
        """Nhấp đúp chuột vào sự kiện để xem chi tiết hoặc chỉnh sửa."""
        if self._selected_event is None:
            return
        if self._selected_event.status in ("draft", "scheduled"):
            self._on_edit()
        else:
            self._on_view_detail()

    def _update_action_buttons(self) -> None:
        """Bật/tắt các nút tác vụ phù hợp với trạng thái của sự kiện được chọn."""
        if self._selected_event is None or self._is_loading:
            self._btn_view.configure(state="disabled")
            self._btn_edit.configure(state="disabled")
            self._btn_status.configure(state="disabled")
            self._btn_delete.configure(state="disabled")
            return

        self._btn_view.configure(state="normal")
        self._btn_delete.configure(state="normal")

        # Chỉ sự kiện nháp hoặc đã lên lịch mới cho phép sửa hoặc chuyển trạng thái
        if self._selected_event.status in ("draft", "scheduled"):
            self._btn_edit.configure(state="normal")
            self._btn_status.configure(state="normal")
        else:
            self._btn_edit.configure(state="disabled")
            self._btn_status.configure(state="disabled")

    def _set_ui_busy(self, busy: bool) -> None:
        """Vô hiệu hóa điều khiển khi đang tải hoặc thao tác nền."""
        state = "disabled" if busy else "normal"
        self._btn_add.configure(state=state)
        self._btn_search.configure(state=state)
        self._btn_refresh.configure(state=state)
        if busy:
            self._btn_view.configure(state="disabled")
            self._btn_edit.configure(state="disabled")
            self._btn_status.configure(state="disabled")
            self._btn_delete.configure(state="disabled")

    def _on_search(self) -> None:
        self.refresh()

    def _on_refresh(self) -> None:
        self._search_var.set("")
        self._filter_var.set(FILTER_ALL)
        self.refresh()

    def _on_add(self) -> None:
        """Mở hộp thoại thêm sự kiện mới."""
        if self._event_service is None:
            messagebox.showwarning(
                "Chưa kết nối",
                "Dịch vụ sự kiện chưa sẵn sàng.",
                parent=self,
            )
            return

        # Nạp các địa điểm đang hoạt động cho sự kiện mới
        active_venues = [v for v in self._venues_by_id.values() if v.is_active]

        EventDialog(
            parent=self,
            service=self._event_service,
            venue_service=self._venue_service,
            event=None,
            initial_venues=active_venues,
            on_success=lambda _: self.refresh(),
        )

    def _on_edit(self) -> None:
        """Mở hộp thoại chỉnh sửa sự kiện."""
        if self._event_service is None or self._selected_event is None:
            return

        if self._selected_event.status in ("completed", "cancelled"):
            messagebox.showinfo(
                "Không thể chỉnh sửa",
                f"Sự kiện ở trạng thái '{STATUS_DISPLAY.get(self._selected_event.status)}' "
                "đã kết thúc và không thể chỉnh sửa thông tin.",
                parent=self,
            )
            return

        # Khi sửa, hiển thị cả địa điểm hiện tại dù địa điểm đó đã ngừng hoạt động
        candidate_venues = [
            v for v in self._venues_by_id.values()
            if v.is_active or v.venue_id == self._selected_event.venue_id
        ]

        EventDialog(
            parent=self,
            service=self._event_service,
            venue_service=self._venue_service,
            event=self._selected_event,
            initial_venues=candidate_venues,
            on_success=lambda _: self.refresh(),
        )

    def _on_view_detail(self) -> None:
        """Mở hộp thoại xem toàn bộ chi tiết sự kiện."""
        if self._selected_event is None:
            return

        venue = self._venues_by_id.get(self._selected_event.venue_id)
        EventDetailDialog(
            parent=self,
            event=self._selected_event,
            venue=venue,
            on_edit_request=lambda _: self._on_edit(),
            on_status_request=lambda _: self._on_status(),
        )

    def _on_status(self) -> None:
        """Mở hộp thoại chuyển trạng thái sự kiện."""
        if self._event_service is None or self._selected_event is None:
            return

        if self._selected_event.status in ("completed", "cancelled"):
            messagebox.showinfo(
                "Trạng thái kết thúc",
                f"Sự kiện đang ở trạng thái '{STATUS_DISPLAY.get(self._selected_event.status)}' "
                "và không thể chuyển tiếp.",
                parent=self,
            )
            return

        EventStatusDialog(
            parent=self,
            event=self._selected_event,
            service=self._event_service,
            on_success=lambda _: self.refresh(),
        )

    def _on_delete(self) -> None:
        """Xác nhận và xóa sự kiện qua EventService."""
        if self._event_service is None or self._selected_event is None:
            return

        event = self._selected_event
        confirm = messagebox.askyesno(
            "Xác nhận xóa sự kiện",
            f"Bạn có chắc chắn muốn xóa sự kiện '{event.title}'?\n\n"
            "Thao tác này sẽ xóa hoàn toàn sự kiện khỏi hệ thống nếu "
            "chưa có dữ liệu tham chiếu (đăng ký, chi phí, tài trợ, email).",
            parent=self,
        )
        if not confirm:
            return

        self._set_ui_busy(True)
        self._count_var.set("Đang xóa sự kiện...")

        def task() -> None:
            assert self._event_service is not None
            self._event_service.delete_event(event.event_id)

        def on_success(_result: None) -> None:
            self._set_ui_busy(False)
            messagebox.showinfo(
                "Thành công",
                f"Đã xóa sự kiện '{event.title}' thành công.",
                parent=self,
            )
            self.refresh()

        def on_error(exc: Exception) -> None:
            self._set_ui_busy(False)
            if isinstance(exc, EventInUseError):
                messagebox.showwarning(
                    "Không thể xóa",
                    str(exc),
                    parent=self,
                )
            elif isinstance(exc, EventError):
                messagebox.showerror(
                    "Lỗi thao tác",
                    f"Không thể xóa sự kiện:\n{exc}",
                    parent=self,
                )
            elif isinstance(exc, DatabaseError):
                messagebox.showerror(
                    "Lỗi cơ sở dữ liệu",
                    "Không thể xóa sự kiện. Hãy thử lại.",
                    parent=self,
                )
            else:
                messagebox.showerror(
                    "Lỗi hệ thống",
                    "Không thể xóa sự kiện. Hãy thử lại.",
                    parent=self,
                )
            self.refresh()

        run_async(self, task, on_success, on_error, track_write=True)
