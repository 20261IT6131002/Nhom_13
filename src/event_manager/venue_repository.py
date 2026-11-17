"""Truy vấn địa điểm trên connection do service cung cấp."""

from contextlib import closing
from typing import Any

from event_manager.venue import Venue, VenueInput


VENUE_COLUMNS = (
    "venue_id, name, address, capacity, contact_phone, description, "
    "is_active, created_at, updated_at"
)


def _to_venue(row: dict[str, Any]) -> Venue:
    return Venue(**{**row, "is_active": bool(row["is_active"])})


class VenueRepository:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def list_venues(
        self, search: str = "", is_active: bool | None = None,
    ) -> list[Venue]:
        conditions = []
        parameters: list[object] = []
        if search:
            escaped = search.replace("!", "!!")
            escaped = escaped.replace("%", "!%").replace("_", "!_")
            pattern = f"%{escaped}%"
            conditions.append(
                "(name LIKE %s ESCAPE '!' OR address LIKE %s ESCAPE '!')"
            )
            parameters.extend((pattern, pattern))
        if is_active is not None:
            conditions.append("is_active = %s")
            parameters.append(is_active)
        query = f"SELECT {VENUE_COLUMNS} FROM venues"
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY name, venue_id"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, tuple(parameters))
            return [_to_venue(row) for row in cursor.fetchall()]

    def get(self, venue_id: int, for_update: bool = False) -> Venue | None:
        query = f"SELECT {VENUE_COLUMNS} FROM venues WHERE venue_id = %s"
        if for_update:
            query += " FOR UPDATE"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, (venue_id,))
            row = cursor.fetchone()
            return _to_venue(row) if row is not None else None

    def create(self, data: VenueInput) -> int:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "INSERT INTO venues "
                "(name, address, capacity, contact_phone, description) "
                "VALUES (%s, %s, %s, %s, %s)",
                (data.name, data.address, data.capacity,
                 data.contact_phone, data.description),
            )
            return int(cursor.lastrowid)

    def update(self, venue_id: int, data: VenueInput) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "UPDATE venues SET name = %s, address = %s, capacity = %s, "
                "contact_phone = %s, description = %s WHERE venue_id = %s",
                (data.name, data.address, data.capacity,
                 data.contact_phone, data.description, venue_id),
            )

    def set_active(self, venue_id: int, is_active: bool) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "UPDATE venues SET is_active = %s WHERE venue_id = %s",
                (is_active, venue_id),
            )

    def has_events(self, venue_id: int) -> bool:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "SELECT event_id FROM events WHERE venue_id = %s "
                "LIMIT 1 FOR UPDATE",
                (venue_id,),
            )
            return cursor.fetchone() is not None

    def delete(self, venue_id: int) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "DELETE FROM venues WHERE venue_id = %s", (venue_id,),
            )

    def capacity_requirements(self, venue_id: int) -> list[tuple[int, int]]:
        """Khóa sự kiện và đăng ký trước khi service xét giảm sức chứa."""
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(
                "SELECT event_id, capacity_limit FROM events "
                "WHERE venue_id = %s AND status IN (%s, %s) "
                "ORDER BY event_id FOR UPDATE",
                (venue_id, "draft", "scheduled"),
            )
            events = cursor.fetchall()
            requirements = []
            for event in events:
                cursor.execute(
                    "SELECT registration_id FROM registrations "
                    "WHERE event_id = %s AND status <> %s "
                    "ORDER BY registration_id FOR UPDATE",
                    (event["event_id"], "cancelled"),
                )
                registrations = cursor.fetchall()
                requirements.append(
                    (event["capacity_limit"] or 0, len(registrations))
                )
            return requirements
