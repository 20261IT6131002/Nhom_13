"""Kiểm tra đầu vào và điều phối transaction quản lý chi phí."""

from dataclasses import replace
from datetime import date, datetime
from decimal import Context, Decimal, localcontext

from event_manager.database import (
    DatabaseClient, DatabaseDuplicateError, DatabaseReferenceError,
)
from event_manager.event import EventNotFoundError
from event_manager.event_repository import EventRepository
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
    ExpenseValidationError,
)
from event_manager.expense_repository import (
    ExpenseCategoryRepository, ExpenseRepository,
)
from event_manager.venue_service import MAX_UNSIGNED_INT


CENT = Decimal("0.01")
MAX_AMOUNT = Decimal("9999999999999.99")


def _validate_id(value: int, label: str) -> None:
    if type(value) is not int or not 1 <= value <= MAX_UNSIGNED_INT:
        raise ExpenseValidationError(
            f"{label} phải là số nguyên dương hợp lệ."
        )


def _clean_text(value: str, label: str, limit: int) -> str:
    if not isinstance(value, str):
        raise ExpenseValidationError(f"{label} phải là chuỗi ký tự.")
    value = value.strip()
    if len(value) > limit:
        raise ExpenseValidationError(f"{label} tối đa {limit} ký tự.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ExpenseValidationError(
            f"{label} chứa ký tự không hợp lệ."
        ) from None
    return value


def _required_text(value: str, label: str, limit: int) -> str:
    value = _clean_text(value, label, limit)
    if not value:
        raise ExpenseValidationError(f"{label} không được để trống.")
    return value


def _optional_text(value: str | None, label: str, limit: int) -> str | None:
    return None if value is None else _clean_text(value, label, limit) or None


def _validate_category(data: ExpenseCategoryInput) -> ExpenseCategoryInput:
    if not isinstance(data, ExpenseCategoryInput):
        raise ExpenseValidationError(
            "Dữ liệu danh mục phải là ExpenseCategoryInput."
        )
    if type(data.is_active) is not bool:
        raise ExpenseValidationError("Trạng thái danh mục phải là bool.")
    return replace(
        data,
        name=_required_text(data.name, "Tên danh mục", 100),
        description=_optional_text(data.description, "Mô tả danh mục", 500),
    )


def _validate_amount(amount: Decimal) -> Decimal:
    if (
        not isinstance(amount, Decimal)
        or not amount.is_finite()
        or not CENT <= amount <= MAX_AMOUNT
    ):
        raise ExpenseValidationError(
            "Số tiền phải là Decimal từ 0.01 đến 9999999999999.99."
        )
    with localcontext(Context(prec=15)):
        normalized = amount.quantize(CENT)
    if normalized != amount:
        raise ExpenseValidationError("Số tiền có tối đa hai chữ số thập phân.")
    return normalized


def _validate_expense(data: ExpenseInput) -> ExpenseInput:
    if not isinstance(data, ExpenseInput):
        raise ExpenseValidationError("Dữ liệu khoản chi phải là ExpenseInput.")
    _validate_id(data.event_id, "Mã sự kiện")
    _validate_id(data.category_id, "Mã danh mục")
    if (
        not isinstance(data.expense_date, date)
        or isinstance(data.expense_date, datetime)
        or data.expense_date.year < 1000
    ):
        raise ExpenseValidationError(
            "Ngày chi phải là date trong phạm vi MySQL."
        )
    return replace(
        data,
        description=_required_text(data.description, "Nội dung chi", 255),
        amount=_validate_amount(data.amount),
        payee=_optional_text(data.payee, "Người nhận", 150),
        notes=_optional_text(data.notes, "Ghi chú", 500),
    )


def _require_category(category: ExpenseCategory | None) -> ExpenseCategory:
    if category is None:
        raise ExpenseCategoryNotFoundError("Danh mục chi phí không tồn tại.")
    return category


def _require_expense(expense: Expense | None) -> Expense:
    if expense is None:
        raise ExpenseNotFoundError("Khoản chi không tồn tại.")
    return expense


def _require_event(
    repository: EventRepository, event_id: int, *, for_update: bool = False,
) -> None:
    if repository.get(event_id, for_update=for_update) is None:
        raise EventNotFoundError("Sự kiện không tồn tại hoặc đã bị xóa.")


def _require_active(category: ExpenseCategory) -> None:
    if not category.is_active:
        raise ExpenseCategoryInactiveError("Danh mục đã ngừng hoạt động.")


