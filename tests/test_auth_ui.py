"""Kiểm thử widget xác thực với service giả và worker thật."""

from dataclasses import replace
from datetime import datetime
from threading import Event
from unittest.mock import Mock

from event_manager.account import (
    Account, AccountConflictError, AccountValidationError, AuthenticationError,
    LoginSession, PermissionDeniedError, SessionExpiredError,
)
from event_manager.auth_service import AuthService, LOGIN_ERROR
from event_manager.authorization import AdminAccounts
from event_manager.config import ConfigurationError
from event_manager.database import (
    DatabaseInfo, DatabaseUnavailableError, EXPECTED_TABLE_NAMES,
    LEGACY_TABLE_NAMES,
)
from event_manager.ui import session_controller
from event_manager.ui.main_window import MainWindow
from event_manager.ui.session_controller import SessionController
from event_manager.ui.views.account_view import AccountView
from event_manager.ui.views.auth_view import AccountForm, MASK
from event_manager.ui.views.dashboard_view import DashboardView
from event_manager.ui.views.user_portal import UserHome
from event_manager.ui.worker import has_active_writes, run_async
from event_manager.user_event_service import UserHomeData
from event_manager.user_event_repository import PublicEvent
from tk_support import TkGuiCase, enter_text


NOW = datetime(2026, 11, 27)
PASSWORD = "  Mật khẩu widget thử  "
USER = Account(
    11, "demo.user", "user@example.invalid", "user", True, 21,
    "Nguyễn Minh Anh", "123", NOW, NOW,
)
ADMIN = Account(
    12, "demo.admin", "admin@example.invalid", "admin", True, None,
    "Trần Hà", None, NOW, NOW,
)
PRIVATE = "RAW-DB-TOKEN-QUERY"


def schema(tables=EXPECTED_TABLE_NAMES):
    return DatabaseInfo("MySQL thử", "event_management_test", tuple(sorted(tables)))


