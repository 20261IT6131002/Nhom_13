"""Quản lý kết nối, transaction và kiểm tra MySQL."""

from __future__ import annotations

from contextlib import contextmanager, suppress
from dataclasses import dataclass
from importlib import import_module
from typing import Any, Iterator

from event_manager.config import DatabaseConfig


LEGACY_TABLE_NAMES = frozenset({
    "attendees",
    "email_logs",
    "events",
    "expense_categories",
    "expenses",
    "registrations",
    "sponsors",
    "sponsorships",
    "venues",
})
EXPECTED_TABLE_NAMES = LEGACY_TABLE_NAMES | {"accounts"}
EXPECTED_TABLE_COUNT = len(EXPECTED_TABLE_NAMES)

AUTHENTICATION_ERROR_CODES = frozenset({1044, 1045})
DATABASE_NOT_FOUND_ERROR_CODES = frozenset({1049})
SERVER_UNAVAILABLE_ERROR_CODES = frozenset({2002, 2003, 2005, 2006, 2013})


class DatabaseError(RuntimeError):
    """Lỗi cơ sở của tầng kết nối database."""


class DatabaseDriverError(DatabaseError):
    """MySQL Connector/Python chưa sẵn sàng."""


class DatabaseAuthenticationError(DatabaseError):
    """MySQL từ chối tài khoản hoặc quyền truy cập."""


class DatabaseUnavailableError(DatabaseError):
    """Không thể liên lạc với MySQL Server."""


class DatabaseNotFoundError(DatabaseError):
    """Database được cấu hình không tồn tại."""


class DatabaseOperationError(DatabaseError):
    """MySQL trả về lỗi chưa được phân loại cụ thể."""


class DatabaseDuplicateError(DatabaseError):
    """Dữ liệu vi phạm ràng buộc duy nhất."""


class DatabaseReferenceError(DatabaseError):
    """Dữ liệu đang được bản ghi khác tham chiếu."""


@dataclass(frozen=True, slots=True)
class DatabaseInfo:
    """Thông tin thu được từ các truy vấn kiểm tra chỉ đọc."""

    server_version: str
    database_name: str
    table_names: tuple[str, ...]

    @property
    def table_count(self) -> int:
        return len(self.table_names)

    @property
    def missing_tables(self) -> tuple[str, ...]:
        return tuple(sorted(EXPECTED_TABLE_NAMES - set(self.table_names)))

    @property
    def unexpected_tables(self) -> tuple[str, ...]:
        return tuple(sorted(set(self.table_names) - EXPECTED_TABLE_NAMES))

    @property
    def has_expected_tables(self) -> bool:
        return set(self.table_names) == EXPECTED_TABLE_NAMES

    @property
    def has_expected_table_count(self) -> bool:
        """Cho biết database có đúng số bảng của schema hiện tại hay không."""
        return self.table_count == EXPECTED_TABLE_COUNT


class DatabaseClient:
    """Cung cấp kết nối có đóng an toàn và kiểm tra trạng thái database."""

    def __init__(
        self,
        config: DatabaseConfig,
        connector_module: Any | None = None,
    ) -> None:
        self._config = config
        self._connector_module = connector_module

    def _get_connector(self) -> Any:
        if self._connector_module is not None:
            return self._connector_module

        try:
            self._connector_module = import_module("mysql.connector")
        except ModuleNotFoundError as exc:
            raise DatabaseDriverError(
                "Chưa cài mysql-connector-python. "
                "Hãy chạy: python -m pip install -r requirements.txt"
            ) from exc
        return self._connector_module

    @contextmanager
    def connection(self) -> Iterator[Any]:
        """Mở một kết nối và luôn đóng kết nối sau khi sử dụng."""
        connector = self._get_connector()
        connection: Any | None = None
        try:
            connection = connector.connect(
                **self._config.as_connection_kwargs()
            )
            yield connection
        except connector.Error as exc:
            raise _translate_connector_error(exc) from exc
        finally:
            if connection is not None:
                with suppress(connector.Error):
                    connection.close()

    @contextmanager
    def transaction(self) -> Iterator[Any]:
        """Commit khi thành công, rollback khi lỗi và luôn đóng kết nối."""
        connector = self._get_connector()
        with self.connection() as connection:
            try:
                connection.start_transaction()
                yield connection
                connection.commit()
            except BaseException:
                with suppress(connector.Error):
                    connection.rollback()
                raise

    def inspect(self) -> DatabaseInfo:
        """Đọc phiên bản server, database hiện tại và tên các bảng cơ sở."""
        with self.connection() as connection:
            cursor = connection.cursor()
            try:
                cursor.execute("SELECT VERSION(), DATABASE()")
                server_row = cursor.fetchone()
                if server_row is None or len(server_row) < 2:
                    raise DatabaseOperationError(
                        "MySQL không trả về thông tin server và database."
                    )

                server_version, database_name = server_row
                if database_name is None:
                    raise DatabaseNotFoundError(
                        "Kết nối chưa chọn được database hiện tại."
                    )

                cursor.execute(
                    "SELECT TABLE_NAME "
                    "FROM information_schema.tables "
                    "WHERE table_schema = DATABASE() "
                    "AND table_type = 'BASE TABLE' "
                    "ORDER BY TABLE_NAME"
                )
                table_names = tuple(row[0] for row in cursor.fetchall())

                return DatabaseInfo(
                    server_version=str(server_version),
                    database_name=str(database_name),
                    table_names=table_names,
                )
            finally:
                cursor.close()


def _translate_connector_error(error: Exception) -> DatabaseError:
    """Chuyển lỗi kỹ thuật của connector thành thông báo an toàn, dễ hiểu."""
    error_number = getattr(error, "errno", None)
    if error_number == 1062:
        return DatabaseDuplicateError("Dữ liệu bị trùng với bản ghi đã có.")
    if error_number == 1451:
        return DatabaseReferenceError(
            "Dữ liệu đang được bản ghi khác sử dụng."
        )
    if error_number in AUTHENTICATION_ERROR_CODES:
        return DatabaseAuthenticationError(
            "MySQL từ chối đăng nhập hoặc tài khoản không có quyền truy cập. "
            "Hãy kiểm tra DB_USER, DB_PASSWORD "
            "và quyền của tài khoản ứng dụng."
        )
    if error_number in DATABASE_NOT_FOUND_ERROR_CODES:
        return DatabaseNotFoundError(
            "Database trong DB_NAME không tồn tại trên MySQL Server."
        )
    if error_number in SERVER_UNAVAILABLE_ERROR_CODES:
        return DatabaseUnavailableError(
            "Không thể kết nối MySQL Server. "
            "Hãy kiểm tra server đang chạy, DB_HOST và DB_PORT."
        )
    return DatabaseOperationError(
        "MySQL trả về lỗi khi kết nối hoặc thực hiện thao tác dữ liệu."
    )
