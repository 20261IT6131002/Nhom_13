"""Kiểm thử xác thực, mật khẩu, phiên và quyền cấp tài khoản."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from getpass import GetPassWarning
from inspect import getmembers, isfunction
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
from event_manager.app import _make_admin
from event_manager.auth_service import (
    AuthService, IDLE_TIMEOUT, SessionVerificationError, bootstrap_first_admin,
)
from event_manager.authorization import ADMIN_SERVICES, AdminAccounts, build_admin_services
from event_manager.database import DatabaseDuplicateError, DatabaseUnavailableError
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
        self.assertIn(f"Mật khẩu: {len(PASSWORD)} ký tự.", output)
        self.assertIn(f"Nhập lại mật khẩu: {len(PASSWORD)} ký tự.", output)

    def test_visible_mode_reads_both_fields_and_reports_their_lengths(self):
        password = "ề" * 15 + "!"
        repeated = password + " "
        sys.argv.append("--show-password")
        with (
            patch.object(sys.stdin, "isatty", return_value=True),
            patch.object(sys.stdout, "isatty", return_value=True),
            patch("builtins.input", side_effect=[
                "event_management_test", "admin", "a@example.invalid", "Admin",
                password, repeated,
            ]) as read,
            patch.object(bootstrap_admin, "getpass") as hidden,
        ):
            self.assertEqual(bootstrap_admin.main(), 0)
        hidden.assert_not_called()
        self.assertEqual(
            [call.args for call in read.call_args_list[-2:]],
            [("Mật khẩu: ",), ("Nhập lại mật khẩu: ",)],
        )
        self.bootstrap.assert_called_once_with(
            self.client, "admin", "a@example.invalid", "Admin", password, repeated,
        )
        output = self.output.getvalue()
        self.assertIn("Mật khẩu: 16 ký tự.", output)
        self.assertIn("Nhập lại mật khẩu: 17 ký tự.", output)
        self.assertNotIn(password, output)

    def test_visible_mode_refuses_redirected_output_before_reading(self):
        sys.argv.append("--show-password")
        with (
            patch.object(sys.stdin, "isatty", return_value=True),
            patch("builtins.input") as read,
        ):
            self.assertEqual(bootstrap_admin.main(), 2)
        read.assert_not_called()
        self.client.inspect.assert_not_called()

    def test_windows_hidden_input_combines_utf16_pairs_before_validation(self):
        entered = "a" * 15 + "\ud83d\ude00"
        with self.assertRaises(AccountValidationError):
            hash_password(entered)
        with (
            patch.object(sys, "platform", "win32"),
            patch.object(bootstrap_admin, "getpass", return_value=entered),
        ):
            password = bootstrap_admin.read_password("Mật khẩu", visible=False)
        self.assertEqual(password, "a" * 15 + "\U0001f600")
        self.assertTrue(verify_password(password, hash_password(password)))
        self.assertIn("Mật khẩu: 16 ký tự.", self.output.getvalue())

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

    def _admin_login(self):
        self.record = replace(self.record, role="admin", attendee_id=None)
        self.account = replace(self.account, role="admin", attendee_id=None)
        self.accounts.find_login.return_value = self.record
        self.accounts.credentials.return_value = self.record
        self.accounts.get.return_value = self.account
        return self.service.login(self.account.username, PASSWORD)

    def _mock_domain_operations(self):
        operations = {}
        for key, service_type, registered in ADMIN_SERVICES:
            methods = {
                name for name, _ in getmembers(service_type, isfunction)
                if not name.startswith("_")
            }
            self.assertEqual(set(registered), methods, key)
            operations[key] = {
                name: self.enterContext(patch.object(service_type, name))
                for name in methods
            }
        return operations

    def test_all_admin_methods_verify_then_forward_only_for_admin(self):
        operations = self._mock_domain_operations()
        token = self._admin_login().token
        protected = build_admin_services(self.database, self.service, token)
        with patch.object(
            self.service, "require_session", wraps=self.service.require_session,
        ) as check:
            for key, service in protected.items():
                self.assertEqual(set(vars(service)), set(operations[key]))
                for method, core in operations[key].items():
                    with self.subTest(service=key, method=method):
                        core.side_effect = lambda *_args, **_kwargs: (
                            check.assert_called_once_with(
                                token, role="admin", touch=False,
                            ) or core.return_value
                        )
                        self.assertIs(
                            getattr(service, method)(123, marker=True),
                            core.return_value,
                        )
                        core.assert_called_once_with(123, marker=True)
                        check.reset_mock()
        self.database.transaction.assert_not_called()

    def test_every_admin_endpoint_denies_missing_unknown_user_and_db_failure(self):
        operations = self._mock_domain_operations()
        user = self.service.login(self.account.username, PASSWORD)
        admin = self._admin_login()
        for token, record, exception in (
            (None, self.record, SessionExpiredError),
            ("", self.record, SessionExpiredError),
            ("unknown", self.record, SessionExpiredError),
            (user.token, replace(self.record, role="user"), PermissionDeniedError),
            (admin.token, DatabaseUnavailableError("private"), SessionVerificationError),
        ):
            self.accounts.get.reset_mock()
            self.accounts.credentials.side_effect = (
                record if isinstance(record, Exception) else None
            )
            self.accounts.credentials.return_value = record
            protected = build_admin_services(self.database, self.service, token)
            for key, service in protected.items():
                for method, core in operations[key].items():
                    with self.subTest(service=key, method=method, error=exception):
                        with self.assertRaises(exception) as raised:
                            getattr(service, method)(role="admin", account_id=9)
                        self.assertNotIn("private", str(raised.exception))
                        core.assert_not_called()
            api = AdminAccounts(self.service, token)
            for method, args, kwargs in (
                (api.list_accounts, (), {"role": "admin"}),
                (api.get_account, (9,), {}),
                (api.set_account_active, (9, False), {}),
            ):
                with self.assertRaises(exception):
                    method(*args, **kwargs)
            self.accounts.get.assert_not_called()
            self.accounts.list_accounts.assert_not_called()
            self.accounts.set_active.assert_not_called()
        self.database.transaction.assert_not_called()

    def test_bound_business_api_does_not_extend_idle_session(self):
        token = self._admin_login().token
        protected = build_admin_services(self.database, self.service, token)
        with patch("event_manager.venue_service.VenueRepository") as repository:
            venue_list = repository.return_value.list_venues
            self.now = IDLE_TIMEOUT - 1
            protected["venue_service"].list_venues()
            self.now = IDLE_TIMEOUT
            with self.assertRaises(SessionExpiredError):
                protected["venue_service"].list_venues()
            venue_list.assert_called_once()

    def test_production_factory_injects_only_session_bound_services(self):
        operations = self._mock_domain_operations()
        user = self.service.login(self.account.username, PASSWORD)
        with patch("event_manager.app.MainWindow") as window:
            _make_admin(None, self.database, auth=self.service, session_token=user.token)
            _, kwargs = window.call_args
        account_service = kwargs.pop("account_service")
        self.assertEqual(set(operations), kwargs.keys())
        self.assertEqual(len(kwargs), 10)
        for key, api in kwargs.items():
            name = next(iter(operations[key]))
            with self.assertRaises(PermissionDeniedError):
                getattr(api, name)()
            operations[key][name].assert_not_called()
        with self.assertRaises(PermissionDeniedError):
            account_service.list_accounts(role="admin")

    def test_work_submitted_before_revocation_is_denied_when_it_starts(self):
        token = self._admin_login().token
        core = self.enterContext(patch(
            "event_manager.email_service.EmailService.send_batch",
        ))
        task = build_admin_services(self.database, self.service, token)["email_service"]
        ready, start = Event(), Event()

        def work():
            ready.set()
            if not start.wait(5):
                raise TimeoutError
            return task.send_batch(1, [2], "invitation", None)

        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(work)
            try:
                self.assertTrue(ready.wait(5))
                self.service.logout(token)
            finally:
                start.set()
            with self.assertRaises(SessionExpiredError):
                future.result(5)
        core.assert_not_called()

    def test_logout_during_account_read_denies_inflight_verification(self):
        token = self._admin_login().token
        ready, finish = Event(), Event()

        def get_profile(_account_id):
            ready.set()
            if not finish.wait(5):
                raise TimeoutError
            return self.account

        self.accounts.get.side_effect = get_profile
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(self.service.require_session, token)
            try:
                self.assertTrue(ready.wait(5))
                self.service.logout(token)
            finally:
                finish.set()
            with self.assertRaises(SessionExpiredError):
                future.result(5)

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

    def test_activity_at_last_second_extends_idle_but_expired_token_stays_expired(self):
        session = self.service.login("abc", PASSWORD)
        self.now = 1799
        self.assertEqual(self.service.require_session(session.token), self.account)
        self.now = 3598
        self.assertEqual(
            self.service.require_session(session.token, touch=False), self.account,
        )
        for self.now in (3599, 3600):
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
