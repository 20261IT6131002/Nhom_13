"""Kiểm thử Dashboard bằng fixture riêng trên MySQL test."""

from contextlib import closing
from datetime import date, datetime, timedelta
from decimal import Decimal
import unittest
from unittest.mock import patch
from uuid import uuid4

from event_manager.dashboard import (
    CategoryExpense,
    DashboardFilter,
    EmailStats,
    EventCounts,
    FinancialTotals,
    MonthlyEventCount,
    RegistrationStats,
)
from event_manager.dashboard_repository import DashboardRepository
from event_manager.dashboard_service import DashboardService
from event_manager.database import DatabaseOperationError
from event_manager.event import EventNotFoundError
from mysql_support import TestDatabaseClient


PREFIX = "dashboard-it-"
FIXTURE_COLUMNS = (
    ("email_logs", "recipient_email"),
    ("sponsorships", "notes"),
    ("expenses", "description"),
    ("registrations", "notes"),
    ("events", "title"),
    ("venues", "name"),
    ("attendees", "full_name"),
    ("sponsors", "name"),
    ("expense_categories", "name"),
)
ZERO = Decimal("0.00")


class DashboardFixture:
    """Chuẩn bị và dọn fixture dùng cho integration và GUI flows."""

    database: TestDatabaseClient | None = None
    fixture_prefix = PREFIX

    def setUp(self) -> None:
        super().setUp()
        self.prefix = self.fixture_prefix + uuid4().hex + "-"
        self.addCleanup(self.cleanup_data)
        with self.database.connection() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute("SELECT DISTINCT YEAR(start_at) FROM events")
                used_years = {row[0] for row in cursor.fetchall()}
        self.year = next(
            year for year in range(2098, 999, -1) if year not in used_years
        )
        self.now = datetime(self.year, 6, 1)
        self.service = DashboardService(
            self.database, clock=lambda: self.now,
        )
        self.scope = DashboardFilter(
            start_from=date(self.year, 6, 1), start_to=date(self.year, 7, 31),
        )

    def cleanup_data(self) -> None:
        key = (len(self.prefix), self.prefix)
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                for table, column in FIXTURE_COLUMNS:
                    cursor.execute(
                        f"DELETE FROM {table} WHERE LEFT({column}, %s) = %s",
                        key,
                    )
        with self.database.connection() as connection:
            with closing(connection.cursor()) as cursor:
                for table, column in FIXTURE_COLUMNS:
                    cursor.execute(
                        f"SELECT COUNT(*) FROM {table} "
                        f"WHERE LEFT({column}, %s) = %s", key,
                    )
                    self.assertEqual(cursor.fetchone()[0], 0, table)

    def venue(self, cursor, suffix="Venue", active=True) -> int:
        cursor.execute(
            "INSERT INTO venues (name, address, capacity, is_active) "
            "VALUES (%s, %s, %s, %s)",
            (self.prefix + suffix, "MySQL test", 40, active),
        )
        return cursor.lastrowid

    def event(self, cursor, venue_id, suffix, start, status, budget="0.00"):
        cursor.execute(
            "INSERT INTO events (venue_id, title, start_at, end_at, status, "
            "budget) VALUES (%s, %s, %s, %s, %s, %s)",
            (venue_id, self.prefix + suffix, start, start + timedelta(hours=1),
             status, Decimal(budget)),
        )
        return cursor.lastrowid

    def attendee(self, cursor, suffix: str) -> tuple[int, str]:
        email = f"{self.prefix}{suffix}@example.com"
        cursor.execute(
            "INSERT INTO attendees (full_name, email) VALUES (%s, %s)",
            (self.prefix + suffix, email),
        )
        return cursor.lastrowid, email

    def seed_overview(self) -> tuple[tuple[int, ...], int, int]:
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                active = self.venue(cursor)
                inactive = self.venue(cursor, "Inactive", False)
                statuses = ("scheduled", "completed", "cancelled", "draft")
                budgets = ("0.00", "10.00", "20.00", "3.00")
                ids = tuple(
                    self.event(
                        cursor, active if index == 0 else inactive, status,
                        self.now + timedelta(days=index, minutes=15),
                        status, budget,
                    )
                    for index, (status, budget) in enumerate(
                        zip(statuses, budgets),
                    )
                )
                main, finished, cancelled, _ = ids
                people = [self.attendee(cursor, str(i)) for i in range(4)]
                cursor.executemany(
                    "INSERT INTO registrations "
                    "(event_id, attendee_id, status, check_in_at, notes) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    [
                        (main, people[0][0], "attended", self.now,
                         self.prefix),
                        (main, people[1][0], "registered", None, self.prefix),
                        (main, people[2][0], "absent", None, self.prefix),
                        (main, people[3][0], "cancelled", None, self.prefix),
                        (finished, people[0][0], "registered", None,
                         self.prefix),
                    ],
                )
                category_ids = []
                for suffix, is_active in (("A", False), ("B", True)):
                    cursor.execute(
                        "INSERT INTO expense_categories (name, is_active) "
                        "VALUES (%s, %s)", (self.prefix + suffix, is_active),
                    )
                    category_ids.append(cursor.lastrowid)
                a, b = category_ids
                cursor.executemany(
                    "INSERT INTO expenses "
                    "(event_id, category_id, description, amount, "
                    "expense_date) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    [
                        (event_id, category_id, self.prefix,
                         Decimal(amount), date(self.year, 5, 31))
                        for event_id, category_id, amount in (
                            (main, a, "0.10"), (main, a, "0.20"),
                            (main, b, "0.30"), (cancelled, a, "4.00"),
                        )
                    ],
                )
                sponsor_ids = []
                for i, is_active in enumerate((True, False, True)):
                    cursor.execute(
                        "INSERT INTO sponsors (name, is_active) "
                        "VALUES (%s, %s)",
                        (self.prefix + str(i), is_active),
                    )
                    sponsor_ids.append(cursor.lastrowid)
                cursor.executemany(
                    "INSERT INTO sponsorships "
                    "(event_id, sponsor_id, amount, status, received_at, "
                    "notes) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    [
                        (main, sponsor_ids[0], Decimal("5.10"), "pledged",
                         None, self.prefix),
                        (main, sponsor_ids[1], Decimal("2.20"), "received",
                         self.now, self.prefix),
                        (main, sponsor_ids[2], Decimal("50.00"), "cancelled",
                         None, self.prefix),
                        (cancelled, sponsor_ids[1], Decimal("3.10"),
                         "received", self.now, self.prefix),
                    ],
                )
                cursor.executemany(
                    "INSERT INTO email_logs (event_id, attendee_id, "
                    "recipient_email, subject, email_type, status, sent_at, "
                    "error_message) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    [
                        (main, *people[0], self.prefix, "invitation", "failed",
                         None, "SMTP lỗi mô phỏng"),
                        (main, *people[0], self.prefix, "invitation", "sent",
                         self.now, None),
                        (main, *people[1], self.prefix, "reminder", "pending",
                         None, None),
                    ],
                )
        return ids, a, b


