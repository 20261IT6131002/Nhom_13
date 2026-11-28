"""Dữ liệu tổng hợp cho database test và dọn theo phạm vi từng lượt."""

from contextlib import closing
from datetime import timedelta
from decimal import Decimal
from random import Random
import re
from secrets import token_hex, token_urlsafe

from event_manager.database import EXPECTED_TABLE_NAMES
from event_manager.passwords import hash_password
from mysql_support import TestDatabaseSafetyError


SIZES = {
    "small": (10, 20, 200, 500, 100, 100, 20, 40, 200),
    "medium": (30, 100, 1000, 5000, 500, 500, 50, 250, 1000),
    "large": (100, 500, 5000, 25000, 2500, 2500, 200, 1000, 5000),
}
PARENTS = {
    "accounts": ("account_id", "username"),
    "attendees": ("attendee_id", "full_name"),
    "events": ("event_id", "title"),
    "venues": ("venue_id", "name"),
    "expense_categories": ("category_id", "name"),
    "sponsors": ("sponsor_id", "name"),
}
CHILDREN = {
    "email_logs": ("email_log_id", "attendees", "attendee_id"),
    "registrations": ("registration_id", "attendees", "attendee_id"),
    "expenses": ("expense_id", "expense_categories", "category_id"),
    "sponsorships": ("sponsorship_id", "sponsors", "sponsor_id"),
}


def counts(database):
    with database.connection() as connection, closing(connection.cursor()) as cursor:
        result = {}
        for table in sorted(EXPECTED_TABLE_NAMES):
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            result[table] = cursor.fetchone()[0]
        return result


def _owned(cursor, prefix):
    owned = {}
    params = (len(prefix), prefix)
    for table, (key, column) in PARENTS.items():
        cursor.execute(
            f"SELECT {key} FROM {table} WHERE LEFT({column}, %s) = %s",
            params,
        )
        owned[table] = [row[0] for row in cursor.fetchall()]
    for table, (key, parent, foreign_key) in CHILDREN.items():
        _, label = PARENTS[parent]
        cursor.execute(
            f"SELECT x.{key} FROM {table} x JOIN events e USING (event_id) "
            f"JOIN {parent} p ON p.{foreign_key}=x.{foreign_key} "
            f"WHERE LEFT(e.title, %s) = %s AND LEFT(p.{label}, %s) = %s",
            params * 2,
        )
        owned[table] = [row[0] for row in cursor.fetchall()]
    return owned


def cleanup(database, run_id):
    if not re.fullmatch("[0-9a-f]{16}", run_id):
        raise ValueError("Run ID phải có 16 ký tự hex thường.")
    with database.transaction() as connection, closing(connection.cursor()) as cursor:
        fixture = _owned(cursor, f"pb{run_id}_")
        order = (*CHILDREN, *PARENTS)
        for table in order:
            key = (CHILDREN.get(table) or PARENTS[table])[0]
            ids = fixture[table]
            for start in range(0, len(ids), 500):
                batch = ids[start:start + 500]
                placeholders = ", ".join(["%s"] * len(batch))
                cursor.execute(
                    f"DELETE FROM {table} WHERE {key} IN ({placeholders})",
                    tuple(batch),
                )
        if any(_owned(cursor, f"pb{run_id}_").values()):
            raise TestDatabaseSafetyError("Vẫn còn dữ liệu của lượt benchmark.")
    return {table: len(ids) for table, ids in fixture.items()}


