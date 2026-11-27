"""Truy vấn người tham dự trên connection do service cung cấp."""

from contextlib import closing
from typing import Any

from event_manager.attendee import Attendee, AttendeeInput


ATTENDEE_COLUMNS = (
    "attendee_id, full_name, email, phone, organization, notes, "
    "created_at, updated_at"
)


class AttendeeRepository:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def list_attendees(self, search: str = "") -> list[Attendee]:
        query = f"SELECT {ATTENDEE_COLUMNS} FROM attendees"
        parameters = ()
        if search:
            escaped = search.replace("!", "!!")
            escaped = escaped.replace("%", "!%").replace("_", "!_")
            query += (
                " WHERE full_name LIKE %s ESCAPE '!'"
                " OR email LIKE %s ESCAPE '!'"
                " OR phone LIKE %s ESCAPE '!'"
                " OR organization LIKE %s ESCAPE '!'"
                " OR notes LIKE %s ESCAPE '!'"
            )
            parameters = (f"%{escaped}%",) * 5
        query += " ORDER BY full_name, attendee_id"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, parameters)
            return [Attendee(**row) for row in cursor.fetchall()]

    def get(
        self, attendee_id: int, for_update: bool = False,
    ) -> Attendee | None:
        query = (
            f"SELECT {ATTENDEE_COLUMNS} FROM attendees WHERE attendee_id = %s"
        )
        if for_update:
            query += " FOR UPDATE"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, (attendee_id,))
            row = cursor.fetchone()
            return Attendee(**row) if row is not None else None

    def create(self, data: AttendeeInput) -> int:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "INSERT INTO attendees "
                "(full_name, email, phone, organization, notes) "
                "VALUES (%s, %s, %s, %s, %s)",
                (data.full_name, data.email, data.phone, data.organization,
                 data.notes),
            )
            return int(cursor.lastrowid)

    def update(self, attendee_id: int, data: AttendeeInput) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "UPDATE attendees SET full_name = %s, email = %s, phone = %s, "
                "organization = %s, notes = %s WHERE attendee_id = %s",
                (data.full_name, data.email, data.phone, data.organization,
                 data.notes, attendee_id),
            )

    def delete(self, attendee_id: int) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "DELETE FROM attendees WHERE attendee_id = %s", (attendee_id,)
            )

    def update_profile(
        self, attendee_id: int, full_name: str, phone: str | None,
    ) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "UPDATE attendees SET full_name = %s, phone = %s "
                "WHERE attendee_id = %s", (full_name, phone, attendee_id),
            )
