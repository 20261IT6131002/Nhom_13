"""Kiểm thử màn hình quản lý tài khoản bằng widget và worker thật."""

from dataclasses import replace
from datetime import datetime
from threading import Event
from tkinter import ttk
from unittest.mock import Mock

from event_manager.account import (
    Account, AccountStateError, AuthenticationError, SessionExpiredError,
)
from event_manager.authorization import AdminAccounts
from event_manager.database import DatabaseOperationError
from event_manager.ui.main_window import MainWindow
from event_manager.ui.views.account_view import AccountDetail, AccountView
from test_accounts_mysql import AccountFixture, PASSWORD
from tk_support import TkGuiCase, enter_text


DATE = datetime(2026, 11, 27, 9)
ADMIN = Account(
    1, "admin.demo", "admin@example.invalid", "admin", True,
    None, "Quản trị viên", None, DATE, DATE,
)
USER = Account(
    2, "an.demo", "a" * 64 + "@example.invalid", "user", True,
    2, "Nguyễn Văn An", "0123", DATE, DATE,
)
LOCKED = replace(USER, account_id=3, username="locked.demo", is_active=False)


class AccountGuiCase(TkGuiCase):
    def open_accounts(self, service, admin=ADMIN):
        self.window = MainWindow(
            self.root, account=admin, account_service=service,
        )
        self.window.pack(fill="both", expand=True)
        self.window._navigation_buttons["accounts"].invoke()
        self.view = self.window._content_panel.winfo_children()[0]
        self.assertIsInstance(self.view, AccountView)

    def select(self, account):
        self.view.tree.selection_set(str(account.account_id))
        self.wait_for(lambda: self.view._selected() == account, "chọn tài khoản")

    def choose(self, combo, index):
        combo.current(index)
        combo.event_generate("<<ComboboxSelected>>")

    def wait_status(self, text):
        self.wait_for(lambda: text in self.view.status.cget("text"), text)

    def detail(self):
        self.view.detail_button.invoke()
        self.wait_for(
            lambda: any(isinstance(child, AccountDetail) for child in self.view.winfo_children()),
            "mở chi tiết",
        )
        return next(
            child for child in self.view.winfo_children()
            if isinstance(child, AccountDetail)
        )


