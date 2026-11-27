"""Truy vấn đăng ký trên connection do service cung cấp."""

from contextlib import closing
from datetime import datetime
from typing import Any

from event_manager.registration import Registration, RegistrationStatus


REGISTRATION_COLUMNS = (
    "registration_id, event_id, attendee_id, status, registered_at, "
    "check_in_at, notes, updated_at"
)
SEAT_COUNTS_SQL = (
    "COALESCE(e.capacity_limit, v.capacity), "
    "(SELECT COUNT(*) FROM registrations r "
    " WHERE r.event_id = e.event_id AND r.status <> %s)"
)


class RegistrationRepository:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def list_registrations(
        self,
        event_id: int | None = None,
        attendee_id: int | None = None,
        status: RegistrationStatus | None = None,
    ) -> list[Registration]:
        conditions = []
        parameters = []
        for column, value in (
            ("event_id", event_id), ("attendee_id", attendee_id),
            ("status", status),
        ):
            if value is not None:
                conditions.append(f"{column} = %s")
                parameters.append(value)
        query = f"SELECT {REGISTRATION_COLUMNS} FROM registrations"
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY registered_at, registration_id"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, tuple(parameters))
            return [Registration(**row) for row in cursor.fetchall()]

    def _get_one(
        self, clause: str, parameters: tuple[int, ...], for_update: bool,
    ) -> Registration | None:
        query = (
            f"SELECT {REGISTRATION_COLUMNS} FROM registrations WHERE {clause}"
        )
        if for_update:
            query += " FOR UPDATE"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, parameters)
            row = cursor.fetchone()
            return Registration(**row) if row is not None else None

    def get(
        self, registration_id: int, for_update: bool = False,
        *, attendee_id: int | None = None,
    ) -> Registration | None:
        if attendee_id is not None:
            return self._get_one(
                "registration_id = %s AND attendee_id = %s",
                (registration_id, attendee_id), for_update,
            )
        return self._get_one(
            "registration_id = %s", (registration_id,), for_update,
        )

    def get_for_attendee(
        self, event_id: int, attendee_id: int, for_update: bool = False,
    ) -> Registration | None:
        return self._get_one(
            "event_id = %s AND attendee_id = %s",
            (event_id, attendee_id), for_update,
        )

    def count_checked_in(self, event_id: int) -> int:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM registrations WHERE event_id = %s "
                "AND status = %s AND check_in_at IS NOT NULL",
                (event_id, "attended"),
            )
            return int(cursor.fetchone()[0])

    def get_seat_counts(self, event_id: int) -> tuple[int, int] | None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                f"SELECT {SEAT_COUNTS_SQL} "
                "FROM events e JOIN venues v ON v.venue_id = e.venue_id "
                "WHERE e.event_id = %s",
                ("cancelled", event_id),
            )
            row = cursor.fetchone()
            return (int(row[0]), int(row[1])) if row is not None else None

    def create(
        self, event_id: int, attendee_id: int, registered_at: datetime,
        notes: str | None,
    ) -> int:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "INSERT INTO registrations "
                "(event_id, attendee_id, registered_at, notes) "
                "VALUES (%s, %s, %s, %s)",
                (event_id, attendee_id, registered_at, notes),
            )
            return int(cursor.lastrowid)

    def set_status(
        self, registration_id: int, status: RegistrationStatus,
        check_in_at: datetime | None = None,
    ) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "UPDATE registrations SET status = %s, check_in_at = %s "
                "WHERE registration_id = %s",
                (status, check_in_at, registration_id),
            )
