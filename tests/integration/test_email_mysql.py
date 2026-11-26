"""Kiểm thử lịch sử email trên MySQL test và SMTP giả."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from threading import Event as ThreadEvent
from unittest.mock import Mock, patch
import unittest
from uuid import uuid4

from event_manager.attendee import Attendee, AttendeeInput, AttendeeInUseError
from event_manager.attendee_service import AttendeeService
from event_manager.database import DatabaseOperationError
from event_manager.email_log import (
    EmailContent, EmailDuplicateError, EmailEligibilityError,
    EmailNotFoundError,
)
from event_manager.email_log_repository import EmailLogRepository
from event_manager.email_service import EmailService
from event_manager.event import Event, EventInput, EventInUseError, EventStatus
from event_manager.event_service import EventService
from event_manager.registration_service import RegistrationService
from event_manager.smtp_sender import EmailSender, SMTPResult
from event_manager.venue import VenueInput
from event_manager.venue_service import VenueService
from mysql_support import TestDatabaseClient


NOW = datetime(2099, 5, 10, 8)
START = datetime(2099, 5, 10, 9)
END = datetime(2099, 5, 10, 11)
CONTENT = EmailContent("Hội thảo ngày mai", "Chào bạn,\nMời bạn đến dự.")


class EmailIntegrationTests(unittest.TestCase):
    database: TestDatabaseClient | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if cls.database is None:
            raise unittest.SkipTest("Dùng python run_all_tests.py.")

    def setUp(self) -> None:
        self.prefix = f"email_it_{uuid4().hex}_"
        self.sender = Mock(spec=EmailSender)
        self.sender.send.return_value = SMTPResult.ACCEPTED
        self.events = EventService(self.database)
        self.attendees = AttendeeService(self.database)
        self.venues = VenueService(self.database)
        self.registrations = RegistrationService(
            self.database, clock=lambda: NOW,
        )
        self.service = EmailService(
            self.database, self.sender, clock=lambda: NOW,
        )
        self.addCleanup(self.cleanup_data)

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
                    ("attendees", "full_name"), ("events", "title"),
                    ("venues", "name"),
                ):
                    cursor.execute(
                        f"DELETE FROM {table} WHERE LEFT({column}, %s) = %s",
                        prefix,
                    )
                    cursor.execute(
                        f"SELECT COUNT(*) FROM {table} "
                        f"WHERE LEFT({column}, %s) = %s",
                        prefix,
                    )
                    self.assertEqual(cursor.fetchone()[0], 0)

    def event(
        self, suffix: str = "Hội thảo", status: EventStatus = "scheduled",
    ) -> Event:
        title = self.prefix + suffix
        venue = self.venues.create_venue(
            VenueInput(title, "Phòng thử nghiệm", 40),
        )
        event = self.events.create_event(EventInput(
            venue.venue_id, title, START, END,
        ))
        if status == "completed":
            self.events.set_status(event.event_id, "scheduled")
        if status != "draft":
            event = self.events.set_status(event.event_id, status)
        return event

    def attendee(self, suffix: str = "one") -> Attendee:
        return self.attendees.create_attendee(AttendeeInput(
            self.prefix + suffix, self.prefix + suffix + "@example.invalid",
        ))

    def test_history_queries_foreign_keys_and_rollback(self) -> None:
        event, attendee = self.event(), self.attendee()
        other_event = self.event("Khác")
        missing = self.attendee("deleted")
        self.attendees.delete_attendee(missing.attendee_id)

        with self.assertRaises(DatabaseOperationError) as error:
            with self.database.transaction() as connection:
                repository = EmailLogRepository(connection)
                repository.create_pending(
                    event.event_id, attendee.attendee_id, "invitation",
                    attendee.email, "Bản ghi cần rollback",
                )
                repository.create_pending(
                    event.event_id, missing.attendee_id, "invitation",
                    missing.email, CONTENT.subject,
                )
        self.assertEqual(error.exception.__cause__.errno, 1452)
        self.assertEqual(self.service.list_logs(event.event_id), [])

        self.events.delete_event(other_event.event_id)
        with self.assertRaises(DatabaseOperationError) as error:
            with self.database.transaction() as connection:
                EmailLogRepository(connection).create_pending(
                    other_event.event_id, attendee.attendee_id, "invitation",
                    attendee.email, CONTENT.subject,
                )
        self.assertEqual(error.exception.__cause__.errno, 1452)

        with self.database.transaction() as connection:
            log_id = EmailLogRepository(connection).create_pending(
                event.event_id, attendee.attendee_id, "invitation",
                attendee.email, CONTENT.subject,
            )
        log = self.service.get_log(log_id)
        self.assertEqual(
            self.service.list_logs(
                event.event_id, attendee.attendee_id, "pending", "invitation",
            ),
            [log],
        )
        self.assertEqual(
            self.service.list_logs(event.event_id, status="sent"), [],
        )
        self.assertIsNone(log.error_message)
        self.assertIsNone(log.sent_at)
        with self.assertRaises(EmailNotFoundError):
            self.service.get_log(2**32 - 1)
        with self.assertRaises(EventInUseError):
            self.events.delete_event(event.event_id)
        with self.assertRaises(AttendeeInUseError):
            self.attendees.delete_attendee(attendee.attendee_id)

    def test_mysql_enforces_result_consistency(self) -> None:
        event, attendee = self.event(), self.attendee()
        with self.database.transaction() as connection:
            log_id = EmailLogRepository(connection).create_pending(
                event.event_id, attendee.attendee_id, "reminder",
                attendee.email, CONTENT.subject,
            )
        for state, sent_at, error_message in (
            ("sent", None, None), ("failed", NOW, "Lỗi SMTP"),
            ("failed", None, None),
        ):
            with self.subTest(state=state), self.assertRaises(
                DatabaseOperationError
            ) as error:
                with self.database.transaction() as connection:
                    EmailLogRepository(connection).finish(
                        log_id, state, sent_at, error_message,
                    )
            self.assertEqual(error.exception.__cause__.errno, 3819)
            self.assertEqual(self.service.get_log(log_id).status, "pending")

    def test_recipient_rules_and_scheduled_window(self) -> None:
        event = self.event()
        expected = self.attendee("registered")
        guest = self.attendee("unregistered")
        cancelled = self.attendee("cancelled")
        attended = self.attendee("attended")
        for person in (expected, cancelled, attended):
            registration = self.registrations.register(
                event.event_id, person.attendee_id,
            )
            if person == cancelled:
                self.registrations.cancel_registration(
                    registration.registration_id,
                )
        RegistrationService(self.database, clock=lambda: START).check_in(
            event.event_id, attended.attendee_id,
        )
        fixture_ids = {
            expected.attendee_id, guest.attendee_id, cancelled.attendee_id,
            attended.attendee_id,
        }
        for email_type, eligible in (
            ("invitation", {expected.attendee_id, guest.attendee_id}),
            ("reminder", {expected.attendee_id}),
        ):
            recipients = self.service.list_recipients(
                event.event_id, email_type,
            )
            self.assertEqual(
                {item.attendee_id for item in recipients} & fixture_ids,
                eligible,
            )
            for invalid_id in fixture_ids - eligible:
                with self.assertRaises(EmailEligibilityError):
                    self.service.send_email(
                        event.event_id, invalid_id, email_type, CONTENT,
                    )
        for state in ("draft", "completed", "cancelled"):
            invalid_event = self.event(state, status=state)
            with self.assertRaises(EmailEligibilityError):
                self.service.list_recipients(
                    invalid_event.event_id, "invitation",
                )
            with self.assertRaises(EmailEligibilityError):
                self.service.send_email(
                    invalid_event.event_id, guest.attendee_id,
                    "invitation", CONTENT,
                )
        at_start = EmailService(
            self.database, self.sender, clock=lambda: START,
        )
        with self.assertRaises(EmailEligibilityError):
            at_start.send_email(
                event.event_id, expected.attendee_id, "reminder", CONTENT,
            )
        self.sender.send.assert_not_called()
        self.assertEqual(self.service.list_logs(event.event_id), [])
        self.assertIn("Hội thảo", self.service.build_email(
            event.event_id, "invitation",
        ).subject)

    def test_batch_partial_success_retry_and_recipient_snapshot(self) -> None:
        event = self.event()
        first = self.attendee("first")
        second = self.attendee("second")
        cancelled = self.attendee("cancelled")
        registration = self.registrations.register(
            event.event_id, cancelled.attendee_id,
        )
        self.registrations.cancel_registration(registration.registration_id)
        self.sender.send.side_effect = [
            SMTPResult.ACCEPTED, SMTPResult.RECIPIENT_REFUSED,
            SMTPResult.ACCEPTED,
        ]
        sent, failed, excluded = self.service.send_batch(
            event.event_id,
            [first.attendee_id, second.attendee_id, cancelled.attendee_id,
             first.attendee_id],
            "invitation", CONTENT,
        )
        self.assertEqual(
            (sent.status, failed.status, excluded.status),
            ("sent", "failed", "not_sent"),
        )
        self.assertTrue(sent.history_updated)
        self.assertTrue(failed.history_updated)
        self.assertIsNone(excluded.email_log_id)
        self.assertEqual(
            [call.args[0] for call in self.sender.send.call_args_list],
            [first.email, second.email],
        )
        original = self.service.get_log(sent.email_log_id)
        self.assertEqual((original.status, original.sent_at), ("sent", NOW))
        self.assertEqual(original.subject, CONTENT.subject)
        failure = self.service.get_log(failed.email_log_id)
        self.assertIsNone(failure.sent_at)
        self.assertEqual(
            failure.error_message, SMTPResult.RECIPIENT_REFUSED.value,
        )
        self.assertEqual(self.service.list_logs(
            event.event_id, second.attendee_id, "failed", "invitation",
        ), [failure])
        eligible = {
            row.attendee_id for row in self.service.list_recipients(
                event.event_id, "invitation",
            )
        }
        self.assertNotIn(first.attendee_id, eligible)
        self.assertIn(second.attendee_id, eligible)
        self.assertNotIn(cancelled.attendee_id, eligible)

        self.attendees.update_attendee(first.attendee_id, AttendeeInput(
            first.full_name, self.prefix + "changed@example.invalid",
        ))
        with self.assertRaises(EmailDuplicateError):
            self.service.send_email(
                event.event_id, first.attendee_id, "invitation", CONTENT,
            )
        self.assertEqual(
            self.service.get_log(sent.email_log_id).recipient_email,
            first.email,
        )
        retried = self.service.send_email(
            event.event_id, second.attendee_id, "invitation", CONTENT,
        )
        self.assertEqual(retried.status, "sent")
        self.assertNotEqual(retried.email_log_id, failed.email_log_id)
        self.assertEqual(self.service.get_log(failed.email_log_id), failure)
        self.assertEqual(len(self.service.list_logs(event.event_id)), 3)

    def test_unknown_and_history_write_failure_never_resend(self) -> None:
        event = self.event()
        original = self.attendee("uncertain")
        accepted = self.attendee("accepted")
        self.sender.send.side_effect = [
            SMTPResult.UNKNOWN, SMTPResult.ACCEPTED,
        ]
        unknown = self.service.send_email(
            event.event_id, original.attendee_id, "invitation", CONTENT,
        )
        error = DatabaseOperationError("Chi tiết kỹ thuật không hiển thị")
        with patch.object(EmailLogRepository, "finish", side_effect=error):
            unrecorded = self.service.send_email(
                event.event_id, accepted.attendee_id, "invitation", CONTENT,
            )
        self.assertEqual(
            (unknown.status, unrecorded.status), ("unknown", "sent"),
        )
        self.assertFalse(unknown.history_updated)
        self.assertFalse(unrecorded.history_updated)
        self.assertIn("Chưa xác nhận cập nhật lịch sử", unrecorded.message)
        self.assertNotIn("kỹ thuật", unrecorded.message)
        for person, result in ((original, unknown), (accepted, unrecorded)):
            self.assertEqual(
                self.service.get_log(result.email_log_id).status, "pending",
            )
            with self.assertRaises(EmailDuplicateError):
                self.service.send_email(
                    event.event_id, person.attendee_id, "invitation", CONTENT,
                )
        self.assertEqual(self.sender.send.call_count, 2)

    def test_pending_is_visible_and_blocks_parallel_send(self) -> None:
        event, attendee = self.event(), self.attendee()
        started, release = ThreadEvent(), ThreadEvent()

        def send(_address, _content):
            started.set()
            if not release.wait(10):
                raise TimeoutError("Kiểm thử chưa giải phóng sender giả.")
            return SMTPResult.ACCEPTED

        self.sender.send.side_effect = send
        params = (event.event_id, attendee.attendee_id, "invitation", CONTENT)
        with ThreadPoolExecutor(max_workers=1) as executor:
            first = executor.submit(self.service.send_email, *params)
            try:
                self.assertTrue(started.wait(8))
                logs = self.service.list_logs(event.event_id, status="pending")
                self.assertEqual(len(logs), 1)
                with self.assertRaises(EmailDuplicateError):
                    self.service.send_email(*params)
            finally:
                release.set()
            self.assertEqual(first.result(timeout=10).status, "sent")
        self.assertEqual(len(self.service.list_logs(event.event_id)), 1)
        self.sender.send.assert_called_once()
