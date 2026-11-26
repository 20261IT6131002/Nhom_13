"""Chốt chặn SMTP thật dùng chung cho các chương trình kiểm thử."""

from contextlib import contextmanager
from collections.abc import Callable, Iterator
import smtplib
from unittest.mock import patch


SMTP_BLOCKED = "Đã chặn SMTP thật trong bộ kiểm thử."


@contextmanager
def block_real_smtp() -> Iterator[Callable[[], bool]]:
    with (
        patch.object(
            smtplib.SMTP, "connect", side_effect=AssertionError(SMTP_BLOCKED),
        ) as connect,
        patch(
            "event_manager.smtp_sender.load_dotenv",
            side_effect=AssertionError(SMTP_BLOCKED),
        ) as load_config,
    ):
        yield lambda: connect.called or load_config.called
