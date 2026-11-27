"""Cấu hình và kiểm tra đích kết nối riêng cho integration test."""

import re
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any, Iterator

from dotenv import dotenv_values

from event_manager.config import DatabaseConfig, load_database_config
from event_manager.database import DatabaseClient, EXPECTED_TABLE_NAMES


TEST_DATABASE = "event_management_test"
TEST_USER = "event_test"
TEST_ACCOUNT = "event_test@localhost"
TEST_ENV_FILE = Path(__file__).resolve().parents[2] / ".env.test"
REQUIRED_PRIVILEGES = {"SELECT", "INSERT", "UPDATE", "DELETE"}


class TestDatabaseSafetyError(RuntimeError):
    """Từ chối kết nối không đúng cấu hình kiểm thử đã quy định."""


def load_test_config(env_file: Path = TEST_ENV_FILE) -> DatabaseConfig:
    if not env_file.is_file():
        raise TestDatabaseSafetyError(
            "Chưa có .env.test. Hãy làm theo docs/mysql-integration.md."
        )
    values = dotenv_values(env_file, interpolate=False)
    names = ("HOST", "PORT", "NAME", "USER", "PASSWORD")
    if any(not values.get(f"TEST_DB_{name}") for name in names):
        raise TestDatabaseSafetyError("Cấu hình TEST_DB_* chưa đầy đủ.")
    config = load_database_config(environment={
        f"DB_{name}": values[f"TEST_DB_{name}"] for name in names
    })
    validate_test_config(config)
    return config


def validate_test_config(config: DatabaseConfig) -> None:
    if config.database != TEST_DATABASE or config.user != TEST_USER:
        raise TestDatabaseSafetyError(
            "Chỉ được dùng event_management_test với tài khoản event_test."
        )


def validate_grants(statements: list[str]) -> None:
    allowed_scopes = {
        f"`{TEST_DATABASE}`.`{table}`" for table in EXPECTED_TABLE_NAMES
    }
    granted_scopes = set()
    account = "`event_test`@`localhost`"
    for statement in statements:
        match = re.fullmatch(r"GRANT (.+) ON (.+) TO (.+)", statement)
        if match is None or match[3] != account:
            raise TestDatabaseSafetyError(
                "Tài khoản test có quyền/role ngoài cấu hình cho phép."
            )
        privileges, scope = match[1], match[2]
        if privileges == "USAGE" and scope == "*.*":
            continue
        if (
            scope not in allowed_scopes
            or set(privileges.split(", ")) != REQUIRED_PRIVILEGES
        ):
            raise TestDatabaseSafetyError(
                "Chỉ cho phép SELECT/INSERT/UPDATE/DELETE trên từng bảng test."
            )
        granted_scopes.add(scope)
    if granted_scopes != allowed_scopes:
        raise TestDatabaseSafetyError(
            "Tài khoản test chưa đủ quyền trên 10 bảng."
        )


def verify_test_connection(connection: Any) -> None:
    with closing(connection.cursor()) as cursor:
        cursor.execute("SELECT DATABASE(), CURRENT_USER(), CURRENT_ROLE()")
        identity = cursor.fetchone()
        if identity != (TEST_DATABASE, TEST_ACCOUNT, "NONE"):
            raise TestDatabaseSafetyError(
                "Từ chối: database, tài khoản hoặc role thực tế không đúng."
            )
        cursor.execute("SHOW GRANTS")
        validate_grants([row[0] for row in cursor.fetchall()])
    connection.rollback()


class TestDatabaseClient(DatabaseClient):
    """Kiểm tra mỗi connection trước khi service hoặc fixture sử dụng."""

    def __init__(
        self, config: DatabaseConfig, connector_module: Any | None = None,
    ) -> None:
        validate_test_config(config)
        super().__init__(config, connector_module)

    @contextmanager
    def connection(self) -> Iterator[Any]:
        with super().connection() as connection:
            verify_test_connection(connection)
            yield connection
