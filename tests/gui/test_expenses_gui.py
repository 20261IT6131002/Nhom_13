"""Luồng quản lý chi phí qua widget Tkinter và worker."""

from contextlib import closing
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from threading import Event as ThreadEvent
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import Mock
from uuid import uuid4

from event_manager.database import (
    DatabaseOperationError, DatabaseUnavailableError,
)
from event_manager.event import Event, EventInput
from event_manager.event_service import EventService
from event_manager.expense import (
    Expense, ExpenseCategory, ExpenseCategoryInput, ExpenseInput,
)
from event_manager.expense_service import (
    ExpenseCategoryService, ExpenseService,
)
from event_manager.ui.main_window import MainWindow
from event_manager.ui.views.expense_dialog import (
    ExpenseCategoryDialog, ExpenseDetailDialog, ExpenseDialog,
)
from event_manager.ui.views.expense_view import ExpenseView
from event_manager.venue import VenueInput
from event_manager.venue_service import VenueService
from mysql_support import TestDatabaseClient
from tk_support import TkGuiCase, enter_text


START = datetime(2030, 3, 15, 9)
END = START + timedelta(hours=2)
DETAILS = ("SELECT amount FROM expenses", "mysql.example.invalid",
           "password=example", "token=example")


def choose(combo: ttk.Combobox, index: int) -> None:
    combo.current(index)
    combo.event_generate("<<ComboboxSelected>>")


def choose_id(combo: ttk.Combobox, item_id: int) -> None:
    (index,) = (
        index for index, value in enumerate(combo["values"])
        if value.startswith(f"[{item_id}] ")
    )
    choose(combo, index)


def set_text(widget: tk.Text, value: str) -> None:
    widget.delete("1.0", "end")
    widget.insert("1.0", value)


class ExpenseGuiCase(TkGuiCase):
    def open_view(self) -> None:
        self.window = MainWindow(
            self.root, event_service=self.events,
            expense_service=self.expenses,
            expense_category_service=self.categories,
        )
        self.window.pack(fill=tk.BOTH, expand=True)
        self.window._navigation_buttons["expenses"].invoke()
        (self.view,) = self.window._content_panel.winfo_children()
        self.assertIsInstance(self.view, ExpenseView)
        self.wait_for_lists()

    def wait_for_lists(self) -> None:
        self.wait_for(
            lambda: self.view._btn_add_expense.instate(["!disabled"])
            and self.view._btn_add_category.instate(["!disabled"]),
            "tải xong hai danh sách chi phí",
        )

    def open_dialog(self, button, dialog_type):
        button.invoke()
        (dialog,) = [
            child for child in self.view.winfo_children()
            if isinstance(child, dialog_type)
        ]
        return dialog

    def save(self, dialog) -> None:
        dialog._btn_save.invoke()
        self.wait_for(lambda: not dialog.winfo_exists(), "đóng form sau lưu")
        self.wait_for_lists()

    def select_row(self, tree, item_id: int, button) -> None:
        tree.selection_set(str(item_id))
        self.wait_for(lambda: button.instate(["!disabled"]), "chọn dòng")

    def select_event(self, event_id: int) -> None:
        choose_id(self.view._exp_event_combo, event_id)
        self.wait_for_lists()

    def assert_summary(self, budget: str, actual: str, diff: str) -> None:
        self.assertEqual(self.view._budget_val_var.get(), budget + " VNĐ")
        self.assertEqual(self.view._actual_val_var.get(), actual + " VNĐ")
        self.assertEqual(self.view._diff_val_var.get(), diff + " VNĐ")

    def assert_safe(self, message: str) -> None:
        for detail in DETAILS:
            self.assertNotIn(detail, message)


