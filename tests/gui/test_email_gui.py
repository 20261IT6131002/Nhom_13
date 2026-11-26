"""Kiểm thử luồng email qua Tkinter và sender giả."""

from contextlib import closing
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from threading import Event as ThreadEvent
import tkinter as tk
from tkinter import ttk
from unittest import SkipTest
from unittest.mock import Mock, call, patch
from uuid import uuid4

from event_manager import app, email_service, smtp_sender
from event_manager.attendee import Attendee, AttendeeInput
from event_manager.attendee_service import AttendeeService
from event_manager.config import ConfigurationError
from event_manager.database import DatabaseOperationError
from event_manager.email_log import (
    EmailContent,
    EmailLog,
    EmailRecipient,
    EmailSendResult,
)
from event_manager.email_log_repository import EmailLogRepository
from event_manager.email_service import EmailService
from event_manager.event import Event, EventInput
from event_manager.event_service import EventService
from event_manager.registration_service import RegistrationService
from event_manager.smtp_sender import EmailSender, SMTPResult
from event_manager.ui.main_window import MainWindow
from event_manager.ui.worker import run_async
from event_manager.ui.views import email_view
from event_manager.ui.views.email_view import EmailView
from event_manager.venue import VenueInput
from event_manager.venue_service import VenueService
from mysql_support import TestDatabaseClient
from tk_support import TkGuiCase, enter_text


NOW = datetime(2099, 5, 10, 8)
START = datetime(2099, 5, 10, 9)
END = datetime(2099, 5, 10, 11)
PREFIX = "emailgui1i3-"
CONTENT = EmailContent("Hội thảo tiếng Việt", "Xin chào,\nHẹn gặp lại.")
PRIVATE_ERROR = "private.example.com fake-password fake-token SELECT"


def choose(combo: ttk.Combobox, index: int) -> None:
    combo.current(index)
    combo.event_generate("<<ComboboxSelected>>")


def choose_id(combo: ttk.Combobox, record_id: int) -> None:
    index, = [
        index for index, label in enumerate(combo["values"])
        if label.endswith(f"[#{record_id}]")
    ]
    choose(combo, index)


