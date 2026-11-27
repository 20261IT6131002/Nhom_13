"""Kiểm thử lớp kết nối bằng connector giả, không cần MySQL thật."""

from __future__ import annotations

import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from event_manager.config import DatabaseConfig
from event_manager.database import (
    EXPECTED_TABLE_NAMES,
    LEGACY_TABLE_NAMES,
    DatabaseAuthenticationError,
    DatabaseClient,
    DatabaseDriverError,
    DatabaseDuplicateError,
    DatabaseNotFoundError,
    DatabaseOperationError,
    DatabaseReferenceError,
    DatabaseUnavailableError,
)


class FakeConnectorError(Exception):
    def __init__(self, error_number: int) -> None:
        super().__init__("connector error")
        self.errno = error_number


def make_config() -> DatabaseConfig:
    return DatabaseConfig(
        host="localhost",
        port=3306,
        user="event_app",
        password="test-value-only",
        database="event_management",
    )


def make_failing_connector(error_number: int) -> SimpleNamespace:
    connector = SimpleNamespace()
    connector.Error = FakeConnectorError
    connector.connect = MagicMock(side_effect=FakeConnectorError(error_number))
    return connector


class DatabaseClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cursor = MagicMock()
        self.cursor.fetchone.return_value = ("26.7.0", "event_management")
        self.cursor.fetchall.return_value = [
            (name,) for name in sorted(EXPECTED_TABLE_NAMES)
        ]
        self.connection = MagicMock()
        self.connection.cursor.return_value = self.cursor
        self.connector = SimpleNamespace(
            Error=FakeConnectorError,
            connect=MagicMock(return_value=self.connection),
        )
        self.client = DatabaseClient(make_config(), self.connector)

    def test_inspect_returns_server_database_and_table_names(self) -> None:
        info = self.client.inspect()

        self.assertEqual(info.server_version, "26.7.0")
        self.assertEqual(info.database_name, "event_management")
        self.assertEqual(info.table_count, 10)
        self.assertTrue(info.has_expected_table_count)
        self.assertTrue(info.has_expected_tables)
        self.assertEqual(info.table_names, tuple(sorted(EXPECTED_TABLE_NAMES)))
        self.assertEqual(info.missing_tables, ())
        self.assertEqual(info.unexpected_tables, ())
        self.assertEqual(self.cursor.execute.call_count, 2)
        self.cursor.close.assert_called_once_with()
        self.connection.close.assert_called_once_with()

    def test_required_table_names_match_sql_schema(self) -> None:
        schema_path = (
            Path(__file__).resolve().parents[1] / "sql/001_create_schema.sql"
        )
        schema = schema_path.read_text(encoding="utf-8")
        names = re.findall(r"CREATE TABLE `([^`]+)`", schema)

        self.assertEqual(len(names), 9)
        self.assertEqual(set(names), LEGACY_TABLE_NAMES)
        migration_names = re.findall(
            r"CREATE TABLE `([^`]+)`",
            schema_path.with_name("002_create_accounts.sql").read_text(
                encoding="utf-8"
            ),
        )
        self.assertEqual(migration_names, ["accounts"])
        self.assertEqual(set(names + migration_names), EXPECTED_TABLE_NAMES)

    def test_inspect_detects_missing_wrong_and_extra_tables(self) -> None:
        cases = (
            (EXPECTED_TABLE_NAMES - {"venues"}, ("venues",), ()),
            (
                (EXPECTED_TABLE_NAMES - {"venues"}) | {"venue"},
                ("venues",),
                ("venue",),
            ),
            (EXPECTED_TABLE_NAMES | {"extra_table"}, (), ("extra_table",)),
            (set(), tuple(sorted(EXPECTED_TABLE_NAMES)), ()),
        )
        for names, missing, unexpected in cases:
            with self.subTest(names=names):
                self.cursor.fetchall.return_value = [
                    (name,) for name in sorted(names)
                ]

                info = self.client.inspect()

                self.assertFalse(info.has_expected_tables)
                self.assertEqual(info.table_count, len(names))
                self.assertEqual(info.missing_tables, missing)
                self.assertEqual(info.unexpected_tables, unexpected)

    def test_closes_resources_when_query_or_fetch_fails(self) -> None:
        for stage in ("first_query", "second_query", "fetchone", "fetchall"):
            with self.subTest(stage=stage):
                self.cursor.reset_mock(side_effect=True)
                self.connection.reset_mock()
                error = FakeConnectorError(2013)
                if stage == "first_query":
                    self.cursor.execute.side_effect = error
                elif stage == "second_query":
                    self.cursor.execute.side_effect = [None, error]
                else:
                    getattr(self.cursor, stage).side_effect = error

                with self.assertRaises(DatabaseUnavailableError):
                    self.client.inspect()

                self.cursor.close.assert_called_once_with()
                self.connection.close.assert_called_once_with()

    def test_closes_resources_when_server_result_is_missing(self) -> None:
        self.cursor.fetchone.return_value = None

        with self.assertRaises(DatabaseOperationError):
            self.client.inspect()

        self.cursor.close.assert_called_once_with()
        self.connection.close.assert_called_once_with()

    def test_closes_connection_when_cursor_creation_fails(self) -> None:
        self.connection.cursor.side_effect = FakeConnectorError(2013)

        with self.assertRaises(DatabaseUnavailableError):
            self.client.inspect()

        self.connection.close.assert_called_once_with()

    def test_closes_connection_when_cursor_close_fails(self) -> None:
        self.cursor.close.side_effect = FakeConnectorError(2013)

        with self.assertRaises(DatabaseUnavailableError):
            self.client.inspect()

        self.connection.close.assert_called_once_with()

    def test_transaction_commits_and_closes_on_success(self) -> None:
        with self.client.transaction() as connection:
            self.assertIs(connection, self.connection)
            connection.commit.assert_not_called()

        self.connection.start_transaction.assert_called_once_with()
        self.connection.commit.assert_called_once_with()
        self.connection.rollback.assert_not_called()
        self.connection.close.assert_called_once_with()

    def test_transaction_rolls_back_business_error(self) -> None:
        error = ValueError("invalid operation")
        with self.assertRaises(ValueError) as raised:
            with self.client.transaction():
                raise error

        self.assertIs(raised.exception, error)
        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once_with()
        self.connection.close.assert_called_once_with()

    def test_transaction_rolls_back_connector_error(self) -> None:
        with self.assertRaises(DatabaseUnavailableError):
            with self.client.transaction():
                raise FakeConnectorError(2013)

        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once_with()
        self.connection.close.assert_called_once_with()

    def test_transaction_rolls_back_commit_failure(self) -> None:
        self.connection.commit.side_effect = FakeConnectorError(2013)

        with self.assertRaises(DatabaseUnavailableError):
            with self.client.transaction():
                pass

        self.connection.rollback.assert_called_once_with()
        self.connection.close.assert_called_once_with()

    def test_transaction_preserves_error_when_rollback_fails(self) -> None:
        self.connection.rollback.side_effect = FakeConnectorError(2013)
        error = ValueError("original error")

        with self.assertRaises(ValueError) as raised:
            with self.client.transaction():
                raise error

        self.assertIs(raised.exception, error)
        self.connection.close.assert_called_once_with()

    def test_transaction_handles_start_failure(self) -> None:
        self.connection.start_transaction.side_effect = FakeConnectorError(
            2013
        )

        with self.assertRaises(DatabaseUnavailableError):
            with self.client.transaction():
                self.fail("Transaction body must not run")

        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once_with()
        self.connection.close.assert_called_once_with()

    def test_transaction_handles_connection_failure(self) -> None:
        self.connector.connect.side_effect = FakeConnectorError(2003)

        with self.assertRaises(DatabaseUnavailableError):
            with self.client.transaction():
                self.fail("Transaction body must not run")

        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_not_called()

    def test_transaction_rolls_back_interruption(self) -> None:
        with self.assertRaises(KeyboardInterrupt):
            with self.client.transaction():
                raise KeyboardInterrupt

        self.connection.rollback.assert_called_once_with()
        self.connection.close.assert_called_once_with()

    def test_translates_constraint_errors_without_raw_details(self) -> None:
        for code, error_type in (
            (1062, DatabaseDuplicateError), (1451, DatabaseReferenceError),
        ):
            with self.subTest(code=code):
                connector = make_failing_connector(code)
                with self.assertRaises(error_type) as raised:
                    DatabaseClient(make_config(), connector).inspect()
                self.assertNotIn("connector error", str(raised.exception))

    def test_translates_authentication_error(self) -> None:
        connector = make_failing_connector(1045)

        with self.assertRaises(DatabaseAuthenticationError):
            DatabaseClient(make_config(), connector).inspect()

    def test_translates_server_unavailable_error(self) -> None:
        connector = make_failing_connector(2003)

        with self.assertRaises(DatabaseUnavailableError):
            DatabaseClient(make_config(), connector).inspect()

    def test_translates_missing_database_error(self) -> None:
        connector = make_failing_connector(1049)

        with self.assertRaises(DatabaseNotFoundError):
            DatabaseClient(make_config(), connector).inspect()

    def test_translates_unknown_connector_error(self) -> None:
        connector = make_failing_connector(9999)

        with self.assertRaises(DatabaseOperationError):
            DatabaseClient(make_config(), connector).inspect()

    def test_reports_missing_connector_package(self) -> None:
        client = DatabaseClient(make_config())

        with patch(
            "event_manager.database.import_module",
            side_effect=ModuleNotFoundError,
        ):
            with self.assertRaises(DatabaseDriverError):
                client.inspect()


if __name__ == "__main__":
    unittest.main()
