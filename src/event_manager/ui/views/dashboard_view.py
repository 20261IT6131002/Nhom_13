"""Tổng quan, tài chính và báo cáo sự kiện chỉ đọc."""

from collections.abc import Callable
from datetime import date
from decimal import Decimal
import tkinter as tk
from tkinter import ttk

from event_manager.dashboard import (
    CategoryExpense,
    DashboardCharts,
    DashboardFilter,
    DashboardOverview,
    DashboardValidationError,
    EventReport,
    FinancialTotals,
    RegistrationStats,
)
from event_manager.dashboard_service import DashboardService
from event_manager.database import DatabaseError
from event_manager.event import Event, EventNotFoundError
from event_manager.event_service import EventService
from event_manager.ui.scroll_panel import ScrollPanel
from event_manager.ui.theme import (
    COLOR_APP_BG,
    COLOR_BORDER,
    COLOR_CARD_BG,
    COLOR_DANGER,
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    FONT_BODY_BOLD,
)
from event_manager.ui.views.dashboard_widgets import (
    BarChart,
    DashboardTable,
    Metrics,
    wrapped_label,
)
from event_manager.ui.views.event_dialog import (
    STATUS_DISPLAY,
    STATUS_FROM_DISPLAY,
)
from event_manager.ui.views.expense_dialog import format_currency
from event_manager.ui.worker import run_async


ALL = "Tất cả"
REPORT_PROMPT = "Chọn sự kiện để xem báo cáo."
LOADING = "Đang tải dữ liệu…"
STATUS_COLORS = (COLOR_TEXT_MUTED, COLOR_PRIMARY, COLOR_SUCCESS, COLOR_DANGER)
SYSTEM_FIELDS = {
    "venues": "Địa điểm",
    "active_venues": "Địa điểm hoạt động",
    "attendees": "Hồ sơ tham dự",
    "sponsors": "Nhà tài trợ",
    "active_sponsors": "Nhà tài trợ hoạt động",
}
SCOPE_FIELDS = {
    "events": "Sự kiện",
    "valid": "Đăng ký hợp lệ",
    "checked_in": "Lượt check-in",
    "check_in_rate": "Tỷ lệ check-in",
}
REGISTRATION_FIELDS = {
    "total": "Tổng lượt đăng ký",
    "unique_attendees": "Hồ sơ có lượt hợp lệ",
    "registered": "Đang đăng ký",
    "attended": "Đã tham dự",
    "cancelled": "Đã hủy đăng ký",
    "absent": "Vắng mặt",
}
REPORT_REGISTRATION_FIELDS = {
    **REGISTRATION_FIELDS,
    **{key: label for key, label in SCOPE_FIELDS.items() if key != "events"},
}
FINANCE_FIELDS = {
    "budget": "Ngân sách dự kiến",
    "expenses": "Tổng thực chi",
    "budget_difference": "Chênh lệch ngân sách",
    "committed": "Tài trợ cam kết",
    "received": "Tài trợ thực nhận",
    "outstanding": "Cam kết chưa nhận",
}
EMAIL_FIELDS = {
    "total": "Lượt ghi lịch sử",
    "unique_recipients": "Người nhận duy nhất",
    "invitation": "Thư mời",
    "reminder": "Nhắc lịch",
    "sent": "SMTP đã tiếp nhận",
    "failed": "Thất bại",
    "pending": "Chờ xử lý / Đối soát",
}
FINANCE_SCOPE = (
    "Mặc định gồm cả sự kiện đã hủy. Khoản tài trợ đã hủy được loại khỏi "
    "các tổng. Vẫn tính khoản lịch sử của danh mục và nhà tài trợ "
    "ngừng hoạt động."
)


def _rate(value: Decimal | None) -> str:
    if value is None:
        return "—"
    return "0%" if value == 0 else f"{value:.2f}%"


def _counts(model, fields: dict[str, str]) -> dict[str, str]:
    return {key: f"{getattr(model, key):,}" for key in fields}