class EmailGuiCase(TkGuiCase):
    def setUp(self) -> None:
        super().setUp()
        for module, name in (
            (email_service, "load_smtp_config"),
            (smtp_sender.smtplib, "SMTP"),
            (smtp_sender.smtplib, "SMTP_SSL"),
        ):
            blocked = self.patch_mock(
                module, name, side_effect=AssertionError("SMTP thật bị chặn."),
            )
            self.addCleanup(blocked.assert_not_called)

    def app_close_command(self) -> str:
        original = self.root.protocol("WM_DELETE_WINDOW")
        with (
            patch.object(app.tk, "Tk", return_value=self.root),
            patch.object(app, "MainWindow"),
            patch.object(app, "load_database_config",
                         side_effect=ConfigurationError("Cấu hình giả lập.")),
            patch.object(self.root, "mainloop"),
        ):
            self.assertEqual(app.main(), 0)
        command = self.root.protocol("WM_DELETE_WINDOW")
        self.assertNotEqual(command, original,
                            "Ứng dụng đang dùng thao tác đóng mặc định.")
        return command

    def open_email(self) -> EmailView:
        window = MainWindow(
            self.root, event_service=self.events,
            attendee_service=self.attendees,
            registration_service=self.registrations,
            email_service=self.service,
        )
        window.pack(fill=tk.BOTH, expand=True)
        self.window = window
        return self.navigate_email()

    def navigate_email(self) -> EmailView:
        self.window._navigation_buttons["email"].invoke()
        view, = self.window._content_panel.winfo_children()
        self.assertIsInstance(view, EmailView)
        self.wait_for(
            lambda: view.event_combo.instate(["readonly"]),
            "danh sách sự kiện",
        )
        return view

    def choose_event(self, view: EmailView, record_id: int) -> None:
        choose_id(view.event_combo, record_id)
        self.wait_for(
            lambda: view.recipient_note.get() != "Đang tải người nhận…",
            "danh sách người nhận",
        )

    def select_recipients(self, view: EmailView, *ids: int) -> None:
        tree = view.recipient_tree
        tree.selection_set(tuple(str(key) for key in ids))
        tree.event_generate("<<TreeviewSelect>>")

    def edit_draft(self, view: EmailView, content: EmailContent) -> None:
        enter_text(view.subject, content.subject)
        view.body.delete("1.0", tk.END)
        view.body.insert("1.0", content.body)

    def text_dialog(
        self, view: tk.Misc, title: str,
    ) -> tuple[tk.Toplevel, str]:
        dialog = self.dialog(view, title)
        area, = dialog.winfo_children()
        frame, = [w for w in area.winfo_children() if isinstance(w, ttk.Frame)]
        widget, = [w for w in frame.winfo_children() if isinstance(w, tk.Text)]
        self.assertEqual(widget.cget("state"), "disabled")
        return dialog, widget.get("1.0", "end-1c")

    def dialog(self, view: tk.Misc, title: str) -> tk.Toplevel:
        def find() -> list[tk.Toplevel]:
            return [
                w for w in view.winfo_children()
                if isinstance(w, tk.Toplevel) and w.title() == title
            ]

        self.wait_for(find, title)
        dialog, = find()
        return dialog

    def results(self, view: EmailView) -> dict[str, str]:
        dialog = self.dialog(view, "Kết quả gửi email")
        area, = dialog.winfo_children()
        frame, = [w for w in area.winfo_children() if isinstance(w, ttk.Frame)]
        tree, = [
            w for w in frame.winfo_children() if isinstance(w, ttk.Treeview)
        ]
        rows = tree.get_children()
        result = {
            tree.set(row, "recipient"): tree.set(row, "status") for row in rows
        }
        self.assertEqual(len(rows), len(result))
        detail, = [
            w for w in area.winfo_children() if isinstance(w, ttk.Label)
            and w.cget("textvariable")
        ]
        for row in rows:
            tree.selection_set(row)
            tree.event_generate("<<TreeviewSelect>>")
            note = dialog.getvar(detail.cget("textvariable"))
            self.assert_safe(note)
        self.close_dialog(dialog)
        return result

    def close_dialog(self, dialog: tk.Toplevel) -> None:
        area, = dialog.winfo_children()
        button, = [
            w for w in area.winfo_children() if isinstance(w, ttk.Button)
        ]
        button.invoke()

    def assert_safe(self, text: str) -> None:
        for fragment in PRIVATE_ERROR.split():
            self.assertNotIn(fragment, text)

    def history_tab(self, view: EmailView) -> None:
        view.notebook.select(view.history)
        self.wait_for(
            lambda: view.history.note.get() not in ("", "Đang tải lịch sử…"),
            "lịch sử gửi",
        )

    def history_refresh_button(self, view: EmailView) -> ttk.Button:
        button, = [
            w for w in view.history.detail_button.master.winfo_children()
            if isinstance(w, ttk.Button) and w.cget("text") == "Làm mới"
        ]
        return button

    def wait_for_workers(self) -> None:
        self.wait_for(
            lambda: not self.root.tk.call("after", "info"), "worker hoàn tất",
        )


