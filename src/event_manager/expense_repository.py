"""Truy vấn danh mục và khoản chi trên connection do service cung cấp."""

from contextlib import closing
from datetime import date
from decimal import Decimal
from typing import Any

from event_manager.expense import (
    Expense, ExpenseCategory, ExpenseCategoryInput, ExpenseInput,
)


CATEGORY_COLUMNS = (
    "category_id, name, description, is_active, created_at, updated_at"
)
EXPENSE_COLUMNS = (
    "expense_id, event_id, category_id, description, amount, expense_date, "
    "payee, notes, created_at, updated_at"
)


def _category(row: dict[str, Any]) -> ExpenseCategory:
    return ExpenseCategory(**{**row, "is_active": bool(row["is_active"])})


class ExpenseCategoryRepository:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def list_categories(self, is_active: bool | None) -> list[ExpenseCategory]:
        query = f"SELECT {CATEGORY_COLUMNS} FROM expense_categories"
        parameters = ()
        if is_active is not None:
            query += " WHERE is_active = %s"
            parameters = (is_active,)
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query + " ORDER BY name, category_id", parameters)
            return [_category(row) for row in cursor.fetchall()]

    def get(
        self, category_id: int, for_update: bool = False,
    ) -> ExpenseCategory | None:
        query = (
            f"SELECT {CATEGORY_COLUMNS} FROM expense_categories"
            " WHERE category_id = %s"
        )
        if for_update:
            query += " FOR UPDATE"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, (category_id,))
            row = cursor.fetchone()
            return _category(row) if row is not None else None

    def create(self, data: ExpenseCategoryInput) -> int:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "INSERT INTO expense_categories "
                "(name, description, is_active) "
                "VALUES (%s, %s, %s)",
                (data.name, data.description, data.is_active),
            )
            return int(cursor.lastrowid)

    def update(self, category_id: int, data: ExpenseCategoryInput) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "UPDATE expense_categories SET name = %s, description = %s, "
                "is_active = %s WHERE category_id = %s",
                (data.name, data.description, data.is_active, category_id),
            )

    def delete(self, category_id: int) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "DELETE FROM expense_categories WHERE category_id = %s",
                (category_id,),
            )


def _expense_values(
    data: ExpenseInput,
) -> tuple[int, int, str, Decimal, date, str | None, str | None]:
    return (
        data.event_id, data.category_id, data.description, data.amount,
        data.expense_date, data.payee, data.notes,
    )


class ExpenseRepository:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def list_expenses(
        self, event_id: int | None, category_id: int | None,
    ) -> list[Expense]:
        query = f"SELECT {EXPENSE_COLUMNS} FROM expenses"
        conditions = []
        parameters = []
        for column, value in (
            ("event_id", event_id), ("category_id", category_id),
        ):
            if value is not None:
                conditions.append(f"{column} = %s")
                parameters.append(value)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY expense_date DESC, expense_id DESC"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, tuple(parameters))
            return [Expense(**row) for row in cursor.fetchall()]

    def get(self, expense_id: int, for_update: bool = False) -> Expense | None:
        query = f"SELECT {EXPENSE_COLUMNS} FROM expenses WHERE expense_id = %s"
        if for_update:
            query += " FOR UPDATE"
        with closing(self._connection.cursor(dictionary=True)) as cursor:
            cursor.execute(query, (expense_id,))
            row = cursor.fetchone()
            return Expense(**row) if row is not None else None

    def create(self, data: ExpenseInput) -> int:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "INSERT INTO expenses (event_id, category_id, description, "
                "amount, expense_date, payee, notes) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                _expense_values(data),
            )
            return int(cursor.lastrowid)

    def update(self, expense_id: int, data: ExpenseInput) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "UPDATE expenses SET event_id = %s, category_id = %s, "
                "description = %s, amount = %s, expense_date = %s, "
                "payee = %s, notes = %s WHERE expense_id = %s",
                (*_expense_values(data), expense_id),
            )

    def delete(self, expense_id: int) -> None:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "DELETE FROM expenses WHERE expense_id = %s", (expense_id,),
            )

    def total_for_event(self, event_id: int) -> Decimal:
        with closing(self._connection.cursor()) as cursor:
            cursor.execute(
                "SELECT COALESCE(SUM(amount), 0.00) FROM expenses "
                "WHERE event_id = %s",
                (event_id,),
            )
            return cursor.fetchone()[0]