class Fixture:
    def __init__(self, database, size, seed, anchor):
        if not database.inspect().has_expected_tables:
            raise TestDatabaseSafetyError("Schema test phải có đúng 10 bảng.")
        if any(counts(database).values()):
            raise TestDatabaseSafetyError("Benchmark chỉ chạy trên database test trống.")
        self.database = database
        self.size = size
        self.run_id = token_hex(8)
        self.prefix = f"pb{self.run_id}_"
        self.password = token_urlsafe(24)
        self.random = Random(seed)
        self.anchor = anchor

    def name(self, label, number):
        return f"{self.prefix}{label}{number:05}"

    def email(self, index):
        return self.name("usr", index) + "@example.invalid"

    @staticmethod
    def _insert(cursor, table, columns, rows):
        params = ", ".join(["%s"] * len(columns))
        statement = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({params})"
        for start in range(0, len(rows), 500):
            cursor.executemany(statement, rows[start:start + 500])

    def _parent(self, cursor, table, columns, rows):
        self._insert(cursor, table, columns, rows)
        key, label = PARENTS[table]
        cursor.execute(
            f"SELECT {key} FROM {table} WHERE LEFT({label}, %s) = %s ORDER BY {label}",
            (len(self.prefix), self.prefix),
        )
        return [row[0] for row in cursor.fetchall()]

    def seed(self):
        nv, ne, na, nr, nu, nx, ns, nsp, nl = SIZES[self.size]
        now = self.anchor
        hashed = hash_password(self.password)
        with self.database.transaction() as conn, closing(conn.cursor()) as cur:
            self.venues = self._parent(cur, "venues", ("name", "address", "capacity", "is_active"), [
                (self.name("venue", i), "Địa chỉ kiểm thử", 250, int(i < 7 or i % 7 != 0))
                for i in range(nv)
            ])
            active_venues = [identity for i, identity in enumerate(self.venues)
                             if i < 7 or i % 7 != 0]
            schedule = []
            for i in range(ne):
                status = "scheduled" if i < 7 else (
                    "scheduled", "scheduled", "completed", "cancelled", "draft",
                )[i % 5]
                offset = -i - 2 if status == "completed" or (i >= 7 and i % 5 == 1) else i + 2
                start = now + timedelta(days=offset)
                if i == 1:
                    start = now - timedelta(minutes=5)
                limit = {2: 1, 5: 4, 6: 4}.get(i)
                schedule.append((
                    active_venues[i % len(active_venues)], self.name("evt", i),
                    start, start + timedelta(hours=1), limit,
                    Decimal(1000 + i), status,
                ))
            self.events = self._parent(cur, "events", (
                "venue_id", "title", "start_at", "end_at", "capacity_limit", "budget", "status",
            ), schedule)
            self.attendees = self._parent(cur, "attendees", ("full_name", "email"), [
                (self.name("att", i), self.email(i)) for i in range(na)
            ])
            self.accounts = self._parent(cur, "accounts", (
                "username", "email", "password_hash", "role", "attendee_id", "display_name", "is_active",
            ), [
                (self.prefix + "admin", self.prefix + "admin@example.invalid", hashed,
                 "admin", None, "Admin benchmark", 1),
                *((self.name("usr", i), self.email(i), hashed, "user", attendee, None,
                   int(i < 12 or i % 17 != 0))
                  for i, attendee in enumerate(self.attendees[:nu])),
            ])
            categories = self._parent(cur, "expense_categories", ("name", "is_active"), [
                (self.name("category", i), int(i != 9)) for i in range(10)
            ])
            self.sponsors = self._parent(cur, "sponsors", ("name", "is_active"), [
                (self.name("sponsor", i), int(i == 0 or i % 11 != 0)) for i in range(ns)
            ])
            eligible = [i for i in range(7, ne) if schedule[i][-1] != "draft"]
            pairs = [(5, j) for j in range(3)] + [(6, j) for j in range(4)]
            pairs += [(eligible[0], 0)]
            for n in range(nr - len(pairs)):
                slot, stripe = n % len(eligible), n // len(eligible)
                i = eligible[slot]
                pairs.append((i, (i * 11 + stripe) % (na - 1) + 1))
            bookings, letters = [], []
            for i, j in pairs:
                start, _, _, _, status = schedule[i][2:]
                history = start < now or status == "cancelled"
                state = self.random.choice(
                    ("registered", "attended", "absent", "cancelled")
                    if history and start < now else ("registered", "registered", "cancelled"),
                )
                if i in (5, 6):
                    state = "registered"
                bookings.append((self.events[i], self.attendees[j], state,
                                 start - timedelta(days=1), start if state == "attended" else None))
                if len(letters) < nl:
                    mail = self.random.choice(("sent", "pending", "failed"))
                    letters.append((self.events[i], self.attendees[j], "invitation",
                                    self.email(j), "Thông báo benchmark", mail,
                                    start - timedelta(hours=12) if mail == "sent" else None,
                                    "Lỗi giả lập" if mail == "failed" else None,
                                    start - timedelta(hours=12)))
            self._insert(cur, "registrations", (
                "event_id", "attendee_id", "status", "registered_at", "check_in_at",
            ), bookings)
            finance_events = [*eligible, 0]
            self._insert(cur, "expenses", ("event_id", "category_id", "description", "amount", "expense_date"), [
                (self.events[finance_events[i % len(finance_events)]], categories[i % 9],
                 "Khoản chi benchmark", Decimal(1000 + i) / 100, now.date())
                for i in range(nx)
            ])
            funding = []
            for i in range(nsp):
                slot, stripe = i % len(finance_events), i // len(finance_events)
                state = ("pledged", "received", "cancelled")[i % 3]
                funding.append((self.events[finance_events[slot]],
                                self.sponsors[(slot + stripe) % ns],
                                Decimal(2000 + i) / 100, state,
                                now if state == "received" else None))
            self._insert(cur, "sponsorships", ("event_id", "sponsor_id", "amount", "status", "received_at"), funding)
            self._insert(cur, "email_logs", (
                "event_id", "attendee_id", "email_type", "recipient_email", "subject",
                "status", "sent_at", "error_message", "created_at",
            ), letters)
            self.ids = _owned(cur, self.prefix)
            expected = {
                "venues": nv, "events": ne, "attendees": na, "registrations": nr,
                "accounts": nu + 1, "expense_categories": 10, "expenses": nx,
                "sponsors": ns, "sponsorships": nsp, "email_logs": nl,
            }
            actual = {table: len(ids) for table, ids in self.ids.items()}
            if actual != expected:
                raise TestDatabaseSafetyError("Số dòng fixture không đúng quy mô yêu cầu.")
        return actual
