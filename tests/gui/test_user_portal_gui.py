"""Luồng thao tác User Portal bằng widget, worker và xác nhận thật."""

from dataclasses import replace
from datetime import datetime, timedelta
from threading import Event
from tkinter import ttk
from unittest.mock import Mock

from event_manager.database import DatabaseOperationError
from event_manager.registration import RegistrationCapacityError
from event_manager.ui.theme import setup_theme
from event_manager.ui.views.user_portal import UserHome
from event_manager.ui.worker import has_active_writes
from event_manager.user_event_repository import MyRegistration, PublicEvent
from event_manager.user_event_service import UserEventService, UserHomeData
from test_user_portal_mysql import UserPortalFixture
from tk_support import TkGuiCase, enter_text


START = datetime(2035, 4, 12, 8)
EVENT = PublicEvent(
    1, "Hội thảo mẫu", "Mô tả kiểm thử", START, START + timedelta(hours=1),
    "Hội trường", "Địa chỉ mẫu", 2, 2, None,
)
BOOKING = MyRegistration(
    5, 1, EVENT.title, EVENT.start_at, EVENT.end_at, EVENT.venue_name,
    EVENT.venue_address, "scheduled", "registered", START - timedelta(days=1),
    None, "upcoming",
)


class UserPortalGuiCase(TkGuiCase):
    def open_portal(self, service, name="Thành viên mẫu", logout=lambda: None):
        setup_theme(ttk.Style(self.root))
        self.view = UserHome(
            self.root, name, lambda: None, lambda: None, logout, service,
        )
        self.view.pack(fill="both", expand=True)

    def wait_rows(self, *ids):
        def ready():
            tree = getattr(self.view, "tree", None)
            return (
                tree is not None and tree.winfo_exists()
                and "Đang tải" not in self.view.status.cget("text")
                and tree.get_children() == tuple(map(str, ids))
            )
        self.wait_for(ready, f"bảng hiển thị {ids}")

    def wait_status(self, text):
        self.wait_for(lambda: text in self.view.status.cget("text"), text)

    def detail(self, identity):
        self.view.tree.selection_set(str(identity))
        self.view.detail_button.invoke()
        self.wait_for(
            lambda: self.view.heading.cget("text") == "Chi tiết sự kiện",
            "mở chi tiết sự kiện",
        )

    def goto(self, page):
        self.view.navigation[page].invoke()


