"""Chạy các luồng Venues qua widget Tkinter và worker thật."""

from contextlib import closing
import gc
from time import monotonic, sleep
import tkinter as tk
from tkinter import messagebox, ttk
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from event_manager.database import DatabaseUnavailableError
from event_manager.ui.main_window import MainWindow
from event_manager.ui.views.venue_dialog import VenueDialog
from event_manager.ui.views.venue_view import VenueView
from event_manager.venue_service import MAX_UNSIGNED_INT, VenueService
from mysql_support import TestDatabaseClient


def enter_text(entry: ttk.Entry, text: str) -> None:
    entry.delete(0, tk.END)
    entry.insert(0, text)


class VenueGuiCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # Giải phóng các vòng tham chiếu Tkinter trên luồng chính.
        if gc.isenabled():
            gc.disable()
            cls.addClassCleanup(gc.enable)
        cls.addClassCleanup(gc.collect)

    def setUp(self) -> None:
        gc.collect()
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.callback_error = self.patch_mock(
            self.root, "report_callback_exception"
        )
        self.confirm = self.patch_mock(
            messagebox, "askyesno", return_value=True
        )
        self.info = self.patch_mock(messagebox, "showinfo")
        self.warning = self.patch_mock(messagebox, "showwarning")
        self.error = self.patch_mock(messagebox, "showerror")
        self.addCleanup(self.assert_callbacks_ok)

    def patch_mock(self, target, name: str, **kwargs) -> Mock:
        patcher = patch.object(target, name, **kwargs)
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock

    def assert_callbacks_ok(self) -> None:
        if self.callback_error.called:
            _, exc, traceback = self.callback_error.call_args.args
            raise exc.with_traceback(traceback)

    def wait_for(self, condition, description: str) -> None:
        deadline = monotonic() + 12
        while monotonic() < deadline:
            self.root.update()
            self.assert_callbacks_ok()
            if condition():
                return
            sleep(0.01)
        self.fail(f"Hết thời gian chờ: {description}")

    def open_venues(self, service: VenueService) -> VenueView:
        self.window = MainWindow(self.root, venue_service=service)
        self.window.pack(fill=tk.BOTH, expand=True)
        return self.current_view()

    def current_view(self) -> VenueView:
        (view,) = self.window._content_panel.winfo_children()
        self.assertIsInstance(view, VenueView)
        return view

    def wait_for_list(self, view: VenueView) -> None:
        self.wait_for(
            lambda: not view._btn_add.instate(["disabled"]),
            "danh sách địa điểm cho phép thao tác",
        )

    def open_dialog(self, view: VenueView, button: ttk.Button) -> VenueDialog:
        self.assertTrue(button.instate(["!disabled"]))
        button.invoke()
        dialogs = [
            child for child in view.winfo_children()
            if isinstance(child, VenueDialog)
        ]
        self.assertEqual(len(dialogs), 1)
        return dialogs[0]


