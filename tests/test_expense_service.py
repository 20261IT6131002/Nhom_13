"""Kiểm thử backend chi phí với connector giả."""

from dataclasses import asdict, replace
from datetime import date, datetime, timedelta
from decimal import Decimal, localcontext
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock

from event_manager.config import DatabaseConfig
from event_manager.database import (
    DatabaseClient, DatabaseOperationError, DatabaseUnavailableError,
)
from event_manager.event import Event
from event_manager.expense import (
    Expense,
    ExpenseCategory,
    ExpenseCategoryInput,
    ExpenseInput,
    ExpenseValidationError,
)
from event_manager.expense_service import (
    ExpenseCategoryService, ExpenseService,
)


class FakeConnectorError(Exception):
    def __init__(self, errno: int) -> None:
        super().__init__("chi tiết nội bộ connector")
        self.errno = errno


class ExpenseServiceTests(unittest.TestCase):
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
        self.expenses = ExpenseService(database)
        self.categories = ExpenseCategoryService(database)
        self.data = ExpenseInput(
            3, 4, "Thiết bị", Decimal("0.10"), date(2030, 1, 1),
        )
        now = datetime(2030, 1, 1, 9)
        self.event_row = asdict(Event(
            3, 1, "Sự kiện", None, now, now + timedelta(hours=1), None,
            Decimal("0.00"), "draft", now, now,
        ))
        self.item = Expense(
            8, **asdict(self.data), created_at=now, updated_at=now,
        )
        self.category_row = asdict(
            ExpenseCategory(4, "Thiết bị", None, True, now, now)
        )
        self.category_row["is_active"] = 1

    def test_invalid_category_fields_do_not_open_a_connection(self) -> None:
        valid = ExpenseCategoryInput("Thiết bị")
        for field, values in (
            ("name", (None, 1, " ", "a" * 101, "\ud800")),
            ("description", (1, "a" * 501)),
            ("is_active", (None, 1, "False")),
        ):
            for value in values:
                with self.subTest(field=field):
                    with self.assertRaises(ExpenseValidationError):
                        data = replace(valid, **{field: value})
                        self.categories.create_category(data)
        with self.assertRaises(ExpenseValidationError):
            self.categories.list_categories(is_active=0)
        self.connector.connect.assert_not_called()

    def test_invalid_expense_fields_do_not_open_a_connection(self) -> None:
        for field, values in (
            ("event_id", (None, True, "3", 0, 2**32)),
            ("category_id", (-1,)),
            ("description", (None, 1, " ", "a" * 256, "\ud800")),
            ("payee", (1, "a" * 151)),
            ("notes", (1, "a" * 501)),
            ("expense_date", (
                "2030-01-01", datetime(2030, 1, 1), date(999, 1, 1),
            )),
            ("amount", (
                1.2, 1, "1.20", Decimal("NaN"), Decimal("sNaN"),
                Decimal("Infinity"), Decimal("0"), Decimal("-0.10"),
                Decimal("0.001"), Decimal("1.001"),
                Decimal("10000000000000.00"),
            )),
        ):
            for value in values:
                with self.subTest(field=field):
                    with self.assertRaises(ExpenseValidationError):
                        data = replace(self.data, **{field: value})
                        self.expenses.create_expense(data)
        self.connector.connect.assert_not_called()

    def test_invalid_ids_are_rejected_before_connecting(self) -> None:
        for operation in (
            self.categories.get_category, self.categories.delete_category,
            self.expenses.get_expense, self.expenses.delete_expense,
            self.expenses.total_for_event, self.expenses.list_expenses,
            lambda value: self.expenses.list_expenses(category_id=value),
        ):
            with self.subTest(operation=operation):
                with self.assertRaises(ExpenseValidationError):
                    operation(True)
        self.connector.connect.assert_not_called()

    def test_category_create_binds_values_and_converts_boolean(self) -> None:
        self.cursor.lastrowid = 4
        self.cursor.fetchone.return_value = self.category_row
        result = self.categories.create_category(
            ExpenseCategoryInput(" Thiết bị ", " ")
        )
        sql, parameters = self.cursor.execute.call_args_list[0].args
        self.assertIn("VALUES (%s, %s, %s)", sql)
        self.assertEqual(parameters, ("Thiết bị", None, True))
        self.assertIs(result.is_active, True)
        self.connection.commit.assert_called_once_with()
        self.connection.close.assert_called_once_with()

    def test_create_passes_exact_decimal_and_closes_resources(self) -> None:
        self.cursor.lastrowid = self.item.expense_id
        self.cursor.fetchone.side_effect = [
            self.event_row, self.category_row, asdict(self.item),
        ]
        data = replace(
            self.data, description=" Thiết bị ",
            amount=Decimal("0.100"), payee=" ",
        )
        with localcontext() as context:
            context.prec = 1
            self.assertEqual(self.expenses.create_expense(data), self.item)
        event, category, insert, readback = self.cursor.execute.call_args_list
        self.assertTrue(event.args[0].endswith("FOR UPDATE"))
        self.assertTrue(category.args[0].endswith("FOR UPDATE"))
        self.assertEqual(event.args[1], (3,))
        self.assertEqual(category.args[1], (4,))
        sql, parameters = insert.args
        self.assertIn("VALUES (%s, %s, %s, %s, %s, %s, %s)", sql)
        self.assertEqual(parameters, (
            3, 4, "Thiết bị", self.data.amount, self.data.expense_date,
            None, None,
        ))
        self.assertEqual(parameters[3].as_tuple(), Decimal("0.10").as_tuple())
        self.assertEqual(readback.args[1], (8,))
        self.connection.start_transaction.assert_called_once_with()
        self.connection.commit.assert_called_once_with()
        self.connection.rollback.assert_not_called()
        self.connection.close.assert_called_once_with()
        self.assertEqual(self.cursor.close.call_count, 4)

    def test_update_connector_error_rolls_back(self) -> None:
        self.cursor.fetchone.side_effect = [
            self.event_row, self.category_row, asdict(self.item),
        ]
        self.cursor.execute.side_effect = [
            None, None, None, FakeConnectorError(1205),
        ]
        with self.assertRaises(DatabaseOperationError) as caught:
            self.expenses.update_expense(self.item.expense_id, self.data)
        self.assertNotIn("chi tiết nội bộ", str(caught.exception))
        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once_with()
        self.connection.close.assert_called_once_with()
        self.assertEqual(self.cursor.close.call_count, 4)

    def test_connection_error_is_safe_to_display(self) -> None:
        self.connector.connect.side_effect = FakeConnectorError(2003)
        with self.assertRaises(DatabaseUnavailableError) as caught:
            self.expenses.total_for_event(3)
        self.assertNotIn("chi tiết nội bộ", str(caught.exception))
        self.connection.cursor.assert_not_called()