class UserPortalWidgetTests(UserPortalGuiCase):
    def setUp(self):
        super().setUp()
        self.service = Mock(spec=UserEventService)
        self.service.get_home.return_value = UserHomeData(3, 1, 2, (EVENT,))
        self.service.list_public_events.return_value = [EVENT]
        self.service.get_public_event.return_value = EVENT
        self.service.list_my_registrations.return_value = [BOOKING]
        self.service.get_my_registration.return_value = BOOKING
        self.open_portal(self.service)
        self.wait_rows(EVENT.event_id)

    def test_home_counts_layout_discovery_filter_and_full_detail(self):
        self.assertEqual(tuple(self.view.navigation), ("home", "discover", "mine", "history"))
        self.assertIn("Thành viên mẫu", self.view.heading.cget("text"))
        cards = self.view.content.winfo_children()[0]
        self.assertEqual(
            [card.winfo_children()[1].cget("text") for card in cards.winfo_children()],
            ["3", "1", "2"],
        )
        self.goto("discover")
        self.wait_rows(1)
        self.root.deiconify()
        for geometry in ("960x600", "1180x720", "1366x768"):
            self.root.geometry(geometry)
            self.root.update()
            for button in (self.view.detail_button, self.view.refresh_button):
                self.assertTrue(button.winfo_ismapped(), geometry)
                self.assertLessEqual(
                    button.winfo_rootx() + button.winfo_width(),
                    self.root.winfo_rootx() + self.root.winfo_width(),
                )
        enter_text(self.view.search, "Hội thảo")
        self.view.period.set("7 ngày tới")
        self.view.period.event_generate("<<ComboboxSelected>>")
        self.wait_rows(1)
        self.service.list_public_events.assert_called_with("Hội thảo", days=7)
        self.service.get_public_event.return_value = replace(EVENT, remaining=0)
        self.detail(1)
        self.assertTrue(self.view.booking_button.instate(["disabled"]))
        self.assertIn("Đã hết chỗ", self.view.detail_text.get("1.0", "end"))
        self.assertIn("Số chỗ có thể thay đổi", self.view.detail_text.get("1.0", "end"))
        self.view.booking_button.invoke()
        self.service.register_for_event.assert_not_called()

    def test_register_confirm_cancel_repeats_success_and_cancellation(self):
        self.goto("discover")
        self.wait_rows(1)
        self.detail(1)
        self.confirm.return_value = False
        self.view.booking_button.invoke()
        self.service.register_for_event.assert_not_called()

        started, release = Event(), Event()
        self.addCleanup(release.set)

        def register(_event_id):
            started.set()
            if not release.wait(6):
                raise TimeoutError
            return 5

        self.service.register_for_event.side_effect = register
        self.confirm.return_value = True
        self.view.booking_button.invoke()
        self.wait_for(started.is_set, "đăng ký bắt đầu")
        self.assertTrue(has_active_writes(self.root))
        self.view.booking_button.invoke()
        self.goto("history")
        self.assertEqual(self.view.page, "discover")
        self.assertEqual(self.confirm.call_count, 2)
        release.set()
        self.wait_status("Đăng ký thành công")
        self.wait_rows(5)
        self.service.register_for_event.assert_called_once_with(1)
        self.assertEqual(self.view.page, "mine")

        self.detail(5)
        self.confirm.return_value = False
        self.view.booking_button.invoke()
        self.service.cancel_my_registration.assert_not_called()
        self.service.list_my_registrations.return_value = [
            replace(BOOKING, registration_status="cancelled"),
        ]
        self.confirm.return_value = True
        self.view.booking_button.invoke()
        self.wait_status("Hủy đăng ký thành công")
        self.wait_rows(5)
        self.assertEqual(self.view.page, "history")
        self.assertIn("Đã hủy", self.view.tree.item("5", "values"))
        self.service.cancel_my_registration.assert_called_once_with(5)

    def test_booking_failure_refreshes_detail_and_query_error_can_recover(self):
        private = "SELECT password_hash FROM accounts"
        self.service.list_public_events.side_effect = DatabaseOperationError(private)
        self.goto("discover")
        self.wait_status("Không thể tải dữ liệu")
        self.assertNotIn(private, self.view.status.cget("text"))
        self.service.list_public_events.side_effect = None
        self.service.list_public_events.return_value = []
        self.view.refresh_button.invoke()
        self.wait_status("Không có sự kiện phù hợp")
        self.service.list_public_events.return_value = [EVENT]
        self.view.refresh_button.invoke()
        self.wait_rows(1)
        self.detail(1)
        self.service.register_for_event.side_effect = RegistrationCapacityError("Đã hết chỗ")
        self.service.get_public_event.return_value = replace(EVENT, remaining=0)
        self.view.booking_button.invoke()
        self.wait_status("Đã hết chỗ")
        self.assertTrue(self.view.booking_button.instate(["disabled"]))
        self.assertNotIn("thành công", self.view.status.cget("text"))
        self.assertEqual(self.service.get_public_event.call_count, 2)

    def test_stale_filter_results_cannot_replace_history_page(self):
        started, release, returned = Event(), Event(), Event()
        self.addCleanup(release.set)

        def search(value, **_kwargs):
            if value == "cũ":
                started.set()
                if not release.wait(6):
                    raise TimeoutError
                returned.set()
                return [EVENT]
            return [replace(EVENT, event_id=2)]

        self.service.list_public_events.side_effect = search
        self.goto("discover")
        self.wait_rows(2)
        enter_text(self.view.search, "cũ")
        self.view.search_button.invoke()
        self.wait_for(started.is_set, "bộ lọc cũ bắt đầu")
        enter_text(self.view.search, "mới")
        self.view.search_button.invoke()
        self.wait_rows(2)
        self.service.list_my_registrations.return_value = [
            replace(BOOKING, event_phase="completed", event_status="completed"),
        ]
        self.goto("history")
        self.wait_rows(5)
        release.set()
        self.wait_for(returned.is_set, "kết thúc truy vấn cũ")
        tick = Event()
        self.root.after(120, tick.set)
        self.wait_for(tick.is_set, "xử lý kết quả cũ")
        self.assertEqual(self.view.tree.get_children(), ("5",))
        labels = self.view.tree.item("5", "values")
        self.assertIn("Đã kết thúc", labels)
        self.assertIn("Đã đăng ký", labels)
        self.assertNotIn("Đã tham gia", labels)


class UserPortalMySQLGuiTests(UserPortalFixture, UserPortalGuiCase):
    def test_widget_booking_cancel_and_reactivation_keep_same_mysql_row(self):
        account = self.register("member")
        event = self.event("gui", capacity=1)
        _, portal = self.portal(account)
        self.open_portal(portal, account.full_name)
        self.goto("discover")
        self.wait_rows(event.event_id)
        self.detail(event.event_id)
        self.view.booking_button.invoke()
        self.wait_status("Đăng ký thành công")
        original, = self.registrations(event.event_id)
        self.assertEqual(original[1:3], (account.attendee_id, "registered"))
        self.detail(original[0])
        self.view.booking_button.invoke()
        self.wait_status("Hủy đăng ký thành công")
        cancelled, = self.registrations(event.event_id)
        self.assertEqual(cancelled[2], "cancelled")
        self.goto("discover")
        self.wait_rows(event.event_id)
        self.assertIn("Còn 1", self.view.tree.item(str(event.event_id), "values"))
        self.detail(event.event_id)
        self.assertEqual(self.view.booking_button.cget("text"), "Đăng ký lại")
        self.view.booking_button.invoke()
        self.wait_status("Đăng ký lại thành công")
        self.assertEqual(self.registrations(event.event_id), [original])