class AccountWidgetTests(AccountGuiCase):
    def setUp(self):
        super().setUp()
        self.service = Mock(spec=AdminAccounts)
        self.service.list_accounts.return_value = [ADMIN, USER, LOCKED]
        self.service.get_account.return_value = USER
        self.open_accounts(self.service)
        self.wait_status("Hiển thị 3 tài khoản")

    def test_search_combined_filters_reset_refresh_and_empty_state(self):
        self.assertEqual([label.cget("text") for label in self.view.counts], ["3", "2", "1"])
        self.service.list_accounts.return_value = [LOCKED]
        self.choose(self.view.role_filter, 2)
        self.choose(self.view.state_filter, 2)
        enter_text(self.view.search, "locked")
        self.root.deiconify()
        self.root.update()
        self.view.search.focus_force()
        self.root.update()
        self.view.search.event_generate("<Return>")
        self.wait_status("Hiển thị 1 tài khoản")
        self.service.list_accounts.assert_called_with(
            search="locked", role="user", is_active=False,
        )
        self.assertEqual(self.view.tree.get_children(), (str(LOCKED.account_id),))
        self.assertEqual([label.cget("text") for label in self.view.counts], ["1", "0", "1"])
        self.service.list_accounts.return_value = []
        self.view.refresh_button.invoke()
        self.wait_status("Không có tài khoản phù hợp")
        self.assertEqual(self.view.tree.get_children(), ())
        self.view.clear_button.invoke()
        self.wait_status("Không có tài khoản phù hợp")
        self.service.list_accounts.assert_called_with(search="", role=None, is_active=None)
        self.assertEqual(self.view.search.get(), "")

    def test_readonly_detail_and_controls_at_three_sizes(self):
        self.root.deiconify()
        for size in ("960x600", "1180x720", "1366x768"):
            self.root.geometry(size)
            self.root.update()
            self.assertTrue(self.view.tree.winfo_ismapped())
            for button in (
                self.view.refresh_button, self.view.detail_button,
                self.view.lock_button, self.view.unlock_button,
            ):
                self.assertTrue(button.winfo_ismapped(), size)
                self.assertLessEqual(
                    button.winfo_rootx() + button.winfo_width(),
                    self.root.winfo_rootx() + self.root.winfo_width(),
                )
        self.select(USER)
        dialog = self.detail()
        entries = [
            child for child in dialog.winfo_children()[0].winfo_children()
            if isinstance(child, ttk.Entry)
        ]
        self.assertTrue(all(entry.instate(["readonly"]) for entry in entries))
        self.assertEqual(
            [entry.get() for entry in entries],
            ["2", USER.username, USER.full_name, USER.email, "User",
             "Đang hoạt động", "27/11/2026 09:00", USER.phone],
        )
        self.service.get_account.assert_called_once_with(USER.account_id)
        dialog.destroy()

    def test_confirm_cancel_lock_unlock_and_reject_repeat(self):
        self.select(ADMIN)
        self.assertTrue(self.view.lock_button.instate(["disabled"]))
        self.view.lock_button.invoke()
        self.confirm.assert_not_called()
        self.select(USER)
        self.confirm.return_value = False
        self.view.lock_button.invoke()
        self.assertIn("không thể đăng nhập", self.confirm.call_args.args[1])
        self.assertIn("phiên hiện tại sẽ mất hiệu lực", self.confirm.call_args.args[1])
        self.service.set_account_active.assert_not_called()

        started, release = Event(), Event()
        self.addCleanup(release.set)
        disabled = replace(USER, is_active=False)

        def lock(account_id, active):
            started.set()
            if not release.wait(5):
                raise TimeoutError
            self.service.list_accounts.return_value = [ADMIN, disabled, LOCKED]
            return disabled

        self.confirm.return_value = True
        self.service.set_account_active.side_effect = lock
        self.view.lock_button.invoke()
        self.wait_for(started.is_set, "worker khóa bắt đầu")
        self.view.lock_button.invoke()
        self.view.unlock_button.invoke()
        self.assertEqual(self.confirm.call_count, 2)
        release.set()
        self.wait_status("Đã khóa tài khoản")
        self.service.set_account_active.assert_called_once_with(USER.account_id, False)
        self.assertEqual(self.view.tree.selection(), (str(USER.account_id),))
        self.assertTrue(self.view.lock_button.instate(["disabled"]))
        self.service.set_account_active.side_effect = None
        self.service.set_account_active.return_value = USER
        self.service.list_accounts.return_value = [ADMIN, USER, LOCKED]
        self.view.unlock_button.invoke()
        self.wait_status("Đã mở khóa tài khoản")
        self.assertIn("không được khôi phục", self.confirm.call_args.args[1])
        self.service.set_account_active.assert_called_with(USER.account_id, True)

    def test_query_error_preserves_selection_and_state_error_does_not_sign_out(self):
        self.select(USER)
        private = "SELECT password_hash, host, token"
        self.service.list_accounts.side_effect = DatabaseOperationError(private)
        self.view.refresh_button.invoke()
        self.wait_status("Không thể tải danh sách")
        self.assertNotIn(private, self.view.status.cget("text"))
        self.assertEqual(self.view.tree.selection(), (str(USER.account_id),))
        self.service.list_accounts.side_effect = None
        self.view.refresh_button.invoke()
        self.wait_status("Hiển thị 3 tài khoản")
        self.service.set_account_active.side_effect = AccountStateError(
            "Cần ít nhất một Admin hoạt động.",
        )
        self.view.lock_button.invoke()
        self.wait_status("Cần ít nhất một Admin hoạt động")
        self.assertEqual(self.view.tree.set(str(USER.account_id), "status"), "Đang hoạt động")
        self.assertTrue(self.view.lock_button.instate(["!disabled"]))

    def test_older_filter_response_and_destroyed_view_are_discarded(self):
        started, release, finished = Event(), Event(), Event()
        self.addCleanup(release.set)

        def list_accounts(*, search, **_filters):
            if search == "old":
                started.set()
                if not release.wait(5):
                    raise TimeoutError
                finished.set()
                return [ADMIN]
            return [LOCKED]

        self.service.list_accounts.side_effect = list_accounts
        enter_text(self.view.search, "old")
        self.view.refresh_button.invoke()
        self.wait_for(started.is_set, "bộ lọc cũ bắt đầu")
        enter_text(self.view.search, "new")
        self.view.refresh_button.invoke()
        self.wait_status("Hiển thị 1 tài khoản")
        release.set()
        self.wait_for(finished.is_set, "worker cũ kết thúc")
        tick = Event()
        self.root.after(120, tick.set)
        self.wait_for(tick.is_set, "Tk xử lý phản hồi cũ")
        self.assertEqual(self.view.tree.get_children(), (str(LOCKED.account_id),))

        started.clear()
        release.clear()
        finished.clear()
        enter_text(self.view.search, "old")
        self.view.refresh_button.invoke()
        self.wait_for(started.is_set, "tải trước khi rời màn hình")
        self.window._navigation_buttons["overview"].invoke()
        release.set()
        self.wait_for(finished.is_set, "worker kết thúc sau khi chuyển trang")
        self.assertFalse(self.view.winfo_exists())


class AccountMySQLGuiTests(AccountFixture, AccountGuiCase):
    def test_filters_details_lock_and_unlock_refresh_authoritative_data(self):
        admin = self.admin("owner")
        user = self.register("member")
        token = self.auth.login(admin.username, PASSWORD).token
        user_token = self.auth.login(user.username, PASSWORD).token
        self.open_accounts(AdminAccounts(self.auth, token), admin)
        enter_text(self.view.search, self.prefix)
        self.choose(self.view.role_filter, 2)
        self.choose(self.view.state_filter, 1)
        self.wait_status("Hiển thị 1 tài khoản")
        self.select(user)
        detail = self.detail()
        self.assertEqual(detail.title(), "Chi tiết tài khoản")
        detail.destroy()
        self.view.lock_button.invoke()
        self.wait_status("Đã khóa tài khoản. Không có tài khoản phù hợp.")
        with self.assertRaises(SessionExpiredError):
            self.auth.require_session(user_token)
        with self.assertRaises(AuthenticationError):
            self.auth.login(user.username, PASSWORD)
        self.choose(self.view.state_filter, 2)
        self.wait_status("Hiển thị 1 tài khoản")
        locked = replace(user, is_active=False)
        self.view.tree.selection_set(str(locked.account_id))
        self.wait_for(
            lambda: self.view.unlock_button.instate(["!disabled"]), "có thể mở khóa",
        )
        self.view.unlock_button.invoke()
        self.wait_status("Đã mở khóa tài khoản. Không có tài khoản phù hợp.")
        self.assertEqual(self.auth.login(user.username, PASSWORD).user_id, user.account_id)
        with self.assertRaises(SessionExpiredError):
            self.auth.require_session(user_token)
