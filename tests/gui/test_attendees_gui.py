"""Kiểm thử luồng Attendees bằng widget Tkinter và worker thật."""

from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import datetime
from threading import Event, get_ident
import tkinter as tk
from tkinter import ttk
from typing import TypeVar
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from event_manager.attendee import Attendee, AttendeeInput
from event_manager.attendee_service import AttendeeService
from event_manager.database import DatabaseOperationError, DatabaseUnavailableError
from event_manager.event import EventInput
from event_manager.event_service import EventService
from event_manager.ui.main_window import MainWindow
from event_manager.ui.views.attendee_dialog import (
    AttendeeDetailDialog,
    AttendeeDialog,
)
from event_manager.ui.views.attendee_view import AttendeeView
from event_manager.venue import VenueInput
from event_manager.venue_service import VenueService
from mysql_support import TestDatabaseClient
from tk_support import TkGuiCase, enter_text


Dialog = TypeVar("Dialog", bound=tk.Toplevel)
INTERNAL_ERROR = "SELECT * FROM attendees; host=test.invalid; token=example"


def children_of(widget: tk.Misc) -> Iterator[tk.Misc]:
    for child in widget.winfo_children():
        yield child
        yield from children_of(child)


class AttendeeGuiCase(TkGuiCase):
    def build_window(self, service: AttendeeService) -> None:
        self.window = MainWindow(self.root, attendee_service=service)
        self.window.pack(fill=tk.BOTH, expand=True)
        self.get_view()

    def get_view(self) -> None:
        (self.view,) = self.window._content_panel.winfo_children()
        self.assertIsInstance(self.view, AttendeeView)

    def wait_for_list(self) -> None:
        self.wait_for(
            lambda: self.view._btn_add.instate(["!disabled"]),
            "danh sách người tham dự sẵn sàng",
        )

    def open_dialog(
        self, button: ttk.Button, dialog_type: type[Dialog],
    ) -> Dialog:
        self.assertTrue(button.instate(["!disabled"]))
        button.invoke()
        (dialog,) = [
            child for child in self.view.winfo_children()
            if isinstance(child, dialog_type)
        ]
        return dialog

    def fill(self, dialog: AttendeeDialog, data: AttendeeInput) -> None:
        enter_text(dialog._name_entry, data.full_name)
        enter_text(dialog._email_entry, data.email)
        enter_text(dialog._phone_entry, data.phone or "")
        enter_text(dialog._org_entry, data.organization or "")
        dialog._notes_text.delete("1.0", tk.END)
        dialog._notes_text.insert("1.0", data.notes or "")

    def emails(self) -> list[str]:
        tree = self.view._tree
        return [tree.set(row, "email") for row in tree.get_children()]

    def search(self, text: str) -> None:
        enter_text(self.view._search_entry, text)
        self.view._btn_search.invoke()
        self.wait_for_list()

    def select(self, attendee_id: int) -> None:
        self.view._tree.selection_set(str(attendee_id))
        self.wait_for(
            lambda: self.view._btn_view.instate(["!disabled"]),
            "nút xem chi tiết sẵn sàng",
        )

    def wait_for_save(self, dialog: AttendeeDialog) -> None:
        self.wait_for(
            lambda: not dialog.winfo_exists(), "đóng form sau khi lưu"
        )
        self.wait_for_list()

    def wait_for_form_error(self, dialog: AttendeeDialog, text: str) -> None:
        self.wait_for(
            lambda: not dialog.winfo_exists()
            or dialog._btn_save.instate(["!disabled"]),
            "form nhận kết quả lưu lỗi",
        )
        self.assertTrue(dialog.winfo_exists())
        self.assertIn(text, dialog._error_label.cget("text"))


