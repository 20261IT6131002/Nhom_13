"""Integration test Venues; chỉ chạy qua run_integration_tests.py --run."""

import unittest
from contextlib import closing
from dataclasses import replace
from uuid import uuid4

from event_manager.database import (
    DatabaseDuplicateError,
    DatabaseOperationError,
    DatabaseReferenceError,
)
from event_manager.venue import (
    VenueCapacityError,
    VenueDuplicateError,
    VenueInactiveError,
    VenueInput,
    VenueInUseError,
    VenueNotFoundError,
)
from event_manager.venue_repository import VenueRepository
from event_manager.venue_service import VenueService
from mysql_support import TestDatabaseClient


class VenueIntegrationTests(unittest.TestCase):
    database: TestDatabaseClient | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if cls.database is None:
            raise unittest.SkipTest("Dùng run_integration_tests.py --run.")

    def setUp(self) -> None:
        self.prefix = f"venue_it_{uuid4().hex}_"
        self.service = VenueService(self.database)
        self.addCleanup(self.cleanup_data)

    def data(self, suffix: str = "A", capacity: int = 100) -> VenueInput:
        return VenueInput(
            name=self.prefix + suffix,
            address=self.prefix + " Địa chỉ " + suffix,
            capacity=capacity,
            contact_phone="0123456789",
            description="Dữ liệu integration test",
        )

    def add_event(
        self, venue_id: int, status: str = "draft",
        capacity_limit: int | None = None,
    ) -> int:
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "INSERT INTO events "
                    "(venue_id, title, start_at, end_at, "
                    "status, capacity_limit) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (venue_id, self.prefix + uuid4().hex,
                     "2027-01-01 08:00:00", "2027-01-01 10:00:00",
                     status, capacity_limit),
                )
                return int(cursor.lastrowid)

    def add_registrations(self, event_id: int) -> None:
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                statuses = ("registered", "attended", "absent", "cancelled")
                for status in statuses:
                    cursor.execute(
                        "INSERT INTO attendees (full_name, email) "
                        "VALUES (%s, %s)",
                        (self.prefix + status,
                         self.prefix + uuid4().hex + "@example.invalid"),
                    )
                    attendee_id = int(cursor.lastrowid)
                    check_in = (
                        "2027-01-01 08:00:00" if status == "attended" else None
                    )
                    cursor.execute(
                        "INSERT INTO registrations "
                        "(event_id, attendee_id, status, check_in_at) "
                        "VALUES (%s, %s, %s, %s)",
                        (event_id, attendee_id, status, check_in),
                    )

    def read_event(self, event_id: int) -> tuple:
        with self.database.connection() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "SELECT venue_id, status, capacity_limit, "
                    "start_at, end_at "
                    "FROM events WHERE event_id = %s", (event_id,),
                )
                return cursor.fetchone()

    def cleanup_data(self) -> None:
        parameters = (len(self.prefix), self.prefix)
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "DELETE r FROM registrations AS r "
                    "JOIN events AS e ON e.event_id = r.event_id "
                    "WHERE LEFT(e.title, %s) = %s", parameters,
                )
                for table, column in (
                    ("events", "title"), ("attendees", "email"),
                    ("venues", "address"),
                ):
                    cursor.execute(
                        f"DELETE FROM {table} WHERE LEFT({column}, %s) = %s",
                        parameters,
                    )
                    cursor.execute(
                        f"SELECT COUNT(*) FROM {table} "
                        f"WHERE LEFT({column}, %s) = %s", parameters,
                    )
                    self.assertEqual(
                        cursor.fetchone()[0], 0,
                        f"Dọn dữ liệu chưa xong: {table}; {self.prefix}",
                    )

    def test_create_and_read_venue(self) -> None:
        created = self.service.create_venue(self.data())
        found = self.service.get_venue(created.venue_id)
        self.assertEqual(found, created)
        self.assertEqual(found.name, self.data().name)
        self.assertEqual(found.contact_phone, "0123456789")
        self.assertEqual(found.capacity, 100)
        self.assertTrue(found.is_active)
        self.assertIsNotNone(found.created_at)
        self.assertIsNotNone(found.updated_at)

    def test_update_and_no_op_update(self) -> None:
        created = self.service.create_venue(self.data())
        self.service.set_active(created.venue_id, False)
        changed = replace(
            self.data("changed"), capacity=120, contact_phone=None,
            description="Đã sửa",
        )
        result = self.service.update_venue(created.venue_id, changed)
        self.assertEqual(result.name, changed.name)
        self.assertEqual(result.capacity, 120)
        self.assertIsNone(result.contact_phone)
        self.assertFalse(result.is_active)
        again = self.service.update_venue(created.venue_id, changed)
        self.assertEqual(self.service.get_venue(created.venue_id), again)

    def test_search_and_active_filters(self) -> None:
        active = self.service.create_venue(self.data("%_! literal"))
        inactive = self.service.create_venue(self.data("other"))
        self.service.set_active(inactive.venue_id, False)
        all_ids = {
            venue.venue_id for venue in self.service.list_venues(self.prefix)
        }
        self.assertEqual(all_ids, {active.venue_id, inactive.venue_id})
        for flag, expected in ((True, active), (False, inactive)):
            rows = self.service.list_venues(self.prefix, flag)
            self.assertEqual(
                [row.venue_id for row in rows], [expected.venue_id],
            )
        literal = self.service.list_venues(self.prefix + "%_!")
        self.assertEqual([row.venue_id for row in literal], [active.venue_id])
        by_address = self.service.list_venues(self.prefix + " Địa chỉ other")
        self.assertEqual(
            [row.venue_id for row in by_address], [inactive.venue_id],
        )
        self.assertEqual(
            self.service.list_venues(self.prefix + "' OR 1=1 --"), [],
        )

    def test_deactivate_and_reactivate_preserves_existing_event(self) -> None:
        venue = self.service.create_venue(self.data())
        event_id = self.add_event(venue.venue_id, "scheduled", 50)
        original = self.read_event(event_id)
        disabled = self.service.set_active(venue.venue_id, False)
        self.assertFalse(disabled.is_active)
        with self.assertRaises(VenueInactiveError):
            self.service.get_for_new_event(venue.venue_id)
        self.assertEqual(self.read_event(event_id), original)
        enabled = self.service.set_active(venue.venue_id, True)
        self.assertTrue(enabled.is_active)
        self.assertEqual(
            self.service.get_for_new_event(venue.venue_id).venue_id,
            venue.venue_id,
        )
        self.assertEqual(self.read_event(event_id), original)

    def test_duplicate_create_does_not_add_a_second_row(self) -> None:
        venue = self.service.create_venue(self.data())
        with self.assertRaises(VenueDuplicateError):
            self.service.create_venue(self.data())
        self.assertEqual(self.service.list_venues(self.prefix), [venue])

    def test_duplicate_update_rolls_back(self) -> None:
        self.service.create_venue(self.data("A"))
        original = self.service.create_venue(self.data("B"))
        with self.assertRaises(VenueDuplicateError):
            self.service.update_venue(original.venue_id, self.data("A"))
        self.assertEqual(self.service.get_venue(original.venue_id), original)

    def test_delete_unreferenced_venue(self) -> None:
        venue = self.service.create_venue(self.data())
        self.service.delete_venue(venue.venue_id)
        with self.assertRaises(VenueNotFoundError):
            self.service.get_venue(venue.venue_id)
        self.assertEqual(self.service.list_venues(self.prefix), [])

    def test_delete_referenced_venue_is_rejected_in_all_states(self) -> None:
        for status in ("draft", "scheduled", "completed", "cancelled"):
            with self.subTest(status=status):
                venue = self.service.create_venue(self.data(status))
                self.add_event(venue.venue_id, status)
                with self.assertRaises(VenueInUseError):
                    self.service.delete_venue(venue.venue_id)
                self.assertEqual(self.service.get_venue(venue.venue_id), venue)

    def test_mysql_foreign_key_rejects_direct_delete(self) -> None:
        venue = self.service.create_venue(self.data())
        self.add_event(venue.venue_id)
        with self.assertRaises(DatabaseReferenceError):
            with self.database.transaction() as connection:
                VenueRepository(connection).delete(venue.venue_id)
        self.assertEqual(self.service.get_venue(venue.venue_id), venue)

    def test_capacity_limit_blocks_reduction_and_allows_boundary(self) -> None:
        for status in ("draft", "scheduled"):
            with self.subTest(status=status):
                venue = self.service.create_venue(self.data(status))
                self.add_event(venue.venue_id, status, 50)
                with self.assertRaises(VenueCapacityError):
                    self.service.update_venue(
                        venue.venue_id, self.data(status, 49),
                    )
                self.assertEqual(self.service.get_venue(venue.venue_id), venue)
                result = self.service.update_venue(
                    venue.venue_id, self.data(status, 50),
                )
                self.assertEqual(result.capacity, 50)

    def test_capacity_counts_non_cancelled_registrations(self) -> None:
        venue = self.service.create_venue(self.data())
        event_id = self.add_event(venue.venue_id, "scheduled")
        self.add_registrations(event_id)
        with self.assertRaises(VenueCapacityError):
            self.service.update_venue(venue.venue_id, self.data(capacity=2))
        result = self.service.update_venue(
            venue.venue_id, self.data(capacity=3),
        )
        self.assertEqual(result.capacity, 3)

    def test_historical_events_do_not_block_reduction(self) -> None:
        venue = self.service.create_venue(self.data())
        for status in ("completed", "cancelled"):
            self.add_event(venue.venue_id, status, 50)
        result = self.service.update_venue(
            venue.venue_id, self.data(capacity=1),
        )
        self.assertEqual(result.capacity, 1)

    def test_mysql_check_constraint_rejects_zero_capacity(self) -> None:
        with self.assertRaises(DatabaseOperationError) as raised:
            with self.database.transaction() as connection:
                VenueRepository(connection).create(self.data(capacity=0))
        self.assertEqual(
            getattr(raised.exception.__cause__, "errno", None), 3819,
        )
        self.assertEqual(self.service.list_venues(self.prefix), [])

    def test_transaction_commits_for_another_connection_to_read(self) -> None:
        with self.database.transaction() as connection:
            venue_id = VenueRepository(connection).create(self.data())
        self.assertEqual(
            self.service.get_venue(venue_id).name, self.data().name,
        )

    def test_transaction_rolls_back_all_writes_on_duplicate(self) -> None:
        with self.assertRaises(DatabaseDuplicateError):
            with self.database.transaction() as connection:
                repository = VenueRepository(connection)
                repository.create(self.data())
                repository.create(self.data())
        self.assertEqual(self.service.list_venues(self.prefix), [])

    def test_transaction_rolls_back_python_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "intentional rollback"):
            with self.database.transaction() as connection:
                VenueRepository(connection).create(self.data())
                raise ValueError("intentional rollback")
        self.assertEqual(self.service.list_venues(self.prefix), [])
