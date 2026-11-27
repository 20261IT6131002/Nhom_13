"""Kiểm thử đơn vị cho các thành phần giao diện quản lý địa điểm."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
import gc
from threading import Event as ThreadEvent
from types import SimpleNamespace
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import MagicMock, Mock, patch

from event_manager.attendee import Attendee, AttendeeInput
from event_manager.attendee_service import AttendeeService
from event_manager.config import ConfigurationError
from event_manager.dashboard import (
    CategoryExpense,
    DashboardCharts,
    DashboardFilter,
    DashboardOverview,
    EmailStats,
    EventCounts,
    EventFinance,
    EventReport,
    FinancialTotals,
    MonthlyEventCount,
    RegistrationStats,
    SystemCounts,
    UpcomingEvent,
)
from event_manager.dashboard_service import DashboardService
from event_manager.database import DatabaseOperationError
from event_manager.email_log import (
    EmailContent,
    EmailLog,
    EmailRecipient,
    EmailSendResult,
)
from event_manager.email_service import EmailService
from event_manager.event import Event, EventInput, EventNotFoundError
from event_manager.event_service import EventService
from event_manager.expense import (
    Expense,
    ExpenseCategory,
    ExpenseCategoryInput,
    ExpenseInput,
)
from event_manager.registration import Registration
from event_manager.registration_service import RegistrationService
from event_manager.smtp_sender import SMTPResult
from event_manager.sponsorship import (
    Sponsor,
    SponsorInput,
    SponsorInUseError,
    Sponsorship,
    SponsorshipDuplicateError,
    SponsorshipInput,
    SponsorshipTotals,
)
from event_manager.sponsorship_service import (
    SponsorshipService, SponsorService,
)
from event_manager.ui.main_window import NAVIGATION_ITEMS, MainWindow
from event_manager.ui.theme import setup_theme
from event_manager.ui.views.attendee_dialog import (
    AttendeeDetailDialog,
    AttendeeDialog,
)
from event_manager.ui.views.attendee_view import AttendeeView
from event_manager.ui.views.dashboard_view import DashboardView
from event_manager.ui.views.email_dialog import show_send_results
from event_manager.ui.views.email_view import EmailView
from event_manager.ui.views.event_dialog import (
    EventDetailDialog,
    EventDialog,
    EventStatusDialog,
)
from event_manager.ui.views.event_view import (
    EventView,
    FILTER_ALL as EVENT_FILTER_ALL,
    FILTER_CANCELLED as EVENT_FILTER_CANCELLED,
)
from event_manager.ui.views.expense_dialog import (
    ExpenseCategoryDetailDialog,
    ExpenseCategoryDialog,
    ExpenseDetailDialog,
    ExpenseDialog,
    format_currency,
)
from event_manager.ui.views.expense_view import (
    FILTER_ALL_CATEGORIES,
    FILTER_ALL_EVENTS as EXPENSE_FILTER_ALL_EVENTS,
    ExpenseView,
)
from event_manager.ui.views.registration_dialog import (
    RegistrationDetailDialog,
    RegistrationDialog,
)
from event_manager.ui.views.registration_view import (
    FILTER_ALL as REGISTRATION_FILTER_ALL,
    RegistrationView,
)
from event_manager.ui.views.sponsorship_dialog import (
    SponsorDialog, SponsorshipDialog,
)
from event_manager.ui.views.sponsorship_view import SponsorshipView
from event_manager.ui.views.venue_dialog import VenueDialog
from event_manager.ui.views.venue_view import (
    FILTER_ACTIVE,
    FILTER_ALL,
    FILTER_INACTIVE,
    VenueView,
)
from event_manager.ui.worker import run_async
from event_manager.venue import Venue, VenueInput


_SHARED_ROOT: tk.Tk | None = None


def get_tk_root() -> tk.Tk:
    """Trả về cửa sổ Tkinter gốc dùng chung cho kiểm thử đơn vị."""
    global _SHARED_ROOT
    if _SHARED_ROOT is None:
        _SHARED_ROOT = tk.Tk()
        _SHARED_ROOT.withdraw()
    return _SHARED_ROOT


class UiThemeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()

    def test_setup_theme_configures_styles(self) -> None:
        style = ttk.Style(self.root)
        setup_theme(style)
        self.assertEqual(style.theme_use(), "clam")
        self.assertTrue(style.lookup("App.TFrame", "background"))

    def test_run_async_executes_success_callback(self) -> None:
        result_holder = []

        def task() -> str:
            return "ket_qua"

        def on_success(res: str) -> None:
            result_holder.append(res)

        def on_error(_exc: Exception) -> None:
            pass

        run_async(self.root, task, on_success, on_error, poll_interval_ms=10)

        # Chờ queue và after hoàn tất
        for _ in range(20):
            self.root.update()
            if result_holder:
                break
            self.root.after(20)

        self.assertEqual(result_holder, ["ket_qua"])

    def test_run_async_executes_error_callback(self) -> None:
        error_holder = []

        def task() -> None:
            raise ValueError("Lỗi thử nghiệm")

        def on_success(_res: None) -> None:
            pass

        def on_error(exc: Exception) -> None:
            error_holder.append(str(exc))

        run_async(self.root, task, on_success, on_error, poll_interval_ms=10)

        for _ in range(20):
            self.root.update()
            if error_holder:
                break
            self.root.after(20)

        self.assertEqual(error_holder, ["Lỗi thử nghiệm"])


class VenueDialogValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.mock_service = MagicMock()
        self.dialog = VenueDialog(self.root, self.mock_service)

    def tearDown(self) -> None:
        self.dialog.destroy()

    def test_rejects_empty_name(self) -> None:
        self.dialog._name_var.set("   ")
        self.dialog._address_var.set("123 Đường Láng")
        self.dialog._capacity_var.set("100")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("tên địa điểm", self.dialog._error_var.get().lower())

    def test_rejects_name_exceeding_limit(self) -> None:
        self.dialog._name_var.set("A" * 151)
        self.dialog._address_var.set("123 Đường Láng")
        self.dialog._capacity_var.set("100")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("150 ký tự", self.dialog._error_var.get())

    def test_rejects_empty_address(self) -> None:
        self.dialog._name_var.set("Hội trường A")
        self.dialog._address_var.set("   ")
        self.dialog._capacity_var.set("100")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("địa chỉ", self.dialog._error_var.get().lower())

    def test_rejects_non_integer_capacity(self) -> None:
        self.dialog._name_var.set("Hội trường A")
        self.dialog._address_var.set("123 Đường Láng")
        self.dialog._capacity_var.set("abc")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("số nguyên", self.dialog._error_var.get().lower())

    def test_rejects_zero_or_negative_capacity(self) -> None:
        self.dialog._name_var.set("Hội trường A")
        self.dialog._address_var.set("123 Đường Láng")
        self.dialog._capacity_var.set("0")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("sức chứa", self.dialog._error_var.get().lower())

    def test_accepts_valid_inputs(self) -> None:
        self.dialog._name_var.set("  Trung tâm Hội nghị Quốc gia  ")
        self.dialog._address_var.set("  57 Phạm Hùng, Hà Nội  ")
        self.dialog._capacity_var.set("  2000  ")
        self.dialog._phone_var.set("  02438383838  ")
        self.dialog._desc_text.delete("1.0", tk.END)
        self.dialog._desc_text.insert("1.0", "Hội trường hiện đại")

        result = self.dialog._validate_client()
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.name, "Trung tâm Hội nghị Quốc gia")
        self.assertEqual(result.address, "57 Phạm Hùng, Hà Nội")
        self.assertEqual(result.capacity, 2000)
        self.assertEqual(result.contact_phone, "02438383838")
        self.assertEqual(result.description, "Hội trường hiện đại")

    def test_dialog_loads_existing_venue_for_edit(self) -> None:
        sample = Venue(
            venue_id=99,
            name="Cung Điền kinh",
            address="Trần Hữu Dực",
            capacity=3000,
            contact_phone="0988776655",
            description="Có điều hòa trung tâm",
            is_active=True,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        edit_dialog = VenueDialog(self.root, self.mock_service, venue=sample)
        try:
            self.assertEqual(edit_dialog._name_var.get(), "Cung Điền kinh")
            self.assertEqual(edit_dialog._address_var.get(), "Trần Hữu Dực")
            self.assertEqual(edit_dialog._capacity_var.get(), "3000")
            self.assertEqual(edit_dialog._phone_var.get(), "0988776655")
            desc = edit_dialog._desc_text.get("1.0", tk.END).strip()
            self.assertEqual(desc, "Có điều hòa trung tâm")
        finally:
            edit_dialog.destroy()


class VenueViewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.mock_service = MagicMock()
        self.sample_venues = [
            Venue(
                venue_id=1,
                name="Trung tâm A",
                address="123 Cầu Giấy",
                capacity=500,
                contact_phone="0901234567",
                description="Mô tả A",
                is_active=True,
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
            Venue(
                venue_id=2,
                name="Nhà thi đấu B",
                address="456 Hoàng Mai",
                capacity=1500,
                contact_phone=None,
                description=None,
                is_active=False,
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
        ]
        with patch.object(VenueView, "refresh"):
            self.view = VenueView(self.root, service=self.mock_service)

    def tearDown(self) -> None:
        self.view.destroy()

    def test_render_venues_populates_treeview(self) -> None:
        self.view._is_loading = False
        self.view._render_venues(self.sample_venues)
        children = self.view._tree.get_children()
        self.assertEqual(len(children), 2)
        self.assertIn("2 địa điểm", self.view._count_var.get())

        row1 = self.view._tree.item(children[0])
        self.assertEqual(row1["values"][1], "Trung tâm A")
        self.assertEqual(int(row1["values"][3]), 500)
        self.assertEqual(row1["values"][5], "Đang hoạt động")

        row2 = self.view._tree.item(children[1])
        self.assertEqual(row2["values"][1], "Nhà thi đấu B")
        self.assertEqual(row2["values"][4], "-")
        self.assertEqual(row2["values"][5], "Ngừng hoạt động")

    def test_render_empty_venues(self) -> None:
        self.view._is_loading = False
        self.view._render_venues([])
        children = self.view._tree.get_children()
        self.assertEqual(len(children), 0)
        self.assertIn("0 địa điểm", self.view._count_var.get())

    def test_selection_updates_buttons_for_active_venue(self) -> None:
        self.view._is_loading = False
        self.view._render_venues(self.sample_venues)
        self.view._tree.selection_set("1")
        self.view._on_tree_select(MagicMock())

        self.assertEqual(str(self.view._btn_edit["state"]), "normal")
        self.assertEqual(str(self.view._btn_delete["state"]), "normal")
        self.assertEqual(str(self.view._btn_toggle_active["state"]), "normal")
        self.assertEqual(
            str(self.view._btn_toggle_active["text"]), "Ngừng sử dụng"
        )

    def test_selection_updates_buttons_for_inactive_venue(self) -> None:
        self.view._is_loading = False
        self.view._render_venues(self.sample_venues)
        self.view._tree.selection_set("2")
        self.view._on_tree_select(MagicMock())

        self.assertEqual(str(self.view._btn_edit["state"]), "normal")
        self.assertEqual(str(self.view._btn_delete["state"]), "normal")
        self.assertEqual(str(self.view._btn_toggle_active["state"]), "normal")
        self.assertEqual(
            str(self.view._btn_toggle_active["text"]), "Kích hoạt lại"
        )

    def test_refresh_resets_filters(self) -> None:
        self.view._search_var.set("Hà Nội")
        self.view._filter_var.set(FILTER_INACTIVE)
        with patch.object(self.view, "refresh") as mock_refresh:
            self.view._on_refresh()
            self.assertEqual(self.view._search_var.get(), "")
            self.assertEqual(self.view._filter_var.get(), FILTER_ALL)
            mock_refresh.assert_called_once()

    def test_destroy_releases_venue_variables_while_refresh_is_pending(self):
        from inspect import getclosurevars
        from weakref import ref

        with patch("event_manager.ui.views.venue_view.run_async") as queued:
            view = VenueView(self.root, service=self.mock_service)
            task = queued.call_args.args[1]
            variables = (
                ref(view._search_var), ref(view._filter_var), ref(view._count_var),
            )
            view.destroy()
            for variable in variables:
                self.assertIsNone(variable())
            captures = getclosurevars(task).nonlocals.values()
            self.assertFalse(any(isinstance(value, tk.Misc) for value in captures))
            task()
        self.mock_service.list_venues.assert_called_once_with(
            search="", is_active=None,
        )


class MainWindowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()

    def test_venues_item_present_in_navigation(self) -> None:
        keys = [item[0] for item in NAVIGATION_ITEMS]
        self.assertIn("venues", keys)

    def test_main_window_renders_venue_view(self) -> None:
        mock_service = MagicMock()
        window = MainWindow(self.root, venue_service=mock_service)
        try:
            with patch.object(VenueView, "refresh"):
                window.show_page("venues")
                children = window._content_panel.winfo_children()
                self.assertEqual(len(children), 1)
                self.assertIsInstance(children[0], VenueView)

            window.show_page("overview")
            children = window._content_panel.winfo_children()
            self.assertEqual(len(children), 1)
            self.assertNotIsInstance(children[0], VenueView)
        finally:
            window.destroy()

    def test_main_window_renders_event_view(self) -> None:
        mock_venue_service = MagicMock()
        mock_event_service = MagicMock()
        with patch.object(EventView, "refresh"), patch.object(VenueView, "refresh"):
            window = MainWindow(
                self.root,
                venue_service=mock_venue_service,
                event_service=mock_event_service,
            )
            try:
                window.show_page("events")
                children = window._content_panel.winfo_children()
                self.assertEqual(len(children), 1)
                self.assertIsInstance(children[0], EventView)
            finally:
                window.destroy()

    def test_attendees_item_present_in_navigation(self) -> None:
        keys = [item[0] for item in NAVIGATION_ITEMS]
        self.assertIn("attendees", keys)

    def test_main_window_renders_attendee_view(self) -> None:
        mock_attendee_service = MagicMock()
        with patch.object(AttendeeView, "refresh"), patch.object(VenueView, "refresh"):
            window = MainWindow(
                self.root,
                attendee_service=mock_attendee_service,
            )
            try:
                window.show_page("attendees")
                children = window._content_panel.winfo_children()
                self.assertEqual(len(children), 1)
                self.assertIsInstance(children[0], AttendeeView)
            finally:
                window.destroy()

    def test_registrations_item_present_in_navigation(self) -> None:
        keys = [item[0] for item in NAVIGATION_ITEMS]
        self.assertIn("registrations", keys)

    def test_expenses_item_present_in_navigation(self) -> None:
        keys = [item[0] for item in NAVIGATION_ITEMS]
        self.assertIn("expenses", keys)

    def test_main_window_renders_expense_view(self) -> None:
        mock_exp_service = MagicMock()
        mock_cat_service = MagicMock()
        with (
            patch.object(ExpenseView, "refresh"),
            patch.object(RegistrationView, "refresh"),
            patch.object(EventView, "refresh"),
            patch.object(VenueView, "refresh"),
            patch.object(AttendeeView, "refresh"),
        ):
            window = MainWindow(
                self.root,
                expense_service=mock_exp_service,
                expense_category_service=mock_cat_service,
            )
            try:
                window.show_page("expenses")
                children = window._content_panel.winfo_children()
                self.assertEqual(len(children), 1)
                self.assertIsInstance(children[0], ExpenseView)
            finally:
                window.destroy()

    def test_main_window_renders_registration_view(self) -> None:
        mock_reg_service = MagicMock()
        with (
            patch.object(RegistrationView, "refresh"),
            patch.object(ExpenseView, "refresh"),
            patch.object(EventView, "refresh"),
            patch.object(VenueView, "refresh"),
            patch.object(AttendeeView, "refresh"),
        ):
            window = MainWindow(
                self.root,
                registration_service=mock_reg_service,
            )
            try:
                window.show_page("registrations")
                children = window._content_panel.winfo_children()
                self.assertEqual(len(children), 1)
                self.assertIsInstance(children[0], RegistrationView)
            finally:
                window.destroy()


class EventDialogValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.mock_service = MagicMock()
        self.mock_venue_service = MagicMock()
        self.sample_venue = Venue(
            venue_id=10,
            name="Hội trường Thống Nhất",
            address="135 Nam Kỳ Khởi Nghĩa",
            capacity=1000,
            contact_phone="02838223652",
            description="Địa điểm lịch sử",
            is_active=True,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        self.dialog = EventDialog(
            self.root,
            service=self.mock_service,
            venue_service=self.mock_venue_service,
            initial_venues=[self.sample_venue],
        )

    def tearDown(self) -> None:
        self.dialog.destroy()

    def test_rejects_empty_title(self) -> None:
        self.dialog._title_var.set("   ")
        self.dialog._start_at_var.set("2030-05-10 08:00")
        self.dialog._end_at_var.set("2030-05-10 11:30")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("tên sự kiện", self.dialog._error_var.get().lower())

    def test_rejects_title_exceeding_200_chars(self) -> None:
        self.dialog._title_var.set("A" * 201)
        self.dialog._start_at_var.set("2030-05-10 08:00")
        self.dialog._end_at_var.set("2030-05-10 11:30")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("200 ký tự", self.dialog._error_var.get())

    def test_rejects_invalid_start_time(self) -> None:
        self.dialog._title_var.set("Hội thảo Khoa học")
        self.dialog._start_at_var.set("không phải ngày giờ")
        self.dialog._end_at_var.set("2030-05-10 11:30")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("định dạng", self.dialog._error_var.get().lower())

    def test_rejects_end_time_before_or_equal_start_time(self) -> None:
        self.dialog._title_var.set("Hội thảo Khoa học")
        self.dialog._start_at_var.set("2030-05-10 10:00")
        self.dialog._end_at_var.set("2030-05-10 09:00")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("sau thời gian bắt đầu", self.dialog._error_var.get())

    def test_rejects_non_integer_capacity(self) -> None:
        self.dialog._title_var.set("Hội thảo Khoa học")
        self.dialog._start_at_var.set("2030-05-10 08:00")
        self.dialog._end_at_var.set("2030-05-10 11:30")
        self.dialog._capacity_var.set("xyz")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("số nguyên", self.dialog._error_var.get().lower())

    def test_rejects_capacity_exceeding_venue_capacity(self) -> None:
        self.dialog._title_var.set("Hội thảo Khoa học")
        self.dialog._start_at_var.set("2030-05-10 08:00")
        self.dialog._end_at_var.set("2030-05-10 11:30")
        self.dialog._capacity_var.set("2500")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("vượt quá sức chứa địa điểm", self.dialog._error_var.get())

    def test_rejects_invalid_budget(self) -> None:
        self.dialog._title_var.set("Hội thảo Khoa học")
        self.dialog._start_at_var.set("2030-05-10 08:00")
        self.dialog._end_at_var.set("2030-05-10 11:30")
        self.dialog._budget_var.set("-50000")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("ngân sách", self.dialog._error_var.get().lower())

    def test_accepts_valid_inputs(self) -> None:
        self.dialog._title_var.set("  Ngày hội Khởi nghiệp 2030  ")
        self.dialog._start_at_var.set("2030-06-15 09:00")
        self.dialog._end_at_var.set("2030-06-15 17:00")
        self.dialog._capacity_var.set("500")
        self.dialog._budget_var.set("25000000.50")
        self.dialog._desc_text.delete("1.0", tk.END)
        self.dialog._desc_text.insert("1.0", "Sự kiện thường niên cho sinh viên")
        self.dialog._status_var.set("Bản nháp")

        validated = self.dialog._validate_client()
        self.assertIsNotNone(validated)
        assert validated is not None
        data, status = validated
        self.assertEqual(data.title, "Ngày hội Khởi nghiệp 2030")
        self.assertEqual(data.venue_id, 10)
        self.assertEqual(data.start_at, datetime(2030, 6, 15, 9, 0))
        self.assertEqual(data.end_at, datetime(2030, 6, 15, 17, 0))
        self.assertEqual(data.capacity_limit, 500)
        self.assertEqual(data.budget, Decimal("25000000.50"))
        self.assertEqual(data.description, "Sự kiện thường niên cho sinh viên")
        self.assertEqual(status, "draft")

    def test_dialog_loads_existing_event_for_edit(self) -> None:
        existing = Event(
            event_id=42,
            venue_id=10,
            title="Lễ Tốt nghiệp K20",
            description="Có trao bằng danh dự",
            start_at=datetime(2030, 7, 20, 8, 30),
            end_at=datetime(2030, 7, 20, 11, 30),
            capacity_limit=800,
            budget=Decimal("50000000.00"),
            status="scheduled",
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        edit_dialog = EventDialog(
            self.root,
            service=self.mock_service,
            venue_service=self.mock_venue_service,
            event=existing,
            initial_venues=[self.sample_venue],
        )
        try:
            self.assertEqual(edit_dialog._title_var.get(), "Lễ Tốt nghiệp K20")
            self.assertEqual(edit_dialog._start_at_var.get(), "2030-07-20 08:30")
            self.assertEqual(edit_dialog._end_at_var.get(), "2030-07-20 11:30")
            self.assertEqual(edit_dialog._capacity_var.get(), "800")
            self.assertEqual(edit_dialog._budget_var.get(), "50000000.00")
            self.assertEqual(edit_dialog._status_var.get(), "Đã lên lịch")
            desc = edit_dialog._desc_text.get("1.0", tk.END).strip()
            self.assertEqual(desc, "Có trao bằng danh dự")
        finally:
            edit_dialog.destroy()


class EventStatusDialogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.mock_service = MagicMock()

    def test_status_dialog_initializes_with_allowed_transitions_for_draft(self) -> None:
        event = Event(
            event_id=1,
            venue_id=10,
            title="Sự kiện nháp",
            description=None,
            start_at=datetime(2030, 1, 1, 9, 0),
            end_at=datetime(2030, 1, 1, 11, 0),
            capacity_limit=None,
            budget=Decimal("0.00"),
            status="draft",
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        dlg = EventStatusDialog(self.root, event=event, service=self.mock_service)
        try:
            self.assertIn("Đã lên lịch", dlg._allowed_statuses)
            self.assertIn("Đã hủy", dlg._allowed_statuses)
            self.assertNotIn("Đã hoàn thành", dlg._allowed_statuses)
        finally:
            dlg.destroy()

    def test_status_dialog_initializes_with_allowed_transitions_for_scheduled(self) -> None:
        event = Event(
            event_id=2,
            venue_id=10,
            title="Sự kiện đã lên lịch",
            description=None,
            start_at=datetime(2030, 1, 1, 9, 0),
            end_at=datetime(2030, 1, 1, 11, 0),
            capacity_limit=None,
            budget=Decimal("0.00"),
            status="scheduled",
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        dlg = EventStatusDialog(self.root, event=event, service=self.mock_service)
        try:
            self.assertIn("Đã hoàn thành", dlg._allowed_statuses)
            self.assertIn("Đã hủy", dlg._allowed_statuses)
            self.assertNotIn("Bản nháp", dlg._allowed_statuses)
        finally:
            dlg.destroy()


class EventDetailDialogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.sample_venue = Venue(
            venue_id=10,
            name="Trung tâm Triển lãm",
            address="91 Trần Hưng Đạo",
            capacity=2000,
            contact_phone=None,
            description=None,
            is_active=True,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        self.sample_event = Event(
            event_id=101,
            venue_id=10,
            title="Triển lãm Công nghệ 2030",
            description="Trưng bày các dự án AI",
            start_at=datetime(2030, 9, 10, 8, 0),
            end_at=datetime(2030, 9, 12, 18, 0),
            capacity_limit=1500,
            budget=Decimal("120000000.00"),
            status="scheduled",
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )

    def test_detail_dialog_renders_information(self) -> None:
        dlg = EventDetailDialog(
            self.root, event=self.sample_event, venue=self.sample_venue
        )
        try:
            self.assertTrue(dlg.winfo_exists())
        finally:
            dlg.destroy()


class EventViewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.mock_event_service = MagicMock()
        self.mock_venue_service = MagicMock()
        self.sample_events = [
            Event(
                event_id=1,
                venue_id=10,
                title="Hội thảo Python",
                description="Mô tả sự kiện Python",
                start_at=datetime(2030, 3, 15, 9, 0),
                end_at=datetime(2030, 3, 15, 11, 30),
                capacity_limit=100,
                budget=Decimal("5000000.00"),
                status="draft",
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
            Event(
                event_id=2,
                venue_id=10,
                title="Lễ Khai mạc Giải Bóng đá",
                description=None,
                start_at=datetime(2030, 4, 1, 7, 30),
                end_at=datetime(2030, 4, 1, 10, 0),
                capacity_limit=None,
                budget=Decimal("15000000.00"),
                status="scheduled",
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
            Event(
                event_id=3,
                venue_id=10,
                title="Sự kiện Đã xong",
                description=None,
                start_at=datetime(2030, 1, 1, 7, 30),
                end_at=datetime(2030, 1, 1, 10, 0),
                capacity_limit=None,
                budget=Decimal("0.00"),
                status="completed",
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
            Event(
                event_id=4,
                venue_id=10,
                title="Sự kiện Bị hủy",
                description=None,
                start_at=datetime(2030, 2, 1, 7, 30),
                end_at=datetime(2030, 2, 1, 10, 0),
                capacity_limit=None,
                budget=Decimal("0.00"),
                status="cancelled",
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
        ]
        with patch.object(EventView, "refresh"):
            self.view = EventView(
                self.root,
                event_service=self.mock_event_service,
                venue_service=self.mock_venue_service,
            )

    def tearDown(self) -> None:
        self.view.destroy()

    def test_render_events_populates_treeview(self) -> None:
        self.view._is_loading = False
        self.view._render_events(self.sample_events)
        children = self.view._tree.get_children()
        self.assertEqual(len(children), 4)
        self.assertIn("4 sự kiện", self.view._count_var.get())

        row1 = self.view._tree.item(children[0])
        self.assertEqual(row1["values"][1], "Hội thảo Python")
        self.assertEqual(row1["values"][3], "2030-03-15 09:00")
        self.assertEqual(row1["values"][7], "Bản nháp")

        row2 = self.view._tree.item(children[1])
        self.assertEqual(row2["values"][1], "Lễ Khai mạc Giải Bóng đá")
        self.assertEqual(row2["values"][7], "Đã lên lịch")

    def test_render_empty_events(self) -> None:
        self.view._is_loading = False
        self.view._render_events([])
        children = self.view._tree.get_children()
        self.assertEqual(len(children), 0)
        self.assertIn("0 sự kiện", self.view._count_var.get())

    def test_selection_updates_buttons_for_draft_event(self) -> None:
        self.view._is_loading = False
        self.view._render_events(self.sample_events)
        self.view._tree.selection_set("1")
        self.view._on_tree_select(MagicMock())

        self.assertEqual(str(self.view._btn_view["state"]), "normal")
        self.assertEqual(str(self.view._btn_edit["state"]), "normal")
        self.assertEqual(str(self.view._btn_status["state"]), "normal")
        self.assertEqual(str(self.view._btn_delete["state"]), "normal")

    def test_selection_updates_buttons_for_scheduled_event(self) -> None:
        self.view._is_loading = False
        self.view._render_events(self.sample_events)
        self.view._tree.selection_set("2")
        self.view._on_tree_select(MagicMock())

        self.assertEqual(str(self.view._btn_view["state"]), "normal")
        self.assertEqual(str(self.view._btn_edit["state"]), "normal")
        self.assertEqual(str(self.view._btn_status["state"]), "normal")
        self.assertEqual(str(self.view._btn_delete["state"]), "normal")

    def test_selection_updates_buttons_for_completed_event(self) -> None:
        self.view._is_loading = False
        self.view._render_events(self.sample_events)
        self.view._tree.selection_set("3")
        self.view._on_tree_select(MagicMock())

        self.assertEqual(str(self.view._btn_view["state"]), "normal")
        self.assertEqual(str(self.view._btn_delete["state"]), "normal")
        self.assertEqual(str(self.view._btn_edit["state"]), "disabled")
        self.assertEqual(str(self.view._btn_status["state"]), "disabled")

    def test_selection_updates_buttons_for_cancelled_event(self) -> None:
        self.view._is_loading = False
        self.view._render_events(self.sample_events)
        self.view._tree.selection_set("4")
        self.view._on_tree_select(MagicMock())

        self.assertEqual(str(self.view._btn_view["state"]), "normal")
        self.assertEqual(str(self.view._btn_delete["state"]), "normal")
        self.assertEqual(str(self.view._btn_edit["state"]), "disabled")
        self.assertEqual(str(self.view._btn_status["state"]), "disabled")

    def test_refresh_resets_filters(self) -> None:
        self.view._search_var.set("Hội thảo")
        self.view._filter_var.set(EVENT_FILTER_CANCELLED)
        with patch.object(self.view, "refresh") as mock_refresh:
            self.view._on_refresh()
            self.assertEqual(self.view._search_var.get(), "")
            self.assertEqual(self.view._filter_var.get(), EVENT_FILTER_ALL)
            mock_refresh.assert_called_once()


class AttendeeDialogValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.mock_service = MagicMock()
        self.dialog = AttendeeDialog(self.root, service=self.mock_service)

    def tearDown(self) -> None:
        self.dialog.destroy()

    def test_rejects_empty_full_name(self) -> None:
        self.dialog._name_var.set("   ")
        self.dialog._email_var.set("nguyen.van.a@example.com")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("họ và tên", self.dialog._error_var.get().lower())

    def test_rejects_full_name_exceeding_150_chars(self) -> None:
        self.dialog._name_var.set("A" * 151)
        self.dialog._email_var.set("nguyen.van.a@example.com")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("150 ký tự", self.dialog._error_var.get())

    def test_rejects_empty_email(self) -> None:
        self.dialog._name_var.set("Nguyễn Văn A")
        self.dialog._email_var.set("   ")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("email", self.dialog._error_var.get().lower())

    def test_rejects_email_exceeding_254_chars(self) -> None:
        self.dialog._name_var.set("Nguyễn Văn A")
        self.dialog._email_var.set("a" * 250 + "@example.com")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("254 ký tự", self.dialog._error_var.get())

    def test_rejects_invalid_email_format(self) -> None:
        self.dialog._name_var.set("Nguyễn Văn A")
        self.dialog._email_var.set("email_khong_hop_le")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("tên@miền", self.dialog._error_var.get().lower())

    def test_rejects_phone_exceeding_20_chars(self) -> None:
        self.dialog._name_var.set("Nguyễn Văn A")
        self.dialog._email_var.set("nguyen.van.a@example.com")
        self.dialog._phone_var.set("0" * 21)
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("20 ký tự", self.dialog._error_var.get())

    def test_rejects_organization_exceeding_150_chars(self) -> None:
        self.dialog._name_var.set("Nguyễn Văn A")
        self.dialog._email_var.set("nguyen.van.a@example.com")
        self.dialog._org_var.set("O" * 151)
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("150 ký tự", self.dialog._error_var.get())

    def test_accepts_valid_inputs(self) -> None:
        self.dialog._name_var.set("  Nguyễn Văn A  ")
        self.dialog._email_var.set("  nguyen.van.a@example.com  ")
        self.dialog._phone_var.set("  0901234567  ")
        self.dialog._org_var.set("  Đại học Bách Khoa  ")
        self.dialog._notes_text.delete("1.0", tk.END)
        self.dialog._notes_text.insert("1.0", "Đại biểu khách mời")

        result = self.dialog._validate_client()
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.full_name, "Nguyễn Văn A")
        self.assertEqual(result.email, "nguyen.van.a@example.com")
        self.assertEqual(result.phone, "0901234567")
        self.assertEqual(result.organization, "Đại học Bách Khoa")
        self.assertEqual(result.notes, "Đại biểu khách mời")

    def test_dialog_loads_existing_attendee_for_edit(self) -> None:
        existing = Attendee(
            attendee_id=99,
            full_name="Trần Thị B",
            email="tran.thi.b@example.com",
            phone="0988776655",
            organization="Viện Nghiên cứu",
            notes="Diễn giả phiên chiều",
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        edit_dialog = AttendeeDialog(self.root, service=self.mock_service, attendee=existing)
        try:
            self.assertEqual(edit_dialog._name_var.get(), "Trần Thị B")
            self.assertEqual(edit_dialog._email_var.get(), "tran.thi.b@example.com")
            self.assertEqual(edit_dialog._phone_var.get(), "0988776655")
            self.assertEqual(edit_dialog._org_var.get(), "Viện Nghiên cứu")
            desc = edit_dialog._notes_text.get("1.0", tk.END).strip()
            self.assertEqual(desc, "Diễn giả phiên chiều")
        finally:
            edit_dialog.destroy()


class AttendeeDetailDialogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.sample_attendee = Attendee(
            attendee_id=1,
            full_name="Lê Văn C",
            email="le.van.c@example.com",
            phone="0912345678",
            organization="Tập đoàn FPT",
            notes="Khách VIP",
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )

    def test_detail_dialog_renders_information(self) -> None:
        dlg = AttendeeDetailDialog(self.root, attendee=self.sample_attendee)
        try:
            self.assertTrue(dlg.winfo_exists())
        finally:
            dlg.destroy()


class AttendeeViewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.mock_service = MagicMock()
        self.sample_attendees = [
            Attendee(
                attendee_id=1,
                full_name="Nguyễn Văn A",
                email="a@example.com",
                phone="0901112233",
                organization="Công ty A",
                notes="Ghi chú A",
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
            Attendee(
                attendee_id=2,
                full_name="Trần Thị B",
                email="b@example.com",
                phone=None,
                organization=None,
                notes=None,
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
        ]
        with patch.object(AttendeeView, "refresh"):
            self.view = AttendeeView(self.root, service=self.mock_service)

    def tearDown(self) -> None:
        self.view.destroy()

    def test_render_attendees_populates_treeview(self) -> None:
        self.view._is_loading = False
        self.view._render_attendees(self.sample_attendees)
        children = self.view._tree.get_children()
        self.assertEqual(len(children), 2)
        self.assertIn("2 người tham dự", self.view._count_var.get())

        row1 = self.view._tree.item(children[0])
        self.assertEqual(row1["values"][1], "Nguyễn Văn A")
        self.assertEqual(row1["values"][2], "a@example.com")
        self.assertIn(str(row1["values"][3]), ("0901112233", "901112233"))
        self.assertEqual(row1["values"][4], "Công ty A")
        self.assertEqual(row1["values"][5], "Ghi chú A")

        row2 = self.view._tree.item(children[1])
        self.assertEqual(row2["values"][1], "Trần Thị B")
        self.assertEqual(row2["values"][3], "-")
        self.assertEqual(row2["values"][4], "-")

    def test_render_empty_attendees(self) -> None:
        self.view._is_loading = False
        self.view._render_attendees([])
        children = self.view._tree.get_children()
        self.assertEqual(len(children), 0)
        self.assertIn("0 người tham dự", self.view._count_var.get())

    def test_selection_updates_buttons(self) -> None:
        self.view._is_loading = False
        self.view._render_attendees(self.sample_attendees)

        # Chưa chọn dòng nào
        self.assertEqual(str(self.view._btn_view["state"]), "disabled")
        self.assertEqual(str(self.view._btn_edit["state"]), "disabled")
        self.assertEqual(str(self.view._btn_delete["state"]), "disabled")

        # Chọn dòng 1
        self.view._tree.selection_set("1")
        self.view._on_tree_select(MagicMock())
        self.assertEqual(str(self.view._btn_view["state"]), "normal")
        self.assertEqual(str(self.view._btn_edit["state"]), "normal")
        self.assertEqual(str(self.view._btn_delete["state"]), "normal")

    def test_refresh_resets_search(self) -> None:
        self.view._search_var.set("Từ khóa tìm kiếm")
        with patch.object(self.view, "refresh") as mock_refresh:
            self.view._on_refresh()
            self.assertEqual(self.view._search_var.get(), "")
            mock_refresh.assert_called_once()


class RegistrationDialogValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.mock_service = MagicMock()
        self.sample_event = Event(
            event_id=1,
            venue_id=10,
            title="Tech Conf 2026",
            description=None,
            start_at=datetime(2026, 12, 1, 9, 0),
            end_at=datetime(2026, 12, 1, 17, 0),
            capacity_limit=100,
            budget=Decimal("50000000"),
            status="draft",
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        self.sample_attendee = Attendee(
            attendee_id=5,
            full_name="Nguyễn Văn A",
            email="a@example.com",
            phone="0901112233",
            organization="Đại học ABC",
            notes=None,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        self.dialog = RegistrationDialog(
            self.root,
            service=self.mock_service,
            events=[self.sample_event],
            attendees=[self.sample_attendee],
        )

    def tearDown(self) -> None:
        self.dialog.destroy()

    def test_rejects_unselected_event(self) -> None:
        self.dialog._event_combo.set("")
        self.dialog._attendee_combo.set("Nguyễn Văn A (a@example.com)")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("sự kiện", self.dialog._error_var.get().lower())

    def test_rejects_unselected_attendee(self) -> None:
        self.dialog._event_combo.set("Tech Conf 2026")
        self.dialog._attendee_combo.set("")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("người tham dự", self.dialog._error_var.get().lower())

    def test_rejects_notes_exceeding_limit(self) -> None:
        self.dialog._event_combo.set("Tech Conf 2026")
        self.dialog._attendee_combo.set("Nguyễn Văn A (a@example.com)")
        self.dialog._notes_text.delete("1.0", tk.END)
        self.dialog._notes_text.insert("1.0", "X" * 501)
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("500 ký tự", self.dialog._error_var.get())

    def test_accepts_valid_inputs(self) -> None:
        self.dialog._event_combo.set("Tech Conf 2026")
        self.dialog._attendee_combo.set("Nguyễn Văn A (a@example.com)")
        self.dialog._notes_text.delete("1.0", tk.END)
        self.dialog._notes_text.insert("1.0", "Khách mời VIP")
        result = self.dialog._validate_client()
        self.assertIsNotNone(result)
        assert result is not None
        event_id, attendee_id, notes = result
        self.assertEqual(event_id, 1)
        self.assertEqual(attendee_id, 5)
        self.assertEqual(notes, "Khách mời VIP")


class RegistrationDetailDialogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.mock_service = MagicMock()
        self.sample_event = Event(
            event_id=1,
            venue_id=10,
            title="Tech Conf 2026",
            description=None,
            start_at=datetime(2026, 12, 1, 9, 0),
            end_at=datetime(2026, 12, 1, 17, 0),
            capacity_limit=100,
            budget=Decimal("50000000"),
            status="scheduled",
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        self.sample_attendee = Attendee(
            attendee_id=5,
            full_name="Nguyễn Văn A",
            email="a@example.com",
            phone="0901112233",
            organization="Đại học ABC",
            notes=None,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )

    def test_dialog_displays_info(self) -> None:
        reg = Registration(
            registration_id=100,
            event_id=1,
            attendee_id=5,
            status="registered",
            registered_at=datetime(2026, 11, 20, 10, 0),
            check_in_at=None,
            notes="Ghi chú đăng ký",
            updated_at=datetime(2026, 11, 20, 10, 0),
        )
        dlg = RegistrationDetailDialog(
            self.root,
            registration=reg,
            event=self.sample_event,
            attendee=self.sample_attendee,
            on_checkin_request=MagicMock(),
            on_cancel_request=MagicMock(),
            on_reactivate_request=MagicMock(),
        )
        try:
            self.assertIsNotNone(dlg._btn_checkin)
            self.assertIsNotNone(dlg._btn_cancel)
            self.assertIsNone(dlg._btn_reactivate)
        finally:
            dlg.destroy()

    def test_button_states_for_cancelled_and_attended(self) -> None:
        reg_cancelled = Registration(
            registration_id=101,
            event_id=1,
            attendee_id=5,
            status="cancelled",
            registered_at=datetime(2026, 11, 20, 10, 0),
            check_in_at=None,
            notes=None,
            updated_at=datetime(2026, 11, 20, 10, 0),
        )
        dlg_c = RegistrationDetailDialog(
            self.root,
            registration=reg_cancelled,
            event=self.sample_event,
            attendee=self.sample_attendee,
            on_checkin_request=MagicMock(),
            on_cancel_request=MagicMock(),
            on_reactivate_request=MagicMock(),
        )
        try:
            self.assertIsNone(dlg_c._btn_checkin)
            self.assertIsNone(dlg_c._btn_cancel)
            self.assertIsNotNone(dlg_c._btn_reactivate)
        finally:
            dlg_c.destroy()

        reg_attended = Registration(
            registration_id=102,
            event_id=1,
            attendee_id=5,
            status="attended",
            registered_at=datetime(2026, 11, 20, 10, 0),
            check_in_at=datetime(2026, 12, 1, 8, 45),
            notes=None,
            updated_at=datetime(2026, 12, 1, 8, 45),
        )
        dlg_a = RegistrationDetailDialog(
            self.root,
            registration=reg_attended,
            event=self.sample_event,
            attendee=self.sample_attendee,
            on_checkin_request=MagicMock(),
            on_cancel_request=MagicMock(),
            on_reactivate_request=MagicMock(),
        )
        try:
            self.assertIsNone(dlg_a._btn_checkin)
            self.assertIsNone(dlg_a._btn_cancel)
            self.assertIsNone(dlg_a._btn_reactivate)
        finally:
            dlg_a.destroy()


class RegistrationViewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.mock_reg_service = MagicMock()
        self.mock_event_service = MagicMock()
        self.mock_attendee_service = MagicMock()

        self.sample_events = [
            Event(
                event_id=1,
                venue_id=10,
                title="Hội thảo Python",
                description=None,
                start_at=datetime(2026, 12, 1, 9, 0),
                end_at=datetime(2026, 12, 1, 17, 0),
                capacity_limit=100,
                budget=Decimal("10000000"),
                status="scheduled",
                created_at=datetime.now(),
                updated_at=datetime.now(),
            )
        ]
        self.sample_attendees = [
            Attendee(
                attendee_id=1,
                full_name="Nguyễn Văn A",
                email="a@example.com",
                phone="0901112233",
                organization="Công ty A",
                notes=None,
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
            Attendee(
                attendee_id=2,
                full_name="Trần Thị B",
                email="b@example.com",
                phone="0902223344",
                organization="Công ty B",
                notes=None,
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
        ]
        self.sample_registrations = [
            Registration(
                registration_id=1,
                event_id=1,
                attendee_id=1,
                status="registered",
                registered_at=datetime(2026, 11, 20, 8, 30),
                check_in_at=None,
                notes="Ghi chú 1",
                updated_at=datetime.now(),
            ),
            Registration(
                registration_id=2,
                event_id=1,
                attendee_id=2,
                status="attended",
                registered_at=datetime(2026, 11, 20, 9, 0),
                check_in_at=datetime(2026, 12, 1, 8, 45),
                notes=None,
                updated_at=datetime.now(),
            ),
            Registration(
                registration_id=3,
                event_id=1,
                attendee_id=2,
                status="cancelled",
                registered_at=datetime(2026, 11, 20, 9, 15),
                check_in_at=None,
                notes=None,
                updated_at=datetime.now(),
            ),
        ]
        with patch.object(RegistrationView, "refresh"):
            self.view = RegistrationView(
                self.root,
                registration_service=self.mock_reg_service,
                event_service=self.mock_event_service,
                attendee_service=self.mock_attendee_service,
            )
            self.view._events_by_id = {e.event_id: e for e in self.sample_events}
            self.view._attendees_by_id = {a.attendee_id: a for a in self.sample_attendees}

    def tearDown(self) -> None:
        self.view.destroy()

    def test_render_registrations_populates_treeview(self) -> None:
        self.view._is_loading = False
        self.view._render_registrations(self.sample_registrations)
        children = self.view._tree.get_children()
        self.assertEqual(len(children), 3)
        self.assertIn("3 đăng ký", self.view._count_var.get())

        row1 = self.view._tree.item(children[0])
        self.assertEqual(row1["values"][1], "Hội thảo Python")
        self.assertEqual(row1["values"][2], "Nguyễn Văn A")
        self.assertEqual(row1["values"][4], "Đã đăng ký")
        self.assertEqual(row1["values"][5], "-")

        row2 = self.view._tree.item(children[1])
        self.assertEqual(row2["values"][4], "Đã tham dự")
        self.assertIn("2026-12-01", str(row2["values"][5]))

    def test_render_empty_registrations(self) -> None:
        self.view._is_loading = False
        self.view._render_registrations([])
        children = self.view._tree.get_children()
        self.assertEqual(len(children), 0)
        self.assertIn("0 đăng ký", self.view._count_var.get())

    def test_selection_updates_buttons(self) -> None:
        self.view._is_loading = False
        self.view._render_registrations(self.sample_registrations)

        # Chưa chọn dòng nào
        self.assertEqual(str(self.view._btn_view["state"]), "disabled")
        self.assertEqual(str(self.view._btn_checkin["state"]), "disabled")
        self.assertEqual(str(self.view._btn_cancel["state"]), "disabled")
        self.assertEqual(str(self.view._btn_reactivate["state"]), "disabled")

        # Chọn dòng 1 (registered)
        self.view._tree.selection_set("1")
        self.view._on_tree_select(MagicMock())
        self.assertEqual(str(self.view._btn_view["state"]), "normal")
        self.assertEqual(str(self.view._btn_checkin["state"]), "normal")
        self.assertEqual(str(self.view._btn_cancel["state"]), "normal")
        self.assertEqual(str(self.view._btn_reactivate["state"]), "disabled")

        # Chọn dòng 2 (attended)
        self.view._tree.selection_set("2")
        self.view._on_tree_select(MagicMock())
        self.assertEqual(str(self.view._btn_view["state"]), "normal")
        self.assertEqual(str(self.view._btn_checkin["state"]), "disabled")
        self.assertEqual(str(self.view._btn_cancel["state"]), "disabled")
        self.assertEqual(str(self.view._btn_reactivate["state"]), "disabled")

        # Chọn dòng 3 (cancelled)
        self.view._tree.selection_set("3")
        self.view._on_tree_select(MagicMock())
        self.assertEqual(str(self.view._btn_view["state"]), "normal")
        self.assertEqual(str(self.view._btn_checkin["state"]), "disabled")
        self.assertEqual(str(self.view._btn_cancel["state"]), "disabled")
        self.assertEqual(str(self.view._btn_reactivate["state"]), "normal")

    def test_refresh_resets_filters(self) -> None:
        self.view._status_filter_var.set("Đã tham dự")
        with patch.object(self.view, "refresh") as mock_refresh:
            self.view._on_refresh()
            self.assertEqual(self.view._status_filter_var.get(), REGISTRATION_FILTER_ALL)
            mock_refresh.assert_called_once()


class ExpenseCategoryDialogValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.mock_service = MagicMock()
        self.dialog = ExpenseCategoryDialog(self.root, service=self.mock_service)

    def tearDown(self) -> None:
        self.dialog.destroy()

    def test_rejects_empty_name(self) -> None:
        self.dialog._name_var.set("   ")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("tên danh mục", self.dialog._error_var.get().lower())

    def test_rejects_name_exceeding_100_chars(self) -> None:
        self.dialog._name_var.set("X" * 101)
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("100 ký tự", self.dialog._error_var.get())

    def test_rejects_description_exceeding_500_chars(self) -> None:
        self.dialog._name_var.set("Hội trường")
        self.dialog._desc_text.delete("1.0", tk.END)
        self.dialog._desc_text.insert("1.0", "M" * 501)
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("500 ký tự", self.dialog._error_var.get())

    def test_accepts_valid_inputs(self) -> None:
        self.dialog._name_var.set("  Truyền thông & Quảng bá  ")
        self.dialog._desc_text.delete("1.0", tk.END)
        self.dialog._desc_text.insert("1.0", "Chi phí chạy ads và in ấn banner")
        self.dialog._is_active_var.set(True)
        result = self.dialog._validate_client()
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.name, "Truyền thông & Quảng bá")
        self.assertEqual(result.description, "Chi phí chạy ads và in ấn banner")
        self.assertTrue(result.is_active)


class ExpenseCategoryDetailDialogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.sample_category = ExpenseCategory(
            category_id=7,
            name="Ăn uống tiệc trà",
            description="Teabreak giữa giờ cho đại biểu",
            is_active=True,
            created_at=datetime(2026, 11, 20, 10, 0),
            updated_at=datetime(2026, 11, 20, 10, 0),
        )

    def test_dialog_displays_info(self) -> None:
        dlg = ExpenseCategoryDetailDialog(
            self.root,
            category=self.sample_category,
            on_edit_request=MagicMock(),
        )
        try:
            self.assertEqual(dlg.title(), "Chi tiết danh mục chi phí")
        finally:
            dlg.destroy()


class ExpenseDialogValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.mock_exp_service = MagicMock()
        self.mock_cat_service = MagicMock()

        self.sample_event = Event(
            event_id=1,
            venue_id=10,
            title="Tech Summit 2026",
            description=None,
            start_at=datetime(2026, 12, 1, 9, 0),
            end_at=datetime(2026, 12, 1, 17, 0),
            capacity_limit=200,
            budget=Decimal("50000000.00"),
            status="scheduled",
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        self.sample_cat_active = ExpenseCategory(
            category_id=1,
            name="Âm thanh ánh sáng",
            description=None,
            is_active=True,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        self.sample_cat_inactive = ExpenseCategory(
            category_id=2,
            name="Thuê máy chiếu cũ",
            description=None,
            is_active=False,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        self.dialog = ExpenseDialog(
            self.root,
            expense_service=self.mock_exp_service,
            category_service=self.mock_cat_service,
            events=[self.sample_event],
            categories=[self.sample_cat_active, self.sample_cat_inactive],
        )

    def tearDown(self) -> None:
        self.dialog.destroy()

    def test_rejects_unselected_event(self) -> None:
        self.dialog._event_combo.set("")
        self.dialog._category_combo.set("[1] Âm thanh ánh sáng")
        self.dialog._desc_var.set("Thuê micro")
        self.dialog._amount_var.set("500000")
        self.dialog._date_var.set("2026-12-01")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("sự kiện", self.dialog._error_var.get().lower())

    def test_rejects_unselected_category(self) -> None:
        self.dialog._event_combo.set("[1] Tech Summit 2026")
        self.dialog._category_combo.set("")
        self.dialog._desc_var.set("Thuê micro")
        self.dialog._amount_var.set("500000")
        self.dialog._date_var.set("2026-12-01")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("danh mục", self.dialog._error_var.get().lower())

    def test_rejects_empty_description(self) -> None:
        self.dialog._event_combo.set("[1] Tech Summit 2026")
        self.dialog._category_combo.set("[1] Âm thanh ánh sáng")
        self.dialog._desc_var.set("   ")
        self.dialog._amount_var.set("500000")
        self.dialog._date_var.set("2026-12-01")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("nội dung chi", self.dialog._error_var.get().lower())

    def test_rejects_description_exceeding_255_chars(self) -> None:
        self.dialog._event_combo.set("[1] Tech Summit 2026")
        self.dialog._category_combo.set("[1] Âm thanh ánh sáng")
        self.dialog._desc_var.set("X" * 256)
        self.dialog._amount_var.set("500000")
        self.dialog._date_var.set("2026-12-01")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("255 ký tự", self.dialog._error_var.get())

    def test_rejects_invalid_amount_values(self) -> None:
        self.dialog._event_combo.set("[1] Tech Summit 2026")
        self.dialog._category_combo.set("[1] Âm thanh ánh sáng")
        self.dialog._desc_var.set("Chi phí hợp lệ")
        self.dialog._date_var.set("2026-12-01")

        for invalid_val in ("abc", "0", "-500", "100.123"):
            self.dialog._amount_var.set(invalid_val)
            result = self.dialog._validate_client()
            self.assertIsNone(result, f"Giá trị {invalid_val} phải bị từ chối")
            self.assertIn("số tiền", self.dialog._error_var.get().lower())

    def test_rejects_invalid_date(self) -> None:
        self.dialog._event_combo.set("[1] Tech Summit 2026")
        self.dialog._category_combo.set("[1] Âm thanh ánh sáng")
        self.dialog._desc_var.set("Chi phí hợp lệ")
        self.dialog._amount_var.set("500000")

        self.dialog._date_var.set("không-phải-ngày")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("ngày chi", self.dialog._error_var.get().lower())

    def test_accepts_valid_inputs(self) -> None:
        self.dialog._event_combo.set("[1] Tech Summit 2026")
        self.dialog._category_combo.set("[1] Âm thanh ánh sáng")
        self.dialog._desc_var.set("Thuê loa hội trường")
        self.dialog._amount_var.set("  2,500,000.50  ")
        self.dialog._date_var.set("2026-12-01")
        self.dialog._payee_var.set("Công ty Âm Thanh Pro")
        self.dialog._notes_text.delete("1.0", tk.END)
        self.dialog._notes_text.insert("1.0", "Hợp đồng số 12/2026")

        result = self.dialog._validate_client()
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.event_id, 1)
        self.assertEqual(result.category_id, 1)
        self.assertEqual(result.description, "Thuê loa hội trường")
        self.assertEqual(result.amount, Decimal("2500000.50"))
        self.assertEqual(result.expense_date, date(2026, 12, 1))
        self.assertEqual(result.payee, "Công ty Âm Thanh Pro")
        self.assertEqual(result.notes, "Hợp đồng số 12/2026")

    def test_editing_allows_keeping_inactive_category(self) -> None:
        sample_expense = Expense(
            expense_id=99,
            event_id=1,
            category_id=2,  # Danh mục inactive
            description="Chi phí cũ",
            amount=Decimal("1000000.00"),
            expense_date=date(2026, 11, 15),
            payee="NCC Cũ",
            notes=None,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        edit_dlg = ExpenseDialog(
            self.root,
            expense_service=self.mock_exp_service,
            category_service=self.mock_cat_service,
            events=[self.sample_event],
            categories=[self.sample_cat_active, self.sample_cat_inactive],
            expense=sample_expense,
        )
        try:
            # Kiểm tra danh mục inactive vẫn được chọn và cho phép lưu khi giữ nguyên
            result = edit_dlg._validate_client()
            self.assertIsNotNone(result)
            assert result is not None
            self.assertEqual(result.category_id, 2)
        finally:
            edit_dlg.destroy()


class ExpenseDetailDialogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.sample_event = Event(
            event_id=1,
            venue_id=10,
            title="Tech Summit 2026",
            description=None,
            start_at=datetime(2026, 12, 1, 9, 0),
            end_at=datetime(2026, 12, 1, 17, 0),
            capacity_limit=200,
            budget=Decimal("50000000.00"),
            status="scheduled",
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        self.sample_cat = ExpenseCategory(
            category_id=1,
            name="Thiết bị",
            description=None,
            is_active=True,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        self.sample_expense = Expense(
            expense_id=15,
            event_id=1,
            category_id=1,
            description="Thuê máy quay 4K",
            amount=Decimal("3500000.00"),
            expense_date=date(2026, 12, 1),
            payee="Studio ABC",
            notes="Đặt cọc 50%",
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )

    def test_dialog_displays_info(self) -> None:
        dlg = ExpenseDetailDialog(
            self.root,
            expense=self.sample_expense,
            event=self.sample_event,
            category=self.sample_cat,
        )
        try:
            self.assertEqual(dlg.title(), "Chi tiết khoản chi")
        finally:
            dlg.destroy()


class ExpenseViewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.mock_exp_service = MagicMock()
        self.mock_cat_service = MagicMock()
        self.mock_event_service = MagicMock()

        self.sample_events = [
            Event(
                event_id=1,
                venue_id=10,
                title="Hội thảo Khởi nghiệp",
                description=None,
                start_at=datetime(2026, 12, 1, 9, 0),
                end_at=datetime(2026, 12, 1, 17, 0),
                capacity_limit=100,
                budget=Decimal("20000000.00"),
                status="scheduled",
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
            Event(
                event_id=2,
                venue_id=11,
                title="Sự kiện không ngân sách",
                description=None,
                start_at=datetime(2026, 12, 5, 9, 0),
                end_at=datetime(2026, 12, 5, 17, 0),
                capacity_limit=50,
                budget=Decimal("0.00"),
                status="draft",
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
        ]
        self.sample_categories = [
            ExpenseCategory(
                category_id=1,
                name="Thuê địa điểm",
                description="Chi phí thuê phòng hội trường",
                is_active=True,
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
            ExpenseCategory(
                category_id=2,
                name="Ăn uống",
                description=None,
                is_active=False,
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
        ]
        self.sample_expenses = [
            Expense(
                expense_id=1,
                event_id=1,
                category_id=1,
                description="Tiền thuê hội trường A",
                amount=Decimal("15000000.00"),
                expense_date=date(2026, 12, 1),
                payee="Trung tâm Hội nghị",
                notes=None,
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
            Expense(
                expense_id=2,
                event_id=1,
                category_id=2,
                description="Ăn nhẹ",
                amount=Decimal("2000000.00"),
                expense_date=date(2026, 12, 1),
                payee=None,
                notes=None,
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
        ]

        with patch.object(ExpenseView, "refresh"):
            self.view = ExpenseView(
                self.root,
                expense_service=self.mock_exp_service,
                expense_category_service=self.mock_cat_service,
                event_service=self.mock_event_service,
            )
            self.view._events_by_id = {e.event_id: e for e in self.sample_events}
            self.view._categories_by_id = {c.category_id: c for c in self.sample_categories}

    def tearDown(self) -> None:
        self.view.destroy()

    def test_switch_notebook_tabs(self) -> None:
        # Ban đầu ở tab Khoản chi (index 0)
        self.assertEqual(self.view._notebook.index("current"), 0)
        # Chuyển sang tab Danh mục chi phí (index 1)
        self.view._notebook.select(1)
        self.assertEqual(self.view._notebook.index("current"), 1)

    def test_render_expenses_populates_treeview(self) -> None:
        self.view._is_loading_expenses = False
        self.view._render_expenses(self.sample_expenses)
        children = self.view._exp_tree.get_children()
        self.assertEqual(len(children), 2)
        self.assertIn("2 khoản chi", self.view._exp_count_var.get())

        row1 = self.view._exp_tree.item(children[0])
        self.assertEqual(row1["values"][1], "Hội thảo Khởi nghiệp")
        self.assertEqual(row1["values"][2], "Thuê địa điểm")
        self.assertEqual(row1["values"][3], "Tiền thuê hội trường A")
        self.assertIn("15,000,000.00", str(row1["values"][4]))

    def test_render_empty_expenses(self) -> None:
        self.view._is_loading_expenses = False
        self.view._render_expenses([])
        children = self.view._exp_tree.get_children()
        self.assertEqual(len(children), 0)
        self.assertIn("0 khoản chi", self.view._exp_count_var.get())

    def test_render_categories_populates_treeview(self) -> None:
        self.view._is_loading_categories = False
        self.view._render_categories(self.sample_categories)
        children = self.view._cat_tree.get_children()
        self.assertEqual(len(children), 2)
        self.assertIn("2 danh mục", self.view._cat_count_var.get())

        row1 = self.view._cat_tree.item(children[0])
        self.assertEqual(row1["values"][1], "Thuê địa điểm")
        self.assertEqual(row1["values"][3], "Đang hoạt động")

        row2 = self.view._cat_tree.item(children[1])
        self.assertEqual(row2["values"][1], "Ăn uống")
        self.assertEqual(row2["values"][3], "Đã ngừng hoạt động")

    def test_selection_updates_expense_buttons(self) -> None:
        self.view._is_loading_expenses = False
        self.view._render_expenses(self.sample_expenses)

        # Chưa chọn
        self.assertEqual(str(self.view._btn_view_exp["state"]), "disabled")
        self.assertEqual(str(self.view._btn_edit_exp["state"]), "disabled")
        self.assertEqual(str(self.view._btn_delete_exp["state"]), "disabled")

        # Chọn dòng 1
        self.view._exp_tree.selection_set("1")
        self.view._on_expense_select(MagicMock())
        self.assertEqual(str(self.view._btn_view_exp["state"]), "normal")
        self.assertEqual(str(self.view._btn_edit_exp["state"]), "normal")
        self.assertEqual(str(self.view._btn_delete_exp["state"]), "normal")

    def test_selection_updates_category_buttons(self) -> None:
        self.view._is_loading_categories = False
        self.view._render_categories(self.sample_categories)

        # Chưa chọn
        self.assertEqual(str(self.view._btn_view_cat["state"]), "disabled")
        self.assertEqual(str(self.view._btn_edit_cat["state"]), "disabled")
        self.assertEqual(str(self.view._btn_toggle_cat["state"]), "disabled")
        self.assertEqual(str(self.view._btn_delete_cat["state"]), "disabled")

        # Chọn dòng 1 (active) -> nút toggle là "Ngừng hoạt động"
        self.view._cat_tree.selection_set("1")
        self.view._on_category_select(MagicMock())
        self.assertEqual(str(self.view._btn_view_cat["state"]), "normal")
        self.assertEqual(self.view._btn_toggle_cat["text"], "Ngừng hoạt động")

        # Chọn dòng 2 (inactive) -> nút toggle là "Kích hoạt lại"
        self.view._cat_tree.selection_set("2")
        self.view._on_category_select(MagicMock())
        self.assertEqual(str(self.view._btn_view_cat["state"]), "normal")
        self.assertEqual(self.view._btn_toggle_cat["text"], "Kích hoạt lại")

    def test_budget_summary_unselected_event(self) -> None:
        self.view._update_budget_summary(selected_event_id=None, total_event_actual=None)
        self.assertIn("Vui lòng chọn sự kiện", self.view._budget_val_var.get())
        self.assertEqual(self.view._diff_val_var.get(), "-")

    def test_budget_summary_within_budget(self) -> None:
        # Event 1: budget 20,000,000, actual 17,000,000 -> còn dư 3,000,000
        self.view._update_budget_summary(selected_event_id=1, total_event_actual=Decimal("17000000.00"))
        self.assertIn("20,000,000.00", self.view._budget_val_var.get())
        self.assertIn("17,000,000.00", self.view._actual_val_var.get())
        self.assertIn("+3,000,000.00", self.view._diff_val_var.get())
        self.assertIn("Trong hạn mức", self.view._diff_status_var.get())

    def test_budget_summary_over_budget(self) -> None:
        # Event 1: budget 20,000,000, actual 25,000,000 -> vượt 5,000,000
        self.view._update_budget_summary(selected_event_id=1, total_event_actual=Decimal("25000000.00"))
        self.assertIn("20,000,000.00", self.view._budget_val_var.get())
        self.assertIn("25,000,000.00", self.view._actual_val_var.get())
        self.assertIn("-5,000,000.00", self.view._diff_val_var.get())
        self.assertIn("Cảnh báo", self.view._diff_status_var.get())

    def test_budget_summary_zero_budget(self) -> None:
        self.view._update_budget_summary(selected_event_id=2, total_event_actual=Decimal("1000000.00"))
        self.assertEqual(self.view._budget_val_var.get(), "0.00 VNĐ")
        self.assertEqual(self.view._diff_val_var.get(), "-1,000,000.00 VNĐ")
        self.assertIn("Cảnh báo", self.view._diff_status_var.get())

    def test_refresh_resets_expense_filters(self) -> None:
        self.view._exp_event_filter_var.set("[1] Hội thảo Khởi nghiệp")
        self.view._exp_category_filter_var.set("[1] Thuê địa điểm")
        with patch.object(self.view, "_load_expenses") as mock_load:
            self.view._on_refresh_expenses()
            self.assertEqual(self.view._exp_event_filter_var.get(), EXPENSE_FILTER_ALL_EVENTS)
            self.assertEqual(self.view._exp_category_filter_var.get(), FILTER_ALL_CATEGORIES)
            mock_load.assert_called_once()

class SponsorshipUiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.sponsors = Mock(spec=SponsorService)
        self.sponsorships = Mock(spec=SponsorshipService)
        self.events = Mock(spec=EventService)
        stamp = datetime(2030, 5, 20, 8)
        self.event = Event(
            1, 1, "Hội nghị Mùa hè", None, stamp, stamp, None,
            Decimal("10.00"), "completed", stamp, stamp,
        )
        self.cancelled = replace(
            self.event, event_id=2, title="Đã hủy", status="cancelled",
        )
        self.sponsor = Sponsor(
            1, "Công ty Ánh Dương", "Hà An", "an@example.invalid",
            "+84 123", "Hà Nội", "Hồ sơ", True, stamp, stamp,
        )
        self.inactive = replace(
            self.sponsor, sponsor_id=2, name="Đối tác cũ", is_active=False,
        )
        self.other_inactive = replace(
            self.inactive, sponsor_id=3, name="Đối tác ngừng khác",
        )
        self.item = Sponsorship(
            10, 1, 1, Decimal("0.10"), "pledged",
            "In logo", None, "Đã liên hệ", stamp, stamp,
        )
        self.sponsors.list_sponsors.return_value = [
            self.sponsor, self.inactive,
        ]
        self.sponsorships.list_sponsorships.return_value = [self.item]
        self.sponsorships.totals_for_event.return_value = SponsorshipTotals(
            Decimal("0.30"), Decimal("0.10"),
        )
        self.events.list_events.return_value = [self.event, self.cancelled]

    def _jobs(self, module: str) -> Mock:
        patcher = patch(f"event_manager.ui.views.{module}.run_async")
        mocked = patcher.start()
        self.addCleanup(patcher.stop)
        return mocked

    def _complete(self, worker: Mock) -> None:
        _, task, done, _ = worker.call_args.args
        done(task())

    def _view(self) -> tuple[SponsorshipView, Mock]:
        worker = self._jobs("sponsorship_view")
        view = SponsorshipView(
            self.root, self.sponsors, self.sponsorships, self.events,
        )
        self.addCleanup(view.destroy)
        for call in worker.call_args_list[:2]:
            _, task, done, _ = call.args
            done(task())
        return view, worker

    def _dialog(self, **kwargs) -> SponsorshipDialog:
        events = {e.event_id: e for e in (self.event, self.cancelled)}
        sponsors = {
            s.sponsor_id: s
            for s in (self.sponsor, self.inactive, self.other_inactive)
        }
        dialog = SponsorshipDialog(
            self.root, self.sponsorships, events, sponsors, Mock(), **kwargs,
        )
        self.addCleanup(self._destroy_dialog, dialog)
        return dialog

    def _destroy_dialog(self, dialog: tk.Toplevel) -> None:
        if dialog.winfo_exists():
            dialog.destroy()

    def _enter(self, widget: ttk.Entry, value: str) -> None:
        widget.delete(0, tk.END)
        widget.insert(0, value)

    def test_navigation_opens_sponsorship_view_and_both_tabs(self) -> None:
        worker = self._jobs("sponsorship_view")
        window = MainWindow(
            self.root, sponsor_service=self.sponsors,
            sponsorship_service=self.sponsorships,
        )
        self.addCleanup(window.destroy)
        button = window._navigation_buttons["sponsors"]
        self.assertEqual(button.cget("text"), "Quản lý tài trợ")
        button.invoke()
        view, = window._content_panel.winfo_children()
        self.assertIsInstance(view, SponsorshipView)
        first, second = view.notebook.tabs()
        self.assertEqual(view.notebook.tab(first, "text"), "Khoản tài trợ")
        view.notebook.select(second)
        self.assertEqual(
            view.notebook.tab(view.notebook.select(), "text"), "Nhà tài trợ",
        )
        self.assertEqual(worker.call_count, 1)

    def test_rows_show_names_status_and_empty_state(self) -> None:
        view, _ = self._view()
        self.assertEqual(view.sponsor_tree.set("1", "name"), self.sponsor.name)
        self.assertEqual(
            view.sponsor_tree.set("2", "active"), "Đã ngừng hoạt động",
        )
        tree = view.sponsorship_tree
        self.assertEqual(tree.set("10", "event"), self.event.title)
        self.assertEqual(tree.set("10", "sponsor"), self.sponsor.name)
        self.assertEqual(tree.set("10", "status"), "Đã cam kết")
        view._render_sponsors([])
        view._render_sponsorships([])
        self.assertEqual(view.sponsor_tree.get_children(), ())
        self.assertEqual(view.sponsorship_tree.get_children(), ())
        self.assertIn("Không có", view.sponsor_count.get())
        self.assertIn("Không có", view.sponsorship_count.get())

    def test_search_and_activity_filter_call_service(self) -> None:
        view, worker = self._view()
        self._enter(view.search_entry, "Hà An")
        view.activity_filter.current(1)
        view.activity_filter.event_generate("<<ComboboxSelected>>")
        self._complete(worker)
        self.sponsors.list_sponsors.assert_called_with("Hà An", True)
        view._reset_sponsor_filters()
        self._complete(worker)
        self.sponsors.list_sponsors.assert_called_with("", None)

    def test_combined_filters_totals_and_failed_summary(self) -> None:
        view, worker = self._view()
        self.sponsorships.totals_for_event.assert_not_called()
        self.assertIn("Chọn một sự kiện", view.summary_context.get())
        view.event_filter.current(1)
        view.sponsor_filter.current(2)
        view.status_filter.current(2)
        view.status_filter.event_generate("<<ComboboxSelected>>")
        self._complete(worker)
        self.sponsorships.list_sponsorships.assert_called_with(
            1, 2, "received",
        )
        self.sponsorships.totals_for_event.assert_called_once_with(1)
        self.assertEqual(
            [value.get() for value in view.summary_values],
            ["0.30 VNĐ", "0.10 VNĐ", "0.20 VNĐ"],
        )
        self.sponsorships.totals_for_event.return_value = SponsorshipTotals(
            Decimal("0.00"), Decimal("0.00"),
        )
        view._load_sponsorships()
        self._complete(worker)
        self.assertEqual(
            [v.get() for v in view.summary_values], ["0.00 VNĐ"] * 3,
        )
        with patch("tkinter.messagebox.showerror") as show:
            view._load_sponsorships()
            error = DatabaseOperationError("SQL token host=private")
            worker.call_args.args[3](error)
        self.assertEqual(
            [value.get() for value in view.summary_values], ["—"] * 3,
        )
        self.assertNotIn("private", show.call_args.args[1])
        self.assertIn("cơ sở dữ liệu", show.call_args.args[1])

    def test_latest_filter_result_wins(self) -> None:
        view, worker = self._view()
        view.event_filter.current(1)
        view.event_filter.event_generate("<<ComboboxSelected>>")
        _, old_task, old_result, old_error = worker.call_args.args
        view.event_filter.current(2)
        view.event_filter.event_generate("<<ComboboxSelected>>")
        self._complete(worker)
        self.assertIn(self.cancelled.title, view.summary_context.get())
        old_result(old_task())
        with patch("tkinter.messagebox.showerror") as show:
            old_error(DatabaseOperationError("Lỗi của truy vấn trước"))
            show.assert_not_called()
        self.assertEqual(view.event_filter.current(), 2)
        self.assertIn(self.cancelled.title, view.summary_context.get())

    def test_buttons_follow_sponsorship_and_event_status(self) -> None:
        view, _ = self._view()
        received = replace(
            self.item, status="received", received_at=self.item.created_at,
        )
        for item, editable, can_transition in (
            (self.item, True, True),
            (received, True, False),
            (replace(self.item, status="cancelled"), True, False),
            (replace(self.item, event_id=self.cancelled.event_id),
             False, False),
        ):
            with self.subTest(status=item.status, event_id=item.event_id):
                view._render_sponsorships([item])
                view.sponsorship_tree.selection_set(str(item.sponsorship_id))
                view._sync_actions()
                self.assertTrue(
                    view.detail_sponsorship_button.instate(["!disabled"]),
                )
                self.assertEqual(
                    view.edit_sponsorship_button.instate(["!disabled"]),
                    editable,
                )
                for button in (
                    view.receive_button, view.cancel_button,
                    view.delete_sponsorship_button,
                ):
                    self.assertEqual(
                        button.instate(["!disabled"]), can_transition,
                    )
        view.sponsor_tree.selection_set("2")
        view._sync_actions()
        self.assertEqual(
            view.toggle_sponsor_button.cget("text"), "Kích hoạt lại",
        )

    def test_sponsor_form_validates_and_sends_create_and_update(self) -> None:
        worker = self._jobs("sponsorship_dialog")
        new = SponsorDialog(self.root, self.sponsors, Mock())
        self.addCleanup(self._destroy_dialog, new)
        new.save_button.invoke()
        self.assertIn("tên nhà tài trợ", new._error.cget("text"))
        self._enter(new.name_entry, "x" * 151)
        new.save_button.invoke()
        self.assertIn("150 ký tự", new._error.cget("text"))
        self._enter(new.name_entry, " Nhà tài trợ ")
        self._enter(new.email_entry, "sai")
        new.save_button.invoke()
        self.assertIn("tên@miền", new._error.cget("text"))
        worker.assert_not_called()
        self._enter(new.email_entry, "an@example.invalid")
        new.save_button.invoke()
        self._complete(worker)
        self.sponsors.create_sponsor.assert_called_once_with(SponsorInput(
            "Nhà tài trợ", email="an@example.invalid",
        ))
        edit = SponsorDialog(self.root, self.sponsors, Mock(), self.inactive)
        self.addCleanup(self._destroy_dialog, edit)
        self.assertEqual(edit.address_entry.get(), self.inactive.address)
        self.assertFalse(edit.active.get())
        self._enter(edit.phone_entry, "+84 999")
        edit.save_button.invoke()
        self._complete(worker)
        key, payload = self.sponsors.update_sponsor.call_args.args
        self.assertEqual(key, self.inactive.sponsor_id)
        self.assertEqual(payload.phone, "+84 999")
        self.assertFalse(payload.is_active)

    def test_create_filters_choices_and_validates_exact_decimal(self) -> None:
        worker = self._jobs("sponsorship_dialog")
        dialog = self._dialog()
        self.assertEqual(len(dialog.event_combo.cget("values")), 1)
        self.assertEqual(len(dialog.sponsor_combo.cget("values")), 1)
        dialog.save_button.invoke()
        self.assertIn(
            "chọn sự kiện và nhà tài trợ", dialog._error.cget("text"),
        )
        dialog.event_combo.current(0)
        dialog.sponsor_combo.current(0)
        for amount in ("0", "-1", "123,45", "1.234", "10000000000000.00"):
            with self.subTest(amount=amount):
                self._enter(dialog.amount_entry, amount)
                dialog.save_button.invoke()
                worker.assert_not_called()
                self.assertTrue(dialog._error.cget("text"))
        self._enter(dialog.amount_entry, "1,000.10")
        dialog.benefits_text.insert("1.0", "Logo")
        dialog.save_button.invoke()
        self._complete(worker)
        self.sponsorships.create_sponsorship.assert_called_once_with(
            SponsorshipInput(1, 1, Decimal("1000.10"), benefits="Logo"),
        )

    def test_terminal_fields_are_locked_and_keep_inactive_sponsor(self) -> None:
        worker = self._jobs("sponsorship_dialog")
        for status in ("received", "cancelled"):
            with self.subTest(status=status):
                item = replace(
                    self.item, sponsor_id=self.inactive.sponsor_id,
                    status=status,
                    received_at=(
                        self.item.created_at if status == "received" else None
                    ),
                )
                dialog = self._dialog(item=item)
                self.assertTrue(dialog.event_combo.instate(["disabled"]))
                self.assertTrue(dialog.sponsor_combo.instate(["disabled"]))
                self.assertTrue(dialog.amount_entry.instate(["readonly"]))
                self.assertTrue(dialog.received_entry.instate(["readonly"]))
                self.assertIn(self.inactive.name, dialog.sponsor_combo.get())
                self.assertNotIn(
                    self.other_inactive.name,
                    str(dialog.sponsor_combo.cget("values")),
                )
                dialog.notes_text.delete("1.0", tk.END)
                dialog.notes_text.insert("1.0", "Đã đối soát")
                dialog.save_button.invoke()
                self._complete(worker)
                self.sponsorships.update_sponsorship.assert_called_with(
                    item.sponsorship_id, SponsorshipInput(
                        item.event_id, item.sponsor_id, item.amount,
                        item.status,
                        item.benefits, item.received_at, "Đã đối soát",
                    ),
                )
        pledged = self._dialog(
            item=replace(self.item, sponsor_id=self.inactive.sponsor_id),
        )
        self.assertIn("đã ngừng hoạt động", pledged.sponsor_combo.get())
        self.assertTrue(
            pledged.sponsor_combo.instate(["readonly", "!disabled"]),
        )

    def test_receive_form_validates_date_and_confirms(self) -> None:
        worker = self._jobs("sponsorship_dialog")
        dialog = self._dialog(item=self.item, receive=True)
        self.assertEqual(dialog.save_button.cget("text"), "Xác nhận đã nhận")
        self._enter(dialog.received_entry, "2030-02-30 08:00:00")
        dialog.save_button.invoke()
        worker.assert_not_called()
        self.assertIn("YYYY-MM-DD", dialog._error.cget("text"))
        self._enter(dialog.received_entry, "2030-05-20 09:10:11")
        dialog.save_button.invoke()
        self._complete(worker)
        self.sponsorships.update_sponsorship.assert_called_once_with(
            self.item.sponsorship_id, SponsorshipInput(
                1, 1, Decimal("0.10"), "received", "In logo",
                datetime(2030, 5, 20, 9, 10, 11), "Đã liên hệ",
            ),
        )

    def test_pending_save_guards_repeat_and_keeps_form_on_error(self) -> None:
        worker = self._jobs("sponsorship_dialog")
        dialog = self._dialog(event_id=1, sponsor_id=1)
        self._enter(dialog.amount_entry, "20.50")
        dialog.save_button.invoke()
        dialog.save_button.invoke()
        event = SimpleNamespace(widget=dialog.amount_entry)
        dialog._enter(event, dialog._submit)
        dialog._close()
        dialog.tk.call(dialog.protocol("WM_DELETE_WINDOW"))
        self.assertTrue(dialog.winfo_exists())
        worker.assert_called_once()
        worker.call_args.args[3](SponsorshipDuplicateError("Cặp đã tồn tại"))
        self.assertIn("đã tồn tại", dialog._error.cget("text"))
        self.assertEqual(dialog.amount_entry.get(), "20.50")
        self.assertTrue(dialog.save_button.instate(["!disabled"]))
        dialog.save_button.invoke()
        worker.call_args.args[3](RuntimeError("SELECT token host=private"))
        self.assertNotIn("private", dialog._error.cget("text"))
        self.assertEqual(dialog.amount_entry.get(), "20.50")

    def test_referenced_sponsor_delete_shows_history_guidance(self) -> None:
        view, worker = self._view()
        view.sponsor_tree.selection_set("1")
        view._sync_actions()
        self.sponsors.delete_sponsor.side_effect = SponsorInUseError(
            "Nhà tài trợ đã có khoản tài trợ. "
            "Có thể ngừng hoạt động để giữ lịch sử."
        )
        with patch(
            "tkinter.messagebox.askyesno", return_value=False,
        ) as confirm:
            view.delete_sponsor_button.invoke()
            self.assertEqual(worker.call_count, 2)
            confirm.return_value = True
            view.delete_sponsor_button.invoke()
        _, task, _, failed = worker.call_args.args
        with self.assertRaises(SponsorInUseError) as error:
            task()
        with patch("tkinter.messagebox.showerror") as show:
            failed(error.exception)
        self.sponsors.delete_sponsor.assert_called_once_with(1)
        self.assertIn("ngừng hoạt động", show.call_args.args[1])
        self.assertTrue(view.sponsor_tree.exists("1"))

    def test_cancelled_event_dialog_exposes_no_write_action(self) -> None:
        worker = self._jobs("sponsorship_dialog")
        dialog = self._dialog(item=replace(
            self.item, event_id=self.cancelled.event_id,
        ))
        self.assertIsNone(dialog.save_button)
        self.assertTrue(dialog.amount_entry.instate(["readonly"]))
        self.assertEqual(str(dialog.benefits_text.cget("state")), "disabled")
        self.assertIn(self.cancelled.title, dialog.event_combo.get())
        worker.assert_not_called()


class EmailUiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        setup_theme(ttk.Style(self.root))
        self.email = Mock(spec=EmailService)
        self.events = Mock(spec=EventService)
        self.attendees = Mock(spec=AttendeeService)
        self.registrations = Mock(spec=RegistrationService)
        self.compose_jobs = self._patch("email_view.run_async")
        self.history_jobs = self._patch("email_history_view.run_async")
        self.confirm = self._patch("email_view.messagebox.askyesno")
        self.confirm.return_value = True
        self.error = self._patch("email_view.messagebox.showerror")
        now = datetime(2020, 1, 1)
        start = datetime(2099, 6, 15, 10)
        self.event = Event(
            1, 1, "Hội thảo", None, start, start.replace(hour=12),
            None, Decimal("0.00"), "scheduled", now, now,
        )
        self.events.list_events.return_value = [
            self.event,
            replace(self.event, event_id=2, status="draft"),
            replace(self.event, event_id=3, status="completed"),
            replace(self.event, event_id=4, status="cancelled"),
            replace(self.event, event_id=5, start_at=now),
        ]
        self.people = [
            EmailRecipient(i, f"Người nhận {i}", f"person{i}@example.com")
            for i in range(1, 6)
        ]
        self.email.list_recipients.return_value = self.people
        self.registrations.list_registrations.return_value = [
            Registration(1, 1, 2, "registered", now, None, None, now),
        ]
        self.draft = EmailContent("Tiêu đề có dấu", "Xin chào,\nHẹn gặp lại.")
        self.email.build_email.return_value = self.draft
        self.attendees.list_attendees.return_value = [
            Attendee(1, "Người nhận 1", "new@example.com", None, None, None,
                     now, now),
        ]
        self.log = EmailLog(
            42, 1, 1, "reminder", "old@example.com", "Nhắc lịch", "pending",
            None, None, now, now,
        )
        self.email.list_logs.return_value = [self.log]
        self.email.get_log.return_value = self.log

    def _patch(self, name: str) -> Mock:
        patcher = patch(f"event_manager.ui.views.{name}")
        self.addCleanup(patcher.stop)
        return patcher.start()

    def _view(self) -> EmailView:
        view = EmailView(
            self.root, self.email, self.events, self.attendees,
            self.registrations,
        )
        self.addCleanup(view.destroy)
        self._finish(self.compose_jobs.call_args)
        return view

    @staticmethod
    def _finish(job) -> None:
        _, task, success, failure = job.args
        try:
            result = task()
        except Exception as error:
            failure(error)
        else:
            success(result)

    @staticmethod
    def _select(combo: ttk.Combobox, index: int) -> None:
        combo.current(index)
        combo.event_generate("<<ComboboxSelected>>")

    def _choose_event(self, view: EmailView) -> None:
        self._select(view.event_combo, 0)
        for job in self.compose_jobs.call_args_list[-2:]:
            self._finish(job)

    def _compose(self) -> EmailView:
        view = self._view()
        self._choose_event(view)
        return view

    def test_sidebar_opens_email_and_history_tab_without_sending(self) -> None:
        window = MainWindow(
            self.root, email_service=self.email,
            attendee_service=self.attendees,
        )
        self.addCleanup(window.destroy)
        button = window._navigation_buttons["email"]
        self.assertEqual(button.cget("text"), "Quản lý email")
        button.invoke()
        view, = window._content_panel.winfo_children()
        self.assertIsInstance(view, EmailView)
        self.assertEqual(
            [view.notebook.tab(tab, "text") for tab in view.notebook.tabs()],
            ["Soạn và gửi email", "Lịch sử gửi"],
        )
        self.assertEqual(view.notebook.select(), str(view.compose_tab))
        view.notebook.select(view.history)
        self.root.update_idletasks()
        self.assertEqual(view.notebook.select(), str(view.history))
        self.email.send_batch.assert_not_called()
        window._navigation_buttons["attendees"].invoke()
        self.assertIsInstance(
            window._content_panel.winfo_children()[0], AttendeeView,
        )
        self.assertFalse(view.winfo_exists())

    def test_select_recipients_and_clear_when_type_changes(self) -> None:
        view = self._compose()
        self.email.list_recipients.assert_called_once_with(1, "invitation")
        tree = view.recipient_tree
        self.assertEqual(tree.set("1", "registration"), "Chưa đăng ký")
        self.assertEqual(tree.set("2", "registration"), "Đã đăng ký")
        self.assertEqual(tree.set("2", "email"), "person2@example.com")
        tree.selection_set("1")
        tree.event_generate("<<TreeviewSelect>>")
        self.assertEqual(view.selected_note.get(), "Đã chọn 1 người")
        tree.selection_add("2")
        tree.event_generate("<<TreeviewSelect>>")
        self.assertEqual(view.selected_note.get(), "Đã chọn 2 người")
        view.select_all_button.invoke()
        self.assertEqual(len(tree.selection()), 5)
        view.clear_button.invoke()
        self.assertEqual(tree.selection(), ())
        self.assertTrue(view.send_button.instate(["disabled"]))
        view.select_all_button.invoke()
        self.email.list_recipients.return_value = [self.people[1]]
        self._select(view.type_combo, 1)
        self.assertEqual(tree.selection(), ())
        for job in self.compose_jobs.call_args_list[-2:]:
            self._finish(job)
        self.email.list_recipients.assert_called_with(1, "reminder")
        self.assertEqual(tree.get_children(), ("2",))
        view.reload_button.invoke()
        self._finish(self.compose_jobs.call_args)
        self.email.send_batch.assert_not_called()

    def test_unavailable_events_never_offer_to_send(self) -> None:
        view = self._view()
        for index in range(1, 5):
            with self.subTest(index=index):
                self._select(view.event_combo, index)
                self.assertIn("giờ Việt Nam", view.event_info.get())
                self.assertIn("Chỉ gửi trước", view.recipient_note.get())
                self.assertTrue(view.send_button.instate(["disabled"]))
                view.send_button.invoke()
        self.confirm.assert_not_called()
        self.email.list_recipients.assert_not_called()
        self.email.send_batch.assert_not_called()

    def test_preview_and_template_keep_drafts_per_type(self) -> None:
        preview = self._patch("email_view.show_email_text")
        view = self._compose()
        self.email.build_email.assert_called_once_with(1, "invitation")
        view.subject.delete(0, tk.END)
        view.subject.insert(0, "Bản nháp đã chỉnh")
        view.preview_button.invoke()
        self.assertIn("Bản nháp đã chỉnh", preview.call_args.args[2])
        self.assertIn(self.draft.body, preview.call_args.args[2])
        self._select(view.type_combo, 1)
        self._finish(self.compose_jobs.call_args)
        self.email.build_email.assert_called_with(1, "reminder")
        self._select(view.type_combo, 0)
        self.assertEqual(view.subject.get(), "Bản nháp đã chỉnh")
        self.confirm.return_value = False
        view.template_button.invoke()
        self.assertEqual(view.subject.get(), "Bản nháp đã chỉnh")
        self.confirm.return_value = True
        view.template_button.invoke()
        self._finish(self.compose_jobs.call_args)
        self.assertEqual(view.subject.get(), self.draft.subject)
        self.email.send_batch.assert_not_called()

    def test_stale_recipient_and_template_responses_are_ignored(self) -> None:
        view = self._view()
        self._select(view.event_combo, 0)
        old_recipients, old_template = self.compose_jobs.call_args_list[-2:]
        self._select(view.type_combo, 1)
        new_recipients, new_template = self.compose_jobs.call_args_list[-2:]
        view.subject.insert(0, "Nháp đang soạn")
        self.email.list_recipients.side_effect = [
            [self.people[1]], [self.people[0]],
        ]
        jobs = (new_recipients, old_recipients, old_template, new_template)
        for job in jobs:
            self._finish(job)
        self.assertEqual(view.recipient_tree.get_children(), ("2",))
        self.assertEqual(view.subject.get(), "Nháp đang soạn")

    def test_invalid_subject_body_or_selection_cannot_send(self) -> None:
        view = self._compose()
        view.send_button.invoke()
        self.confirm.assert_not_called()
        view.select_all_button.invoke()
        for subject in ("", " ", "a" * 256, "a\nb"):
            with self.subTest(subject=subject):
                view.subject.delete(0, tk.END)
                view.subject.insert(0, subject)
                view.send_button.invoke()
                self.assertIn("Tiêu đề", view.send_note.get())
        view.subject.delete(0, tk.END)
        view.subject.insert(0, "Hợp lệ")
        view.body.delete("1.0", tk.END)
        view.send_button.invoke()
        self.assertIn("Nội dung", view.send_note.get())
        self.confirm.assert_not_called()
        self.email.send_batch.assert_not_called()

    def test_cancel_and_confirm_freezes_one_batch_and_refreshes(self) -> None:
        results_dialog = self._patch("email_view.show_send_results")
        view = self._compose()
        view.select_all_button.invoke()
        self.confirm.return_value = False
        view.send_button.invoke()
        confirmation = self.confirm.call_args.args[1]
        for fragment in (self.event.title, "Thư mời", "5", self.draft.subject,
                         "email thật"):
            self.assertIn(fragment, confirmation)
        self.assertEqual(self.compose_jobs.call_count, 3)
        self.email.send_batch.assert_not_called()

        def accept(*_args, **_kwargs) -> bool:
            self.assertTrue(view.send_button.instate(["disabled"]))
            view.send_button.invoke()
            return True

        self.confirm.side_effect = accept
        view.send_button.invoke()
        view.send_button.invoke()
        view.send_button.event_generate("<Return>")
        self.assertEqual(self.confirm.call_count, 2)
        self.assertEqual(str(view.body.cget("state")), "disabled")
        self.assertTrue(view.event_combo.instate(["disabled"]))
        self.assertTrue(view.reload_button.instate(["disabled"]))
        self.assertEqual(self.compose_jobs.call_count, 4)
        batch = [
            EmailSendResult(1, 11, "sent", True),
            EmailSendResult(2, 12, "failed", True),
            EmailSendResult(3, 13, "unknown", False),
            EmailSendResult(4, 14, "sent", False),
            EmailSendResult(5, None, "not_sent", False),
        ]
        self.email.send_batch.return_value = batch
        self._finish(self.compose_jobs.call_args)
        self.email.send_batch.assert_called_once_with(
            1, (1, 2, 3, 4, 5), "invitation", self.draft,
        )
        names = {row.attendee_id: row.full_name for row in self.people}
        results_dialog.assert_called_once_with(view, batch, names)
        self.assertIn("1/5", view.send_note.get())
        self.assertEqual(view.recipient_tree.selection(), ())
        self._finish(self.compose_jobs.call_args)
        self._finish(self.history_jobs.call_args)
        self.email.list_logs.assert_called_once()
        self.assertEqual(str(view.body.cget("state")), "normal")

    def test_missing_smtp_preserves_draft_and_redacts_error(self) -> None:
        view = self._compose()
        view.select_all_button.invoke()
        self.email.send_batch.side_effect = ConfigurationError("host=private")
        view.send_button.invoke()
        self._finish(self.compose_jobs.call_args)
        message = self.error.call_args.args[1]
        self.assertIn("SMTP_HOST", message)
        self.assertNotIn("host=private", message)
        self.assertEqual(view.subject.get(), self.draft.subject)
        self.assertEqual(view.body.get("1.0", "end-1c"), self.draft.body)
        self.assertTrue(view.send_button.instate(["!disabled"]))
        self.assertEqual(len(view.recipient_tree.selection()), 5)

    def test_leaving_email_keeps_send_running_and_drops_callback(self) -> None:
        result_dialog = self._patch("email_view.show_send_results")
        started = ThreadEvent()
        release = ThreadEvent()
        completed = ThreadEvent()

        def send(*_args) -> list[EmailSendResult]:
            started.set()
            release.wait(2)
            completed.set()
            return [EmailSendResult(1, 11, "sent", True)]

        self.addCleanup(release.set)
        self.email.send_batch.side_effect = send
        window = MainWindow(self.root, email_service=self.email,
                            event_service=self.events)
        self.addCleanup(window.destroy)
        window._navigation_buttons["email"].invoke()
        view, = window._content_panel.winfo_children()
        self._finish(self.compose_jobs.call_args)
        self._choose_event(view)
        view.recipient_tree.selection_set("1")
        view.recipient_tree.event_generate("<<TreeviewSelect>>")
        self.compose_jobs.side_effect = run_async
        view.send_button.invoke()
        self.assertTrue(started.wait(1))
        polls = set(self.root.tk.splitlist(self.root.tk.call("after", "info")))
        window._navigation_buttons["overview"].invoke()
        self.assertFalse(view.winfo_exists())
        remaining = set(self.root.tk.splitlist(
            self.root.tk.call("after", "info")
        ))
        self.assertTrue(polls - remaining)
        self.assertFalse(completed.is_set())
        release.set()
        self.assertTrue(completed.wait(1))
        self.root.update()
        result_dialog.assert_not_called()
        self.error.assert_not_called()
        self.email.send_batch.assert_called_once_with(
            1, (1,), "invitation", self.draft,
        )

    def test_history_combines_filters_and_keeps_archived_email(self) -> None:
        detail = self._patch("email_history_view.show_email_text")
        view = self._view()
        history = view.history
        view.notebook.select(history)
        view.notebook.event_generate("<<NotebookTabChanged>>")
        self._finish(self.history_jobs.call_args)
        tree = history.tree
        self.assertEqual(tree.set("42", "email"), "old@example.com")
        self.assertEqual(tree.set("42", "status"), "Đang xử lý / Cần đối soát")
        history.event_filter.current(1)
        history.attendee_filter.current(1)
        history.type_filter.current(2)
        self._select(history.status_filter, 1)
        self._finish(self.history_jobs.call_args)
        self.email.list_logs.assert_called_with(
            1, 1, status="pending", email_type="reminder",
        )
        self.log = replace(self.log, error_message="host=private")
        self.email.get_log.return_value = self.log
        tree.selection_set("42")
        tree.event_generate("<<TreeviewSelect>>")
        history.detail_button.invoke()
        self._finish(self.history_jobs.call_args)
        self.email.get_log.assert_called_once_with(42)
        message = detail.call_args.args[2]
        self.assertIn("old@example.com", message)
        self.assertNotIn("new@example.com", message)
        self.assertIn("Nội dung thư không được lưu", message)
        self.assertNotIn("host=private", message)

    def test_history_discards_stale_results_and_can_recover(self) -> None:
        view = self._view()
        history = view.history
        view.notebook.select(history)
        view.notebook.event_generate("<<NotebookTabChanged>>")
        old_job = self.history_jobs.call_args
        self._select(history.status_filter, 2)
        current_job = self.history_jobs.call_args
        old_job.args[2](([self.log], {}, {}))
        self.assertEqual(history.tree.get_children(), ())
        current_job.args[3](DatabaseOperationError("SQL secret"))
        self.assertIn("Không thể tải", history.note.get())
        self.assertNotIn("SQL secret", history.note.get())
        refresh, = [
            child for child in history.detail_button.master.winfo_children()
            if isinstance(child, ttk.Button)
            and child.cget("text") == "Làm mới"
        ]
        refresh.invoke()
        self._finish(self.history_jobs.call_args)
        self.email.list_logs.assert_called_with(
            None, None, status=None, email_type=None,
        )
        self.assertEqual(history.tree.get_children(), ("42",))

    def test_results_dialog_distinguishes_per_recipient_outcomes(self) -> None:
        result = [
            EmailSendResult(1, 11, "sent", True),
            EmailSendResult(2, 12, "failed", True, SMTPResult.REJECTED.value),
            EmailSendResult(3, 13, "unknown", False),
            EmailSendResult(4, 14, "sent", False),
            EmailSendResult(5, None, "not_sent", False),
        ]
        names = {row.attendee_id: row.full_name for row in self.people}
        dialog = show_send_results(self.root, result, names)
        self.addCleanup(dialog.destroy)
        area, = dialog.winfo_children()
        frame, = [w for w in area.winfo_children() if isinstance(w, ttk.Frame)]
        tree, = [
            w for w in frame.winfo_children() if isinstance(w, ttk.Treeview)
        ]
        self.assertEqual(
            [tree.set(key, "status") for key in tree.get_children()],
            [
                "Đã gửi", "Gửi thất bại",
                "Chưa xác định kết quả gửi – cần đối soát",
                "SMTP đã tiếp nhận · lịch sử chưa xác nhận",
                "Không gửi",
            ],
        )
        self.assertEqual(tree.set("3", "log"), "14")
        self.assertEqual(tree.set("4", "recipient"), "Người nhận 5")
        labels = [w for w in area.winfo_children() if isinstance(w, ttk.Label)]
        self.assertIn("1 đã gửi", labels[1].cget("text"))
        tree.selection_set("1")
        tree.event_generate("<<TreeviewSelect>>")
        self.assertEqual(
            dialog.getvar(labels[2].cget("textvariable")),
            SMTPResult.REJECTED.value,
        )


class DashboardUiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(gc.collect)
        self.root = get_tk_root()
        setup_theme(ttk.Style(self.root))
        self.dashboard = Mock(spec=DashboardService)
        self.events = Mock(spec=EventService)
        worker = patch("event_manager.ui.views.dashboard_view.run_async")
        self.jobs = worker.start()
        self.addCleanup(worker.stop)
        self.addCleanup(self.jobs.reset_mock)
        start, end = datetime(2099, 6, 19, 9), datetime(2099, 6, 19, 12)
        self.event = Event(
            1, 1, "Hội thảo công nghệ và kết nối sinh viên", None, start, end,
            None, Decimal("0.00"), "scheduled", start, start,
        )
        self.cancelled = replace(
            self.event, event_id=2, title="Ngày hội đã hủy", status="cancelled",
        )
        self.system = SystemCounts(8, 6, 135, 5, 3)
        self.event_counts = EventCounts(2, 4, 8, 1)
        self.registrations = RegistrationStats(10, 3, 0, 1, 6, 0, 8)
        self.money = FinancialTotals(
            Decimal("0.00"), Decimal("1234567890123.45"),
            Decimal("1500000.55"), Decimal("1000000.30"),
        )
        self.emails = EmailStats(20, 16, 11, 9, 16, 1, 3)
        self.categories = [
            CategoryExpense(3, "Âm thanh và ánh sáng sân khấu", self.money.expenses),
        ]
        self.overview = DashboardOverview(
            self.system, self.event_counts, self.registrations,
            self.money, self.emails, [
                UpcomingEvent(1, self.event.title, start, end, "Phòng hội trường"),
            ],
        )
        self.charts = DashboardCharts(
            self.event_counts,
            [MonthlyEventCount(2098, 12, 8), MonthlyEventCount(2099, 1, 7)],
            self.categories, [EventFinance(
                1, self.event.title, "scheduled", self.money,
            )],
        )
        self.events.list_events.return_value = [self.event, self.cancelled]
        self.dashboard.get_overview.return_value = self.overview
        self.dashboard.get_chart_data.return_value = self.charts
        self.dashboard.get_event_report.side_effect = self.event_report

    def event_report(self, event_id: int) -> EventReport:
        return EventReport(
            self.event if event_id == 1 else self.cancelled, self.registrations,
            self.money, self.emails, self.categories,
        )

    def _view(self, *, load: bool = True) -> DashboardView:
        view = DashboardView(self.root, self.dashboard, self.events)
        self.addCleanup(view.destroy)
        if load:
            self._complete(*self.jobs.call_args_list)
        return view

    def _complete(self, *jobs) -> None:
        for job in jobs:
            _, task, success, failure = job.args
            try:
                value = task()
            except Exception as error:
                failure(error)
            else:
                success(value)

    @staticmethod
    def _chart_labels(chart) -> list[str]:
        canvas = chart.canvas
        return [
            canvas.itemcget(item, "text") for item in canvas.find_all()
            if canvas.type(item) == "text"
        ]

    @staticmethod
    def _value(panel, key: str) -> str:
        return panel.values[key].cget("text")

    @staticmethod
    def _tab(view: DashboardView, tab: ttk.Frame) -> None:
        view.notebook.select(tab)
        view.notebook.event_generate("<<NotebookTabChanged>>")

    def test_dashboard_is_default_and_uses_one_navigation_entry(self) -> None:
        window = MainWindow(
            self.root, event_service=self.events,
            dashboard_service=self.dashboard,
        )
        self.addCleanup(window.destroy)
        view, = window._content_panel.winfo_children()
        self.assertIsInstance(view, DashboardView)
        self.assertNotIn("reports", window._navigation_buttons)
        self.assertEqual(
            [view.notebook.tab(tab, "text") for tab in view.notebook.tabs()],
            ["Tổng quan", "Tài chính", "Báo cáo sự kiện"],
        )
        self._tab(view, view.finance_tab)
        self.assertEqual(view.notebook.select(), str(view.finance_tab))
        self.assertTrue(view.filter_panel.winfo_manager())
        self._tab(view, view.report_tab)
        self.assertFalse(view.filter_panel.winfo_manager())
        with patch.object(EventView, "refresh"):
            window._navigation_buttons["events"].invoke()
        child, = window._content_panel.winfo_children()
        self.assertIsInstance(child, EventView)
        self.assertFalse(view.winfo_exists())
        window._navigation_buttons["overview"].invoke()
        child, = window._content_panel.winfo_children()
        self.assertIsInstance(child, DashboardView)

    def test_overview_shows_system_scope_registrations_and_email(self) -> None:
        view = self._view()
        system, scope = view.system_metrics, view.scope_metrics
        self.assertEqual(self._value(system, "attendees"), "135")
        self.assertEqual(self._value(system, "active_venues"), "6")
        self.assertEqual(self._value(scope, "events"), "15")
        self.assertEqual(self._value(scope, "valid"), "9")
        self.assertEqual(self._value(scope, "check_in_rate"), "0%")
        self.assertEqual(self._value(view.registration_metrics, "attended"), "0")
        self.assertEqual(
            self._value(view.registration_metrics, "registered"), "3",
        )
        for key, expected in (
            ("total", "20"), ("unique_recipients", "16"), ("invitation", "11"),
            ("reminder", "9"), ("sent", "16"), ("failed", "1"), ("pending", "3"),
        ):
            self.assertEqual(self._value(view.email_metrics, key), expected)
        values = view.upcoming_table.tree.item("1", "values")
        self.assertEqual(values, (
            self.event.title, "19/06/2099 09:00", "19/06/2099 12:00",
            "Phòng hội trường",
        ))
        status = self._chart_labels(view.status_chart)
        for label in ("Bản nháp", "Đã lên lịch", "Đã hoàn thành", "Đã hủy"):
            self.assertTrue(any(text.startswith(label[:4]) for text in status))
        months = self._chart_labels(view.month_chart)
        self.assertLess(months.index("12/2098"), months.index("01/2099"))

    def test_combines_and_clears_filters_with_global_system_counts(self) -> None:
        view = self._view()
        view.event_combo.current(1)
        view.status_combo.set("Đã lên lịch")
        view.start_entry.insert(0, "2099-06-01")
        view.end_entry.insert(0, "2099-06-30")
        new_events = EventCounts(0, 1, 0, 0)
        self.dashboard.get_overview.return_value = replace(
            self.overview, events=new_events,
        )
        self.dashboard.get_chart_data.return_value = replace(
            self.charts, events_by_status=new_events,
        )
        view.apply_button.invoke()
        # Lặp cùng bộ lọc trong lúc tải không tạo thêm công việc.
        view.apply_button.invoke()
        self.assertEqual(self.jobs.call_count, 5)
        self._complete(*self.jobs.call_args_list[-2:])
        expected = DashboardFilter(
            event_id=1, start_from=date(2099, 6, 1), start_to=date(2099, 6, 30),
            status="scheduled",
        )
        self.dashboard.get_overview.assert_called_with(expected)
        self.dashboard.get_chart_data.assert_called_with(expected)
        self.assertEqual(self._value(view.scope_metrics, "events"), "1")
        self.assertEqual(self._value(view.system_metrics, "attendees"), "135")
        view.clear_button.invoke()
        self.assertEqual(view.event_combo.get(), "Tất cả")
        self.assertEqual(view.status_combo.get(), "Tất cả")
        self.assertFalse(view.start_entry.get())
        self.assertFalse(view.end_entry.get())
        self._complete(*self.jobs.call_args_list[-2:])
        self.dashboard.get_chart_data.assert_called_with(DashboardFilter())

    def test_rejects_invalid_dates_and_status_before_loading(self) -> None:
        view = self._view()
        for start, end, text in (
            ("2099-02-30", "", "yyyy-mm-dd"),
            ("2099-06-30", "2099-06-01", "không được sau"),
            ("20990601", "", "yyyy-mm-dd"),
        ):
            with self.subTest(start=start, end=end):
                entries = ((view.start_entry, start), (view.end_entry, end))
                for widget, value in entries:
                    widget.delete(0, "end")
                    widget.insert(0, value)
                view.apply_button.invoke()
                self.assertIn(text, view.filter_error.cget("text"))
        view.start_entry.delete(0, "end")
        view.status_combo.set("Trạng thái lạ")
        view.apply_button.invoke()
        self.assertIn("Trạng thái", view.filter_error.cget("text"))
        view.status_combo.set("Tất cả")
        view.event_combo.set("Sự kiện vừa bị xóa")
        view.apply_button.invoke()
        self.assertIn("chọn sự kiện", view.filter_error.cget("text"))
        self.assertEqual(self.jobs.call_count, 3)

    def test_money_charts_keep_decimal_zero_and_negative(self) -> None:
        view = self._view()
        self._tab(view, view.finance_tab)
        amounts = view.finance_metrics.values
        self.assertEqual(amounts["budget"].cget("text"), "0.00 VNĐ")
        exact = "1,234,567,890,123.45 VNĐ"
        self.assertEqual(amounts["expenses"].cget("text"), exact)
        self.assertEqual(amounts["outstanding"].cget("text"), "500,000.25 VNĐ")
        difference = amounts["budget_difference"].cget("text")
        self.assertIn("-" + exact, difference)
        self.assertIn("Vượt ngân sách", difference)
        self.assertIn(exact, self._chart_labels(view.category_chart))
        self.assertIn("0.00 VNĐ", self._chart_labels(view.budget_chart))
        self.assertEqual(view.sponsor_table.tree.item("1", "values")[1:],
                         ("1,500,000.55 VNĐ", "1,000,000.30 VNĐ"))

    def test_empty_scope_shows_real_zero_and_no_rate(self) -> None:
        zero = Decimal("0.00")
        empty = EventCounts(0, 0, 0, 0)
        self.dashboard.get_overview.return_value = replace(
            self.overview, events=empty, upcoming=[],
            registrations=RegistrationStats(0, 0, 0, 0, 0, 0, 0),
            finance=FinancialTotals(zero, zero, zero, zero),
        )
        self.dashboard.get_chart_data.return_value = DashboardCharts(
            empty, [], [], [],
        )
        view = self._view()
        self.assertEqual(self._value(view.scope_metrics, "events"), "0")
        self.assertEqual(self._value(view.scope_metrics, "check_in_rate"), "—")
        self.assertEqual(self._value(view.finance_metrics, "budget"), "0.00 VNĐ")
        self.assertEqual(view.upcoming_table.tree.get_children(), ())
        self.assertIn("Không có sự kiện", view.upcoming_table.note.cget("text"))
        for chart in (view.status_chart, view.category_chart):
            self.assertEqual(self._chart_labels(chart), ["Không có dữ liệu."])

    def test_report_has_own_picker_and_ignores_stale_result(self) -> None:
        view = self._view()
        self._tab(view, view.report_tab)
        self.assertIn("Chọn sự kiện", view.report_note.cget("text"))
        for index in (0, 1):
            view.report_combo.current(index)
            view.report_combo.event_generate("<<ComboboxSelected>>")
        old, recent = self.jobs.call_args_list[-2:]
        self._complete(recent, old)
        self.assertEqual(view.report_name.cget("text"), self.cancelled.title)
        self.assertIn("Đã hủy", view.report_info.cget("text"))
        self.assertIn("19/06/2099", view.report_info.cget("text"))
        self.assertEqual(self._value(view.report_registrations, "total"), "10")
        self.assertEqual(self._value(view.report_registrations, "valid"), "9")
        self.assertEqual(self._value(view.report_finance, "budget"), "0.00 VNĐ")
        self.assertEqual(view.report_categories.tree.get_children(), ("3",))
        self.assertEqual(self._value(view.report_emails, "pending"), "3")
        view.report_refresh.invoke()
        self._complete(*self.jobs.call_args_list[-2:])
        self.dashboard.get_event_report.assert_called_with(2)

    def test_report_query_error_keeps_selection_and_can_retry(self) -> None:
        view = self._view()
        self._tab(view, view.report_tab)
        self.dashboard.get_event_report.side_effect = DatabaseOperationError(
            "schema.internal / secret",
        )
        view.report_combo.current(1)
        selected = view.report_combo.get()
        view.report_combo.event_generate("<<ComboboxSelected>>")
        self._complete(self.jobs.call_args)
        self.assertEqual(view.report_combo.get(), selected)
        self.assertIn("Không thể tải báo cáo", view.report_note.cget("text"))
        self.assertNotIn("secret", view.report_note.cget("text"))
        self.assertFalse(view.report_content.winfo_manager())
        self.dashboard.get_event_report.side_effect = self.event_report
        view.report_refresh.invoke()
        self._complete(*self.jobs.call_args_list[-2:])
        self.assertEqual(view.report_name.cget("text"), self.cancelled.title)

    def test_partial_error_and_retry_keep_same_scope(self) -> None:
        view = self._view()
        view.status_combo.set("Đã lên lịch")
        self.dashboard.get_chart_data.side_effect = DatabaseOperationError(
            "SQL secret",
        )
        view.apply_button.invoke()
        self._complete(*self.jobs.call_args_list[-2:])
        self.assertEqual(self._value(view.scope_metrics, "events"), "15")
        message, = self._chart_labels(view.month_chart)
        self.assertIn("Không thể tải biểu đồ", message)
        self.assertNotIn("secret", message)
        self.assertTrue(view.refresh_button.instate(["!disabled"]))
        self.dashboard.get_chart_data.side_effect = None
        self.dashboard.get_overview.side_effect = EventNotFoundError(
            "driver details",
        )
        view.refresh_button.invoke()
        self._complete(*self.jobs.call_args_list[-3:])
        self.assertEqual(self._value(view.scope_metrics, "events"), "—")
        self.assertIn(
            "Sự kiện không còn tồn tại", view.overview_note.cget("text"),
        )
        self.assertEqual(view.status_combo.get(), "Đã lên lịch")
        self.dashboard.get_overview.side_effect = None
        view.refresh_button.invoke()
        self._complete(*self.jobs.call_args_list[-3:])
        self.dashboard.get_overview.assert_called_with(
            DashboardFilter(status="scheduled"),
        )
        self.assertEqual(self._value(view.scope_metrics, "events"), "15")

    def test_late_responses_cannot_replace_current_widgets(self) -> None:
        view = self._view(load=False)
        self._complete(self.jobs.call_args_list[0])
        old_overview, old_charts = self.jobs.call_args_list[1:]
        view.apply_button.invoke()
        self.assertEqual(self.jobs.call_count, 3)
        view.status_combo.set("Đã hủy")
        view.apply_button.invoke()
        newest = EventCounts(0, 0, 0, 1)
        self.dashboard.get_overview.side_effect = lambda filters: replace(
            self.overview, events=newest,
        ) if filters.status == "cancelled" else self.overview
        self.dashboard.get_chart_data.side_effect = lambda filters: (
            DashboardCharts(newest, [], [], [])
            if filters.status == "cancelled" else self.charts
        )
        self._complete(
            *self.jobs.call_args_list[-2:], old_overview, old_charts,
        )
        self.assertIn("Đã hủy", view.overview_note.cget("text"))
        self.assertEqual(self._value(view.scope_metrics, "events"), "1")
        self.assertEqual(
            self._chart_labels(view.month_chart), ["Không có dữ liệu."],
        )
        self.assertTrue(view.refresh_button.instate(["!disabled"]))

    def test_chart_pages_keep_order_and_discard_previous_items(self) -> None:
        view = self._view()
        chart = view.month_chart
        many = replace(self.charts, events_by_month=[
            MonthlyEventCount(2098 + index // 12, index % 12 + 1, index)
            for index in range(14)
        ])
        self.dashboard.get_chart_data.return_value = many
        view.refresh_button.invoke()
        self._complete(*self.jobs.call_args_list[-3:])
        self.assertIn("01/2098", self._chart_labels(chart))
        self.assertNotIn("01/2099", self._chart_labels(chart))
        chart.next.invoke()
        chart.next.invoke()
        self.assertIn("01/2099", self._chart_labels(chart))
        self.assertNotIn("01/2098", self._chart_labels(chart))
        self.assertEqual(chart.page_label.cget("text"), "Trang 3/3")
        self.assertTrue(chart.next.instate(["disabled"]))

    def test_navigation_drops_worker_callback_for_destroyed_view(self) -> None:
        started = ThreadEvent()
        release = ThreadEvent()
        completed = ThreadEvent()
        self.addCleanup(release.set)

        def delayed(_filters):
            started.set()
            release.wait(3)
            completed.set()
            return self.overview

        self.dashboard.get_overview.side_effect = delayed
        self.jobs.side_effect = run_async
        window = MainWindow(self.root, dashboard_service=self.dashboard)
        self.addCleanup(window.destroy)
        view, = window._content_panel.winfo_children()
        self.assertTrue(started.wait(1))
        pending = set(self.root.tk.splitlist(self.root.tk.call("after", "info")))
        with patch.object(view, "_render_overview") as render:
            window._navigation_buttons["events"].invoke()
            self.assertFalse(view.winfo_exists())
            remaining = set(self.root.tk.splitlist(
                self.root.tk.call("after", "info"),
            ))
            self.assertTrue(pending - remaining)
            release.set()
            self.assertTrue(completed.wait(1))
            self.root.update()
            render.assert_not_called()