class AttendeeWidgetTests(AttendeeGuiCase):
    def setUp(self) -> None:
        super().setUp()
        self.service = Mock(spec=AttendeeService)
        self.service.list_attendees.return_value = []
        self.data = AttendeeInput(
            "Nguyễn An", "an@example.invalid", "012345",
            "Khoa CNTT", "Ghi chú",
        )
        now = datetime(2030, 1, 1)
        self.saved = Attendee(
            7, self.data.full_name, self.data.email, self.data.phone,
            self.data.organization, self.data.notes, now, now,
        )

    def test_save_button_shows_validation_without_submitting(self) -> None:
        self.build_window(self.service)
        self.wait_for_list()
        self.assertIn("0 người tham dự", self.view._count_label.cget("text"))
        self.assertEqual(self.emails(), [])
        dialog = self.open_dialog(self.view._btn_add, AttendeeDialog)
        self.assertEqual(dialog.title(), "Thêm người tham dự mới")
        for field, value, error in (
            ("full_name", "", "nhập họ và tên"),
            ("email", "", "nhập địa chỉ email"),
            ("email", "an@@example.invalid", "dạng tên@miền"),
            ("full_name", "x" * 151, "tối đa 150"),
            ("email", "x" * 253 + "@abc", "tối đa 254"),
            ("phone", "1" * 21, "tối đa 20"),
            ("organization", "x" * 151, "tối đa 150"),
            ("notes", "x" * 501, "tối đa 500"),
        ):
            with self.subTest(field=field, error=error):
                self.fill(dialog, replace(self.data, **{field: value}))
                dialog._btn_save.invoke()
                self.assertIn(error, dialog._error_label.cget("text"))
                self.assertTrue(dialog._btn_save.instate(["!disabled"]))
        self.service.create_attendee.assert_not_called()
        dialog._btn_cancel.invoke()
        self.assertFalse(dialog.winfo_exists())

    def assert_safe_error(self, message: str) -> None:
        for marker in INTERNAL_ERROR.split("; "):
            self.assertNotIn(marker, message)

    def test_batch_render_preserves_order_and_stops_when_leaving_page(self) -> None:
        self.build_window(self.service)
        self.wait_for_list()
        rows = [replace(self.saved, attendee_id=i) for i in (6, 8, 3, 9, 4)]
        self.service.list_attendees.return_value = rows
        view = self.view

        def complete(_widget, task, on_success, _on_error):
            on_success(task())

        with (
            patch("event_manager.ui.views.attendee_view.ROWS_PER_BATCH", 2, create=True),
            patch("event_manager.ui.views.attendee_view.run_async", complete),
        ):
            view._btn_refresh.invoke()
            self.assertEqual(view._tree.get_children(), ("6", "8"))
            view._tree.selection_set("6")
            view._tree.event_generate("<<TreeviewSelect>>")
            self.assertTrue(view._btn_view.instate(["disabled"]))
            self.assertTrue(view._btn_delete.instate(["disabled"]))
            self.wait_for_list()
            self.assertEqual(view._tree.get_children(), ("6", "8", "3", "9", "4"))
            self.assertIn("5 người tham dự", view._count_var.get())

            view._btn_refresh.invoke()
            job = view._render_job
            self.assertIsNotNone(job)
            self.window._navigation_buttons["overview"].invoke()
            self.root.update()
            self.assertFalse(view.winfo_exists())
            self.assertNotIn(job, self.root.tk.splitlist(self.root.tk.call("after", "info")))

    def test_list_errors_are_safe_and_refresh_recovers(self) -> None:
        results = iter((
            DatabaseUnavailableError("Không thể kết nối MySQL Server."),
            DatabaseOperationError(INTERNAL_ERROR),
            RuntimeError(INTERNAL_ERROR),
            [self.saved],
        ))
        worker_threads = []
        callback_threads = []
        self.error.side_effect = lambda *a, **k: callback_threads.append(
            get_ident()
        )

        def load(search: str) -> list[Attendee]:
            worker_threads.append(get_ident())
            result = next(results)
            if isinstance(result, Exception):
                raise result
            return result

        self.service.list_attendees.side_effect = load
        self.build_window(self.service)
        self.wait_for_list()
        title, message = self.error.call_args.args
        self.assertEqual(title, "Lỗi cơ sở dữ liệu")
        self.assertIn("Không thể kết nối MySQL Server", message)
        self.assertEqual(self.emails(), [])

        self.view._btn_refresh.invoke()
        self.wait_for_list()
        title, message = self.error.call_args.args
        self.assertEqual(title, "Lỗi cơ sở dữ liệu")
        self.assert_safe_error(message)

        self.view._btn_refresh.invoke()
        self.wait_for_list()
        title, message = self.error.call_args.args
        self.assertEqual(title, "Lỗi hệ thống")
        self.assertIn("Không thể tải danh sách người tham dự", message)
        self.assert_safe_error(message)

        self.view._btn_refresh.invoke()
        self.wait_for_list()
        self.assertEqual(self.emails(), [self.saved.email])
        self.assertEqual(callback_threads, [get_ident()] * 3)
        self.assertEqual(len(worker_threads), 4)
        self.assertNotIn(get_ident(), worker_threads)

    def test_inflight_save_blocks_enter_and_close_then_retries(self) -> None:
        entered = Event()
        release = Event()
        self.addCleanup(release.set)
        self.service.list_attendees.return_value = [self.saved]
        changed = replace(self.data, email="an-new@example.invalid")

        def update(attendee_id: int, data: AttendeeInput) -> Attendee:
            if self.service.update_attendee.call_count == 1:
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("Test chưa giải phóng worker lưu.")
                raise RuntimeError(INTERNAL_ERROR)
            updated = replace(self.saved, email=data.email)
            self.service.list_attendees.return_value = [updated]
            return updated

        self.service.update_attendee.side_effect = update
        self.root.attributes("-alpha", 0.0)
        self.root.deiconify()
        self.build_window(self.service)
        self.wait_for_list()
        self.select(self.saved.attendee_id)
        dialog = self.open_dialog(self.view._btn_edit, AttendeeDialog)
        self.fill(dialog, changed)
        entry = dialog._email_entry
        entry.focus_force()
        self.wait_for(lambda: self.root.focus_get() == entry, "focus ô email")
        keys = []
        dialog.bind("<Return>", lambda _: keys.append("Return"))
        dialog._btn_save.invoke()
        self.wait_for(entered.is_set, "worker đang lưu")
        self.assertTrue(dialog._btn_save.instate(["disabled"]))
        dialog._btn_save.invoke()
        entry.event_generate("<Return>")
        self.assertEqual(keys, ["Return"])
        entry.event_generate("<Escape>")
        self.assertTrue(dialog.winfo_exists(), "Escape đã đóng form đang lưu")
        close_command = dialog.protocol("WM_DELETE_WINDOW")
        self.assertTrue(close_command, "Thiếu handler nút đóng cửa sổ")
        dialog.tk.call(close_command)
        self.assertTrue(dialog.winfo_exists(), "Nút đóng đã hủy form đang lưu")
        release.set()
        self.wait_for_form_error(dialog, "Không thể lưu người tham dự")
        self.assert_safe_error(dialog._error_label.cget("text"))
        self.assertEqual(self.service.update_attendee.call_count, 1)
        self.assertEqual(dialog._email_entry.get(), changed.email)
        self.assertEqual(dialog._name_entry.get(), changed.full_name)
        self.assertEqual(dialog._phone_entry.get(), changed.phone)
        self.assertEqual(dialog._org_entry.get(), changed.organization)
        self.assertEqual(
            dialog._notes_text.get("1.0", "end-1c"), changed.notes
        )
        self.assertEqual(self.emails(), [self.saved.email])

        dialog._btn_save.invoke()
        self.wait_for_save(dialog)
        self.assertEqual(self.service.update_attendee.call_count, 2)
        self.service.update_attendee.assert_called_with(7, changed)
        self.assertEqual(self.emails(), [changed.email])

    def test_navigation_cancels_callbacks_of_destroyed_view(self) -> None:
        entered = Event()
        release = Event()
        self.addCleanup(release.set)

        def load(search: str) -> list[Attendee]:
            entered.set()
            if not release.wait(5):
                raise TimeoutError("Test chưa giải phóng worker tải.")
            return []

        self.service.list_attendees.side_effect = load
        timers = self.root.tk.splitlist(self.root.tk.call("after", "info"))
        existing = set(timers)
        self.build_window(self.service)
        self.wait_for(entered.is_set, "worker bắt đầu tải")
        timers = self.root.tk.splitlist(self.root.tk.call("after", "info"))
        scheduled = set(timers) - existing
        self.assertTrue(scheduled)
        previous = self.view
        self.window._navigation_buttons["overview"].invoke()
        self.assertFalse(previous.winfo_exists())
        timers = self.root.tk.splitlist(self.root.tk.call("after", "info"))
        self.assertFalse(scheduled & set(timers), "Callback của view vẫn chờ")

        self.service.list_attendees.side_effect = None
        self.service.list_attendees.return_value = [self.saved]
        self.window._navigation_buttons["attendees"].invoke()
        self.get_view()
        release.set()
        self.wait_for_list()
        self.assertEqual(self.emails(), [self.saved.email])
        self.error.assert_not_called()

    def test_delete_blocks_reselection_and_recovers_after_error(self) -> None:
        entered = Event()
        release = Event()
        self.addCleanup(release.set)
        self.service.list_attendees.return_value = [self.saved]

        def delete(attendee_id: int) -> None:
            if self.service.delete_attendee.call_count == 1:
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("Test chưa giải phóng worker xóa.")
                raise RuntimeError(INTERNAL_ERROR)
            self.service.list_attendees.return_value = []

        self.service.delete_attendee.side_effect = delete
        self.build_window(self.service)
        self.wait_for_list()
        self.select(self.saved.attendee_id)
        self.view._btn_delete.invoke()
        self.wait_for(entered.is_set, "worker đang xóa")
        tree = self.view._tree
        tree.selection_remove(str(self.saved.attendee_id))
        self.root.update()
        tree.selection_set(str(self.saved.attendee_id))
        self.root.update()
        self.assertTrue(self.view._btn_delete.instate(["disabled"]))
        self.view._btn_delete.invoke()
        self.confirm.assert_called_once()
        release.set()
        self.wait_for_list()
        self.service.delete_attendee.assert_called_once_with(7)
        self.error.assert_called_once()
        title, message = self.error.call_args.args
        self.assertEqual(title, "Lỗi hệ thống")
        self.assertIn("Không thể xóa người tham dự", message)
        self.assert_safe_error(message)
        self.assertEqual(self.emails(), [self.saved.email])

        self.select(self.saved.attendee_id)
        self.view._btn_delete.invoke()
        self.wait_for_list()
        self.assertEqual(self.service.delete_attendee.call_count, 2)
        self.assertEqual(self.emails(), [])


