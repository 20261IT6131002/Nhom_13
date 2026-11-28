"""Luồng đăng ký và check-in qua Tkinter, worker và MySQL test."""

from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from threading import Event as ThreadEvent
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4
from weakref import ref

from event_manager.attendee import Attendee, AttendeeInput
from event_manager.attendee_service import AttendeeService
from event_manager.database import (
    DatabaseOperationError,
    DatabaseUnavailableError,
)
from event_manager.event import Event, EventInput
from event_manager.event_service import EventService
from event_manager.registration import Registration
from event_manager.registration_repository import RegistrationRepository
from event_manager.registration_service import RegistrationService
from event_manager.ui.main_window import MainWindow
from event_manager.ui.views.registration_dialog import RegistrationDialog
from event_manager.ui.views.registration_view import RegistrationView
from event_manager.venue import VenueInput
from event_manager.venue_service import VenueService
from mysql_support import TestDatabaseClient
from tk_support import TkGuiCase


START = datetime(2030, 3, 15, 9)
END = START + timedelta(hours=2)
BEFORE = START - timedelta(hours=1)
PRIVATE = "SELECT * FROM registrations; host=test.invalid; token=example"


def choose(combo: ttk.Combobox, index: int) -> None:
    combo.current(index)
    combo.event_generate("<<ComboboxSelected>>")


def choose_id(combo: ttk.Combobox, item_id: int) -> None:
    (index,) = [
        index for index, value in enumerate(combo["values"])
        if value.startswith(f"[{item_id}] ")
    ]
    choose(combo, index)


class RegistrationGuiCase(TkGuiCase):
    def open_view(self) -> None:
        self.window = MainWindow(
            self.root, registration_service=self.service,
            event_service=self.events, attendee_service=self.attendees,
        )
        self.window.pack(fill=tk.BOTH, expand=True)
        self.window._navigation_buttons["registrations"].invoke()
        self.get_view()

    def get_view(self) -> None:
        (self.view,) = self.window._content_panel.winfo_children()
        self.assertIsInstance(self.view, RegistrationView)

    def wait_for_list(self) -> None:
        self.wait_for(
            lambda: self.view._btn_add.instate(["!disabled"]),
            "danh sách đăng ký sẵn sàng",
        )

    def row_ids(self) -> list[int]:
        return [int(row) for row in self.view._tree.get_children()]

    def select(self, registration_id: int) -> None:
        self.view._tree.selection_set(str(registration_id))
        self.wait_for(
            lambda: self.view._btn_view.instate(["!disabled"]),
            "dòng đăng ký được chọn",
        )

    def open_dialog(self) -> RegistrationDialog:
        self.view._btn_add.invoke()
        (dialog,) = [
            child for child in self.view.winfo_children()
            if isinstance(child, RegistrationDialog)
        ]
        return dialog

    def wait_for_form_error(
        self, dialog: RegistrationDialog, text: str,
    ) -> None:
        self.wait_for(
            lambda: not dialog.winfo_exists()
            or dialog._btn_save.instate(["!disabled"]),
            "form nhận lỗi lưu",
        )
        self.assertTrue(dialog.winfo_exists())
        self.assertIn(text, dialog._error_label.cget("text"))

    def wait_for_saved(self, dialog: RegistrationDialog) -> None:
        self.wait_for(
            lambda: not dialog.winfo_exists(), "form đóng sau khi lưu"
        )
        self.wait_for_list()

    def assert_safe_error(self, message: str) -> None:
        for marker in PRIVATE.split("; "):
            self.assertNotIn(marker, message)


