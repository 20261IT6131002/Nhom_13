"""Kiểm thử đăng ký tham dự trên database MySQL đã xác minh."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from threading import Barrier
import unittest
from uuid import uuid4

from event_manager.attendee import AttendeeInput, AttendeeNotFoundError
from event_manager.attendee_service import AttendeeService
from event_manager.database import DatabaseOperationError
from event_manager.event import Event, EventInput, EventNotFoundError
from event_manager.event_service import EventService
from event_manager.registration import (
    RegistrationCapacityError,
    RegistrationDuplicateError,
    RegistrationNotFoundError,
    RegistrationStatusError,
    RegistrationWindowError,
)
from event_manager.registration_repository import RegistrationRepository
from event_manager.registration_service import RegistrationService
from event_manager.venue import VenueInput
from event_manager.venue_service import VenueService
from mysql_support import TestDatabaseClient


class RegistrationIntegrationTests(unittest.TestCase):
    database: TestDatabaseClient | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if cls.database is None:
            raise unittest.SkipTest("Dùng python run_all_tests.py.")

    def setUp(self) -> None:
        self.prefix = f"registration_it_{uuid4().hex}_"
        self.start = datetime(2030, 3, 15, 9)
        self.end = self.start + timedelta(hours=2)
        self.now = self.start - timedelta(hours=1)
        self.events = EventService(self.database)
        self.attendees = AttendeeService(self.database)
        self.venues = VenueService(self.database)
        self.service = RegistrationService(
            self.database, clock=lambda: self.now
        )
        self.addCleanup(self.cleanup_data)

    def create_event(
        self, suffix: str = "A", capacity_limit: int | None = None,
        venue_capacity: int = 2, scheduled: bool = True,
    ) -> Event:
        venue = self.venues.create_venue(
            VenueInput(
                self.prefix + suffix, "Integration test", venue_capacity
            )
        )
        return self.events.create_event(
            EventInput(venue.venue_id, self.prefix + suffix, self.start,
                       self.end, capacity_limit=capacity_limit),
            status="scheduled" if scheduled else "draft",
        )

    def create_attendee(self, suffix: str) -> int:
        return self.attendees.create_attendee(AttendeeInput(
            self.prefix + suffix, self.prefix + suffix + "@example.invalid",
        )).attendee_id

    def cleanup_data(self) -> None:
        prefix = (len(self.prefix), self.prefix)
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "DELETE r FROM registrations r "
                    "JOIN events e ON e.event_id = r.event_id "
                    "JOIN attendees a ON a.attendee_id = r.attendee_id "
                    "WHERE LEFT(e.title, %s) = %s AND LEFT(a.email, %s) = %s",
                    prefix + prefix,
                )
                for table, column in (
                    ("attendees", "email"), ("events", "title"),
                    ("venues", "name"),
                ):
                    cursor.execute(
                        f"DELETE FROM {table} WHERE LEFT({column}, %s) = %s",
                        prefix,
                    )
                    cursor.execute(
                        f"SELECT COUNT(*) FROM {table} "
                        f"WHERE LEFT({column}, %s) = %s", prefix,
                    )
                    self.assertEqual(cursor.fetchone()[0], 0, table)

    def test_filters_and_checked_in_count_use_event_id(self) -> None:
        first, second = self.create_event(), self.create_event("B")
        one, two = self.create_attendee("one"), self.create_attendee("two")
        with self.database.transaction() as connection:
            repository = RegistrationRepository(connection)
            attended = repository.create(first.event_id, one, self.start, None)
            repository.set_status(attended, "attended", self.start)
            absent = repository.create(first.event_id, two, self.start, None)
            repository.set_status(absent, "absent")
            elsewhere = repository.create(
                second.event_id, one, self.start, None
            )
            repository.set_status(elsewhere, "attended", self.start)

        self.assertEqual(self.service.count_checked_in(first.event_id), 1)
        rows = self.service.list_registrations(
            event_id=first.event_id, attendee_id=one, status="attended",
        )
        self.assertEqual(rows, [self.service.get_registration(attended)])
        self.assertEqual(rows[0].check_in_at, self.start)
        self.assertEqual(
            self.service.list_registrations(
                event_id=first.event_id, attendee_id=two, status="attended",
            ),
            [],
        )

    def test_mysql_rejects_inconsistent_status_and_rolls_back(self) -> None:
        event = self.create_event()
        attendee_id = self.create_attendee("one")
        with self.assertRaises(DatabaseOperationError) as raised:
            with self.database.transaction() as connection:
                repository = RegistrationRepository(connection)
                registration_id = repository.create(
                    event.event_id, attendee_id, self.start, None,
                )
                repository.set_status(registration_id, "attended")
        self.assertEqual(getattr(raised.exception.__cause__, "errno", 0), 3819)
        self.assertEqual(self.service.list_registrations(event.event_id), [])
        with self.assertRaises(RegistrationNotFoundError):
            self.service.get_registration(registration_id)

    def test_mysql_rejects_missing_attendee_foreign_key(self) -> None:
        event = self.create_event()
        attendee_id = self.create_attendee("deleted")
        self.attendees.delete_attendee(attendee_id)
        with self.assertRaises(DatabaseOperationError) as raised:
            with self.database.transaction() as connection:
                RegistrationRepository(connection).create(
                    event.event_id, attendee_id, self.start, None,
                )
        self.assertEqual(getattr(raised.exception.__cause__, "errno", 0), 1452)
        self.assertEqual(self.service.list_registrations(event.event_id), [])

    def test_register_rejects_duplicates_and_full_events(self) -> None:
        event = self.create_event(capacity_limit=1)
        one, two = self.create_attendee("one"), self.create_attendee("two")
        registered = self.service.register(event.event_id, one, "  Ghi chú ")
        self.assertEqual(registered.notes, "Ghi chú")
        self.assertEqual(registered.registered_at, self.now)
        self.assertEqual(registered.status, "registered")
        self.assertIsNone(registered.check_in_at)
        self.assertEqual(
            self.service.get_registration(registered.registration_id),
            registered,
        )
        with self.assertRaises(RegistrationDuplicateError):
            self.service.register(event.event_id, one)
        with self.assertRaises(RegistrationCapacityError):
            self.service.register(event.event_id, two)
        self.assertEqual(
            self.service.list_registrations(event_id=event.event_id),
            [registered],
        )

    def test_missing_event_or_attendee_and_closed_event(self) -> None:
        scheduled = self.create_event()
        draft = self.create_event("draft", scheduled=False)
        attendee_id = self.create_attendee("one")
        with self.assertRaises(RegistrationWindowError):
            self.service.register(draft.event_id, attendee_id)
        self.events.delete_event(draft.event_id)
        with self.assertRaises(EventNotFoundError):
            self.service.register(draft.event_id, attendee_id)
        self.attendees.delete_attendee(attendee_id)
        with self.assertRaises(AttendeeNotFoundError):
            self.service.register(scheduled.event_id, attendee_id)
        self.assertEqual(
            self.service.list_registrations(scheduled.event_id), []
        )

    def test_reactivation_preserves_identity_and_rechecks_seats(self) -> None:
        event = self.create_event(venue_capacity=1)
        one, two = self.create_attendee("one"), self.create_attendee("two")
        original = self.service.register(event.event_id, one, "Gốc")
        cancelled = self.service.cancel_registration(original.registration_id)
        self.assertEqual(cancelled.status, "cancelled")
        with self.assertRaises(RegistrationDuplicateError):
            self.service.register(event.event_id, one)
        replacement = self.service.register(event.event_id, two)
        self.now += timedelta(minutes=10)
        with self.assertRaises(RegistrationCapacityError):
            self.service.reactivate_registration(original.registration_id)
        self.assertEqual(
            self.service.get_registration(original.registration_id), cancelled
        )
        self.service.cancel_registration(replacement.registration_id)
        restored = self.service.reactivate_registration(
            original.registration_id
        )
        self.assertEqual(restored.registration_id, original.registration_id)
        self.assertEqual(restored.registered_at, original.registered_at)
        self.assertEqual(restored.notes, original.notes)
        self.assertEqual(restored.status, "registered")
        self.assertIsNone(restored.check_in_at)

    def test_check_in_rejects_invalid_and_repeated_requests(self) -> None:
        event = self.create_event()
        attendee_id = self.create_attendee("one")
        other_id = self.create_attendee("other")
        registration = self.service.register(event.event_id, attendee_id)
        cancelled = self.service.register(event.event_id, other_id)
        self.service.cancel_registration(cancelled.registration_id)
        self.now = self.start - timedelta(minutes=30)
        checked = self.service.check_in(event.event_id, attendee_id)
        self.assertEqual(checked.registration_id, registration.registration_id)
        self.assertEqual(checked.status, "attended")
        self.assertEqual(checked.check_in_at, self.now)
        self.assertEqual(self.service.count_checked_in(event.event_id), 1)
        self.now += timedelta(minutes=1)
        for invalid_id in (attendee_id, other_id):
            with self.subTest(attendee_id=invalid_id):
                with self.assertRaises(RegistrationStatusError):
                    self.service.check_in(event.event_id, invalid_id)
        with self.assertRaises(RegistrationNotFoundError):
            self.service.check_in(event.event_id, self.create_attendee("none"))
        self.assertEqual(
            self.service.get_registration(checked.registration_id), checked
        )

    def test_concurrent_requests_for_last_seat_allow_one_commit(self) -> None:
        event = self.create_event(venue_capacity=3, capacity_limit=2)
        self.service.register(event.event_id, self.create_attendee("first"))
        candidates = (
            self.create_attendee("two"), self.create_attendee("three"),
        )
        gate = Barrier(2)

        def reserve(attendee_id: int) -> str:
            gate.wait(timeout=5)
            try:
                self.service.register(event.event_id, attendee_id)
            except RegistrationCapacityError:
                return "full"
            return "registered"

        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(reserve, candidates))
        self.assertCountEqual(outcomes, ["registered", "full"])
        rows = self.service.list_registrations(event.event_id)
        self.assertEqual(len(rows), 2)
        self.assertEqual(
            len({row.attendee_id for row in rows} & set(candidates)), 1
        )

    def test_concurrent_duplicate_requests_leave_one_row(self) -> None:
        event = self.create_event()
        attendee_id = self.create_attendee("one")
        gate = Barrier(2)

        def register() -> str:
            gate.wait(timeout=5)
            try:
                self.service.register(event.event_id, attendee_id)
            except RegistrationDuplicateError:
                return "duplicate"
            return "registered"

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(register)
            second = executor.submit(register)
            outcomes = [first.result(timeout=10), second.result(timeout=10)]
        self.assertCountEqual(outcomes, ["registered", "duplicate"])
        rows = self.service.list_registrations(event.event_id, attendee_id)
        self.assertEqual(len(rows), 1)