class AttendeeMySQLGuiTests(AttendeeGuiCase):
    database: TestDatabaseClient | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if cls.database is None:
            raise unittest.SkipTest("Dùng python run_all_tests.py.")
        super().setUpClass()

    def setUp(self) -> None:
        super().setUp()
        self.prefix = f"attendee_gui_{uuid4().hex}_"
        print(f"Fixture GUI Attendees: {self.prefix}", flush=True)
        self.service = AttendeeService(self.database)
        self.addCleanup(self.cleanup_data)

    def data(self, suffix: str) -> AttendeeInput:
        return AttendeeInput(
            self.prefix + suffix, self.prefix + suffix + "@example.invalid",
        )

    def cleanup_data(self) -> None:
        prefix = (len(self.prefix), self.prefix)
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                for table in ("registrations", "email_logs"):
                    cursor.execute(
                        f"DELETE child FROM {table} child "
                        "JOIN attendees a "
                        "ON a.attendee_id = child.attendee_id "
                        "JOIN events e ON e.event_id = child.event_id "
                        "WHERE LEFT(a.email, %s) = %s "
                        "AND LEFT(e.title, %s) = %s", prefix + prefix,
                    )
                for table, column in (
                    ("attendees", "email"), ("events", "title"),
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

    def saved_rows(self) -> dict[str, dict]:
        with self.database.connection() as connection:
            with closing(connection.cursor(dictionary=True)) as cursor:
                cursor.execute(
                    "SELECT attendee_id, full_name, email, phone, "
                    "organization, notes FROM attendees "
                    "WHERE LEFT(email, %s) = %s",
                    (len(self.prefix), self.prefix),
                )
                return {row["email"]: row for row in cursor.fetchall()}

    def open_fixture_list(self) -> None:
        self.build_window(self.service)
        self.wait_for_list()
        self.search(self.prefix)

    def test_create_detail_edit_and_reopen_reads_committed_row(self) -> None:
        self.open_fixture_list()
        self.assertEqual(self.emails(), [])
        original = replace(
            self.data("New"), phone="0900123456",
            organization="Khoa CNTT", notes="Ghi chú GUI",
        )
        dialog = self.open_dialog(self.view._btn_add, AttendeeDialog)
        self.fill(dialog, original)
        dialog._btn_save.invoke()
        self.wait_for_save(dialog)
        self.assertEqual(self.emails(), [original.email])
        (row,) = self.saved_rows().values()
        attendee_id = row.pop("attendee_id")
        self.assertEqual(row, {
            "full_name": original.full_name, "email": original.email,
            "phone": original.phone, "organization": original.organization,
            "notes": original.notes,
        })
        self.select(attendee_id)
        detail = self.open_dialog(self.view._btn_view, AttendeeDetailDialog)
        widgets = list(children_of(detail))
        labels = [
            widget.cget("text") for widget in widgets
            if isinstance(widget, ttk.Label)
        ]
        for value in (original.full_name, original.email, original.phone,
                      original.organization, original.notes):
            self.assertIn(value, labels)
        (edit_button,) = [
            widget for widget in widgets
            if isinstance(widget, ttk.Button)
            and widget.cget("text") == "Chỉnh sửa"
        ]
        edit = self.open_dialog(edit_button, AttendeeDialog)
        updated = replace(self.data("Updated"), phone=original.phone,
                          notes="Ghi chú đã sửa")
        self.fill(edit, updated)
        edit._btn_save.invoke()
        self.wait_for_save(edit)
        self.window._navigation_buttons["overview"].invoke()
        self.window._navigation_buttons["attendees"].invoke()
        self.get_view()
        self.wait_for_list()
        self.search(self.prefix)
        self.assertEqual(self.emails(), [updated.email])
        row = self.saved_rows()[updated.email]
        self.assertEqual(row["attendee_id"], attendee_id)
        self.assertEqual(row["full_name"], updated.full_name)
        self.assertEqual(row["notes"], updated.notes)
        self.assertIsNone(row["organization"])

    def test_search_all_fields_and_refresh_reset(self) -> None:
        fields = replace(
            self.data("email"), full_name=self.prefix + "Tên riêng",
            phone=f"+84 {int(self.prefix[-9:-1], 16):010d}",
            organization=self.prefix + "Tổ chức",
            notes=self.prefix + "Ghi chú",
        )
        self.service.create_attendee(fields)
        other = self.service.create_attendee(self.data("other"))
        self.open_fixture_list()
        self.assertCountEqual(self.emails(), [fields.email, other.email])
        for search in (fields.full_name, fields.email, fields.phone,
                       fields.organization, fields.notes):
            with self.subTest(field=search):
                self.search(search)
                self.assertEqual(self.emails(), [fields.email])
        self.search(self.prefix + "no-match")
        self.assertEqual(self.emails(), [])
        self.view._btn_refresh.invoke()
        self.wait_for_list()
        self.assertEqual(self.view._search_entry.get(), "")
        self.assertTrue({fields.email, other.email}.issubset(self.emails()))

    def test_duplicate_create_and_update_preserve_form_and_rows(self) -> None:
        existing = self.service.create_attendee(self.data("MixedCase"))
        other = self.service.create_attendee(self.data("Other"))
        original = self.saved_rows()
        self.open_fixture_list()
        dialog = self.open_dialog(self.view._btn_add, AttendeeDialog)
        for email in (existing.email, existing.email.upper()):
            with self.subTest(email=email):
                self.fill(dialog, replace(self.data("New"), email=email))
                dialog._btn_save.invoke()
                self.wait_for_form_error(dialog, "Email này đã được sử dụng")
                self.assertEqual(dialog._email_entry.get(), email)
                self.assertEqual(self.saved_rows(), original)
        dialog._btn_cancel.invoke()
        self.select(other.attendee_id)
        edit = self.open_dialog(self.view._btn_edit, AttendeeDialog)
        changed = replace(self.data("Edited"), email=existing.email)
        self.fill(edit, changed)
        edit._btn_save.invoke()
        self.wait_for_form_error(edit, "Email này đã được sử dụng")
        self.assertEqual(edit._name_entry.get(), changed.full_name)
        self.assertEqual(edit._email_entry.get(), changed.email)
        self.assertEqual(self.saved_rows(), original)
        self.assertCountEqual(self.emails(), [existing.email, other.email])

    def test_delete_confirm_and_reject_both_reference_types(self) -> None:
        free = self.service.create_attendee(self.data("Free"))
        registered = self.service.create_attendee(self.data("Registered"))
        emailed = self.service.create_attendee(self.data("Emailed"))
        venue = VenueService(self.database).create_venue(
            VenueInput(self.prefix + "Hội trường", "GUI test", 20)
        )
        event = EventService(self.database).create_event(EventInput(
            venue.venue_id, self.prefix + "Sự kiện",
            datetime(2030, 1, 1, 9), datetime(2030, 1, 1, 10),
        ))
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "INSERT INTO registrations (event_id, attendee_id) "
                    "VALUES (%s, %s)",
                    (event.event_id, registered.attendee_id),
                )
                cursor.execute(
                    "INSERT INTO email_logs "
                    "(event_id, attendee_id, email_type, recipient_email, "
                    "subject) VALUES (%s, %s, %s, %s, %s)",
                    (event.event_id, emailed.attendee_id, "invitation",
                     emailed.email, self.prefix),
                )
        self.open_fixture_list()
        self.select(free.attendee_id)
        self.confirm.side_effect = [False, True, True, True]
        self.view._btn_delete.invoke()
        title, message = self.confirm.call_args.args
        self.assertEqual(title, "Xác nhận xóa người tham dự")
        self.assertIn(free.email, message)
        self.assertIn(free.email, self.saved_rows())
        self.info.assert_not_called()
        self.view._btn_delete.invoke()
        self.wait_for_list()
        self.info.assert_called_once()
        self.assertIn(free.full_name, self.info.call_args.args[1])
        self.assertNotIn(free.email, self.saved_rows())
        for index, attendee in enumerate((registered, emailed), start=1):
            self.select(attendee.attendee_id)
            self.view._btn_delete.invoke()
            self.wait_for_list()
            self.assertEqual(self.warning.call_count, index)
            title, message = self.warning.call_args.args
            self.assertEqual(title, "Không thể xóa")
            self.assertIn("đăng ký hoặc lịch sử email", message)
            self.assertIn(attendee.email, self.saved_rows())
        self.assertCountEqual(self.emails(), [registered.email, emailed.email])
