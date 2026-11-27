"""Màn hình quản lý danh sách địa điểm tổ chức sự kiện."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk, messagebox
from typing import Final

from event_manager.database import DatabaseError
from event_manager.ui.theme import (
    COLOR_CARD_BG,
    COLOR_TEXT_MUTED,
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_PAGE_SUBTITLE,
    FONT_PAGE_TITLE,
    FONT_SECTION,
    FONT_SMALL,
)
from event_manager.ui.views.venue_dialog import VenueDialog
from event_manager.ui.worker import run_async
from event_manager.venue import (
    Venue,
    VenueError,
    VenueInUseError,
    VenueNotFoundError,
)
from event_manager.venue_service import VenueService


FILTER_ALL: Final[str] = "Tất cả"
FILTER_ACTIVE: Final[str] = "Đang hoạt động"
FILTER_INACTIVE: Final[str] = "Ngừng hoạt động"
STATUS_FILTERS: Final[tuple[str, ...]] = (
    FILTER_ALL,
    FILTER_ACTIVE,
    FILTER_INACTIVE,
)


class VenueView(ttk.Frame):
    """Giao diện quản lý địa điểm: tìm kiếm, lọc, danh sách và các thao tác."""

    def __init__(
        self,
        parent: tk.Misc,
        service: VenueService | None = None,
        on_status_change: None = None,
    ) -> None:
        super().__init__(parent, style="Content.TFrame")
        self._service = service
        self._venues_by_id: dict[int, Venue] = {}
        self._selected_venue: Venue | None = None
        self._is_loading = False

        # Biến tìm kiếm và bộ lọc
        self._search_var = tk.StringVar(value="")
        self._filter_var = tk.StringVar(value=FILTER_ALL)
        self._count_var = tk.StringVar(value="Đang tải dữ liệu...")

        self._build_ui()
        if self._service is not None:
            self.refresh()
        else:
            self._count_var.set(
                "Chưa kết nối cơ sở dữ liệu. Hãy kiểm tra cấu hình .env."
            )

    def destroy(self) -> None:
        super().destroy()
        # Giải phóng biến Tcl trên luồng chính ngay khi rời màn hình.
        del self._search_var, self._filter_var, self._count_var

    def _build_ui(self) -> None:
        """Xây dựng header, thanh tìm kiếm/lọc, bảng treeview và nút tác vụ."""
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        # 1. Header (Tiêu đề và nút thêm mới)
        header_frame = ttk.Frame(self, style="Content.TFrame")
        header_frame.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        header_frame.columnconfigure(0, weight=1)

        title_box = ttk.Frame(header_frame, style="Content.TFrame")
        title_box.grid(row=0, column=0, sticky="w")
        ttk.Label(
            title_box,
            text="Quản lý địa điểm",
            style="PageTitle.TLabel",
        ).pack(anchor=tk.W)
        ttk.Label(
            title_box,
            text="Xem, tìm kiếm và quản lý danh sách địa điểm tổ chức sự kiện.",
            style="PageSubtitle.TLabel",
        ).pack(anchor=tk.W, pady=(4, 0))

        self._btn_add = ttk.Button(
            header_frame,
            text="+ Thêm địa điểm",
            style="Primary.TButton",
            command=self._on_add,
            cursor="hand2",
        )
        self._btn_add.grid(row=0, column=1, sticky="e")

        # 2. Card Tìm kiếm và Bộ lọc
        filter_card = ttk.Frame(
            self,
            style="Card.TFrame",
            padding=(18, 14),
        )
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
        self._search_entry.grid(
            row=0, column=1, sticky="ew", padx=(0, 16)
        )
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

        # Cụm nút tìm kiếm & làm mới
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

        # 3. Card Bảng danh sách và nút thao tác
        table_card = ttk.Frame(
            self,
            style="Card.TFrame",
            padding=(20, 18),
        )
        table_card.grid(row=2, column=0, sticky="nsew")
        table_card.columnconfigure(0, weight=1)
        table_card.rowconfigure(1, weight=1)

        # Header bảng: Tiêu đề và tổng số lượng
        table_header = ttk.Frame(table_card, style="CardInner.TFrame")
        table_header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        table_header.columnconfigure(0, weight=1)

        ttk.Label(
            table_header,
            text="Danh sách địa điểm",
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

        columns = ("stt", "name", "address", "capacity", "phone", "status")
        self._tree = ttk.Treeview(
            tree_container,
            columns=columns,
            show="headings",
            selectmode="browse",
        )
        self._tree.grid(row=0, column=0, sticky="nsew")

        # Cấu hình thanh cuộn dọc
        scrollbar_y = ttk.Scrollbar(
            tree_container,
            orient=tk.VERTICAL,
            command=self._tree.yview,
        )
        scrollbar_y.grid(row=0, column=1, sticky="ns")
        self._tree.configure(yscrollcommand=scrollbar_y.set)

        # Cấu hình thanh cuộn ngang
        scrollbar_x = ttk.Scrollbar(
            tree_container,
            orient=tk.HORIZONTAL,
            command=self._tree.xview,
        )
        scrollbar_x.grid(row=1, column=0, sticky="ew")
        self._tree.configure(xscrollcommand=scrollbar_x.set)

        # Định nghĩa tiêu đề và độ rộng từng cột
        self._tree.heading("stt", text="STT", anchor="center")
        self._tree.heading("name", text="Tên địa điểm", anchor="w")
        self._tree.heading("address", text="Địa chỉ", anchor="w")
        self._tree.heading("capacity", text="Sức chứa", anchor="e")
        self._tree.heading("phone", text="Điện thoại", anchor="center")
        self._tree.heading("status", text="Trạng thái", anchor="center")

        self._tree.column("stt", width=50, minwidth=40, anchor="center")
        self._tree.column("name", width=220, minwidth=140, anchor="w")
        self._tree.column("address", width=300, minwidth=180, anchor="w")
        self._tree.column("capacity", width=100, minwidth=80, anchor="e")
        self._tree.column("phone", width=120, minwidth=100, anchor="center")
        self._tree.column("status", width=130, minwidth=110, anchor="center")

        # Gắn thẻ màu trạng thái
        self._tree.tag_configure("active", foreground="#0F172A")
        self._tree.tag_configure("inactive", foreground="#94A3B8")

        # Sự kiện chọn hàng và click đúp
        self._tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self._tree.bind("<Double-1>", lambda _: self._on_edit())

        # 4. Thanh tác vụ dưới bảng (Action toolbar)
        action_bar = ttk.Frame(table_card, style="CardInner.TFrame")
        action_bar.grid(row=2, column=0, sticky="ew", pady=(14, 0))

        self._btn_edit = ttk.Button(
            action_bar,
            text="Chỉnh sửa",
            style="Secondary.TButton",
            command=self._on_edit,
            state="disabled",
            cursor="hand2",
        )
        self._btn_edit.pack(side=tk.LEFT, padx=(0, 8))

        self._btn_toggle_active = ttk.Button(
            action_bar,
            text="Ngừng sử dụng",
            style="Outline.TButton",
            command=self._on_toggle_active,
            state="disabled",
            cursor="hand2",
        )
        self._btn_toggle_active.pack(side=tk.LEFT, padx=(0, 8))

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
        """Tải lại danh sách địa điểm theo điều kiện tìm kiếm và bộ lọc."""
        service = self._service
        if service is None or self._is_loading:
            return

        self._is_loading = True
        self._set_ui_busy(True)
        self._count_var.set("Đang tải dữ liệu...")

        search_text = self._search_var.get().strip()
        filter_selection = self._filter_var.get()
        is_active: bool | None = None
        if filter_selection == FILTER_ACTIVE:
            is_active = True
        elif filter_selection == FILTER_INACTIVE:
            is_active = False

        def task() -> list[Venue]:
            return service.list_venues(
                search=search_text,
                is_active=is_active,
            )

        def on_success(venues: list[Venue]) -> None:
            self._is_loading = False
            self._set_ui_busy(False)
            self._render_venues(venues)

        def on_error(exc: Exception) -> None:
            self._is_loading = False
            self._set_ui_busy(False)
            self._render_venues([])
            self._count_var.set("Lỗi kết nối cơ sở dữ liệu.")
            if isinstance(exc, DatabaseError):
                messagebox.showerror(
                    "Lỗi cơ sở dữ liệu",
                    f"Không thể tải danh sách địa điểm:\n{exc}",
                    parent=self,
                )
            elif isinstance(exc, VenueError):
                messagebox.showerror(
                    "Lỗi dữ liệu",
                    f"Không thể xử lý yêu cầu:\n{exc}",
                    parent=self,
                )
            else:
                messagebox.showerror(
                    "Lỗi hệ thống",
                    f"Đã xảy ra lỗi không mong muốn:\n{exc}",
                    parent=self,
                )

        run_async(self, task, on_success, on_error)

    def _render_venues(self, venues: list[Venue]) -> None:
        """Hiển thị danh sách địa điểm lên Treeview và cập nhật số lượng."""
        # Xóa dữ liệu cũ
        for item in self._tree.get_children():
            self._tree.delete(item)
        self._venues_by_id.clear()
        self._selected_venue = None
        self._update_action_buttons()

        total = len(venues)
        if total == 0:
            self._count_var.set("Tổng số: 0 địa điểm (Không có dữ liệu)")
            return

        self._count_var.set(f"Tổng số: {total} địa điểm")

        for idx, venue in enumerate(venues, start=1):
            self._venues_by_id[venue.venue_id] = venue
            phone = venue.contact_phone if venue.contact_phone else "-"
            status_text = (
                "Đang hoạt động" if venue.is_active else "Ngừng hoạt động"
            )
            tag = "active" if venue.is_active else "inactive"
            capacity_formatted = f"{venue.capacity:,}"

            self._tree.insert(
                "",
                "end",
                iid=str(venue.venue_id),
                values=(
                    idx,
                    venue.name,
                    venue.address,
                    capacity_formatted,
                    phone,
                    status_text,
                ),
                tags=(tag,),
            )

    def _on_tree_select(self, _event: tk.Event[ttk.Treeview]) -> None:
        """Xử lý khi người dùng chọn một dòng trên bảng."""
        selected_items = self._tree.selection()
        if not selected_items:
            self._selected_venue = None
        else:
            venue_id_str = selected_items[0]
            try:
                venue_id = int(venue_id_str)
                self._selected_venue = self._venues_by_id.get(venue_id)
            except ValueError:
                self._selected_venue = None

        self._update_action_buttons()

    def _update_action_buttons(self) -> None:
        """Cập nhật trạng thái các nút bấm tùy theo dòng đang được chọn."""
        if self._selected_venue is None or self._is_loading:
            self._btn_edit.configure(state="disabled")
            self._btn_delete.configure(state="disabled")
            self._btn_toggle_active.configure(
                state="disabled", text="Ngừng sử dụng"
            )
        else:
            self._btn_edit.configure(state="normal")
            self._btn_delete.configure(state="normal")
            self._btn_toggle_active.configure(state="normal")
            if self._selected_venue.is_active:
                self._btn_toggle_active.configure(text="Ngừng sử dụng")
            else:
                self._btn_toggle_active.configure(text="Kích hoạt lại")

    def _set_ui_busy(self, busy: bool) -> None:
        """Khóa các điều khiển khi đang tải hoặc thực hiện thao tác nền."""
        state = "disabled" if busy else "normal"
        self._btn_add.configure(state=state)
        self._btn_search.configure(state=state)
        self._btn_refresh.configure(state=state)
        if busy:
            self._btn_edit.configure(state="disabled")
            self._btn_delete.configure(state="disabled")
            self._btn_toggle_active.configure(state="disabled")

    def _on_search(self) -> None:
        """Thực hiện tìm kiếm hoặc lọc theo trạng thái."""
        self.refresh()

    def _on_refresh(self) -> None:
        """Khôi phục bộ lọc về mặc định và làm mới danh sách."""
        self._search_var.set("")
        self._filter_var.set(FILTER_ALL)
        self.refresh()

    def _on_add(self) -> None:
        """Mở hộp thoại thêm địa điểm mới."""
        if self._service is None:
            messagebox.showwarning(
                "Chưa kết nối",
                "Dịch vụ database chưa sẵn sàng.",
                parent=self,
            )
            return

        VenueDialog(
            parent=self,
            service=self._service,
            venue=None,
            on_success=lambda _: self.refresh(),
        )

    def _on_edit(self) -> None:
        """Mở hộp thoại chỉnh sửa thông tin địa điểm đang chọn."""
        if self._service is None or self._selected_venue is None:
            return

        VenueDialog(
            parent=self,
            service=self._service,
            venue=self._selected_venue,
            on_success=lambda _: self.refresh(),
        )

    def _on_toggle_active(self) -> None:
        """Chuyển đổi trạng thái Ngừng sử dụng hoặc Kích hoạt lại."""
        service = self._service
        if service is None or self._selected_venue is None:
            return

        venue = self._selected_venue
        new_status = not venue.is_active
        action_name = "kích hoạt lại" if new_status else "ngừng sử dụng"

        if not new_status:
            confirm = messagebox.askyesno(
                "Xác nhận ngừng sử dụng",
                f"Bạn có chắc chắn muốn ngừng sử dụng địa điểm '{venue.name}'?\n\n"
                "Địa điểm ngừng sử dụng sẽ không thể chọn cho các sự kiện mới.",
                parent=self,
            )
            if not confirm:
                return

        self._set_ui_busy(True)
        self._count_var.set(f"Đang {action_name} địa điểm...")

        def task() -> Venue:
            return service.set_active(venue.venue_id, new_status)

        def on_success(_updated: Venue) -> None:
            self._set_ui_busy(False)
            messagebox.showinfo(
                "Thành công",
                f"Đã {action_name} địa điểm '{venue.name}'.",
                parent=self,
            )
            self.refresh()

        def on_error(exc: Exception) -> None:
            self._set_ui_busy(False)
            if isinstance(exc, (VenueError, DatabaseError)):
                messagebox.showerror(
                    "Lỗi thao tác",
                    f"Không thể {action_name} địa điểm:\n{exc}",
                    parent=self,
                )
            else:
                messagebox.showerror(
                    "Lỗi hệ thống",
                    f"Đã xảy ra lỗi:\n{exc}",
                    parent=self,
                )
            self.refresh()

        run_async(self, task, on_success, on_error, track_write=True)

    def _on_delete(self) -> None:
        """Xóa địa điểm sau khi người dùng xác nhận."""
        service = self._service
        if service is None or self._selected_venue is None:
            return

        venue = self._selected_venue
        confirm = messagebox.askyesno(
            "Xác nhận xóa địa điểm",
            f"Bạn có chắc chắn muốn xóa địa điểm '{venue.name}'?\n\n"
            "Thao tác này sẽ xóa hoàn toàn địa điểm khỏi hệ thống nếu "
            "chưa có sự kiện nào tham chiếu.",
            parent=self,
        )
        if not confirm:
            return

        self._set_ui_busy(True)
        self._count_var.set("Đang xóa địa điểm...")

        def task() -> None:
            service.delete_venue(venue.venue_id)

        def on_success(_result: None) -> None:
            self._set_ui_busy(False)
            messagebox.showinfo(
                "Thành công",
                f"Đã xóa địa điểm '{venue.name}' thành công.",
                parent=self,
            )
            self.refresh()

        def on_error(exc: Exception) -> None:
            self._set_ui_busy(False)
            if isinstance(exc, VenueInUseError):
                messagebox.showwarning(
                    "Không thể xóa",
                    str(exc),
                    parent=self,
                )
            elif isinstance(exc, (VenueError, DatabaseError)):
                messagebox.showerror(
                    "Lỗi thao tác",
                    f"Không thể xóa địa điểm:\n{exc}",
                    parent=self,
                )
            else:
                messagebox.showerror(
                    "Lỗi hệ thống",
                    f"Đã xảy ra lỗi:\n{exc}",
                    parent=self,
                )
            self.refresh()

        run_async(self, task, on_success, on_error, track_write=True)
