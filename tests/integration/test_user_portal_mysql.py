"""Kiểm chứng User Portal trên database MySQL test đã qua preflight."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from threading import Barrier, Event
import unittest
from unittest.mock import patch

from event_manager.account import PermissionDeniedError, SessionExpiredError
from event_manager.authorization import AdminAccounts, build_admin_services
from event_manager.event import EventInput, EventNotFoundError
from event_manager.event_repository import EventRepository
from event_manager.event_service import EventService
from event_manager.registration import (
    RegistrationCapacityError, RegistrationDuplicateError, RegistrationNotFoundError,
    RegistrationStatusError, RegistrationWindowError,
)
from event_manager.registration_repository import RegistrationRepository
from event_manager.registration_service import _now_vietnam
from event_manager.user_event_service import UserEventService
from event_manager.venue import VenueInput
from event_manager.venue_repository import VenueRepository
from event_manager.venue_service import VenueService
from test_accounts_mysql import AccountFixture, PASSWORD


class UserPortalFixture(AccountFixture):
    def setUp(self):
        super().setUp()
        self.addCleanup(self._remove_business_fixtures)
        self.now = _now_vietnam()
        self.events = EventService(self.database)

    def event(self, suffix, *, capacity=2, delta=timedelta(hours=2), status="scheduled"):
        venue = VenueService(self.database).create_venue(VenueInput(
            self.prefix + suffix, "Địa chỉ kiểm thử", 20,
        ))
        start = self.now + delta
        event = self.events.create_event(EventInput(
            venue.venue_id, self.prefix + suffix, start, start + timedelta(hours=1),
            description="Mô tả công khai", capacity_limit=capacity,
        ), status="draft" if status == "draft" else "scheduled")
        if status in ("cancelled", "completed"):
            return self.events.set_status(event.event_id, status)
        return event

    def portal(self, account):
        token = self.auth.login(account.username, PASSWORD).token
        return token, UserEventService(self.database, self.auth, token, clock=lambda: self.now)

    def query(self, sql, params):
        with self.database.connection() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(sql, params)
                return cursor.fetchall()

    def registrations(self, event_id):
        return self.query(
            "SELECT registration_id, attendee_id, status, registered_at, notes "
            "FROM registrations WHERE event_id=%s ORDER BY registration_id", (event_id,),
        )

    def seed_status(self, event, account, status):
        with self.database.transaction() as connection:
            registrations = RegistrationRepository(connection)
            identity = registrations.create(event.event_id, account.attendee_id, self.now, "Nội bộ")
            if status != "registered":
                registrations.set_status(
                    identity, status, self.now if status == "attended" else None,
                )
        return identity


class UserPortalIntegrationTests(UserPortalFixture, unittest.TestCase):
    def test_booking_checks_time_and_status_after_waiting_for_venue_lock(self):
        _, portal = self.portal(self.register("member"))
        real_get = VenueRepository.get
        for change in ("time", "status"):
            with self.subTest(change=change):
                event = self.event(change, capacity=1)
                reached_lock = Event()

                def observe_lock(repository, venue_id, for_update=False):
                    if for_update and venue_id == event.venue_id:
                        reached_lock.set()
                    return real_get(repository, venue_id, for_update)

                with ThreadPoolExecutor(max_workers=1) as pool:
                    with self.database.transaction() as connection:
                        VenueRepository(connection).get(event.venue_id, for_update=True)
                        with patch.object(VenueRepository, "get", observe_lock):
                            pending = pool.submit(portal.register_for_event, event.event_id)
                            self.assertTrue(reached_lock.wait(8))
                            self.assertFalse(pending.done())
                            if change == "time":
                                self.now = event.start_at
                            else:
                                EventRepository(connection).set_status(event.event_id, "cancelled")
                    with self.assertRaises(RegistrationWindowError):
                        pending.result(timeout=8)
                self.assertEqual(self.registrations(event.event_id), [])

    def test_cancel_and_reactivation_race_preserves_one_original_row(self):
        user = self.register("member")
        _, portal = self.portal(user)
        event = self.event("cancel-race", capacity=1)
        registration_id = portal.register_for_event(event.event_id)
        original, = self.registrations(event.event_id)
        barrier = Barrier(2, timeout=8)

        def cancel():
            barrier.wait()
            return portal.cancel_my_registration(registration_id)

        def reactivate():
            barrier.wait()
            try:
                return portal.register_for_event(event.event_id)
            except RegistrationDuplicateError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            cancelled, reactivated = pool.submit(cancel), pool.submit(reactivate)
            self.assertEqual(cancelled.result(timeout=8), registration_id)
            result = reactivated.result(timeout=8)
        if result is not None:
            self.assertEqual(result, registration_id)
        final, = self.registrations(event.event_id)
        self.assertEqual(final[:2], original[:2])
        self.assertEqual(final[3:], original[3:])
        self.assertEqual(final[2], "cancelled" if result is None else "registered")
        self.assertEqual(portal.get_public_event(event.event_id).remaining,
                         1 if result is None else 0)

    def test_public_queries_share_boundary_and_keep_full_events(self):
        _, portal = self.portal(self.register("one"))
        expected = self.event("literal_%", capacity=1)
        self.seed_status(expected, self.register("two"), "registered")
        later = self.event("later", delta=timedelta(days=20))
        hidden = [
            self.event("draft", status="draft"),
            self.event("cancel", status="cancelled"),
            self.event("done", status="completed"),
            self.event("started", delta=timedelta(seconds=-1)),
            self.event("on-boundary", delta=timedelta(0)),
        ]
        rows = portal.list_public_events(self.prefix)
        self.assertEqual([row.event_id for row in rows], [expected.event_id, later.event_id])
        row, = portal.list_public_events("_%", days=7)
        self.assertEqual((row.event_id, row.remaining, row.capacity), (expected.event_id, 0, 1))
        self.assertIsNone(row.registration_status)
        self.assertEqual(row.description, "Mô tả công khai")
        self.assertFalse(hasattr(row, "budget"))
        self.assertEqual(portal.get_public_event(expected.event_id), row)
        with self.assertRaises(RegistrationCapacityError):
            portal.register_for_event(expected.event_id)
        for event in hidden:
            with self.assertRaises(EventNotFoundError):
                portal.get_public_event(event.event_id)
            with self.assertRaises(RegistrationWindowError):
                portal.register_for_event(event.event_id)
            self.assertEqual(self.registrations(event.event_id), [])

    def test_registration_ownership_cancel_retry_and_admin_report(self):
        admin = self.admin("owner")
        left, right = self.register("left"), self.register("right")
        _, first = self.portal(left)
        _, second = self.portal(right)
        admin_token = self.auth.login(admin.username, PASSWORD).token
        staff = build_admin_services(self.database, self.auth, admin_token)
        event = self.event("book", capacity=1)

        identity = first.register_for_event(event.event_id)
        before, = self.registrations(event.event_id)
        self.assertEqual(before[:3], (identity, left.attendee_id, "registered"))
        with self.assertRaises(RegistrationDuplicateError):
            first.register_for_event(event.event_id)
        self.assertEqual(second.list_my_registrations(), [])
        for operation in (second.get_my_registration, second.cancel_my_registration):
            with self.assertRaises(RegistrationNotFoundError):
                operation(identity)
        self.assertEqual(self.registrations(event.event_id), [before])
        report = staff["dashboard_service"].get_event_report(event.event_id)
        self.assertEqual(report.registrations.registered, 1)
        registration, = staff["registration_service"].list_registrations(event.event_id)
        self.assertEqual(registration.registration_id, identity)
        self.assertEqual(report.emails.total, 0)

        first.cancel_my_registration(identity)
        self.assertEqual(first.get_my_registration(identity).registration_status, "cancelled")
        self.assertEqual(second.get_public_event(event.event_id).remaining, 1)
        other_id = second.register_for_event(event.event_id)
        with self.assertRaises(RegistrationCapacityError):
            first.register_for_event(event.event_id)
        self.assertEqual(self.registrations(event.event_id)[0][2], "cancelled")
        second.cancel_my_registration(other_id)
        self.assertEqual(first.register_for_event(event.event_id), identity)
        self.assertEqual(self.registrations(event.event_id)[0], before)
        self.assertEqual(self.query("SELECT COUNT(*) FROM email_logs WHERE event_id=%s",
                                    (event.event_id,)), [(0,)])

    def test_history_uses_registration_status_even_when_event_completed(self):
        owner = self.register("member")
        _, portal = self.portal(owner)
        statuses = ("registered", "attended", "absent", "cancelled")
        ids = {
            status: self.seed_status(self.event(status, status="completed"), owner, status)
            for status in statuses
        }
        rows = portal.list_my_registrations()
        self.assertEqual({row.registration_status: row.registration_id for row in rows}, ids)
        self.assertTrue(all(row.event_phase == "completed" and not row.can_cancel for row in rows))
        self.assertTrue(all(not hasattr(row, "notes") for row in rows))
        checked = portal.get_my_registration(ids["attended"])
        self.assertEqual(checked.check_in_at, self.now)
        home = portal.get_home()
        self.assertEqual((home.registered, home.upcoming, home.attended), (1, 0, 1))
        for status in ("attended", "absent"):
            event = self.event("active" + status)
            registration = self.seed_status(event, owner, status)
            with self.assertRaises(RegistrationStatusError):
                portal.cancel_my_registration(registration)
            self.assertEqual(self.registrations(event.event_id)[0][2], status)

    def test_last_seat_is_atomic_for_user_user_and_admin_user(self):
        admin = self.admin("owner")
        one, two = self.register("one"), self.register("two")
        _, first = self.portal(one)
        _, second = self.portal(two)
        admin_token = self.auth.login(admin.username, PASSWORD).token
        staff = build_admin_services(self.database, self.auth, admin_token)
        for admin_is_second in (False, True):
            with self.subTest(admin_is_second=admin_is_second):
                event = self.event("race" + str(admin_is_second), capacity=1)
                barrier = Barrier(2, timeout=6)

                def attempt(operation):
                    barrier.wait()
                    try:
                        return operation(event.event_id)
                    except RegistrationCapacityError:
                        return None

                admin_register = staff["registration_service"].register
                right = (lambda event_id: admin_register(event_id, two.attendee_id)
                         ) if admin_is_second else second.register_for_event
                with ThreadPoolExecutor(max_workers=2) as pool:
                    results = list(pool.map(attempt, (first.register_for_event, right)))
                self.assertEqual(sum(result is not None for result in results), 1)
                actual, = self.registrations(event.event_id)
                self.assertIn(actual[1], (one.attendee_id, two.attendee_id))
                self.assertEqual(actual[2], "registered")

    def test_rechecks_start_status_and_session_at_write_entry(self):
        admin = self.admin("owner")
        user = self.register("member")
        token, portal = self.portal(user)
        admin_token = self.auth.login(admin.username, PASSWORD).token
        accounts = AdminAccounts(self.auth, admin_token)
        now_closed = self.event("time")
        cancelled = self.event("status")
        identity = portal.register_for_event(now_closed.event_id)
        self.assertEqual(portal.get_public_event(cancelled.event_id).event_id, cancelled.event_id)
        self.events.set_status(cancelled.event_id, "cancelled")
        with self.assertRaises(RegistrationWindowError):
            portal.register_for_event(cancelled.event_id)
        self.now = now_closed.start_at
        with self.assertRaises(RegistrationWindowError):
            portal.cancel_my_registration(identity)
        self.assertEqual(self.registrations(now_closed.event_id)[0][2], "registered")
        future = self.event("other")
        waiting, release = Event(), Event()

        def queued_write():
            waiting.set()
            if not release.wait(8):
                raise TimeoutError
            return portal.register_for_event(future.event_id)

        with ThreadPoolExecutor(max_workers=1) as pool:
            task = pool.submit(queued_write)
            try:
                self.assertTrue(waiting.wait(8))
                accounts.set_account_active(user.account_id, False)
            finally:
                release.set()
            with self.assertRaises(SessionExpiredError):
                task.result(timeout=8)
        accounts.set_account_active(user.account_id, True)
        for invalid in (None, "fixture-unknown", token):
            invalid_portal = UserEventService(self.database, self.auth, invalid)
            with self.assertRaises(SessionExpiredError):
                invalid_portal.register_for_event(future.event_id)
        with self.assertRaises(PermissionDeniedError):
            UserEventService(self.database, self.auth, admin_token).list_public_events()
        self.assertEqual(self.registrations(future.event_id), [])
