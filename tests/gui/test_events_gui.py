"""Luồng thao tác Events qua widget Tkinter và worker thật."""

from collections.abc import Iterator
from contextlib import closing
from datetime import datetime, timedelta
from decimal import Decimal
from threading import Event as ThreadEvent
import tkinter as tk
from tkinter import ttk
from typing import TypeVar
import unittest
from unittest.mock import Mock
from uuid import uuid4

from event_manager.database import DatabaseUnavailableError
from event_manager.event import Event, EventInput, EventValidationError
from event_manager.event_service import EventService
from event_manager.ui.main_window import MainWindow
from event_manager.ui.views.event_dialog import (
    EventDetailDialog,
    EventDialog,
    EventStatusDialog,
)
from event_manager.ui.views.event_view import EventView
from event_manager.venue import Venue, VenueInput
from event_manager.venue_service import VenueService
from mysql_support import TestDatabaseClient
from tk_support import TkGuiCase, enter_text


START = datetime(2030, 3, 15, 9, 0, 15)
END = datetime(2030, 3, 15, 10, 0, 30)
PRIVATE = "SELECT * FROM events; host=test.invalid; token=example"
Dialog = TypeVar("Dialog", bound=tk.Toplevel)


def choose(combo: ttk.Combobox, value: str) -> None:
    combo.current(tuple(combo["values"]).index(value))
    combo.event_generate("<<ComboboxSelected>>")


def descendants(widget: tk.Misc) -> Iterator[tk.Misc]:
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


class EventGuiCase(TkGuiCase):
    def open_events(
        self, service: EventService, venues: VenueService,
    ) -> None:
        self.window = MainWindow(
            self.root, event_service=service, venue_service=venues,
        )
        self.window.pack(fill=tk.BOTH, expand=True)
        self.get_event_view()

    def get_event_view(self) -> None:
        (self.view,) = self.window._content_panel.winfo_children()
        self.assertIsInstance(self.view, EventView)
        self.wait_for_list()

    def wait_for_list(self) -> None:
        self.wait_for(
            lambda: self.view._btn_add.instate(["!disabled"]),
            "danh sách sự kiện sẵn sàng",
        )

    def open_dialog(
        self, button: ttk.Button, dialog_type: type[Dialog],
    ) -> Dialog:
        self.assertTrue(button.instate(["!disabled"]))
        button.invoke()
        dialogs = [
            child for child in self.view.winfo_children()
            if isinstance(child, dialog_type)
        ]
        self.assertEqual(len(dialogs), 1)
        return dialogs[0]

    def fill_form(
        self, dialog: EventDialog, title: str, venue_name: str,
    ) -> None:
        (label,) = [
            label for label in dialog._venue_combo["values"]
            if label.startswith(venue_name + " (")
        ]
        choose(dialog._venue_combo, label)
        enter_text(dialog._title_entry, title)
        enter_text(dialog._start_at_entry, START.strftime("%d/%m/%Y %H:%M:%S"))
        enter_text(dialog._end_at_entry, END.strftime("%Y-%m-%d %H:%M:%S"))

    def wait_for_save(self, dialog: tk.Toplevel) -> None:
        self.wait_for(
            lambda: not dialog.winfo_exists(), "đóng form sau khi lưu"
        )
        self.wait_for_list()

    def titles(self) -> list[str]:
        tree = self.view._tree
        return [tree.set(item, "title") for item in tree.get_children()]

    def select(self, event_id: int) -> None:
        self.view._tree.selection_set(str(event_id))
        self.wait_for(
            lambda: self.view._btn_view.instate(["!disabled"]),
            "nút Xem chi tiết được bật sau khi chọn sự kiện",
        )

    def search(self, text: str) -> None:
        enter_text(self.view._search_entry, text)
        self.view._btn_search.invoke()
        self.wait_for_list()


