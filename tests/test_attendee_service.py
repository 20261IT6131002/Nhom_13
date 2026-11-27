"""Kiểm thử AttendeeService và SQL của repository với connector giả."""

from dataclasses import asdict, replace
from datetime import datetime
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock

from event_manager.attendee import (
    Attendee,
    AttendeeDuplicateError,
    AttendeeInput,
    AttendeeInUseError,
    AttendeeNotFoundError,
    AttendeeValidationError,
)
from event_manager.attendee_service import AttendeeService
from event_manager.config import DatabaseConfig
from event_manager.database import (
    DatabaseClient,
    DatabaseOperationError,
    DatabaseUnavailableError,
)


class FakeConnectorError(Exception):
    def __init__(self, errno: int) -> None:
        super().__init__("chi tiết nội bộ connector")
        self.errno = errno


class AttendeeServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = MagicMock()
        self.cursor = self.connection.cursor.return_value
        self.connector = SimpleNamespace(
            Error=FakeConnectorError,
            connect=MagicMock(return_value=self.connection),
        )
        config = DatabaseConfig(
            "localhost", 3306, "event_test", "test-value-only",
            "event_management_test",
        )
        self.service = AttendeeService(DatabaseClient(config, self.connector))
        self.data = AttendeeInput("Nguyễn An", "An@example.invalid")
        now = datetime(2030, 1, 1, 9)
        self.attendee = Attendee(
            7, self.data.full_name, self.data.email,
            None, None, None, now, now,
        )
        self.cursor.lastrowid = 7
        self.cursor.fetchone.return_value = asdict(self.attendee)
        self.cursor.fetchall.return_value = [asdict(self.attendee)]

    def assert_rolled_back(self) -> None:
        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once_with()
        self.connection.close.assert_called_once_with()

    def test_invalid_data_is_rejected_before_connecting(self) -> None:
        for field, values in (
            ("full_name", (None, 123, " ", "a" * 151, "\ud800")),
            ("email", (None, "", "An", "a@@b", "@b", "a@", "a b@c",
                       "An <a@b>", "a\x00@b", "a" * 253 + "@b")),
            ("phone", (123, "1" * 21)),
            ("organization", (123, "a" * 151)),
            ("notes", (123, "a" * 501)),
        ):
            for index, value in enumerate(values):
                with self.subTest(field=field, index=index):
                    invalid = replace(self.data, **{field: value})
                    with self.assertRaises(AttendeeValidationError):
                        self.service.create_attendee(invalid)
        with self.assertRaises(AttendeeValidationError):
            self.service.create_attendee(None)
        with self.assertRaises(AttendeeValidationError):
            self.service.list_attendees(None)
        self.connector.connect.assert_not_called()

    def test_invalid_ids_are_rejected_for_read_update_and_delete(self) -> None:
        for invalid in (None, True, "7", 0, -1, 2**32):
            with self.subTest(attendee_id=invalid):
                with self.assertRaises(AttendeeValidationError):
                    self.service.get_attendee(invalid)
                with self.assertRaises(AttendeeValidationError):
                    self.service.update_attendee(invalid, self.data)
                with self.assertRaises(AttendeeValidationError):
                    self.service.delete_attendee(invalid)
        self.connector.connect.assert_not_called()

    def test_create_normalizes_parameters_and_commits(self) -> None:
        data = AttendeeInput(
            " Nguyễn An ", " An@example.invalid ", " ", " Khoa CNTT ", " ",
        )
        self.cursor.fetchone.return_value = asdict(
            replace(self.attendee, organization="Khoa CNTT")
        )
        created = self.service.create_attendee(data)
        self.assertEqual(created.organization, "Khoa CNTT")
        (insert, read) = self.cursor.execute.call_args_list
        self.assertIn("INSERT INTO attendees", insert.args[0])
        self.assertEqual(insert.args[1], (
            "Nguyễn An", "An@example.invalid", None, "Khoa CNTT", None,
        ))
        self.assertEqual(read.args[1], (7,))
        self.connection.start_transaction.assert_called_once_with()
        self.connection.commit.assert_called_once_with()
        self.connection.rollback.assert_not_called()
        self.assertEqual(self.cursor.close.call_count, 2)
        self.connection.close.assert_called_once_with()

    def test_search_binds_literal_pattern_for_each_column(self) -> None:
        self.assertEqual(
            self.service.list_attendees("  %_!  "), [self.attendee]
        )
        query, parameters = self.cursor.execute.call_args.args
        self.assertEqual(parameters, ("%!%!_!!%",) * 5)
        self.assertEqual(query.count("ESCAPE '!'"), 5)
        self.assertIn("ORDER BY full_name, attendee_id", query)
        self.cursor.close.assert_called_once_with()
        self.connection.close.assert_called_once_with()

    def test_update_locks_row_and_writes_to_requested_id(self) -> None:
        data = replace(self.data, email="new@example.invalid")
        updated = replace(self.attendee, email=data.email)
        self.cursor.fetchone.side_effect = [
            asdict(self.attendee), None, asdict(updated),
        ]
        self.assertEqual(self.service.update_attendee(7, data), updated)
        lock, linked, update, read = self.cursor.execute.call_args_list
        self.assertTrue(lock.args[0].endswith("FOR UPDATE"))
        self.assertEqual(lock.args[1], (7,))
        self.assertIn("FROM accounts", linked.args[0])
        self.assertEqual(linked.args[1], (7,))
        self.assertTrue(update.args[0].endswith("WHERE attendee_id = %s"))
        self.assertEqual(update.args[1], (
            data.full_name, data.email, None, None, None, 7,
        ))
        self.assertEqual(read.args[1], (7,))
        self.connection.commit.assert_called_once_with()

    def test_duplicate_email_is_mapped_and_rolled_back(self) -> None:
        self.cursor.execute.side_effect = FakeConnectorError(1062)
        with self.assertRaises(AttendeeDuplicateError):
            self.service.create_attendee(self.data)
        self.assert_rolled_back()
        self.cursor.close.assert_called_once_with()

    def test_missing_attendee_is_reported_before_any_write(self) -> None:
        self.cursor.fetchone.return_value = None
        for method, args in (
            (self.service.get_attendee, (7,)),
            (self.service.update_attendee, (7, self.data)),
            (self.service.delete_attendee, (7,)),
        ):
            with self.subTest(method=method.__name__):
                self.cursor.reset_mock()
                with self.assertRaises(AttendeeNotFoundError):
                    method(*args)
                self.cursor.execute.assert_called_once()
                self.assertTrue(
                    self.cursor.execute.call_args.args[0].startswith("SELECT ")
                )
        self.connection.commit.assert_not_called()
        self.assertEqual(self.connection.rollback.call_count, 2)

    def test_delete_reference_error_is_mapped_and_rolled_back(self) -> None:
        self.cursor.execute.side_effect = [None, FakeConnectorError(1451)]
        with self.assertRaises(AttendeeInUseError):
            self.service.delete_attendee(7)
        self.assertEqual(self.cursor.execute.call_args.args[1], (7,))
        self.assert_rolled_back()
        self.assertEqual(self.cursor.close.call_count, 2)

    def test_readback_failure_rolls_back_insert(self) -> None:
        self.cursor.fetchone.side_effect = FakeConnectorError(1234)
        with self.assertRaises(DatabaseOperationError):
            self.service.create_attendee(self.data)
        self.assert_rolled_back()
        self.assertEqual(self.cursor.close.call_count, 2)

    def test_connection_failure_is_reported_for_reads_and_writes(self) -> None:
        self.connector.connect.side_effect = FakeConnectorError(2003)
        for method, args in (
            (self.service.list_attendees, ()),
            (self.service.get_attendee, (7,)),
            (self.service.create_attendee, (self.data,)),
            (self.service.update_attendee, (7, self.data)),
            (self.service.delete_attendee, (7,)),
        ):
            with self.subTest(method=method.__name__):
                with self.assertRaises(DatabaseUnavailableError) as raised:
                    method(*args)
                self.assertNotIn("chi tiết nội bộ", str(raised.exception))
        self.connection.cursor.assert_not_called()
        self.connection.start_transaction.assert_not_called()
