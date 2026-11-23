"""Kiểm thử backend Attendees trên database MySQL đã xác minh."""

from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import datetime
import unittest
from unittest.mock import patch
from uuid import uuid4

from event_manager.attendee import (
    AttendeeDuplicateError,
    AttendeeInput,
    AttendeeInUseError,
    AttendeeNotFoundError,
    AttendeeValidationError,
)
from event_manager.attendee_repository import AttendeeRepository
from event_manager.attendee_service import AttendeeService
from event_manager.database import DatabaseDuplicateError, DatabaseError
from event_manager.event import EventInput
from event_manager.event_service import EventService
from event_manager.venue import VenueInput
from event_manager.venue_service import VenueService
from mysql_support import TestDatabaseClient


class AttendeeIntegrationTests(unittest.TestCase):
    database: TestDatabaseClient | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if cls.database is None:
            raise unittest.SkipTest("Dùng python run_all_tests.py.")

    def setUp(self) -> None:
        self.prefix = f"attendee_it_{uuid4().hex}_"
        self.service = AttendeeService(self.database)
        self.addCleanup(self.cleanup_data)

    def data(self, suffix: str = "one") -> AttendeeInput:
        return AttendeeInput(
            self.prefix + " " + suffix,
            self.prefix + suffix + "@example.invalid",
        )

    def add_event(self) -> int:
        venue = VenueService(self.database).create_venue(
            VenueInput(self.prefix + " Hội trường", "Integration test", 20)
        )
        event = EventService(self.database).create_event(EventInput(
            venue.venue_id, self.prefix + " Sự kiện",
            datetime(2030, 1, 1, 9), datetime(2030, 1, 1, 10),
        ))
        return event.event_id

    def cleanup_data(self) -> None:
        prefix = (len(self.prefix), self.prefix)
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                for table in ("registrations", "email_logs"):
                    cursor.execute(
                        f"DELETE child FROM {table} child "
                        "JOIN attendees a "
                        "ON a.attendee_id = child.attendee_id "
                        "JOIN events e ON e.event_id = child.event_id "
                        "WHERE LEFT(a.email, %s) = %s "
                        "AND LEFT(e.title, %s) = %s", prefix + prefix,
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

    def test_create_read_and_update_only_the_target_row(self) -> None:
        initial = replace(
            self.data(), phone="+84 90 123 4567", notes="Ghi chú",
        )
        attendee = self.service.create_attendee(initial)
        other = self.service.create_attendee(self.data("other"))
        self.assertEqual(
            self.service.get_attendee(attendee.attendee_id), attendee
        )
        self.assertIsNotNone(attendee.created_at)
        self.assertIsNotNone(attendee.updated_at)
        self.assertEqual(attendee.phone, initial.phone)
        self.assertEqual(attendee.notes, initial.notes)

        changed = replace(self.data("new"), organization="  Khoa CNTT  ")
        updated = self.service.update_attendee(attendee.attendee_id, changed)
        self.assertEqual(updated.attendee_id, attendee.attendee_id)
        self.assertEqual(updated.created_at, attendee.created_at)
        self.assertEqual(updated.full_name, changed.full_name)
        self.assertEqual(updated.email, changed.email)
        self.assertEqual(updated.organization, "Khoa CNTT")
        self.assertIsNone(updated.phone)
        self.assertIsNone(updated.notes)
        self.assertEqual(
            self.service.get_attendee(attendee.attendee_id), updated
        )
        self.assertEqual(self.service.get_attendee(other.attendee_id), other)
        self.assertEqual(
            self.service.update_attendee(attendee.attendee_id, changed),
            updated,
        )

    def test_searches_all_text_fields_and_escapes_wildcards(self) -> None:
        phone = f"+84 {int(self.prefix[-9:-1], 16):010d}"
        one = self.service.create_attendee(replace(
            self.data("alpha"),
            full_name=self.prefix + " Tên riêng",
            phone=phone,
            organization=self.prefix + " Khoa CNTT",
            notes=self.prefix + " %_! ghi chú",
        ))
        other = self.service.create_attendee(self.data("other"))
        self.assertEqual(
            self.service.list_attendees(self.prefix), [other, one]
        )
        for keyword in (
            self.prefix + " Tên riêng", self.prefix + "alpha@",
            phone, self.prefix + " Khoa", self.prefix + " %_!",
        ):
            with self.subTest(keyword=keyword):
                self.assertEqual(self.service.list_attendees(keyword), [one])
        self.assertEqual(
            self.service.list_attendees(self.prefix + "' OR 1=1 --"), []
        )

    def test_duplicate_email_follows_mysql_collation(self) -> None:
        original = self.service.create_attendee(self.data("Équipe"))
        self.assertEqual(original.email, self.data("Équipe").email)
        for suffix in ("équipe", "Equipe"):
            with self.subTest(suffix=suffix):
                with self.assertRaises(AttendeeDuplicateError):
                    self.service.create_attendee(self.data(suffix))
        self.assertEqual(self.service.list_attendees(self.prefix), [original])

    def test_duplicate_update_preserves_both_rows(self) -> None:
        original = self.service.create_attendee(self.data())
        other = self.service.create_attendee(self.data("other"))
        with self.assertRaises(AttendeeDuplicateError):
            self.service.update_attendee(
                original.attendee_id,
                replace(self.data("other"), full_name="Sửa"),
            )
        self.assertEqual(
            self.service.get_attendee(original.attendee_id), original
        )
        self.assertEqual(self.service.get_attendee(other.attendee_id), other)

    def test_invalid_update_preserves_existing_row(self) -> None:
        attendee = self.service.create_attendee(self.data())
        with self.assertRaises(AttendeeValidationError):
            self.service.update_attendee(
                attendee.attendee_id, replace(self.data(), notes="x" * 501)
            )
        self.assertEqual(
            self.service.get_attendee(attendee.attendee_id), attendee
        )

    def test_delete_then_report_attendee_missing(self) -> None:
        attendee = self.service.create_attendee(self.data())
        self.service.delete_attendee(attendee.attendee_id)
        self.assertEqual(self.service.list_attendees(self.prefix), [])
        for method, args in (
            (self.service.get_attendee, (attendee.attendee_id,)),
            (self.service.update_attendee,
             (attendee.attendee_id, self.data())),
            (self.service.delete_attendee, (attendee.attendee_id,)),
        ):
            with self.subTest(method=method.__name__):
                with self.assertRaises(AttendeeNotFoundError):
                    method(*args)

    def test_registration_and_email_history_prevent_delete(self) -> None:
        event_id = self.add_event()
        registered = self.service.create_attendee(self.data("registered"))
        emailed = self.service.create_attendee(self.data("emailed"))
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "INSERT INTO registrations (event_id, attendee_id, status)"
                    " VALUES (%s, %s, 'cancelled')",
                    (event_id, registered.attendee_id),
                )
                cursor.execute(
                    "INSERT INTO email_logs "
                    "(event_id, attendee_id, email_type, recipient_email, "
                    "subject, status, sent_at) "
                    "VALUES (%s, %s, 'invitation', %s, %s, 'sent', %s)",
                    (event_id, emailed.attendee_id, emailed.email,
                     self.prefix, datetime(2030, 1, 1, 8)),
                )
        updated = self.service.update_attendee(
            emailed.attendee_id, self.data("new")
        )
        for attendee in (registered, updated):
            with self.subTest(attendee_id=attendee.attendee_id):
                with self.assertRaises(AttendeeInUseError):
                    self.service.delete_attendee(attendee.attendee_id)
                self.assertEqual(
                    self.service.get_attendee(attendee.attendee_id), attendee
                )
        with self.database.connection() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "SELECT recipient_email FROM email_logs "
                    "WHERE event_id = %s AND attendee_id = %s",
                    (event_id, emailed.attendee_id),
                )
                (recipient,) = cursor.fetchall()
        self.assertEqual(recipient[0], emailed.email)

    def test_duplicate_rolls_back_preceding_insert(self) -> None:
        self.service.create_attendee(self.data())
        with self.assertRaises(DatabaseDuplicateError):
            with self.database.transaction() as connection:
                repository = AttendeeRepository(connection)
                repository.create(self.data("rollback"))
                repository.create(self.data())
        self.assertEqual(
            self.service.list_attendees(self.prefix + "rollback"), []
        )
        self.assertEqual(len(self.service.list_attendees(self.prefix)), 1)

    def test_read_recovers_after_disconnected_mysql(self) -> None:
        connection_factory = self.database.connection

        @contextmanager
        def disconnected():
            with connection_factory() as connection:
                connection.close()
                yield connection

        with patch.object(self.database, "connection", disconnected):
            with self.assertRaises(DatabaseError):
                self.service.list_attendees(self.prefix)
        self.assertEqual(self.service.list_attendees(self.prefix), [])
