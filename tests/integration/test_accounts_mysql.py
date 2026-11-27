"""Kiểm thử tài khoản trên event_management_test sau migration."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from decimal import Decimal
from threading import Barrier
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from event_manager.account import (
    AccountConflictError, AuthenticationError, PermissionDeniedError,
    SessionExpiredError,
)
from event_manager.account_repository import AccountRepository
from event_manager.attendee import (
    AttendeeInput, AttendeeInUseError, AttendeeValidationError,
)
from event_manager.attendee_service import AttendeeService
from event_manager.auth_service import AuthService, bootstrap_first_admin
from event_manager.authorization import AdminAccounts, build_admin_services
from event_manager.database import (
    DatabaseDuplicateError, DatabaseError, EXPECTED_TABLE_NAMES,
)
from event_manager.email_log import EmailContent
from event_manager.email_service import EmailService
from event_manager.event import EventInput
from event_manager.expense import ExpenseCategoryInput, ExpenseInput
from event_manager.passwords import hash_password
from event_manager.registration_repository import RegistrationRepository
from event_manager.sponsorship import SponsorInput, SponsorshipInput
from event_manager.venue import VenueInput
from mysql_support import TestDatabaseClient


PASSWORD = "Mật khẩu chỉ dùng trong test  "
NEW_PASSWORD = "Mật khẩu đã đổi trong test"


class AccountFixture:
    database: TestDatabaseClient | None = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if cls.database is None:
            raise unittest.SkipTest("Dùng python run_all_tests.py.")

    def setUp(self):
        super().setUp()
        self.prefix = f"account_it_{uuid4().hex}_"
        self.auth = AuthService(self.database)
        self.attendees = AttendeeService(self.database)
        self.addCleanup(self.cleanup_fixtures)

    def cleanup_fixtures(self):
        params = (len(self.prefix), self.prefix)
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                for table, column in (
                    ("accounts", "username"), ("attendees", "full_name"),
                ):
                    cursor.execute(
                        f"DELETE FROM {table} WHERE LEFT({column}, %s) = %s",
                        params,
                    )
                    cursor.execute(
                        f"SELECT COUNT(*) FROM {table} "
                        f"WHERE LEFT({column}, %s) = %s", params,
                    )
                    self.assertEqual(cursor.fetchone()[0], 0)

    def register(self, suffix, *, email_suffix=None):
        return self.auth.register(
            self.prefix + suffix,
            self.prefix + (email_suffix or suffix) + "@example.invalid",
            self.prefix + suffix, PASSWORD, PASSWORD, phone="123",
        )

    def admin(self, suffix):
        username = self.prefix + suffix
        return bootstrap_first_admin(
            self.database, username, username + "@example.invalid",
            username, PASSWORD, PASSWORD,
        )


    def _remove_business_fixtures(self):
        params = (len(self.prefix), self.prefix)
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                for table in ("email_logs", "registrations", "expenses", "sponsorships"):
                    cursor.execute(
                        f"DELETE child FROM {table} child "
                        "JOIN events e ON e.event_id = child.event_id "
                        "WHERE LEFT(e.title, %s) = %s", params,
                    )
                for table, column in (
                    ("events", "title"), ("venues", "name"),
                    ("expense_categories", "name"), ("sponsors", "name"),
                ):
                    cursor.execute(
                        f"DELETE FROM {table} WHERE LEFT({column}, %s) = %s",
                        params,
                    )

class AccountIntegrationTests(AccountFixture, unittest.TestCase):
    def test_protected_admin_pipeline_and_user_denials_on_mysql(self):
        self.addCleanup(self._remove_business_fixtures)
        admin = self.admin("owner")
        user, other = self.register("user"), self.register("other")
        admin_token = self.auth.login(admin.username, PASSWORD).token
        user_token = self.auth.login(user.username, PASSWORD).token
        permitted = build_admin_services(self.database, self.auth, admin_token)
        denied = build_admin_services(self.database, self.auth, user_token)
        venue = permitted["venue_service"].create_venue(VenueInput(
            self.prefix + "hall", "Phòng kiểm thử", 25,
        ))
        start = datetime.now().replace(microsecond=0) + timedelta(minutes=15)
        event_data = EventInput(
            venue.venue_id, self.prefix + "event", start,
            start + timedelta(hours=2), budget=Decimal("543.21"),
        )
        event = permitted["event_service"].create_event(event_data, status="scheduled")
        event_id = event.event_id
        category = permitted["expense_category_service"].create_category(
            ExpenseCategoryInput(self.prefix + "category"),
        )
        sponsor = permitted["sponsor_service"].create_sponsor(
            SponsorInput(self.prefix + "sponsor"),
        )
        expense = ExpenseInput(
            event_id, category.category_id, "Chi phí kiểm thử",
            Decimal("45.67"), start.date(),
        )
        sponsorship = SponsorshipInput(event_id, sponsor.sponsor_id, Decimal("2.34"))
        with self.database.transaction() as connection:
            reg_id = RegistrationRepository(connection).create(
                event_id, other.attendee_id, start - timedelta(hours=1), None,
            )

        self.assertTrue(permitted["dashboard_service"].get_event_report(event_id))
        self.assertEqual(
            permitted["attendee_service"].get_attendee(other.attendee_id).email,
            other.email,
        )
        self.assertEqual(
            AdminAccounts(self.auth, admin_token).get_account(user.account_id), user,
        )
        sender = Mock()
        content = EmailContent("Kiểm thử quyền", "Nội dung kiểm thử")
        events, regs = denied["event_service"], denied["registration_service"]
        email = denied["email_service"]
        accounts = AdminAccounts(self.auth, user_token)
        with patch.object(EmailService, "_sender_for_request", return_value=sender) as sender_for:
            for operation, args in (
                (denied["dashboard_service"].get_overview, ()),
                (denied["dashboard_service"].get_event_report, (event_id,)),
                (denied["attendee_service"].list_attendees, ()),
                (denied["attendee_service"].get_attendee, (other.attendee_id,)),
                (events.update_event, (event_id, event_data)),
                (events.delete_event, (event_id,)),
                (regs.check_in, (event_id, other.attendee_id)),
                (regs.cancel_registration, (reg_id,)),
                (denied["expense_service"].create_expense, (expense,)),
                (denied["sponsorship_service"].create_sponsorship, (sponsorship,)),
                (email.send_email, (event_id, other.attendee_id, "invitation", content)),
                (email.send_batch, (event_id, [other.attendee_id], "invitation", content)),
                (accounts.list_accounts, ()),
                (accounts.get_account, (other.account_id,)),
                (accounts.set_account_active, (other.account_id, False)),
            ):
                with self.assertRaises(PermissionDeniedError):
                    operation(*args)
            sender_for.assert_not_called()
            self.assertEqual(sender.mock_calls, [])

        with self.database.connection() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "SELECT title, budget, status FROM events WHERE event_id=%s",
                    (event_id,),
                )
                self.assertEqual(cursor.fetchone(), (event_data.title, Decimal("543.21"), "scheduled"))
                cursor.execute(
                    "SELECT status, check_in_at FROM registrations WHERE registration_id=%s",
                    (reg_id,),
                )
                self.assertEqual(cursor.fetchone(), ("registered", None))
                cursor.execute("SELECT is_active FROM accounts WHERE account_id=%s", (other.account_id,))
                self.assertEqual(cursor.fetchone(), (1,))
                for table in ("email_logs", "expenses", "sponsorships"):
                    cursor.execute(f"SELECT COUNT(*) FROM {table} WHERE event_id=%s", (event_id,))
                    self.assertEqual(cursor.fetchone(), (0,))
        self.assertEqual(
            permitted["expense_service"].create_expense(expense).amount, expense.amount,
        )
        self.assertEqual(
            permitted["sponsorship_service"].create_sponsorship(sponsorship).amount,
            sponsorship.amount,
        )

    def test_revoked_admin_tokens_never_reopen_protected_services(self):
        owner = self.admin("owner")
        name = self.prefix + "peer"
        with self.database.transaction() as connection:
            target_id = AccountRepository(connection).create(
                name, name + "@example.invalid", hash_password(PASSWORD),
                role="admin", attendee_id=None, display_name="Admin kiểm thử",
            )
        actor = AdminAccounts(self.auth, self.auth.login(owner.username, PASSWORD).token)
        external = AuthService(self.database)
        token = external.login(name, PASSWORD).token
        dashboard = build_admin_services(self.database, external, token)["dashboard_service"]
        self.assertTrue(dashboard.get_overview())
        with self.assertRaises(PermissionDeniedError):
            actor.set_account_active(owner.account_id, False)
        self.assertFalse(actor.set_account_active(target_id, False).is_active)
        with self.assertRaises(SessionExpiredError):
            dashboard.get_overview()
        with self.assertRaises(AuthenticationError):
            external.login(name, PASSWORD)
        with self.assertRaises(PermissionDeniedError):
            actor.set_account_active(owner.account_id, False)
        self.assertTrue(actor.set_account_active(target_id, True).is_active)
        with self.assertRaises(SessionExpiredError):
            dashboard.get_overview()
        new_token = external.login(name, PASSWORD).token
        second = build_admin_services(self.database, external, new_token)["dashboard_service"]
        self.assertTrue(second.get_overview())
        another = self.auth.login(name, PASSWORD)
        self.auth.change_password(another.token, PASSWORD, NEW_PASSWORD, NEW_PASSWORD)
        with self.assertRaises(SessionExpiredError):
            second.get_overview()

    def test_migrated_schema_and_key_constraints(self):
        self.assertEqual(
            set(self.database.inspect().table_names), EXPECTED_TABLE_NAMES,
        )
        account = self.register("keys")
        encoded = hash_password(PASSWORD)
        with self.database.connection() as connection:
            accounts = AccountRepository(connection)
            credentials = accounts.credentials(account.account_id)
        self.assertNotEqual(credentials.password_hash, PASSWORD)
        self.assertNotEqual(credentials.password_hash, encoded)
        self.assertFalse(hasattr(account, "password_hash"))
        username = self.prefix + "other"
        email = username + "@example.invalid"
        with self.assertRaises(DatabaseDuplicateError):
            with self.database.transaction() as connection:
                AccountRepository(connection).create(
                    username, email, encoded, role="user",
                    attendee_id=account.attendee_id, display_name=None,
                )
        with self.assertRaises(DatabaseDuplicateError):
            with self.database.transaction() as connection:
                AccountRepository(connection).create(
                    username, account.email, encoded, role="admin",
                    attendee_id=None, display_name="Admin fixture",
                )
        for role, attendee_id, name in (
            ("other", None, "Tester"),
            ("user ", None, "Tester"),
            ("user", None, "Tester"),
            ("user", 0, None),
        ):
            with self.subTest(role=role, attendee_id=attendee_id):
                with self.assertRaises(DatabaseError):
                    with self.database.transaction() as connection:
                        AccountRepository(connection).create(
                            username, email, encoded, role=role,
                            attendee_id=attendee_id, display_name=name,
                        )
        with self.database.connection() as connection:
            accounts = AccountRepository(connection)
            self.assertIsNone(accounts.find_login(username))

    def test_duplicate_registration_rolls_back_and_keeps_legacy_attendee(self):
        legacy = self.attendees.create_attendee(AttendeeInput(
            self.prefix + "legacy",
            self.prefix + "legacy@example.invalid", "555", "Nhóm 13",
        ))
        account = self.register("known")
        with self.assertRaises(AccountConflictError):
            self.register("known", email_suffix="orphan")
        with self.assertRaises(AccountConflictError):
            self.register("other", email_suffix="KNOWN")
        with self.assertRaises(AccountConflictError):
            self.register("new", email_suffix="legacy")
        self.assertEqual(set(self.attendees.list_attendees(self.prefix)), {
            legacy, self.attendees.get_attendee(account.attendee_id),
        })
        with self.database.connection() as connection:
            accounts = AccountRepository(connection)
            self.assertIsNone(accounts.find_login(legacy.email))
            orphan_email = self.prefix + "orphan@example.invalid"
            self.assertIsNone(accounts.find_login(orphan_email))

    def test_concurrent_registration_creates_one_account_and_attendee(self):
        barrier = Barrier(2, timeout=8)

        def create(suffix):
            barrier.wait()
            try:
                return self.register("race", email_suffix=suffix)
            except AccountConflictError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(create, ("one", "two")))
        winner, = [result for result in results if result is not None]
        self.assertEqual(len(self.attendees.list_attendees(self.prefix)), 1)
        self.assertEqual(
            self.auth.login(winner.email, PASSWORD).user_id, winner.account_id,
        )

    def test_concurrent_registration_with_same_email_never_leaves_orphan(self):
        barrier = Barrier(2, timeout=8)

        def create(suffix):
            barrier.wait()
            try:
                return self.register(suffix, email_suffix="shared")
            except AccountConflictError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(create, ("one", "two")))
        winner, = [value for value in outcomes if value is not None]
        email = self.prefix + "shared@example.invalid"
        with self.database.connection() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "SELECT a.account_id, t.attendee_id FROM attendees t "
                    "LEFT JOIN accounts a ON a.attendee_id = t.attendee_id "
                    "WHERE t.email = %s",
                    (email,),
                )
                self.assertEqual(cursor.fetchall(), [(winner.account_id, winner.attendee_id)])
                cursor.execute(
                    "SELECT account_id FROM accounts WHERE email = %s", (email,),
                )
                self.assertEqual(cursor.fetchall(), [(winner.account_id,)])

    def test_linked_attendee_cannot_be_deleted_or_have_email_edited(self):
        account = self.register("keep")
        with self.assertRaises(AttendeeInUseError):
            self.attendees.delete_attendee(account.attendee_id)
        with self.assertRaises(AttendeeValidationError):
            self.attendees.update_attendee(
                account.attendee_id,
                AttendeeInput(self.prefix + "edited", "other@example.invalid"),
            )
        updated = self.attendees.update_attendee(
            account.attendee_id,
            AttendeeInput(self.prefix + "edited", account.email, "555"),
        )
        session = self.auth.login(account.username, PASSWORD)
        self.assertEqual(self.auth.require_session(session.token).full_name,
                         updated.full_name)
        edited = self.auth.update_profile(
            session.token, self.prefix + "self", "666",
        )
        self.assertEqual(edited.email, account.email)
        self.assertEqual(
            self.attendees.get_attendee(account.attendee_id).phone, "666",
        )

    def test_password_and_admin_lock_revoke_other_service_sessions(self):
        account = self.register("user")
        admin = self.admin("owner")
        administrator = self.auth.login(admin.email, PASSWORD)
        external = AuthService(self.database)
        first = self.auth.login(account.email, PASSWORD)
        second = external.login(account.username, PASSWORD)
        self.auth.change_password(
            first.token, PASSWORD, NEW_PASSWORD, NEW_PASSWORD,
        )
        with self.assertRaises(SessionExpiredError):
            external.require_session(second.token)
        with self.assertRaises(AuthenticationError):
            self.auth.login(account.username, PASSWORD)
        user = external.login(account.username, NEW_PASSWORD)
        with self.assertRaises(PermissionDeniedError):
            external.list_accounts(user.token)
        with self.assertRaises(PermissionDeniedError):
            self.auth.set_account_active(
                administrator.token, admin.account_id, False,
            )
        disabled = self.auth.set_account_active(
            administrator.token, account.account_id, False,
        )
        self.assertFalse(disabled.is_active)
        with self.assertRaises(AuthenticationError):
            external.login(account.email, NEW_PASSWORD)
        enabled = self.auth.set_account_active(
            administrator.token, account.account_id, True,
        )
        self.assertTrue(enabled.is_active)
        with self.assertRaises(SessionExpiredError):
            external.require_session(user.token)
        self.assertEqual(
            self.auth.list_accounts(administrator.token, search=self.prefix,
                                    role="user", is_active=True),
            [enabled],
        )

    def test_concurrent_bootstrap_creates_only_first_admin(self):
        barrier = Barrier(2, timeout=8)

        def create(suffix):
            barrier.wait()
            try:
                return self.admin(suffix)
            except AccountConflictError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(create, ("one", "two")))
        admin, = [result for result in results if result is not None]
        self.assertEqual(admin.role, "admin")
        self.assertIsNone(admin.attendee_id)
        with self.assertRaises(AccountConflictError):
            self.admin("three")
        self.assertEqual(self.attendees.list_attendees(self.prefix), [])

    def test_concurrent_admin_locks_leave_one_active_admin(self):
        first = self.admin("one")
        username = self.prefix + "two"
        with self.database.transaction() as connection:
            accounts = AccountRepository(connection)
            second_id = accounts.create(
                username, username + "@example.invalid",
                hash_password(PASSWORD), role="admin", attendee_id=None,
                display_name="Admin fixture",
            )
        first_token = self.auth.login(first.username, PASSWORD).token
        second_token = self.auth.login(username, PASSWORD).token
        barrier = Barrier(2, timeout=8)

        def lock_account(request):
            token, target = request
            barrier.wait()
            try:
                return self.auth.set_account_active(token, target, False)
            except SessionExpiredError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lock_account, (
                (first_token, second_id), (second_token, first.account_id),
            )))
        locked, = [result for result in results if result is not None]
        self.assertFalse(locked.is_active)
        with self.database.connection() as connection:
            accounts = AccountRepository(connection)
            admins = accounts.list_accounts(self.prefix, "admin", True)
        self.assertEqual(len(admins), 1)