class AuthWidgetTests(TkGuiCase):
    def setUp(self):
        super().setUp()
        self.auth = Mock(spec=AuthService)
        self.auth.admin_exists.return_value = True
        self.db = Mock()
        self.db.inspect.return_value = schema()
        self.connect = Mock(return_value=self.db)
        self.patch_mock(session_controller, "AuthService", return_value=self.auth)
        self.portal = self.patch_mock(
            session_controller, "UserEventService",
        ).return_value
        self.portal.get_home.return_value = UserHomeData(0, 0, 0, ())
        def make_admin(master, _db, *, auth, session_token, **kwargs):
            return MainWindow(
                master, account_service=AdminAccounts(auth, session_token), **kwargs,
            )

        self.admin_factory = Mock(side_effect=make_admin)

    def open(self):
        self.ui = SessionController(self.root, self.connect, self.admin_factory)
        self.wait_for(lambda: not self.ui.screen.busy, "hoàn tất kiểm tra schema")

    def enter(self, **values):
        for key, value in values.items():
            enter_text(self.ui.screen.entries[key], value)

    def submit(self):
        self.ui.screen.submit_button.invoke()

    def wait_page(self, page):
        self.wait_for(lambda: self.ui.page == page, f"màn hình {page}")

    def wait_form(self):
        self.wait_for(
            lambda: isinstance(self.ui.screen, AccountForm) and not self.ui.screen.busy,
            "form hoàn tất xử lý",
        )

    def expect_identity(self, account, secret="widget-token"):
        self.auth.login.return_value = LoginSession(
            secret, account.account_id, account.role,
        )
        self.auth.require_session.return_value = account

    def sign_in(self, account=USER, identifier=None):
        self.expect_identity(account)
        self.enter(identifier=identifier or account.username, password=PASSWORD)
        self.submit()
        self.wait_page(account.role)

    def signup_fields(self):
        self.enter(
            username=USER.username, full_name=USER.full_name, email=USER.email,
            phone="", password=PASSWORD, confirmation=PASSWORD,
        )

    def button(self, title):
        def descend(parent):
            for widget in parent.winfo_children():
                if widget.winfo_class() == "TButton" and widget.cget("text") == title:
                    return widget
                found = descend(widget)
                if found is not None:
                    return found
            return None

        result = descend(self.ui.screen)
        self.assertIsNotNone(result, title)
        return result

    def test_login_form_mask_toggle_empty_and_username(self):
        self.open()
        form = self.ui.screen
        self.assertEqual(set(form.entries), {"identifier", "password"})
        self.assertEqual(form.entries["password"].cget("show"), MASK)
        form.toggles["password"].invoke()
        self.assertEqual(form.entries["password"].cget("show"), "")
        form.toggles["password"].invoke()
        self.assertEqual(form.entries["password"].cget("show"), MASK)
        self.submit()
        self.assertIn("Hãy nhập", form.message.cget("text"))
        self.auth.login.assert_not_called()
        self.sign_in()
        self.auth.login.assert_called_once_with(USER.username, PASSWORD)
        self.assertIsInstance(self.ui.screen, UserHome)
        self.admin_factory.assert_not_called()
        self.assertEqual(set(self.ui.screen.buttons), {
            "Tài khoản cá nhân", "Đổi mật khẩu", "Đăng xuất",
        })
        self.assertFalse(form.winfo_exists())

    def test_admin_email_requires_verified_role_before_navigation(self):
        self.open()
        self.sign_in(ADMIN, ADMIN.email)
        self.auth.login.assert_called_once_with(ADMIN.email, PASSWORD)
        window = self.ui.screen
        self.assertIsInstance(window._content_panel.winfo_children()[0], DashboardView)
        self.button("Tài khoản cá nhân")
        self.button("Đăng xuất")
        self.auth.require_session.side_effect = PermissionDeniedError(PRIVATE)
        window._navigation_buttons["events"].invoke()
        self.wait_page("login")
        self.assertFalse(window.winfo_exists())
        self.auth.logout.assert_called_once_with("widget-token")

    def test_mismatched_role_never_opens_admin(self):
        self.open()
        self.expect_identity(ADMIN)
        self.auth.require_session.return_value = USER
        self.enter(identifier=ADMIN.username, password=PASSWORD)
        self.submit()
        self.wait_form()
        self.assertEqual(self.ui.page, "login")
        self.admin_factory.assert_not_called()
        self.auth.logout.assert_called_once_with("widget-token")

    def test_account_navigation_role_access_and_central_session_expiry(self):
        self.auth.list_accounts.return_value = [USER, ADMIN]
        self.open()
        self.sign_in(ADMIN)
        window = self.ui.screen
        window._navigation_buttons["accounts"].invoke()
        self.wait_for(
            lambda: isinstance(window._content_panel.winfo_children()[0], AccountView),
            "mở quản lý tài khoản",
        )
        page = window._content_panel.winfo_children()[0]
        self.wait_for(lambda: len(page.tree.get_children()) == 2, "tải tài khoản")
        self.auth.list_accounts.assert_called_once_with(
            "widget-token", search="", role=None, is_active=None,
        )
        self.auth.get_account.side_effect = SessionExpiredError(PRIVATE)
        page.tree.selection_set(str(USER.account_id))
        self.root.update()
        page.detail_button.invoke()
        self.wait_page("login")
        self.assertFalse(page.winfo_exists())
        self.assertFalse(window.winfo_exists())
        self.assertIn("Phiên đã hết hiệu lực", self.ui.screen.message.cget("text"))
        self.assertNotIn(PRIVATE, self.ui.screen.message.cget("text"))
        self.sign_in(USER)
        self.assertIsInstance(self.ui.screen, UserHome)
        self.assertNotIn("Quản lý tài khoản", self.ui.screen.buttons)
        self.admin_factory.assert_called_once()

    def test_late_account_load_after_logout_cannot_replace_next_screen(self):
        started, finish, done = Event(), Event(), Event()
        self.addCleanup(finish.set)

        def list_accounts(*_args, **_kwargs):
            started.set()
            if not finish.wait(5):
                raise TimeoutError
            done.set()
            raise SessionExpiredError(PRIVATE)

        self.auth.list_accounts.side_effect = list_accounts
        self.open()
        self.sign_in(ADMIN)
        window = self.ui.screen
        window._navigation_buttons["accounts"].invoke()
        self.wait_for(started.is_set, "worker cũ bắt đầu")
        self.button("Đăng xuất").invoke()
        self.wait_page("login")
        self.sign_in(USER)
        finish.set()
        self.wait_for(done.is_set, "worker cũ kết thúc")
        self.assertFalse(window.winfo_exists())
        self.assertIsInstance(self.ui.screen, UserHome)
        self.assertEqual(self.ui.account, USER)

    def test_user_portal_revocation_and_old_session_data_stay_out_of_new_shell(self):
        old = PublicEvent(
            99, "Sự kiện của phiên cũ", None, NOW, NOW, "A", "B", 8, 7, None,
        )
        started, release, returned = Event(), Event(), Event()
        self.addCleanup(release.set)

        def delayed():
            started.set()
            if not release.wait(6):
                raise TimeoutError
            returned.set()
            return UserHomeData(9, 8, 7, (old,))

        self.portal.get_home.side_effect = delayed
        self.open()
        self.sign_in()
        previous = self.ui.screen
        self.wait_for(started.is_set, "worker User A bắt đầu")
        previous.buttons["Đăng xuất"].invoke()
        self.wait_page("login")
        other = replace(USER, account_id=98, full_name="Người dùng thứ hai")
        self.expect_identity(other, secret="other-fixture-token")
        self.portal.get_home.side_effect = None
        self.enter(identifier=other.username, password=PASSWORD)
        self.submit()
        self.wait_page("user")
        shell = self.ui.screen
        self.wait_for(
            lambda: hasattr(shell, "tree") and shell.tree.get_children() == (),
            "User B tải trang chủ",
        )
        release.set()
        self.wait_for(returned.is_set, "worker User A kết thúc")
        self.assertFalse(previous.winfo_exists())
        self.assertIn(other.full_name, shell.heading.cget("text"))
        self.assertEqual(shell.tree.get_children(), ())
        self.admin_factory.assert_not_called()
        self.portal.list_public_events.side_effect = SessionExpiredError(PRIVATE)
        shell.navigation["discover"].invoke()
        self.wait_page("login")
        self.assertFalse(shell.winfo_exists())
        self.assertIn("Phiên đã hết hiệu lực", self.ui.screen.message.cget("text"))
        self.assertNotIn(PRIVATE, self.ui.screen.message.cget("text"))

    def test_login_errors_safe_and_auth_kept_across_public_screens(self):
        self.open()
        self.auth.login.side_effect = [AuthenticationError(PRIVATE)] * 3 + [
            DatabaseUnavailableError(PRIVATE),
        ]
        for expected in [LOGIN_ERROR] * 3 + ["Không thể đăng nhập"]:
            self.enter(identifier=USER.username, password=PASSWORD)
            self.submit()
            self.wait_form()
            self.assertIn(expected, self.ui.screen.message.cget("text"))
            self.assertNotIn(PRIVATE, self.ui.screen.message.cget("text"))
            self.assertEqual(self.ui.screen.entries["password"].get(), "")
        self.ui.screen.back_button.invoke()
        self.ui.screen.back_button.invoke()
        self.assertIs(self.ui.auth, self.auth)
        self.connect.assert_called_once()
        self.admin_factory.assert_not_called()

    def test_enter_repeat_and_stale_login_revokes_result(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        self.open()
        started, release = Event(), Event()
        self.addCleanup(release.set)
        self.expect_identity(ADMIN)
        session = self.auth.login.return_value

        def login(_identifier, _password):
            started.set()
            if not release.wait(5):
                raise TimeoutError("Chưa mở worker đăng nhập.")
            return session

        self.auth.login.side_effect = login
        form = self.ui.screen
        self.enter(identifier=ADMIN.username, password=PASSWORD)
        form.entries["password"].focus_force()
        self.root.update()
        form.entries["password"].event_generate("<Return>")
        try:
            self.wait_for(started.is_set, "Enter khởi chạy đăng nhập")
            self.assertIn("Đang xác thực", form.message.cget("text"))
            form.entries["password"].event_generate("<Return>")
            form.submit_button.invoke()
            form.back_button.invoke()
            self.assertEqual(self.ui.page, "registration")
            self.ui.screen.back_button.invoke()
            self.assertTrue(self.ui.screen.submit_button.instate(["disabled"]))
        finally:
            release.set()
        self.wait_form()
        self.auth.login.assert_called_once_with(ADMIN.username, PASSWORD)
        self.auth.logout.assert_called_once_with(session.token)
        self.admin_factory.assert_not_called()
        self.assertIsNone(self.ui.session)

    def test_registration_success_does_not_sign_in_or_accept_role(self):
        self.open()
        self.ui.screen.back_button.invoke()
        form = self.ui.screen
        self.assertEqual(set(form.entries), {
            "username", "full_name", "email", "phone", "password", "confirmation",
        })
        self.assertEqual(form.entries["confirmation"].cget("show"), MASK)
        self.auth.register.return_value = USER
        self.signup_fields()
        self.submit()
        self.submit()
        self.wait_page("login")
        self.auth.register.assert_called_once_with(
            full_name=USER.full_name, username=USER.username, email=USER.email,
            phone="", password=PASSWORD, confirmation=PASSWORD,
        )
        self.auth.login.assert_not_called()
        self.assertEqual(self.ui.screen.entries["identifier"].get(), USER.username)
        self.assertEqual(self.ui.screen.entries["password"].get(), "")
        self.assertIn("Đã tạo tài khoản", self.ui.screen.message.cget("text"))

    def test_registration_validation_and_backend_error_preserve_public_fields(self):
        self.open()
        self.ui.screen.back_button.invoke()
        self.submit()
        self.assertIn("Hãy nhập họ tên", self.ui.screen.message.cget("text"))
        self.signup_fields()
        self.enter(confirmation="Khác mật khẩu bên trên")
        self.submit()
        self.assertIn("không khớp", self.ui.screen.message.cget("text"))
        self.auth.register.assert_not_called()
        self.auth.register.side_effect = [
            AccountConflictError("Email hoặc tên đăng nhập đã được sử dụng."),
            AccountConflictError("Email đã có hồ sơ. Hãy liên hệ Ban tổ chức."),
            AccountValidationError("Địa chỉ email không hợp lệ."),
            DatabaseUnavailableError(PRIVATE),
        ]
        for expected in ("đã được sử dụng", "Ban tổ chức", "không hợp lệ", "Không thể tạo"):
            self.enter(password=PASSWORD, confirmation=PASSWORD)
            self.submit()
            self.wait_form()
            self.assertIn(expected, self.ui.screen.message.cget("text"))
            self.assertNotIn(PRIVATE, self.ui.screen.message.cget("text"))
            self.assertEqual(self.ui.screen.entries["full_name"].get(), USER.full_name)
            self.assertEqual(self.ui.screen.entries["password"].get(), "")
        self.auth.login.assert_not_called()

    def test_profile_readonly_fields_and_save_error_then_success(self):
        self.open()
        self.sign_in()
        self.button("Tài khoản cá nhân").invoke()
        self.wait_page("profile")
        for name in ("username", "email", "role"):
            self.assertTrue(self.ui.screen.entries[name].instate(["readonly"]))
        self.assertEqual(self.ui.screen.entries["email"].get(), USER.email)
        self.enter(full_name="Nguyễn An", phone="456")
        self.auth.update_profile.side_effect = [
            DatabaseUnavailableError(PRIVATE), replace(USER, full_name="Nguyễn An", phone="456"),
        ]
        self.submit()
        self.wait_form()
        self.assertIn("Không thể lưu hồ sơ", self.ui.screen.message.cget("text"))
        self.assertEqual(self.ui.screen.entries["phone"].get(), "456")
        self.submit()
        self.wait_form()
        self.assertIn("Đã cập nhật", self.ui.screen.message.cget("text"))
        self.assertEqual(self.ui.account.full_name, "Nguyễn An")
        self.auth.update_profile.assert_called_with("widget-token", "Nguyễn An", "456")

    def test_change_password_keeps_session_on_error_and_logout_on_success(self):
        self.open()
        self.sign_in()
        self.button("Đổi mật khẩu").invoke()
        self.wait_page("password")
        self.enter(current=PASSWORD, new=PASSWORD, confirmation="khác mật khẩu mới")
        self.submit()
        self.assertIn("không khớp", self.ui.screen.message.cget("text"))
        self.auth.change_password.assert_not_called()
        self.auth.change_password.side_effect = [AuthenticationError(PRIVATE), None]
        self.enter(confirmation=PASSWORD)
        self.submit()
        self.wait_form()
        self.assertIsNotNone(self.ui.session)
        self.assertEqual(self.ui.screen.message.cget("text"), "Mật khẩu hiện tại không đúng.")
        self.enter(current=PASSWORD, new=PASSWORD, confirmation=PASSWORD)
        self.submit()
        self.wait_page("login")
        self.assertIn("Hãy đăng nhập lại", self.ui.screen.message.cget("text"))
        self.assertIsNone(self.ui.session)
        self.auth.logout.assert_called_once_with("widget-token")

    def test_logout_waits_for_important_worker_and_new_user_gets_clean_screen(self):
        self.open()
        self.sign_in()
        release = Event()
        self.addCleanup(release.set)
        run_async(self.root, lambda: release.wait(5), lambda _: None, self.fail,
                  track_write=True)
        try:
            self.button("Đăng xuất").invoke()
            self.warning.assert_called_once()
            self.auth.logout.assert_not_called()
            self.assertEqual(self.ui.page, "user")
        finally:
            release.set()
        self.wait_for(lambda: not has_active_writes(self.root), "worker đã xong")
        old = self.ui.screen
        self.button("Đăng xuất").invoke()
        self.wait_page("login")
        self.assertFalse(old.winfo_exists())
        self.assertIsNone(self.ui.session_job)
        self.auth.logout.assert_called_once_with("widget-token")
        self.sign_in(ADMIN)
        self.button("Tài khoản cá nhân").invoke()
        self.wait_page("profile")
        self.assertEqual(self.ui.screen.entries["email"].get(), ADMIN.email)
        self.assertNotIn("phone", self.ui.screen.entries)

    def test_periodic_session_recheck_does_not_touch_and_expires_screen(self):
        self.open()
        self.sign_in()
        self.root.after_cancel(self.ui.session_job)
        self.auth.require_session.side_effect = SessionExpiredError(PRIVATE)
        self.ui._check()
        self.wait_page("login")
        self.auth.require_session.assert_called_with(
            "widget-token", role="user", touch=False,
        )
        self.assertNotIn(PRIVATE, self.ui.screen.message.cget("text"))
        self.assertIn("Phiên đã hết hiệu lực", self.ui.screen.message.cget("text"))

    def test_real_activity_can_refresh_session_without_rearming_timer(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        self.open()
        self.sign_in()
        job = self.ui.session_job
        self.ui.next_activity_check = 0
        self.root.event_generate("<ButtonRelease-1>", x=3, y=3)
        self.root.event_generate("<ButtonRelease-1>", x=3, y=3)
        self.wait_for(
            lambda: self.auth.require_session.call_count == 2,
            "kiểm tra phiên sau thao tác chuột",
        )
        self.auth.require_session.assert_called_with(
            "widget-token", role="user", touch=True,
        )
        self.assertEqual(self.ui.session_job, job)

    def test_password_success_survives_a_racing_passive_check(self):
        self.open()
        self.sign_in()
        self.button("Đổi mật khẩu").invoke()
        self.wait_page("password")
        entered, release = Event(), Event()
        self.addCleanup(release.set)

        def save(*_args):
            entered.set()
            if not release.wait(5):
                raise TimeoutError("Chưa mở worker đổi mật khẩu.")

        self.auth.change_password.side_effect = save
        self.enter(current=PASSWORD, new=PASSWORD, confirmation=PASSWORD)
        self.submit()
        self.wait_for(entered.is_set, "worker đổi mật khẩu")
        try:
            self.root.after_cancel(self.ui.session_job)
            self.auth.require_session.side_effect = SessionExpiredError(PRIVATE)
            self.ui._check()
            self.wait_for(
                lambda: self.ui.session_job is not None or self.ui.page == "login",
                "kiểm tra thụ động đã hoàn tất",
            )
            self.assertEqual(self.ui.page, "password")
        finally:
            release.set()
        self.wait_page("login")
        self.assertIn("Đã đổi mật khẩu", self.ui.screen.message.cget("text"))

    def test_old_profile_result_does_not_replace_new_session(self):
        self.open()
        self.sign_in()
        self.button("Tài khoản cá nhân").invoke()
        self.wait_page("profile")
        entered, release, finished = Event(), Event(), Event()
        self.addCleanup(release.set)

        def save(*_args):
            entered.set()
            if not release.wait(5):
                raise TimeoutError("Chưa mở worker hồ sơ.")
            finished.set()
            return replace(USER, full_name="Kết quả phiên cũ")

        self.auth.update_profile.side_effect = save
        self.submit()
        try:
            self.wait_for(entered.is_set, "worker lưu hồ sơ")
            self.root.after_cancel(self.ui.session_job)
            self.auth.require_session.side_effect = SessionExpiredError(PRIVATE)
            self.ui._check()
            self.wait_page("login")
            self.auth.require_session.side_effect = None
            self.sign_in(ADMIN)
        finally:
            release.set()
        self.wait_for(finished.is_set, "worker hồ sơ cũ hoàn tất")
        self.wait_for(lambda: not has_active_writes(self.root), "dọn worker hồ sơ")
        self.assertEqual(self.ui.account.full_name, ADMIN.full_name)
        self.assertEqual(self.ui.page, "admin")

    def test_setup_errors_and_retry_do_not_open_dashboard(self):
        self.connect.side_effect = [ConfigurationError(PRIVATE)] + [self.db] * 3
        self.db.inspect.side_effect = [
            DatabaseUnavailableError(PRIVATE), schema(LEGACY_TABLE_NAMES), schema(),
        ]
        self.auth.admin_exists.return_value = False
        self.open()
        for expected in ("Cấu hình MySQL", "Không thể kết nối", "chưa có bảng tài khoản"):
            self.assertIn(expected, self.ui.screen.message.cget("text"))
            self.assertNotIn(PRIVATE, self.ui.screen.message.cget("text"))
            self.ui.screen.back_button.invoke()
            self.assertEqual(self.ui.page, "login")
            self.submit()
            self.wait_form()
        self.assertIn("Chưa khởi tạo Admin", self.ui.screen.message.cget("text"))
        self.assertEqual(self.ui.screen.submit_button.cget("text"), "Đăng nhập")
        self.admin_factory.assert_not_called()

    def test_three_window_sizes_show_forms_and_registration_controls(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        self.open()
        for dimensions in ("960x600", "1180x720", "1366x768"):
            self.root.geometry(dimensions)
            self.root.update()
            form = self.ui.screen
            self.assertGreater(form.submit_button.winfo_width(), 250)
            self.assertLessEqual(form.form.winfo_reqheight(), form.canvas.winfo_height())
            form.back_button.invoke()
            self.root.update()
            form = self.ui.screen
            self.assertEqual(len(form.entries), 6)
            form.canvas.yview_moveto(1)
            self.root.update()
            bottom = form.back_button.winfo_rooty() + form.back_button.winfo_height()
            self.assertLessEqual(bottom, form.canvas.winfo_rooty() + form.canvas.winfo_height())
            form.back_button.invoke()

    def test_registration_keyboard_focus_and_admin_menu_at_simulated_150_dpi(self):
        self.root.tk.call("tk", "scaling", 2.0)
        self.root.geometry("960x600")
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        self.open()
        self.ui.screen.back_button.invoke()
        self.root.update()
        form = self.ui.screen
        form.canvas.yview_moveto(0)
        form.back_button.focus_force()
        self.root.update()
        self.assertLessEqual(
            form.back_button.winfo_rooty() + form.back_button.winfo_height(),
            form.canvas.winfo_rooty() + form.canvas.winfo_height(),
        )
        form.back_button.invoke()
        self.sign_in(ADMIN)
        window = self.ui.screen
        accounts = window._navigation_buttons["accounts"]
        accounts.focus_force()
        self.root.update()
        canvas = window._navigation_panel.canvas
        self.assertLessEqual(
            accounts.winfo_rooty() + accounts.winfo_height(),
            canvas.winfo_rooty() + canvas.winfo_height(),
        )
        logout = self.button("Đăng xuất")
        self.assertTrue(logout.winfo_ismapped())
        self.assertLessEqual(
            logout.winfo_rooty() + logout.winfo_height(),
            self.root.winfo_rooty() + self.root.winfo_height(),
        )
        logout.invoke()
        self.wait_page("login")
