"""Đọc lịch sử email và ghi trạng thái qua transaction của service."""

from contextlib import closing
from datetime import datetime
from typing import Any, Literal

from event_manager.email_log import (
    EmailLog, EmailLogStatus, EmailRecipient, EmailType,
)


EMAIL_COLUMNS = (
    "email_log_id, event_id, attendee_id, email_type, recipient_email, "
    "subject, status, error_message, sent_at, created_at, updated_at"
)


class EmailLogRepository:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def list_logs(
        self, event_id: int | None = None, attendee_id: int | None = None,
        status: EmailLogStatus | None = None,
        email_type: EmailType | None = None,
    ) -> list[EmailLog]:
        sql = f"SELECT {EMAIL_COLUMNS} FROM email_logs"
        conditions = []
        parameters = []
        for column, value in (
            ("event_id", event_id), ("attendee_id", attendee_id),
            ("status", status), ("email_type", email_type),
        ):
            if value is not None:
                conditions.append(f"{column} = %s")
                parameters.append(value)
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY created_at DESC, email_log_id DESC"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(sql, tuple(parameters))
            return [EmailLog(**row) for row in cursor.fetchall()]

    def get(self, email_log_id: int) -> EmailLog | None:
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(
                f"SELECT {EMAIL_COLUMNS} FROM email_logs "
                "WHERE email_log_id = %s",
                (email_log_id,),
            )
            row = cursor.fetchone()
            return EmailLog(**row) if row is not None else None

    def list_recipients(
        self, event_id: int, email_type: EmailType,
    ) -> list[EmailRecipient]:
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(
                "SELECT a.attendee_id, a.full_name, a.email FROM attendees a "
                "LEFT JOIN registrations r ON r.attendee_id = a.attendee_id "
                "AND r.event_id = %s "
                "WHERE (r.status = %s OR (%s AND r.registration_id IS NULL)) "
                "AND NOT EXISTS ("
                "SELECT 1 FROM email_logs l WHERE l.event_id = %s "
                "AND l.attendee_id = a.attendee_id AND l.email_type = %s "
                "AND l.status IN (%s, %s)) "
                "ORDER BY a.full_name, a.attendee_id",
                (event_id, "registered", email_type == "invitation",
                 event_id, email_type, "pending", "sent"),
            )
            return [EmailRecipient(**row) for row in cursor.fetchall()]

    def has_blocking_log(
        self, event_id: int, attendee_id: int, email_type: EmailType,
    ) -> bool:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "SELECT 1 FROM email_logs WHERE event_id = %s "
                "AND attendee_id = %s AND email_type = %s "
                "AND status IN (%s, %s) LIMIT 1",
                (event_id, attendee_id, email_type, "pending", "sent"),
            )
            return cursor.fetchone() is not None

    def create_pending(
        self, event_id: int, attendee_id: int, email_type: EmailType,
        recipient_email: str, subject: str,
    ) -> int:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "INSERT INTO email_logs "
                "(event_id, attendee_id, email_type, recipient_email, "
                "subject) "
                "VALUES (%s, %s, %s, %s, %s)",
                (event_id, attendee_id, email_type, recipient_email, subject),
            )
            return int(cursor.lastrowid)

    def finish(
        self, email_log_id: int, status: Literal["sent", "failed"],
        sent_at: datetime | None, error_message: str | None,
    ) -> bool:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "UPDATE email_logs SET status = %s, sent_at = %s, "
                "error_message = %s WHERE email_log_id = %s AND status = %s",
                (status, sent_at, error_message, email_log_id, "pending"),
            )
            return cursor.rowcount == 1