class EmailWidgetTests(EmailGuiCase):
    def test_close_does_not_wait_for_a_read_only_worker(self) -> None:
        command = self.app_close_command()
        entered, release, finished = (ThreadEvent() for _ in range(3))

        def read() -> None:
            entered.set()
            if not release.wait(8):
                raise TimeoutError("Chưa mở khóa truy vấn giả.")

        run_async(self.root, read, lambda _: finished.set(), self.fail)
        try:
            self.wait_for(entered.is_set, "truy vấn giả đang chạy")
            with patch.object(self.root, "destroy") as destroy:
                self.root.tk.call(command)
                destroy.assert_called_once_with()
            self.warning.assert_not_called()
        finally:
            release.set()
            self.wait_for(finished.is_set, "truy vấn giả đã hoàn tất")

    def setUp(self) -> None:
        super().setUp()
        self.events = Mock(spec=EventService)
        self.attendees = Mock(spec=AttendeeService)
        self.registrations = Mock(spec=RegistrationService)
        self.service = Mock(spec=EmailService)
        self.event = Event(
            1, 1, "Hội thảo", None, START, END, None, Decimal("0.00"),
            "scheduled", NOW, NOW,
        )
        self.events.list_events.return_value = [
            self.event, replace(self.event, event_id=2, title="Sự kiện khác"),
        ]
        self.attendees.list_attendees.return_value = []
        self.registrations.list_registrations.return_value = []
        self.recipients = [
            EmailRecipient(i, f"Người nhận {i}", f"user{i}@example.com")
            for i in (10, 20)
        ]
        self.service.list_recipients.return_value = self.recipients
        self.service.build_email.side_effect = lambda key, kind: EmailContent(
            f"{'Thư mời' if kind == 'invitation' else 'Nhắc lịch'} {key}",
            CONTENT.body,
        )
        self.service.list_logs.return_value = []

    def test_preview_validation_and_drafts_follow_event_and_type(self) -> None:
        view = self.open_email()
        self.assertIn("Chọn sự kiện", view.event_info.get())
        self.assertTrue(view.send_button.instate(["disabled"]))
        self.history_tab(view)
        self.assertIn("Chưa có lịch sử", view.history.note.get())
        view.notebook.select(view.compose_tab)
        self.choose_event(view, 1)
        self.wait_for(lambda: view.subject.get() == "Thư mời 1", "mẫu thư mời")
        self.edit_draft(view, CONTENT)
        view.preview_button.invoke()
        dialog, body = self.text_dialog(view, "Xem trước bản nháp")
        self.assertIn(CONTENT.subject, body)
        self.assertIn(CONTENT.body, body)
        self.close_dialog(dialog)

        self.select_recipients(view, 10)
        self.assertEqual(view.selected_note.get(), "Đã chọn 1 người")
        self.select_recipients(view, 10, 20)
        self.assertEqual(view.selected_note.get(), "Đã chọn 2 người")
        view.clear_button.invoke()
        self.assertTrue(view.send_button.instate(["disabled"]))
        view.send_button.invoke()
        view.select_all_button.invoke()
        for subject in ("", "x" * 256, "Thư\nmời"):
            with self.subTest(subject=subject):
                self.edit_draft(view, EmailContent(subject, CONTENT.body))
                view.send_button.invoke()
                self.assertIn("Tiêu đề", view.send_note.get())
        self.edit_draft(view, EmailContent(CONTENT.subject, " "))
        view.send_button.invoke()
        self.assertIn("Nội dung", view.send_note.get())
        self.edit_draft(view, CONTENT)
        choose(view.type_combo, 1)
        self.wait_for(
            lambda: view.subject.get() == "Nhắc lịch 1", "mẫu nhắc lịch",
        )
        self.assertEqual(view.recipient_tree.selection(), ())
        self.choose_event(view, 2)
        self.wait_for(
            lambda: view.subject.get() == "Nhắc lịch 2", "mẫu sự kiện 2",
        )
        self.choose_event(view, 1)
        self.assertEqual(view.subject.get(), "Nhắc lịch 1")
        choose(view.type_combo, 0)
        self.assertEqual(view.subject.get(), CONTENT.subject)
        self.assertEqual(view.body.get("1.0", "end-1c"), CONTENT.body)
        self.confirm.assert_not_called()
        self.service.send_batch.assert_not_called()
        self.wait_for_workers()
        choose(view.type_combo, 1)
        self.choose_event(view, 2)
        self.wait_for_workers()
        self.select_recipients(view, 20)
        self.service.send_batch.return_value = [
            EmailSendResult(20, 1, "sent", True),
        ]
        view.send_button.invoke()
        self.assertEqual(self.results(view), {"Người nhận 20": "Đã gửi"})
        self.service.send_batch.assert_called_once_with(
            2, (20,), "reminder", EmailContent("Nhắc lịch 2", CONTENT.body),
        )
        self.wait_for_workers()

    def test_confirm_freezes_payload_and_handles_missing_smtp(self) -> None:
        view = self.open_email()
        self.choose_event(view, 1)
        self.wait_for_workers()
        self.edit_draft(view, CONTENT)
        view.select_all_button.invoke()
        self.confirm.return_value = False
        view.send_button.invoke()
        prompt = self.confirm.call_args.args[1]
        for part in ("Hội thảo", "Thư mời", "Số người nhận: 2",
                     CONTENT.subject, "email thật"):
            self.assertIn(part, prompt)
        self.service.send_batch.assert_not_called()
        release = ThreadEvent()
        self.addCleanup(release.set)

        def send(*_args):
            release.wait(8)
            raise ConfigurationError(PRIVATE_ERROR)

        self.service.send_batch.side_effect = send
        self.confirm.return_value = True
        view.send_button.invoke()
        self.wait_for(lambda: self.service.send_batch.called, "bắt đầu gửi")
        for _ in range(3):
            view.send_button.invoke()
            view.send_button.event_generate("<Return>")
        self.assertTrue(view.send_button.instate(["disabled"]))
        self.assertTrue(view.event_combo.instate(["disabled"]))
        self.assertTrue(view.type_combo.instate(["disabled"]))
        self.assertEqual(view.body.cget("state"), "disabled")
        self.assertEqual(self.confirm.call_count, 2)
        self.service.send_batch.assert_called_once_with(
            1, (10, 20), "invitation", CONTENT,
        )
        release.set()
        self.wait_for(lambda: self.error.called, "thông báo cấu hình SMTP")
        message = self.error.call_args.args[1]
        self.assertIn("SMTP chưa được cấu hình", message)
        self.assert_safe(message)
        self.assertEqual(view.subject.get(), CONTENT.subject)
        self.assertEqual(view.body.get("1.0", "end-1c"), CONTENT.body)
        self.assertTrue(view.send_button.instate(["!disabled"]))
        self.assertEqual(view.recipient_tree.selection(), ("10", "20"))

    def test_stale_compose_requests_cannot_replace_selection(self) -> None:
        release = ThreadEvent()
        self.addCleanup(release.set)
        started = ThreadEvent()

        def recipients(event_id, kind):
            if (event_id, kind) == (1, "invitation"):
                started.set()
                release.wait(8)
                return self.recipients[:1]
            return self.recipients[1:] if event_id == 2 else []

        self.service.list_recipients.side_effect = recipients
        view = self.open_email()
        choose_id(view.event_combo, 1)
        self.wait_for(started.is_set, "yêu cầu cũ đang chờ")
        choose(view.type_combo, 1)
        self.choose_event(view, 2)
        self.wait_for(lambda: view.subject.get() == "Nhắc lịch 2", "mẫu mới")
        self.select_recipients(view, 20)
        self.history_tab(view)
        release.set()
        self.wait_for_workers()
        view.notebook.select(view.compose_tab)
        self.assertEqual(view.recipient_tree.get_children(), ("20",))
        self.assertEqual(view.recipient_tree.selection(), ("20",))
        self.assertEqual(view.subject.get(), "Nhắc lịch 2")
        self.service.send_batch.assert_not_called()

    def test_history_filter_ignores_old_data_and_recovers(self) -> None:
        release = ThreadEvent()
        self.addCleanup(release.set)
        started = ThreadEvent()
        log = EmailLog(
            42, 1, 10, "invitation", "archived@example.com", CONTENT.subject,
            "failed", PRIVATE_ERROR, None, NOW, NOW,
        )

        def history(_event, _attendee, *, status, email_type):
            if status == "pending":
                started.set()
                release.wait(8)
                return [replace(log, email_log_id=43, status="pending")]
            if status == "failed":
                return [log]
            raise DatabaseOperationError(PRIVATE_ERROR)

        view = self.open_email()
        self.history_tab(view)
        self.service.list_logs.side_effect = history
        choose(view.history.status_filter, 1)
        self.wait_for(started.is_set, "lịch sử pending đang tải")
        choose(view.history.status_filter, 3)
        self.wait_for(lambda: view.history.tree.exists("42"), "lịch sử mới")
        release.set()
        self.wait_for_workers()
        self.assertEqual(view.history.tree.get_children(), ("42",))
        self.service.get_log.return_value = log
        view.history.tree.selection_set("42")
        view.history.tree.event_generate("<<TreeviewSelect>>")
        view.history.detail_button.invoke()
        dialog, detail = self.text_dialog(view.history, "Chi tiết lịch sử gửi")
        self.assertIn("archived@example.com", detail)
        self.assertIn("Nội dung thư không được lưu", detail)
        self.assertIn("chi tiết đã được ẩn", detail)
        self.assert_safe(detail)
        self.close_dialog(dialog)
        self.history_refresh_button(view).invoke()
        self.wait_for(
            lambda: "Không thể tải" in view.history.note.get(), "lỗi DB",
        )
        self.assert_safe(view.history.note.get())
        choose(view.history.status_filter, 3)
        self.wait_for(
            lambda: view.history.tree.exists("42"), "phục hồi lịch sử",
        )
        self.service.send_batch.assert_not_called()

