"""Kiểm thử Dashboard bằng connector giả."""

from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock

from event_manager.config import DatabaseConfig
from event_manager.dashboard import (
    DashboardFilter,
    DashboardOverview,
    DashboardValidationError,
    EmailStats,
    EventCounts,
    FinancialTotals,
    RegistrationStats,
    SystemCounts,
)
from event_manager.dashboard_service import DashboardService
from event_manager.database import (
    DatabaseClient,
    DatabaseOperationError,
    DatabaseUnavailableError,
)
from event_manager.event import EventNotFoundError


NOW = datetime(2098, 7, 1, 8)
ZERO = Decimal("0.00")


class FakeConnectorError(Exception):
    def __init__(self, errno: int) -> None:
        super().__init__("Chi tiết nội bộ connector")
        self.errno = errno


class DashboardServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = MagicMock()
        self.cursor = self.connection.cursor.return_value
        self.connector = SimpleNamespace(
            Error=FakeConnectorError,
            connect=MagicMock(return_value=self.connection),
        )
        config = DatabaseConfig(
            "localhost", 3306, "event_test", "test-value-only",
            "event_management_test",
        )
        database = DatabaseClient(config, self.connector)
        self.service = DashboardService(database, clock=lambda: NOW)

    def test_invalid_filters_fail_before_connecting(self) -> None:
        for filters in (
            {},
            DashboardFilter(event_id=True),
            DashboardFilter(event_id=0),
            DashboardFilter(event_id=2 ** 32),
            DashboardFilter(status="unknown"),
            DashboardFilter(start_from=NOW),
            DashboardFilter(start_to=date(999, 1, 1)),
            DashboardFilter(start_to="2098-07-01"),
            DashboardFilter(
                start_from=date(2098, 7, 2), start_to=date(2098, 7, 1),
            ),
        ):
            with self.subTest(filters=filters):
                with self.assertRaises(DashboardValidationError):
                    self.service.get_overview(filters)
                with self.assertRaises(DashboardValidationError):
                    self.service.get_chart_data(filters)
        with self.assertRaises(DashboardValidationError):
            self.service.get_event_report(None)
        self.connector.connect.assert_not_called()

    def test_invalid_upcoming_limit_fails_before_connecting(self) -> None:
        for limit in (False, 0, 101, "4"):
            with self.subTest(limit=limit):
                with self.assertRaises(DashboardValidationError):
                    self.service.get_overview(upcoming_limit=limit)
        self.connector.connect.assert_not_called()

    def test_event_must_exist_independently_of_other_filters(self) -> None:
        self.cursor.fetchone.return_value = None
        filters = DashboardFilter(event_id=19, status="draft")
        for run in (
            lambda: self.service.get_overview(filters),
            lambda: self.service.get_chart_data(filters),
            lambda: self.service.get_event_report(19),
        ):
            with self.assertRaises(EventNotFoundError):
                run()
            query, parameters = self.cursor.execute.call_args.args
            self.assertIn("WHERE event_id = %s", query)
            self.assertEqual(parameters, (19,))
        self.assertEqual(self.cursor.close.call_count, 3)
        self.assertEqual(self.connection.close.call_count, 3)

    def test_empty_overview_uses_one_read_only_snapshot(self) -> None:
        expected = DashboardOverview(
            SystemCounts(0, 0, 0, 0, 0),
            EventCounts(0, 0, 0, 0),
            RegistrationStats(0, 0, 0, 0, 0, 0, 0),
            FinancialTotals(ZERO, ZERO, ZERO, ZERO),
            EmailStats(0, 0, 0, 0, 0, 0, 0),
            [],
        )
        self.cursor.fetchone.side_effect = [
            asdict(model) for model in (
                expected.system, expected.events, expected.registrations,
                expected.finance, expected.emails,
            )
        ]
        self.cursor.fetchall.return_value = []
        filters = DashboardFilter(
            start_from=date(2098, 7, 1), start_to=date(2098, 7, 2),
            status="scheduled",
        )
        self.assertEqual(
            self.service.get_overview(filters, upcoming_limit=3), expected,
        )
        self.assertIsNone(expected.registrations.check_in_rate)
        self.connector.connect.assert_called_once()
        self.connection.start_transaction.assert_called_once_with(
            readonly=True, isolation_level="REPEATABLE READ",
            consistent_snapshot=True,
        )
        parameters = (
            datetime(2098, 7, 1), datetime(2098, 7, 2, 23, 59, 59),
            "scheduled",
        )
        for index, call in enumerate(self.cursor.execute.call_args_list):
            query, args = call.args
            self.assertTrue(query.lstrip().startswith(("SELECT", "WITH")))
            self.assertNotIn("FOR UPDATE", query)
            if index == 0:
                self.assertEqual(args, ())
            elif index == 5:
                self.assertEqual(args, parameters + (NOW, 3))
            else:
                self.assertEqual(args, parameters)
        self.assertEqual(self.cursor.close.call_count, 6)
        self.connection.commit.assert_not_called()
        self.connection.close.assert_called_once()

    def test_check_in_uses_valid_booking_count(self) -> None:
        stats = RegistrationStats(5, 1, 1, 2, 1, 1, 2)
        self.assertEqual(stats.valid, 3)
        self.assertEqual(stats.check_in_rate, Decimal("33.33"))
        self.assertEqual(
            RegistrationStats(2, 2, 0, 0, 0, 0, 2).check_in_rate,
            Decimal("0.00"),
        )
        self.assertIsNone(
            RegistrationStats(2, 0, 0, 2, 0, 0, 0).check_in_rate,
        )

    def test_decimal_difference_keeps_zero_budget(self) -> None:
        totals = FinancialTotals(
            ZERO, Decimal("0.30"), Decimal("17.37"), Decimal("6.99"),
        )
        self.assertIsInstance(totals.budget_difference, Decimal)
        self.assertEqual(totals.budget_difference, Decimal("-0.30"))
        self.assertIsInstance(totals.outstanding, Decimal)
        self.assertEqual(totals.outstanding, Decimal("10.38"))

    def test_query_and_connection_errors_are_propagated_safely(self) -> None:
        self.cursor.execute.side_effect = FakeConnectorError(1054)
        with self.assertRaises(DatabaseOperationError) as error:
            self.service.get_overview()
        self.assertNotIn("Chi tiết nội bộ", str(error.exception))
        self.cursor.close.assert_called_once()
        self.connection.close.assert_called_once()
        self.connector.connect.side_effect = FakeConnectorError(2003)
        with self.assertRaises(DatabaseUnavailableError):
            self.service.get_chart_data()

    def test_missing_summary_row_is_error_and_not_zero(self) -> None:
        self.cursor.fetchone.return_value = None
        with self.assertRaises(DatabaseOperationError):
            self.service.get_overview()
        self.cursor.close.assert_called_once()
        self.connection.close.assert_called_once()
