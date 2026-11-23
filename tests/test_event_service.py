"""Kiểm thử quy tắc Events với repository giả lập."""

from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
import unittest
from unittest.mock import MagicMock, Mock, call, patch

from event_manager.database import DatabaseClient, DatabaseReferenceError
from event_manager.event import (
    EVENT_STATUSES,
    Event,
    EventChangedError,
    EventInput,
    EventInUseError,
    EventNotFoundError,
    EventStatusError,
    EventValidationError,
)
from event_manager.event_service import EventService
from event_manager.venue import Venue, VenueNotFoundError


class EventServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.database = MagicMock(spec=DatabaseClient)
        self.service = EventService(self.database)
        self.repository = self.enterContext(
            patch("event_manager.event_service.EventRepository", autospec=True)
        ).return_value
        self.venues = self.enterContext(
            patch("event_manager.event_service.VenueRepository", autospec=True)
        ).return_value
        self.start = datetime(2030, 1, 1, 9)
        self.end = self.start.replace(hour=10)
        self.data = EventInput(2, "Hội nghị", self.start, self.end)
        self.event = Event(
            8, 2, self.data.title, None, self.start, self.end, None,
            Decimal("0.00"), "draft", self.start, self.start,
        )
        self.venue = Venue(
            2, "Nhà thi đấu", "Hà Nội", 20, None, None, True,
            self.start, self.start,
        )
        self.venues.get.return_value = self.venue
        self.repository.get.return_value = self.event
        self.repository.create.return_value = self.event.event_id
        self.repository.has_schedule_conflict.return_value = False
        self.repository.count_active_registrations.return_value = 0

    def test_rejects_invalid_data_before_transaction(self) -> None:
        invalid_inputs = (
            replace(self.data, venue_id=True),
            replace(self.data, title=" "),
            replace(self.data, title="a" * 201),
            replace(self.data, title="\ud800"),
            replace(self.data, description="ộ" * 22_000),
            replace(self.data, end_at=self.start),
            replace(self.data, start_at=self.start.replace(year=999)),
            replace(self.data, end_at=self.end.replace(microsecond=1)),
            replace(self.data,
                    start_at=self.start.replace(tzinfo=timezone.utc)),
            replace(self.data, capacity_limit=0),
            replace(self.data, capacity_limit=4_294_967_296),
            replace(self.data, budget=Decimal("-0.01")),
            replace(self.data, budget=Decimal("NaN")),
            replace(self.data, budget=Decimal("1.001")),
            replace(self.data, budget=Decimal("10000000000000")),
        )
        for index, invalid in enumerate(invalid_inputs):
            with self.subTest(index=index):
                with self.assertRaises(EventValidationError):
                    self.service.create_event(invalid)
        self.database.transaction.assert_not_called()

    def test_create_normalizes_schema_boundary_values(self) -> None:
        data = replace(
            self.data, title=" a" + "a" * 199 + " ", description=" ",
            capacity_limit=20, budget=Decimal("9999999999999.990"),
        )
        self.assertEqual(self.service.create_event(data), self.event)
        self.venues.get.assert_called_once_with(2, for_update=True)
        self.repository.create.assert_called_once_with(
            replace(data, title="a" * 200, description=None,
                    budget=Decimal("9999999999999.99")),
            "draft",
        )
        self.repository.has_schedule_conflict.assert_not_called()

    def test_read_normalizes_search_and_rejects_unknown_status(self) -> None:
        self.repository.list_events.return_value = [self.event]
        self.assertEqual(
            self.service.list_events("  Hội nghị  ", "draft"), [self.event]
        )
        self.repository.list_events.assert_called_once_with(
            "Hội nghị", "draft"
        )
        with self.assertRaises(EventStatusError):
            self.service.list_events(status="unknown")
        self.database.connection.assert_called_once()

    def test_create_rejects_missing_venue(self) -> None:
        self.venues.get.return_value = None
        with self.assertRaises(VenueNotFoundError):
            self.service.create_event(self.data)
        self.repository.create.assert_not_called()

    def test_missing_event_is_reported_for_read_and_write(self) -> None:
        self.repository.get.return_value = None
        for method, arguments in (
            (self.service.get_event, (8,)),
            (self.service.update_event, (8, self.data)),
            (self.service.set_status, (8, "scheduled")),
            (self.service.delete_event, (8,)),
        ):
            with self.subTest(method=method.__name__):
                with self.assertRaises(EventNotFoundError):
                    method(*arguments)
        self.repository.update.assert_not_called()
        self.repository.set_status.assert_not_called()
        self.repository.delete.assert_not_called()

    def test_status_transition_matrix_and_same_status_retry(self) -> None:
        allowed = {
            ("draft", "scheduled"), ("draft", "cancelled"),
            ("scheduled", "completed"), ("scheduled", "cancelled"),
        }
        for current in EVENT_STATUSES:
            event = replace(self.event, status=current)
            for target in EVENT_STATUSES:
                with self.subTest(current=current, target=target):
                    self.repository.set_status.reset_mock()
                    if (current, target) in allowed:
                        saved = replace(event, status=target)
                        self.repository.get.side_effect = [event, event, saved]
                        self.assertEqual(
                            self.service.set_status(8, target), saved
                        )
                        self.repository.set_status.assert_called_once_with(
                            8, target
                        )
                    else:
                        self.repository.get.side_effect = [event, event]
                        if current == target:
                            self.assertEqual(
                                self.service.set_status(8, target), event
                            )
                        else:
                            with self.assertRaises(EventStatusError):
                                self.service.set_status(8, target)
                        self.repository.set_status.assert_not_called()

    def test_move_locks_venues_in_order_before_locking_event(self) -> None:
        calls = Mock()
        calls.attach_mock(self.repository.get, "event")
        calls.attach_mock(self.venues.get, "venue")
        calls.attach_mock(self.repository.count_active_registrations, "count")
        calls.attach_mock(self.repository.update, "update")
        data = replace(self.data, venue_id=1)
        moved = replace(self.event, venue_id=1)
        self.venues.get.side_effect = [
            replace(self.venue, venue_id=1), self.venue,
        ]
        self.repository.get.side_effect = [self.event, self.event, moved]
        self.assertEqual(self.service.update_event(8, data), moved)
        self.assertEqual(calls.mock_calls, [
            call.event(8), call.venue(1, for_update=True),
            call.venue(2, for_update=True), call.event(8, for_update=True),
            call.count(8), call.update(8, data),
            call.event(8, for_update=True),
        ])

    def test_concurrent_move_is_rejected_before_write(self) -> None:
        moved = replace(self.event, venue_id=3)
        self.repository.get.side_effect = [self.event, moved]
        with self.assertRaises(EventChangedError):
            self.service.update_event(8, self.data)
        self.repository.update.assert_not_called()
        self.repository.count_active_registrations.assert_not_called()

    def test_delete_translates_foreign_key_error(self) -> None:
        self.repository.delete.side_effect = DatabaseReferenceError("FK")
        with self.assertRaises(EventInUseError):
            self.service.delete_event(8)
        self.repository.delete.assert_called_once_with(8)
