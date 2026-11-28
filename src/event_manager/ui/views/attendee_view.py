"""Màn hình quản lý danh sách người tham dự."""

from __future__ import annotations

from collections.abc import Callable
from itertools import islice
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Final

from event_manager.attendee import (
    Attendee,
    AttendeeError,
    AttendeeInUseError,
    AttendeeNotFoundError,
)
from event_manager.attendee_service import AttendeeService
from event_manager.database import DatabaseError, DatabaseUnavailableError
from event_manager.ui.theme import (
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_PAGE_SUBTITLE,
    FONT_PAGE_TITLE,
    FONT_SECTION,
    FONT_SMALL,
)
from event_manager.ui.views.attendee_dialog import (
    AttendeeDetailDialog,
    AttendeeDialog,
)
from event_manager.ui.worker import run_async


ROWS_PER_BATCH = 500


class AttendeeView(ttk.Frame):
    """Giao diện quản lý người tham dự: tìm kiếm, danh sách và các thao tác nghiệp vụ."""

    def __init__(
        self,
        parent: tk.Misc,
        service: AttendeeService | None = None,
    ) -> None:
        super().__init__(parent, style="Content.TFrame")
        self._service = service

        self._attendees_by_id: dict[int, Attendee] = {}
        self._selected_attendee: Attendee | None = None
        self._is_loading = False
        self._render_job: str | None = None

        # Biến tìm kiếm và số lượng
        self._search_var = tk.StringVar(value="")
        self._count_var = tk.StringVar(value="Đang tải dữ liệu...")

        self._build_ui()
        if self._service is not None:
            self.refresh()
        else:
            self._count_var.set(
                "Chưa kết nối cơ sở dữ liệu. Hãy kiểm tra cấu hình .env."
            )

    def _build_ui(self) -> None:
        """Khởi tạo toàn bộ các thành phần giao diện của màn hình Quản lý người tham dự."""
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
            text="Quản lý người tham dự",
            style="PageTitle.TLabel",
        ).pack(anchor=tk.W)
        ttk.Label(
            title_box,
            text="Xem, tìm kiếm và quản lý thông tin danh sách người tham dự sự kiện.",
            style="PageSubtitle.TLabel",
        ).pack(anchor=tk.W, pady=(4, 0))

        self._btn_add = ttk.Button(
            header_frame,
            text="+ Thêm người tham dự",
            style="Primary.TButton",
            command=self._on_add,
            cursor="hand2",
        )
        self._btn_add.grid(row=0, column=1, sticky="e")

        # 2. Card Tìm kiếm
        search_card = ttk.Frame(self, style="Card.TFrame", padding=(18, 14))
        search_card.grid(row=1, column=0, sticky="ew", pady=(0, 16))
        search_card.columnconfigure(1, weight=1)

        ttk.Label(
            search_card,
            text="Tìm kiếm:",
            style="CardTitle.TLabel",
            font=FONT_BODY_BOLD,
        ).grid(row=0, column=0, sticky="w", padx=(0, 8))

        self._search_entry = ttk.Entry(
            search_card,
            textvariable=self._search_var,
            font=FONT_BODY,
        )
        self._search_entry.grid(row=0, column=1, sticky="ew", padx=(0, 16))
        self._search_entry.bind("<Return>", lambda _: self._on_search())

        btn_box = ttk.Frame(search_card, style="CardInner.TFrame")
        btn_box.grid(row=0, column=2, sticky="e")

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
            text="Danh sách người tham dự",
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

        columns = ("stt", "full_name", "email", "phone", "organization", "notes")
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
        self._tree.heading("full_name", text="Họ và tên", anchor="w")
        self._tree.heading("email", text="Email", anchor="w")
        self._tree.heading("phone", text="Điện thoại", anchor="center")
        self._tree.heading("organization", text="Tổ chức", anchor="w")
        self._tree.heading("notes", text="Ghi chú", anchor="w")

        self._tree.column("stt", width=45, minwidth=35, anchor="center")
        self._tree.column("full_name", width=200, minwidth=140, anchor="w")
        self._tree.column("email", width=220, minwidth=160, anchor="w")
        self._tree.column("phone", width=120, minwidth=100, anchor="center")
        self._tree.column("organization", width=180, minwidth=120, anchor="w")
        self._tree.column("notes", width=200, minwidth=120, anchor="w")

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
        """Tải lại danh sách người tham dự theo từ khóa tìm kiếm trong luồng nền."""
        if self._service is None or self._is_loading:
            return

        self._is_loading = True
        self._set_ui_busy(True)
        self._count_var.set("Đang tải dữ liệu...")

        search_text = self._search_var.get().strip()

        def task() -> list[Attendee]:
            assert self._service is not None
            return self._service.list_attendees(search=search_text)

        def finish() -> None:
            self._is_loading = False
            self._set_ui_busy(False)
            self._update_action_buttons()

        def on_success(attendees: list[Attendee]) -> None:
            self._render_attendees(attendees, on_complete=finish)

        def on_error(exc: Exception) -> None:
            self._render_attendees([])
            finish()
            self._count_var.set("Lỗi kết nối cơ sở dữ liệu.")
            if isinstance(exc, DatabaseError):
                message = (
                    "Không thể kết nối MySQL Server. Hãy thử lại."
                    if isinstance(exc, DatabaseUnavailableError)
                    else "Không thể tải danh sách người tham dự. Hãy thử lại."
                )
                messagebox.showerror(
                    "Lỗi cơ sở dữ liệu", message, parent=self,
                )
            elif isinstance(exc, AttendeeError):
                messagebox.showerror(
                    "Lỗi dữ liệu",
                    f"Không thể xử lý yêu cầu:\n{exc}",
                    parent=self,
                )
            else:
                messagebox.showerror(
                    "Lỗi hệ thống",
                    "Không thể tải danh sách người tham dự. Hãy thử lại.",
                    parent=self,
                )

        run_async(self, task, on_success, on_error)

    def _render_attendees(
        self, attendees: list[Attendee],
        *, on_complete: Callable[[], None] | None = None,
    ) -> None:
        """Hiển thị danh sách người tham dự lên Treeview."""
        self._cancel_render()
        self._tree.delete(*self._tree.get_children())
        self._attendees_by_id.clear()
        self._selected_attendee = None
        self._update_action_buttons()
        total = len(attendees)
        rows = enumerate(attendees, start=1)
        if total > ROWS_PER_BATCH:
            self._count_var.set("Đang hiển thị danh sách…")

        def insert_batch() -> None:
            self._render_job = None
            index = 0
            for index, attendee in islice(rows, ROWS_PER_BATCH):
                self._attendees_by_id[attendee.attendee_id] = attendee
                self._tree.insert(
                    "", "end", iid=str(attendee.attendee_id),
                    values=(
                        index, attendee.full_name, attendee.email,
                        attendee.phone or "-", attendee.organization or "-",
                        attendee.notes or "-",
                    ),
                )
            if index < total:
                self._render_job = self.after(1, insert_batch)
                return
            self._count_var.set(
                f"Tổng số: {total} người tham dự" if total
                else "Tổng số: 0 người tham dự (Không có dữ liệu)"
            )
            if on_complete is not None:
                on_complete()

        insert_batch()

    def _cancel_render(self) -> None:
        if self._render_job is not None:
            self.after_cancel(self._render_job)
            self._render_job = None

    def destroy(self) -> None:
        self._cancel_render()
        super().destroy()

    def _on_tree_select(self, _event: tk.Event[ttk.Treeview]) -> None:
        """Xử lý khi người dùng chọn dòng trên bảng."""
        selected_items = self._tree.selection()
        if not selected_items:
            self._selected_attendee = None
        else:
            attendee_id_str = selected_items[0]
            try:
                attendee_id = int(attendee_id_str)
                self._selected_attendee = self._attendees_by_id.get(attendee_id)
            except ValueError:
                self._selected_attendee = None

        self._update_action_buttons()

    def _on_double_click(self, _event: tk.Event[ttk.Treeview]) -> None:
        """Nhấp đúp chuột vào người tham dự để chỉnh sửa thông tin."""
        if self._selected_attendee is not None:
            self._on_edit()

    def _update_action_buttons(self) -> None:
        """Bật/tắt các nút tác vụ phù hợp với dòng đang được chọn."""
        if self._selected_attendee is None or self._is_loading:
            self._btn_view.configure(state="disabled")
            self._btn_edit.configure(state="disabled")
            self._btn_delete.configure(state="disabled")
        else:
            self._btn_view.configure(state="normal")
            self._btn_edit.configure(state="normal")
            self._btn_delete.configure(state="normal")

    def _set_ui_busy(self, busy: bool) -> None:
        """Vô hiệu hóa điều khiển khi đang tải hoặc thao tác nền."""
        state = "disabled" if busy else "normal"
        self._btn_add.configure(state=state)
        self._btn_search.configure(state=state)
        self._btn_refresh.configure(state=state)
        if busy:
            self._btn_view.configure(state="disabled")
            self._btn_edit.configure(state="disabled")
            self._btn_delete.configure(state="disabled")

    def _on_search(self) -> None:
        self.refresh()

    def _on_refresh(self) -> None:
        self._search_var.set("")
        self.refresh()

    def _on_add(self) -> None:
        """Mở hộp thoại thêm người tham dự mới."""
        if self._service is None:
            messagebox.showwarning(
                "Chưa kết nối",
                "Dịch vụ người tham dự chưa sẵn sàng.",
                parent=self,
            )
            return

        AttendeeDialog(
            parent=self,
            service=self._service,
            attendee=None,
            on_success=lambda _: self.refresh(),
        )

    def _on_edit(self) -> None:
        """Mở hộp thoại chỉnh sửa người tham dự đang chọn."""
        if (
            self._service is None
            or self._selected_attendee is None
            or self._is_loading
        ):
            return

        AttendeeDialog(
            parent=self,
            service=self._service,
            attendee=self._selected_attendee,
            on_success=lambda _: self.refresh(),
        )

    def _on_view_detail(self) -> None:
        """Mở hộp thoại xem chi tiết người tham dự đang chọn."""
        if self._selected_attendee is None or self._is_loading:
            return

        AttendeeDetailDialog(
            parent=self,
            attendee=self._selected_attendee,
            on_edit_request=lambda _: self._on_edit(),
        )

    def _on_delete(self) -> None:
        """Xác nhận và xóa người tham dự qua AttendeeService."""
        if (
            self._service is None
            or self._selected_attendee is None
            or self._is_loading
        ):
            return

        attendee = self._selected_attendee
        confirm = messagebox.askyesno(
            "Xác nhận xóa người tham dự",
            f"Bạn có chắc chắn muốn xóa người tham dự '{attendee.full_name}' ({attendee.email})?\n\n"
            "Thao tác này sẽ xóa hoàn toàn hồ sơ khỏi hệ thống nếu "
            "chưa có dữ liệu tham chiếu (đăng ký hoặc lịch sử email).",
            parent=self,
        )
        if not confirm:
            return

        self._is_loading = True
        self._set_ui_busy(True)
        self._count_var.set("Đang xóa người tham dự...")

        def task() -> None:
            assert self._service is not None
            self._service.delete_attendee(attendee.attendee_id)

        def on_success(_result: None) -> None:
            messagebox.showinfo(
                "Thành công",
                f"Đã xóa người tham dự '{attendee.full_name}' thành công.",
                parent=self,
            )
            self._is_loading = False
            self.refresh()

        def on_error(exc: Exception) -> None:
            if isinstance(exc, AttendeeInUseError):
                messagebox.showwarning(
                    "Không thể xóa",
                    str(exc),
                    parent=self,
                )
            elif isinstance(exc, (AttendeeNotFoundError, AttendeeError)):
                messagebox.showerror(
                    "Lỗi thao tác",
                    f"Không thể xóa người tham dự:\n{exc}",
                    parent=self,
                )
            elif isinstance(exc, DatabaseError):
                messagebox.showerror(
                    "Lỗi cơ sở dữ liệu",
                    "Không thể xóa người tham dự. Hãy thử lại.",
                    parent=self,
                )
            else:
                messagebox.showerror(
                    "Lỗi hệ thống",
                    "Không thể xóa người tham dự. Hãy thử lại.",
                    parent=self,
                )
            self._is_loading = False
            self.refresh()

        run_async(self, task, on_success, on_error, track_write=True)