class RegistrationWidgetTests(RegistrationGuiCase):
    def setUp(self) -> None:
        super().setUp()
        self.service = Mock(spec=RegistrationService)
        self.events = Mock(spec=EventService)
        self.attendees = Mock(spec=AttendeeService)
        self.event = Event(
            3, 5, "Hội thảo", None, START, END, 2,
            Decimal("0"), "scheduled", BEFORE, BEFORE,
        )
        self.person = Attendee(
            7, "Nguyễn An", "an@example.invalid", None, None, None,
            BEFORE, BEFORE,
        )
        self.saved = Registration(
            9, 3, 7, "registered", BEFORE, None, "Ghi chú", BEFORE,
        )
        self.service.list_registrations.return_value = []
        self.service.get_availability.return_value = (2, 2)
        self.events.list_events.return_value = [self.event]
        self.attendees.list_attendees.return_value = [self.person]

    def test_render_yields_and_cancels_old_rows_on_filter_or_close(self) -> None:
        self.open_view()
        self.wait_for_list()
        rows = [replace(self.saved, registration_id=identity) for identity in range(101, 110)]
        self.service.list_registrations.side_effect = [rows, [self.saved], rows]
        source = "event_manager.ui.views.registration_view"

        def complete(_widget, task, on_success, _on_error):
            on_success(task())

        with (
            patch(source + ".ROWS_PER_BATCH", 2, create=True),
            patch(source + ".run_async", side_effect=complete),
        ):
            self.view._btn_refresh.invoke()
            self.assertEqual(self.row_ids(), [101, 102])
            self.assertTrue(self.view._btn_add.instate(["disabled"]))
            old_job = self.view._render_job
            choose(self.view._status_combo, 1)
            self.root.update()
            self.assertEqual(self.row_ids(), [self.saved.registration_id])
            self.assertIn("1 đăng ký", self.view._count_var.get())
            self.assertIsNone(self.view._render_job)
            self.assertNotIn(old_job, self.root.tk.splitlist(self.root.tk.call("after", "info")))

            self.view._btn_refresh.invoke()
            job_at_close = self.view._render_job
            self.assertIsNotNone(job_at_close)
            self.window._navigation_buttons["overview"].invoke()
            self.root.update()
            self.assertFalse(self.view.winfo_exists())
            self.assertNotIn(job_at_close, self.root.tk.splitlist(self.root.tk.call("after", "info")))

    def test_closing_dialog_releases_tk_variables_before_availability_finishes(self) -> None:
        entered, release, finished = ThreadEvent(), ThreadEvent(), ThreadEvent()
        self.addCleanup(release.set)

        def availability(_event_id):
            entered.set()
            try:
                if not release.wait(5):
                    raise TimeoutError("Worker chưa được giải phóng.")
                return 10, 3
            finally:
                finished.set()

        self.service.get_availability.side_effect = availability
        self.open_view()
        self.wait_for_list()
        dialog = self.open_dialog()
        self.wait_for(entered.is_set, "truy vấn sức chứa bắt đầu")
        refs = tuple(ref(getattr(dialog, name)) for name in (
            "_event_var", "_attendee_var", "_event_info_var", "_error_var",
        ))
        dialog._btn_cancel.invoke()
        self.assertFalse(dialog.winfo_exists())
        self.assertFalse(finished.is_set())
        self.assertTrue(all(variable() is None for variable in refs))
        release.set()
        self.wait_for(finished.is_set, "truy vấn sức chứa kết thúc")

    def test_empty_list_and_required_selections_via_save_button(self) -> None:
        self.open_view()
        self.wait_for_list()
        self.assertEqual(self.row_ids(), [])
        self.assertIn("0 đăng ký", self.view._count_label.cget("text"))
        dialog = self.open_dialog()
        for combo, label in (
            (dialog._event_combo, "chọn sự kiện"),
            (dialog._attendee_combo, "chọn người tham dự"),
        ):
            with self.subTest(field=label):
                original = combo.get()
                combo.set("")
                dialog._btn_save.invoke()
                self.assertIn(label, dialog._error_label.cget("text"))
                self.assertTrue(dialog.winfo_exists())
                combo.set(original)
        self.service.register.assert_not_called()

    def test_list_errors_hide_driver_details_and_allow_refresh(self) -> None:
        self.service.list_registrations.side_effect = [
            DatabaseUnavailableError(PRIVATE),
            RuntimeError(PRIVATE),
            [self.saved],
        ]
        self.open_view()
        self.wait_for_list()
        for title in ("Lỗi cơ sở dữ liệu", "Lỗi hệ thống"):
            self.assertIn("Lỗi kết nối", self.view._count_label.cget("text"))
            self.assertEqual(self.error.call_args.args[0], title)
            self.assert_safe_error(self.error.call_args.args[1])
            self.view._btn_refresh.invoke()
            self.wait_for_list()
        self.assertEqual(self.error.call_count, 2)
        self.assertEqual(self.row_ids(), [self.saved.registration_id])

    def test_partial_errors_preserve_rows_and_retry_independently(self) -> None:
        self.service.list_registrations.return_value = [self.saved]
        self.service.count_checked_in.return_value = 0
        self.open_view()
        self.wait_for_list()
        sources = (
            (self.service.count_checked_in, "số check-in"),
            (self.events.list_events, "tên sự kiện"),
            (self.attendees.list_attendees, "tên người tham dự"),
        )
        for fail_indices in ((0,), (1,), (2,), (0, 1, 2), (1,), ()):
            with self.subTest(failures=fail_indices):
                for index, (query, _) in enumerate(sources):
                    query.side_effect = (
                        DatabaseOperationError(PRIVATE)
                        if index in fail_indices else None
                    )
                if self.view._event_combo.get().startswith("[3]"):
                    self.view._btn_search.invoke()
                else:
                    choose_id(self.view._event_combo, 3)
                self.wait_for_list()
                self.assertEqual(self.row_ids(), [self.saved.registration_id])
                summary = self.view._count_label.cget("text")
                self.assert_safe_error(summary)
                for index, (_, label) in enumerate(sources):
                    self.assertEqual(label in summary, index in fail_indices)
                self.assertEqual("Đã check-in: 0 người" in summary,
                                 0 not in fail_indices)
                values = self.view._tree.item(str(self.saved.registration_id),
                                              "values")
                self.assertEqual(values[1], "Sự kiện #3" if 1 in fail_indices
                                 else self.event.title)
                self.assertEqual(values[2], "Người tham dự #7"
                                 if 2 in fail_indices else self.person.full_name)
        self.view._btn_refresh.invoke()
        self.wait_for_list()
        self.assertNotIn("Chưa tải được", self.view._count_label.cget("text"))
        self.error.assert_not_called()

    def test_outdated_partial_error_cannot_replace_new_selection(self) -> None:
        entered, release, finished = (ThreadEvent() for _ in range(3))
        self.addCleanup(release.set)
        self.service.list_registrations.return_value = [self.saved]
        self.open_view()
        self.wait_for_list()

        def slow_count(event_id: int) -> int:
            self.assertEqual(event_id, self.event.event_id)
            entered.set()
            try:
                if not release.wait(timeout=5):
                    raise TimeoutError("Chưa mở khóa truy vấn check-in.")
                raise DatabaseOperationError(PRIVATE)
            finally:
                finished.set()

        self.service.count_checked_in.side_effect = slow_count
        choose_id(self.view._event_combo, self.event.event_id)
        self.wait_for(entered.is_set, "truy vấn check-in cũ bắt đầu")
        self.service.list_registrations.return_value = []
        self.view._btn_refresh.invoke()
        self.wait_for_list()
        self.assertEqual(self.row_ids(), [])
        release.set()
        self.wait_for(finished.is_set, "truy vấn cũ kết thúc")
        self.wait_for(lambda: not self.root.tk.call("after", "info"),
                      "callback cũ đã được xử lý")
        self.assertEqual(self.row_ids(), [])
        self.assertNotIn("số check-in", self.view._count_label.cget("text"))
        self.error.assert_not_called()

    def test_save_blocks_repeat_and_close_then_allows_retry(self) -> None:
        entered = ThreadEvent()
        release = ThreadEvent()
        self.addCleanup(release.set)

        def register(*_args) -> Registration:
            if self.service.register.call_count == 1:
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("Worker lưu chưa được giải phóng.")
                raise DatabaseOperationError(f"Deadlock 1213; {PRIVATE}")
            self.service.list_registrations.return_value = [self.saved]
            return self.saved

        self.service.register.side_effect = register
        self.root.attributes("-alpha", 0.0)
        self.root.deiconify()
        self.open_view()
        self.wait_for_list()
        dialog = self.open_dialog()
        dialog._notes_text.insert("1.0", self.saved.notes)
        entry = dialog._event_combo
        entry.focus_force()
        self.wait_for(lambda: self.root.focus_get() == entry, "focus sự kiện")
        keys = []
        entry.bind("<Return>", lambda _: keys.append("Enter"), add="+")
        dialog._btn_save.invoke()
        self.wait_for(entered.is_set, "worker bắt đầu đăng ký")
        self.assertTrue(dialog._btn_save.instate(["disabled"]))
        dialog._btn_save.invoke()
        entry.event_generate("<Return>")
        self.assertEqual(keys, ["Enter"])
        entry.event_generate("<Escape>")
        self.assertTrue(dialog.winfo_exists(), "Escape đóng form đang lưu")
        close_command = dialog.protocol("WM_DELETE_WINDOW")
        self.assertTrue(close_command)
        dialog.tk.call(close_command)
        self.assertTrue(dialog.winfo_exists())
        release.set()

        self.wait_for_form_error(dialog, "Lỗi cơ sở dữ liệu")
        self.assert_safe_error(dialog._error_label.cget("text"))
        self.assertEqual(self.service.register.call_count, 1)
        self.assertEqual(
            dialog._notes_text.get("1.0", "end-1c"), self.saved.notes
        )
        self.assertEqual(dialog._event_combo.current(), 0)
        self.assertEqual(dialog._attendee_combo.current(), 0)
        dialog._btn_save.invoke()
        self.wait_for_saved(dialog)
        self.assertEqual(self.service.register.call_count, 2)
        self.assertEqual(self.row_ids(), [self.saved.registration_id])

    def test_check_in_blocks_repeat_and_navigation_cancels_poll(self) -> None:
        entered = ThreadEvent()
        release = ThreadEvent()
        self.addCleanup(release.set)
        self.service.list_registrations.return_value = [self.saved]

        def check_in(*_args) -> Registration:
            entered.set()
            if not release.wait(5):
                raise TimeoutError("Worker check-in chưa được giải phóng.")
            updated = Registration(
                9, 3, 7, "attended", BEFORE, START, "Ghi chú", START,
            )
            return updated

        self.service.check_in.side_effect = check_in
        self.open_view()
        self.wait_for_list()
        self.select(self.saved.registration_id)
        timers = set(self.root.tk.splitlist(
            self.root.tk.call("after", "info")
        ))
        self.view._btn_checkin.invoke()
        self.wait_for(entered.is_set, "worker bắt đầu check-in")
        tree = self.view._tree
        tree.selection_remove("9")
        self.root.update()
        tree.selection_set("9")
        self.root.update()
        self.assertTrue(self.view._btn_checkin.instate(["disabled"]))
        self.view._btn_checkin.invoke()
        self.confirm.assert_called_once()
        pending = set(self.root.tk.splitlist(
            self.root.tk.call("after", "info")
        ))
        scheduled = pending - timers
        self.assertTrue(scheduled)
        previous = self.view
        self.window._navigation_buttons["overview"].invoke()
        self.assertFalse(previous.winfo_exists())
        pending = set(self.root.tk.splitlist(
            self.root.tk.call("after", "info")
        ))
        self.assertFalse(scheduled & pending)
        release.set()
        self.window._navigation_buttons["registrations"].invoke()
        self.get_view()
        self.wait_for_list()
        self.assertEqual(self.row_ids(), [9])
        self.service.check_in.assert_called_once_with(3, 7)
        self.info.assert_not_called()

    def test_slow_availability_cannot_overwrite_new_selection(self) -> None:
        entered = ThreadEvent()
        release = ThreadEvent()
        self.addCleanup(release.set)
        second = replace(self.event, event_id=4, title="Sự kiện khác")
        self.events.list_events.return_value = [self.event, second]

        def availability(event_id: int) -> tuple[int, int]:
            if event_id == 3:
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("Worker đọc số chỗ chưa được mở khóa.")
                return 2, 1
            return 6, 4

        self.service.get_availability.side_effect = availability
        self.open_view()
        self.wait_for_list()
        dialog = self.open_dialog()
        self.wait_for(entered.is_set, "worker đọc số chỗ sự kiện đầu")
        choose_id(dialog._event_combo, second.event_id)
        self.wait_for(
            lambda: "Còn 4 chỗ" in dialog._event_info_label.cget("text"),
            "hiện số chỗ của sự kiện mới chọn",
        )
        release.set()
        self.wait_for(
            lambda: not self.root.tk.call("after", "info"),
            "hoàn tất các callback đọc số chỗ",
        )
        self.assertIn("Còn 4 chỗ", dialog._event_info_label.cget("text"))


