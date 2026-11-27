"""Luồng xác thực qua app.main, widget Tkinter và MySQL test thật."""

from contextlib import contextmanager
from datetime import timedelta
from threading import Event, current_thread
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
from unittest.mock import patch

from event_manager import app
from event_manager.account import SessionExpiredError
from event_manager.auth_service import LOGIN_ERROR
from event_manager.passwords import verify_password
from event_manager.ui.session_controller import ADMIN_MISSING, SessionController
from event_manager.ui.views.account_view import AccountView
from event_manager.ui.views.auth_view import AccountForm
from event_manager.ui.views.dashboard_view import DashboardView
from event_manager.ui.views.event_dialog import EventDialog, EventStatusDialog
from event_manager.ui.views.event_view import EventView
from event_manager.ui.views.registration_view import RegistrationView
from event_manager.ui.views.user_portal import UserHome
from event_manager.ui.worker import has_active_writes
from event_manager.venue import VenueInput
from event_manager.venue_service import VenueService
from mysql_support import TestDatabaseClient, load_test_config
from test_accounts_mysql import NEW_PASSWORD, PASSWORD
from test_events_gui import choose, descendants
from test_user_portal_mysql import UserPortalFixture
from tk_support import TkGuiCase, enter_text


class DelayedReadClient(TestDatabaseClient):
    """Giữ kết quả đọc thật sau khi kết nối đã đóng."""

    def __init__(self, config):
        super().__init__(config)
        self.remaining = None
        self.started, self.release = Event(), Event()
        self.paused_worker = None

    @contextmanager
    def connection(self):
        pause = False
        if self.remaining is not None:
            self.remaining -= 1
            if self.remaining == 0:
                self.remaining = None
                pause = True
        with super().connection() as connection:
            yield connection
        if pause:
            self.paused_worker = current_thread()
            self.started.set()
            if not self.release.wait(10):
                raise TimeoutError("Chờ kết quả đọc MySQL test.")


