"""Cấu hình SMTP và gửi đúng một email qua kết nối TLS."""

from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage
from enum import Enum
import os
from pathlib import Path
import re
import smtplib
import ssl
from typing import Protocol

from dotenv import load_dotenv

from event_manager.config import ConfigurationError, DEFAULT_ENV_FILE
from event_manager.email_log import EmailContent


DOMAIN_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")


@dataclass(frozen=True, slots=True)
class SMTPConfig:
    host: str
    port: int
    from_email: str
    security: str
    username: str = field(default="", repr=False)
    password: str = field(default="", repr=False)
    timeout: int = 10


class SMTPResult(Enum):
    ACCEPTED = ""
    RECIPIENT_REFUSED = "Máy chủ SMTP từ chối người nhận."
    AUTH_FAILED = "Xác thực SMTP thất bại."
    TLS_FAILED = "Không thiết lập được kết nối TLS đã xác minh."
    CONNECTION_FAILED = "Không kết nối được máy chủ SMTP."
    REJECTED = "Máy chủ SMTP từ chối thư."
    UNKNOWN = "Chưa xác định được máy chủ SMTP đã nhận thư hay chưa."


class EmailSender(Protocol):
    def send(self, recipient: str, content: EmailContent) -> SMTPResult:
        """Gửi riêng một người nhận và trả trạng thái SMTP."""


def is_mailbox(value: str) -> bool:
    """Chấp nhận đúng một địa chỉ ASCII, không kèm tên hiển thị."""
    if (
        len(value) > 254 or not value.isascii() or not value.isprintable()
        or any(char.isspace() or char in ",;<>()" for char in value)
    ):
        return False
    try:
        address = Address(addr_spec=value)
    except (ValueError, HeaderParseError, IndexError):
        return False
    return (
        1 <= len(address.username) <= 64
        and address.addr_spec == value
        and all(DOMAIN_LABEL.fullmatch(label)
                for label in address.domain.split("."))
    )


def load_smtp_config(
    env_file: str | Path | None = None,
    environment: Mapping[str, str] | None = None,
) -> SMTPConfig:
    if environment is None:
        path = Path(env_file) if env_file is not None else DEFAULT_ENV_FILE
        load_dotenv(dotenv_path=path, override=False)
        values = os.environ
    else:
        values = environment

    host = values.get("SMTP_HOST", "").strip()
    from_email = values.get("EMAIL_FROM", "").strip()
    if not host or not from_email:
        raise ConfigurationError(
            "Chưa cấu hình SMTP. Cần SMTP_HOST và EMAIL_FROM."
        )
    if not is_mailbox(from_email):
        raise ConfigurationError(
            "EMAIL_FROM phải là một địa chỉ email hợp lệ."
        )
    security = values.get("SMTP_SECURITY", "").strip().lower()
    legacy_tls = values.get("SMTP_USE_TLS", "true").strip().lower()
    if not security and legacy_tls == "true":
        security = "starttls"
    if security not in ("starttls", "ssl"):
        raise ConfigurationError("SMTP_SECURITY phải là starttls hoặc ssl.")
    default_port = "465" if security == "ssl" else "587"
    try:
        port = int(values.get("SMTP_PORT", default_port))
    except ValueError:
        raise ConfigurationError(
            "SMTP_PORT phải là số nguyên hợp lệ."
        ) from None
    if not 1 <= port <= 65535:
        raise ConfigurationError("SMTP_PORT phải từ 1 đến 65535.")
    username = values.get("SMTP_USERNAME", "").strip()
    password = values.get("SMTP_PASSWORD", "")
    if bool(username) != bool(password):
        raise ConfigurationError(
            "SMTP_USERNAME và SMTP_PASSWORD phải được cấu hình cùng nhau."
        )
    return SMTPConfig(host, port, from_email, security, username, password)


class SMTPSender:
    def __init__(self, config: SMTPConfig) -> None:
        self._config = config

    def send(self, recipient: str, content: EmailContent) -> SMTPResult:
        config = self._config
        if not is_mailbox(recipient) or not is_mailbox(config.from_email):
            return SMTPResult.RECIPIENT_REFUSED
        if config.security not in ("starttls", "ssl"):
            return SMTPResult.TLS_FAILED
        message = EmailMessage()
        try:
            message["From"] = config.from_email
            message["To"] = recipient
            message["Subject"] = content.subject
            message.set_content(content.body, charset="utf-8")
        except (ValueError, TypeError):
            return SMTPResult.REJECTED

        client = None
        try:
            context = ssl.create_default_context()
            if config.security == "ssl":
                client = smtplib.SMTP_SSL(
                    config.host, config.port, context=context,
                    timeout=config.timeout,
                )
            else:
                client = smtplib.SMTP(
                    config.host, config.port, timeout=config.timeout,
                )
                client.starttls(context=context)
            if config.username:
                try:
                    client.login(config.username, config.password)
                except (smtplib.SMTPAuthenticationError,
                        smtplib.SMTPNotSupportedError):
                    return SMTPResult.AUTH_FAILED
        except (ssl.SSLError, smtplib.SMTPNotSupportedError):
            return SMTPResult.TLS_FAILED
        except OSError:
            return SMTPResult.CONNECTION_FAILED
        else:
            return self._deliver(client, message, recipient)
        finally:
            if client is not None:
                with suppress(OSError):
                    client.close()

    def _deliver(
        self, client: smtplib.SMTP, message: EmailMessage, recipient: str,
    ) -> SMTPResult:
        try:
            refused = client.send_message(
                message, from_addr=self._config.from_email,
                to_addrs=[recipient],
            )
        except smtplib.SMTPRecipientsRefused:
            return SMTPResult.RECIPIENT_REFUSED
        except smtplib.SMTPDataError as error:
            if 400 <= error.smtp_code <= 599:
                return SMTPResult.REJECTED
            return SMTPResult.UNKNOWN
        except (smtplib.SMTPSenderRefused, smtplib.SMTPHeloError):
            return SMTPResult.REJECTED
        except OSError:
            return SMTPResult.UNKNOWN
        return SMTPResult.RECIPIENT_REFUSED if refused else SMTPResult.ACCEPTED