class DashboardIntegrationTests(DashboardFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if cls.database is None:
            raise unittest.SkipTest("Dùng python run_all_tests.py.")
        super().setUpClass()

    def test_scoped_summary_preserves_history_and_exact_money(self) -> None:
        before = self.service.get_overview(self.scope).system
        ids, a, b = self.seed_overview()
        main, _finished, cancelled, draft = ids
        overview = self.service.get_overview(self.scope)
        self.assertEqual(overview.events, EventCounts(1, 1, 1, 1))
        self.assertEqual(overview.events.total, 4)
        self.assertEqual(overview.system.venues, before.venues + 2)
        self.assertEqual(
            overview.system.active_venues, before.active_venues + 1,
        )
        self.assertEqual(overview.system.attendees, before.attendees + 4)
        self.assertEqual(overview.system.sponsors, before.sponsors + 3)
        self.assertEqual(
            overview.system.active_sponsors, before.active_sponsors + 2,
        )
        self.assertEqual(
            overview.registrations, RegistrationStats(5, 2, 1, 1, 1, 1, 3),
        )
        self.assertEqual(overview.registrations.valid, 4)
        self.assertEqual(
            overview.registrations.check_in_rate, Decimal("25.00"),
        )
        self.assertEqual(overview.emails, EmailStats(3, 2, 2, 1, 1, 1, 1))
        self.assertEqual(overview.finance, FinancialTotals(
            Decimal("33.00"), Decimal("4.60"), Decimal("10.40"),
            Decimal("5.30"),
        ))
        self.assertIsInstance(overview.finance.expenses, Decimal)
        self.assertEqual(overview.finance.budget_difference, Decimal("28.40"))
        self.assertEqual(overview.finance.outstanding, Decimal("5.10"))
        self.assertEqual([item.event_id for item in overview.upcoming], [main])

        charts = self.service.get_chart_data(self.scope)
        self.assertEqual(charts.events_by_status, overview.events)
        self.assertEqual(
            charts.events_by_month, [MonthlyEventCount(self.year, 6, 4)],
        )
        self.assertEqual(charts.expenses_by_category, [
            CategoryExpense(a, self.prefix + "A", Decimal("4.30")),
            CategoryExpense(b, self.prefix + "B", Decimal("0.30")),
        ])
        finance = {
            item.event_id: item.finance for item in charts.finance_by_event
        }
        self.assertEqual(finance[main], FinancialTotals(
            ZERO, Decimal("0.60"), Decimal("7.30"), Decimal("2.20"),
        ))
        self.assertEqual(finance[main].budget_difference, Decimal("-0.60"))
        self.assertEqual(finance[cancelled], FinancialTotals(
            Decimal("20.00"), Decimal("4.00"), Decimal("3.10"),
            Decimal("3.10"),
        ))
        specific = self.service.get_event_report(main)
        self.assertEqual(specific.event.budget, ZERO)
        self.assertEqual(specific.finance, finance[main])
        self.assertEqual(specific.emails, overview.emails)
        self.assertEqual(
            specific.registrations.check_in_rate, Decimal("33.33"),
        )
        self.assertEqual(
            self.service.get_event_report(cancelled).finance,
            finance[cancelled],
        )
        draft_report = self.service.get_event_report(draft)
        self.assertEqual(draft_report.registrations.total, 0)
        self.assertIsNone(draft_report.registrations.check_in_rate)
        self.assertEqual(draft_report.finance.expenses, ZERO)
        self.assertEqual(draft_report.expenses_by_category, [])

    def test_date_bounds_combined_filters_and_upcoming_order(self) -> None:
        first = datetime(self.year, 6, 30)
        last = datetime(self.year, 7, 1, 23, 59, 59)
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                venue = self.venue(cursor)
                a, b, c, d, e = [
                    self.event(cursor, venue, name, when, "scheduled")
                    for name, when in (
                        ("first", first), ("last", last), ("tie", last),
                        ("before", first - timedelta(seconds=1)),
                        ("after", last + timedelta(seconds=1)),
                    )
                ]
        after_and_before = DashboardFilter(
            start_from=first.date(), start_to=last.date(), status="scheduled",
        )
        self.now = first
        overview = self.service.get_overview(
            after_and_before, upcoming_limit=1,
        )
        self.assertEqual(overview.events.total, 3)
        self.assertEqual([event.event_id for event in overview.upcoming], [b])
        overview = self.service.get_overview(after_and_before)
        self.assertEqual(
            [event.event_id for event in overview.upcoming], [b, c],
        )
        charts = self.service.get_chart_data(after_and_before)
        self.assertEqual(charts.events_by_month, [
            MonthlyEventCount(self.year, 6, 1),
            MonthlyEventCount(self.year, 7, 2),
        ])
        self.assertEqual(self.service.get_overview(
            DashboardFilter(event_id=a, start_from=first.date())
        ).events.total, 1)
        self.assertEqual(self.service.get_overview(
            DashboardFilter(event_id=d, start_from=first.date())
        ).events.total, 0)
        self.assertEqual(self.service.get_overview(
            DashboardFilter(event_id=e, start_to=last.date())
        ).events.total, 0)
        self.assertEqual(self.service.get_overview(
            DashboardFilter(event_id=b, status="draft")
        ).events.total, 0)

    def test_empty_scope_and_missing_event(self) -> None:
        overview = self.service.get_overview(self.scope)
        self.assertEqual(overview.events.total, 0)
        self.assertEqual(overview.registrations.total, 0)
        self.assertEqual(
            overview.finance, FinancialTotals(ZERO, ZERO, ZERO, ZERO),
        )
        self.assertIsInstance(overview.finance.budget, Decimal)
        self.assertEqual(overview.emails.total, 0)
        self.assertIsNone(overview.registrations.check_in_rate)
        self.assertEqual(overview.upcoming, [])
        charts = self.service.get_chart_data(self.scope)
        self.assertEqual(charts.events_by_month, [])
        self.assertEqual(charts.finance_by_event, [])
        self.assertEqual(charts.expenses_by_category, [])
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                venue = self.venue(cursor)
                key = self.event(cursor, venue, "removed", self.now, "draft")
                cursor.execute(
                    "DELETE FROM events WHERE event_id = %s", (key,),
                )
        with self.assertRaises(EventNotFoundError):
            self.service.get_event_report(key)

    def test_snapshot_excludes_write_committed_during_report(self) -> None:
        system_counts = DashboardRepository.system_counts

        def write_after_read(repository):
            counts = system_counts(repository)
            with self.database.transaction() as connection:
                with closing(connection.cursor()) as cursor:
                    venue = self.venue(cursor)
                    self.event(
                        cursor, venue, "late", self.now, "draft", "5.00",
                    )
            return counts

        with patch.object(DashboardRepository, "system_counts", autospec=True,
                          side_effect=write_after_read):
            snapshot = self.service.get_overview(self.scope)
        self.assertEqual(snapshot.events.total, 0)
        self.assertEqual(snapshot.finance.budget, ZERO)
        latest = self.service.get_overview(self.scope)
        self.assertEqual(latest.events.total, 1)
        self.assertEqual(latest.finance.budget, Decimal("5.00"))

    def test_real_query_error_is_not_reported_as_empty(self) -> None:
        query_one = DashboardRepository._one

        def invalid_query(repository, _query):
            return query_one(repository, "SELECT missing_dashboard_column")

        with patch.object(DashboardRepository, "_one", autospec=True,
                          side_effect=invalid_query):
            with self.assertRaises(DatabaseOperationError) as error:
                self.service.get_overview(self.scope)
        self.assertEqual(error.exception.__cause__.errno, 1054)
        self.assertNotIn("missing_dashboard_column", str(error.exception))