class EmailMySQLGuiTests(EmailGuiCase):
    database: TestDatabaseClient | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if cls.database is None:
            raise SkipTest("Dùng python run_all_tests.py.")
        super().setUpClass()

    def setUp(self) -> None:
        super().setUp()
        self.prefix = f"{PREFIX}{uuid4().hex}_"
        print(f"Fixture GUI Email: {self.prefix}", flush=True)
        self.addCleanup(self.cleanup_data)
        self.now = NOW
        self.sender = Mock(spec=EmailSender)
        self.sender.send.return_value = SMTPResult.ACCEPTED
        self.service = EmailService(
            self.database, self.sender, clock=lambda: self.now,
        )
        self.events = EventService(self.database)
        self.attendees = AttendeeService(self.database)
        self.venues = VenueService(self.database)
        self.registrations = RegistrationService(
            self.database, clock=lambda: self.now,
        )
        clock = self.patch_mock(email_view, "datetime", wraps=datetime)
        clock.now.side_effect = lambda _tz: self.now

    def cleanup_data(self) -> None:
        prefix = (len(self.prefix), self.prefix)
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                for table in ("email_logs", "registrations"):
                    cursor.execute(
                        f"DELETE x FROM {table} x "
                        "JOIN attendees a ON a.attendee_id = x.attendee_id "
                        "JOIN events e ON e.event_id = x.event_id "
                        "WHERE LEFT(a.full_name, %s) = %s "
                        "AND LEFT(e.title, %s) = %s",
                        prefix * 2,
                    )
                for table, column in (
                    ("email_logs", "recipient_email"),
                    ("attendees", "full_name"),
                    ("events", "title"),
                    ("venues", "name"),
                ):
                    if table != "email_logs":
                        cursor.execute(
                            f"DELETE FROM {table} "
                            f"WHERE LEFT({column}, %s) = %s", prefix,
                        )
                    cursor.execute(
                        f"SELECT COUNT(*) FROM {table} "
                        f"WHERE LEFT({column}, %s) = %s", prefix,
                    )
                    self.assertEqual(cursor.fetchone()[0], 0, table)

    def event(self, suffix: str = "Hội thảo", status="scheduled") -> Event:
        title = self.prefix + suffix
        venue = self.venues.create_venue(VenueInput(title, "GUI test", 40))
        event = self.events.create_event(
            EventInput(venue.venue_id, title, START, END),
        )
        if status == "completed":
            self.events.set_status(event.event_id, "scheduled")
        if status != "draft":
            event = self.events.set_status(event.event_id, status)
        return event

    def attendee(self, suffix: str) -> Attendee:
        address = self.prefix + suffix + "@example.com"
        return self.attendees.create_attendee(
            AttendeeInput(self.prefix + suffix, address),
        )

    def rows(self, event: Event) -> list[dict]:
        with self.database.connection() as connection:
            with closing(connection.cursor(dictionary=True)) as cursor:
                cursor.execute(
                    "SELECT email_log_id, attendee_id, recipient_email, "
                    "email_type, subject, status, error_message, sent_at "
                    "FROM email_logs WHERE event_id = %s "
                    "ORDER BY email_log_id",
                    (event.event_id,),
                )
                return cursor.fetchall()

    def expected_recipients(
        self, view: EmailView, present: list[Attendee], absent: list[Attendee],
    ) -> None:
        self.wait_for(
            lambda: view.recipient_note.get() != "Đang tải người nhận…",
            "danh sách người nhận được làm mới",
        )
        ids = set(view.recipient_tree.get_children())
        for person in present:
            self.assertIn(str(person.attendee_id), ids)
        for person in absent:
            self.assertNotIn(str(person.attendee_id), ids)

    def send(self, view: EmailView, *people: Attendee) -> dict[str, str]:
        ids = [person.attendee_id for person in people]
        self.select_recipients(view, *ids)
        self.assertTrue(view.send_button.instate(["!disabled"]))
        view.send_button.invoke()
        return self.results(view)

    def test_eligibility_empty_list_and_start_boundary(self) -> None:
        event = self.event()
        closed = [self.event(status, status)
                  for status in ("draft", "completed", "cancelled")]
        invited, registered, attended, absent, cancelled = [
            self.attendee(label)
            for label in ("new", "reg", "in", "abs", "can")
        ]
        registration = self.registrations.register(
            event.event_id, registered.attendee_id,
        )
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.executemany(
                    "INSERT INTO registrations "
                    "(event_id, attendee_id, status, check_in_at) "
                    "VALUES (%s, %s, %s, %s)",
                    [
                        (
                            event.event_id, attended.attendee_id,
                            "attended", START,
                        ),
                        (event.event_id, absent.attendee_id, "absent", None),
                        (
                            event.event_id, cancelled.attendee_id,
                            "cancelled", None,
                        ),
                    ],
                )
        view = self.open_email()
        self.choose_event(view, event.event_id)
        self.expected_recipients(
            view, [invited, registered], [attended, absent, cancelled],
        )
        self.assertEqual(
            view.recipient_tree.set(
                str(registered.attendee_id), "registration",
            ),
            "Đã đăng ký",
        )
        self.select_recipients(view, registered.attendee_id)
        choose(view.type_combo, 1)
        self.expected_recipients(
            view, [registered], [invited, attended, absent, cancelled],
        )
        self.assertEqual(view.recipient_tree.selection(), ())
        self.registrations.cancel_registration(registration.registration_id)
        view.reload_button.invoke()
        self.expected_recipients(view, [], [registered])
        self.assertIn("Không có người nhận hợp lệ", view.recipient_note.get())
        for item in closed:
            self.choose_event(view, item.event_id)
            self.assertIn("Chỉ gửi trước", view.recipient_note.get())
            self.assertTrue(view.send_button.instate(["disabled"]))
        choose(view.type_combo, 0)
        self.choose_event(view, event.event_id)
        self.select_recipients(view, invited.attendee_id)
        self.now = START
        view.send_button.invoke()
        self.assertTrue(view.send_button.instate(["disabled"]))
        view.reload_button.invoke()
        self.assertIn("Chỉ gửi trước", view.recipient_note.get())
        self.assertEqual(self.rows(event), [])
        self.confirm.assert_not_called()
        self.sender.send.assert_not_called()

    def test_mixed_batch_and_retry_only_definitive_failure(self) -> None:
        event = self.event()
        accepted, failed, unknown, unrecorded, blocked = [
            self.attendee(label) for label in ("a", "b", "c", "d", "e")
        ]
        booking = self.registrations.register(
            event.event_id, blocked.attendee_id,
        )
        view = self.open_email()
        self.choose_event(view, event.event_id)
        self.expected_recipients(
            view, [accepted, failed, unknown, unrecorded, blocked], [],
        )
        self.wait_for_workers()
        self.assertIn("Thư mời", view.subject.get())
        self.sender.send.assert_not_called()
        self.edit_draft(view, CONTENT)
        self.registrations.cancel_registration(booking.registration_id)

        def deliver(address, _content):
            if address == failed.email:
                return SMTPResult.CONNECTION_FAILED
            if address == unknown.email:
                raise TimeoutError(PRIVATE_ERROR)
            return SMTPResult.ACCEPTED

        self.sender.send.side_effect = deliver
        original_finish = EmailLogRepository.finish

        def finish(repository, log_id, *args):
            if repository.get(log_id).attendee_id == unrecorded.attendee_id:
                raise DatabaseOperationError(PRIVATE_ERROR)
            return original_finish(repository, log_id, *args)

        # Cùng một dòng được chọn nhiều lần vẫn chỉ xuất hiện một lần.
        self.select_recipients(
            view, accepted.attendee_id, accepted.attendee_id,
            failed.attendee_id, unknown.attendee_id, unrecorded.attendee_id,
            blocked.attendee_id,
        )
        self.assertEqual(view.selected_note.get(), "Đã chọn 5 người")
        self.patch_mock(EmailLogRepository, "finish", autospec=True,
                        side_effect=finish)
        view.send_button.invoke()
        self.assertEqual(self.results(view), {
            accepted.full_name: "Đã gửi",
            failed.full_name: "Gửi thất bại",
            unknown.full_name: "Chưa xác định kết quả gửi – cần đối soát",
            unrecorded.full_name: "SMTP đã tiếp nhận · lịch sử chưa xác nhận",
            blocked.full_name: "Không gửi",
        })
        self.assertIn("1/5", view.send_note.get())
        self.assertEqual(self.sender.send.call_args_list, [
            call(person.email, CONTENT)
            for person in (accepted, failed, unknown, unrecorded)
        ])
        before = {row["attendee_id"]: row for row in self.rows(event)}
        self.assertEqual(set(before), {
            p.attendee_id for p in (accepted, failed, unknown, unrecorded)
        })
        for person, status in (
            (accepted, "sent"), (failed, "failed"),
            (unknown, "pending"), (unrecorded, "pending"),
        ):
            row = before[person.attendee_id]
            self.assertEqual(row["status"], status)
            self.assertEqual(row["recipient_email"], person.email)
            self.assertEqual(row["email_type"], "invitation")
            self.assertEqual(row["subject"], CONTENT.subject)
            self.assertEqual(row["sent_at"], NOW if status == "sent" else None)
        self.assertEqual(
            before[failed.attendee_id]["error_message"],
            SMTPResult.CONNECTION_FAILED.value,
        )
        self.assertIsNone(before[unknown.attendee_id]["error_message"])
        self.expected_recipients(
            view, [failed], [accepted, unknown, unrecorded, blocked],
        )
        self.wait_for_workers()
        for person in (unknown, unrecorded):
            log_id = str(before[person.attendee_id]["email_log_id"])
            self.assertEqual(view.history.tree.set(log_id, "status"),
                             "Đang xử lý / Cần đối soát")
        self.assertEqual(view.subject.get(), CONTENT.subject)
        self.assertEqual(view.body.get("1.0", "end-1c"), CONTENT.body)
        self.sender.send.side_effect = None
        self.assertEqual(self.send(view, failed), {failed.full_name: "Đã gửi"})
        self.wait_for_workers()
        rows = self.rows(event)
        self.assertEqual(len(rows), 5)
        self.assertIn(before[failed.attendee_id], rows)
        self.assertEqual(rows[-1]["attendee_id"], failed.attendee_id)
        self.assertEqual(rows[-1]["status"], "sent")
        self.sender.send.assert_called_with(failed.email, CONTENT)
        self.assertEqual(self.sender.send.call_count, 5)
        self.expected_recipients(view, [], [failed])

    def test_event_changed_or_pending_rolled_back_never_send(self) -> None:
        event = self.event()
        other = self.event("Khác")
        person = self.attendee("one")
        view = self.open_email()
        self.choose_event(view, event.event_id)
        self.wait_for_workers()
        self.events.set_status(event.event_id, "cancelled")
        rejected = {person.full_name: "Không gửi"}
        self.assertEqual(self.send(view, person), rejected)
        self.assertEqual(self.rows(event), [])
        self.wait_for_workers()
        self.assertIn("không còn đủ điều kiện", view.recipient_note.get())
        self.choose_event(view, other.event_id)
        self.wait_for_workers()
        create_pending = EmailLogRepository.create_pending

        def fail_after_insert(repository, *args):
            create_pending(repository, *args)
            raise DatabaseOperationError(PRIVATE_ERROR)

        self.patch_mock(EmailLogRepository, "create_pending", autospec=True,
                        side_effect=fail_after_insert)
        self.assertEqual(self.send(view, person), rejected)
        self.assertEqual(self.rows(other), [])
        self.assertIn("0/1", view.send_note.get())
        self.sender.send.assert_not_called()
        self.wait_for_workers()

    def test_history_filters_keep_original_email_after_reopening(self) -> None:
        event, other = self.event(), self.event("Khác")
        person, second = self.attendee("one"), self.attendee("two")
        self.registrations.register(event.event_id, person.attendee_id)
        view = self.open_email()
        self.choose_event(view, event.event_id)
        self.wait_for_workers()
        self.edit_draft(view, CONTENT)
        self.assertEqual(self.send(view, person), {person.full_name: "Đã gửi"})
        self.expected_recipients(view, [second], [person])
        choose(view.type_combo, 1)
        self.expected_recipients(view, [person], [second])
        self.wait_for_workers()
        self.sender.send.return_value = SMTPResult.UNKNOWN
        result = self.send(view, person)
        self.assertIn("cần đối soát", result[person.full_name])
        self.expected_recipients(view, [], [person, second])
        self.choose_event(view, other.event_id)
        self.assertEqual(view.recipient_tree.selection(), ())
        choose(view.type_combo, 0)
        self.wait_for_workers()
        self.sender.send.return_value = SMTPResult.ACCEPTED
        self.assertEqual(
            self.send(view, person, second),
            {p.full_name: "Đã gửi" for p in (person, second)},
        )
        self.wait_for_workers()
        self.attendees.update_attendee(
            person.attendee_id,
            AttendeeInput(person.full_name, self.prefix + "new@example.com"),
        )
        view = self.navigate_email()
        self.history_tab(view)
        history = view.history
        table = history.tree
        pending = str(self.rows(event)[1]["email_log_id"])
        sent = str(self.rows(event)[0]["email_log_id"])
        self.assertTrue(table.exists(sent))
        self.assertTrue(table.exists(pending))
        choose_id(history.event_filter, event.event_id)
        self.wait_for_workers()
        self.assertEqual(set(table.get_children()), {sent, pending})
        choose_id(history.event_filter, other.event_id)
        choose_id(history.attendee_filter, person.attendee_id)
        self.wait_for_workers()
        self.assertEqual(table.get_children(), (
            str(self.rows(other)[0]["email_log_id"]),
        ))
        choose_id(history.event_filter, event.event_id)
        choose(history.type_filter, 2)
        choose(history.status_filter, 1)
        self.wait_for_workers()
        self.assertEqual(table.get_children(), (pending,))
        self.assertEqual(table.set(pending, "email"), person.email)
        self.assertEqual(table.set(pending, "status"),
                         "Đang xử lý / Cần đối soát")
        table.selection_set(pending)
        table.event_generate("<<TreeviewSelect>>")
        history.detail_button.invoke()
        dialog, detail = self.text_dialog(history, "Chi tiết lịch sử gửi")
        self.assertIn(person.email, detail)
        self.assertNotIn(self.prefix + "new@example.com", detail)
        self.assertIn("Nội dung thư không được lưu", detail)
        self.close_dialog(dialog)
        self.history_refresh_button(view).invoke()
        self.wait_for_workers()
        self.assertTrue(all(combo.current() == 0 for combo in history.filters))
        self.assertTrue(table.exists(sent))
        self.assertTrue(table.exists(pending))

    def test_competing_views_block_pending_even_after_navigation(self) -> None:
        event = self.event()
        person = self.attendee("one")
        first = self.open_email()
        first_window = self.window
        self.choose_event(first, event.event_id)
        second = self.open_email()
        self.choose_event(second, event.event_id)
        self.wait_for_workers()
        self.edit_draft(first, CONTENT)
        self.edit_draft(second, CONTENT)
        started, release = ThreadEvent(), ThreadEvent()
        self.addCleanup(release.set)

        def deliver(_address, _content):
            started.set()
            release.wait(8)
            return SMTPResult.ACCEPTED

        self.sender.send.side_effect = deliver
        self.select_recipients(first, person.attendee_id)
        first.send_button.invoke()
        try:
            self.wait_for(started.is_set, "SMTP giả đang chờ")
            self.assertEqual([row["status"] for row in self.rows(event)],
                             ["pending"])
            first_window._navigation_buttons["overview"].invoke()
            self.assertFalse(first.winfo_exists())
            self.window = first_window
            reopened = self.navigate_email()
            self.choose_event(reopened, event.event_id)
            self.expected_recipients(reopened, [], [person])
            self.assertTrue(reopened.send_button.instate(["disabled"]))
            self.assertEqual(
                self.send(second, person), {person.full_name: "Không gửi"},
            )
            self.sender.send.assert_called_once_with(person.email, CONTENT)
        finally:
            release.set()
            if started.is_set():
                self.wait_for(
                    lambda: any(
                        row["status"] == "sent" for row in self.rows(event)
                    ),
                    "ghi xong lịch sử lần gửi đầu",
                )
        self.wait_for_workers()
        self.assertEqual([row["status"] for row in self.rows(event)], ["sent"])
        self.assertFalse(any(
            isinstance(w, tk.Toplevel) for w in reopened.winfo_children()
        ))
        self.sender.send.assert_called_once_with(person.email, CONTENT)

    def test_close_waits_for_batch_at_each_write_and_send_boundary(self) -> None:
        command = self.app_close_command()
        event = self.event()
        first, second = self.attendee("close-first"), self.attendee("close-second")
        view = self.open_email()
        self.choose_event(view, event.event_id)
        self.edit_draft(view, CONTENT)
        self.wait_for_workers()
        entered = [ThreadEvent() for _ in range(4)]
        release = [ThreadEvent() for _ in entered]
        create_pending = EmailLogRepository.create_pending
        deliver = EmailService._deliver
        finish_log = EmailLogRepository.finish

        def gate(index: int) -> None:
            if entered[index].is_set():
                return
            entered[index].set()
            if not release[index].wait(10):
                raise TimeoutError("Chưa mở khóa bước gửi giả.")

        def write_pending(repository, *args):
            log_id = create_pending(repository, *args)
            gate(0)
            return log_id

        def before_sender(service, *args):
            gate(1)
            return deliver(service, *args)

        def mock_delivery(_recipient, _content):
            gate(2)
            return SMTPResult.ACCEPTED

        def write_result(repository, *args):
            gate(3)
            return finish_log(repository, *args)

        self.sender.send.side_effect = mock_delivery
        with (
            patch.object(EmailLogRepository, "create_pending", write_pending),
            patch.object(EmailService, "_deliver", before_sender),
            patch.object(EmailLogRepository, "finish", write_result),
            patch.object(self.root, "destroy") as destroy,
        ):
            self.select_recipients(view, first.attendee_id, second.attendee_id)
            view.send_button.invoke()
            try:
                for index, description in enumerate((
                    "đang ghi MySQL", "trước khi gọi sender",
                    "sender đang xử lý", "sau khi sender chấp nhận",
                )):
                    self.wait_for(entered[index].is_set, description)
                    self.root.tk.call(command)
                    destroy.assert_not_called()
                    self.assertIn("chờ", self.warning.call_args.args[1].lower())
                    self.assertEqual(self.warning.call_count, index + 1)
                    self.assertEqual(self.sender.send.call_count, int(index >= 2))
                    self.assertEqual(
                        [row["status"] for row in self.rows(event)],
                        [] if index == 0 else ["pending"],
                    )
                    if index == 2:
                        self.window._navigation_buttons["overview"].invoke()
                        self.assertFalse(view.winfo_exists())
                    release[index].set()
            finally:
                for signal in release:
                    signal.set()
                self.wait_for(
                    lambda: [row["status"] for row in self.rows(event)]
                    == ["sent", "sent"],
                    "cả batch hoàn tất và ghi lịch sử",
                )
            self.wait_for_workers()
            self.root.tk.call(command)
            destroy.assert_called_once_with()
        self.assertEqual(self.sender.send.call_count, 2)