class ExpenseWidgetTests(ExpenseGuiCase):
    def setUp(self) -> None:
        super().setUp()
        self.expenses = Mock(spec=ExpenseService)
        self.categories = Mock(spec=ExpenseCategoryService)
        self.events = Mock(spec=EventService)
        self.event = Event(
            1, 1, "Hội thảo", None, START, END, None, Decimal("0.00"),
            "draft", START, START,
        )
        self.category = ExpenseCategory(
            2, "Thiết bị", None, True, START, START,
        )
        self.item = Expense(
            3, 1, 2, "Máy chiếu", Decimal("0.10"), date(2030, 3, 15),
            None, None, START, START,
        )
        self.events.list_events.return_value = [self.event]
        self.categories.list_categories.return_value = [self.category]
        self.expenses.list_expenses.return_value = []
        self.expenses.total_for_event.return_value = Decimal("0.00")

    def test_tabs_empty_categories_and_category_validation(self) -> None:
        self.categories.list_categories.return_value = []
        self.open_view()
        self.assertEqual(
            self.view._notebook.select(), str(self.view._tab_expenses),
        )
        self.view._notebook.select(self.view._tab_categories)
        self.assertEqual(self.view._cat_tree.get_children(), ())
        self.assertIn("Không có dữ liệu", self.view._cat_count_var.get())
        dialog = self.open_dialog(
            self.view._btn_add_category, ExpenseCategoryDialog,
        )
        for name, message in (("", "để trống"), ("x" * 101, "100 ký tự")):
            enter_text(dialog._name_entry, name)
            dialog._btn_save.invoke()
            self.assertIn(message, dialog._error_var.get())
        self.categories.create_category.assert_not_called()
        dialog._btn_cancel.invoke()
        self.assertFalse(dialog.winfo_exists())
        self.view._notebook.select(self.view._tab_expenses)
        self.assertEqual(
            self.view._notebook.select(), str(self.view._tab_expenses),
        )
        self.assertEqual(self.view._exp_tree.get_children(), ())

    def test_required_fields_and_amount_validation_via_save(self) -> None:
        self.open_view()
        dialog = self.open_dialog(self.view._btn_add_expense, ExpenseDialog)
        for combo, message in (
            (dialog._event_combo, "chọn sự kiện"),
            (dialog._category_combo, "chọn danh mục"),
        ):
            self.assertTrue(combo["values"])
            combo.set("")
            dialog._btn_save.invoke()
            self.assertIn(message, dialog._error_var.get())
            choose(combo, 0)
        for value, message in (("", "để trống"), ("x" * 256, "255 ký tự")):
            enter_text(dialog._desc_entry, value)
            dialog._btn_save.invoke()
            self.assertIn(message, dialog._error_var.get())
        enter_text(dialog._desc_entry, self.item.description)
        for value, message in (
            ("0", "từ 0.01"), ("-0.20", "từ 0.01"), ("abc", "hợp lệ"),
            ("10000000000000", "từ 0.01"), ("0.105", "2 chữ số"),
            ("0,10", "hợp lệ"), ("0,100", "hợp lệ"),
        ):
            with self.subTest(amount=value):
                enter_text(dialog._amount_entry, value)
                dialog._btn_save.invoke()
                self.assertIn(message, dialog._error_var.get())
        self.expenses.create_expense.assert_not_called()
        grouped = replace(self.item, amount=Decimal("1000.10"))
        self.expenses.create_expense.return_value = grouped
        self.expenses.list_expenses.return_value = [grouped]
        enter_text(dialog._amount_entry, "1,000.10")
        self.save(dialog)
        submitted = self.expenses.create_expense.call_args.args[0]
        self.assertEqual(submitted.amount, Decimal("1000.10"))
        self.assertEqual(self.view._exp_tree.set("3", "amount"), "1,000.10")

    def test_zero_budget_with_no_expense_and_positive_expense(self) -> None:
        self.open_view()
        self.expenses.total_for_event.assert_not_called()
        self.assertIn("Vui lòng chọn", self.view._budget_val_var.get())
        self.select_event(self.event.event_id)
        self.assert_summary("0.00", "0.00", "+0.00")
        self.expenses.total_for_event.assert_called_once_with(1)
        self.expenses.total_for_event.return_value = self.item.amount
        self.expenses.list_expenses.return_value = [self.item]
        self.select_event(self.event.event_id)
        self.assert_summary("0.00", "0.10", "-0.10")
        self.assertIn("Cảnh báo", self.view._diff_status_var.get())

    def test_latest_event_wins_and_leaving_view_cancels_poll(self) -> None:
        entered = ThreadEvent()
        release = ThreadEvent()
        self.addCleanup(release.set)
        new = replace(self.event, event_id=2, title="Sự kiện mới")
        new_item = replace(self.item, expense_id=4, event_id=2)
        self.events.list_events.return_value = [self.event, new]

        def list_expenses(event_id, _category_id):
            if event_id == 1:
                entered.set()
                if not release.wait(8):
                    raise TimeoutError("Chưa giải phóng worker đọc chi phí.")
                return [self.item]
            return [new_item] if event_id == 2 else []

        self.expenses.list_expenses.side_effect = list_expenses
        self.expenses.total_for_event.side_effect = (
            lambda event_id: Decimal("0.20") if event_id == 2 else self.item.amount
        )
        self.open_view()
        choose_id(self.view._exp_event_combo, 1)
        self.wait_for(entered.is_set, "truy vấn cũ bắt đầu")
        self.view._notebook.select(self.view._tab_categories)
        self.view._notebook.select(self.view._tab_expenses)
        choose_id(self.view._exp_event_combo, 2)
        self.wait_for(
            lambda: self.view._exp_tree.get_children() == ("4",),
            "hiển thị phản hồi mới trước phản hồi cũ",
        )
        release.set()
        self.wait_for(
            lambda: not self.root.tk.call("after", "info"),
            "worker cũ hoàn tất",
        )
        self.assertEqual(self.view._exp_tree.get_children(), ("4",))
        self.assertEqual(self.view._budget_event_title_var.get(), new.title)
        self.assert_summary("0.00", "0.20", "-0.20")

        entered.clear()
        release.clear()
        choose_id(self.view._exp_event_combo, 1)
        self.wait_for(entered.is_set, "truy vấn trước khi rời màn hình")
        timers = set(self.root.tk.splitlist(self.root.tk.call("after", "info")))
        self.assertTrue(timers)
        self.window._navigation_buttons["overview"].invoke()
        self.assertFalse(self.view.winfo_exists())
        pending = set(self.root.tk.splitlist(self.root.tk.call("after", "info")))
        self.assertFalse(timers & pending)
        release.set()
        self.error.assert_not_called()

    def test_summary_query_failure_does_not_report_zero_and_can_retry(self) -> None:
        self.open_view()
        self.expenses.total_for_event.side_effect = DatabaseUnavailableError(
            " | ".join(DETAILS)
        )
        self.select_event(self.event.event_id)
        self.error.assert_called_once()
        self.assert_safe(self.error.call_args.args[1])
        self.assertNotEqual(self.view._actual_val_var.get(), "0.00 VNĐ")
        self.expenses.total_for_event.side_effect = None
        self.expenses.total_for_event.return_value = Decimal("0.10")
        self.select_event(self.event.event_id)
        self.assert_summary("0.00", "0.10", "-0.10")

    def test_save_blocks_repeated_keys_and_close_then_retries(self) -> None:
        self.root.deiconify()
        self.open_view()
        entered = ThreadEvent()
        release = ThreadEvent()
        self.addCleanup(release.set)

        def create(data: ExpenseInput) -> Expense:
            if not entered.is_set():
                entered.set()
                if not release.wait(8):
                    raise TimeoutError("Chưa giải phóng worker lưu chi phí.")
                raise DatabaseOperationError("Deadlock: " + " | ".join(DETAILS))
            self.expenses.list_expenses.return_value = [self.item]
            return self.item

        self.expenses.create_expense.side_effect = create
        dialog = self.open_dialog(self.view._btn_add_expense, ExpenseDialog)
        enter_text(dialog._desc_entry, self.item.description)
        enter_text(dialog._amount_entry, "0.10")
        enter_text(dialog._date_entry, self.item.expense_date.isoformat())
        set_text(dialog._notes_text, "Giữ sau lỗi")
        dialog._desc_entry.focus_force()
        dialog._btn_save.invoke()
        self.wait_for(entered.is_set, "worker lưu bắt đầu")
        keys = []
        dialog._desc_entry.bind("<Return>", lambda _: keys.append("Enter"), add="+")
        for _ in range(2):
            dialog._btn_save.invoke()
            dialog._desc_entry.event_generate("<Return>")
        self.assertEqual(keys, ["Enter", "Enter"])
        dialog._desc_entry.event_generate("<Escape>")
        self.assertTrue(dialog.winfo_exists())
        command = dialog.protocol("WM_DELETE_WINDOW")
        self.assertTrue(command)
        dialog.tk.call(command)
        self.assertTrue(dialog.winfo_exists(), "nút đóng khi worker đang lưu")
        self.expenses.create_expense.assert_called_once()
        release.set()
        self.wait_for(lambda: bool(dialog._error_var.get()), "lỗi lưu")
        self.assert_safe(dialog._error_var.get())
        self.assertIn("Lỗi cơ sở dữ liệu", dialog._error_var.get())
        self.assertEqual(dialog._desc_entry.get(), self.item.description)
        self.assertEqual(dialog._amount_entry.get(), "0.10")
        self.assertEqual(dialog._notes_text.get("1.0", "end-1c"), "Giữ sau lỗi")
        self.save(dialog)
        self.assertEqual(self.expenses.create_expense.call_count, 2)
        sent = self.expenses.create_expense.call_args.args[0]
        self.assertEqual(sent.amount, Decimal("0.10"))
        self.assertIsInstance(sent.amount, Decimal)
        self.assertEqual(self.view._exp_tree.get_children(), ("3",))


