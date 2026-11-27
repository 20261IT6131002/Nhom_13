"""Kiểm thử xác thực, mật khẩu, phiên và quyền cấp tài khoản."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from getpass import GetPassWarning
from io import StringIO
import sys
from threading import Event
from unittest import TestCase
from unittest.mock import MagicMock, patch
import warnings

import bootstrap_admin

from event_manager.account import (
    Account, AccountConflictError, AccountValidationError, AuthenticationError,
    PermissionDeniedError, SessionExpiredError,
)
from event_manager.account_repository import AccountCredentials
from event_manager.auth_service import AuthService, bootstrap_first_admin
from event_manager.database import DatabaseDuplicateError
from event_manager.passwords import DUMMY_HASH, hash_password, verify_password


PASSWORD = "  Mật khẩu test Dài  "
DATE = datetime(2026, 11, 26)


class PasswordTests(TestCase):
    def test_hash_salts_and_preserves_password(self):
        first, second = hash_password(PASSWORD), hash_password(PASSWORD)
        self.assertNotEqual(first, second)
        self.assertNotIn(PASSWORD, first)
        self.assertTrue(verify_password(PASSWORD, first))
        self.assertTrue(verify_password(PASSWORD, second))
        self.assertFalse(verify_password(PASSWORD.strip(), first))

    def test_accepts_boundaries_and_rejects_malformed_hash_without_kdf(self):
        for length in (15, 128):
            password = "ề" * length
            self.assertTrue(verify_password(password, hash_password(password)))
        for password in ("a" * 14, "a" * 129, "a" * 14 + "\ud800"):
            with self.assertRaises(AccountValidationError):
                hash_password(password)
        with patch("event_manager.passwords.pbkdf2_hmac") as derive:
            for encoded in ("raw", DUMMY_HASH.replace("600000", "99999999"),
                            DUMMY_HASH[:-1], DUMMY_HASH + "0"):
                self.assertFalse(verify_password(PASSWORD, encoded))
            derive.assert_not_called()


class BootstrapScriptTests(TestCase):
    def setUp(self):
        self.config = self.enterContext(
            patch.object(bootstrap_admin, "load_database_config"),
        ).return_value
        self.client = self.enterContext(
            patch.object(bootstrap_admin, "DatabaseClient"),
        ).return_value
        self.bootstrap = self.enterContext(
            patch.object(bootstrap_admin, "bootstrap_first_admin"),
        )
        self.output = self.enterContext(patch("sys.stdout", StringIO()))
        self.stderr = self.enterContext(patch("sys.stderr", StringIO()))
        self.enterContext(patch.object(sys, "argv", [
            "bootstrap_admin.py", "--database", "event_management_test",
        ]))
        self.config.database = "event_management_test"
        info = self.client.inspect.return_value
        info.database_name = "event_management_test"
        info.has_expected_tables = True

    def test_confirms_database_then_reads_two_hidden_passwords(self):
        secrets = [PASSWORD, PASSWORD]
        with (
            patch("builtins.input", side_effect=[
                "event_management_test", "admin", "a@example.invalid", "Admin",
            ]),
            patch.object(bootstrap_admin, "getpass", side_effect=secrets),
        ):
            self.assertEqual(bootstrap_admin.main(), 0)
        self.bootstrap.assert_called_once_with(
            self.client, "admin", "a@example.invalid", "Admin", *secrets,
        )
        output = self.output.getvalue() + self.stderr.getvalue()
        self.assertNotIn(PASSWORD, output)

    def test_refuses_wrong_database_and_terminal_without_hidden_input(self):
        self.client.inspect.return_value.database_name = "event_management"
        with patch("builtins.input") as read, patch.object(
            bootstrap_admin, "getpass",
        ) as password:
            self.assertEqual(bootstrap_admin.main(), 1)
        read.assert_not_called()
        password.assert_not_called()
        info = self.client.inspect.return_value
        info.database_name = "event_management_test"

        def unavailable(_prompt):
            warnings.warn("fallback", GetPassWarning)

        with (
            patch("builtins.input",
                  side_effect=["event_management_test", "a", "b", "c"]),
            patch.object(bootstrap_admin, "getpass", side_effect=unavailable),
        ):
            self.assertEqual(bootstrap_admin.main(), 2)
        self.bootstrap.assert_not_called()


class AuthServiceTests(TestCase):
    def setUp(self):
        self.database = MagicMock()
        self.now = 0.0
        self.service = AuthService(self.database, clock=lambda: self.now)
        self.accounts = self.enterContext(patch(
            "event_manager.auth_service.AccountRepository",
        )).return_value
        self.attendees = self.enterContext(patch(
            "event_manager.auth_service.AttendeeRepository",
        )).return_value
        self.derive = self.enterContext(patch(
            "event_manager.auth_service.hash_password",
            return_value=DUMMY_HASH,
        ))
        self.verify = self.enterContext(patch(
            "event_manager.auth_service.verify_password", return_value=True,
        ))
        self.record = AccountCredentials(1, "user", True, 3, 1, DUMMY_HASH)
        self.account = Account(
            1, "abc", "a@example.invalid", "user", True, 3, "Nguyễn An",
            None, DATE, DATE,
        )
        self.accounts.find_login.return_value = self.record
        self.accounts.credentials.return_value = self.record
        self.accounts.get.return_value = self.account
        self.accounts.create.return_value = 1
        self.attendees.create.return_value = 3

    def register(self):
        return self.service.register(
            " Abc ", self.account.email, self.account.full_name,
            PASSWORD, PASSWORD,
        )

    def test_registration_reuses_transaction_and_hides_credentials(self):
        self.assertEqual(self.register(), self.account)
        self.database.transaction.assert_called_once_with()
        self.accounts.create.assert_called_once_with(
            "abc", self.account.email, DUMMY_HASH, role="user",
            attendee_id=3, display_name=None,
        )
        self.assertFalse(hasattr(self.account, "password_hash"))
        self.assertNotIn(DUMMY_HASH, repr(self.record))
        self.derive.assert_called_once_with(PASSWORD)

    def test_invalid_signup_and_role_rejected_before_transaction(self):
        for username, email, confirmation in (
            ("éabc", self.account.email, PASSWORD),
            (None, self.account.email, PASSWORD),
            ("abc", "invalid", PASSWORD),
            ("abc", self.account.email, "different"),
        ):
            with self.assertRaises(AccountValidationError):
                self.service.register(
                    username, email, "Nguyễn An", PASSWORD, confirmation,
                )
        with self.assertRaises(TypeError):
            self.service.register(
                "abc", self.account.email, "Nguyễn An", PASSWORD, PASSWORD,
                role="admin",
            )
        self.database.transaction.assert_not_called()

    def test_duplicate_mapping_at_either_write(self):
        for writer in (self.attendees.create, self.accounts.create):
            writer.side_effect = DatabaseDuplicateError("Raw driver error")
            with self.assertRaisesRegex(AccountConflictError, "Ban tổ chức"):
                self.register()
            writer.side_effect = None
        transaction = self.database.transaction.return_value
        error, *_ = transaction.__exit__.call_args.args
        self.assertIs(error, DatabaseDuplicateError)

    def test_unknown_wrong_locked_and_invalid_hash_fail_equally(self):
        cases = (
            None, self.record, replace(self.record, is_active=False),
            replace(self.record, password_hash="bad format"),
        )
        messages = set()
        self.verify.return_value = False
        for candidate in cases:
            self.accounts.find_login.return_value = candidate
            with self.assertRaises(AuthenticationError) as error:
                self.service.login("abc", PASSWORD)
            messages.add(str(error.exception))
        self.assertEqual(len(messages), 1)
        self.assertEqual(self.verify.call_count, 4)
        self.verify.assert_called_with(PASSWORD, DUMMY_HASH)

    def test_throttles_username_and_email_together_with_bounded_unknowns(self):
        self.verify.return_value = False
        for identifier in ("abc", "a@example.invalid") * 2 + ("abc",):
            with self.assertRaises(AuthenticationError):
                self.service.login(identifier, PASSWORD)
        self.now = 29
        with self.assertRaises(AuthenticationError):
            self.service.login("a@example.invalid", PASSWORD)
        self.assertEqual(self.verify.call_count, 5)
        self.now = 30
        self.verify.return_value = True
        session = self.service.login("a@example.invalid", PASSWORD)
        self.assertEqual(session.user_id, 1)
        self.accounts.find_login.return_value = None
        with patch("event_manager.auth_service.MAX_ATTEMPT_KEYS", 2):
            for alias in ("missing1", "missing2", "missing3"):
                with self.assertRaises(AuthenticationError):
                    self.service.login(alias, PASSWORD)
        self.assertEqual(
            tuple(self.service._attempts), ("missing2", "missing3"),
        )

    def test_session_rejects_invalid_tokens_and_admin_calls(self):
        session = self.service.login(" ABC ", PASSWORD)
        self.assertEqual(session.role, "user")
        self.assertNotIn(session.token, repr(session))
        self.assertEqual(
            self.service.require_session(session.token), self.account,
        )
        forged = replace(session, role="admin", user_id=99)
        for operation, args in (
            (self.service.list_accounts, ()),
            (self.service.get_account, (1,)),
            (self.service.set_account_active, (1, True)),
        ):
            with self.assertRaises(PermissionDeniedError):
                operation(forged.token, *args)
        for invalid in ("does not exist", forged):
            with self.assertRaises(SessionExpiredError):
                self.service.require_session(invalid)
        self.service.logout(session.token)
        with self.assertRaises(SessionExpiredError):
            self.service.require_session(session.token)

    def test_idle_and_absolute_expiration(self):
        session = self.service.login("abc", PASSWORD)
        self.now = 1800
        with self.assertRaises(SessionExpiredError):
            self.service.require_session(session.token)
        self.now = 0
        session = self.service.login("abc", PASSWORD)
        for self.now in range(900, 28800, 900):
            self.assertEqual(
                self.service.require_session(session.token), self.account,
            )
        self.now = 28800
        with self.assertRaises(SessionExpiredError):
            self.service.require_session(session.token)

    def test_passive_session_check_does_not_extend_idle_expiration(self):
        session = self.service.login("abc", PASSWORD)
        self.now = 1799
        self.assertEqual(
            self.service.require_session(session.token, touch=False),
            self.account,
        )
        self.now = 1800
        with self.assertRaises(SessionExpiredError):
            self.service.require_session(session.token, touch=False)

    def test_database_changes_revoke_existing_session(self):
        for record in (
            replace(self.record, is_active=False),
            replace(self.record, auth_version=2),
            replace(self.record, role="admin"),
        ):
            self.accounts.credentials.return_value = self.record
            session = self.service.login("abc", PASSWORD)
            self.accounts.credentials.return_value = record
            with self.assertRaises(SessionExpiredError):
                self.service.require_session(session.token)
            self.accounts.credentials.return_value = self.record
            with self.assertRaises(SessionExpiredError):
                self.service.require_session(session.token)

    def test_logout_during_database_check_still_revokes_worker(self):
        session = self.service.login("abc", PASSWORD)
        entered, release = Event(), Event()

        def read_credentials(_account_id):
            entered.set()
            if not release.wait(5):
                raise TimeoutError("Worker test chưa được mở khóa.")
            return self.record

        self.accounts.credentials.side_effect = read_credentials
        with ThreadPoolExecutor(max_workers=1) as pool:
            worker = pool.submit(self.service.require_session, session.token)
            try:
                self.assertTrue(entered.wait(5))
                self.service.logout(session.token)
            finally:
                release.set()
            with self.assertRaises(SessionExpiredError):
                worker.result(timeout=5)

    def test_change_password_requires_current_and_revokes_all_old_tokens(self):
        first = self.service.login("abc", PASSWORD)
        second = self.service.login("abc", PASSWORD)
        self.verify.return_value = False
        with self.assertRaises(AuthenticationError):
            self.service.change_password(
                first.token, "wrong", PASSWORD, PASSWORD,
            )
        self.accounts.set_password.assert_not_called()
        self.verify.return_value = True
        self.service.change_password(first.token, PASSWORD, PASSWORD, PASSWORD)
        self.accounts.set_password.assert_called_once_with(1, DUMMY_HASH)
        for token in (first.token, second.token):
            with self.assertRaises(SessionExpiredError):
                self.service.require_session(token)

    def test_update_profile_writes_only_name_and_phone_for_linked_user(self):
        session = self.service.login("abc", PASSWORD)
        self.service.update_profile(session.token, " Nguyễn An 2 ", "123")
        self.attendees.get.assert_called_once_with(3, for_update=True)
        self.attendees.update_profile.assert_called_once_with(
            3, "Nguyễn An 2", "123",
        )
        self.accounts.set_display_name.assert_not_called()

    def test_bootstrap_requires_lock_and_no_prior_admin(self):
        args = (self.database, "first-admin", "admin@example.invalid",
                "Nguyễn An", PASSWORD, PASSWORD)
        self.accounts.acquire_admin_lock.side_effect = [False, True, True]
        self.accounts.has_admin.side_effect = [True, False]
        with self.assertRaises(AccountConflictError):
            bootstrap_first_admin(*args)
        with self.assertRaises(AccountConflictError):
            bootstrap_first_admin(*args)
        self.accounts.create.assert_not_called()
        bootstrap_first_admin(*args)
        self.accounts.create.assert_called_once_with(
            "first-admin", "admin@example.invalid", DUMMY_HASH, role="admin",
            attendee_id=None, display_name="Nguyễn An",
        )
