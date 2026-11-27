"""Truy vấn tài khoản trên kết nối do service quản lý."""

from contextlib import closing
from dataclasses import dataclass, field
from typing import Any

from mysql.connector.errors import ProgrammingError

from event_manager.account import Account, AccountRole


PROFILE_QUERY = (
    "SELECT a.account_id, a.username, a.email, a.role, a.is_active, "
    "a.attendee_id, COALESCE(t.full_name, a.display_name) AS full_name, "
    "t.phone, a.created_at, a.updated_at FROM accounts a "
    "LEFT JOIN attendees t ON t.attendee_id = a.attendee_id"
)
CREDENTIAL_QUERY = (
    "SELECT account_id, role, is_active, attendee_id, auth_version, "
    "password_hash FROM accounts"
)


@dataclass(frozen=True, slots=True)
class AccountCredentials:
    account_id: int
    role: AccountRole
    is_active: bool
    attendee_id: int | None
    auth_version: int
    password_hash: str = field(repr=False)


def _profile(row: dict) -> Account:
    row["is_active"] = bool(row["is_active"])
    return Account(**row)


class AccountRepository:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def get(self, account_id: int) -> Account | None:
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(
                PROFILE_QUERY + " WHERE a.account_id = %s", (account_id,),
            )
            row = cursor.fetchone()
            return _profile(row) if row else None

    def list_accounts(
        self, search: str, role: AccountRole | None, is_active: bool | None,
    ) -> list[Account]:
        conditions = []
        params = []
        if search:
            escaped = search.replace("!", "!!").replace("%", "!%")
            pattern = f"%{escaped.replace('_', '!_')}%"
            conditions.append(
                "(CONVERT(a.username USING utf8mb4) LIKE %s ESCAPE '!' "
                "OR a.email LIKE %s ESCAPE '!' "
                "OR COALESCE(t.full_name, a.display_name) LIKE %s ESCAPE '!')"
            )
            params.extend([pattern] * 3)
        if role is not None:
            conditions.append("a.role = %s")
            params.append(role)
        if is_active is not None:
            conditions.append("a.is_active = %s")
            params.append(is_active)
        query = PROFILE_QUERY
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY a.username, a.account_id"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, tuple(params))
            return [_profile(row) for row in cursor.fetchall()]

    def credentials(
        self, account_id: int, *, for_update: bool = False,
    ) -> AccountCredentials | None:
        return self._credentials("account_id = %s", account_id, for_update)

    def find_login(self, identifier: str) -> AccountCredentials | None:
        field_name = "email" if "@" in identifier else "username"
        return self._credentials(f"{field_name} = %s", identifier, False)

    def _credentials(
        self, clause: str, value: int | str, for_update: bool,
    ) -> AccountCredentials | None:
        query = f"{CREDENTIAL_QUERY} WHERE {clause}"
        if for_update:
            query += " FOR UPDATE"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, (value,))
            row = cursor.fetchone()
            return AccountCredentials(**row) if row else None

    def create(
        self, username: str, email: str, password_hash: str, *,
        role: AccountRole, attendee_id: int | None,
        display_name: str | None,
    ) -> int:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "INSERT INTO accounts (username, email, password_hash, role, "
                "attendee_id, display_name) VALUES (%s, %s, %s, %s, %s, %s)",
                (
                    username, email, password_hash, role, attendee_id,
                    display_name,
                ),
            )
            return int(cursor.lastrowid)

    def set_password(self, account_id: int, password_hash: str) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "UPDATE accounts SET password_hash = %s, "
                "auth_version = auth_version + 1 WHERE account_id = %s",
                (password_hash, account_id),
            )

    def set_active(self, account_id: int, is_active: bool) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "UPDATE accounts SET is_active = %s, "
                "auth_version = auth_version + 1 WHERE account_id = %s",
                (is_active, account_id),
            )

    def set_display_name(self, account_id: int, full_name: str) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "UPDATE accounts SET display_name = %s WHERE account_id = %s",
                (full_name, account_id),
            )

    def has_admin(
        self, *, active_only: bool = False, for_update: bool = True,
    ) -> bool:
        query = "SELECT account_id FROM accounts WHERE role = %s"
        if active_only:
            query += " AND is_active = TRUE"
        query += " LIMIT 1"
        if for_update:
            query += " FOR UPDATE"
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(query, ("admin",))
            return cursor.fetchone() is not None

    def acquire_admin_lock(self) -> bool:
        # Khóa được giải phóng khi kết nối đóng sau commit hoặc rollback.
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "SELECT GET_LOCK(CONCAT(DATABASE(), ':accounts_admin'), %s)",
                (5,),
            )
            return cursor.fetchone() == (1,)

    def attendee_is_linked(self, attendee_id: int) -> bool:
        with closing(self._connection.cursor()) as cursor:
            try:
                cursor.execute(
                    "SELECT account_id FROM accounts "
                    "WHERE attendee_id = %s FOR UPDATE", (attendee_id,),
                )
            except ProgrammingError as error:
                if error.errno != 1146:
                    raise
                # Bản desktop hiện tại còn hỗ trợ database trước migration.
                return False
            return cursor.fetchone() is not None
