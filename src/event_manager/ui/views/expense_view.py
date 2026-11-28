"""Giao diện quản lý chi phí và danh mục chi phí."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Final

from event_manager.database import DatabaseError
from event_manager.event import Event, EventNotFoundError
from event_manager.event_service import EventService
from event_manager.expense import (
    Expense,
    ExpenseCategory,
    ExpenseCategoryDuplicateError,
    ExpenseCategoryInactiveError,
    ExpenseCategoryInput,
    ExpenseCategoryInUseError,
    ExpenseCategoryNotFoundError,
    ExpenseError,
    ExpenseNotFoundError,
    ExpenseValidationError,
)
from event_manager.expense_service import (
    ExpenseCategoryService,
    ExpenseService,
)
from event_manager.ui.theme import (
    COLOR_APP_BG,
    COLOR_CARD_BG,
    COLOR_DANGER,
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_WARNING,
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_PAGE_SUBTITLE,
    FONT_PAGE_TITLE,
    FONT_SECTION,
    FONT_SMALL,
)
from event_manager.ui.views.expense_dialog import (
    ExpenseCategoryDetailDialog,
    ExpenseCategoryDialog,
    ExpenseDetailDialog,
    ExpenseDialog,
    format_currency,
)
from event_manager.ui.worker import run_async


FILTER_ALL_EVENTS: Final[str] = "Tất cả sự kiện"
FILTER_ALL_CATEGORIES: Final[str] = "Tất cả danh mục"
FILTER_ALL_STATUSES: Final[str] = "Tất cả trạng thái"
FILTER_STATUS_ACTIVE: Final[str] = "Đang hoạt động"
FILTER_STATUS_INACTIVE: Final[str] = "Đã ngừng hoạt động"

CATEGORY_STATUS_OPTIONS: Final[tuple[str, ...]] = (
    FILTER_ALL_STATUSES,
    FILTER_STATUS_ACTIVE,
    FILTER_STATUS_INACTIVE,
)


class ExpenseView(ttk.Frame):
    """Giao diện quản lý chi phí gồm 2 tab: Khoản chi và Danh mục chi phí."""

    def __init__(
        self,
        parent: tk.Misc,
        expense_service: ExpenseService | None = None,
        expense_category_service: ExpenseCategoryService | None = None,
        event_service: EventService | None = None,
    ) -> None:
        super().__init__(parent, style="Content.TFrame")
        self._expense_service = expense_service
        self._category_service = expense_category_service
        self._event_service = event_service

        # Dữ liệu cache
        self._events_by_id: dict[int, Event] = {}
        self._categories_by_id: dict[int, ExpenseCategory] = {}
        self._expenses_by_id: dict[int, Expense] = {}

        self._selected_expense: Expense | None = None
        self._selected_category: ExpenseCategory | None = None
        self._is_loading_expenses = False
        self._is_loading_categories = False
        self._expense_load_id = 0
        self._category_load_id = 0
        self._expense_write_pending = False
        self._category_write_pending = False

        # Biến lọc Tab 1: Khoản chi
        self._exp_event_filter_var = tk.StringVar(value=FILTER_ALL_EVENTS)
        self._exp_category_filter_var = tk.StringVar(value=FILTER_ALL_CATEGORIES)
        self._exp_count_var = tk.StringVar(value="Đang tải dữ liệu...")

        # Biến thẻ ngân sách
        self._budget_event_title_var = tk.StringVar(value="Chưa chọn sự kiện")
        self._budget_val_var = tk.StringVar(value="Vui lòng chọn sự kiện")
        self._actual_val_var = tk.StringVar(value="Vui lòng chọn sự kiện")
        self._diff_val_var = tk.StringVar(value="-")
        self._diff_status_var = tk.StringVar(value="")

        # Biến lọc Tab 2: Danh mục
        self._cat_status_filter_var = tk.StringVar(value=FILTER_ALL_STATUSES)
        self._cat_count_var = tk.StringVar(value="Đang tải dữ liệu...")

        self._configure_notebook_styles()
        self._build_ui()

        if self._expense_service is not None or self._category_service is not None:
            self.refresh()
        else:
            self._exp_count_var.set("Chưa kết nối cơ sở dữ liệu.")
            self._cat_count_var.set("Chưa kết nối cơ sở dữ liệu.")

    def _configure_notebook_styles(self) -> None:
        style = ttk.Style(self)
        style.configure("Expense.TNotebook", background=COLOR_APP_BG, borderwidth=0)
        style.configure(
            "Expense.TNotebook.Tab",
            background="#E2E8F0",
            foreground=COLOR_TEXT_PRIMARY,
            padding=(20, 9),
            font=FONT_BODY_BOLD,
        )
        style.map(
            "Expense.TNotebook.Tab",
            background=[("selected", COLOR_CARD_BG), ("active", "#CBD5E1")],
            foreground=[("selected", COLOR_PRIMARY), ("active", COLOR_TEXT_PRIMARY)],
        )

    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        # Header
        header = ttk.Frame(self, style="Content.TFrame")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        ttk.Label(
            header,
            text="Quản lý chi phí",
            style="PageTitle.TLabel",
            font=FONT_PAGE_TITLE,
        ).pack(anchor=tk.W)
        ttk.Label(
            header,
            text="Theo dõi các khoản chi, phân loại danh mục và đối soát ngân sách sự kiện",
            style="PageSubtitle.TLabel",
            font=FONT_PAGE_SUBTITLE,
        ).pack(anchor=tk.W, pady=(2, 0))

        # Notebook chia 2 Tab
        self._notebook = ttk.Notebook(self, style="Expense.TNotebook")
        self._notebook.grid(row=1, column=0, sticky="nsew")

        # Tab 1: Khoản chi
        self._tab_expenses = ttk.Frame(self._notebook, style="Content.TFrame", padding=(0, 10, 0, 0))
        self._notebook.add(self._tab_expenses, text=" Khoản chi ")

        # Tab 2: Danh mục chi phí
        self._tab_categories = ttk.Frame(self._notebook, style="Content.TFrame", padding=(0, 10, 0, 0))
        self._notebook.add(self._tab_categories, text=" Danh mục chi phí ")

        self._build_expenses_tab()
        self._build_categories_tab()

    # =========================================================================
    # TAB 1: KHOẢN CHI
    # =========================================================================

    def _build_expenses_tab(self) -> None:
        self._tab_expenses.columnconfigure(0, weight=1)
        self._tab_expenses.rowconfigure(2, weight=1)

        # 1. Thẻ tổng quan ngân sách và thực chi (Summary Card)
        self._summary_card = ttk.Frame(self._tab_expenses, style="Card.TFrame", padding=(16, 12))
        self._summary_card.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self._summary_card.columnconfigure(0, weight=1)
        self._summary_card.columnconfigure(1, weight=1)
        self._summary_card.columnconfigure(2, weight=1)

        # Cột 1: Ngân sách dự kiến
        col1 = ttk.Frame(self._summary_card, style="CardInner.TFrame")
        col1.grid(row=0, column=0, sticky="nsew", padx=6)
        ttk.Label(col1, text="NGÂN SÁCH DỰ KIẾN", font=FONT_SMALL, foreground=COLOR_TEXT_MUTED).pack(anchor=tk.W)
        ttk.Label(col1, textvariable=self._budget_val_var, font=FONT_BODY_BOLD, foreground=COLOR_PRIMARY).pack(
            anchor=tk.W, pady=(2, 0)
        )
        ttk.Label(col1, textvariable=self._budget_event_title_var, font=FONT_SMALL, foreground=COLOR_TEXT_MUTED).pack(
            anchor=tk.W, pady=(2, 0)
        )

        # Cột 2: Tổng thực chi sự kiện
        col2 = ttk.Frame(self._summary_card, style="CardInner.TFrame")
        col2.grid(row=0, column=1, sticky="nsew", padx=6)
        ttk.Label(col2, text="TỔNG THỰC CHI SỰ KIỆN", font=FONT_SMALL, foreground=COLOR_TEXT_MUTED).pack(anchor=tk.W)
        ttk.Label(col2, textvariable=self._actual_val_var, font=FONT_BODY_BOLD, foreground=COLOR_TEXT_PRIMARY).pack(
            anchor=tk.W, pady=(2, 0)
        )
        ttk.Label(col2, text="(Toàn bộ chi phí đã ghi nhận)", font=FONT_SMALL, foreground=COLOR_TEXT_MUTED).pack(
            anchor=tk.W, pady=(2, 0)
        )

        # Cột 3: Chênh lệch & Cảnh báo
        col3 = ttk.Frame(self._summary_card, style="CardInner.TFrame")
        col3.grid(row=0, column=2, sticky="nsew", padx=6)
        ttk.Label(col3, text="CHÊNH LỆCH / TÌNH TRẠNG", font=FONT_SMALL, foreground=COLOR_TEXT_MUTED).pack(anchor=tk.W)
        self._diff_val_label = ttk.Label(col3, textvariable=self._diff_val_var, font=FONT_BODY_BOLD)
        self._diff_val_label.pack(anchor=tk.W, pady=(2, 0))
        self._diff_status_label = ttk.Label(col3, textvariable=self._diff_status_var, font=FONT_SMALL)
        self._diff_status_label.pack(anchor=tk.W, pady=(2, 0))

        # 2. Bộ lọc khoản chi
        filter_card = ttk.Frame(self._tab_expenses, style="Card.TFrame", padding=(16, 12))
        filter_card.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        for column in (1, 3):
            filter_card.columnconfigure(column, weight=1, uniform="filters")

        # Lọc sự kiện
        ttk.Label(filter_card, text="Sự kiện:", style="FormLabel.TLabel", font=FONT_BODY_BOLD).grid(
            row=0, column=0, sticky="w", padx=(0, 6)
        )
        self._exp_event_combo = ttk.Combobox(
            filter_card,
            textvariable=self._exp_event_filter_var,
            state="readonly",
            width=12,
            font=FONT_BODY,
        )
        self._exp_event_combo.grid(row=0, column=1, sticky="ew", padx=(0, 14))
        self._exp_event_combo.bind("<<ComboboxSelected>>", lambda _: self._on_filter_expenses())

        # Lọc danh mục
        ttk.Label(filter_card, text="Danh mục:", style="FormLabel.TLabel", font=FONT_BODY_BOLD).grid(
            row=0, column=2, sticky="w", padx=(0, 6)
        )
        self._exp_category_combo = ttk.Combobox(
            filter_card,
            textvariable=self._exp_category_filter_var,
            state="readonly",
            width=12,
            font=FONT_BODY,
        )
        self._exp_category_combo.grid(row=0, column=3, sticky="ew")
        self._exp_category_combo.bind("<<ComboboxSelected>>", lambda _: self._on_filter_expenses())

        # Nút Lọc và Làm mới
        actions = ttk.Frame(filter_card, style="CardInner.TFrame")
        actions.grid(row=1, column=0, columnspan=4, sticky="e", pady=(8, 0))
        btn_filter = ttk.Button(
            actions,
            text="Lọc dữ liệu",
            style="Outline.TButton",
            command=self._on_filter_expenses,
            cursor="hand2",
        )
        btn_filter.pack(side=tk.LEFT, padx=(0, 8))

        btn_refresh = ttk.Button(
            actions,
            text="Làm mới",
            style="Outline.TButton",
            command=self._on_refresh_expenses,
            cursor="hand2",
        )
        btn_refresh.pack(side=tk.LEFT, padx=(0, 8))

        # Nút Thêm khoản chi bên phải
        self._btn_add_expense = ttk.Button(
            actions,
            text="+ Thêm khoản chi",
            style="Primary.TButton",
            command=self._on_add_expense,
            cursor="hand2",
        )
        self._btn_add_expense.pack(side=tk.LEFT)

        # 3. Bảng danh sách khoản chi
        table_card = ttk.Frame(self._tab_expenses, style="Card.TFrame", padding=(16, 14))
        table_card.grid(row=2, column=0, sticky="nsew")
        table_card.columnconfigure(0, weight=1)
        table_card.rowconfigure(0, weight=1)

        tree_frame = ttk.Frame(table_card, style="CardInner.TFrame")
        tree_frame.grid(row=0, column=0, sticky="nsew")
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(0, weight=1)

        columns = ("stt", "event_title", "category_name", "description", "amount", "expense_date", "payee")
        self._exp_tree = ttk.Treeview(
            tree_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
        )
        self._exp_tree.grid(row=0, column=0, sticky="nsew")

        scrollbar_y = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self._exp_tree.yview)
        scrollbar_y.grid(row=0, column=1, sticky="ns")
        self._exp_tree.configure(yscrollcommand=scrollbar_y.set)

        scrollbar_x = ttk.Scrollbar(tree_frame, orient=tk.HORIZONTAL, command=self._exp_tree.xview)
        scrollbar_x.grid(row=1, column=0, sticky="ew")
        self._exp_tree.configure(xscrollcommand=scrollbar_x.set)

        # Định dạng cột
        self._exp_tree.heading("stt", text="STT", anchor="center")
        self._exp_tree.heading("event_title", text="Tên sự kiện", anchor="w")
        self._exp_tree.heading("category_name", text="Danh mục chi phí", anchor="w")
        self._exp_tree.heading("description", text="Nội dung khoản chi", anchor="w")
        self._exp_tree.heading("amount", text="Số tiền (VNĐ)", anchor="e")
        self._exp_tree.heading("expense_date", text="Ngày chi", anchor="center")
        self._exp_tree.heading("payee", text="Người nhận", anchor="w")

        self._exp_tree.column("stt", width=45, minwidth=35, anchor="center")
        self._exp_tree.column("event_title", width=200, minwidth=140, anchor="w")
        self._exp_tree.column("category_name", width=150, minwidth=120, anchor="w")
        self._exp_tree.column("description", width=240, minwidth=160, anchor="w")
        self._exp_tree.column("amount", width=140, minwidth=110, anchor="e")
        self._exp_tree.column("expense_date", width=105, minwidth=90, anchor="center")
        self._exp_tree.column("payee", width=140, minwidth=100, anchor="w")

        self._exp_tree.bind("<<TreeviewSelect>>", self._on_expense_select)
        self._exp_tree.bind("<Double-1>", lambda _: self._on_view_expense_detail())

        # 4. Thanh tác vụ dưới bảng khoản chi
        action_bar = ttk.Frame(table_card, style="CardInner.TFrame")
        action_bar.grid(row=2, column=0, sticky="ew", pady=(12, 0))

        ttk.Label(
            action_bar,
            textvariable=self._exp_count_var,
            style="Status.TLabel",
            font=FONT_SMALL,
        ).pack(side=tk.LEFT)

        self._btn_delete_exp = ttk.Button(
            action_bar,
            text="Xóa khoản chi",
            style="Danger.TButton",
            command=self._on_delete_expense,
            state="disabled",
            cursor="hand2",
        )
        self._btn_delete_exp.pack(side=tk.RIGHT)

        self._btn_edit_exp = ttk.Button(
            action_bar,
            text="Chỉnh sửa",
            style="Outline.TButton",
            command=self._on_edit_expense,
            state="disabled",
            cursor="hand2",
        )
        self._btn_edit_exp.pack(side=tk.RIGHT, padx=(0, 8))

        self._btn_view_exp = ttk.Button(
            action_bar,
            text="Xem chi tiết",
            style="Outline.TButton",
            command=self._on_view_expense_detail,
            state="disabled",
            cursor="hand2",
        )
        self._btn_view_exp.pack(side=tk.RIGHT, padx=(0, 8))

    # =========================================================================
    # TAB 2: DANH MỤC CHI PHÍ
    # =========================================================================

    def _build_categories_tab(self) -> None:
        self._tab_categories.columnconfigure(0, weight=1)
        self._tab_categories.rowconfigure(1, weight=1)

        # 1. Bộ lọc danh mục
        filter_card = ttk.Frame(self._tab_categories, style="Card.TFrame", padding=(16, 12))
        filter_card.grid(row=0, column=0, sticky="ew", pady=(0, 10))

        ttk.Label(filter_card, text="Trạng thái:", style="FormLabel.TLabel", font=FONT_BODY_BOLD).grid(
            row=0, column=0, sticky="w", padx=(0, 6)
        )
        self._cat_status_combo = ttk.Combobox(
            filter_card,
            textvariable=self._cat_status_filter_var,
            values=CATEGORY_STATUS_OPTIONS,
            state="readonly",
            width=22,
            font=FONT_BODY,
        )
        self._cat_status_combo.grid(row=0, column=1, sticky="w", padx=(0, 14))
        self._cat_status_combo.bind("<<ComboboxSelected>>", lambda _: self._on_filter_categories())

        btn_filter = ttk.Button(
            filter_card,
            text="Lọc",
            style="Outline.TButton",
            command=self._on_filter_categories,
            cursor="hand2",
        )
        btn_filter.grid(row=0, column=2, padx=(0, 8))

        btn_refresh = ttk.Button(
            filter_card,
            text="Làm mới",
            style="Outline.TButton",
            command=self._on_refresh_categories,
            cursor="hand2",
        )
        btn_refresh.grid(row=0, column=3, padx=(0, 8))

        filter_card.columnconfigure(4, weight=1)
        self._btn_add_category = ttk.Button(
            filter_card,
            text="+ Thêm danh mục",
            style="Primary.TButton",
            command=self._on_add_category,
            cursor="hand2",
        )
        self._btn_add_category.grid(row=0, column=5, sticky="e")

        # 2. Bảng danh mục
        table_card = ttk.Frame(self._tab_categories, style="Card.TFrame", padding=(16, 14))
        table_card.grid(row=1, column=0, sticky="nsew")
        table_card.columnconfigure(0, weight=1)
        table_card.rowconfigure(0, weight=1)

        tree_frame = ttk.Frame(table_card, style="CardInner.TFrame")
        tree_frame.grid(row=0, column=0, sticky="nsew")
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(0, weight=1)

        columns = ("stt", "name", "description", "status", "updated_at")
        self._cat_tree = ttk.Treeview(
            tree_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
        )
        self._cat_tree.grid(row=0, column=0, sticky="nsew")

        scrollbar_y = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self._cat_tree.yview)
        scrollbar_y.grid(row=0, column=1, sticky="ns")
        self._cat_tree.configure(yscrollcommand=scrollbar_y.set)

        self._cat_tree.heading("stt", text="STT", anchor="center")
        self._cat_tree.heading("name", text="Tên danh mục", anchor="w")
        self._cat_tree.heading("description", text="Mô tả danh mục", anchor="w")
        self._cat_tree.heading("status", text="Trạng thái", anchor="center")
        self._cat_tree.heading("updated_at", text="Cập nhật lần cuối", anchor="center")

        self._cat_tree.column("stt", width=50, minwidth=35, anchor="center")
        self._cat_tree.column("name", width=220, minwidth=140, anchor="w")
        self._cat_tree.column("description", width=340, minwidth=200, anchor="w")
        self._cat_tree.column("status", width=140, minwidth=110, anchor="center")
        self._cat_tree.column("updated_at", width=150, minwidth=120, anchor="center")

        self._cat_tree.tag_configure("active", foreground=COLOR_SUCCESS)
        self._cat_tree.tag_configure("inactive", foreground=COLOR_TEXT_MUTED)

        self._cat_tree.bind("<<TreeviewSelect>>", self._on_category_select)
        self._cat_tree.bind("<Double-1>", lambda _: self._on_view_category_detail())

        # 3. Thanh tác vụ dưới bảng danh mục
        action_bar = ttk.Frame(table_card, style="CardInner.TFrame")
        action_bar.grid(row=2, column=0, sticky="ew", pady=(12, 0))

        ttk.Label(
            action_bar,
            textvariable=self._cat_count_var,
            style="Status.TLabel",
            font=FONT_SMALL,
        ).pack(side=tk.LEFT)

        self._btn_delete_cat = ttk.Button(
            action_bar,
            text="Xóa danh mục",
            style="Danger.TButton",
            command=self._on_delete_category,
            state="disabled",
            cursor="hand2",
        )
        self._btn_delete_cat.pack(side=tk.RIGHT)

        self._btn_toggle_cat = ttk.Button(
            action_bar,
            text="Đổi trạng thái",
            style="Outline.TButton",
            command=self._on_toggle_category_status,
            state="disabled",
            cursor="hand2",
        )
        self._btn_toggle_cat.pack(side=tk.RIGHT, padx=(0, 8))

        self._btn_edit_cat = ttk.Button(
            action_bar,
            text="Chỉnh sửa",
            style="Outline.TButton",
            command=self._on_edit_category,
            state="disabled",
            cursor="hand2",
        )
        self._btn_edit_cat.pack(side=tk.RIGHT, padx=(0, 8))

        self._btn_view_cat = ttk.Button(
            action_bar,
            text="Xem chi tiết",
            style="Outline.TButton",
            command=self._on_view_category_detail,
            state="disabled",
            cursor="hand2",
        )
        self._btn_view_cat.pack(side=tk.RIGHT, padx=(0, 8))

    # =========================================================================
    # LÀM MỚI VÀ TẢI DỮ LIỆU CHUNG (REFRESH)
    # =========================================================================

    def refresh(self) -> None:
        """Tải toàn bộ dữ liệu sự kiện, danh mục và các khoản chi."""
        self._load_expenses()
        self._load_categories()

    def _parse_filter_event_id(self) -> int | None:
        val = self._exp_event_filter_var.get()
        if not val or val == FILTER_ALL_EVENTS:
            return None
        if val.startswith("[") and "]" in val:
            try:
                return int(val[1:val.index("]")])
            except ValueError:
                pass
        return None

    def _parse_filter_category_id(self) -> int | None:
        val = self._exp_category_filter_var.get()
        if not val or val == FILTER_ALL_CATEGORIES:
            return None
        if val.startswith("[") and "]" in val:
            try:
                return int(val[1:val.index("]")])
            except ValueError:
                pass
        return None

    def _load_expenses(self) -> None:
        """Tải danh sách khoản chi và tính toán ngân sách / thực chi."""
        if self._expense_service is None:
            return

        self._expense_load_id += 1
        load_id = self._expense_load_id
        self._is_loading_expenses = True
        self._exp_count_var.set("Đang tải dữ liệu...")
        self._set_expenses_busy(True)

        event_id = self._parse_filter_event_id()
        category_id = self._parse_filter_category_id()

        def task() -> tuple[
            list[Expense],
            dict[int, Event],
            dict[int, ExpenseCategory],
            Decimal | None,
        ]:
            assert self._expense_service is not None
            expenses = self._expense_service.list_expenses(event_id, category_id)

            events_map: dict[int, Event] = {}
            if self._event_service is not None:
                events = self._event_service.list_events()
                events_map = {event.event_id: event for event in events}

            categories_map: dict[int, ExpenseCategory] = {}
            if self._category_service is not None:
                categories = self._category_service.list_categories()
                categories_map = {cat.category_id: cat for cat in categories}

            total_event_actual: Decimal | None = None
            if event_id is not None:
                total_event_actual = self._expense_service.total_for_event(event_id)

            return expenses, events_map, categories_map, total_event_actual

        def on_success(
            result: tuple[
                list[Expense],
                dict[int, Event],
                dict[int, ExpenseCategory],
                Decimal | None,
            ]
        ) -> None:
            if load_id != self._expense_load_id:
                return
            self._is_loading_expenses = False
            self._set_expenses_busy(False)
            expenses, events_map, categories_map, total_event_actual = result
            self._events_by_id = events_map
            self._categories_by_id = categories_map

            self._update_expense_filter_combos()
            self._render_expenses(expenses)
            self._update_budget_summary(event_id, total_event_actual)

        def on_error(exc: Exception) -> None:
            if load_id != self._expense_load_id:
                return
            self._is_loading_expenses = False
            self._set_expenses_busy(False)
            self._render_expenses([])
            self._exp_count_var.set("Không thể tải danh sách khoản chi.")
            self._budget_event_title_var.set("Không thể tải số liệu")
            self._budget_val_var.set("-")
            self._actual_val_var.set("-")
            self._diff_val_var.set("-")
            self._diff_status_var.set("")
            if isinstance(exc, DatabaseError):
                messagebox.showerror(
                    "Lỗi cơ sở dữ liệu",
                    "Không thể tải danh sách khoản chi. Vui lòng thử lại.",
                    parent=self,
                )
            elif isinstance(exc, ExpenseError):
                messagebox.showerror("Lỗi dữ liệu", str(exc), parent=self)
            else:
                messagebox.showerror("Lỗi hệ thống", "Vui lòng thử lại.", parent=self)

        run_async(self, task, on_success, on_error)

    def _update_expense_filter_combos(self) -> None:
        curr_e = self._exp_event_filter_var.get()
        event_vals = [FILTER_ALL_EVENTS] + [
            f"[{e.event_id}] {e.title}" for e in self._events_by_id.values()
        ]
        self._exp_event_combo["values"] = event_vals
        if curr_e in event_vals:
            self._exp_event_filter_var.set(curr_e)
        elif not self._exp_event_filter_var.get():
            self._exp_event_filter_var.set(FILTER_ALL_EVENTS)

        curr_c = self._exp_category_filter_var.get()
        cat_vals = [FILTER_ALL_CATEGORIES] + [
            f"[{c.category_id}] {c.name}" for c in self._categories_by_id.values()
        ]
        self._exp_category_combo["values"] = cat_vals
        if curr_c in cat_vals:
            self._exp_category_filter_var.set(curr_c)
        elif not self._exp_category_filter_var.get():
            self._exp_category_filter_var.set(FILTER_ALL_CATEGORIES)

    def _update_budget_summary(
        self, selected_event_id: int | None, total_event_actual: Decimal | None
    ) -> None:
        """Cập nhật thông số Ngân sách, Thực chi và Chênh lệch cho sự kiện đang chọn."""
        if selected_event_id is None:
            self._budget_event_title_var.set("Chưa chọn sự kiện cụ thể")
            self._budget_val_var.set("Vui lòng chọn sự kiện")
            self._actual_val_var.set("Vui lòng chọn sự kiện")
            self._diff_val_var.set("-")
            self._diff_status_var.set("Chọn 1 sự kiện ở bộ lọc để theo dõi ngân sách")
            self._diff_val_label.configure(foreground=COLOR_TEXT_PRIMARY)
            self._diff_status_label.configure(foreground=COLOR_TEXT_MUTED)
            return

        event = self._events_by_id.get(selected_event_id)
        if event is None:
            self._budget_event_title_var.set(f"Sự kiện #{selected_event_id}")
            self._budget_val_var.set("Không tìm thấy")
            self._actual_val_var.set("-")
            self._diff_val_var.set("-")
            self._diff_status_var.set("")
            return

        self._budget_event_title_var.set(event.title)
        self._budget_val_var.set(format_currency(event.budget))
        if total_event_actual is None:
            self._actual_val_var.set("-")
            self._diff_val_var.set("-")
            self._diff_status_var.set("")
            self._diff_val_label.configure(foreground=COLOR_TEXT_MUTED)
            self._diff_status_label.configure(foreground=COLOR_TEXT_MUTED)
            return
        self._actual_val_var.set(format_currency(total_event_actual))
        diff = event.budget - total_event_actual
        if diff < Decimal("0.00"):
            self._diff_val_var.set(f"-{abs(diff):,.2f} VNĐ")
            self._diff_status_var.set(f"Cảnh báo: Đã vượt ngân sách {abs(diff):,.2f} VNĐ!")
            self._diff_val_label.configure(foreground=COLOR_DANGER)
            self._diff_status_label.configure(foreground=COLOR_DANGER)
        else:
            self._diff_val_var.set(f"+{diff:,.2f} VNĐ")
            self._diff_status_var.set(f"Trong hạn mức (Còn dư {diff:,.2f} VNĐ)")
            self._diff_val_label.configure(foreground=COLOR_SUCCESS)
            self._diff_status_label.configure(foreground=COLOR_SUCCESS)

    def _render_expenses(self, expenses: list[Expense]) -> None:
        for item in self._exp_tree.get_children():
            self._exp_tree.delete(item)
        self._expenses_by_id.clear()
        self._selected_expense = None
        self._update_expense_action_buttons()

        total = len(expenses)
        self._exp_count_var.set(
            f"Tổng số: {total} khoản chi" if total > 0 else "Tổng số: 0 khoản chi (Không có dữ liệu)"
        )

        for idx, exp in enumerate(expenses, start=1):
            self._expenses_by_id[exp.expense_id] = exp
            event = self._events_by_id.get(exp.event_id)
            event_name = event.title if event else f"Sự kiện #{exp.event_id}"

            category = self._categories_by_id.get(exp.category_id)
            cat_name = category.name if category else f"Danh mục #{exp.category_id}"

            self._exp_tree.insert(
                "",
                tk.END,
                iid=str(exp.expense_id),
                values=(
                    idx,
                    event_name,
                    cat_name,
                    exp.description,
                    f"{exp.amount:,.2f}",
                    exp.expense_date.strftime("%Y-%m-%d"),
                    exp.payee or "-",
                ),
            )

    def _set_expenses_busy(self, busy: bool) -> None:
        busy = busy or self._expense_write_pending
        state = "disabled" if busy else "normal"
        self._btn_add_expense.configure(state=state)
        if busy:
            self._btn_view_exp.configure(state="disabled")
            self._btn_edit_exp.configure(state="disabled")
            self._btn_delete_exp.configure(state="disabled")

    def _on_expense_select(self, _event: tk.Event[ttk.Treeview]) -> None:
        selected_items = self._exp_tree.selection()
        if not selected_items:
            self._selected_expense = None
        else:
            item_id = selected_items[0]
            try:
                exp_id = int(item_id)
                self._selected_expense = self._expenses_by_id.get(exp_id)
            except ValueError:
                self._selected_expense = None
        self._update_expense_action_buttons()

    def _update_expense_action_buttons(self) -> None:
        has_sel = (
            self._selected_expense is not None
            and not self._is_loading_expenses
            and not self._expense_write_pending
        )
        state = "normal" if has_sel else "disabled"
        self._btn_view_exp.configure(state=state)
        self._btn_edit_exp.configure(state=state)
        self._btn_delete_exp.configure(state=state)

    def _on_filter_expenses(self) -> None:
        self._load_expenses()

    def _on_refresh_expenses(self) -> None:
        self._exp_event_filter_var.set(FILTER_ALL_EVENTS)
        self._exp_category_filter_var.set(FILTER_ALL_CATEGORIES)
        self._load_expenses()

    def _on_add_expense(self) -> None:
        if self._expense_service is None or self._category_service is None:
            return

        events = list(self._events_by_id.values())
        categories = list(self._categories_by_id.values())
        if not events:
            messagebox.showwarning(
                "Chưa có sự kiện",
                "Chưa có sự kiện nào trong hệ thống. Hãy tạo sự kiện trước khi thêm khoản chi.",
                parent=self,
            )
            return

        active_cats = [c for c in categories if c.is_active]
        if not active_cats:
            messagebox.showwarning(
                "Chưa có danh mục",
                "Chưa có danh mục chi phí đang hoạt động nào. Hãy tạo danh mục trước khi thêm khoản chi.",
                parent=self,
            )
            return

        default_e_id = self._parse_filter_event_id()
        default_c_id = self._parse_filter_category_id()

        ExpenseDialog(
            self,
            expense_service=self._expense_service,
            category_service=self._category_service,
            events=events,
            categories=categories,
            default_event_id=default_e_id,
            default_category_id=default_c_id,
            on_success=self._on_expense_saved,
        )

    def _on_edit_expense(self) -> None:
        if self._selected_expense is None or self._expense_service is None or self._category_service is None:
            return

        events = list(self._events_by_id.values())
        categories = list(self._categories_by_id.values())

        ExpenseDialog(
            self,
            expense_service=self._expense_service,
            category_service=self._category_service,
            events=events,
            categories=categories,
            expense=self._selected_expense,
            on_success=self._on_expense_saved,
        )

    def _on_view_expense_detail(self) -> None:
        if self._selected_expense is None:
            return

        event = self._events_by_id.get(self._selected_expense.event_id)
        category = self._categories_by_id.get(self._selected_expense.category_id)

        ExpenseDetailDialog(
            self,
            expense=self._selected_expense,
            event=event,
            category=category,
            on_edit_request=lambda _: self._on_edit_expense(),
        )

    def _on_expense_saved(self, _expense: Expense) -> None:
        self._load_expenses()

    def _on_delete_expense(self) -> None:
        if (
            self._selected_expense is None or self._expense_service is None
            or self._expense_write_pending
        ):
            return

        exp = self._selected_expense
        confirm = messagebox.askyesno(
            "Xác nhận xóa khoản chi",
            f"Bạn có chắc chắn muốn xóa khoản chi '{exp.description}' ({format_currency(exp.amount)})?\n\n"
            "Thao tác này không thể hoàn tác.",
            icon="warning",
            parent=self,
        )
        if not confirm:
            return

        self._expense_write_pending = True
        self._set_expenses_busy(True)
        exp_id = exp.expense_id

        def task() -> None:
            assert self._expense_service is not None
            self._expense_service.delete_expense(exp_id)

        def on_success(_: None) -> None:
            self._expense_write_pending = False
            messagebox.showinfo("Thành công", "Đã xóa khoản chi thành công.", parent=self)
            self._load_expenses()

        def on_error(exc: Exception) -> None:
            self._expense_write_pending = False
            self._set_expenses_busy(self._is_loading_expenses)
            self._update_expense_action_buttons()
            if isinstance(exc, (ExpenseNotFoundError, ExpenseValidationError)):
                messagebox.showerror("Lỗi dữ liệu", str(exc), parent=self)
            elif isinstance(exc, DatabaseError):
                messagebox.showerror(
                    "Lỗi cơ sở dữ liệu", "Không thể xóa khoản chi.", parent=self,
                )
            else:
                messagebox.showerror("Lỗi hệ thống", "Vui lòng thử lại.", parent=self)

        run_async(self, task, on_success, on_error, track_write=True)

    # =========================================================================
    # DANH MỤC CHI PHÍ (CATEGORIES LOGIC)
    # =========================================================================

    def _load_categories(self) -> None:
        if self._category_service is None:
            return

        self._category_load_id += 1
        load_id = self._category_load_id
        self._is_loading_categories = True
        self._cat_count_var.set("Đang tải dữ liệu...")
        self._set_categories_busy(True)

        status_filter = self._cat_status_filter_var.get()
        is_active: bool | None = None
        if status_filter == FILTER_STATUS_ACTIVE:
            is_active = True
        elif status_filter == FILTER_STATUS_INACTIVE:
            is_active = False

        def task() -> list[ExpenseCategory]:
            assert self._category_service is not None
            return self._category_service.list_categories(is_active=is_active)

        def on_success(categories: list[ExpenseCategory]) -> None:
            if load_id != self._category_load_id:
                return
            self._is_loading_categories = False
            self._set_categories_busy(False)
            self._render_categories(categories)

        def on_error(exc: Exception) -> None:
            if load_id != self._category_load_id:
                return
            self._is_loading_categories = False
            self._set_categories_busy(False)
            self._render_categories([])
            self._cat_count_var.set("Lỗi kết nối cơ sở dữ liệu.")
            if isinstance(exc, DatabaseError):
                messagebox.showerror(
                    "Lỗi cơ sở dữ liệu",
                    "Không thể tải danh sách danh mục. Vui lòng thử lại.",
                    parent=self,
                )
            elif isinstance(exc, ExpenseError):
                messagebox.showerror("Lỗi dữ liệu", str(exc), parent=self)
            else:
                messagebox.showerror("Lỗi hệ thống", "Vui lòng thử lại.", parent=self)

        run_async(self, task, on_success, on_error)

    def _render_categories(self, categories: list[ExpenseCategory]) -> None:
        for item in self._cat_tree.get_children():
            self._cat_tree.delete(item)
        self._selected_category = None
        self._update_category_action_buttons()

        total = len(categories)
        self._cat_count_var.set(
            f"Tổng số: {total} danh mục" if total > 0 else "Tổng số: 0 danh mục (Không có dữ liệu)"
        )

        for idx, cat in enumerate(categories, start=1):
            self._categories_by_id[cat.category_id] = cat
            status_text = "Đang hoạt động" if cat.is_active else "Đã ngừng hoạt động"
            tag = "active" if cat.is_active else "inactive"

            self._cat_tree.insert(
                "",
                tk.END,
                iid=str(cat.category_id),
                values=(
                    idx,
                    cat.name,
                    cat.description or "-",
                    status_text,
                    cat.updated_at.strftime("%Y-%m-%d %H:%M"),
                ),
                tags=(tag,),
            )

    def _set_categories_busy(self, busy: bool) -> None:
        busy = busy or self._category_write_pending
        state = "disabled" if busy else "normal"
        self._btn_add_category.configure(state=state)
        if busy:
            self._btn_view_cat.configure(state="disabled")
            self._btn_edit_cat.configure(state="disabled")
            self._btn_toggle_cat.configure(state="disabled")
            self._btn_delete_cat.configure(state="disabled")

    def _on_category_select(self, _event: tk.Event[ttk.Treeview]) -> None:
        selected_items = self._cat_tree.selection()
        if not selected_items:
            self._selected_category = None
        else:
            item_id = selected_items[0]
            try:
                cat_id = int(item_id)
                self._selected_category = self._categories_by_id.get(cat_id)
            except ValueError:
                self._selected_category = None
        self._update_category_action_buttons()

    def _update_category_action_buttons(self) -> None:
        has_sel = (
            self._selected_category is not None
            and not self._is_loading_categories
            and not self._category_write_pending
        )
        state = "normal" if has_sel else "disabled"
        self._btn_view_cat.configure(state=state)
        self._btn_edit_cat.configure(state=state)
        self._btn_delete_cat.configure(state=state)
        if has_sel and self._selected_category:
            toggle_text = "Ngừng hoạt động" if self._selected_category.is_active else "Kích hoạt lại"
            self._btn_toggle_cat.configure(state="normal", text=toggle_text)
        else:
            self._btn_toggle_cat.configure(state="disabled", text="Đổi trạng thái")

    def _on_filter_categories(self) -> None:
        self._load_categories()

    def _on_refresh_categories(self) -> None:
        self._cat_status_filter_var.set(FILTER_ALL_STATUSES)
        self._load_categories()

    def _on_add_category(self) -> None:
        if self._category_service is None:
            return

        ExpenseCategoryDialog(
            self,
            service=self._category_service,
            on_success=self._on_category_saved,
        )

    def _on_edit_category(self) -> None:
        if self._selected_category is None or self._category_service is None:
            return

        ExpenseCategoryDialog(
            self,
            service=self._category_service,
            category=self._selected_category,
            on_success=self._on_category_saved,
        )

    def _on_view_category_detail(self) -> None:
        if self._selected_category is None:
            return

        ExpenseCategoryDetailDialog(
            self,
            category=self._selected_category,
            on_edit_request=lambda _: self._on_edit_category(),
        )

    def _on_category_saved(self, _cat: ExpenseCategory) -> None:
        self._load_categories()
        # Đồng thời cập nhật lại danh mục cho tab khoản chi nếu cần
        self._load_expenses()

    def _on_toggle_category_status(self) -> None:
        if (
            self._selected_category is None or self._category_service is None
            or self._category_write_pending
        ):
            return

        cat = self._selected_category
        new_active = not cat.is_active
        action_name = "kích hoạt lại" if new_active else "ngừng hoạt động"

        confirm = messagebox.askyesno(
            f"Xác nhận {action_name}",
            f"Bạn có chắc chắn muốn {action_name} danh mục '{cat.name}'?\n\n"
            + (
                "Khoản chi cũ vẫn giữ danh mục này. Bạn không thể gán thêm khoản chi vào danh mục."
                if not new_active
                else "Danh mục sẽ sẵn sàng để gán cho các khoản chi mới."
            ),
            parent=self,
        )
        if not confirm:
            return

        self._category_write_pending = True
        self._set_categories_busy(True)
        cat_id = cat.category_id
        data = ExpenseCategoryInput(name=cat.name, description=cat.description, is_active=new_active)

        def task() -> ExpenseCategory:
            assert self._category_service is not None
            return self._category_service.update_category(cat_id, data)

        def on_success(_: ExpenseCategory) -> None:
            self._category_write_pending = False
            messagebox.showinfo("Thành công", f"Đã {action_name} danh mục thành công.", parent=self)
            self._load_categories()
            self._load_expenses()

        def on_error(exc: Exception) -> None:
            self._category_write_pending = False
            self._set_categories_busy(self._is_loading_categories)
            self._update_category_action_buttons()
            if isinstance(exc, ExpenseError):
                messagebox.showerror("Lỗi dữ liệu", str(exc), parent=self)
            elif isinstance(exc, DatabaseError):
                messagebox.showerror(
                    "Lỗi cơ sở dữ liệu", "Không thể cập nhật danh mục.", parent=self,
                )
            else:
                messagebox.showerror("Lỗi hệ thống", "Vui lòng thử lại.", parent=self)

        run_async(self, task, on_success, on_error, track_write=True)

    def _on_delete_category(self) -> None:
        if (
            self._selected_category is None or self._category_service is None
            or self._category_write_pending
        ):
            return

        cat = self._selected_category
        confirm = messagebox.askyesno(
            "Xác nhận xóa danh mục",
            f"Bạn có chắc chắn muốn xóa danh mục '{cat.name}'?\n\n"
            "Chỉ có thể xóa danh mục chưa từng có khoản chi nào tham chiếu.",
            icon="warning",
            parent=self,
        )
        if not confirm:
            return

        self._category_write_pending = True
        self._set_categories_busy(True)
        cat_id = cat.category_id

        def task() -> None:
            assert self._category_service is not None
            self._category_service.delete_category(cat_id)

        def on_success(_: None) -> None:
            self._category_write_pending = False
            messagebox.showinfo("Thành công", "Đã xóa danh mục chi phí thành công.", parent=self)
            self._load_categories()
            self._load_expenses()

        def on_error(exc: Exception) -> None:
            self._category_write_pending = False
            self._set_categories_busy(self._is_loading_categories)
            self._update_category_action_buttons()
            if isinstance(exc, ExpenseCategoryInUseError):
                messagebox.showerror(
                    "Không thể xóa",
                    "Danh mục này đã có các khoản chi tham chiếu trong hệ thống.\n\n"
                    "Để giữ nguyên lịch sử tài chính, bạn có thể chọn 'Ngừng hoạt động' "
                    "thay vì xóa hoàn toàn.",
                    parent=self,
                )
            elif isinstance(exc, (ExpenseCategoryNotFoundError, ExpenseValidationError)):
                messagebox.showerror("Lỗi dữ liệu", str(exc), parent=self)
            elif isinstance(exc, DatabaseError):
                messagebox.showerror(
                    "Lỗi cơ sở dữ liệu", "Không thể xóa danh mục.", parent=self,
                )
            else:
                messagebox.showerror("Lỗi hệ thống", "Vui lòng thử lại.", parent=self)

        run_async(self, task, on_success, on_error, track_write=True)