def _registrations(model: RegistrationStats) -> dict[str, str]:
    values = _counts(model, REGISTRATION_FIELDS)
    values.update(
        valid=f"{model.valid:,}",
        checked_in=f"{model.checked_in:,}",
        check_in_rate=_rate(model.check_in_rate),
    )
    return values


def _finance(metrics: Metrics, model: FinancialTotals | None) -> None:
    metrics.set_values(
        {key: format_currency(getattr(model, key)) for key in FINANCE_FIELDS}
        if model is not None else None,
    )
    difference = metrics.values["budget_difference"]
    if model is not None and model.budget_difference < 0:
        difference.configure(
            style="Dashboard.Negative.TLabel",
            text=f"{format_currency(model.budget_difference)}\nVượt ngân sách",
        )
    else:
        difference.configure(style="Dashboard.Compact.TLabel")


def _date_filter(text: str) -> date | None:
    text = text.strip()
    if not text:
        return None
    try:
        value = date.fromisoformat(text)
    except ValueError:
        raise DashboardValidationError(
            "Nhập ngày hợp lệ theo định dạng yyyy-mm-dd.",
        ) from None
    if value.isoformat() != text or value.year < 1000:
        raise DashboardValidationError(
            "Nhập ngày hợp lệ theo định dạng yyyy-mm-dd, từ năm 1000.",
        )
    return value


def _load_error(error: Exception, section: str) -> str:
    if isinstance(error, EventNotFoundError):
        return "Sự kiện không còn tồn tại. Hãy chọn lại hoặc xóa bộ lọc."
    if isinstance(error, DashboardValidationError):
        return "Bộ lọc không hợp lệ. Hãy kiểm tra và áp dụng lại."
    if isinstance(error, DatabaseError):
        return f"Không thể tải {section} từ cơ sở dữ liệu. Hãy làm mới."
    return f"Không thể tải {section}. Hãy làm mới."