class ExpenseMySQLGuiTests(ExpenseGuiCase):
    database: TestDatabaseClient | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if cls.database is None:
            raise unittest.SkipTest("Dùng python run_all_tests.py.")
        super().setUpClass()

    def setUp(self) -> None:
        super().setUp()
        self.prefix = f"expense_gui_{uuid4().hex}_"
        self.expenses = ExpenseService(self.database)
        self.categories = ExpenseCategoryService(self.database)
        self.events = EventService(self.database)
        self.venues = VenueService(self.database)
        self.addCleanup(self.cleanup_data)

    def cleanup_data(self) -> None:
        prefix = (len(self.prefix), self.prefix)
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "DELETE x FROM expenses x JOIN events e "
                    "ON e.event_id = x.event_id JOIN expense_categories c "
                    "ON c.category_id = x.category_id "
                    "WHERE LEFT(e.title, %s) = %s AND LEFT(c.name, %s) = %s "
                    "AND LEFT(x.description, %s) = %s",
                    prefix * 3,
                )
                for table, column in (
                    ("expense_categories", "name"), ("events", "title"),
                    ("venues", "name"),
                ):
                    cursor.execute(
                        f"DELETE FROM {table} WHERE LEFT({column}, %s) = %s",
                        prefix,
                    )

    def event(self, suffix: str, budget: str = "0.30") -> Event:
        venue = self.venues.create_venue(
            VenueInput(self.prefix + suffix, "Phòng kiểm thử", 20),
        )
        return self.events.create_event(EventInput(
            venue.venue_id, self.prefix + suffix, START, END,
            budget=Decimal(budget),
        ))

    def category(self, suffix: str, active: bool = True) -> ExpenseCategory:
        return self.categories.create_category(ExpenseCategoryInput(
            self.prefix + suffix, is_active=active,
        ))

    def expense(
        self, event: Event, category: ExpenseCategory, suffix: str, amount: str,
    ) -> Expense:
        return self.expenses.create_expense(ExpenseInput(
            event.event_id, category.category_id, self.prefix + suffix,
            Decimal(amount), START.date(),
        ))

    def test_category_crud_duplicate_and_status_filter(self) -> None:
        self.open_view()
        self.view._notebook.select(self.view._tab_categories)
        tree = self.view._cat_tree
        name = self.prefix + "Thiết bị"
        form = self.open_dialog(
            self.view._btn_add_category, ExpenseCategoryDialog,
        )
        enter_text(form._name_entry, name)
        set_text(form._desc_text, "Mô tả đầu")
        self.save(form)
        (category,) = (
            cat for cat in self.categories.list_categories() if cat.name == name
        )
        item_id = str(category.category_id)
        self.assertEqual(tree.set(item_id, "name"), name)
        self.assertEqual(category.description, "Mô tả đầu")

        duplicate = self.open_dialog(
            self.view._btn_add_category, ExpenseCategoryDialog,
        )
        enter_text(duplicate._name_entry, self.prefix + "THIET BI")
        duplicate._btn_save.invoke()
        self.wait_for(lambda: bool(duplicate._error_var.get()), "tên trùng")
        self.assertIn("đã tồn tại", duplicate._error_var.get())
        duplicate._btn_cancel.invoke()
        self.assertEqual(
            self.categories.get_category(category.category_id), category,
        )

        self.select_row(tree, category.category_id, self.view._btn_edit_cat)
        edit = self.open_dialog(self.view._btn_edit_cat, ExpenseCategoryDialog)
        renamed = self.prefix + "Thiết bị mới"
        enter_text(edit._name_entry, renamed)
        set_text(edit._desc_text, "Mô tả đã sửa")
        self.save(edit)
        self.assertEqual(tree.set(item_id, "name"), renamed)
        updated = self.categories.get_category(category.category_id)
        self.assertEqual(
            (updated.name, updated.description), (renamed, "Mô tả đã sửa"),
        )

        choose(self.view._cat_status_combo, 1)
        self.wait_for_lists()
        self.select_row(tree, category.category_id, self.view._btn_toggle_cat)
        self.view._btn_toggle_cat.invoke()
        self.wait_for_lists()
        self.assertFalse(tree.exists(item_id))
        self.assertFalse(
            self.categories.get_category(category.category_id).is_active
        )
        choose(self.view._cat_status_combo, 2)
        self.wait_for_lists()
        self.select_row(tree, category.category_id, self.view._btn_toggle_cat)
        self.assertEqual(self.view._btn_toggle_cat.cget("text"), "Kích hoạt lại")
        self.view._btn_toggle_cat.invoke()
        self.wait_for_lists()
        self.assertFalse(tree.exists(item_id))
        self.assertTrue(
            self.categories.get_category(category.category_id).is_active
        )
        choose(self.view._cat_status_combo, 0)
        self.wait_for_lists()
        self.select_row(tree, category.category_id, self.view._btn_delete_cat)
        self.view._btn_delete_cat.invoke()
        self.wait_for_lists()
        self.assertIn(renamed, self.confirm.call_args.args[1])
        self.assertFalse(tree.exists(item_id))
        self.assertNotIn(
            category.category_id,
            {cat.category_id for cat in self.categories.list_categories()},
        )

    def test_expense_crud_detail_and_live_budget_totals(self) -> None:
        event = self.event("Hội thảo")
        category = self.category("Thiết bị")
        self.open_view()
        self.select_event(event.event_id)
        self.assert_summary("0.30", "0.00", "+0.30")
        dialog = self.open_dialog(self.view._btn_add_expense, ExpenseDialog)
        choose_id(dialog._event_combo, event.event_id)
        choose_id(dialog._category_combo, category.category_id)
        description = self.prefix + "Máy chiếu"
        enter_text(dialog._desc_entry, description)
        enter_text(dialog._amount_entry, "0.10")
        enter_text(dialog._date_entry, "2030-03-15")
        self.save(dialog)
        (saved,) = self.expenses.list_expenses(event.event_id)
        self.assertEqual(saved.amount, Decimal("0.10"))
        self.assertEqual(saved.category_id, category.category_id)
        self.assert_summary("0.30", "0.10", "+0.20")
        tree = self.view._exp_tree
        self.assertEqual(tree.get_children(), (str(saved.expense_id),))
        self.assertEqual(
            tree.set(str(saved.expense_id), "description"), description,
        )
        self.assertEqual(self.view._exp_count_var.get(), "Tổng số: 1 khoản chi")

        self.select_row(tree, saved.expense_id, self.view._btn_edit_exp)
        edit = self.open_dialog(self.view._btn_edit_exp, ExpenseDialog)
        changed = self.prefix + "Máy chiếu và phụ kiện"
        enter_text(edit._desc_entry, changed)
        enter_text(edit._amount_entry, "0.30")
        enter_text(edit._date_entry, "2030-03-16")
        set_text(edit._notes_text, "Đã đối chiếu")
        self.save(edit)
        updated = self.expenses.get_expense(saved.expense_id)
        self.assertEqual(updated.description, changed)
        self.assertEqual(updated.expense_date, date(2030, 3, 16))
        self.assertEqual(updated.notes, "Đã đối chiếu")
        self.assertEqual(updated.amount, Decimal("0.30"))
        self.assert_summary("0.30", "0.30", "+0.00")

        self.select_row(tree, saved.expense_id, self.view._btn_view_exp)
        detail = self.open_dialog(self.view._btn_view_exp, ExpenseDetailDialog)
        labels = []
        close_button = None
        pending = list(detail.winfo_children())
        while pending:
            widget = pending.pop()
            pending.extend(widget.winfo_children())
            if isinstance(widget, ttk.Label):
                labels.append(widget.cget("text"))
            if isinstance(widget, ttk.Button) and widget.cget("text") == "Đóng":
                close_button = widget
        for value in (changed, "Đã đối chiếu", "2030-03-16", "0.30 VNĐ"):
            self.assertIn(value, labels)
        self.assertIsNotNone(close_button)
        close_button.invoke()
        self.assertFalse(detail.winfo_exists())

        edit = self.open_dialog(self.view._btn_edit_exp, ExpenseDialog)
        enter_text(edit._amount_entry, "0.31")
        self.save(edit)
        self.assert_summary("0.30", "0.31", "-0.01")
        self.assertIn("Cảnh báo", self.view._diff_status_var.get())
        self.assertEqual(
            self.events.get_event(event.event_id).budget, Decimal("0.30"),
        )
        self.select_row(tree, saved.expense_id, self.view._btn_delete_exp)
        self.confirm.return_value = False
        self.view._btn_delete_exp.invoke()
        self.assertTrue(tree.exists(str(saved.expense_id)))
        self.assertEqual(
            self.expenses.get_expense(saved.expense_id).amount, Decimal("0.31"),
        )
        self.confirm.return_value = True
        self.view._btn_delete_exp.invoke()
        self.wait_for_lists()
        self.assertIn(changed, self.confirm.call_args.args[1])
        self.assertEqual(self.expenses.list_expenses(event.event_id), [])
        self.assertEqual(tree.get_children(), ())
        self.assertIn("Tổng số: 0 khoản chi", self.view._exp_count_var.get())
        self.assert_summary("0.30", "0.00", "+0.30")

    def test_filters_and_historical_inactive_category(self) -> None:
        event = self.event("Hội thảo")
        other = self.event("Triển lãm", budget="0.00")
        historical = self.category("Danh mục lịch sử")
        active = self.category("Thiết bị")
        inactive = self.category("Danh mục khác đã ngừng", active=False)
        saved = self.expense(event, historical, "Khoản chi lịch sử", "0.10")
        current = self.expense(event, active, "Khoản chi mới", "0.20")
        remote = self.expense(other, active, "Khoản chi khác", "0.40")
        self.open_view()
        self.view._notebook.select(self.view._tab_categories)
        self.select_row(
            self.view._cat_tree, historical.category_id, self.view._btn_delete_cat,
        )
        self.view._btn_delete_cat.invoke()
        self.wait_for_lists()
        self.assertIn("tham chiếu", self.error.call_args.args[1])
        self.select_row(
            self.view._cat_tree, historical.category_id, self.view._btn_toggle_cat,
        )
        self.view._btn_toggle_cat.invoke()
        self.wait_for_lists()
        self.assertFalse(
            self.categories.get_category(historical.category_id).is_active
        )
        self.assertEqual(self.expenses.get_expense(saved.expense_id), saved)
        self.view._notebook.select(self.view._tab_expenses)
        choose_id(self.view._exp_category_combo, active.category_id)
        self.wait_for_lists()
        tree = self.view._exp_tree
        self.assertEqual(
            set(tree.get_children()),
            {str(current.expense_id), str(remote.expense_id)},
        )
        self.select_event(other.event_id)
        self.assertEqual(tree.get_children(), (str(remote.expense_id),))
        self.assert_summary("0.00", "0.40", "-0.40")
        self.select_event(event.event_id)
        self.assertEqual(tree.get_children(), (str(current.expense_id),))
        self.assert_summary("0.30", "0.30", "+0.00")
        choose(self.view._exp_category_combo, 0)
        self.wait_for_lists()
        self.assertEqual(
            set(tree.get_children()),
            {str(current.expense_id), str(saved.expense_id)},
        )

        form = self.open_dialog(self.view._btn_add_expense, ExpenseDialog)
        options = form._category_combo["values"]
        self.assertIn(f"[{active.category_id}] {active.name}", options)
        for category in (historical, inactive):
            self.assertFalse(any(
                value.startswith(f"[{category.category_id}] ") for value in options
            ))
        form._btn_cancel.invoke()
        self.select_row(tree, saved.expense_id, self.view._btn_edit_exp)
        edit = self.open_dialog(self.view._btn_edit_exp, ExpenseDialog)
        self.assertIn("Đã ngừng hoạt động", edit._category_combo.get())
        options = edit._category_combo["values"]
        self.assertFalse(any(
            value.startswith(f"[{inactive.category_id}] ") for value in options
        ))
        enter_text(edit._amount_entry, "0.15")
        self.save(edit)
        updated = self.expenses.get_expense(saved.expense_id)
        self.assertEqual(updated.category_id, historical.category_id)
        self.assertEqual(updated.amount, Decimal("0.15"))
        self.assert_summary("0.30", "0.35", "-0.05")

        self.select_row(tree, saved.expense_id, self.view._btn_edit_exp)
        edit = self.open_dialog(self.view._btn_edit_exp, ExpenseDialog)
        choose_id(edit._category_combo, active.category_id)
        self.categories.update_category(
            active.category_id, ExpenseCategoryInput(active.name, is_active=False),
        )
        edit._btn_save.invoke()
        self.wait_for(
            lambda: bool(edit._error_var.get()), "danh mục vừa ngừng hoạt động",
        )
        self.assertIn("đã ngừng hoạt động", edit._error_var.get())
        self.assertEqual(self.expenses.get_expense(saved.expense_id), updated)
