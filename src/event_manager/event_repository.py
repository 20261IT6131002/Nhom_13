"""Truy vấn sự kiện trên connection do service cung cấp."""

from contextlib import closing
from datetime import datetime
from typing import Any

from event_manager.event import Event, EventInput, EventStatus


EVENT_COLUMNS = (
    "event_id, venue_id, title, description, start_at, end_at, "
    "capacity_limit, budget, status, created_at, updated_at"
)


class EventRepository:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def list_events(
        self, search: str = "", status: EventStatus | None = None,
    ) -> list[Event]:
        conditions = []
        parameters: list[object] = []
        if search:
            escaped = search.replace("!", "!!")
            escaped = escaped.replace("%", "!%").replace("_", "!_")
            conditions.append("title LIKE %s ESCAPE '!'")
            parameters.append(f"%{escaped}%")
        if status is not None:
            conditions.append("status = %s")
            parameters.append(status)
        query = f"SELECT {EVENT_COLUMNS} FROM events"
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY start_at, event_id"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, tuple(parameters))
            return [Event(**row) for row in cursor.fetchall()]

    def get(self, event_id: int, for_update: bool = False) -> Event | None:
        query = f"SELECT {EVENT_COLUMNS} FROM events WHERE event_id = %s"
        if for_update:
            query += " FOR UPDATE"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, (event_id,))
            row = cursor.fetchone()
            return Event(**row) if row is not None else None

    def has_schedule_conflict(
        self,
        venue_id: int,
        start_at: datetime,
        end_at: datetime,
        exclude_event_id: int | None = None,
    ) -> bool:
        query = (
            "SELECT event_id FROM events "
            "WHERE venue_id = %s AND status = %s "
            "AND start_at < %s AND end_at > %s"
        )
        parameters: tuple[object, ...] = (
            venue_id, "scheduled", end_at, start_at,
        )
        if exclude_event_id is not None:
            query += " AND event_id <> %s"
            parameters += (exclude_event_id,)
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(query + " LIMIT 1 FOR UPDATE", parameters)
            return cursor.fetchone() is not None

    def count_active_registrations(self, event_id: int) -> int:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "SELECT registration_id FROM registrations "
                "WHERE event_id = %s AND status <> %s "
                "ORDER BY registration_id FOR UPDATE",
                (event_id, "cancelled"),
            )
            return len(cursor.fetchall())

    def create(self, data: EventInput, status: EventStatus) -> int:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "INSERT INTO events (venue_id, title, description, start_at, "
                "end_at, capacity_limit, budget, status) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (data.venue_id, data.title, data.description, data.start_at,
                 data.end_at, data.capacity_limit, data.budget, status),
            )
            return int(cursor.lastrowid)

    def update(self, event_id: int, data: EventInput) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "UPDATE events SET venue_id = %s, title = %s, "
                "description = %s, start_at = %s, end_at = %s, "
                "capacity_limit = %s, budget = %s WHERE event_id = %s",
                (data.venue_id, data.title, data.description, data.start_at,
                 data.end_at, data.capacity_limit, data.budget, event_id),
            )

    def set_status(self, event_id: int, status: EventStatus) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "UPDATE events SET status = %s WHERE event_id = %s",
                (status, event_id),
            )

    def delete(self, event_id: int) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "DELETE FROM events WHERE event_id = %s", (event_id,)
            )