class AuthenticationMySQLE2ETests(UserPortalFixture, TkGuiCase):
    def setUp(self):
        super().setUp()
        self.roots = [self.root]
        self.addCleanup(self.wait_for_writes)

    def wait_for_writes(self):
        self.wait_for(
            lambda: not any(has_active_writes(root) for root in self.roots),
            "hoàn thành giao dịch đang ghi",
        )

    def launch(self, root=None, client_type=TestDatabaseClient):
        root = self.root if root is None else root
        controllers = []

        def observe(*args):
            controller = SessionController(*args)
            controllers.append(controller)
            return controller

        with (
            patch.object(app, "tk", SimpleNamespace(Tk=lambda: root)),
            patch.object(root, "mainloop", lambda: None),
            patch.object(app, "load_database_config", load_test_config),
            patch.object(app, "DatabaseClient", client_type),
            patch.object(app, "SessionController", observe),
        ):
            self.assertEqual(app.main(), 0)
            controller, = controllers
            self.ready(controller, "login")
        self.assertIsInstance(controller.database, client_type)
        self.assertIsNotNone(controller.auth)
        self.assertIsNone(controller.session)
        return controller

    def ready(self, controller, page):
        self.wait_for(
            lambda: controller.page == page and (
                not isinstance(controller.screen, AccountForm) or not controller.screen.busy
            ),
            f"màn hình {page} tải xong",
        )

    def enter(self, controller, **values):
        for name, value in values.items():
            enter_text(controller.screen.entries[name], value)

    def login(self, controller, identifier, role, password=PASSWORD):
        self.enter(controller, identifier=identifier, password=password)
        controller.screen.submit_button.invoke()
        self.ready(controller, role)
        self.assertEqual(controller.session.role, role)

    def failed_login(self, controller, identifier, password=PASSWORD):
        self.enter(controller, identifier=identifier, password=password)
        controller.screen.submit_button.invoke()
        self.ready(controller, "login")
        self.assertIsNone(controller.session)
        self.assertEqual(controller.screen.message.cget("text"), LOGIN_ERROR)
        self.assertFalse(bool(controller.screen.entries["password"].get()))

    def logout(self, controller):
        button, = [
            widget for widget in descendants(controller.screen)
            if isinstance(widget, ttk.Button) and widget.cget("text") == "Đăng xuất"
        ]
        button.invoke()
        self.ready(controller, "login")

    def admin_page(self, controller, name, view_type):
        window = controller.screen
        window._navigation_buttons[name].invoke()
        self.wait_for(
            lambda: any(isinstance(child, view_type)
                        for child in window._content_panel.winfo_children()),
            f"Admin mở {name}",
        )
        view, = window._content_panel.winfo_children()
        return view

    def user_rows(self, controller, *ids):
        view = controller.screen
        self.wait_for(
            lambda: hasattr(view, "tree") and view.tree.winfo_exists()
            and "Đang tải" not in view.status.cget("text")
            and view.tree.get_children() == tuple(str(identity) for identity in ids),
            "danh sách User khớp dữ liệu",
        )
        return view

    def detail(self, controller, identity):
        view = controller.screen
        view.tree.selection_set(str(identity))
        view.detail_button.invoke()
        self.wait_for(
            lambda: view.heading.cget("text") == "Chi tiết sự kiện",
            "chi tiết sự kiện tải xong",
        )
        return view

    def evidence(self, _label, _controller):
        """Điểm ghi ảnh tùy chọn cho lần thu minh chứng ở ngoài runner."""

    def test_admin_bootstrap_login_dashboard_and_logout(self):
        admin = self.admin("owner")
        controller = self.launch()
        self.login(controller, admin.username, "admin")
        dashboard, = controller.screen._content_panel.winfo_children()
        self.assertIsInstance(dashboard, DashboardView)
        self.wait_for(
            lambda: dashboard.refresh_button.instate(["!disabled"]),
            "dashboard thực tải xong",
        )
        self.assertIn("accounts", controller.screen._navigation_buttons)
        self.assertEqual(controller.account.account_id, admin.account_id)
        token = controller.session.token
        self.evidence("01-admin-dashboard", controller)
        self.logout(controller)
        with self.assertRaises(SessionExpiredError):
            controller.auth.require_session(token)

    def test_signup_and_login_with_username_and_email(self):
        controller = self.launch()
        self.assertEqual(controller.screen.message.cget("text"), ADMIN_MISSING)
        controller.screen.back_button.invoke()
        self.ready(controller, "registration")
        username = self.prefix + "signup"
        email = username + "@example.invalid"
        self.enter(
            controller, username=username, email=email, full_name=username,
            password=PASSWORD, confirmation=PASSWORD, phone="123",
        )
        submit = controller.screen.submit_button
        submit.invoke()
        submit.invoke()
        self.ready(controller, "login")
        self.assertIn("Đã tạo tài khoản", controller.screen.message.cget("text"))
        self.assertIsNone(controller.session)
        row, = self.query(
            "SELECT a.role, a.email, t.full_name, t.email, t.phone "
            "FROM accounts a JOIN attendees t USING (attendee_id) WHERE a.username=%s",
            (username,),
        )
        self.assertEqual(row, ("user", email, username, email, "123"))
        self.evidence("02-dang-ky-user-thanh-cong", controller)
        self.login(controller, username, "user")
        self.logout(controller)
        self.login(controller, email, "user")
        view = self.user_rows(controller)
        self.assertIsInstance(view, UserHome)
        self.assertEqual(set(view.navigation), {"home", "discover", "mine", "history"})
        self.assertIn(username, view.heading.cget("text"))
        self.evidence("03-user-portal", controller)

    def schedule_event_from_widgets(self, controller):
        title = self.prefix + "Hội thảo"
        venue = VenueService(self.database).create_venue(
            VenueInput(self.prefix + "Phòng", "Địa chỉ kiểm thử", 1),
        )
        view = self.admin_page(controller, "events", EventView)
        self.wait_for(lambda: view._btn_add.instate(["!disabled"]), "danh sách sự kiện")
        view._btn_add.invoke()
        dialog, = [item for item in view.winfo_children() if isinstance(item, EventDialog)]
        self.wait_for(lambda: bool(dialog._venue_combo["values"]), "tải địa điểm")
        label, = [item for item in dialog._venue_combo["values"] if item.startswith(venue.name + " (")]
        choose(dialog._venue_combo, label)
        start = self.now + timedelta(hours=2)
        enter_text(dialog._title_entry, title)
        enter_text(dialog._start_at_entry, start.strftime("%Y-%m-%d %H:%M:%S"))
        enter_text(dialog._end_at_entry, (start + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"))
        dialog._btn_save.invoke()
        self.wait_for(lambda: not dialog.winfo_exists(), "lưu sự kiện nháp")
        (event_id, status), = self.query("SELECT event_id, status FROM events WHERE title=%s", (title,))
        self.assertEqual(status, "draft")
        self.wait_for(lambda: view._tree.exists(str(event_id)), "hiện sự kiện vừa lưu")
        view._tree.selection_set(str(event_id))
        self.wait_for(lambda: view._btn_status.instate(["!disabled"]), "nút đổi trạng thái")
        view._btn_status.invoke()
        status_form, = [item for item in view.winfo_children() if isinstance(item, EventStatusDialog)]
        choose(status_form._combo, "Đã lên lịch")
        status_form._btn_confirm.invoke()
        self.wait_for(lambda: not status_form.winfo_exists(), "lên lịch sự kiện")
        self.assertEqual(self.query("SELECT status FROM events WHERE event_id=%s", (event_id,)),
                         [("scheduled",)])
        return event_id, title

    def test_user_booking_admin_report_cancel_and_reactivation(self):
        admin = self.admin("owner")
        user = self.register("member")
        controller = self.launch()
        self.login(controller, admin.username, "admin")
        event_id, title = self.schedule_event_from_widgets(controller)
        self.logout(controller)
        self.login(controller, user.username, "user")
        controller.screen.navigation["discover"].invoke()
        self.user_rows(controller, event_id)
        view = self.detail(controller, event_id)
        view.booking_button.invoke()
        self.wait_for(
            lambda: "Đăng ký thành công" in view.status.cget("text"),
            "đăng ký qua portal",
        )
        original, = self.registrations(event_id)
        registration_id = original[0]
        self.assertEqual(original[1:3], (user.attendee_id, "registered"))
        self.user_rows(controller, registration_id)
        self.evidence("04-dang-ky-su-kien-thanh-cong", controller)
        view.navigation["discover"].invoke()
        self.user_rows(controller, event_id)
        self.assertIn("Đã hết chỗ", view.tree.item(str(event_id), "values"))
        self.detail(controller, event_id)
        self.assertTrue(view.booking_button.instate(["disabled"]))
        view.booking_button.invoke()
        self.assertEqual(self.registrations(event_id), [original])

        self.logout(controller)
        self.login(controller, admin.username, "admin")
        listing = self.admin_page(controller, "registrations", RegistrationView)
        self.wait_for(lambda: listing._tree.exists(str(registration_id)), "Admin thấy đăng ký")
        row = listing._tree.item(str(registration_id), "values")
        self.assertEqual(row[1:3], (title, user.full_name))
        self.assertIn("registered", listing._tree.item(str(registration_id), "tags"))
        self.evidence("05-admin-thay-dang-ky-user", controller)
        dashboard = self.admin_page(controller, "overview", DashboardView)
        self.wait_for(lambda: bool(dashboard.report_combo["values"]), "catalog báo cáo")
        dashboard.notebook.select(2)
        label, = [value for value in dashboard.report_combo["values"] if value.endswith(f"[#{event_id}]")]
        choose(dashboard.report_combo, label)
        self.wait_for(lambda: dashboard.report_name.cget("text") == title, "báo cáo sự kiện")
        for key in ("registered", "unique_attendees", "valid"):
            self.assertEqual(dashboard.report_registrations.values[key].cget("text"), "1")

        self.logout(controller)
        self.login(controller, user.email, "user")
        view = controller.screen
        view.navigation["mine"].invoke()
        self.user_rows(controller, registration_id)
        self.detail(controller, registration_id).booking_button.invoke()
        self.wait_for(lambda: "Hủy đăng ký thành công" in view.status.cget("text"), "hủy đăng ký")
        self.user_rows(controller, registration_id)
        self.assertEqual(self.registrations(event_id)[0][2], "cancelled")
        self.evidence("06-user-huy-dang-ky", controller)
        view.navigation["discover"].invoke()
        self.user_rows(controller, event_id)
        self.assertIn("Còn 1", view.tree.item(str(event_id), "values"))
        self.detail(controller, event_id)
        self.assertEqual(view.booking_button.cget("text"), "Đăng ký lại")
        view.booking_button.invoke()
        self.wait_for(lambda: "Đăng ký lại thành công" in view.status.cget("text"), "đăng ký lại")
        self.assertEqual(self.registrations(event_id), [original])

    def test_admin_lock_revokes_another_launcher_session_and_unlock_requires_login(self):
        admin = self.admin("owner")
        user = self.register("member")
        staff = self.launch()
        self.login(staff, admin.username, "admin")
        other_root = tk.Tk()
        other_root.withdraw()
        other_root.report_callback_exception = self.callback_error
        self.roots.append(other_root)
        self.addCleanup(other_root.destroy)
        member = self.launch(other_root)
        self.login(member, user.username, "user")
        token = member.session.token
        self.assertIsNot(staff.auth, member.auth)

        accounts = self.admin_page(staff, "accounts", AccountView)
        key = str(user.account_id)
        self.wait_for(lambda: accounts.tree.exists(key), "Admin tải tài khoản User")
        accounts.tree.selection_set(key)
        self.wait_for(lambda: accounts.lock_button.instate(["!disabled"]), "có thể khóa")
        accounts.lock_button.invoke()
        self.wait_for(lambda: accounts.tree.set(key, "status") == "Đã khóa", "Admin khóa User")
        self.assertEqual(self.query("SELECT is_active FROM accounts WHERE account_id=%s",
                                    (user.account_id,)), [(0,)])
        self.evidence("07-admin-khoa-user", staff)
        member.screen.navigation["discover"].invoke()
        self.ready(member, "login")
        self.assertIn("hết hiệu lực", member.screen.message.cget("text"))
        self.evidence("08-user-mat-phien", member)
        self.failed_login(member, user.username)
        self.evidence("09-dang-nhap-that-bai", member)

        accounts.unlock_button.invoke()
        self.wait_for(lambda: accounts.tree.set(key, "status") == "Đang hoạt động", "Admin mở khóa User")
        with self.assertRaises(SessionExpiredError):
            member.auth.require_session(token)
        self.login(member, user.username, "user")

    def test_password_change_rejects_wrong_password_and_revokes_token(self):
        user = self.register("member")
        controller = self.launch()
        self.login(controller, user.username, "user")
        token = controller.session.token
        controller.screen.buttons["Tài khoản cá nhân"].invoke()
        self.ready(controller, "profile")
        self.assertTrue(controller.screen.entries["email"].instate(["readonly"]))
        controller.screen.password_button.invoke()
        self.ready(controller, "password")
        self.enter(controller, current="Sai mật khẩu fixture", new=NEW_PASSWORD, confirmation=NEW_PASSWORD)
        controller.screen.submit_button.invoke()
        self.ready(controller, "password")
        self.assertIn("không đúng", controller.screen.message.cget("text"))
        self.assertEqual(controller.auth.require_session(token).account_id, user.account_id)

        self.enter(controller, current=PASSWORD, new=NEW_PASSWORD, confirmation=NEW_PASSWORD)
        controller.screen.submit_button.invoke()
        self.ready(controller, "login")
        self.assertIn("Đã đổi mật khẩu", controller.screen.message.cget("text"))
        self.evidence("10-doi-mat-khau-thanh-cong", controller)
        with self.assertRaises(SessionExpiredError):
            controller.auth.require_session(token)
        (encoded,), = self.query("SELECT password_hash FROM accounts WHERE account_id=%s",
                                 (user.account_id,))
        self.assertTrue(encoded != NEW_PASSWORD and verify_password(NEW_PASSWORD, encoded))
        self.failed_login(controller, user.username)
        self.login(controller, user.username, "user", NEW_PASSWORD)

    def test_switching_user_discards_late_mysql_history_result(self):
        first = self.register("first")
        second = self.register("second")
        event = self.event("riêng", status="completed")
        identity = self.seed_status(event, first, "attended")
        controller = self.launch(client_type=DelayedReadClient)
        client = controller.database
        self.addCleanup(client.release.set)
        self.login(controller, first.username, "user")
        view = self.user_rows(controller)
        view.navigation["history"].invoke()
        self.user_rows(controller, identity)
        self.assertIn(event.title, view.tree.item(str(identity), "values"))
        # Kết nối thứ nhất xác minh phiên, kết nối thứ hai đọc lịch sử.
        client.remaining = 2
        jobs_before = set(self.root.tk.splitlist(self.root.tk.call("after", "info")))
        view.refresh_button.invoke()
        self.wait_for(client.started.is_set, "kết quả MySQL thật còn chờ trả về")
        old_jobs = set(self.root.tk.splitlist(self.root.tk.call("after", "info"))) - jobs_before
        self.assertTrue(old_jobs)
        self.logout(controller)
        self.login(controller, second.username, "user")
        view_b = self.user_rows(controller)
        view_b.navigation["history"].invoke()
        self.user_rows(controller)
        client.release.set()
        self.wait_for(
            lambda: not client.paused_worker.is_alive(),
            "worker đọc của User A kết thúc",
        )
        remaining = set(self.root.tk.splitlist(self.root.tk.call("after", "info")))
        self.assertFalse(old_jobs & remaining)
        self.assertFalse(view.winfo_exists())
        self.assertIs(controller.screen, view_b)
        self.assertEqual(controller.account.account_id, second.account_id)
        self.assertEqual(view_b.tree.get_children(), ())
