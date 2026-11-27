"""Kiểm thử luồng Dashboard qua widget và worker Tkinter."""

from contextlib import closing
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from threading import Event as ThreadEvent
from tkinter import ttk
from unittest import SkipTest
from unittest.mock import Mock

from event_manager import app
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
)
from event_manager.dashboard_service import DashboardService
from event_manager.database import DatabaseOperationError
from event_manager.event import Event
from event_manager.event_service import EventService
from event_manager.ui.main_window import MainWindow
from event_manager.ui.views.dashboard_view import DashboardView
from event_manager.ui.views.venue_view import VenueView
from test_dashboard_mysql import DashboardFixture
from tk_support import TkGuiCase, enter_text


GUI_PREFIX = "dashboard-gui-1j3-"
ZERO = Decimal("0.00")
NO_MONEY = FinancialTotals(ZERO, ZERO, ZERO, ZERO)
NO_REGISTRATIONS = RegistrationStats(0, 0, 0, 0, 0, 0, 0)
NO_EMAILS = EmailStats(0, 0, 0, 0, 0, 0, 0)
NO_EVENTS = EventCounts(0, 0, 0, 0)
PRIVATE_ERROR = "private.example.com secret-value token-value SELECT"


def canvas_labels(chart) -> list[str]:
    canvas = chart.canvas
    return [
        canvas.itemcget(item, "text")
        for item in canvas.find_all() if canvas.type(item) == "text"
    ]


def values(panel) -> dict[str, str]:
    return {key: widget.cget("text") for key, widget in panel.values.items()}


class DashboardGuiCase(TkGuiCase):
    def open_dashboard(self, *, visible: bool = False) -> None:
        self.root.geometry("1180x720")
        if visible:
            self.root.deiconify()
        self.window = MainWindow(
            self.root, event_service=self.events,
            dashboard_service=self.service,
        )
        self.window.pack(fill="both", expand=True)
        self.get_dashboard()

    def get_dashboard(self) -> None:
        self.view, = self.window._content_panel.winfo_children()
        self.assertIsInstance(self.view, DashboardView)

    def wait_for_dashboard(self) -> None:
        self.wait_for(
            lambda: self.view.refresh_button.instate(["!disabled"])
            and self.view.report_note.cget("text")
            != "Đang tải danh sách sự kiện…",
            "Tổng quan, biểu đồ và danh sách sự kiện",
        )

    def wait_for_idle(self) -> None:
        self.wait_for(
            lambda: not self.root.tk.call("after", "info"),
            "callback Tkinter kết thúc",
        )

    def choose_tab(self, index: int) -> None:
        self.view.notebook.select(index)
        self.root.update()
        self.assertEqual(self.view.notebook.index("current"), index)

    def choose_event(self, combo: ttk.Combobox, event_id: int) -> None:
        match, = [
            index for index, label in enumerate(combo["values"])
            if label.endswith(f"[#{event_id}]")
        ]
        combo.current(match)
        combo.event_generate("<<ComboboxSelected>>")

    def set_filters(
        self, *, status: str = "Tất cả", event_id: int | None = None,
        start: date | None = None, end: date | None = None,
    ) -> None:
        view = self.view
        if event_id is None:
            view.event_combo.current(0)
        else:
            self.choose_event(view.event_combo, event_id)
        statuses = tuple(view.status_combo["values"])
        view.status_combo.current(statuses.index(status))
        enter_text(view.start_entry, start.isoformat() if start else "")
        enter_text(view.end_entry, end.isoformat() if end else "")
        view.apply_button.invoke()

    def open_report(self, event_id: int) -> None:
        self.choose_tab(2)
        self.choose_event(self.view.report_combo, event_id)
        self.wait_for(
            lambda: self.view.report_refresh.instate(["!disabled"]),
            "báo cáo sự kiện",
        )
        self.assertIn(f"#{event_id}", self.view.report_info.cget("text"))

    def assert_safe(self, text: str) -> None:
        for fragment in PRIVATE_ERROR.split():
            self.assertNotIn(fragment, text)


