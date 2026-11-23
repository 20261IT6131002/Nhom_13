"""Kiểm thử backend chi phí trên database MySQL đã xác minh."""

from contextlib import closing
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
import unittest
from unittest.mock import patch
from uuid import uuid4

from event_manager.database import (
    DatabaseOperationError, DatabaseReferenceError,
)
from event_manager.event import Event, EventInput, EventNotFoundError
from event_manager.event_service import EventService
from event_manager.expense import (
    Expense,
    ExpenseCategory,
    ExpenseCategoryDuplicateError,
    ExpenseCategoryInactiveError,
    ExpenseCategoryInput,
    ExpenseCategoryInUseError,
    ExpenseCategoryNotFoundError,
    ExpenseInput,
    ExpenseNotFoundError,
)
from event_manager.expense_repository import ExpenseRepository
from event_manager.expense_service import (
    ExpenseCategoryService, ExpenseService,
)
from event_manager.venue import VenueInput
from event_manager.venue_service import VenueService
from mysql_support import TestDatabaseClient


class ExpenseIntegrationTests(unittest.TestCase):
    database: TestDatabaseClient | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if cls.database is None:
            raise unittest.SkipTest("Dùng python run_all_tests.py.")

    def setUp(self) -> None:
        self.prefix = f"expense_it_{uuid4().hex}_"
        self.categories = ExpenseCategoryService(self.database)
        self.expenses = ExpenseService(self.database)
        self.events = EventService(self.database)
        self.addCleanup(self.cleanup_data)

    def cleanup_data(self) -> None:
        prefix = (len(self.prefix), self.prefix)
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "DELETE x FROM expenses x JOIN events e "
                    "ON e.event_id = x.event_id JOIN expense_categories c "
                    "ON c.category_id = x.category_id "
                    "WHERE LEFT(e.title, %s) = %s AND LEFT(c.name, %s) = %s "
                    "AND LEFT(x.description, %s) = %s",
                    prefix * 3,
                )
                for table, column in (
                    ("expense_categories", "name"), ("events", "title"),
                    ("venues", "name"),
                ):
                    cursor.execute(
                        f"DELETE FROM {table} WHERE LEFT({column}, %s) = %s",
                        prefix,
                    )
                    cursor.execute(
                        f"SELECT COUNT(*) FROM {table} "
                        f"WHERE LEFT({column}, %s) = %s",
                        prefix,
                    )
                    self.assertEqual(cursor.fetchone()[0], 0, table)

    def category(self, suffix: str = "one") -> ExpenseCategory:
        return self.categories.create_category(
            ExpenseCategoryInput(self.prefix + suffix)
        )

    def event(self, suffix: str = "one") -> Event:
        venue = VenueService(self.database).create_venue(
            VenueInput(self.prefix + suffix, "Integration test", 20)
        )
        return self.events.create_event(EventInput(
            venue.venue_id, self.prefix + suffix,
            datetime(2030, 1, 1, 9), datetime(2030, 1, 1, 10),
            budget=Decimal("0.15"),
        ))

    def data(self) -> ExpenseInput:
        return ExpenseInput(
            self.event().event_id, self.category().category_id,
            self.prefix + "Thiết bị", Decimal("0.10"), date(2029, 12, 25),
            "Đơn vị kỹ thuật", "Đã thanh toán",
        )

    def test_category_crud_and_active_filter(self) -> None:
        category = self.category()
        category_id = category.category_id
        self.assertEqual(self.categories.get_category(category_id), category)
        self.assertIn(category, self.categories.list_categories(True))
        updated = self.categories.update_category(
            category_id,
            ExpenseCategoryInput(f" {self.prefix}new ", " Mô tả ", False),
        )
        self.assertEqual(updated.category_id, category_id)
        self.assertEqual(updated.created_at, category.created_at)
        self.assertEqual(updated.name, self.prefix + "new")
        self.assertEqual(updated.description, "Mô tả")
        self.assertIs(updated.is_active, False)
        self.assertIn(updated, self.categories.list_categories())
        self.assertIn(updated, self.categories.list_categories(False))
        self.assertNotIn(updated, self.categories.list_categories(True))
        self.categories.delete_category(category_id)
        for method, args in (
            (self.categories.get_category, (category_id,)),
            (self.categories.delete_category, (category_id,)),
            (self.categories.update_category, (
                category_id, ExpenseCategoryInput(self.prefix + "new"),
            )),
        ):
            with self.assertRaises(ExpenseCategoryNotFoundError):
                method(*args)

    def test_duplicate_category_follows_mysql_collation(self) -> None:
        self.category("Thiết bị")
        other = self.category("Vận chuyển")
        duplicate = ExpenseCategoryInput(self.prefix + "THIET BI")
        with self.assertRaises(ExpenseCategoryDuplicateError):
            self.categories.create_category(duplicate)
        with self.assertRaises(ExpenseCategoryDuplicateError):
            self.categories.update_category(other.category_id, duplicate)
        self.assertEqual(
            self.categories.get_category(other.category_id), other,
        )

    def test_expense_crud_and_combined_filters(self) -> None:
        data = self.data()
        item = self.expenses.create_expense(data)
        unrelated = self.expenses.create_expense(replace(
            data, event_id=self.event("other").event_id,
        ))
        another = self.expenses.create_expense(replace(
            data, category_id=self.category("other").category_id,
            expense_date=date(2029, 12, 26),
        ))
        self.assertEqual(self.expenses.get_expense(item.expense_id), item)
        self.assertEqual(
            self.expenses.list_expenses(data.event_id), [another, item],
        )
        self.assertEqual(
            self.expenses.list_expenses(category_id=data.category_id),
            [unrelated, item],
        )
        self.assertEqual(
            self.expenses.list_expenses(data.event_id, data.category_id),
            [item],
        )
        changed = replace(
            data, category_id=another.category_id, event_id=unrelated.event_id,
            amount=Decimal("100.12"), payee="  Nhà cung cấp  ", notes=None,
        )
        updated = self.expenses.update_expense(item.expense_id, changed)
        self.assertEqual(updated.expense_id, item.expense_id)
        self.assertEqual(updated.created_at, item.created_at)
        self.assertEqual(updated.event_id, changed.event_id)
        self.assertEqual(updated.category_id, changed.category_id)
        self.assertEqual(updated.amount, changed.amount)
        self.assertEqual(updated.payee, "Nhà cung cấp")
        self.assertIsNone(updated.notes)
        self.assertEqual(self.expenses.get_expense(item.expense_id), updated)
        self.expenses.delete_expense(item.expense_id)
        self.assertEqual(
            self.expenses.list_expenses(changed.event_id, changed.category_id),
            [],
        )
        self.assertEqual(
            self.expenses.get_expense(another.expense_id), another,
        )
        for method, args in (
            (self.expenses.get_expense, (item.expense_id,)),
            (self.expenses.delete_expense, (item.expense_id,)),
            (self.expenses.update_expense, (item.expense_id, changed)),
        ):
            with self.assertRaises(ExpenseNotFoundError):
                method(*args)

    def test_total_is_exact_and_independent_of_budget(self) -> None:
        data = self.data()
        empty = self.event("empty")
        other = self.event("other")
        self.expenses.create_expense(replace(data, event_id=other.event_id))
        self.expenses.create_expense(data)
        self.expenses.create_expense(replace(data, amount=Decimal("0.20")))
        total = self.expenses.total_for_event(data.event_id)
        self.assertIsInstance(total, Decimal)
        self.assertEqual(total, Decimal("0.30"))
        self.assertEqual(
            self.events.get_event(data.event_id).budget, Decimal("0.15"),
        )
        empty_total = self.expenses.total_for_event(empty.event_id)
        self.assertEqual(empty_total.as_tuple(), Decimal("0.00").as_tuple())

        self.expenses.create_expense(
            replace(data, amount=Decimal("9999999999999.99"))
        )
        self.assertEqual(
            self.expenses.total_for_event(data.event_id),
            Decimal("10000000000000.29"),
        )

    def test_inactive_category_can_only_be_retained(self) -> None:
        data = self.data()
        saved = self.expenses.create_expense(data)
        second = replace(data, category_id=self.category("other").category_id)
        other = self.expenses.create_expense(second)
        self.categories.update_category(data.category_id, ExpenseCategoryInput(
            self.prefix + "one", is_active=False,
        ))
        self.assertEqual(self.expenses.get_expense(saved.expense_id), saved)
        self.assertEqual(
            self.expenses.total_for_event(data.event_id), Decimal("0.20"),
        )
        with self.assertRaises(ExpenseCategoryInUseError):
            self.categories.delete_category(data.category_id)
        with self.assertRaises(ExpenseCategoryInactiveError):
            self.expenses.create_expense(data)
        with self.assertRaises(ExpenseCategoryInactiveError):
            self.expenses.update_expense(other.expense_id, data)
        self.assertEqual(self.expenses.get_expense(other.expense_id), other)
        updated = self.expenses.update_expense(saved.expense_id, replace(
            data, amount=Decimal("1.05"),
        ))
        self.assertEqual(updated.category_id, data.category_id)
        self.assertEqual(updated.amount, Decimal("1.05"))
        updated = self.expenses.update_expense(saved.expense_id, second)
        self.assertEqual(updated.category_id, second.category_id)

    def test_mysql_protects_category_and_event_references(self) -> None:
        data = self.data()
        item = self.expenses.create_expense(data)
        with self.assertRaises(ExpenseCategoryInUseError):
            self.categories.delete_category(data.category_id)
        with self.assertRaises(DatabaseReferenceError):
            with self.database.transaction() as connection:
                with closing(connection.cursor()) as cursor:
                    cursor.execute(
                        "DELETE FROM events WHERE event_id = %s",
                        (data.event_id,),
                    )
        self.assertEqual(self.expenses.get_expense(item.expense_id), item)
        self.expenses.delete_expense(item.expense_id)
        self.categories.delete_category(data.category_id)
        self.events.delete_event(data.event_id)

    def test_missing_parents_and_foreign_key_on_insert(self) -> None:
        data = self.data()
        event_id = self.event("deleted").event_id
        category_id = self.category("deleted").category_id
        self.events.delete_event(event_id)
        self.categories.delete_category(category_id)
        for invalid, error in (
            (replace(data, event_id=event_id), EventNotFoundError),
            (replace(data, category_id=category_id),
             ExpenseCategoryNotFoundError),
        ):
            with self.assertRaises(error):
                self.expenses.create_expense(invalid)
            with self.assertRaises(DatabaseOperationError) as caught:
                with self.database.transaction() as connection:
                    ExpenseRepository(connection).create(invalid)
            self.assertEqual(caught.exception.__cause__.errno, 1452)
        with self.assertRaises(EventNotFoundError):
            self.expenses.total_for_event(event_id)
        self.assertEqual(self.expenses.list_expenses(data.event_id), [])
        saved = self.expenses.create_expense(data)
        with self.assertRaises(ExpenseCategoryNotFoundError):
            self.expenses.update_expense(
                saved.expense_id, replace(data, category_id=category_id),
            )
        self.assertEqual(self.expenses.get_expense(saved.expense_id), saved)

    def test_update_rolls_back_when_readback_fails(self) -> None:
        data = self.data()
        item = self.expenses.create_expense(data)
        original_get = ExpenseRepository.get

        def fail_readback(
            repository: ExpenseRepository, expense_id: int,
            for_update: bool = False,
        ) -> Expense | None:
            if for_update:
                return original_get(repository, expense_id, for_update=True)
            raise DatabaseOperationError("Không đọc lại được khoản chi.")

        with patch.object(ExpenseRepository, "get", fail_readback):
            with self.assertRaises(DatabaseOperationError):
                self.expenses.update_expense(item.expense_id, replace(
                    data, amount=Decimal("77.77"),
                ))
        self.assertEqual(self.expenses.get_expense(item.expense_id), item)
