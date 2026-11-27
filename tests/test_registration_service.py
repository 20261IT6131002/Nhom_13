"""Kiểm thử quy tắc đăng ký với repository và connector giả."""

from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from event_manager.config import DatabaseConfig
from event_manager.database import DatabaseClient
from event_manager.event import Event, EventChangedError
from event_manager.registration import (
    Registration,
    RegistrationCapacityError,
    RegistrationDuplicateError,
    RegistrationNotFoundError,
    RegistrationStatusError,
    RegistrationValidationError,
    RegistrationWindowError,
)
from event_manager.registration_service import RegistrationService
from event_manager.venue import Venue


class FakeConnectorError(Exception):
    def __init__(self, errno: int) -> None:
        super().__init__("Lỗi connector giả.")
        self.errno = errno


class RegistrationServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = Mock()
        self.connector = SimpleNamespace(
            Error=FakeConnectorError,
            connect=Mock(return_value=self.connection),
        )
        config = DatabaseConfig(
            "localhost", 3306, "event_test", "test-value-only",
            "event_management_test",
        )
        self.start = datetime(2030, 3, 15, 9)
        self.end = self.start + timedelta(hours=2)
        self.now = self.start - timedelta(hours=1)
        database = DatabaseClient(config, self.connector)
        self.service = RegistrationService(database, clock=lambda: self.now)
        self.events = self.mock_repository("EventRepository")
        self.venues = self.mock_repository("VenueRepository")
        self.attendees = self.mock_repository("AttendeeRepository")
        self.registrations = self.mock_repository("RegistrationRepository")
        self.event = Event(
            3, 9, "Hội thảo", None, self.start, self.end,
            2, Decimal("0"), "scheduled", self.now, self.now,
        )
        self.venue = Venue(
            9, "Hội trường", "Hà Nội", 20, None, None, True,
            self.now, self.now,
        )
        self.registration = Registration(
            12, 3, 7, "registered", self.now, None, "Gốc", self.now,
        )
        self.events.get.return_value = self.event
        self.events.count_active_registrations.return_value = 0
        self.venues.get.return_value = self.venue
        self.registrations.get.return_value = self.registration
        self.registrations.get_for_attendee.return_value = self.registration
        self.registrations.create.return_value = 12

    def mock_repository(self, name: str) -> Mock:
        return self.enterContext(
            patch(f"event_manager.registration_service.{name}", autospec=True)
        ).return_value

    def assert_rolled_back(self) -> None:
        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once_with()
        self.connection.close.assert_called_once_with()

    def test_validation_rejects_invalid_values_before_connecting(self) -> None:
        for method, arguments in (
            (self.service.list_registrations, (True,)),
            (self.service.list_registrations, (None, None, "unknown")),
            (self.service.get_registration, (0,)),
            (self.service.count_checked_in, (-1,)),
            (self.service.register, (3, 7, 123)),
            (self.service.register, (3, 7, "a" * 501)),
            (self.service.register, (3, 7, "\ud800")),
            (self.service.cancel_registration, ("12",)),
            (self.service.reactivate_registration, (2**32,)),
            (self.service.check_in, (3, False)),
        ):
            with self.subTest(method=method.__name__):
                with self.assertRaises(RegistrationValidationError):
                    method(*arguments)
        self.connector.connect.assert_not_called()

    def test_register_locks_parents_before_seat_check(self) -> None:
        self.registrations.get_for_attendee.return_value = None
        actions = Mock()
        actions.attach_mock(self.events.get, "event")
        actions.attach_mock(self.venues.get, "venue")
        actions.attach_mock(self.attendees.get, "attendee")
        actions.attach_mock(self.registrations.get_for_attendee, "pair")
        actions.attach_mock(self.events.count_active_registrations, "count")
        actions.attach_mock(self.registrations.create, "create")
        self.assertEqual(
            self.service.register(3, 7, "  Gốc "), self.registration
        )
        self.assertEqual(actions.mock_calls, [
            call.event(3), call.venue(9, for_update=True),
            call.event(3, for_update=True), call.attendee(7, for_update=True),
            call.pair(3, 7, for_update=True), call.count(3),
            call.create(3, 7, self.now, "Gốc"),
        ])
        self.connection.commit.assert_called_once_with()
        self.connection.close.assert_called_once_with()

    def test_venue_changed_while_locking_rolls_back_before_write(self) -> None:
        self.events.get.side_effect = [
            self.event, replace(self.event, venue_id=2),
        ]
        with self.assertRaises(EventChangedError):
            self.service.register(3, 7)
        self.registrations.create.assert_not_called()
        self.assert_rolled_back()

    def test_user_cancel_rechecks_owner_after_lock_and_rolls_back(self) -> None:
        self.registrations.get.side_effect = [self.registration, None]
        with self.assertRaises(RegistrationNotFoundError):
            self.service._change_booking(12, "registered", "cancelled", attendee_id=7)
        self.assertEqual(self.registrations.get.call_args_list, [
            call(12, attendee_id=7), call(12, for_update=True, attendee_id=7),
        ])
        self.registrations.set_status.assert_not_called()
        self.assert_rolled_back()

    def test_user_reactivation_reuses_row_and_rejects_when_at_capacity(self) -> None:
        self.registrations.get_for_attendee.return_value = replace(
            self.registration, status="cancelled",
        )
        result = self.service._book_event(3, 7, reactivate_cancelled=True)
        self.assertEqual(result, self.registration)
        self.registrations.set_status.assert_called_once_with(12, "registered")
        self.registrations.create.assert_not_called()
        self.registrations.set_status.reset_mock()
        self.connection.reset_mock()
        self.events.count_active_registrations.return_value = 2
        with self.assertRaises(RegistrationCapacityError):
            self.service._book_event(3, 7, reactivate_cancelled=True)
        self.registrations.set_status.assert_not_called()
        self.registrations.create.assert_not_called()
        self.assert_rolled_back()

    def test_late_unique_conflict_is_mapped_and_rolled_back(self) -> None:
        self.registrations.get_for_attendee.return_value = None
        self.registrations.create.side_effect = FakeConnectorError(1062)
        with self.assertRaises(RegistrationDuplicateError):
            self.service.register(3, 7)
        self.assert_rolled_back()

    def test_failed_readback_rolls_back_check_in_write(self) -> None:
        self.now = self.start
        self.registrations.get.return_value = None
        with self.assertRaises(RegistrationNotFoundError):
            self.service.check_in(3, 7)
        self.registrations.set_status.assert_called_once_with(
            12, "attended", self.now,
        )
        self.assert_rolled_back()

    def test_start_closes_booking_changes(self) -> None:
        self.now = self.start
        for method, args in (
            (self.service.register, (3, 7)),
            (self.service.cancel_registration, (12,)),
            (self.service.reactivate_registration, (12,)),
        ):
            with self.subTest(method=method.__name__):
                with self.assertRaises(RegistrationWindowError):
                    method(*args)
        self.registrations.create.assert_not_called()
        self.registrations.set_status.assert_not_called()

    def test_registration_rechecks_deadline_after_seat_check(self) -> None:
        self.registrations.get_for_attendee.return_value = None

        def count_registrations(event_id: int) -> int:
            self.now = self.start
            return 0

        capacity_lookup = self.events.count_active_registrations
        capacity_lookup.side_effect = count_registrations
        with self.assertRaises(RegistrationWindowError):
            self.service.register(3, 7)
        self.registrations.create.assert_not_called()
        self.assert_rolled_back()

    def test_check_in_window_excludes_before_open_and_at_end(self) -> None:
        too_early = self.start - timedelta(minutes=30, seconds=1)
        for timestamp in (too_early, self.end):
            with self.subTest(timestamp=timestamp):
                self.now = timestamp
                with self.assertRaises(RegistrationWindowError):
                    self.service.check_in(3, 7)
        self.registrations.set_status.assert_not_called()

    def test_check_in_rejects_events_that_are_not_scheduled(self) -> None:
        self.now = self.start
        for status in ("draft", "cancelled", "completed"):
            with self.subTest(status=status):
                self.events.get.return_value = replace(
                    self.event, status=status,
                )
                with self.assertRaises(RegistrationWindowError):
                    self.service.check_in(3, 7)
        self.registrations.set_status.assert_not_called()

    def test_cannot_cancel_attended_or_reactivate_active(self) -> None:
        self.registrations.get.return_value = replace(
            self.registration, status="attended", check_in_at=self.start,
        )
        with self.assertRaises(RegistrationStatusError):
            self.service.cancel_registration(12)
        self.registrations.get.return_value = self.registration
        with self.assertRaises(RegistrationStatusError):
            self.service.reactivate_registration(12)
        self.registrations.set_status.assert_not_called()