class VenueWidgetTests(VenueGuiCase):
    def setUp(self) -> None:
        super().setUp()
        self.service = Mock(spec=VenueService)
        self.service.list_venues.return_value = []

    def test_save_shows_validation_errors_and_keeps_form_open(self) -> None:
        view = self.open_venues(self.service)
        self.wait_for_list(view)
        dialog = self.open_dialog(view, view._btn_add)
        self.assertEqual(dialog.title(), "Thêm địa điểm mới")
        oversized_capacity = str(MAX_UNSIGNED_INT + 1)
        for name, address, capacity, error in (
            ("", "Hà Nội", "20", "nhập tên địa điểm"),
            ("Hội trường", "", "20", "nhập địa chỉ"),
            ("Hội trường", "Hà Nội", "", "nhập sức chứa"),
            ("Hội trường", "Hà Nội", "1.5", "số nguyên"),
            ("Hội trường", "Hà Nội", "0", "phải từ 1 đến"),
            ("Hội trường", "Hà Nội", "-1", "phải từ 1 đến"),
            ("Hội trường", "Hà Nội", oversized_capacity, "phải từ 1 đến"),
        ):
            with self.subTest(name=name, address=address, capacity=capacity):
                enter_text(dialog._name_entry, name)
                enter_text(dialog._address_entry, address)
                enter_text(dialog._capacity_entry, capacity)
                dialog._btn_save.invoke()
                self.assertIn(error, dialog._error_label.cget("text"))
                self.assertTrue(dialog._btn_save.instate(["!disabled"]))
                self.assertTrue(dialog.winfo_exists())
        self.service.create_venue.assert_not_called()
        dialog._btn_cancel.invoke()
        self.assertFalse(dialog.winfo_exists())

    def test_connection_error_is_visible_and_refresh_recovers(self) -> None:
        self.service.list_venues.side_effect = [
            DatabaseUnavailableError("Không thể kết nối MySQL."),
            [],
        ]
        view = self.open_venues(self.service)
        self.assertTrue(view._btn_refresh.instate(["disabled"]))
        self.wait_for_list(view)
        self.error.assert_called_once()
        title, message = self.error.call_args.args
        self.assertEqual(title, "Lỗi cơ sở dữ liệu")
        self.assertIn("Không thể kết nối MySQL", message)
        self.assertEqual(view._count_label.cget("text"),
                         "Lỗi kết nối cơ sở dữ liệu.")
        self.assertFalse(view._tree.get_children())

        view._btn_refresh.invoke()
        self.wait_for_list(view)
        self.assertIn("0 địa điểm", view._count_label.cget("text"))
        self.assertEqual(self.service.list_venues.call_count, 2)
        self.error.assert_called_once()


