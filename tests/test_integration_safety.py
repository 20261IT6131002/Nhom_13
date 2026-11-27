"""Kiểm thử chặn database sai bằng mock, không kết nối MySQL."""

import smtplib

import io
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "tests/integration"))

from event_manager.config import DatabaseConfig  # noqa: E402
from event_manager.database import EXPECTED_TABLE_NAMES  # noqa: E402
from mysql_support import (  # noqa: E402
    TestDatabaseClient,
    TestDatabaseSafetyError,
    load_test_config,
    validate_grants,
)
from prepare_test_database import (  # noqa: E402
    build_test_grants,
    build_test_migration,
    build_test_schema,
)
import run_integration_tests as runner  # noqa: E402
import test_venues_mysql as integration_tests  # noqa: E402


def valid_grants() -> list[str]:
    statements = ["GRANT USAGE ON *.* TO `event_test`@`localhost`"]
    statements.extend(
        "GRANT SELECT, INSERT, UPDATE, DELETE "
        f"ON `event_management_test`.`{name}` "
        "TO `event_test`@`localhost`"
        for name in sorted(EXPECTED_TABLE_NAMES)
    )
    return statements


class IntegrationSafetyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = DatabaseConfig(
            "127.0.0.1", 3306, "event_test", "test-value-only",
            "event_management_test",
        )
        self.connection = MagicMock()
        self.cursor = self.connection.cursor.return_value
        self.cursor.fetchone.return_value = (
            "event_management_test", "event_test@localhost", "NONE",
        )
        self.cursor.fetchall.return_value = [(sql,) for sql in valid_grants()]
        self.connector = SimpleNamespace(
            Error=ConnectionError,
            connect=MagicMock(return_value=self.connection),
        )

    def test_rejects_main_database_before_connecting(self) -> None:
        config = DatabaseConfig(
            "127.0.0.1", 3306, "event_test", "test-value-only",
            "event_management",
        )
        with self.assertRaises(TestDatabaseSafetyError):
            TestDatabaseClient(config, self.connector)
        self.connector.connect.assert_not_called()

    def test_rejects_application_or_admin_account(self) -> None:
        for user in ("event_app", "root", "someone_else"):
            config = DatabaseConfig(
                "127.0.0.1", 3306, user, "test-value-only",
                "event_management_test",
            )
            with self.subTest(user=user):
                with self.assertRaises(TestDatabaseSafetyError):
                    TestDatabaseClient(config, self.connector)
        self.connector.connect.assert_not_called()

    def test_actual_identity_is_checked_before_transaction(self) -> None:
        identities = (
            ("event_management", "event_test@localhost", "NONE"),
            ("event_management_test", "event_app@localhost", "NONE"),
            ("event_management_test", "event_test@localhost", "admin_role"),
            None,
        )
        for identity in identities:
            with self.subTest(identity=identity):
                self.connection.reset_mock()
                self.cursor.fetchone.return_value = identity
                client = TestDatabaseClient(self.config, self.connector)
                with self.assertRaises(TestDatabaseSafetyError):
                    with client.transaction():
                        self.fail("Unsafe connection reached test body")
                self.connection.start_transaction.assert_not_called()
                self.connection.commit.assert_not_called()
                self.connection.close.assert_called_once_with()
                self.cursor.execute.assert_called_once_with(
                    "SELECT DATABASE(), CURRENT_USER(), CURRENT_ROLE()"
                )

    def test_valid_identity_and_grants_allow_transaction(self) -> None:
        client = TestDatabaseClient(self.config, self.connector)
        with client.transaction() as connection:
            self.assertIs(connection, self.connection)
        self.connection.start_transaction.assert_called_once_with()
        self.connection.commit.assert_called_once_with()
        self.connection.close.assert_called_once_with()

    def test_each_new_connection_is_checked(self) -> None:
        client = TestDatabaseClient(self.config, self.connector)
        with client.connection():
            pass
        self.cursor.fetchone.return_value = (
            "event_management", "event_test@localhost", "NONE",
        )
        with self.assertRaises(TestDatabaseSafetyError):
            with client.connection():
                self.fail("Second connection bypassed guard")
        self.assertEqual(self.connector.connect.call_count, 2)

    def test_rejects_broad_grants_roles_and_extra_privileges(self) -> None:
        additions = (
            "GRANT ALL PRIVILEGES ON *.* TO `event_test`@`localhost`",
            "GRANT SELECT ON `event_management`.* TO `event_test`@`localhost`",
            "GRANT SELECT ON `event_management_test`.* "
            "TO `event_test`@`localhost`",
            "GRANT `admin_role`@`%` TO `event_test`@`localhost`",
            valid_grants()[1] + " WITH GRANT OPTION",
            valid_grants()[1].replace("SELECT,", "SELECT, CREATE,"),
        )
        for statement in additions:
            with self.subTest(statement=statement):
                with self.assertRaises(TestDatabaseSafetyError):
                    validate_grants(valid_grants() + [statement])

    def test_missing_table_permissions_are_rejected(self) -> None:
        with self.assertRaises(TestDatabaseSafetyError):
            validate_grants(valid_grants()[:-1])

    def test_config_does_not_fall_back_to_main_environment(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env.test"
            path.write_text(
                "TEST_DB_HOST=127.0.0.1\nTEST_DB_PORT=3306\n"
                "TEST_DB_NAME=event_management_test\n"
                "TEST_DB_USER=event_test\n"
                "TEST_DB_PASSWORD='test-${DB_PASSWORD}'\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {
                "DB_NAME": "event_management", "DB_PASSWORD": "do-not-read",
                "TEST_DB_NAME": "event_management",
            }):
                config = load_test_config(path)
            self.assertEqual(config.database, "event_management_test")
            self.assertEqual(config.password, "test-${DB_PASSWORD}")

    def test_missing_test_config_or_password_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env.test"
            with self.assertRaises(TestDatabaseSafetyError):
                load_test_config(path)
            path.write_text("TEST_DB_PASSWORD=\n", encoding="utf-8")
            with self.assertRaises(TestDatabaseSafetyError):
                load_test_config(path)

    def test_schema_copy_preserves_all_table_definitions(self) -> None:
        source = (PROJECT_ROOT / "sql/001_create_schema.sql").read_text(
            encoding="utf-8"
        )
        generated = build_test_schema(source)
        self.assertNotIn("`event_management`", generated)
        self.assertNotIn("CREATE DATABASE IF NOT EXISTS", generated)
        self.assertIn("CREATE DATABASE `event_management_test`", generated)
        self.assertEqual(
            generated[generated.index("CREATE TABLE"):],
            source[source.index("CREATE TABLE"):],
        )

    def test_schema_generation_rejects_unexpected_source(self) -> None:
        with self.assertRaises(ValueError):
            build_test_schema("CREATE DATABASE `event_management`;")

    def test_migration_generation_targets_test_only_and_preserves_create(self):
        migration = (PROJECT_ROOT / "sql/002_create_accounts.sql").read_text(
            encoding="utf-8",
        )
        generated = build_test_migration(migration)
        self.assertEqual(
            generated, "USE `event_management_test`;\n\n" + migration.strip() + "\n",
        )
        with self.assertRaises(ValueError):
            build_test_migration(migration + "ALTER TABLE attendees ADD x INT;")

    def test_grant_script_only_targets_exact_test_tables(self) -> None:
        statements = build_test_grants().splitlines()
        self.assertEqual(len(statements), 10)
        self.assertEqual(
            {statement.split("`.`")[1].split("`")[0] for statement in statements},
            EXPECTED_TABLE_NAMES,
        )
        for statement in statements:
            self.assertIn("ON `event_management_test`.`", statement)
            self.assertNotIn(".*", statement)
            self.assertNotIn("PASSWORD", statement)
            self.assertNotIn("GRANT OPTION", statement)

    def test_cleanup_uses_own_prefix_and_dependency_order(self) -> None:
        case = integration_tests.VenueIntegrationTests(
            "test_create_and_read_venue"
        )
        case.database = MagicMock()
        transaction = case.database.transaction.return_value
        connection = transaction.__enter__.return_value
        cursor = connection.cursor.return_value
        cursor.fetchone.return_value = (0,)
        case.setUp()
        self.assertTrue(case.doCleanups())
        statements = [item.args for item in cursor.execute.call_args_list]
        deletes = [item for item in statements if item[0].startswith("DELETE")]
        self.assertEqual(len(deletes), 4)
        for item, table in zip(
            deletes, ("registrations", "events", "attendees", "venues"),
        ):
            self.assertIn(table, item[0])
            self.assertIn("WHERE", item[0])
            self.assertEqual(item[1], (len(case.prefix), case.prefix))

    def test_cleanup_runs_even_when_assertion_fails(self) -> None:
        case = integration_tests.VenueIntegrationTests(
            "test_create_and_read_venue"
        )
        case.database = MagicMock()
        transaction = case.database.transaction.return_value
        cursor = transaction.__enter__.return_value.cursor.return_value
        cursor.fetchone.return_value = (0,)
        with patch.object(
            case, "test_create_and_read_venue",
            side_effect=AssertionError("intentional failure"),
        ):
            result = unittest.TestResult()
            case.run(result)
        self.assertEqual(len(result.failures), 1)
        self.assertEqual(len(result.errors), 0)
        self.assertEqual(cursor.execute.call_count, 7)


class IntegrationRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        config_patch = patch.object(runner, "load_test_config")
        client_patch = patch.object(runner, "TestDatabaseClient")
        runner_patch = patch.object(runner.unittest, "TextTestRunner")
        self.config = config_patch.start()
        self.client = client_patch.start()
        self.test_runner = runner_patch.start()
        self.addCleanup(config_patch.stop)
        self.addCleanup(client_patch.stop)
        self.addCleanup(runner_patch.stop)
        self.info = self.client.return_value.inspect.return_value
        self.info.has_expected_tables = True

    def run_main(self, flag: str) -> int:
        with patch.object(sys, "argv", ["run_integration_tests.py", flag]):
            with patch("sys.stdout", io.StringIO()):
                with patch("sys.stderr", io.StringIO()):
                    return runner.main()

    def test_check_does_not_execute_write_tests(self) -> None:
        self.assertEqual(self.run_main("--check"), 0)
        self.test_runner.assert_not_called()

    def test_no_flag_never_connects(self) -> None:
        with patch.object(sys, "argv", ["run_integration_tests.py"]):
            with patch("sys.stderr", io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    runner.main()
        self.assertEqual(raised.exception.code, 2)
        self.config.assert_not_called()

    def test_unsafe_configuration_stops_before_suite(self) -> None:
        self.config.side_effect = TestDatabaseSafetyError("Unsafe target")
        self.assertEqual(self.run_main("--run"), 2)
        self.client.assert_not_called()
        self.test_runner.assert_not_called()

    def test_wrong_schema_stops_before_suite(self) -> None:
        self.info.has_expected_tables = False
        self.assertEqual(self.run_main("--run"), 2)
        self.test_runner.assert_not_called()

    def test_run_propagates_success_and_failure(self) -> None:
        result = self.test_runner.return_value.run.return_value
        for success, expected in ((True, 0), (False, 1)):
            with self.subTest(success=success):
                result.wasSuccessful.return_value = success
                self.assertEqual(self.run_main("--run"), expected)
                self.assertIsNone(
                    integration_tests.VenueIntegrationTests.database
                )

    def test_run_blocks_config_and_smtp_before_io_even_if_error_caught(self):
        from event_manager.smtp_sender import load_smtp_config

        for attempt in (
            lambda: load_smtp_config(),
            lambda: smtplib.SMTP("smtp.example.invalid"),
            lambda: smtplib.SMTP_SSL("smtp.example.invalid"),
        ):
            with self.subTest(attempt=attempt):
                def run_suite(_suite):
                    try:
                        attempt()
                    except (AssertionError, OSError):
                        pass
                    return self.test_runner.return_value.run.return_value

                self.test_runner.return_value.run.side_effect = run_suite
                with (
                    patch("event_manager.smtp_sender.load_dotenv",
                          side_effect=OSError) as dotenv,
                    patch("socket.create_connection",
                          side_effect=OSError) as socket_connect,
                ):
                    self.assertEqual(self.run_main("--run"), 1)
                dotenv.assert_not_called()
                socket_connect.assert_not_called()
