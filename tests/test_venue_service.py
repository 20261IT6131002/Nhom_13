"""Kiểm thử nghiệp vụ Venues với transaction thật và connector giả."""

import unittest
from dataclasses import FrozenInstanceError, replace
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

from event_manager.config import DatabaseConfig
from event_manager.database import DatabaseClient, DatabaseUnavailableError
from event_manager.venue import (
    Venue,
    VenueCapacityError,
    VenueDuplicateError,
    VenueInactiveError,
    VenueInput,
    VenueInUseError,
    VenueNotFoundError,
    VenueValidationError,
)
from event_manager.venue_service import VenueService


class FakeConnectorError(Exception):
    def __init__(self, errno: int) -> None:
        super().__init__("private connector details")
        self.errno = errno


class VenueServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = MagicMock()
        self.connector = SimpleNamespace(
            Error=FakeConnectorError,
            connect=MagicMock(return_value=self.connection),
        )
        config = DatabaseConfig(
            "localhost", 3306, "event_app", "test-value-only",
            "event_management",
        )
        self.service = VenueService(DatabaseClient(config, self.connector))
        repository_patch = patch("event_manager.venue_service.VenueRepository")
        self.repository_class = repository_patch.start()
        self.addCleanup(repository_patch.stop)
        self.repository = self.repository_class.return_value
        self.data = VenueInput("Hội trường A", "Hà Nội", 100)
        self.venue = Venue(
            1, "Hội trường A", "Hà Nội", 100, None, None, True,
            datetime(2026, 1, 1), datetime(2026, 1, 1),
        )
        self.repository.get.return_value = self.venue
        self.repository.create.return_value = 1
        self.repository.has_events.return_value = False
        self.repository.capacity_requirements.return_value = []

    def assert_rolled_back(self) -> None:
        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once_with()
        self.connection.close.assert_called_once_with()

    def test_models_are_immutable(self) -> None:
        with self.assertRaises(FrozenInstanceError):
            self.venue.capacity = 1
        with self.assertRaises(FrozenInstanceError):
            self.data.name = "changed"

    def test_create_normalizes_input_and_commits_before_return(self) -> None:
        data = VenueInput(
            "  Hội trường A  ", " Hà Nội ", 100, "  ", " ghi chú ",
        )

        self.assertEqual(self.service.create_venue(data), self.venue)

        self.repository.create.assert_called_once_with(
            VenueInput("Hội trường A", "Hà Nội", 100, None, "ghi chú")
        )
        self.repository.get.assert_called_once_with(1)
        self.repository_class.assert_called_once_with(self.connection)
        self.connection.commit.assert_called_once_with()
        self.connection.rollback.assert_not_called()
        self.connection.close.assert_called_once_with()

    def test_invalid_input_is_rejected_before_connecting(self) -> None:
        cases = [None, {}, "input"]
        invalid_fields = {
            "name": [None, "", "   ", 123, "a" * 151],
            "address": [None, "", "   ", 123, "a" * 256],
            "capacity": [None, True, False, "100", 1.5, 0, -1, 2**32],
            "contact_phone": [123, "a" * 21],
            "description": [123, "a" * 501],
        }
        for field, values in invalid_fields.items():
            cases.extend(
                replace(self.data, **{field: value}) for value in values
            )
        for data in cases:
            with self.subTest(data=data):
                with self.assertRaises(VenueValidationError):
                    self.service.create_venue(data)
                with self.assertRaises(VenueValidationError):
                    self.service.update_venue(1, data)
        self.connector.connect.assert_not_called()

    def test_boundary_lengths_and_capacity_are_accepted(self) -> None:
        for capacity in (1, 2**32 - 1):
            with self.subTest(capacity=capacity):
                data = VenueInput(
                    "a" * 150, "b" * 255, capacity, "1" * 20, "c" * 500,
                )
                self.service.create_venue(data)
                self.repository.create.assert_called_with(data)

    def test_optional_empty_fields_become_none(self) -> None:
        self.service.create_venue(
            replace(self.data, contact_phone="", description=" ")
        )
        self.repository.create.assert_called_once_with(self.data)

    def test_all_id_methods_reject_invalid_ids_before_connecting(self) -> None:
        for venue_id in (None, True, 0, -1, 2**32, "1", 1.5):
            operations = (
                lambda: self.service.get_venue(venue_id),
                lambda: self.service.get_for_new_event(venue_id),
                lambda: self.service.update_venue(venue_id, self.data),
                lambda: self.service.set_active(venue_id, False),
                lambda: self.service.delete_venue(venue_id),
            )
            for index, operation in enumerate(operations):
                with self.subTest(venue_id=venue_id, operation=index):
                    with self.assertRaises(VenueValidationError):
                        operation()
        self.connector.connect.assert_not_called()

    def test_list_returns_venues_and_passes_search_and_filter(self) -> None:
        self.repository.list_venues.return_value = [self.venue]
        self.assertEqual(
            self.service.list_venues(" Hà Nội ", False), [self.venue],
        )
        self.repository.list_venues.assert_called_once_with("Hà Nội", False)
        self.connection.start_transaction.assert_not_called()
        self.connection.commit.assert_not_called()
        self.connection.close.assert_called_once_with()

    def test_list_defaults_to_all_venues(self) -> None:
        self.repository.list_venues.return_value = []
        self.assertEqual(self.service.list_venues(), [])
        self.repository.list_venues.assert_called_once_with("", None)

    def test_list_rejects_wrong_filter_types(self) -> None:
        for search, active in ((None, None), (1, None), ("", 1), ("", "true")):
            with self.subTest(search=search, active=active):
                with self.assertRaises(VenueValidationError):
                    self.service.list_venues(search, active)
        self.connector.connect.assert_not_called()

    def test_get_can_read_inactive_venue(self) -> None:
        inactive = replace(self.venue, is_active=False)
        self.repository.get.return_value = inactive
        self.assertEqual(self.service.get_venue(1), inactive)
        self.connection.commit.assert_not_called()

    def test_get_reports_missing_venue(self) -> None:
        self.repository.get.return_value = None
        with self.assertRaises(VenueNotFoundError):
            self.service.get_venue(1)
        self.connection.close.assert_called_once_with()

    def test_new_event_rejects_inactive_venue(self) -> None:
        self.repository.get.return_value = replace(self.venue, is_active=False)
        with self.assertRaises(VenueInactiveError):
            self.service.get_for_new_event(1)
        self.repository.update.assert_not_called()

    def test_new_event_accepts_active_venue(self) -> None:
        self.assertEqual(self.service.get_for_new_event(1), self.venue)

    def test_update_locks_checks_and_writes_in_order(self) -> None:
        changed = replace(self.venue, capacity=50)
        self.repository.get.side_effect = [self.venue, changed]
        self.repository.capacity_requirements.return_value = [
            (50, 40), (0, 50),
        ]

        result = self.service.update_venue(1, replace(self.data, capacity=50))

        self.assertEqual(result, changed)
        self.assertEqual(self.repository.method_calls, [
            call.get(1, True), call.capacity_requirements(1),
            call.update(1, replace(self.data, capacity=50)), call.get(1),
        ])
        self.connection.commit.assert_called_once_with()

    def test_reduction_below_limit_or_registrations_rolls_back(self) -> None:
        for requirements in ([(51, 0)], [(0, 51)], [(10, 2), (51, 0)]):
            with self.subTest(requirements=requirements):
                self.connection.reset_mock()
                capacity_check = self.repository.capacity_requirements
                capacity_check.return_value = requirements
                with self.assertRaises(VenueCapacityError):
                    self.service.update_venue(
                        1, replace(self.data, capacity=50),
                    )
                self.assert_rolled_back()
        self.repository.update.assert_not_called()

    def test_reduction_without_active_events_succeeds(self) -> None:
        self.service.update_venue(1, replace(self.data, capacity=1))
        self.repository.update.assert_called_once()
        self.connection.commit.assert_called_once_with()

    def test_non_decreasing_capacity_skips_reduction_check(self) -> None:
        for capacity in (100, 101):
            with self.subTest(capacity=capacity):
                self.service.update_venue(
                    1, replace(self.data, capacity=capacity),
                )
        self.repository.capacity_requirements.assert_not_called()

    def test_update_missing_venue_rolls_back(self) -> None:
        self.repository.get.return_value = None
        with self.assertRaises(VenueNotFoundError):
            self.service.update_venue(1, self.data)
        self.repository.update.assert_not_called()
        self.assert_rolled_back()

    def test_create_and_update_translate_duplicate_constraint(self) -> None:
        for operation in ("create", "update"):
            with self.subTest(operation=operation):
                self.connection.reset_mock()
                self.repository.create.side_effect = None
                self.repository.update.side_effect = None
                method = getattr(self.repository, operation)
                method.side_effect = FakeConnectorError(1062)
                with self.assertRaises(VenueDuplicateError) as raised:
                    if operation == "create":
                        self.service.create_venue(self.data)
                    else:
                        self.service.update_venue(1, self.data)
                self.assertNotIn(
                    "private connector details", str(raised.exception),
                )
                self.assert_rolled_back()

    def test_set_active_and_reactivate_without_changing_events(self) -> None:
        for active in (False, True):
            with self.subTest(active=active):
                self.connection.reset_mock()
                self.repository.reset_mock()
                changed = replace(self.venue, is_active=active)
                self.repository.get.side_effect = [self.venue, changed]
                self.assertEqual(self.service.set_active(1, active), changed)
                self.assertEqual(self.repository.method_calls, [
                    call.get(1, True), call.set_active(1, active), call.get(1),
                ])
                self.connection.commit.assert_called_once_with()

    def test_set_active_rejects_non_boolean(self) -> None:
        for value in (None, 0, 1, "false"):
            with self.subTest(value=value):
                with self.assertRaises(VenueValidationError):
                    self.service.set_active(1, value)
        self.connector.connect.assert_not_called()

    def test_set_active_missing_venue_rolls_back(self) -> None:
        self.repository.get.return_value = None
        with self.assertRaises(VenueNotFoundError):
            self.service.set_active(1, False)
        self.repository.set_active.assert_not_called()
        self.assert_rolled_back()

    def test_delete_unreferenced_venue_commits(self) -> None:
        self.assertIsNone(self.service.delete_venue(1))
        self.assertEqual(self.repository.method_calls, [
            call.get(1, True), call.has_events(1), call.delete(1),
        ])
        self.connection.commit.assert_called_once_with()

    def test_delete_referenced_venue_rolls_back(self) -> None:
        self.repository.has_events.return_value = True
        with self.assertRaises(VenueInUseError):
            self.service.delete_venue(1)
        self.repository.delete.assert_not_called()
        self.assert_rolled_back()

    def test_delete_translates_foreign_key_race(self) -> None:
        self.repository.delete.side_effect = FakeConnectorError(1451)
        with self.assertRaises(VenueInUseError):
            self.service.delete_venue(1)
        self.assert_rolled_back()

    def test_delete_missing_venue_rolls_back(self) -> None:
        self.repository.get.return_value = None
        with self.assertRaises(VenueNotFoundError):
            self.service.delete_venue(1)
        self.repository.delete.assert_not_called()
        self.assert_rolled_back()

    def test_create_readback_error_rolls_back_insert(self) -> None:
        self.repository.get.side_effect = FakeConnectorError(2013)
        with self.assertRaises(DatabaseUnavailableError):
            self.service.create_venue(self.data)
        self.repository.create.assert_called_once()
        self.assert_rolled_back()

    def test_commit_error_does_not_return_success(self) -> None:
        self.connection.commit.side_effect = FakeConnectorError(2013)
        with self.assertRaises(DatabaseUnavailableError):
            self.service.create_venue(self.data)
        self.connection.rollback.assert_called_once_with()
        self.connection.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