class DashboardWidgetTests(DashboardGuiCase):
    def setUp(self) -> None:
        super().setUp()
        self.service = Mock(spec=DashboardService)
        self.events = Mock(spec=EventService)
        start = datetime(2098, 7, 1, 9)
        self.first = Event(
            1, 1, "Phiên làm việc tháng Bảy", None, start,
            start + timedelta(hours=1), None, ZERO, "scheduled", start, start,
        )
        self.second = replace(
            self.first, event_id=2, title="Hội thảo đã hủy",
            status="cancelled",
        )
        self.events.list_events.return_value = [self.first, self.second]
        counts = EventCounts(0, 1, 0, 1)
        self.overview = DashboardOverview(
            SystemCounts(3, 2, 5, 2, 1), counts, NO_REGISTRATIONS,
            NO_MONEY, NO_EMAILS, [],
        )
        self.charts = DashboardCharts(
            counts, [MonthlyEventCount(2098, 7, 2)], [], [],
        )
        self.service.get_overview.return_value = self.overview
        self.service.get_chart_data.return_value = self.charts
        self.service.get_event_report.side_effect = self.make_report

    def make_report(self, event_id: int) -> EventReport:
        return EventReport(
            self.first if event_id == 1 else self.second,
            NO_REGISTRATIONS, NO_MONEY, NO_EMAILS, [],
        )

    def block_worker(self) -> tuple[ThreadEvent, ThreadEvent]:
        entered, release = ThreadEvent(), ThreadEvent()
        self.addCleanup(release.set)
        return entered, release

    def test_missing_configuration_keeps_sidebar_usable(self) -> None:
        self.patch_mock(app.tk, "Tk", return_value=self.root)
        self.patch_mock(self.root, "mainloop")
        msg = "Thiếu cấu hình MySQL."
        self.patch_mock(
            app, "load_database_config", side_effect=ConfigurationError(msg),
        )
        client = self.patch_mock(app, "DatabaseClient")
        self.assertEqual(app.main(), 0)
        login, = self.root.winfo_children()
        self.wait_for(lambda: not login.busy, "kiểm tra cấu hình launcher")
        self.assertIn("Cấu hình MySQL", login.message.cget("text"))
        self.assertFalse(hasattr(login, "_content_panel"))
        login.pack_forget()

        # Kiểm tra các view cũ trong ngữ cảnh Admin tạo riêng cho test.
        self.window = MainWindow(self.root, service_error=msg)
        self.window.pack(fill="both", expand=True)
        self.get_dashboard()
        self.assertIn("Chưa kết nối cơ sở dữ liệu.", [
            label.cget("text") for label in self.view.winfo_children()
        ])
        self.assertTrue(self.window._status_var.get().endswith(msg))
        self.window._navigation_buttons["venues"].invoke()
        self.assertIsInstance(
            self.window._content_panel.winfo_children()[0], VenueView,
        )
        self.window._navigation_buttons["overview"].invoke()
        self.get_dashboard()
        client.assert_not_called()

    def test_both_partial_failure_orders_and_report_recover(self) -> None:
        self.service.get_overview.side_effect = DatabaseOperationError(
            PRIVATE_ERROR,
        )
        self.open_dashboard()
        self.wait_for_dashboard()
        self.assertEqual(values(self.view.scope_metrics)["events"], "—")
        self.assertEqual(values(self.view.finance_metrics)["budget"], "—")
        note = self.view.overview_note.cget("text")
        self.assertIn("Không thể tải tổng quan", note)
        self.assert_safe(note)
        self.assertIn("07/2098", canvas_labels(self.view.month_chart))
        self.service.get_overview.side_effect = None
        scheduled = EventCounts(0, 1, 0, 0)
        self.service.get_overview.return_value = replace(
            self.overview, events=scheduled,
        )
        self.service.get_chart_data.side_effect = DatabaseOperationError(
            PRIVATE_ERROR,
        )
        self.set_filters(status="Đã lên lịch", start=date(2098, 7, 1))
        self.wait_for_dashboard()
        self.assertEqual(values(self.view.scope_metrics)["events"], "1")
        message, = canvas_labels(self.view.month_chart)
        self.assertIn("Không thể tải biểu đồ", message)
        self.assert_safe(message)
        self.service.get_chart_data.side_effect = None
        self.service.get_chart_data.return_value = DashboardCharts(
            scheduled, [MonthlyEventCount(2098, 7, 1)], [], [],
        )
        self.view.refresh_button.invoke()
        self.wait_for_dashboard()
        scope = DashboardFilter(
            status="scheduled", start_from=date(2098, 7, 1),
        )
        self.service.get_overview.assert_called_with(scope)
        self.service.get_chart_data.assert_called_with(scope)
        self.assertEqual(self.view.start_entry.get(), "2098-07-01")
        self.assertIn("07/2098", canvas_labels(self.view.month_chart))

        self.choose_tab(2)
        self.service.get_event_report.side_effect = DatabaseOperationError(
            PRIVATE_ERROR,
        )
        self.choose_event(self.view.report_combo, 2)
        self.wait_for(
            lambda: self.view.report_refresh.instate(["!disabled"]),
            "lỗi báo cáo",
        )
        message = self.view.report_note.cget("text")
        self.assertIn("Không thể tải báo cáo", message)
        self.assert_safe(message)
        self.assertFalse(self.view.report_content.winfo_manager())
        self.service.get_event_report.side_effect = self.make_report
        self.view.report_refresh.invoke()
        self.wait_for(
            lambda: self.view.report_content.winfo_manager(),
            "phục hồi báo cáo",
        )
        self.assertEqual(self.view.report_name.cget("text"), self.second.title)

    def test_report_catalog_retry_clears_error_in_overview(self) -> None:
        self.events.list_events.side_effect = DatabaseOperationError(
            PRIVATE_ERROR,
        )
        self.open_dashboard()
        self.wait_for_dashboard()
        self.assertIn("Không thể tải danh sách",
                      self.view.filter_error.cget("text"))
        self.choose_tab(2)
        self.events.list_events.side_effect = None
        self.view.report_refresh.invoke()
        self.wait_for(
            lambda: len(self.view.report_combo["values"]) == 2,
            "danh sách sự kiện phục hồi",
        )
        self.choose_tab(0)
        self.assertFalse(self.view.filter_error.winfo_manager())
        self.assertEqual(self.view.filter_error.cget("text"), "")

        self.events.list_events.side_effect = DatabaseOperationError(
            PRIVATE_ERROR,
        )
        self.service.get_overview.side_effect = DatabaseOperationError(
            PRIVATE_ERROR,
        )
        self.view.refresh_button.invoke()
        self.wait_for_idle()
        overview_error = self.view.overview_note.cget("text")
        self.assertIn("Không thể tải tổng quan", overview_error)
        self.assertIn("Không thể tải danh sách",
                      self.view.filter_error.cget("text"))
        entered, release = self.block_worker()

        def delayed_catalog():
            entered.set()
            if not release.wait(8):
                raise TimeoutError("Chưa cho phép worker trả danh sách.")
            return [self.first, self.second]

        self.events.list_events.side_effect = delayed_catalog
        self.choose_tab(2)
        self.view.report_refresh.invoke()
        self.wait_for(entered.is_set, "đang tải lại danh sách")
        self.choose_tab(0)
        enter_text(self.view.start_entry, "2098-02-30")
        self.view.apply_button.invoke()
        validation = self.view.filter_error.cget("text")
        self.assertIn("yyyy-mm-dd", validation)
        release.set()
        self.wait_for_idle()
        self.assertEqual(self.view.filter_error.cget("text"), validation)
        self.assertEqual(self.view.overview_note.cget("text"), overview_error)

    def test_new_scope_wins_with_real_workers_and_resize(self) -> None:
        self.open_dashboard(visible=True)
        self.wait_for_dashboard()
        overview_started, overview_release = self.block_worker()
        charts_started, charts_release = self.block_worker()

        def overview(filters):
            if filters.status == "scheduled":
                overview_started.set()
                self.assertTrue(overview_release.wait(8))
                return replace(self.overview, events=EventCounts(0, 4, 0, 0))
            return replace(self.overview, events=EventCounts(0, 0, 0, 1))

        def charts(filters):
            if filters.status == "scheduled":
                charts_started.set()
                self.assertTrue(charts_release.wait(8))
                return DashboardCharts(
                    EventCounts(0, 4, 0, 0),
                    [MonthlyEventCount(2098, 6, 4)], [], [],
                )
            return DashboardCharts(
                EventCounts(0, 0, 0, 1),
                [MonthlyEventCount(2098, 8, 1)], [], [],
            )

        self.service.get_overview.side_effect = overview
        self.service.get_chart_data.side_effect = charts
        self.set_filters(status="Đã lên lịch")
        self.wait_for(
            lambda: overview_started.is_set() and charts_started.is_set(),
            "hai worker đang tải bộ lọc cũ",
        )
        for _ in range(3):
            self.view.refresh_button.invoke()
            self.view.apply_button.invoke()
        old_scope = DashboardFilter(status="scheduled")
        self.service.get_overview.assert_called_with(old_scope)
        self.assertEqual(self.service.get_overview.call_count, 2)
        self.assertEqual(self.service.get_chart_data.call_count, 2)
        self.assertIn("Đang tải", self.view.overview_note.cget("text"))
        self.assertEqual(values(self.view.scope_metrics)["events"], "—")
        self.choose_tab(1)
        self.root.geometry("960x600")
        self.set_filters(status="Đã hủy")
        self.wait_for_dashboard()
        charts_release.set()
        overview_release.set()
        self.wait_for_idle()
        self.choose_tab(0)
        self.assertIn("Đã hủy", self.view.finance_note.cget("text"))
        self.assertEqual(values(self.view.scope_metrics)["events"], "1")
        self.assertEqual(
            canvas_labels(self.view.month_chart), ["08/2098", "1"],
        )
        latest = DashboardFilter(status="cancelled")
        self.service.get_overview.assert_called_with(latest)
        self.service.get_chart_data.assert_called_with(latest)

    def test_report_race_and_navigation_cancel_old_callbacks(self) -> None:
        self.open_dashboard()
        self.wait_for_dashboard()
        entered, release = self.block_worker()
        finished = ThreadEvent()

        def delayed(event_id):
            if event_id == 1:
                entered.set()
                self.assertTrue(release.wait(8))
                finished.set()
            return self.make_report(event_id)

        self.service.get_event_report.side_effect = delayed
        self.choose_tab(2)
        self.choose_event(self.view.report_combo, 1)
        self.wait_for(entered.is_set, "báo cáo cũ đang chờ")
        self.open_report(2)
        release.set()
        self.wait_for(finished.is_set, "worker cũ trả kết quả")
        self.wait_for_idle()
        self.assertEqual(self.view.report_name.cget("text"), self.second.title)

        entered.clear()
        release.clear()
        finished.clear()
        self.choose_event(self.view.report_combo, 1)
        self.wait_for(entered.is_set, "báo cáo đang tải trước khi rời")
        old_view = self.view
        self.window._navigation_buttons["venues"].invoke()
        self.assertFalse(old_view.winfo_exists())
        self.assertFalse(self.root.tk.call("after", "info"))
        self.window._navigation_buttons["overview"].invoke()
        self.get_dashboard()
        release.set()
        self.wait_for(finished.is_set, "worker bị bỏ callback đã hoàn tất")
        self.wait_for_dashboard()
        self.wait_for_idle()
        self.assertIsNot(old_view, self.view)
        self.assertEqual(self.view.notebook.index("current"), 0)
        self.assertEqual(values(self.view.scope_metrics)["events"], "2")

    def test_canvas_resize_paging_and_zero_money(self) -> None:
        self.open_dashboard(visible=True)
        self.wait_for_dashboard()
        long_name = (
            "Danh mục có tên rất dài để kiểm tra khi thay đổi kích thước"
        )
        long_title = "Tên sự kiện rất dài cho biểu đồ tài chính " * 3
        bar_chart = replace(
            self.charts,
            events_by_month=[
                MonthlyEventCount(2098 + month // 12, month % 12 + 1, 2)
                for month in range(13)
            ],
            expenses_by_category=[CategoryExpense(1, long_name, ZERO)],
            finance_by_event=[
                EventFinance(1, long_title, "scheduled", NO_MONEY),
            ],
        )
        old_items = self.view.month_chart.canvas.find_all()
        self.service.get_chart_data.return_value = bar_chart
        self.view.refresh_button.invoke()
        self.wait_for_dashboard()
        month_chart = self.view.month_chart
        self.assertTrue(
            set(old_items).isdisjoint(month_chart.canvas.find_all()),
        )
        month_chart.next.invoke()
        month_chart.next.invoke()
        self.assertEqual(canvas_labels(month_chart), ["01/2099", "2"])
        month_chart.previous.invoke()
        month_labels = canvas_labels(month_chart)
        self.assertLess(
            month_labels.index("07/2098"), month_labels.index("12/2098"),
        )
        self.choose_tab(1)
        self.root.geometry("960x600")
        self.root.update()
        for chart, full, count in (
            (self.view.category_chart, long_name, 1),
            (self.view.budget_chart, long_title, 2),
        ):
            self.assertEqual(canvas_labels(chart).count("0.00 VNĐ"), count)
            self.assertTrue(
                any("…" in label for label in canvas_labels(chart)),
            )
            chart.canvas.event_generate("<Button-1>", x=10, y=16)
            self.assertEqual(chart.detail.cget("text"), full)
            for item in chart.canvas.find_all():
                left, _, right, _ = chart.canvas.bbox(item)
                self.assertGreaterEqual(left, 0)
                self.assertLessEqual(right, chart.canvas.winfo_width() + 1)


class DashboardMySQLGuiTests(DashboardFixture, DashboardGuiCase):
    fixture_prefix = GUI_PREFIX

    @classmethod
    def setUpClass(cls) -> None:
        if cls.database is None:
            raise SkipTest("Dùng python run_all_tests.py.")
        super().setUpClass()

    def setUp(self) -> None:
        super().setUp()
        self.events = EventService(self.database)

    def apply_fixture_scope(self, **filters) -> None:
        self.set_filters(
            start=self.scope.start_from, end=self.scope.start_to, **filters,
        )
        self.wait_for_dashboard()

    def system_expected(self) -> dict[str, str]:
        expected = {}
        with self.database.connection() as connection:
            with closing(connection.cursor()) as cursor:
                for key, table, condition in (
                    ("venues", "venues", ""),
                    ("active_venues", "venues", " WHERE is_active = 1"),
                    ("attendees", "attendees", ""),
                    ("sponsors", "sponsors", ""),
                    ("active_sponsors", "sponsors", " WHERE is_active = 1"),
                ):
                    cursor.execute(f"SELECT COUNT(*) FROM {table}{condition}")
                    expected[key] = f"{cursor.fetchone()[0]:,}"
        return expected

    def test_filtered_overview_and_finance_agree_with_fixture(self) -> None:
        (main, completed, cancelled, draft), _, _ = self.seed_overview()
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "UPDATE email_logs SET sent_at = %s "
                    "WHERE event_id = %s AND status = %s",
                    (self.now - timedelta(days=2), main, "sent"),
                )
        system = self.system_expected()
        self.open_dashboard(visible=True)
        self.wait_for_dashboard()
        self.assertEqual(values(self.view.system_metrics), system)
        self.apply_fixture_scope()
        view = self.view
        self.assertEqual(values(view.system_metrics), system)
        self.assertEqual(values(view.scope_metrics), {
            "events": "4", "valid": "4", "checked_in": "1",
            "check_in_rate": "25.00%",
        })
        self.assertEqual(values(view.registration_metrics), {
            "total": "5", "unique_attendees": "3", "registered": "2",
            "attended": "1", "cancelled": "1", "absent": "1",
        })
        email_expected = {
            "total": "3", "unique_recipients": "2", "invitation": "2",
            "reminder": "1", "sent": "1", "failed": "1", "pending": "1",
        }
        self.assertEqual(values(view.email_metrics), email_expected)
        self.assertEqual(canvas_labels(view.status_chart), [
            "Bản nháp", "1", "Đã lên lịch", "1",
            "Đã hoàn thành", "1", "Đã hủy", "1",
        ])
        self.assertEqual(canvas_labels(view.month_chart), [
            f"06/{self.year}", "4",
        ])
        self.assertEqual(view.upcoming_table.tree.get_children(), (str(main),))
        self.assertEqual(view.upcoming_table.tree.item(str(main), "values"), (
            self.prefix + "scheduled", f"01/06/{self.year} 00:15",
            f"01/06/{self.year} 01:15", self.prefix + "Venue",
        ))
        self.choose_tab(1)
        self.assertEqual(view.finance_note.cget("text"),
                         view.overview_note.cget("text"))
        self.assertEqual(values(view.finance_metrics), {
            "budget": "33.00 VNĐ", "expenses": "4.60 VNĐ",
            "budget_difference": "28.40 VNĐ", "committed": "10.40 VNĐ",
            "received": "5.30 VNĐ", "outstanding": "5.10 VNĐ",
        })
        self.assertEqual(canvas_labels(view.category_chart)[1::2], [
            "4.30 VNĐ", "0.30 VNĐ",
        ])
        budgets = canvas_labels(view.budget_chart)
        self.assertEqual(budgets[1::3], [
            "0.00 VNĐ", "10.00 VNĐ", "20.00 VNĐ", "3.00 VNĐ",
        ])
        self.assertEqual(budgets[2::3], [
            "0.60 VNĐ", "0.00 VNĐ", "4.00 VNĐ", "0.00 VNĐ",
        ])
        self.assertEqual(view.sponsor_table.tree.item(str(main), "values"), (
            self.prefix + "scheduled", "7.30 VNĐ", "2.20 VNĐ",
        ))
        self.assertEqual(
            view.sponsor_table.tree.item(str(cancelled), "values")[1:],
            ("3.10 VNĐ", "3.10 VNĐ"),
        )
        for status in ("Bản nháp", "Đã lên lịch", "Đã hoàn thành", "Đã hủy"):
            with self.subTest(status=status):
                self.apply_fixture_scope(status=status)
                self.assertEqual(values(view.scope_metrics)["events"], "1")
                self.assertEqual(values(view.system_metrics), system)

        self.open_report(main)
        self.assertEqual(
            view.report_name.cget("text"), self.prefix + "scheduled",
        )
        self.assertEqual(values(view.report_finance), {
            "budget": "0.00 VNĐ", "expenses": "0.60 VNĐ",
            "budget_difference": "-0.60 VNĐ\nVượt ngân sách",
            "committed": "7.30 VNĐ", "received": "2.20 VNĐ",
            "outstanding": "5.10 VNĐ",
        })
        rates = "check_in_rate"
        self.assertEqual(values(view.report_registrations)[rates], "33.33%")
        self.assertEqual(values(view.report_emails), email_expected)
        table = view.report_categories.tree
        self.assertEqual(
            [table.item(key, "values")[1] for key in table.get_children()],
            ["0.30 VNĐ", "0.30 VNĐ"],
        )
        self.open_report(cancelled)
        self.assertIn("Đã hủy", view.report_info.cget("text"))
        self.assertEqual(values(view.report_finance)["expenses"], "4.00 VNĐ")
        self.assertEqual(values(view.report_finance)["received"], "3.10 VNĐ")
        self.assertEqual(values(view.report_emails)["total"], "0")
        self.open_report(completed)
        self.assertEqual(values(view.report_registrations)[rates], "0%")
        self.open_report(draft)
        self.assertEqual(values(view.report_registrations)[rates], "—")
        self.assertEqual(values(view.report_finance)["expenses"], "0.00 VNĐ")
        self.assertEqual(table.get_children(), ())
        self.assertIn(
            "Không có dữ liệu", view.report_categories.note.cget("text"),
        )

    def test_date_bounds_upcoming_limit_and_filter_validation(self) -> None:
        first = datetime(self.year, 6, 30)
        end = datetime(self.year, 7, 1, 23, 59, 59)
        self.now = first
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                venue = self.venue(cursor)
                before = self.event(
                    cursor, venue, "Before", first - timedelta(seconds=1),
                    "scheduled",
                )
                start = self.event(cursor, venue, "Start", first, "scheduled")
                middle = [
                    self.event(
                        cursor, venue, f"Future {index}",
                        first + timedelta(seconds=index + 1), "scheduled",
                    ) for index in reversed(range(11))
                ]
                self.event(
                    cursor, venue, "Cancelled", first + timedelta(seconds=1),
                    "cancelled",
                )
                last = self.event(cursor, venue, "Last", end, "scheduled")
                after = self.event(
                    cursor, venue, "After", end + timedelta(seconds=1),
                    "scheduled",
                )
        self.open_dashboard()
        self.wait_for_dashboard()
        view = self.view
        self.set_filters(start=first.date(), end=end.date())
        self.wait_for_dashboard()
        self.assertEqual(values(view.scope_metrics)["events"], "14")
        self.assertEqual(canvas_labels(view.month_chart), [
            f"06/{self.year}", "13", f"07/{self.year}", "1",
        ])
        self.assertEqual(view.upcoming_table.tree.get_children(),
                         tuple(map(str, reversed(middle[1:]))))

        filters = (
            (dict(event_id=before, start=first.date()), "0", ()),
            (dict(event_id=start, start=first.date()), "1", ()),
            (dict(event_id=after, end=end.date()), "0", ()),
            (dict(event_id=last, end=end.date()), "1", (str(last),)),
            (dict(event_id=last, status="Bản nháp",
                  start=first.date(), end=end.date()), "0", ()),
        )
        for kwargs, expected_events, upcoming in filters:
            with self.subTest(filters=kwargs):
                self.set_filters(**kwargs)
                self.wait_for_dashboard()
                self.assertEqual(values(view.scope_metrics)["events"],
                                 expected_events)
                self.assertEqual(
                    view.upcoming_table.tree.get_children(), upcoming,
                )
        self.assertEqual(values(view.scope_metrics)["check_in_rate"], "—")
        self.assertEqual(values(view.finance_metrics)["budget"], "0.00 VNĐ")
        self.assertEqual(
            canvas_labels(view.status_chart), ["Không có dữ liệu."],
        )
        self.assertIn("Không có sự kiện", view.upcoming_table.note.cget("text"))
        scope = view.overview_note.cget("text")
        for raw in ("2098-02-30", f"{self.year}-07-02"):
            enter_text(view.start_entry, raw)
            view.apply_button.invoke()
            self.assertTrue(view.filter_error.winfo_manager())
            self.assertEqual(view.overview_note.cget("text"), scope)
            self.assertTrue(view.refresh_button.instate(["!disabled"]))
        view.refresh_button.invoke()
        self.wait_for_dashboard()
        self.assertEqual(view.overview_note.cget("text"), scope)
        self.assertEqual(values(view.scope_metrics)["events"], "0")
        view.clear_button.invoke()
        self.wait_for_dashboard()
        self.assertEqual(view.event_combo.get(), "Tất cả")
        self.assertEqual(view.start_entry.get(), "")
        with self.database.connection() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute("SELECT COUNT(*) FROM events")
                total = cursor.fetchone()[0]
        self.assertEqual(values(view.scope_metrics)["events"], f"{total:,}")

    def test_refresh_reads_changes_and_keeps_large_decimal_exact(self) -> None:
        (main, *_), _, category = self.seed_overview()
        self.open_dashboard(visible=True)
        self.wait_for_dashboard()
        self.apply_fixture_scope()
        view = self.view
        self.assertEqual(values(view.finance_metrics)["expenses"], "4.60 VNĐ")
        self.assertEqual(values(view.scope_metrics)["check_in_rate"], "25.00%")
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                person, email = self.attendee(cursor, "Refresh")
                cursor.execute(
                    "INSERT INTO registrations "
                    "(event_id, attendee_id, status, check_in_at, notes) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (main, person, "attended", self.now, self.prefix),
                )
                cursor.execute(
                    "INSERT INTO expenses (event_id, category_id, "
                    "description, amount, expense_date) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (main, category, self.prefix, Decimal("1234567890123.45"),
                     date(self.year, 8, 1)),
                )
                cursor.execute(
                    "INSERT INTO email_logs "
                    "(event_id, attendee_id, recipient_email, subject, "
                    "email_type, status) VALUES (%s, %s, %s, %s, %s, %s)",
                    (main, person, email, self.prefix, "reminder", "pending"),
                )
        self.assertEqual(values(view.finance_metrics)["expenses"], "4.60 VNĐ")
        view.refresh_button.invoke()
        self.wait_for_dashboard()
        self.assertEqual(values(view.scope_metrics), {
            "events": "4", "valid": "5", "checked_in": "2",
            "check_in_rate": "40.00%",
        })
        self.assertEqual(values(view.email_metrics)["pending"], "2")
        self.assertEqual(values(view.email_metrics)["total"], "4")
        self.choose_tab(1)
        self.assertEqual(values(view.finance_metrics)["expenses"],
                         "1,234,567,890,128.05 VNĐ")
        self.assertEqual(values(view.finance_metrics)["budget"], "33.00 VNĐ")
        self.assertIn(
            "1,234,567,890,123.75 VNĐ", canvas_labels(view.category_chart),
        )
        self.assertIn(
            "1,234,567,890,124.05 VNĐ", canvas_labels(view.budget_chart),
        )
        self.open_report(main)
        money = values(view.report_finance)
        self.assertEqual(money["expenses"], "1,234,567,890,124.05 VNĐ")
        self.assertEqual(
            money["budget_difference"],
            "-1,234,567,890,124.05 VNĐ\nVượt ngân sách",
        )
        self.assertEqual(
            values(view.report_registrations)["check_in_rate"], "50.00%",
        )
        self.assertEqual(values(view.report_emails)["unique_recipients"], "3")
