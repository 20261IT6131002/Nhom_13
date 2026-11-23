"""Dữ liệu và lỗi nghiệp vụ quản lý chi phí."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class ExpenseCategoryInput:
    name: str
    description: str | None = None
    is_active: bool = True


@dataclass(frozen=True, slots=True)
class ExpenseCategory:
    category_id: int
    name: str
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class ExpenseInput:
    event_id: int
    category_id: int
    description: str
    amount: Decimal
    expense_date: date
    payee: str | None = None
    notes: str | None = None


@dataclass(frozen=True, slots=True)
class Expense:
    expense_id: int
    event_id: int
    category_id: int
    description: str
    amount: Decimal
    expense_date: date
    payee: str | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class ExpenseError(ValueError):
    """Lỗi nghiệp vụ có thể hiển thị cho người dùng."""


class ExpenseValidationError(ExpenseError):
    """Dữ liệu hoặc bộ lọc không hợp lệ."""


class ExpenseNotFoundError(ExpenseError):
    """Không tìm thấy khoản chi."""


class ExpenseCategoryNotFoundError(ExpenseError):
    """Không tìm thấy danh mục chi phí."""


class ExpenseCategoryDuplicateError(ExpenseError):
    """Tên danh mục đã được sử dụng."""


class ExpenseCategoryInUseError(ExpenseError):
    """Danh mục đã có khoản chi tham chiếu."""


class ExpenseCategoryInactiveError(ExpenseError):
    """Không thể gán danh mục đã ngừng hoạt động."""
