"""Kiểm thử điều phối gửi email với DB và sender giả."""

from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from event_manager.config import ConfigurationError
from event_manager.database import DatabaseClient, DatabaseOperationError
from event_manager.email_log import (
    EmailContent, EmailDuplicateError, EmailValidationError,
)
from event_manager.email_service import EmailService
from event_manager.event import Event
from event_manager.smtp_sender import EmailSender, SMTPResult, load_smtp_config


NOW = datetime(2099, 5, 10, 8)
START = NOW + timedelta(hours=1)
ADDRESS = "attendee@example.invalid"
CONTENTS = EmailContent(" Nhắc lịch họp ", "Chào bạn!\nHẹn gặp lại.")


class EmailServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.database = MagicMock(spec=DatabaseClient)
        self.sender = Mock(spec=EmailSender)
        self.sender.send.return_value = SMTPResult.ACCEPTED
        self.service = EmailService(
            self.database, self.sender, clock=lambda: NOW,
        )
        event = Event(
            3, 4, "Hội nghị", None, START, START + timedelta(hours=2),
            None, Decimal("0.00"), "scheduled", NOW, NOW,
        )
        self.events = self.repo("EventRepository")
        self.events.get.return_value = event
        self.attendees = self.repo("AttendeeRepository")
        self.attendees.get.return_value = SimpleNamespace(email=ADDRESS)
        self.registrations = self.repo("RegistrationRepository")
        self.registrations.get_for_attendee.return_value = None
        self.logs = self.repo("EmailLogRepository")
        self.logs.has_blocking_log.return_value = False
        self.logs.create_pending.return_value = 9
        self.logs.finish.return_value = True

    def repo(self, name: str) -> Mock:
        return self.enterContext(
            patch(f"event_manager.email_service.{name}")
        ).return_value

    def test_invalid_content_is_rejected_before_database_or_smtp(self) -> None:
        fields = (
            {"subject": ""}, {"subject": "x" * 256},
            {"subject": "A\r\nBcc: other@example.invalid"},
            {"subject": "A\x00B"}, {"subject": "   "},
            {"body": " \n"}, {"body": "\ud800"},
        )
        for changes in fields:
            with self.subTest(changes=repr(changes)), self.assertRaises(
                EmailValidationError
            ):
                self.service.send_email(
                    3, 5, "invitation", replace(CONTENTS, **changes),
                )
        for ids in ([], [5, True], [0]):
            with self.assertRaises(EmailValidationError):
                self.service.send_batch(3, ids, "invitation", CONTENTS)
        self.database.transaction.assert_not_called()
        self.sender.send.assert_not_called()

    def test_missing_smtp_configuration_prevents_writing_pending(self) -> None:
        error_module = "event_manager.email_service.load_smtp_config"
        service = EmailService(self.database, clock=lambda: NOW)
        with patch(
            error_module, side_effect=lambda: load_smtp_config(environment={}),
        ):
            with self.assertRaisesRegex(ConfigurationError, "Chưa cấu hình"):
                service.send_email(3, 5, "invitation", CONTENTS)
        self.database.transaction.assert_not_called()

    def test_legacy_invalid_address_and_duplicates_do_not_send(self) -> None:
        self.attendees.get.return_value.email = "a@@example.invalid"
        with self.assertRaises(EmailValidationError):
            self.service.send_email(3, 5, "invitation", CONTENTS)
        self.attendees.get.return_value.email = ADDRESS
        self.logs.has_blocking_log.return_value = True
        with self.assertRaises(EmailDuplicateError):
            self.service.send_email(3, 5, "invitation", CONTENTS)
        self.logs.create_pending.assert_not_called()
        self.sender.send.assert_not_called()

    def test_smtp_called_after_pending_transaction_closes(self) -> None:
        transaction = self.database.transaction.return_value

        def accept(address, content):
            transaction.__exit__.assert_called_once_with(None, None, None)
            self.logs.create_pending.assert_called_once_with(
                3, 5, "invitation", ADDRESS, "Nhắc lịch họp",
            )
            self.assertEqual(address, ADDRESS)
            expected = replace(CONTENTS, subject="Nhắc lịch họp")
            self.assertEqual(content, expected)
            return SMTPResult.ACCEPTED

        self.sender.send.side_effect = accept
        result = self.service.send_email(3, 5, "invitation", CONTENTS)
        self.assertEqual(result.status, "sent")
        self.assertTrue(result.history_updated)
        self.events.get.assert_called_once_with(3, for_update=True)
        self.logs.finish.assert_called_once_with(9, "sent", NOW, None)
        self.assertEqual(self.database.transaction.call_count, 2)

    def test_commit_failure_before_smtp_prevents_delivery(self) -> None:
        self.database.transaction.return_value.__exit__.side_effect = (
            DatabaseOperationError("Lỗi commit")
        )
        with self.assertRaises(DatabaseOperationError):
            self.service.send_email(3, 5, "invitation", CONTENTS)
        self.logs.create_pending.assert_called_once()
        self.sender.send.assert_not_called()

    def test_unexpected_sender_failure_keeps_pending(self) -> None:
        self.sender.send.side_effect = RuntimeError("token=secret-test")
        result = self.service.send_email(3, 5, "invitation", CONTENTS)
        self.assertEqual(result.status, "unknown")
        self.assertFalse(result.history_updated)
        self.assertNotIn("secret-test", result.message)
        self.sender.send.assert_called_once()
        self.logs.finish.assert_not_called()
