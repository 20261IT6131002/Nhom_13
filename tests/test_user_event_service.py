"""Kiểm thử điểm vào User và phạm vi các truy vấn được cấp."""

from dataclasses import fields, replace
from datetime import datetime, timedelta
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch

from event_manager.account import Account, PermissionDeniedError, SessionExpiredError
from event_manager.auth_service import AuthService, SessionVerificationError
from event_manager.event import EventNotFoundError
from event_manager.registration import (
    RegistrationNotFoundError, RegistrationValidationError, RegistrationWindowError,
)
from event_manager.user_event_repository import MyRegistration, PublicEvent, UserEventRepository
from event_manager.user_event_service import UserEventService


NOW = datetime(2035, 4, 12, 8)
USER = Account(7, "member", "member@example.invalid", "user", True,
               81, "Thành viên mẫu", None, NOW, NOW)


class UserEventServiceTests(TestCase):
    def setUp(self):
        self.database = MagicMock()
        self.auth = Mock(spec=AuthService)
        self.auth.require_session.return_value = USER
        self.repository = self.enterContext(patch(
            "event_manager.user_event_service.UserEventRepository", autospec=True,
        )).return_value
        self.core = self.enterContext(patch(
            "event_manager.user_event_service.RegistrationService", autospec=True,
        )).return_value
        self.service = UserEventService(self.database, self.auth, "fixture", clock=lambda: NOW)

    def test_all_endpoints_fail_closed_before_queries_or_writes(self):
        calls = (
            ("get_home", ()), ("list_public_events", ()),
            ("get_public_event", (11,)), ("list_my_registrations", ()),
            ("get_my_registration", (12,)), ("register_for_event", (11,)),
            ("cancel_my_registration", (12,)),
        )
        for error in (SessionExpiredError, PermissionDeniedError, SessionVerificationError):
            self.auth.require_session.side_effect = error("Không thể truy cập")
            for name, arguments in calls:
                with self.subTest(name=name, error=error), self.assertRaises(error):
                    getattr(self.service, name)(*arguments)
                self.auth.require_session.assert_called_with(
                    "fixture", role="user", touch=False,
                )
        self.auth.require_session.side_effect = None
        for invalid in (None, 0, True, -1):
            self.auth.require_session.return_value = replace(USER, attendee_id=invalid)
            with self.assertRaises(PermissionDeniedError):
                self.service.register_for_event(11)
        self.database.connection.assert_not_called()
        self.database.transaction.assert_not_called()
        self.assertEqual(self.core.mock_calls, [])

    def test_context_supplies_attendee_and_spoofed_arguments_are_rejected(self):
        self.core._book_event.return_value.registration_id = 15
        self.core._change_booking.return_value.registration_id = 15
        self.assertEqual(self.service.register_for_event(11), 15)
        self.assertEqual(self.service.cancel_my_registration(15), 15)
        self.core._book_event.assert_called_once_with(11, 81, reactivate_cancelled=True)
        self.core._change_booking.assert_called_once_with(
            15, "registered", "cancelled", attendee_id=81,
        )
        for operation, args in (
            (self.service.register_for_event, (11,)),
            (self.service.cancel_my_registration, (15,)),
            (self.service.list_my_registrations, ()),
        ):
            with self.assertRaises(TypeError):
                operation(*args, attendee_id=999)
        for error in (EventNotFoundError, RegistrationWindowError):
            self.core._book_event.side_effect = error("trạng thái nội bộ")
            with self.assertRaisesRegex(RegistrationWindowError, "không còn mở"):
                self.service.register_for_event(11)

    def test_read_api_filters_and_missing_or_invalid_ids(self):
        self.repository.public_events.return_value = []
        self.repository.registrations.return_value = []
        self.assertEqual(self.service.list_public_events("  Hội thảo ", days=7), [])
        self.repository.public_events.assert_called_once_with(
            81, NOW, search="Hội thảo", until=NOW + timedelta(days=7),
        )
        for operation, error in (
            (self.service.get_public_event, EventNotFoundError),
            (self.service.get_my_registration, RegistrationNotFoundError),
        ):
            with self.assertRaises(error):
                operation(999)
            for invalid in (0, True, "2"):
                with self.assertRaises(RegistrationValidationError):
                    operation(invalid)
        self.repository.registrations.assert_called_once_with(81, NOW, 999)
        for args in ({"days": True}, {"days": 0}, {"search": "a" * 201}):
            with self.assertRaises(RegistrationValidationError):
                self.service.list_public_events(**args)

    def test_home_counts_completed_and_attended_independently(self):
        active = MyRegistration(
            15, 11, "Hội thảo", NOW, NOW, "Hội trường", "Hà Nội",
            "scheduled", "registered", NOW, None, "upcoming",
        )
        self.repository.registrations.return_value = [
            active, replace(active, event_phase="running"),
            replace(active, event_status="completed", event_phase="completed"),
            replace(active, registration_status="attended"),
            replace(active, registration_status="absent"),
            replace(active, registration_status="cancelled"),
        ]
        self.repository.public_events.return_value = []
        result = self.service.get_home()
        self.assertEqual((result.registered, result.upcoming, result.attended), (3, 1, 1))
        self.assertEqual(result.events, ())
        self.repository.public_events.assert_called_once_with(81, NOW, limit=4)


class UserEventRepositoryTests(TestCase):
    def test_public_projection_keeps_full_events_and_parameterizes_filters(self):
        connection = Mock()
        cursor = connection.cursor.return_value
        cursor.fetchall.return_value = [(1, "Tên", None, NOW, NOW, "A", "B", 3, 4, None)]
        result, = UserEventRepository(connection).public_events(
            7, NOW, search="a!%_", event_id=1,
        )
        self.assertEqual(result.remaining, 0)
        self.assertEqual(
            {field.name for field in fields(PublicEvent)},
            {"event_id", "title", "description", "start_at", "end_at",
             "venue_name", "venue_address", "capacity", "remaining",
             "registration_status"},
        )
        query, params = cursor.execute.call_args.args
        self.assertIn("e.status = %s AND e.start_at > %s", query)
        self.assertIn("mine.attendee_id = %s", query)
        self.assertEqual(params, ("cancelled", 7, "scheduled", NOW, 1, "%a!!!%!_%"))
        cursor.close.assert_called_once_with()
