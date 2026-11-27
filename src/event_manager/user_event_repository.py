"""Các truy vấn sự kiện công khai và đăng ký cá nhân."""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from event_manager.event import EventStatus
from event_manager.registration import RegistrationStatus
from event_manager.registration_repository import SEAT_COUNTS_SQL


@dataclass(frozen=True, slots=True)
class PublicEvent:
    event_id: int
    title: str
    description: str | None
    start_at: datetime
    end_at: datetime
    venue_name: str
    venue_address: str
    capacity: int
    remaining: int
    registration_status: RegistrationStatus | None


@dataclass(frozen=True, slots=True)
class MyRegistration:
    registration_id: int
    event_id: int
    title: str
    start_at: datetime
    end_at: datetime
    venue_name: str
    venue_address: str
    event_status: EventStatus
    registration_status: RegistrationStatus
    registered_at: datetime
    check_in_at: datetime | None
    event_phase: str

    @property
    def is_current(self) -> bool:
        return self.registration_status == "registered" and self.event_phase in (
            "upcoming", "running",
        )

    @property
    def can_cancel(self) -> bool:
        return self.is_current and self.event_phase == "upcoming"


class UserEventRepository:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def public_events(
        self, attendee_id: int, now: datetime, *, event_id: int | None = None,
        search: str = "", until: datetime | None = None, limit: int | None = None,
    ) -> list[PublicEvent]:
        query = (
            "SELECT e.event_id, e.title, e.description, e.start_at, e.end_at, "
            f"v.name, v.address, {SEAT_COUNTS_SQL}, mine.status "
            "FROM events e JOIN venues v ON v.venue_id = e.venue_id "
            "LEFT JOIN registrations mine ON mine.event_id = e.event_id "
            "AND mine.attendee_id = %s "
            "WHERE e.status = %s AND e.start_at > %s"
        )
        params: list[object] = ["cancelled", attendee_id, "scheduled", now]
        if event_id is not None:
            query += " AND e.event_id = %s"
            params.append(event_id)
        if search:
            escaped = search.replace("!", "!!").replace("%", "!%").replace("_", "!_")
            query += " AND e.title LIKE %s ESCAPE '!'"
            params.append(f"%{escaped}%")
        if until is not None:
            query += " AND e.start_at <= %s"
            params.append(until)
        query += " ORDER BY e.start_at, e.event_id"
        if limit is not None:
            query += " LIMIT %s"
            params.append(limit)
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(query, tuple(params))
            return [
                PublicEvent(*fields, capacity, max(0, capacity - occupied), status)
                for *fields, capacity, occupied, status in cursor.fetchall()
            ]

    def registrations(
        self, attendee_id: int, now: datetime, registration_id: int | None = None,
    ) -> list[MyRegistration]:
        query = (
            "SELECT r.registration_id, e.event_id, e.title, e.start_at, e.end_at, "
            "v.name, v.address, e.status, r.status, r.registered_at, r.check_in_at, "
            "CASE WHEN e.status <> 'scheduled' THEN e.status "
            "WHEN e.start_at > %s THEN 'upcoming' "
            "WHEN e.end_at > %s THEN 'running' ELSE 'ended' END "
            "FROM registrations r JOIN events e ON e.event_id = r.event_id "
            "JOIN venues v ON v.venue_id = e.venue_id WHERE r.attendee_id = %s"
        )
        params: tuple[object, ...] = (now, now, attendee_id)
        if registration_id is not None:
            query += " AND r.registration_id = %s"
            params += (registration_id,)
        query += " ORDER BY e.start_at DESC, r.registration_id DESC"
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(query, params)
            return [MyRegistration(*row) for row in cursor.fetchall()]