class VenueMySQLGuiTests(VenueGuiCase):
    database: TestDatabaseClient | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if cls.database is None:
            raise unittest.SkipTest("Dùng python run_all_tests.py.")
        super().setUpClass()

    def setUp(self) -> None:
        super().setUp()
        self.prefix = f"venue_gui_{uuid4().hex}_"
        print(f"Fixture GUI: {self.prefix}", flush=True)
        self.addCleanup(self.cleanup_data)
        self.view = self.open_venues(VenueService(self.database))
        self.wait_for_list(self.view)
        self.search(self.prefix)
        self.assertEqual(self.names(), [])

    def cleanup_data(self) -> None:
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "DELETE FROM venues WHERE LEFT(address, %s) = %s",
                    (len(self.prefix), self.prefix),
                )
        self.assertEqual(self.saved_rows(), [])

    def saved_rows(self) -> list[tuple]:
        with self.database.connection() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "SELECT venue_id, name, address, capacity, is_active "
                    "FROM venues WHERE LEFT(address, %s) = %s "
                    "ORDER BY venue_id",
                    (len(self.prefix), self.prefix),
                )
                return cursor.fetchall()

    def search(self, text: str) -> None:
        enter_text(self.view._search_entry, text)
        self.view._btn_search.invoke()
        self.wait_for_list(self.view)

    def filter_status(self, status: str) -> None:
        combo = self.view._filter_combo
        combo.current(list(combo["values"]).index(status))
        combo.event_generate("<<ComboboxSelected>>")
        self.wait_for_list(self.view)

    def names(self) -> list[str]:
        tree = self.view._tree
        return [tree.set(item, "name") for item in tree.get_children()]

    def select(self, venue_id: int) -> None:
        self.view._tree.selection_set(str(venue_id))
        self.wait_for(
            lambda: self.view._btn_edit.instate(["!disabled"]),
            "nút thao tác được bật sau khi chọn dòng",
        )

    def add_form(self, suffix: str) -> VenueDialog:
        dialog = self.open_dialog(self.view, self.view._btn_add)
        enter_text(dialog._name_entry, self.prefix + suffix)
        enter_text(dialog._address_entry, self.prefix + "Địa chỉ " + suffix)
        enter_text(dialog._capacity_entry, "20")
        return dialog

    def save(self, dialog: VenueDialog) -> None:
        dialog._btn_save.invoke()
        self.wait_for(
            lambda: not dialog.winfo_exists(), "đóng form sau khi lưu"
        )
        self.wait_for_list(self.view)

    def reopen(self) -> None:
        old_view = self.view
        self.window._navigation_buttons["overview"].invoke()
        self.assertFalse(old_view.winfo_exists())
        self.window._navigation_buttons["venues"].invoke()
        self.view = self.current_view()
        self.wait_for_list(self.view)
        self.search(self.prefix)

    def test_create_edit_and_reopen_reads_committed_data(self) -> None:
        self.save(self.add_form("Hội trường"))
        self.assertEqual(self.names(), [self.prefix + "Hội trường"])
        (row,) = self.saved_rows()
        venue_id, _, address, _, _ = row
        self.assertEqual(
            row,
            (venue_id, self.prefix + "Hội trường",
             self.prefix + "Địa chỉ Hội trường", 20, True),
        )

        self.select(venue_id)
        dialog = self.open_dialog(self.view, self.view._btn_edit)
        self.assertEqual(dialog.title(), "Chỉnh sửa địa điểm")
        self.assertEqual(dialog._name_entry.get(), self.prefix + "Hội trường")
        self.assertEqual(dialog._capacity_entry.get(), "20")
        enter_text(dialog._name_entry, self.prefix + "Phòng họp")
        enter_text(dialog._capacity_entry, "40")
        self.save(dialog)
        self.assertEqual(self.saved_rows(), [
            (venue_id, self.prefix + "Phòng họp", address, 40, True),
        ])

        self.reopen()
        self.assertEqual(self.names(), [self.prefix + "Phòng họp"])
        self.assertEqual(int(self.view._tree.set(str(venue_id), "capacity")),
                         40)

    def test_search_filter_and_toggle_status(self) -> None:
        self.save(self.add_form("Hội trường"))
        self.save(self.add_form("Phòng họp"))
        first, second = self.saved_rows()
        venue_id = first[0]
        self.search(second[2])
        self.assertEqual(self.names(), [second[1]])
        self.search(self.prefix)
        self.assertCountEqual(self.names(), [first[1], second[1]])
        self.select(venue_id)
        self.view._btn_toggle_active.invoke()
        self.wait_for_list(self.view)
        self.confirm.assert_called_once()
        self.assertIn(first[1], self.confirm.call_args.args[1])
        self.assertFalse(self.saved_rows()[0][-1])

        self.filter_status("Đang hoạt động")
        self.assertEqual(self.names(), [second[1]])
        self.filter_status("Ngừng hoạt động")
        self.assertEqual(self.names(), [first[1]])
        self.select(venue_id)
        self.assertEqual(self.view._btn_toggle_active.cget("text"),
                         "Kích hoạt lại")
        self.view._btn_toggle_active.invoke()
        self.wait_for_list(self.view)
        self.assertEqual(self.names(), [])
        self.assertTrue(self.saved_rows()[0][-1])
        self.filter_status("Đang hoạt động")
        self.assertCountEqual(self.names(), [first[1], second[1]])

    def test_duplicate_shows_error_and_preserves_existing_row(self) -> None:
        self.save(self.add_form("Phòng họp"))
        original = self.saved_rows()
        dialog = self.add_form("Phòng họp")
        dialog._btn_save.invoke()
        self.wait_for(
            lambda: dialog._btn_save.instate(["!disabled"]),
            "form hiện kết quả khi lưu dữ liệu trùng",
        )
        self.assertIn("Tên và địa chỉ trùng", dialog._error_label.cget("text"))
        self.assertEqual(self.saved_rows(), original)
        self.assertEqual(self.names(), [self.prefix + "Phòng họp"])
        dialog._btn_cancel.invoke()

    def test_delete_confirmation_and_reopen(self) -> None:
        self.save(self.add_form("Phòng họp"))
        (row,) = self.saved_rows()
        self.select(row[0])
        self.confirm.side_effect = [False, True]
        self.view._btn_delete.invoke()
        self.confirm.assert_called_once()
        title, message = self.confirm.call_args.args
        self.assertEqual(title, "Xác nhận xóa địa điểm")
        self.assertIn(row[1], message)
        self.assertEqual(self.saved_rows(), [row])
        self.assertEqual(self.names(), [row[1]])
        self.info.assert_not_called()

        self.view._btn_delete.invoke()
        self.wait_for_list(self.view)
        self.assertEqual(self.confirm.call_count, 2)
        self.info.assert_called_once()
        self.assertIn(row[1], self.info.call_args.args[1])
        self.assertEqual(self.saved_rows(), [])
        self.assertEqual(self.names(), [])
        self.reopen()
        self.assertEqual(self.names(), [])