class EventWidgetTests(EventGuiCase):
    def setUp(self) -> None:
        super().setUp()
        self.service = Mock(spec=EventService)
        self.service.list_events.return_value = []
        self.venues = Mock(spec=VenueService)
        self.venue = Venue(
            2, "Hội trường", "Hà Nội", 20, None, None, True, START, START,
        )
        self.venues.list_venues.return_value = [self.venue]
        self.saved = Event(
            8, 2, "Hội nghị", None, START, END, None, Decimal("0.00"),
            "draft", START, START,
        )

    def test_short_dialog_scrolls_form_and_keeps_save_and_cancel_visible(self) -> None:
        self.root.tk.call("tk", "scaling", 2.0)
        self.root.geometry("960x600")
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        self.open_events(self.service, self.venues)
        dialog = self.open_dialog(self.view._btn_add, EventDialog)
        dialog.geometry("580x450")
        self.root.update()
        canvas = dialog._form_scroll.canvas
        self.assertLess(canvas.yview()[1], 1.0)
        dialog._desc_text.focus_force()
        self.root.update()
        self.assertGreater(canvas.yview()[0], 0.0)
        for button in (dialog._btn_save, dialog._btn_cancel):
            self.assertTrue(button.winfo_ismapped())
            self.assertGreaterEqual(button.winfo_rooty(), canvas.winfo_rooty() + canvas.winfo_height())
            self.assertLessEqual(
                button.winfo_rooty() + button.winfo_height(),
                dialog.winfo_rooty() + dialog.winfo_height(),
            )
        dialog._btn_cancel.invoke()
        self.assertFalse(dialog.winfo_exists())
        self.service.create_event.assert_not_called()

    def test_invalid_required_fields_and_dates_keep_form_open(self) -> None:
        self.open_events(self.service, self.venues)
        self.assertIn("0 sự kiện", self.view._count_label.cget("text"))
        dialog = self.open_dialog(self.view._btn_add, EventDialog)
        self.assertEqual(dialog.title(), "Thêm sự kiện mới")
        for field, invalid, message in (
            (dialog._title_entry, "", "nhập tên sự kiện"),
            (dialog._venue_combo, "", "chọn địa điểm"),
            (dialog._start_at_entry, "", "nhập thời gian bắt đầu"),
            (dialog._end_at_entry, "", "nhập thời gian kết thúc"),
            (
                dialog._start_at_entry, "31/02/2030 09:00",
                "không đúng định dạng",
            ),
            (dialog._end_at_entry, "2030-03-15 08:00", "phải sau"),
        ):
            with self.subTest(field=str(field), invalid=invalid):
                self.fill_form(dialog, self.saved.title, self.venue.name)
                if isinstance(field, ttk.Combobox):
                    field.set(invalid)
                else:
                    enter_text(field, invalid)
                dialog._btn_save.invoke()
                self.assertIn(message, dialog._error_label.cget("text"))
                self.assertTrue(dialog._btn_save.instate(["!disabled"]))
                self.assertTrue(dialog.winfo_exists())
        self.service.create_event.assert_not_called()
        dialog._btn_cancel.invoke()
        self.assertFalse(dialog.winfo_exists())

    def test_list_database_error_recovers_after_refresh(self) -> None:
        self.service.list_events.side_effect = [
            DatabaseUnavailableError(PRIVATE),
            [self.saved],
        ]
        self.open_events(self.service, self.venues)
        self.error.assert_called_once()
        title, message = self.error.call_args.args
        self.assertEqual(title, "Lỗi cơ sở dữ liệu")
        self.assertEqual(
            message, "Không thể tải danh sách sự kiện. Hãy thử lại.",
        )
        self.assertIn("Lỗi kết nối", self.view._count_label.cget("text"))
        self.assertEqual(self.titles(), [])

        self.view._btn_refresh.invoke()
        self.wait_for_list()
        self.assertEqual(self.titles(), [self.saved.title])
        self.assertEqual(self.service.list_events.call_count, 2)
        self.error.assert_called_once()

    def test_save_blocks_repeated_enter_and_allows_retry(self) -> None:
        started = ThreadEvent()
        release = ThreadEvent()
        self.addCleanup(release.set)

        def save(_data: EventInput, status: str) -> Event:
            if self.service.create_event.call_count == 1:
                started.set()
                if not release.wait(timeout=5):
                    raise TimeoutError("Test chưa mở khóa worker lưu sự kiện.")
                raise DatabaseUnavailableError(PRIVATE)
            self.service.list_events.return_value = [self.saved]
            return self.saved

        self.service.create_event.side_effect = save
        self.root.attributes("-alpha", 0.0)
        self.root.deiconify()
        self.open_events(self.service, self.venues)
        dialog = self.open_dialog(self.view._btn_add, EventDialog)
        self.fill_form(dialog, self.saved.title, self.venue.name)
        entry = dialog._title_entry
        entry.focus_force()
        self.wait_for(lambda: self.root.focus_get() == entry, "focus ô tên")
        keys = []
        dialog.bind("<Return>", lambda _: keys.append("Return"))
        dialog._btn_save.invoke()
        self.wait_for(started.is_set, "worker bắt đầu lưu")
        self.assertTrue(dialog._btn_save.instate(["disabled"]))
        self.assertTrue(dialog._btn_cancel.instate(["disabled"]))
        dialog._btn_save.invoke()
        entry.event_generate("<Return>")
        self.assertEqual(keys, ["Return"])
        self.assertEqual(dialog._btn_save.cget("text"), "Đang lưu...")
        release.set()
        self.wait_for(
            lambda: not dialog.winfo_exists()
            or dialog._btn_save.instate(["!disabled"]),
            "hiển thị lỗi lưu hoặc đóng form",
        )
        self.assertEqual(self.service.create_event.call_count, 1)
        self.assertTrue(dialog.winfo_exists())
        self.assertEqual(dialog._error_label.cget("text"),
                         "Không thể lưu sự kiện. Hãy thử lại.")

        dialog._btn_save.invoke()
        self.wait_for_save(dialog)
        self.assertEqual(self.service.create_event.call_count, 2)
        self.service.create_event.assert_called_with(
            EventInput(2, self.saved.title, START, END), status="draft",
        )
        self.assertEqual(self.titles(), [self.saved.title])

    def test_unexpected_list_and_delete_errors_are_safe_and_recover(self) -> None:
        self.service.list_events.side_effect = [
            RuntimeError(PRIVATE), [self.saved], [self.saved], [],
        ]
        self.service.delete_event.side_effect = [RuntimeError(PRIVATE), None]
        self.open_events(self.service, self.venues)
        self.assertEqual(self.error.call_args.args[:2], (
            "Lỗi hệ thống", "Không thể tải danh sách sự kiện. Hãy thử lại.",
        ))
        self.view._btn_refresh.invoke()
        self.wait_for_list()
        self.select(self.saved.event_id)
        self.view._btn_delete.invoke()
        self.wait_for_list()
        self.assertEqual(self.error.call_args.args[:2], (
            "Lỗi hệ thống", "Không thể xóa sự kiện. Hãy thử lại.",
        ))
        self.assertEqual(self.titles(), [self.saved.title])
        self.info.assert_not_called()
        self.select(self.saved.event_id)
        self.view._btn_delete.invoke()
        self.wait_for_list()
        self.assertEqual(self.titles(), [])
        self.assertEqual(self.service.delete_event.call_count, 2)

    def test_unexpected_save_error_preserves_form_and_allows_retry(self) -> None:
        self.service.create_event.side_effect = [
            RuntimeError(PRIVATE),
            EventValidationError("Tên sự kiện không hợp lệ."),
            self.saved,
        ]
        self.open_events(self.service, self.venues)
        dialog = self.open_dialog(self.view._btn_add, EventDialog)
        self.fill_form(dialog, self.saved.title, self.venue.name)
        values = tuple(widget.get() for widget in (
            dialog._title_entry, dialog._venue_combo,
            dialog._start_at_entry, dialog._end_at_entry,
        ))
        for expected in (
            "Không thể lưu sự kiện. Hãy thử lại.",
            "Tên sự kiện không hợp lệ.",
        ):
            dialog._btn_save.invoke()
            self.wait_for(lambda: dialog._btn_save.instate(["!disabled"]),
                          "hoàn tất lần lưu lỗi")
            self.assertEqual(dialog._error_label.cget("text"), expected)
            self.assertEqual(values, tuple(widget.get() for widget in (
                dialog._title_entry, dialog._venue_combo,
                dialog._start_at_entry, dialog._end_at_entry,
            )))
            self.info.assert_not_called()
        self.service.list_events.return_value = [self.saved]
        dialog._btn_save.invoke()
        self.wait_for_save(dialog)
        self.assertEqual(self.titles(), [self.saved.title])

    def test_unexpected_status_error_keeps_selection_for_retry(self) -> None:
        self.service.list_events.return_value = [self.saved]
        self.service.set_status.side_effect = [RuntimeError(PRIVATE), self.saved]
        self.open_events(self.service, self.venues)
        self.select(self.saved.event_id)
        dialog = self.open_dialog(self.view._btn_status, EventStatusDialog)
        choose(dialog._combo, "Đã lên lịch")
        dialog._btn_confirm.invoke()
        self.wait_for(lambda: dialog._btn_confirm.instate(["!disabled"]),
                      "hoàn tất lần đổi trạng thái lỗi")
        self.assertEqual(dialog._error_label.cget("text"),
                         "Không thể cập nhật trạng thái. Hãy thử lại.")
        self.assertEqual(dialog._combo.get(), "Đã lên lịch")
        self.info.assert_not_called()
        dialog._btn_confirm.invoke()
        self.wait_for_save(dialog)
        self.assertEqual(self.service.set_status.call_count, 2)

    def test_venue_lookup_error_does_not_offer_replacement(self) -> None:
        self.service.list_events.return_value = [self.saved]
        alternative = Venue(
            9, "Địa điểm khác", "Hà Nội", 20, None, None, True, START, START,
        )
        self.venues.list_venues.return_value = [alternative]
        self.venues.get_venue.side_effect = RuntimeError(PRIVATE)
        self.open_events(self.service, self.venues)
        self.select(self.saved.event_id)
        dialog = self.open_dialog(self.view._btn_edit, EventDialog)
        self.wait_for(lambda: bool(dialog._error_label.cget("text"))
                      or bool(dialog._venue_combo["values"]),
                      "kết quả tra cứu địa điểm cũ")
        self.assertEqual(dialog._error_label.cget("text"),
                         "Không thể tải danh sách địa điểm. Hãy thử lại.")
        self.assertFalse(dialog._venue_combo["values"])
        self.service.update_event.assert_not_called()


