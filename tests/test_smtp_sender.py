"""Kiểm thử SMTP bằng mock, không mở socket."""

from email.message import EmailMessage
import smtplib
import ssl
import unittest
from unittest.mock import patch

from event_manager.config import ConfigurationError
from event_manager.email_log import EmailContent
from event_manager.smtp_sender import (
    SMTPConfig, SMTPResult, SMTPSender, is_mailbox, load_smtp_config,
)


RECIPIENT = "attendee@example.invalid"
FROM = "sender@example.invalid"
CONTENTS = EmailContent("Mời dự hội nghị", "Chào bạn,\nHẹn gặp tại Đà Nẵng.")


class SMTPTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = SMTPConfig(
            "smtp.example.invalid", 587, FROM, "starttls", "account",
            "test-secret",
        )
        self.smtp = self.enterContext(
            patch("event_manager.smtp_sender.smtplib.SMTP")
        )
        self.smtp_ssl = self.enterContext(
            patch("event_manager.smtp_sender.smtplib.SMTP_SSL")
        )
        self.client = self.smtp.return_value
        self.client.send_message.return_value = {}

    def test_configuration_validates_missing_and_invalid_values(self) -> None:
        with self.assertRaisesRegex(ConfigurationError, "Chưa cấu hình SMTP"):
            load_smtp_config(environment={})
        values = {"SMTP_HOST": self.config.host, "EMAIL_FROM": FROM}
        for changes in (
            {"EMAIL_FROM": "a@@b"}, {"SMTP_PORT": "bad"},
            {"SMTP_PORT": "0"}, {"SMTP_SECURITY": "none"},
            {"SMTP_USE_TLS": "false"}, {"SMTP_USERNAME": "account"},
        ):
            with self.subTest(changes=changes), self.assertRaises(
                ConfigurationError
            ):
                load_smtp_config(environment={**values, **changes})
        config = load_smtp_config(environment={
            **values, "SMTP_SECURITY": "ssl",
            "SMTP_USERNAME": "account", "SMTP_PASSWORD": "test-secret",
        })
        self.assertEqual((config.security, config.port), ("ssl", 465))
        self.assertNotIn(config.password, repr(config))
        config = load_smtp_config(environment=values)
        self.assertEqual(config.security, "starttls")

    def test_invalid_mailbox_and_injected_header_do_not_connect(self) -> None:
        for invalid in (
            "a@@b", "a@", "a", "a@bad..example", "a@bad/",
            "Người nhận <a@example.invalid>",
            "a@example.invalid,b@example.invalid",
            "a@example.invalid\r\nBcc: b@example.invalid",
            "tên@example.invalid", "a" * 65 + "@example.invalid",
        ):
            with self.subTest(value=invalid):
                self.assertFalse(is_mailbox(invalid))
                result = SMTPSender(self.config).send(invalid, CONTENTS)
                self.assertEqual(result, SMTPResult.RECIPIENT_REFUSED)
        injected = EmailContent(
            "Họp\r\nBcc: other@example.invalid", "Nội dung",
        )
        result = SMTPSender(self.config).send(RECIPIENT, injected)
        self.assertEqual(result, SMTPResult.REJECTED)
        self.smtp.assert_not_called()
        self.smtp_ssl.assert_not_called()

    def test_starttls_verifies_server_and_sends_unicode(self) -> None:
        self.client.close.side_effect = OSError("Lỗi đóng socket")
        result = SMTPSender(self.config).send(RECIPIENT, CONTENTS)
        self.assertEqual(result, SMTPResult.ACCEPTED)
        order = [call[0] for call in self.client.method_calls]
        self.assertEqual(order, ["starttls", "login", "send_message", "close"])
        context = self.client.starttls.call_args.kwargs["context"]
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.smtp.assert_called_once_with(
            self.config.host, 587, timeout=self.config.timeout,
        )
        message, = self.client.send_message.call_args.args
        self.assertIsInstance(message, EmailMessage)
        self.assertEqual(str(message["Subject"]), CONTENTS.subject)
        self.assertEqual(message.get_content().strip(), CONTENTS.body)
        self.assertEqual(str(message["To"]), RECIPIENT)
        self.assertIsNone(message["Bcc"])
        self.assertEqual(
            self.client.send_message.call_args.kwargs["to_addrs"], [RECIPIENT],
        )

    def test_implicit_tls_uses_verified_context_without_starttls(self) -> None:
        self.smtp_ssl.return_value.send_message.return_value = {}
        config = SMTPConfig(self.config.host, 465, FROM, "ssl")
        self.assertEqual(
            SMTPSender(config).send(RECIPIENT, CONTENTS), SMTPResult.ACCEPTED,
        )
        context = self.smtp_ssl.call_args.kwargs["context"]
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.smtp.assert_not_called()
        self.smtp_ssl.return_value.starttls.assert_not_called()
        self.smtp_ssl.return_value.login.assert_not_called()
        self.smtp_ssl.return_value.close.assert_called_once()

    def test_auth_and_tls_failure_close_without_sending(self) -> None:
        self.client.login.side_effect = smtplib.SMTPAuthenticationError(
            535, b"test-secret",
        )
        result = SMTPSender(self.config).send(RECIPIENT, CONTENTS)
        self.assertEqual(result, SMTPResult.AUTH_FAILED)
        self.client.close.assert_called_once()
        self.client.send_message.assert_not_called()

        self.client.reset_mock()
        self.client.starttls.side_effect = ssl.SSLCertVerificationError(
            "smtp.example.invalid",
        )
        result = SMTPSender(self.config).send(RECIPIENT, CONTENTS)
        self.assertEqual(result, SMTPResult.TLS_FAILED)
        self.client.login.assert_not_called()
        self.client.send_message.assert_not_called()
        self.client.close.assert_called_once()

    def test_refusal_timeout_and_disconnect_do_not_retry(self) -> None:
        for error, expected in (
            (smtplib.SMTPRecipientsRefused({RECIPIENT: (550, b"internal")}),
             SMTPResult.RECIPIENT_REFUSED),
            (smtplib.SMTPDataError(554, b"internal"), SMTPResult.REJECTED),
            (smtplib.SMTPServerDisconnected("internal"), SMTPResult.UNKNOWN),
            (TimeoutError("internal"), SMTPResult.UNKNOWN),
        ):
            with self.subTest(error=type(error)):
                self.client.reset_mock()
                self.client.send_message.side_effect = error
                result = SMTPSender(self.config).send(RECIPIENT, CONTENTS)
                self.assertEqual(result, expected)
                self.assertNotIn("internal", expected.value)
                self.client.send_message.assert_called_once()
                self.client.close.assert_called_once()
        self.smtp.side_effect = TimeoutError("smtp.example.invalid")
        self.client.reset_mock()
        result = SMTPSender(self.config).send(RECIPIENT, CONTENTS)
        self.assertEqual(result, SMTPResult.CONNECTION_FAILED)
        self.client.send_message.assert_not_called()
