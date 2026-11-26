"""Truy vấn tổng hợp chỉ đọc trên snapshot do service cung cấp."""

from contextlib import closing
from datetime import datetime, time
from typing import Any

from event_manager.dashboard import (
    CategoryExpense,
    DashboardFilter,
    EmailStats,
    EventCounts,
    EventFinance,
    FinancialTotals,
    MonthlyEventCount,
    RegistrationStats,
    SystemCounts,
    UpcomingEvent,
)
from event_manager.database import DatabaseOperationError


class DashboardRepository:
    def __init__(self, connection: Any, filters: DashboardFilter) -> None:
        self._connection = connection
        conditions = []
        parameters: list[object] = []
        if filters.event_id is not None:
            conditions.append("event_id = %s")
            parameters.append(filters.event_id)
        if filters.start_from is not None:
            conditions.append("start_at >= %s")
            parameters.append(datetime.combine(filters.start_from, time.min))
        if filters.start_to is not None:
            conditions.append("start_at <= %s")
            end_of_day = datetime.combine(filters.start_to, time(23, 59, 59))
            parameters.append(end_of_day)
        if filters.status is not None:
            conditions.append("status = %s")
            parameters.append(filters.status)
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        self._scope = (
            "WITH selected_events AS ("
            "SELECT event_id, venue_id, title, start_at, end_at, budget, status "
            f"FROM events{where}) "
        )
        self._parameters = tuple(parameters)

    def _one(
        self, query: str, parameters: tuple[object, ...] = (),
    ) -> dict[str, Any]:
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, parameters)
            row = cursor.fetchone()
            if row is None:
                raise DatabaseOperationError(
                    "MySQL không trả về dòng tổng hợp."
                )
            return row

    def _scoped_rows(
        self, query: str, parameters: tuple[object, ...] = (),
    ) -> list[dict[str, Any]]:
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(self._scope + query, self._parameters + parameters)
            return cursor.fetchall()

    def system_counts(self) -> SystemCounts:
        return SystemCounts(**self._one("""
            SELECT (SELECT COUNT(*) FROM venues) AS venues,
                   (SELECT COUNT(*) FROM venues WHERE is_active = 1)
                       AS active_venues,
                   (SELECT COUNT(*) FROM attendees) AS attendees,
                   (SELECT COUNT(*) FROM sponsors) AS sponsors,
                   (SELECT COUNT(*) FROM sponsors WHERE is_active = 1)
                       AS active_sponsors
        """))

    def event_counts(self) -> EventCounts:
        return EventCounts(**self._one(self._scope + """
            SELECT COUNT(CASE WHEN status = 'draft' THEN 1 END) AS draft,
                   COUNT(CASE WHEN status = 'scheduled' THEN 1 END)
                       AS scheduled,
                   COUNT(CASE WHEN status = 'completed' THEN 1 END)
                       AS completed,
                   COUNT(CASE WHEN status = 'cancelled' THEN 1 END)
                       AS cancelled
            FROM selected_events
        """, self._parameters))

    def registration_stats(self) -> RegistrationStats:
        return RegistrationStats(**self._one(self._scope + """
            SELECT COUNT(*) AS total,
                   COUNT(CASE WHEN r.status = 'registered' THEN 1 END)
                       AS registered,
                   COUNT(CASE WHEN r.status = 'attended' THEN 1 END)
                       AS attended,
                   COUNT(CASE WHEN r.status = 'cancelled' THEN 1 END)
                       AS cancelled,
                   COUNT(CASE WHEN r.status = 'absent' THEN 1 END) AS absent,
                   COUNT(CASE WHEN r.status = 'attended'
                               AND r.check_in_at IS NOT NULL THEN 1 END)
                       AS checked_in,
                   COUNT(DISTINCT CASE WHEN r.status <> 'cancelled'
                                       THEN r.attendee_id END)
                       AS unique_attendees
            FROM registrations r
            JOIN selected_events e ON e.event_id = r.event_id
        """, self._parameters))

    def email_stats(self) -> EmailStats:
        return EmailStats(**self._one(self._scope + """
            SELECT COUNT(*) AS total, COUNT(DISTINCT l.attendee_id)
                       AS unique_recipients,
                   COUNT(CASE WHEN l.email_type = 'invitation' THEN 1 END)
                       AS invitation,
                   COUNT(CASE WHEN l.email_type = 'reminder' THEN 1 END)
                       AS reminder,
                   COUNT(CASE WHEN l.status = 'sent' THEN 1 END) AS sent,
                   COUNT(CASE WHEN l.status = 'failed' THEN 1 END) AS failed,
                   COUNT(CASE WHEN l.status = 'pending' THEN 1 END) AS pending
            FROM email_logs l
            JOIN selected_events e ON e.event_id = l.event_id
        """, self._parameters))

    def upcoming(self, now: datetime, limit: int) -> list[UpcomingEvent]:
        rows = self._scoped_rows("""
            SELECT e.event_id, e.title, e.start_at, e.end_at,
                   v.name AS venue_name
            FROM selected_events e
            JOIN venues v ON v.venue_id = e.venue_id
            WHERE e.status = 'scheduled' AND e.start_at > %s
            ORDER BY e.start_at, e.event_id
            LIMIT %s
        """, (now, limit))
        return [UpcomingEvent(**row) for row in rows]

    def events_by_month(self) -> list[MonthlyEventCount]:
        rows = self._scoped_rows("""
            SELECT YEAR(start_at) AS year, MONTH(start_at) AS month,
                   COUNT(*) AS total
            FROM selected_events
            GROUP BY YEAR(start_at), MONTH(start_at)
            ORDER BY year, month
        """)
        return [MonthlyEventCount(**row) for row in rows]

    def financial_totals(self) -> FinancialTotals:
        return FinancialTotals(**self._one(self._scope + """
            SELECT (SELECT COALESCE(SUM(budget), 0.00) FROM selected_events)
                       AS budget,
                   (SELECT COALESCE(SUM(x.amount), 0.00)
                    FROM expenses x
                    JOIN selected_events e ON e.event_id = x.event_id)
                       AS expenses,
                   COALESCE(SUM(CASE WHEN s.status IN ('pledged', 'received')
                                     THEN s.amount END), 0.00) AS committed,
                   COALESCE(SUM(CASE WHEN s.status = 'received'
                                     THEN s.amount END), 0.00) AS received
            FROM sponsorships s
            JOIN selected_events e ON e.event_id = s.event_id
        """, self._parameters))

    def expenses_by_category(self) -> list[CategoryExpense]:
        rows = self._scoped_rows("""
            SELECT c.category_id, c.name, SUM(x.amount) AS amount
            FROM expenses x
            JOIN selected_events e ON e.event_id = x.event_id
            JOIN expense_categories c ON c.category_id = x.category_id
            GROUP BY c.category_id, c.name
            ORDER BY c.name, c.category_id
        """)
        return [CategoryExpense(**row) for row in rows]

    def finance_by_event(self) -> list[EventFinance]:
        rows = self._scoped_rows("""
            , expense_totals AS (
                SELECT x.event_id, SUM(x.amount) AS expenses
                FROM expenses x
                JOIN selected_events e ON e.event_id = x.event_id
                GROUP BY x.event_id
            ), sponsor_totals AS (
                SELECT s.event_id,
                       SUM(CASE WHEN s.status IN ('pledged', 'received')
                                THEN s.amount END) AS committed,
                       SUM(CASE WHEN s.status = 'received' THEN s.amount END)
                           AS received
                FROM sponsorships s
                JOIN selected_events e ON e.event_id = s.event_id
                GROUP BY s.event_id
            )
            SELECT e.event_id, e.title, e.status, e.budget,
                   COALESCE(x.expenses, 0.00) AS expenses,
                   COALESCE(s.committed, 0.00) AS committed,
                   COALESCE(s.received, 0.00) AS received
            FROM selected_events e
            LEFT JOIN expense_totals x ON x.event_id = e.event_id
            LEFT JOIN sponsor_totals s ON s.event_id = e.event_id
            ORDER BY e.start_at, e.event_id
        """)
        return [
            EventFinance(
                row["event_id"], row["title"], row["status"],
                FinancialTotals(
                    row["budget"], row["expenses"], row["committed"],
                    row["received"],
                ),
            )
            for row in rows
        ]
