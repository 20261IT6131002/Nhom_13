"""Truy vấn nhà tài trợ và khoản tài trợ trên connection của service."""

from contextlib import closing
from typing import Any

from event_manager.sponsorship import (
    Sponsor,
    SponsorInput,
    Sponsorship,
    SponsorshipInput,
    SponsorshipStatus,
    SponsorshipTotals,
)


SPONSOR_COLUMNS = (
    "sponsor_id, name, contact_person, email, phone, address, "
    "notes, is_active, created_at, updated_at"
)
SPONSORSHIP_COLUMNS = (
    "sponsorship_id, event_id, sponsor_id, amount, status, benefits, "
    "received_at, notes, created_at, updated_at"
)


def _sponsor(row: dict[str, Any]) -> Sponsor:
    return Sponsor(**{**row, "is_active": bool(row["is_active"])})


def _sponsorship(row: dict[str, Any]) -> Sponsorship:
    return Sponsorship(**{**row, "status": row["status"].lower()})


def _sponsor_values(data: SponsorInput) -> tuple[str | bool | None, ...]:
    return (
        data.name, data.contact_person, data.email, data.phone, data.address,
        data.notes, data.is_active,
    )


class SponsorRepository:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def list_sponsors(
        self, search: str, is_active: bool | None,
    ) -> list[Sponsor]:
        query = f"SELECT {SPONSOR_COLUMNS} FROM sponsors"
        conditions = []
        parameters: list[object] = []
        if search:
            pattern = search.replace("!", "!!").replace("%", "!%")
            pattern = "%" + pattern.replace("_", "!_") + "%"
            conditions.append(
                "(name LIKE %s ESCAPE '!' OR contact_person LIKE %s ESCAPE '!'"
                " OR email LIKE %s ESCAPE '!' OR phone LIKE %s ESCAPE '!')"
            )
            parameters.extend([pattern] * 4)
        if is_active is not None:
            conditions.append("is_active = %s")
            parameters.append(is_active)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY name, sponsor_id"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, tuple(parameters))
            return [_sponsor(row) for row in cursor.fetchall()]

    def get(
        self, sponsor_id: int, *, for_update: bool = False,
    ) -> Sponsor | None:
        query = f"SELECT {SPONSOR_COLUMNS} FROM sponsors WHERE sponsor_id = %s"
        if for_update:
            query += " FOR UPDATE"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, (sponsor_id,))
            row = cursor.fetchone()
            return _sponsor(row) if row is not None else None

    def create(self, data: SponsorInput) -> int:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "INSERT INTO sponsors "
                "(name, contact_person, email, phone, address, notes, "
                "is_active) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                _sponsor_values(data),
            )
            return int(cursor.lastrowid)

    def update(self, sponsor_id: int, data: SponsorInput) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "UPDATE sponsors SET name = %s, contact_person = %s, "
                "email = %s, phone = %s, address = %s, notes = %s, "
                "is_active = %s "
                "WHERE sponsor_id = %s",
                (*_sponsor_values(data), sponsor_id),
            )

    def delete(self, sponsor_id: int) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "DELETE FROM sponsors WHERE sponsor_id = %s", (sponsor_id,),
            )


class SponsorshipRepository:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def list_sponsorships(
        self, event_id: int | None, sponsor_id: int | None,
        status: SponsorshipStatus | None,
    ) -> list[Sponsorship]:
        query = f"SELECT {SPONSORSHIP_COLUMNS} FROM sponsorships"
        conditions = []
        parameters: list[object] = []
        for column, value in (
            ("event_id", event_id), ("sponsor_id", sponsor_id),
            ("status", status),
        ):
            if value is not None:
                conditions.append(f"{column} = %s")
                parameters.append(value)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY created_at DESC, sponsorship_id DESC"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, tuple(parameters))
            return [_sponsorship(row) for row in cursor.fetchall()]

    def get(
        self, sponsorship_id: int, *, for_update: bool = False,
    ) -> Sponsorship | None:
        query = (
            f"SELECT {SPONSORSHIP_COLUMNS} FROM sponsorships"
            " WHERE sponsorship_id = %s"
        )
        if for_update:
            query += " FOR UPDATE"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, (sponsorship_id,))
            row = cursor.fetchone()
            return _sponsorship(row) if row is not None else None

    def create(self, data: SponsorshipInput) -> int:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "INSERT INTO sponsorships "
                "(event_id, sponsor_id, amount, status, benefits, "
                "received_at, notes) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (data.event_id, data.sponsor_id, data.amount, data.status,
                 data.benefits, data.received_at, data.notes),
            )
            return int(cursor.lastrowid)

    def update(self, sponsorship_id: int, data: SponsorshipInput) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "UPDATE sponsorships SET event_id = %s, sponsor_id = %s, "
                "amount = %s, status = %s, benefits = %s, received_at = %s, "
                "notes = %s WHERE sponsorship_id = %s",
                (data.event_id, data.sponsor_id, data.amount, data.status,
                 data.benefits, data.received_at, data.notes, sponsorship_id),
            )

    def delete(self, sponsorship_id: int) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "DELETE FROM sponsorships WHERE sponsorship_id = %s",
                (sponsorship_id,),
            )

    def totals_for_event(self, event_id: int) -> SponsorshipTotals:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "SELECT COALESCE(SUM(amount), 0.00), "
                "COALESCE(SUM(CASE WHEN status = %s THEN amount END), 0.00) "
                "FROM sponsorships WHERE event_id = %s AND status IN (%s, %s)",
                ("received", event_id, "pledged", "received"),
            )
            committed, received = cursor.fetchone()
            return SponsorshipTotals(committed, received)
