"""Các hộp thoại nhập liệu và xem chi tiết khoản chi và danh mục chi phí."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable, Final

from event_manager.database import DatabaseError
from event_manager.event import Event, EventNotFoundError
from event_manager.expense import (
    Expense,
    ExpenseCategory,
    ExpenseCategoryDuplicateError,
    ExpenseCategoryInactiveError,
    ExpenseCategoryInput,
    ExpenseCategoryInUseError,
    ExpenseCategoryNotFoundError,
    ExpenseInput,
    ExpenseNotFoundError,
    ExpenseValidationError,
)
from event_manager.expense_service import (
    CENT,
    MAX_AMOUNT,
    ExpenseCategoryService,
    ExpenseService,
)
from event_manager.ui.theme import (
    COLOR_APP_BG,
    COLOR_CARD_BG,
    COLOR_DANGER,
    COLOR_SUCCESS,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_PAGE_TITLE,
    FONT_SECTION,
    FONT_SMALL,
)
from event_manager.ui.worker import run_async


def format_currency(amount: Decimal | None) -> str:
    """Định dạng tiền tệ VNĐ dễ đọc."""
    if amount is None:
        return "Chưa thiết lập"
    return f"{amount:,.2f} VNĐ"


class ExpenseCategoryDialog(tk.Toplevel):
    """Hộp thoại thêm mới hoặc chỉnh sửa danh mục chi phí."""

    def __init__(
        self,
        parent: tk.Misc,
        service: ExpenseCategoryService,
        category: ExpenseCategory | None = None,
        on_success: Callable[[ExpenseCategory], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._category = category
        self._on_success = on_success

        is_edit = category is not None
        self.title("Chỉnh sửa danh mục chi phí" if is_edit else "Thêm danh mục chi phí mới")
        self.configure(background=COLOR_APP_BG)
        self.resizable(False, False)

        self._name_var = tk.StringVar(value=category.name if category else "")
        self._is_active_var = tk.BooleanVar(value=category.is_active if category else True)
        self._error_var = tk.StringVar(value="")
        self._is_saving = False

        self._build_ui()
        self._setup_window(parent)

    def _setup_window(self, parent: tk.Misc) -> None:
        self.transient(parent.winfo_toplevel())
        self.grab_set()
        self.update_idletasks()

        width = 480
        height = 360
        x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
        self.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")

        self.bind("<Return>", lambda _: self._on_save())
        self.bind("<Escape>", lambda _: self._on_cancel())
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self._name_entry.focus_set()

    def _build_ui(self) -> None:
        container = ttk.Frame(self, style="Content.TFrame", padding=(24, 20))
        container.pack(fill=tk.BOTH, expand=True)

        is_edit = self._category is not None
        title_text = "Chỉnh sửa danh mục chi phí" if is_edit else "Thêm danh mục chi phí mới"
        ttk.Label(container, text=title_text, font=FONT_PAGE_TITLE, style="FormTitle.TLabel").pack(
            anchor=tk.W, pady=(0, 14)
        )

        card = ttk.Frame(container, style="Card.TFrame", padding=(18, 16))
        card.pack(fill=tk.BOTH, expand=True)

        # 1. Tên danh mục
        name_box = ttk.Frame(card, style="CardInner.TFrame")
        name_box.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(name_box, text="Tên danh mục", style="FormLabel.TLabel", font=FONT_BODY_BOLD).pack(side=tk.LEFT)
        ttk.Label(name_box, text=" *", style="FormRequired.TLabel").pack(side=tk.LEFT)

        self._name_entry = ttk.Entry(
            card,
            textvariable=self._name_var,
            font=FONT_BODY,
        )
        self._name_entry.pack(fill=tk.X, pady=(4, 10))

        # 2. Mô tả
        ttk.Label(card, text="Mô tả danh mục", style="FormLabel.TLabel", font=FONT_BODY_BOLD).pack(anchor=tk.W)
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
        self._desc_text.pack(fill=tk.X, pady=(4, 10))
        if self._category and self._category.description:
            self._desc_text.insert("1.0", self._category.description)

        # 3. Trạng thái hoạt động
        self._active_check = ttk.Checkbutton(
            card,
            text="Đang hoạt động (cho phép gán cho khoản chi mới)",
            variable=self._is_active_var,
            style="Form.TCheckbutton",
        )
        self._active_check.pack(anchor=tk.W, pady=(2, 8))

        # Thông báo lỗi
        self._error_label = ttk.Label(
            card,
            textvariable=self._error_var,
            style="FormError.TLabel",
            wraplength=420,
            justify=tk.LEFT,
        )
        self._error_label.pack(fill=tk.X, pady=(0, 4))

        # Nút bấm
        btn_panel = ttk.Frame(container, style="Content.TFrame")
        btn_panel.pack(fill=tk.X, pady=(12, 0))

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
            text="Cập nhật" if is_edit else "Thêm danh mục",
            style="Primary.TButton",
            command=self._on_save,
            cursor="hand2",
        )
        self._btn_save.pack(side=tk.RIGHT)

    def _show_error(self, message: str) -> None:
        self._error_var.set(message)

    def _clear_error(self) -> None:
        self._error_var.set("")

    def _validate_client(self) -> ExpenseCategoryInput | None:
        name = self._name_var.get().strip()
        if not name:
            self._show_error("Tên danh mục không được để trống.")
            self._name_entry.focus_set()
            return None
        if len(name) > 100:
            self._show_error("Tên danh mục tối đa 100 ký tự.")
            self._name_entry.focus_set()
            return None

        desc = self._desc_text.get("1.0", tk.END).strip() or None
        if desc and len(desc) > 500:
            self._show_error("Mô tả danh mục tối đa 500 ký tự.")
            self._desc_text.focus_set()
            return None

        is_active = self._is_active_var.get()
        return ExpenseCategoryInput(name=name, description=desc, is_active=is_active)

    def _on_save(self) -> None:
        if self._is_saving:
            return
        self._clear_error()

        data = self._validate_client()
        if data is None:
            return

        self._set_loading(True)

        is_edit = self._category is not None
        cat_id = self._category.category_id if self._category else 0

        def task() -> ExpenseCategory:
            if is_edit:
                return self._service.update_category(cat_id, data)
            return self._service.create_category(data)

        def on_success(category: ExpenseCategory) -> None:
            self._set_loading(False)
            if self._on_success:
                self._on_success(category)
            self.destroy()

        def on_error(exc: Exception) -> None:
            self._set_loading(False)
            if isinstance(exc, ExpenseCategoryDuplicateError):
                self._show_error("Tên danh mục đã tồn tại trong hệ thống. Vui lòng chọn tên khác.")
                self._name_entry.focus_set()
            elif isinstance(exc, (ExpenseValidationError, ExpenseCategoryNotFoundError)):
                self._show_error(str(exc))
            elif isinstance(exc, DatabaseError):
                self._show_error("Lỗi cơ sở dữ liệu. Vui lòng thử lại.")
            else:
                self._show_error("Đã xảy ra lỗi không mong muốn. Vui lòng thử lại.")

        run_async(self, task, on_success, on_error, track_write=True)

    def _set_loading(self, loading: bool) -> None:
        self._is_saving = loading
        if loading:
            self._btn_save.configure(state="disabled", text="Đang lưu...")
            self._btn_cancel.configure(state="disabled")
        else:
            is_edit = self._category is not None
            self._btn_save.configure(state="normal", text="Cập nhật" if is_edit else "Thêm danh mục")
            self._btn_cancel.configure(state="normal")

    def _on_cancel(self) -> None:
        if self._is_saving:
            return
        self.destroy()


class ExpenseCategoryDetailDialog(tk.Toplevel):
    """Hộp thoại xem chi tiết danh mục chi phí."""

    def __init__(
        self,
        parent: tk.Misc,
        category: ExpenseCategory,
        on_edit_request: Callable[[ExpenseCategory], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._category = category
        self._on_edit_request = on_edit_request

        self.title("Chi tiết danh mục chi phí")
        self.configure(background=COLOR_APP_BG)
        self.resizable(False, False)

        self._build_ui()
        self._setup_window(parent)

    def _setup_window(self, parent: tk.Misc) -> None:
        self.transient(parent.winfo_toplevel())
        self.grab_set()
        self.update_idletasks()

        width = 460
        height = 340
        x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
        self.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")

        self.bind("<Escape>", lambda _: self.destroy())

    def _build_ui(self) -> None:
        container = ttk.Frame(self, style="Content.TFrame", padding=(24, 20))
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(container, text="Thông tin danh mục chi phí", font=FONT_PAGE_TITLE, style="FormTitle.TLabel").pack(
            anchor=tk.W, pady=(0, 14)
        )

        card = ttk.Frame(container, style="Card.TFrame", padding=(18, 16))
        card.pack(fill=tk.BOTH, expand=True)

        grid_frame = ttk.Frame(card, style="CardInner.TFrame")
        grid_frame.pack(fill=tk.X)

        status_text = "Đang hoạt động" if self._category.is_active else "Đã ngừng hoạt động"
        status_color = COLOR_SUCCESS if self._category.is_active else COLOR_TEXT_MUTED

        rows = [
            ("Mã danh mục:", f"#{self._category.category_id}"),
            ("Tên danh mục:", self._category.name),
            ("Trạng thái:", status_text),
            ("Ngày tạo:", self._category.created_at.strftime("%Y-%m-%d %H:%M:%S")),
            ("Cập nhật lần cuối:", self._category.updated_at.strftime("%Y-%m-%d %H:%M:%S")),
        ]

        for idx, (label, val) in enumerate(rows):
            ttk.Label(grid_frame, text=label, style="FormLabel.TLabel", font=FONT_BODY_BOLD).grid(
                row=idx, column=0, sticky="w", pady=3, padx=(0, 12)
            )
            val_label = ttk.Label(grid_frame, text=val, style="FormLabel.TLabel", font=FONT_BODY)
            if label == "Trạng thái:":
                val_label.configure(foreground=status_color)
            val_label.grid(row=idx, column=1, sticky="w", pady=3)

        ttk.Separator(card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(10, 8))

        ttk.Label(card, text="Mô tả danh mục:", style="FormLabel.TLabel", font=FONT_BODY_BOLD).pack(anchor=tk.W)
        desc_val = self._category.description or "(Không có mô tả)"
        ttk.Label(
            card,
            text=desc_val,
            style="Description.TLabel",
            font=FONT_BODY,
            wraplength=400,
            justify=tk.LEFT,
        ).pack(anchor=tk.W, pady=(2, 0))

        btn_panel = ttk.Frame(container, style="Content.TFrame")
        btn_panel.pack(fill=tk.X, pady=(14, 0))

        ttk.Button(
            btn_panel,
            text="Đóng",
            style="Outline.TButton",
            command=self.destroy,
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        if self._on_edit_request:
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
            self._on_edit_request(self._category)


class ExpenseDialog(tk.Toplevel):
    """Hộp thoại thêm mới hoặc chỉnh sửa khoản chi."""

    def __init__(
        self,
        parent: tk.Misc,
        expense_service: ExpenseService,
        category_service: ExpenseCategoryService,
        events: list[Event],
        categories: list[ExpenseCategory],
        expense: Expense | None = None,
        default_event_id: int | None = None,
        default_category_id: int | None = None,
        on_success: Callable[[Expense], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._expense_service = expense_service
        self._category_service = category_service
        self._events = events
        self._categories = categories
        self._expense = expense
        self._on_success = on_success

        is_edit = expense is not None
        self.title("Chỉnh sửa khoản chi" if is_edit else "Thêm khoản chi mới")
        self.configure(background=COLOR_APP_BG)
        self.resizable(False, False)

        # Variables
        self._event_var = tk.StringVar()
        self._category_var = tk.StringVar()
        self._desc_var = tk.StringVar(value=expense.description if expense else "")
        self._amount_var = tk.StringVar(
            value=f"{expense.amount:.2f}" if expense else ""
        )
        self._date_var = tk.StringVar(
            value=expense.expense_date.isoformat() if expense else date.today().isoformat()
        )
        self._payee_var = tk.StringVar(value=expense.payee if expense and expense.payee else "")
        self._error_var = tk.StringVar(value="")
        self._is_saving = False

        self._build_ui(default_event_id, default_category_id)
        self._setup_window(parent)

    def _setup_window(self, parent: tk.Misc) -> None:
        self.transient(parent.winfo_toplevel())
        self.grab_set()
        self.update_idletasks()

        width = 540
        height = 620
        x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
        self.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")

        self.bind("<Return>", lambda _: self._on_save())
        self.bind("<Escape>", lambda _: self._on_cancel())
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self._desc_entry.focus_set()

    def _build_ui(
        self, default_event_id: int | None, default_category_id: int | None
    ) -> None:
        container = ttk.Frame(self, style="Content.TFrame", padding=(24, 20))
        container.pack(fill=tk.BOTH, expand=True)

        is_edit = self._expense is not None
        title_text = "Chỉnh sửa khoản chi" if is_edit else "Thêm khoản chi mới"
        ttk.Label(container, text=title_text, font=FONT_PAGE_TITLE, style="FormTitle.TLabel").pack(
            anchor=tk.W, pady=(0, 12)
        )

        card = ttk.Frame(container, style="Card.TFrame", padding=(18, 16))
        card.pack(fill=tk.BOTH, expand=True)

        # 1. Chọn sự kiện
        event_box = ttk.Frame(card, style="CardInner.TFrame")
        event_box.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(event_box, text="Sự kiện", style="FormLabel.TLabel", font=FONT_BODY_BOLD).pack(side=tk.LEFT)
        ttk.Label(event_box, text=" *", style="FormRequired.TLabel").pack(side=tk.LEFT)

        self._event_combo = ttk.Combobox(
            card,
            textvariable=self._event_var,
            state="readonly",
            font=FONT_BODY,
        )
        self._event_combo.pack(fill=tk.X, pady=(4, 10))

        # 2. Chọn danh mục
        cat_box = ttk.Frame(card, style="CardInner.TFrame")
        cat_box.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(cat_box, text="Danh mục chi phí", style="FormLabel.TLabel", font=FONT_BODY_BOLD).pack(side=tk.LEFT)
        ttk.Label(cat_box, text=" *", style="FormRequired.TLabel").pack(side=tk.LEFT)

        self._category_combo = ttk.Combobox(
            card,
            textvariable=self._category_var,
            state="readonly",
            font=FONT_BODY,
        )
        self._category_combo.pack(fill=tk.X, pady=(4, 10))

        # 3. Nội dung chi
        desc_box = ttk.Frame(card, style="CardInner.TFrame")
        desc_box.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(desc_box, text="Nội dung khoản chi", style="FormLabel.TLabel", font=FONT_BODY_BOLD).pack(side=tk.LEFT)
        ttk.Label(desc_box, text=" *", style="FormRequired.TLabel").pack(side=tk.LEFT)

        self._desc_entry = ttk.Entry(
            card,
            textvariable=self._desc_var,
            font=FONT_BODY,
        )
        self._desc_entry.pack(fill=tk.X, pady=(4, 10))

        # 4. Hàng ngang: Số tiền & Ngày chi
        row2 = ttk.Frame(card, style="CardInner.TFrame")
        row2.pack(fill=tk.X, pady=(0, 10))
        row2.columnconfigure(0, weight=1)
        row2.columnconfigure(1, weight=1)

        amount_box = ttk.Frame(row2, style="CardInner.TFrame")
        amount_box.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        amount_label_box = ttk.Frame(amount_box, style="CardInner.TFrame")
        amount_label_box.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(amount_label_box, text="Số tiền (VNĐ)", style="FormLabel.TLabel", font=FONT_BODY_BOLD).pack(side=tk.LEFT)
        ttk.Label(amount_label_box, text=" *", style="FormRequired.TLabel").pack(side=tk.LEFT)
        self._amount_entry = ttk.Entry(
            amount_box,
            textvariable=self._amount_var,
            font=FONT_BODY,
        )
        self._amount_entry.pack(fill=tk.X, pady=(4, 0))

        date_box = ttk.Frame(row2, style="CardInner.TFrame")
        date_box.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        date_label_box = ttk.Frame(date_box, style="CardInner.TFrame")
        date_label_box.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(date_label_box, text="Ngày chi (YYYY-MM-DD)", style="FormLabel.TLabel", font=FONT_BODY_BOLD).pack(side=tk.LEFT)
        ttk.Label(date_label_box, text=" *", style="FormRequired.TLabel").pack(side=tk.LEFT)
        self._date_entry = ttk.Entry(
            date_box,
            textvariable=self._date_var,
            font=FONT_BODY,
        )
        self._date_entry.pack(fill=tk.X, pady=(4, 0))

        # 5. Người nhận
        ttk.Label(card, text="Người nhận / Đơn vị thụ hưởng", style="FormLabel.TLabel", font=FONT_BODY_BOLD).pack(anchor=tk.W)
        self._payee_entry = ttk.Entry(
            card,
            textvariable=self._payee_var,
            font=FONT_BODY,
        )
        self._payee_entry.pack(fill=tk.X, pady=(4, 10))

        # 6. Ghi chú
        ttk.Label(card, text="Ghi chú", style="FormLabel.TLabel", font=FONT_BODY_BOLD).pack(anchor=tk.W)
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
        if self._expense and self._expense.notes:
            self._notes_text.insert("1.0", self._expense.notes)

        # Thông báo lỗi
        self._error_label = ttk.Label(
            card,
            textvariable=self._error_var,
            style="FormError.TLabel",
            wraplength=480,
            justify=tk.LEFT,
        )
        self._error_label.pack(fill=tk.X, pady=(0, 4))

        # Nút bấm
        btn_panel = ttk.Frame(container, style="Content.TFrame")
        btn_panel.pack(fill=tk.X, pady=(12, 0))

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
            text="Cập nhật" if is_edit else "Lưu khoản chi",
            style="Primary.TButton",
            command=self._on_save,
            cursor="hand2",
        )
        self._btn_save.pack(side=tk.RIGHT)

        self._populate_options(default_event_id, default_category_id)

    def _populate_options(
        self, default_event_id: int | None, default_category_id: int | None
    ) -> None:
        event_options = [f"[{e.event_id}] {e.title}" for e in self._events]
        self._event_combo["values"] = event_options
        if event_options:
            target_id = (
                self._expense.event_id
                if self._expense
                else (default_event_id or self._events[0].event_id)
            )
            selected_idx = 0
            for idx, e in enumerate(self._events):
                if e.event_id == target_id:
                    selected_idx = idx
                    break
            self._event_combo.current(selected_idx)

        # Danh mục:
        # Nếu đang thêm mới: chỉ hiển thị danh mục active.
        # Nếu đang chỉnh sửa: hiển thị danh mục active VÀ danh mục hiện tại nếu đã inactive.
        selectable_categories: list[ExpenseCategory] = []
        current_cat_id = self._expense.category_id if self._expense else None

        for cat in self._categories:
            if cat.is_active:
                selectable_categories.append(cat)
            elif current_cat_id is not None and cat.category_id == current_cat_id:
                selectable_categories.append(cat)

        self._selectable_categories = selectable_categories
        category_options: list[str] = []
        for cat in selectable_categories:
            label = f"[{cat.category_id}] {cat.name}"
            if not cat.is_active:
                label += " (Đã ngừng hoạt động)"
            category_options.append(label)

        self._category_combo["values"] = category_options
        if category_options:
            target_cat_id = (
                current_cat_id
                if current_cat_id is not None
                else (default_category_id or selectable_categories[0].category_id)
            )
            selected_idx = 0
            for idx, cat in enumerate(selectable_categories):
                if cat.category_id == target_cat_id:
                    selected_idx = idx
                    break
            self._category_combo.current(selected_idx)

    def _show_error(self, message: str) -> None:
        self._error_var.set(message)

    def _clear_error(self) -> None:
        self._error_var.set("")

    def _validate_client(self) -> ExpenseInput | None:
        # 1. Sự kiện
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

        # 2. Danh mục
        cat_str = self._category_var.get().strip()
        if not cat_str:
            self._show_error("Vui lòng chọn danh mục chi phí.")
            self._category_combo.focus_set()
            return None

        category: ExpenseCategory | None = None
        cat_idx = self._category_combo.current()
        if 0 <= cat_idx < len(self._selectable_categories):
            category = self._selectable_categories[cat_idx]
        else:
            for c in self._selectable_categories:
                if (
                    cat_str == c.name
                    or cat_str.startswith(f"[{c.category_id}]")
                    or cat_str == f"[{c.category_id}] {c.name}"
                ):
                    category = c
                    break
        if category is None:
            self._show_error("Vui lòng chọn danh mục hợp lệ.")
            self._category_combo.focus_set()
            return None

        # Quy tắc: Nếu thêm mới hoặc đổi danh mục, danh mục phải đang hoạt động
        is_edit = self._expense is not None
        if not is_edit or (self._expense and self._expense.category_id != category.category_id):
            if not category.is_active:
                self._show_error("Không thể gán danh mục đã ngừng hoạt động.")
                self._category_combo.focus_set()
                return None

        # 3. Nội dung chi
        desc = self._desc_var.get().strip()
        if not desc:
            self._show_error("Nội dung chi không được để trống.")
            self._desc_entry.focus_set()
            return None
        if len(desc) > 255:
            self._show_error("Nội dung chi tối đa 255 ký tự.")
            self._desc_entry.focus_set()
            return None

        # 4. Số tiền
        amount_raw = self._amount_var.get().strip()
        if not amount_raw:
            self._show_error("Số tiền không được để trống.")
            self._amount_entry.focus_set()
            return None
        try:
            if "," in amount_raw and not re.fullmatch(
                r"[+-]?[1-9][0-9]{0,2}(?:,[0-9]{3})+(?:\.[0-9]+)?",
                amount_raw,
            ):
                raise InvalidOperation
            amount = Decimal(amount_raw.replace(",", ""))
        except InvalidOperation:
            self._show_error("Số tiền phải là số thập phân hợp lệ (ví dụ: 500000 hoặc 1500000.50).")
            self._amount_entry.focus_set()
            return None

        if not amount.is_finite() or amount < CENT or amount > MAX_AMOUNT:
            self._show_error("Số tiền phải từ 0.01 đến 9,999,999,999,999.99 VNĐ.")
            self._amount_entry.focus_set()
            return None

        normalized = amount.quantize(CENT)
        if normalized != amount:
            self._show_error("Số tiền chỉ có tối đa 2 chữ số thập phân.")
            self._amount_entry.focus_set()
            return None

        # 5. Ngày chi
        date_raw = self._date_var.get().strip()
        if not date_raw:
            self._show_error("Ngày chi không được để trống.")
            self._date_entry.focus_set()
            return None
        try:
            expense_date = date.fromisoformat(date_raw)
        except ValueError:
            self._show_error("Ngày chi không đúng định dạng YYYY-MM-DD (ví dụ: 2026-11-24).")
            self._date_entry.focus_set()
            return None

        if not (1000 <= expense_date.year <= 9999):
            self._show_error("Năm của ngày chi phải từ 1000 đến 9999.")
            self._date_entry.focus_set()
            return None

        # 6. Người nhận & Ghi chú
        payee = self._payee_var.get().strip() or None
        if payee and len(payee) > 150:
            self._show_error("Tên người nhận tối đa 150 ký tự.")
            self._payee_entry.focus_set()
            return None

        notes = self._notes_text.get("1.0", tk.END).strip() or None
        if notes and len(notes) > 500:
            self._show_error("Ghi chú tối đa 500 ký tự.")
            self._notes_text.focus_set()
            return None

        return ExpenseInput(
            event_id=event.event_id,
            category_id=category.category_id,
            description=desc,
            amount=normalized,
            expense_date=expense_date,
            payee=payee,
            notes=notes,
        )

    def _on_save(self) -> None:
        if self._is_saving:
            return
        self._clear_error()

        data = self._validate_client()
        if data is None:
            return

        self._set_loading(True)
        is_edit = self._expense is not None
        exp_id = self._expense.expense_id if self._expense else 0

        def task() -> Expense:
            if is_edit:
                return self._expense_service.update_expense(exp_id, data)
            return self._expense_service.create_expense(data)

        def on_success(expense: Expense) -> None:
            self._set_loading(False)
            if self._on_success:
                self._on_success(expense)
            self.destroy()

        def on_error(exc: Exception) -> None:
            self._set_loading(False)
            if isinstance(exc, ExpenseCategoryInactiveError):
                self._show_error("Danh mục đã ngừng hoạt động. Vui lòng chọn danh mục đang hoạt động.")
            elif isinstance(exc, (ExpenseValidationError, ExpenseNotFoundError, ExpenseCategoryNotFoundError, EventNotFoundError)):
                self._show_error(str(exc))
            elif isinstance(exc, DatabaseError):
                self._show_error("Lỗi cơ sở dữ liệu. Vui lòng thử lại.")
            else:
                self._show_error("Đã xảy ra lỗi không mong muốn. Vui lòng thử lại.")

        run_async(self, task, on_success, on_error, track_write=True)

    def _set_loading(self, loading: bool) -> None:
        self._is_saving = loading
        if loading:
            self._btn_save.configure(state="disabled", text="Đang lưu...")
            self._btn_cancel.configure(state="disabled")
        else:
            is_edit = self._expense is not None
            self._btn_save.configure(state="normal", text="Cập nhật" if is_edit else "Lưu khoản chi")
            self._btn_cancel.configure(state="normal")

    def _on_cancel(self) -> None:
        if self._is_saving:
            return
        self.destroy()


class ExpenseDetailDialog(tk.Toplevel):
    """Hộp thoại xem chi tiết khoản chi."""

    def __init__(
        self,
        parent: tk.Misc,
        expense: Expense,
        event: Event | None = None,
        category: ExpenseCategory | None = None,
        on_edit_request: Callable[[Expense], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._expense = expense
        self._event = event
        self._category = category
        self._on_edit_request = on_edit_request

        self.title("Chi tiết khoản chi")
        self.configure(background=COLOR_APP_BG)
        self.resizable(False, False)

        self._build_ui()
        self._setup_window(parent)

    def _setup_window(self, parent: tk.Misc) -> None:
        self.transient(parent.winfo_toplevel())
        self.grab_set()
        self.update_idletasks()

        width = 520
        height = 460
        x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
        self.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")

        self.bind("<Escape>", lambda _: self.destroy())

    def _build_ui(self) -> None:
        container = ttk.Frame(self, style="Content.TFrame", padding=(24, 20))
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(container, text="Thông tin khoản chi", font=FONT_PAGE_TITLE, style="FormTitle.TLabel").pack(
            anchor=tk.W, pady=(0, 12)
        )

        card = ttk.Frame(container, style="Card.TFrame", padding=(18, 16))
        card.pack(fill=tk.BOTH, expand=True)

        grid_frame = ttk.Frame(card, style="CardInner.TFrame")
        grid_frame.pack(fill=tk.X)

        event_title = self._event.title if self._event else f"Sự kiện #{self._expense.event_id}"
        category_name = self._category.name if self._category else f"Danh mục #{self._expense.category_id}"
        payee_val = self._expense.payee or "(Chưa có)"

        rows = [
            ("Mã khoản chi:", f"#{self._expense.expense_id}"),
            ("Sự kiện:", event_title),
            ("Danh mục:", category_name),
            ("Nội dung chi:", self._expense.description),
            ("Số tiền:", format_currency(self._expense.amount)),
            ("Ngày chi:", self._expense.expense_date.strftime("%Y-%m-%d")),
            ("Người nhận:", payee_val),
            ("Ngày tạo:", self._expense.created_at.strftime("%Y-%m-%d %H:%M:%S")),
            ("Cập nhật lần cuối:", self._expense.updated_at.strftime("%Y-%m-%d %H:%M:%S")),
        ]

        for idx, (label, val) in enumerate(rows):
            ttk.Label(grid_frame, text=label, style="FormLabel.TLabel", font=FONT_BODY_BOLD).grid(
                row=idx, column=0, sticky="w", pady=3, padx=(0, 12)
            )
            val_label = ttk.Label(grid_frame, text=val, style="FormLabel.TLabel", font=FONT_BODY)
            if label == "Số tiền:":
                val_label.configure(font=FONT_BODY_BOLD, foreground=COLOR_TEXT_PRIMARY)
            val_label.grid(row=idx, column=1, sticky="w", pady=3)

        ttk.Separator(card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(10, 8))

        ttk.Label(card, text="Ghi chú:", style="FormLabel.TLabel", font=FONT_BODY_BOLD).pack(anchor=tk.W)
        notes_val = self._expense.notes or "(Không có ghi chú)"
        ttk.Label(
            card,
            text=notes_val,
            style="Description.TLabel",
            font=FONT_BODY,
            wraplength=460,
            justify=tk.LEFT,
        ).pack(anchor=tk.W, pady=(2, 0))

        btn_panel = ttk.Frame(container, style="Content.TFrame")
        btn_panel.pack(fill=tk.X, pady=(14, 0))

        ttk.Button(
            btn_panel,
            text="Đóng",
            style="Outline.TButton",
            command=self.destroy,
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        if self._on_edit_request:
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
            self._on_edit_request(self._expense)