class EventMySQLGuiTests(EventGuiCase):
    database: TestDatabaseClient | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if cls.database is None:
            raise unittest.SkipTest("Dùng python run_all_tests.py.")
        super().setUpClass()

    def setUp(self) -> None:
        super().setUp()
        self.prefix = f"event_gui_{uuid4().hex}_"
        print(f"Fixture GUI Events: {self.prefix}", flush=True)
        self.service = EventService(self.database)
        self.venues = VenueService(self.database)
        self.addCleanup(self.cleanup_data)
        self.venue = self.venues.create_venue(
            VenueInput(self.prefix + "Hội trường", "MySQL GUI test", 20)
        )

    def cleanup_data(self) -> None:
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                prefix = (len(self.prefix), self.prefix)
                cursor.execute(
                    "DELETE r FROM registrations r "
                    "JOIN events e ON r.event_id = e.event_id "
                    "JOIN attendees a ON r.attendee_id = a.attendee_id "
                    "WHERE LEFT(e.title, %s) = %s AND LEFT(a.email, %s) = %s",
                    prefix + prefix,
                )
                for table, column in (
                    ("events", "title"), ("attendees", "email"),
                    ("venues", "name"),
                ):
                    cursor.execute(
                        f"DELETE FROM {table} WHERE LEFT({column}, %s) = %s",
                        prefix,
                    )
                    cursor.execute(
                        f"SELECT COUNT(*) FROM {table} "
                        f"WHERE LEFT({column}, %s) = %s", prefix,
                    )
                    self.assertEqual(cursor.fetchone()[0], 0, table)

    def saved_row(self, suffix: str) -> dict | None:
        with self.database.connection() as connection:
            with closing(connection.cursor(dictionary=True)) as cursor:
                cursor.execute(
                    "SELECT event_id, title, venue_id, status, "
                    "start_at, end_at, capacity_limit, budget, description "
                    "FROM events WHERE title = %s",
                    (self.prefix + suffix,),
                )
                rows = cursor.fetchall()
        self.assertLessEqual(len(rows), 1, "Phát hiện lưu trùng sự kiện")
        return rows[0] if rows else None

    def seed(self, suffix: str, scheduled: bool = False) -> Event:
        return self.service.create_event(
            EventInput(self.venue.venue_id, self.prefix + suffix, START, END),
            status="scheduled" if scheduled else "draft",
        )

    def open_fixture_list(self) -> None:
        self.open_events(self.service, self.venues)
        self.search(self.prefix)

    def add_dialog(self, suffix: str, scheduled: bool = False) -> EventDialog:
        dialog = self.open_dialog(self.view._btn_add, EventDialog)
        self.fill_form(dialog, self.prefix + suffix, self.venue.name)
        if scheduled:
            choose(dialog._status_combo, "Đã lên lịch")
        return dialog

    def save_dialog(self, dialog: EventDialog) -> None:
        dialog._btn_save.invoke()
        self.wait_for_save(dialog)

    def change_status(self, event_id: int, status: str) -> None:
        self.select(event_id)
        dialog = self.open_dialog(self.view._btn_status, EventStatusDialog)
        choose(dialog._combo, status)
        dialog._btn_confirm.invoke()
        self.wait_for_save(dialog)
        title, message = self.confirm.call_args.args
        self.assertEqual(title, "Xác nhận chuyển trạng thái")
        self.assertIn(status, message)

    def reopen(self) -> None:
        previous = self.view
        self.window._navigation_buttons["overview"].invoke()
        self.assertFalse(previous.winfo_exists())
        self.window._navigation_buttons["events"].invoke()
        self.get_event_view()
        self.search(self.prefix)

    def test_create_both_statuses_search_edit_and_reopen(self) -> None:
        self.open_fixture_list()
        self.assertEqual(self.titles(), [])
        self.assertIn("0 sự kiện", self.view._count_label.cget("text"))
        self.save_dialog(self.add_dialog("Nháp"))
        self.save_dialog(self.add_dialog("Lịch", scheduled=True))
        draft = self.saved_row("Nháp")
        self.assertEqual(draft["status"], "draft")
        self.assertEqual(draft["start_at"], START)
        self.assertEqual(self.saved_row("Lịch")["status"], "scheduled")

        choose(self.view._filter_combo, "Đã lên lịch")
        self.wait_for_list()
        self.assertEqual(self.titles(), [self.prefix + "Lịch"])
        choose(self.view._filter_combo, "Tất cả")
        self.wait_for_list()
        self.search(self.prefix + "Nháp")
        self.assertEqual(self.titles(), [self.prefix + "Nháp"])
        self.search(self.prefix)

        self.select(draft["event_id"])
        edit = self.open_dialog(self.view._btn_edit, EventDialog)
        self.assertEqual(edit.title(), "Chỉnh sửa sự kiện")
        self.assertEqual(edit._title_entry.get(), draft["title"])
        enter_text(edit._title_entry, self.prefix + "Đã sửa")
        enter_text(edit._capacity_entry, "18")
        enter_text(edit._budget_entry, "1250.50")
        edit._desc_text.insert("1.0", "Mô tả sau khi sửa")
        self.save_dialog(edit)
        row = self.saved_row("Đã sửa")
        self.assertIsNone(self.saved_row("Nháp"))
        self.assertEqual(row["event_id"], draft["event_id"])
        self.assertEqual((row["start_at"], row["end_at"]), (START, END))
        self.assertEqual(row["capacity_limit"], 18)
        self.assertEqual(row["budget"], Decimal("1250.50"))
        self.assertEqual(row["venue_id"], self.venue.venue_id)
        self.assertEqual(row["description"], "Mô tả sau khi sửa")

        self.reopen()
        self.assertCountEqual(
            self.titles(), [self.prefix + "Lịch", self.prefix + "Đã sửa"],
        )
        self.select(row["event_id"])
        detail = self.open_dialog(self.view._btn_view, EventDetailDialog)
        labels = [
            widget.cget("text") for widget in descendants(detail)
            if isinstance(widget, ttk.Label)
        ]
        self.assertIn("Mô tả sau khi sửa", labels)

    def test_conflicting_schedule_can_be_corrected_and_saved(self) -> None:
        first = self.seed("Đã đặt", scheduled=True)
        self.open_fixture_list()
        self.assertEqual(self.titles(), [first.title])
        dialog = self.add_dialog("Trùng", scheduled=True)
        dialog._btn_save.invoke()
        self.wait_for(
            lambda: dialog._btn_save.instate(["!disabled"]),
            "hiện lỗi trùng lịch",
        )
        self.assertIn(
            "đã có sự kiện lên lịch", dialog._error_label.cget("text")
        )
        self.assertIsNone(self.saved_row("Trùng"))

        enter_text(dialog._start_at_entry, END.isoformat(sep=" "))
        later_end = END + timedelta(hours=1)
        enter_text(dialog._end_at_entry, later_end.isoformat(sep=" "))
        self.save_dialog(dialog)
        self.assertEqual(self.saved_row("Trùng")["start_at"], END)
        self.assertEqual(self.saved_row("Trùng")["status"], "scheduled")

    def test_capacity_and_venue_deactivated_while_form_open(self) -> None:
        self.open_fixture_list()
        dialog = self.add_dialog("Không được lưu")
        enter_text(dialog._capacity_entry, "21")
        dialog._btn_save.invoke()
        self.assertIn("không được vượt quá", dialog._error_label.cget("text"))
        self.assertIsNone(self.saved_row("Không được lưu"))

        enter_text(dialog._capacity_entry, "20")
        self.venues.set_active(self.venue.venue_id, False)
        dialog._btn_save.invoke()
        self.wait_for(
            lambda: dialog._btn_save.instate(["!disabled"]),
            "hiện lỗi địa điểm ngừng hoạt động",
        )
        self.assertIn("ngừng hoạt động", dialog._error_label.cget("text"))
        self.assertIsNone(self.saved_row("Không được lưu"))
        dialog._btn_cancel.invoke()
        other = self.venues.create_venue(
            VenueInput(self.prefix + "Phòng họp", "MySQL GUI test", 15)
        )
        self.reopen()
        dialog = self.open_dialog(self.view._btn_add, EventDialog)
        choices = dialog._venue_combo["values"]
        self.assertFalse(
            any(value.startswith(self.venue.name + " (") for value in choices)
        )
        self.assertTrue(
            any(value.startswith(other.name + " (") for value in choices)
        )

    def test_schedule_then_complete_disables_terminal_actions(self) -> None:
        event = self.seed("Vòng đời")
        self.open_fixture_list()
        self.change_status(event.event_id, "Đã lên lịch")
        self.assertEqual(self.saved_row("Vòng đời")["status"], "scheduled")
        self.change_status(event.event_id, "Đã hoàn thành")
        self.assertEqual(self.saved_row("Vòng đời")["status"], "completed")
        self.select(event.event_id)
        self.assertTrue(self.view._btn_status.instate(["disabled"]))
        self.assertTrue(self.view._btn_edit.instate(["disabled"]))
        self.view._btn_status.invoke()
        self.assertFalse(self.view._btn_view.instate(["disabled"]))
        self.assertEqual(self.confirm.call_count, 2)
        self.assertEqual(
            self.view._tree.set(str(event.event_id), "status"), "Đã hoàn thành"
        )

    def test_cancel_and_reject_stale_status_transition(self) -> None:
        cancelled = self.seed("Hủy")
        stale = self.seed("Thay đổi bên ngoài")
        self.open_fixture_list()
        self.change_status(cancelled.event_id, "Đã hủy")
        self.assertEqual(self.saved_row("Hủy")["status"], "cancelled")

        self.select(stale.event_id)
        dialog = self.open_dialog(self.view._btn_status, EventStatusDialog)
        choose(dialog._combo, "Đã lên lịch")
        # Giao dịch khác hủy sự kiện sau khi hộp thoại đã mở.
        self.service.set_status(stale.event_id, "cancelled")
        dialog._btn_confirm.invoke()
        self.wait_for(
            lambda: dialog._btn_confirm.instate(["!disabled"]),
            "hiện lỗi chuyển trạng thái theo dữ liệu cũ",
        )
        self.assertIn(
            "Không thể chuyển từ cancelled sang scheduled",
            dialog._error_label.cget("text"),
        )
        self.assertEqual(
            self.saved_row("Thay đổi bên ngoài")["status"], "cancelled"
        )
        dialog._btn_cancel.invoke()

    def test_delete_confirmation_and_referenced_event(self) -> None:
        free = self.seed("Có thể xóa")
        linked = self.seed("Có đăng ký")
        email = self.prefix + "@example.invalid"
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "INSERT INTO attendees (full_name, email) VALUES (%s, %s)",
                    (self.prefix + "Người tham dự", email),
                )
                cursor.execute(
                    "INSERT INTO registrations (event_id, attendee_id) "
                    "VALUES (%s, %s)", (linked.event_id, cursor.lastrowid),
                )
        self.open_fixture_list()
        self.confirm.side_effect = [False, True, True]
        self.select(free.event_id)
        self.view._btn_delete.invoke()
        title, message = self.confirm.call_args.args
        self.assertEqual(title, "Xác nhận xóa sự kiện")
        self.assertIn(free.title, message)
        self.assertIsNotNone(self.saved_row("Có thể xóa"))

        self.view._btn_delete.invoke()
        self.wait_for_list()
        self.assertIsNone(self.saved_row("Có thể xóa"))
        self.assertEqual(self.titles(), [linked.title])
        self.info.assert_called_once()

        self.select(linked.event_id)
        self.view._btn_delete.invoke()
        self.wait_for_list()
        self.assertEqual(self.warning.call_args.args[0], "Không thể xóa")
        self.assertIn("đăng ký", self.warning.call_args.args[1])
        self.assertEqual(
            self.saved_row("Có đăng ký")["event_id"], linked.event_id
        )
        self.assertEqual(self.titles(), [linked.title])