class RegistrationMySQLGuiTests(RegistrationGuiCase):
    database: TestDatabaseClient | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if cls.database is None:
            raise unittest.SkipTest("Dùng python run_all_tests.py.")
        super().setUpClass()

    def setUp(self) -> None:
        super().setUp()
        self.prefix = f"registration_gui_{uuid4().hex}_"
        print(f"Fixture GUI Registrations: {self.prefix}", flush=True)
        self.now = BEFORE
        self.service = RegistrationService(
            self.database, clock=lambda: self.now
        )
        self.events = EventService(self.database)
        self.attendees = AttendeeService(self.database)
        self.venues = VenueService(self.database)
        self.addCleanup(self.cleanup_data)

    def cleanup_data(self) -> None:
        prefix = (len(self.prefix), self.prefix)
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "DELETE r FROM registrations r "
                    "JOIN events e ON e.event_id = r.event_id "
                    "JOIN attendees a ON a.attendee_id = r.attendee_id "
                    "WHERE LEFT(e.title, %s) = %s AND LEFT(a.email, %s) = %s",
                    prefix + prefix,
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

    def event(
        self, suffix: str, limit: int | None = None,
        capacity: int = 5, scheduled: bool = True,
    ) -> Event:
        venue = self.venues.create_venue(
            VenueInput(self.prefix + suffix, "GUI test", capacity)
        )
        return self.events.create_event(
            EventInput(
                venue.venue_id, self.prefix + suffix, START, END,
                capacity_limit=limit,
            ),
            "scheduled" if scheduled else "draft",
        )

    def attendee(self, suffix: str) -> Attendee:
        return self.attendees.create_attendee(
            AttendeeInput(
                self.prefix + suffix,
                self.prefix + uuid4().hex + "@example.invalid",
            )
        )

    def saved(self, event: Event, attendee: Attendee) -> dict | None:
        with self.database.connection() as connection:
            with closing(connection.cursor(dictionary=True)) as cursor:
                cursor.execute(
                    "SELECT registration_id, status, registered_at, "
                    "check_in_at, notes FROM registrations "
                    "WHERE event_id = %s AND attendee_id = %s",
                    (event.event_id, attendee.attendee_id),
                )
                return cursor.fetchone()

    def filter_event(self, event: Event) -> None:
        choose_id(self.view._event_combo, event.event_id)
        self.wait_for_list()

    def wait_for_seats(
        self, dialog: RegistrationDialog, remaining: int,
    ) -> None:
        expected = f"Còn {remaining} chỗ"
        self.wait_for(
            lambda: expected in dialog._event_info_label.cget("text"),
            f"form hiển thị còn {remaining} chỗ",
        )

    def test_filters_counts_and_reset_against_saved_rows(self) -> None:
        first, second = self.event("Một"), self.event("Hai")
        one, two = self.attendee("An"), self.attendee("Bình")
        checked = self.service.register(first.event_id, one.attendee_id)
        waiting = self.service.register(first.event_id, two.attendee_id)
        elsewhere = self.service.register(second.event_id, two.attendee_id)
        self.now = START
        self.service.check_in(first.event_id, one.attendee_id)
        self.open_view()
        self.wait_for_list()
        self.filter_event(first)
        self.assertCountEqual(self.row_ids(), [
            checked.registration_id, waiting.registration_id,
        ])
        self.assertIn("2 đăng ký", self.view._count_label.cget("text"))
        self.assertIn("Đã check-in: 1", self.view._count_label.cget("text"))
        choose_id(self.view._attendee_combo, two.attendee_id)
        self.wait_for_list()
        self.assertEqual(self.row_ids(), [waiting.registration_id])
        self.assertIn("Đã check-in: 1", self.view._count_label.cget("text"))
        choose(self.view._status_combo, 2)  # Đã tham dự
        self.wait_for_list()
        self.assertEqual(self.row_ids(), [])
        self.view._btn_refresh.invoke()
        self.wait_for_list()
        self.assertTrue({
            checked.registration_id, waiting.registration_id,
            elsewhere.registration_id,
        }.issubset(self.row_ids()))
        for combo in (self.view._event_combo, self.view._attendee_combo,
                      self.view._status_combo):
            self.assertEqual(combo.current(), 0)

    def test_availability_registration_duplicate_and_full_event(self) -> None:
        limited = self.event("Có giới hạn", limit=3, capacity=8)
        fallback = self.event("Theo địa điểm", capacity=2)
        occupied = [
            self.attendee(suffix) for suffix in ("Đã đến", "Vắng", "Đã hủy")
        ]
        with self.database.transaction() as connection:
            repository = RegistrationRepository(connection)
            for attendee, status in zip(
                occupied, ("attended", "absent", "cancelled"),
            ):
                row_id = repository.create(
                    limited.event_id, attendee.attendee_id, BEFORE, None,
                )
                repository.set_status(
                    row_id, status, START if status == "attended" else None,
                )
        one, two = self.attendee("Mới"), self.attendee("Hết chỗ")
        self.open_view()
        self.wait_for_list()
        self.filter_event(limited)
        dialog = self.open_dialog()
        choose_id(dialog._event_combo, fallback.event_id)
        self.wait_for_seats(dialog, 2)
        choose_id(dialog._event_combo, limited.event_id)
        self.wait_for_seats(dialog, 1)
        choose_id(dialog._attendee_combo, one.attendee_id)
        dialog._notes_text.insert("1.0", "Qua form")
        dialog._btn_save.invoke()
        self.wait_for_saved(dialog)
        row = self.saved(limited, one)
        self.assertEqual(row["notes"], "Qua form")
        self.assertEqual(row["status"], "registered")
        self.assertIn(row["registration_id"], self.row_ids())
        dialog = self.open_dialog()
        self.wait_for_seats(dialog, 0)
        choose_id(dialog._attendee_combo, one.attendee_id)
        dialog._btn_save.invoke()
        self.wait_for_form_error(dialog, "đã đăng ký")
        choose_id(dialog._attendee_combo, two.attendee_id)
        dialog._btn_save.invoke()
        self.wait_for_form_error(dialog, "hết chỗ")
        self.assertIsNone(self.saved(limited, two))

        choose_id(dialog._event_combo, fallback.event_id)
        self.wait_for_seats(dialog, 2)
        for attendee in occupied[:2]:
            self.service.register(fallback.event_id, attendee.attendee_id)
        dialog._btn_save.invoke()
        self.wait_for_form_error(dialog, "hết chỗ")
        self.wait_for_seats(dialog, 0)
        self.assertIsNone(self.saved(fallback, two))

    def test_registration_rejects_draft_and_started_event(self) -> None:
        draft = self.event("Nháp", scheduled=False)
        started = self.event("Đã bắt đầu")
        person = self.attendee("Người tham dự")
        self.now = START
        self.open_view()
        self.wait_for_list()
        dialog = self.open_dialog()
        choose_id(dialog._attendee_combo, person.attendee_id)
        for event, message in (
            (draft, "chỉ áp dụng cho sự kiện đã lên lịch"),
            (started, "trước giờ bắt đầu"),
        ):
            with self.subTest(event=event.title):
                choose_id(dialog._event_combo, event.event_id)
                dialog._btn_save.invoke()
                self.wait_for_form_error(dialog, message)
                self.assertIsNone(self.saved(event, person))

    def test_cancel_reactivate_and_reject_full_or_late_changes(self) -> None:
        event = self.event("Một chỗ", limit=1)
        person, other = self.attendee("Một"), self.attendee("Hai")
        original = self.service.register(
            event.event_id, person.attendee_id, "Gốc",
        )
        self.open_view()
        self.wait_for_list()
        self.filter_event(event)
        self.select(original.registration_id)
        self.confirm.return_value = False
        self.view._btn_cancel.invoke()
        title, message = self.confirm.call_args.args
        self.assertEqual(title, "Xác nhận hủy đăng ký")
        self.assertIn(person.full_name, message)
        self.assertEqual(self.saved(event, person)["status"], "registered")

        self.confirm.return_value = True
        self.view._btn_cancel.invoke()
        self.wait_for_list()
        self.assertEqual(self.saved(event, person)["status"], "cancelled")
        self.assertEqual(
            self.view._tree.set(str(original.registration_id), "status"),
            "Đã hủy",
        )
        self.select(original.registration_id)
        self.assertTrue(self.view._btn_checkin.instate(["disabled"]))
        approvals = self.confirm.call_count
        self.view._btn_checkin.invoke()
        self.assertEqual(self.confirm.call_count, approvals)
        blocker = self.service.register(event.event_id, other.attendee_id)
        self.view._btn_reactivate.invoke()
        self.wait_for_list()
        self.assertEqual(self.warning.call_args.args[0], "Hết chỗ")
        self.assertEqual(self.saved(event, person)["status"], "cancelled")

        self.select(blocker.registration_id)
        self.view._btn_cancel.invoke()
        self.wait_for_list()
        self.now += timedelta(minutes=1)
        self.select(original.registration_id)
        self.view._btn_reactivate.invoke()
        self.wait_for_list()
        saved = self.saved(event, person)
        self.assertEqual(saved["registration_id"], original.registration_id)
        self.assertEqual(saved["registered_at"], original.registered_at)
        self.assertEqual(saved["notes"], "Gốc")
        self.assertEqual(saved["status"], "registered")
        self.assertEqual(
            self.view._tree.set(str(original.registration_id), "status"),
            "Đã đăng ký",
        )

        self.now = START
        self.select(original.registration_id)
        self.view._btn_cancel.invoke()
        self.wait_for_list()
        self.assertIn("trước giờ bắt đầu", self.error.call_args.args[1])
        self.assertEqual(self.saved(event, person), saved)

    def test_check_in_time_boundaries_and_disabled_repeat(self) -> None:
        event = self.event("Check-in")
        person, other = self.attendee("Một"), self.attendee("Hai")
        first = self.service.register(event.event_id, person.attendee_id)
        second = self.service.register(event.event_id, other.attendee_id)
        self.open_view()
        self.wait_for_list()
        self.filter_event(event)
        self.now = START - timedelta(minutes=30, seconds=1)
        self.select(first.registration_id)
        self.view._btn_checkin.invoke()
        self.wait_for_list()
        self.assertIn("30 phút", self.error.call_args.args[1])
        self.assertIsNone(self.saved(event, person)["check_in_at"])
        self.assertIn("Đã check-in: 0", self.view._count_label.cget("text"))

        self.now += timedelta(seconds=1)
        self.select(first.registration_id)
        self.view._btn_checkin.invoke()
        self.wait_for_list()
        row = self.saved(event, person)
        self.assertEqual(row["status"], "attended")
        self.assertEqual(row["check_in_at"], self.now)
        self.assertEqual(
            self.view._tree.set(str(first.registration_id), "check_in_at"),
            self.now.strftime("%Y-%m-%d %H:%M"),
        )
        self.assertIn("Đã check-in: 1", self.view._count_label.cget("text"))
        self.select(first.registration_id)
        self.assertTrue(self.view._btn_checkin.instate(["disabled"]))
        approvals = self.confirm.call_count
        self.view._btn_checkin.invoke()
        self.assertEqual(self.confirm.call_count, approvals)
        self.assertEqual(self.saved(event, person), row)

        for end in (END, END + timedelta(seconds=1)):
            with self.subTest(time=end):
                self.now = end
                self.select(second.registration_id)
                self.view._btn_checkin.invoke()
                self.wait_for_list()
                self.assertIn(
                    "khi sự kiện kết thúc", self.error.call_args.args[1]
                )
                self.assertIsNone(self.saved(event, other)["check_in_at"])
                self.assertIn(
                    "Đã check-in: 1", self.view._count_label.cget("text")
                )