class DashboardView(ttk.Frame):
    def __init__(
        self, parent: tk.Misc, dashboard_service: DashboardService | None,
        event_service: EventService | None,
    ) -> None:
        super().__init__(parent, style="Content.TFrame")
        self._service = dashboard_service
        self._event_service = event_service
        self._events: dict[str, int] = {}
        self._catalog_loading = False
        self._catalog_error = ""
        self._filters = DashboardFilter()
        self._request = 0
        self._pending: set[str] = set()
        self._report_request = 0
        self._report_loading = False
        self._report_event_id: int | None = None
        if self._service is None:
            ttk.Label(
                self, text="Tổng quan & báo cáo", style="PageTitle.TLabel",
            ).pack(anchor="w", pady=(0, 7))
            ttk.Label(
                self, text="Chưa kết nối cơ sở dữ liệu.",
                style="PageSubtitle.TLabel",
            ).pack(anchor="w")
            return
        self._configure_styles()
        self._build()
        self._load_events()
        self._load_dashboard(self._filters)

    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        style.configure("Dashboard.TNotebook", background=COLOR_APP_BG)
        style.configure(
            "Dashboard.TNotebook.Tab", background=COLOR_BORDER,
            padding=(15, 6), font=FONT_BODY_BOLD,
        )
        style.map(
            "Dashboard.TNotebook.Tab",
            background=[("selected", COLOR_CARD_BG)],
            foreground=[("selected", COLOR_PRIMARY)],
        )
        for name, size, color in (
            ("Value", 17, COLOR_TEXT_PRIMARY),
            ("Compact", 12, COLOR_TEXT_PRIMARY),
            ("Negative", 12, COLOR_DANGER),
        ):
            style.configure(
                f"Dashboard.{name}.TLabel", background=COLOR_CARD_BG,
                foreground=color, font=("Segoe UI Semibold", size),
            )
        style.configure("Dashboard.Treeview", rowheight=24)
        style.configure("Dashboard.Treeview.Heading", padding=(6, 4))

    def _build(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        ttk.Label(
            self, text="Tổng quan & báo cáo", style="PageTitle.TLabel",
        ).grid(row=0, column=0, sticky="w", pady=(0, 7))
        self.filter_panel = ttk.Frame(
            self, style="Card.TFrame", padding=(8, 5),
        )
        self.filter_panel.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        self._build_filters()
        self.notebook = ttk.Notebook(self, style="Dashboard.TNotebook")
        self.notebook.grid(row=2, column=0, sticky="nsew")
        self.overview_tab = ScrollPanel(self.notebook)
        self.finance_tab = ScrollPanel(self.notebook)
        self.report_tab = ScrollPanel(self.notebook)
        self._panels = (self.overview_tab, self.finance_tab, self.report_tab)
        for panel, title in zip(
            self._panels, ("Tổng quan", "Tài chính", "Báo cáo sự kiện"),
        ):
            self.notebook.add(panel, text=title)
        self._build_overview(self.overview_tab.content)
        self._build_finance(self.finance_tab.content)
        self._build_report(self.report_tab.content)
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab)
        root = self.winfo_toplevel()
        wheel = root.bind("<MouseWheel>", self._scroll_tab, add="+")
        self.bind(
            "<Destroy>", lambda event: root.unbind("<MouseWheel>", wheel)
            if event.widget is self else None, add="+",
        )

    def _build_filters(self) -> None:
        panel = self.filter_panel
        panel.columnconfigure(0, weight=3)
        panel.columnconfigure(1, weight=1)
        self.event_combo = ttk.Combobox(
            panel, width=12, state="readonly", values=(ALL,),
        )
        self.event_combo.set(ALL)
        self.status_combo = ttk.Combobox(
            panel, width=12, state="readonly",
            values=(ALL, *STATUS_FROM_DISPLAY),
        )
        self.status_combo.set(ALL)
        self.start_entry = ttk.Entry(panel, width=13)
        self.end_entry = ttk.Entry(panel, width=13)
        for column, (label, control) in enumerate((
            ("Sự kiện", self.event_combo), ("Trạng thái", self.status_combo),
            ("Từ ngày", self.start_entry), ("Đến ngày", self.end_entry),
        )):
            ttk.Label(panel, text=label, style="FormLabel.TLabel").grid(
                row=0, column=column, sticky="w", padx=3,
            )
            control.grid(row=1, column=column, sticky="ew", padx=3)
        self.filter_note = wrapped_label(
            panel, style="CardCount.TLabel",
            text="Lọc ngày bắt đầu sự kiện · yyyy-mm-dd",
        )
        self.filter_note.grid(row=2, column=0, sticky="ew", padx=3)
        actions = ttk.Frame(panel, style="CardInner.TFrame")
        actions.grid(row=2, column=1, columnspan=3, sticky="e", pady=(4, 0))
        self.apply_button = self._button(actions, "Áp dụng", self._apply, True)
        self.clear_button = self._button(
            actions, "Xóa lọc", self._clear_filters,
        )
        self.refresh_button = self._button(actions, "Làm mới", self._refresh)
        self.filter_error = wrapped_label(
            panel, text="", style="FormError.TLabel",
        )
        self.filter_error.grid(
            row=3, column=0, columnspan=4, sticky="ew", padx=3,
        )
        self.filter_error.grid_remove()

    def _button(
        self, parent: tk.Misc, text: str, action: Callable[[], None],
        primary: bool = False,
    ) -> ttk.Button:
        button = ttk.Button(
            parent, width=0, text=text, command=action,
            style="Primary.TButton" if primary else "Outline.TButton",
        )
        button.pack(side="left", padx=(4, 0))
        return button

    def _title(self, parent: tk.Misc, title: str) -> ttk.Label:
        label = wrapped_label(parent, text=title, style="PageSubtitle.TLabel")
        label.pack(fill="x", pady=(5, 1))
        return label

    def _metrics(
        self, parent: tk.Misc, fields: dict[str, str], columns: int,
        *, compact: bool = False,
    ) -> Metrics:
        panel = Metrics(parent, fields, columns=columns, compact=compact)
        panel.pack(fill="x", pady=(0, 3))
        return panel

    def _build_overview(self, body: ttk.Frame) -> None:
        self.overview_note = self._title(body, "")
        self._title(body, "Toàn hệ thống · ngoài phạm vi bộ lọc sự kiện")
        self.system_metrics = self._metrics(body, SYSTEM_FIELDS, 5)
        self._title(body, "Sự kiện, đăng ký và check-in · theo bộ lọc")
        self.scope_metrics = self._metrics(body, SCOPE_FIELDS, 4)
        chart_row = ttk.Frame(body, style="Content.TFrame")
        chart_row.pack(fill="x", pady=(5, 5))
        for column in range(2):
            chart_row.columnconfigure(column, weight=1, uniform="chart")
        self.status_chart = BarChart(
            chart_row, "Sự kiện theo trạng thái", "Số sự kiện",
        )
        self.month_chart = BarChart(
            chart_row, "Sự kiện theo tháng", "Tháng bắt đầu · Số sự kiện",
        )
        self.status_chart.grid(row=0, column=0, sticky="new", padx=(0, 3))
        self.month_chart.grid(row=0, column=1, sticky="new", padx=(3, 0))
        self._title(body, "Đăng ký theo trạng thái")
        self.registration_metrics = self._metrics(
            body, REGISTRATION_FIELDS, 3, compact=True,
        )
        self._title(body, "Sự kiện sắp diễn ra")
        self.upcoming_table = DashboardTable(body, (
            ("Sự kiện", 240), ("Bắt đầu", 115), ("Kết thúc", 115),
            ("Địa điểm", 120),
        ))
        self.upcoming_table.pack(fill="x")
        self._title(body, "Lịch sử email · theo bộ lọc")
        self.email_metrics = self._metrics(body, EMAIL_FIELDS, 4, compact=True)

    def _build_finance(self, body: ttk.Frame) -> None:
        self.finance_note = self._title(body, "")
        self.finance_metrics = self._metrics(
            body, FINANCE_FIELDS, 3, compact=True,
        )
        self._title(body, FINANCE_SCOPE)
        self.category_chart = BarChart(
            body, "Thực chi theo danh mục", "Đơn vị VNĐ", money=True,
        )
        self.budget_chart = BarChart(
            body, "Ngân sách và thực chi theo sự kiện", "Đơn vị VNĐ",
            colors=(COLOR_PRIMARY, COLOR_DANGER),
            legends=("Ngân sách dự kiến", "Thực chi"), money=True,
        )
        for chart in (self.category_chart, self.budget_chart):
            chart.pack(fill="x", pady=(6, 3))
        self._title(body, "Tài trợ theo sự kiện")
        self.sponsor_table = DashboardTable(body, (
            ("Sự kiện", 240), ("Cam kết (VNĐ)", 140),
            ("Thực nhận (VNĐ)", 140),
        ))
        self.sponsor_table.pack(fill="x")

    def _build_report(self, body: ttk.Frame) -> None:
        controls = ttk.Frame(body, style="Card.TFrame", padding=6)
        controls.pack(fill="x")
        controls.columnconfigure(0, weight=1)
        ttk.Label(controls, text="Sự kiện", style="FormLabel.TLabel").grid(
            row=0, column=0, sticky="w",
        )
        self.report_combo = ttk.Combobox(controls, state="readonly", width=12)
        self.report_combo.grid(row=1, column=0, sticky="ew")
        self.report_combo.bind("<<ComboboxSelected>>", self._choose_report)
        actions = ttk.Frame(controls, style="CardInner.TFrame")
        actions.grid(row=1, column=1)
        self.report_refresh = self._button(
            actions, "Làm mới", self._refresh_report,
        )
        self.report_note = self._title(body, REPORT_PROMPT)
        self.report_content = ttk.Frame(body, style="Content.TFrame")
        content = self.report_content
        event_card = ttk.Frame(content, style="Card.TFrame", padding=8)
        event_card.pack(fill="x")
        self.report_name = wrapped_label(
            event_card, style="Dashboard.Value.TLabel",
        )
        self.report_name.pack(fill="x")
        self.report_info = wrapped_label(event_card, style="CardCount.TLabel")
        self.report_info.pack(fill="x")
        self._title(content, "Đăng ký và check-in")
        self.report_registrations = self._metrics(
            content, REPORT_REGISTRATION_FIELDS, 3, compact=True,
        )
        self._title(content, "Tài chính")
        self.report_finance = self._metrics(
            content, FINANCE_FIELDS, 3, compact=True,
        )
        self._title(content, "Chi phí theo danh mục")
        self.report_categories = DashboardTable(content, (
            ("Danh mục", 260), ("Thực chi (VNĐ)", 150),
        ))
        self.report_categories.pack(fill="x")
        self._title(content, "Lịch sử email")
        self.report_emails = self._metrics(
            content, EMAIL_FIELDS, 4, compact=True,
        )

    def _on_tab(self, _event: tk.Event) -> None:
        if self.notebook.select() == str(self.report_tab):
            self.filter_panel.grid_remove()
        else:
            self.filter_panel.grid()

    def _scroll_tab(self, event: tk.Event) -> str | None:
        panel = self._panels[self.notebook.index("current")]
        widget = event.widget
        while widget is not None and widget is not panel:
            if isinstance(widget, (ttk.Treeview, ttk.Scrollbar)):
                return None
            widget = getattr(widget, "master", None)
        if widget is panel and event.delta:
            if panel.canvas.yview() != (0.0, 1.0):
                direction = -1 if event.delta > 0 else 1
                panel.canvas.yview_scroll(direction, "units")
            return "break"
        return None

    def _load_events(self) -> None:
        service = self._event_service
        if service is None or self._catalog_loading:
            return
        self._catalog_loading = True
        previous_error = self._catalog_error
        self._catalog_error = ""
        if self._report_event_id is None:
            self.report_note.configure(text="Đang tải danh sách sự kiện…")

        def loaded(events: list[Event]) -> None:
            self._catalog_loading = False
            if (
                previous_error
                and self.filter_error.cget("text") == previous_error
            ):
                self._set_filter_error()
            event_id = self._events.get(self.event_combo.get())
            label_by_id = {
                event.event_id: f"{event.title} [#{event.event_id}]"
                for event in events
            }
            self._events = {
                label: key for key, label in label_by_id.items()
            }
            self.event_combo.configure(values=(ALL, *self._events))
            self.report_combo.configure(values=tuple(self._events))
            if event_id in label_by_id:
                self.event_combo.set(label_by_id[event_id])
            if self._report_event_id in label_by_id:
                self.report_combo.set(label_by_id[self._report_event_id])
            if self._report_event_id is None:
                self.report_note.configure(
                    text=REPORT_PROMPT if events else "Chưa có sự kiện.",
                )

        def failed(error: Exception) -> None:
            self._catalog_loading = False
            self._catalog_error = _load_error(error, "danh sách sự kiện")
            if self._report_event_id is None:
                self.report_note.configure(text=self._catalog_error)
            self._set_filter_error(self._catalog_error)

        run_async(self, service.list_events, loaded, failed)

    def _set_filter_error(self, text: str = "") -> None:
        self.filter_error.configure(text=text)
        if text:
            self.filter_error.grid()
        else:
            self.filter_error.grid_remove()

    def _apply(self) -> None:
        try:
            start, end = (_date_filter(entry.get()) for entry in (
                self.start_entry, self.end_entry,
            ))
            if start is not None and end is not None and start > end:
                raise DashboardValidationError(
                    "Từ ngày không được sau Đến ngày.",
                )
            event_label = self.event_combo.get()
            status_label = self.status_combo.get()
            if event_label != ALL and event_label not in self._events:
                raise DashboardValidationError(
                    "Hãy chọn sự kiện trong danh sách.",
                )
            if status_label != ALL and status_label not in STATUS_FROM_DISPLAY:
                raise DashboardValidationError(
                    "Trạng thái sự kiện không hợp lệ.",
                )
        except DashboardValidationError as error:
            self._set_filter_error(str(error))
            return
        self._set_filter_error(self._catalog_error)
        self._load_dashboard(DashboardFilter(
            event_id=self._events.get(event_label), start_from=start,
            start_to=end, status=STATUS_FROM_DISPLAY.get(status_label),
        ))

    def _clear_filters(self) -> None:
        self.event_combo.set(ALL)
        self.status_combo.set(ALL)
        self.start_entry.delete(0, "end")
        self.end_entry.delete(0, "end")
        self._set_filter_error(self._catalog_error)
        self._load_dashboard(DashboardFilter())

    def _refresh(self) -> None:
        self._set_filter_error()
        self._load_events()
        self._load_dashboard(self._filters)

    def _scope_text(self, filters: DashboardFilter) -> str:
        parts = []
        if filters.event_id is not None:
            parts.append(f"Sự kiện #{filters.event_id}")
        if filters.status is not None:
            parts.append(STATUS_DISPLAY[filters.status])
        if filters.start_from is not None:
            parts.append(f"Từ {filters.start_from:%d/%m/%Y}")
        if filters.start_to is not None:
            parts.append(f"Đến {filters.start_to:%d/%m/%Y}")
        scope = " · ".join(parts) if parts else "Toàn bộ sự kiện"
        return f"Phạm vi · {scope}"

    def _load_dashboard(self, filters: DashboardFilter) -> None:
        service = self._service
        if service is None or (self._pending and filters == self._filters):
            return
        if filters != self._filters:
            self.overview_tab.canvas.yview_moveto(0)
            self.finance_tab.canvas.yview_moveto(0)
        self._filters = filters
        self._request += 1
        request = self._request
        self._pending = {"overview", "charts"}
        self.refresh_button.state(["disabled"])
        text = self._scope_text(filters)
        self._clear_overview(f"{text} · {LOADING}")
        self._clear_charts(LOADING)

        def finish(part: str) -> bool:
            if request != self._request:
                return False
            self._pending.discard(part)
            if not self._pending:
                self.refresh_button.state(["!disabled"])
            return True

        def overview_loaded(data: DashboardOverview) -> None:
            if finish("overview"):
                self._render_overview(data, text)

        def overview_failed(error: Exception) -> None:
            if finish("overview"):
                message = _load_error(error, "tổng quan")
                self._clear_overview(f"{text} · {message}")

        def charts_loaded(data: DashboardCharts) -> None:
            if finish("charts"):
                self._render_charts(data)

        def charts_failed(error: Exception) -> None:
            if finish("charts"):
                self._clear_charts(_load_error(error, "biểu đồ"))

        run_async(self, lambda: service.get_overview(filters),
                  overview_loaded, overview_failed)
        run_async(self, lambda: service.get_chart_data(filters),
                  charts_loaded, charts_failed)

    def _clear_overview(self, note: str) -> None:
        for panel in (
            self.system_metrics, self.scope_metrics, self.registration_metrics,
            self.email_metrics,
        ):
            panel.set_values()
        _finance(self.finance_metrics, None)
        self.overview_note.configure(text=note)
        self.finance_note.configure(text=note)
        self.upcoming_table.set_rows(note="")

    def _clear_charts(self, note: str) -> None:
        for chart in (
            self.status_chart, self.month_chart, self.category_chart,
            self.budget_chart,
        ):
            chart.set_data([], message=note)
        self.sponsor_table.set_rows(note=note)

    def _render_overview(self, data: DashboardOverview, scope: str) -> None:
        self.overview_note.configure(text=scope)
        self.finance_note.configure(text=scope)
        self.system_metrics.set_values(_counts(data.system, SYSTEM_FIELDS))
        registration = _registrations(data.registrations)
        self.scope_metrics.set_values(
            dict(registration, events=f"{data.events.total:,}"),
        )
        self.registration_metrics.set_values(registration)
        self.email_metrics.set_values(_counts(data.emails, EMAIL_FIELDS))
        self.upcoming_table.set_rows([
            (str(event.event_id), (
                event.title, f"{event.start_at:%d/%m/%Y %H:%M}",
                f"{event.end_at:%d/%m/%Y %H:%M}", event.venue_name,
            )) for event in data.upcoming
        ], note="Không có sự kiện sắp diễn ra.")
        _finance(self.finance_metrics, data.finance)

    def _render_charts(self, data: DashboardCharts) -> None:
        statuses = data.events_by_status
        self.status_chart.set_data([
            (label, (getattr(statuses, status),))
            for status, label in STATUS_DISPLAY.items()
        ] if statuses.total else [], row_colors=STATUS_COLORS)
        self.month_chart.set_data([
            (f"{row.month:02d}/{row.year}", (row.total,))
            for row in data.events_by_month
        ])
        self.category_chart.set_data([
            (row.name, (row.amount,)) for row in data.expenses_by_category
        ])
        self.budget_chart.set_data([
            (row.title, (row.finance.budget, row.finance.expenses))
            for row in data.finance_by_event
        ])
        self.sponsor_table.set_rows([
            (str(row.event_id), (
                row.title, format_currency(row.finance.committed),
                format_currency(row.finance.received),
            )) for row in data.finance_by_event
        ])

    def _choose_report(self, _event: tk.Event | None = None) -> None:
        event_id = self._events.get(self.report_combo.get())
        if event_id is not None:
            self._load_report(event_id)

    def _refresh_report(self) -> None:
        self._load_events()
        if self._report_event_id is not None:
            self._load_report(self._report_event_id)

    def _load_report(self, event_id: int) -> None:
        service = self._service
        if service is None or (
            self._report_loading and event_id == self._report_event_id
        ):
            return
        self._report_request += 1
        request = self._report_request
        self._report_event_id = event_id
        self._report_loading = True
        self.report_refresh.state(["disabled"])
        self.report_content.pack_forget()
        self.report_note.configure(text=LOADING)
        self.report_note.pack(fill="x", pady=(5, 1))

        def loaded(report: EventReport) -> None:
            if request != self._report_request:
                return
            self._report_loading = False
            self.report_refresh.state(["!disabled"])
            self._render_report(report)

        def failed(error: Exception) -> None:
            if request != self._report_request:
                return
            self._report_loading = False
            self.report_refresh.state(["!disabled"])
            self.report_note.configure(
                text=_load_error(error, "báo cáo sự kiện"),
            )

        run_async(
            self, lambda: service.get_event_report(event_id), loaded, failed,
        )

    def _render_report(self, report: EventReport) -> None:
        event = report.event
        self.report_note.configure(text="")
        self.report_note.pack_forget()
        self.report_name.configure(text=event.title)
        self.report_info.configure(
            text=f"{STATUS_DISPLAY[event.status]} · #{event.event_id}\n"
            f"Bắt đầu {event.start_at:%d/%m/%Y %H:%M}  ·  "
            f"Kết thúc {event.end_at:%d/%m/%Y %H:%M}",
        )
        values = _registrations(report.registrations)
        self.report_registrations.set_values(values)
        _finance(self.report_finance, report.finance)
        categories: list[CategoryExpense] = report.expenses_by_category
        self.report_categories.set_rows([
            (str(row.category_id), (row.name, format_currency(row.amount)))
            for row in categories
        ])
        self.report_emails.set_values(_counts(report.emails, EMAIL_FIELDS))
        self.report_content.pack(fill="x")
