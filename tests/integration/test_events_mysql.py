"""Kiểm thử backend Events trên database MySQL đã xác minh."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from threading import Barrier
import unittest
from uuid import uuid4

from event_manager.event import (
    EventCapacityError,
    EventInput,
    EventInUseError,
    EventNotFoundError,
    EventScheduleConflictError,
    EventStatusError,
)
from event_manager.event_service import EventService
from event_manager.venue import VenueInactiveError, VenueInput
from event_manager.venue_service import VenueService
from mysql_support import TestDatabaseClient


class EventIntegrationTests(unittest.TestCase):
    database: TestDatabaseClient | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if cls.database is None:
            raise unittest.SkipTest("Dùng python run_all_tests.py.")

    def setUp(self) -> None:
        self.prefix = f"events_it_{uuid4().hex}_"
        self.start = datetime(2030, 1, 10, 9)
        self.events = EventService(self.database)
        self.venues = VenueService(self.database)
        self.addCleanup(self.cleanup_data)
        self.venue = self.add_venue("A")

    def add_venue(self, suffix: str, capacity: int = 20) -> int:
        return self.venues.create_venue(
            VenueInput(self.prefix + suffix, "Địa chỉ integration", capacity)
        ).venue_id

    def data(self, suffix: str = "A") -> EventInput:
        return EventInput(
            self.venue, self.prefix + suffix, self.start,
            self.start + timedelta(hours=1),
        )

    def insert(self, sql: str, *parameters: object) -> int:
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(sql, parameters)
                return int(cursor.lastrowid)

    def add_attendee(self, suffix: str) -> int:
        return self.insert(
            "INSERT INTO attendees (full_name, email) VALUES (%s, %s)",
            self.prefix + suffix, self.prefix + suffix + "@example.invalid",
        )

    def register(self, event_id: int, status: str) -> None:
        attendee = self.add_attendee(uuid4().hex)
        self.insert(
            "INSERT INTO registrations (event_id, attendee_id, status) "
            "VALUES (%s, %s, %s)", event_id, attendee, status,
        )

    def cleanup_data(self) -> None:
        parameters = (len(self.prefix), self.prefix)
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                for table in (
                    "registrations", "expenses", "sponsorships", "email_logs",
                ):
                    cursor.execute(
                        f"DELETE child FROM {table} child JOIN events e "
                        "ON child.event_id = e.event_id "
                        "WHERE LEFT(e.title, %s) = %s", parameters,
                    )
                for table, column in (
                    ("events", "title"), ("attendees", "email"),
                    ("expense_categories", "name"), ("sponsors", "name"),
                    ("venues", "name"),
                ):
                    cursor.execute(
                        f"DELETE FROM {table} WHERE LEFT({column}, %s) = %s",
                        parameters,
                    )
        self.assertEqual(self.events.list_events(self.prefix), [])

    def test_crud_search_filter_and_literal_wildcards(self) -> None:
        draft = self.events.create_event(self.data("%_!"))
        booked = self.events.create_event(self.data("other"), "scheduled")
        self.assertEqual(self.events.get_event(draft.event_id), draft)
        self.assertEqual(self.events.list_events(self.prefix), [draft, booked])
        self.assertEqual(self.events.list_events(self.prefix + "%_!"), [draft])
        self.assertEqual(
            self.events.list_events(self.prefix, "scheduled"), [booked]
        )
        updated = self.events.update_event(
            draft.event_id,
            replace(self.data("updated"), budget=Decimal("123.45")),
        )
        self.assertEqual(updated.budget, Decimal("123.45"))
        self.assertEqual(updated.status, "draft")
        self.assertEqual(self.events.get_event(draft.event_id), updated)
        self.events.delete_event(updated.event_id)
        with self.assertRaises(EventNotFoundError):
            self.events.get_event(updated.event_id)

    def test_overlap_statuses_adjacency_and_self_exclusion(self) -> None:
        booked = self.events.create_event(self.data(), "scheduled")
        draft = self.events.create_event(self.data("draft"))
        with self.assertRaises(EventScheduleConflictError):
            self.events.set_status(draft.event_id, "scheduled")
        self.assertEqual(self.events.get_event(draft.event_id), draft)
        adjacent_data = replace(
            self.data("adjacent"), start_at=booked.end_at,
            end_at=booked.end_at + timedelta(hours=1),
        )
        adjacent = self.events.create_event(adjacent_data, "scheduled")
        with self.assertRaises(EventScheduleConflictError):
            self.events.update_event(
                adjacent.event_id,
                replace(
                    adjacent_data,
                    start_at=booked.end_at - timedelta(seconds=1),
                ),
            )
        self.assertEqual(self.events.get_event(adjacent.event_id), adjacent)
        self.events.update_event(
            booked.event_id,
            replace(
                self.data(), start_at=booked.start_at + timedelta(minutes=1)
            ),
        )
        self.events.set_status(booked.event_id, "cancelled")
        self.assertEqual(
            self.events.set_status(draft.event_id, "scheduled").status,
            "scheduled",
        )
        completed = self.events.set_status(draft.event_id, "completed")
        self.events.create_event(self.data("replacement"), "scheduled")
        with self.assertRaises(EventStatusError):
            self.events.set_status(completed.event_id, "draft")
        with self.assertRaises(EventStatusError):
            self.events.update_event(completed.event_id, self.data("changed"))
        self.events.delete_event(completed.event_id)

    def test_capacity_and_move_count_only_active_registrations(self) -> None:
        event = self.events.create_event(self.data())
        self.register(event.event_id, "registered")
        self.register(event.event_id, "absent")
        self.register(event.event_id, "cancelled")
        with self.assertRaises(EventCapacityError):
            self.events.update_event(
                event.event_id, replace(self.data(), capacity_limit=1)
            )
        smaller = self.add_venue("small", capacity=1)
        with self.assertRaises(EventCapacityError):
            self.events.update_event(
                event.event_id, replace(self.data(), venue_id=smaller)
            )
        self.assertEqual(self.events.get_event(event.event_id), event)
        updated = self.events.update_event(
            event.event_id, replace(self.data(), capacity_limit=2)
        )
        self.assertEqual(updated.capacity_limit, 2)
        with self.assertRaises(EventCapacityError):
            self.events.create_event(replace(self.data(), capacity_limit=21))

    def test_inactive_venue_preserves_existing_schedule(self) -> None:
        booked = self.events.create_event(self.data(), "scheduled")
        draft = self.events.create_event(self.data("draft"))
        other = self.add_venue("other")
        self.venues.set_active(other, False)
        with self.assertRaises(VenueInactiveError):
            self.events.update_event(
                booked.event_id, replace(self.data(), venue_id=other)
            )
        self.venues.set_active(self.venue, False)
        with self.assertRaises(VenueInactiveError):
            self.events.create_event(self.data())
        with self.assertRaises(VenueInactiveError):
            self.events.set_status(draft.event_id, "scheduled")
        with self.assertRaises(VenueInactiveError):
            self.events.update_event(
                booked.event_id,
                replace(
                    self.data(), end_at=booked.end_at + timedelta(minutes=1)
                ),
            )
        edited = self.events.update_event(
            booked.event_id, self.data("renamed")
        )
        self.assertEqual(edited.title, self.prefix + "renamed")
        self.assertEqual(edited.end_at, booked.end_at)
        self.assertEqual(
            self.events.set_status(booked.event_id, "cancelled").status,
            "cancelled",
        )

    def test_move_of_scheduled_event_checks_destination_schedule(self) -> None:
        original = self.events.create_event(self.data("original"), "scheduled")
        other = self.add_venue("other")
        booked = self.events.create_event(
            replace(self.data("booked"), venue_id=other), "scheduled"
        )
        moved = replace(self.data("original"), venue_id=other)
        with self.assertRaises(EventScheduleConflictError):
            self.events.update_event(original.event_id, moved)
        self.assertEqual(self.events.get_event(original.event_id), original)
        self.events.set_status(booked.event_id, "cancelled")
        saved = self.events.update_event(original.event_id, moved)
        self.assertEqual(saved.venue_id, other)

    def test_each_child_table_prevents_physical_delete(self) -> None:
        registration, expense, sponsorship, email = (
            self.events.create_event(self.data(suffix))
            for suffix in ("registration", "expense", "sponsorship", "email")
        )
        self.register(registration.event_id, "cancelled")
        category = self.insert(
            "INSERT INTO expense_categories (name) VALUES (%s)", self.prefix,
        )
        self.insert(
            "INSERT INTO expenses "
            "(event_id, category_id, description, amount, expense_date) "
            "VALUES (%s, %s, %s, 1.00, %s)",
            expense.event_id, category, self.prefix, self.start.date(),
        )
        sponsor = self.insert(
            "INSERT INTO sponsors (name) VALUES (%s)", self.prefix,
        )
        self.insert(
            "INSERT INTO sponsorships (event_id, sponsor_id, amount) "
            "VALUES (%s, %s, 1.00)", sponsorship.event_id, sponsor,
        )
        attendee = self.add_attendee("email")
        self.insert(
            "INSERT INTO email_logs "
            "(event_id, attendee_id, email_type, recipient_email, subject) "
            "VALUES (%s, %s, 'invitation', %s, %s)", email.event_id, attendee,
            self.prefix + "email@example.invalid", self.prefix,
        )
        for event in (registration, expense, sponsorship, email):
            with self.subTest(event=event.title):
                with self.assertRaises(EventInUseError):
                    self.events.delete_event(event.event_id)
                self.assertEqual(self.events.get_event(event.event_id), event)

    def test_concurrent_bookings_at_same_venue_allow_one_commit(self) -> None:
        start = Barrier(2)

        def reserve(suffix: str) -> bool:
            start.wait(timeout=5)
            try:
                self.events.create_event(self.data(suffix), "scheduled")
            except EventScheduleConflictError:
                return False
            return True

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(reserve, ("one", "two")))
        self.assertCountEqual(results, [True, False])
        booked = self.events.list_events(self.prefix, "scheduled")
        self.assertEqual(len(booked), 1)