class ExpenseCategoryService:
    def __init__(self, database: DatabaseClient) -> None:
        self._database = database

    def list_categories(
        self, is_active: bool | None = None,
    ) -> list[ExpenseCategory]:
        if is_active is not None and type(is_active) is not bool:
            raise ExpenseValidationError("Bộ lọc trạng thái phải là bool.")
        with self._database.connection() as connection:
            repository = ExpenseCategoryRepository(connection)
            return repository.list_categories(is_active)

    def get_category(self, category_id: int) -> ExpenseCategory:
        _validate_id(category_id, "Mã danh mục")
        with self._database.connection() as connection:
            repository = ExpenseCategoryRepository(connection)
            return _require_category(repository.get(category_id))

    def create_category(self, data: ExpenseCategoryInput) -> ExpenseCategory:
        data = _validate_category(data)
        try:
            with self._database.transaction() as connection:
                repository = ExpenseCategoryRepository(connection)
                category_id = repository.create(data)
                return _require_category(repository.get(category_id))
        except DatabaseDuplicateError:
            raise ExpenseCategoryDuplicateError(
                "Tên danh mục đã được sử dụng."
            ) from None

    def update_category(
        self, category_id: int, data: ExpenseCategoryInput,
    ) -> ExpenseCategory:
        _validate_id(category_id, "Mã danh mục")
        data = _validate_category(data)
        try:
            with self._database.transaction() as connection:
                repository = ExpenseCategoryRepository(connection)
                _require_category(repository.get(category_id, for_update=True))
                repository.update(category_id, data)
                return _require_category(repository.get(category_id))
        except DatabaseDuplicateError:
            raise ExpenseCategoryDuplicateError(
                "Tên danh mục đã được sử dụng."
            ) from None

    def delete_category(self, category_id: int) -> None:
        _validate_id(category_id, "Mã danh mục")
        try:
            with self._database.transaction() as connection:
                repository = ExpenseCategoryRepository(connection)
                _require_category(repository.get(category_id, for_update=True))
                repository.delete(category_id)
        except DatabaseReferenceError:
            raise ExpenseCategoryInUseError(
                "Không thể xóa danh mục đã có khoản chi."
            ) from None


class ExpenseService:
    def __init__(self, database: DatabaseClient) -> None:
        self._database = database

    def list_expenses(
        self, event_id: int | None = None, category_id: int | None = None,
    ) -> list[Expense]:
        if event_id is not None:
            _validate_id(event_id, "Mã sự kiện")
        if category_id is not None:
            _validate_id(category_id, "Mã danh mục")
        with self._database.connection() as connection:
            repository = ExpenseRepository(connection)
            return repository.list_expenses(event_id, category_id)

    def get_expense(self, expense_id: int) -> Expense:
        _validate_id(expense_id, "Mã khoản chi")
        with self._database.connection() as connection:
            repository = ExpenseRepository(connection)
            return _require_expense(repository.get(expense_id))

    def create_expense(self, data: ExpenseInput) -> Expense:
        data = _validate_expense(data)
        with self._database.transaction() as connection:
            events = EventRepository(connection)
            _require_event(events, data.event_id, for_update=True)
            categories = ExpenseCategoryRepository(connection)
            category = _require_category(
                categories.get(data.category_id, for_update=True)
            )
            _require_active(category)
            repository = ExpenseRepository(connection)
            expense_id = repository.create(data)
            return _require_expense(repository.get(expense_id))

    def update_expense(self, expense_id: int, data: ExpenseInput) -> Expense:
        _validate_id(expense_id, "Mã khoản chi")
        data = _validate_expense(data)
        with self._database.transaction() as connection:
            events = EventRepository(connection)
            _require_event(events, data.event_id, for_update=True)
            categories = ExpenseCategoryRepository(connection)
            category = _require_category(
                categories.get(data.category_id, for_update=True)
            )
            repository = ExpenseRepository(connection)
            current = _require_expense(
                repository.get(expense_id, for_update=True)
            )
            if category.category_id != current.category_id:
                _require_active(category)
            repository.update(expense_id, data)
            return _require_expense(repository.get(expense_id))

    def delete_expense(self, expense_id: int) -> None:
        _validate_id(expense_id, "Mã khoản chi")
        with self._database.transaction() as connection:
            repository = ExpenseRepository(connection)
            _require_expense(repository.get(expense_id, for_update=True))
            repository.delete(expense_id)

    def total_for_event(self, event_id: int) -> Decimal:
        _validate_id(event_id, "Mã sự kiện")
        with self._database.connection() as connection:
            _require_event(EventRepository(connection), event_id)
            return ExpenseRepository(connection).total_for_event(event_id)
