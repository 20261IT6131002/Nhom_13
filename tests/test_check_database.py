"""Kiểm thử thông báo và mã thoát của lệnh kiểm tra database."""

from __future__ import annotations

import io
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

from event_manager.check_database import main
from event_manager.config import ConfigurationError, DatabaseConfig
from event_manager.database import (
    EXPECTED_TABLE_NAMES,
    DatabaseInfo,
    DatabaseUnavailableError,
)


class CheckDatabaseTests(unittest.TestCase):
    def setUp(self) -> None:
        config_patch = patch(
            "event_manager.check_database.load_database_config"
        )
        client_patch = patch("event_manager.check_database.DatabaseClient")
        stdout_patch = patch("sys.stdout", new_callable=io.StringIO)
        stderr_patch = patch("sys.stderr", new_callable=io.StringIO)
        self.load_config = config_patch.start()
        self.client_class = client_patch.start()
        self.stdout = stdout_patch.start()
        self.stderr = stderr_patch.start()
        self.addCleanup(config_patch.stop)
        self.addCleanup(client_patch.stop)
        self.addCleanup(stdout_patch.stop)
        self.addCleanup(stderr_patch.stop)
        self.load_config.return_value = DatabaseConfig(
            host="localhost",
            port=3306,
            user="event_app",
            password="test-value-only",
            database="event_management",
        )
        self.client = self.client_class.return_value
        self.client.inspect.return_value = DatabaseInfo(
            server_version="26.7.0",
            database_name="event_management",
            table_names=tuple(sorted(EXPECTED_TABLE_NAMES)),
        )

    def test_returns_zero_for_matching_tables(self) -> None:
        self.assertEqual(main(), 0)
        self.assertIn("đúng tên 10 bảng", self.stdout.getvalue())
        self.assertEqual(self.stderr.getvalue(), "")
        self.assertNotIn("test-value-only", self.stdout.getvalue())

    def test_returns_one_for_database_error(self) -> None:
        self.client.inspect.side_effect = DatabaseUnavailableError(
            "Không thể kết nối MySQL Server."
        )

        self.assertEqual(main(), 1)
        self.assertIn("Kiểm tra kết nối thất bại", self.stderr.getvalue())
        self.assertEqual(self.stdout.getvalue(), "")

    def test_returns_two_for_configuration_error(self) -> None:
        self.load_config.side_effect = ConfigurationError("Thiếu DB_USER.")

        self.assertEqual(main(), 2)
        self.assertIn("Cấu hình database không hợp lệ", self.stderr.getvalue())
        self.client_class.assert_not_called()

    def test_returns_three_for_missing_table(self) -> None:
        self.client.inspect.return_value = DatabaseInfo(
            "26.7.0", "event_management",
            tuple(sorted(EXPECTED_TABLE_NAMES - {"venues"})),
        )

        self.assertEqual(main(), 3)
        self.assertIn("Bảng còn thiếu: venues", self.stderr.getvalue())
        self.assertNotIn("đúng tên 10 bảng", self.stdout.getvalue())

    def test_returns_three_for_wrong_name_even_with_nine_tables(self) -> None:
        names = (EXPECTED_TABLE_NAMES - {"venues"}) | {"venue"}
        self.client.inspect.return_value = DatabaseInfo(
            "26.7.0", "event_management", tuple(sorted(names)),
        )

        self.assertEqual(main(), 3)
        self.assertIn("Số bảng cơ sở: 10", self.stdout.getvalue())
        self.assertIn("Bảng còn thiếu: venues", self.stderr.getvalue())
        self.assertIn(
            "Bảng ngoài danh sách yêu cầu: venue", self.stderr.getvalue()
        )

    def test_returns_three_for_extra_table(self) -> None:
        names = EXPECTED_TABLE_NAMES | {"extra_table"}
        self.client.inspect.return_value = DatabaseInfo(
            "26.7.0", "event_management", tuple(sorted(names)),
        )

        self.assertEqual(main(), 3)
        self.assertIn("extra_table", self.stderr.getvalue())
        self.assertNotIn("Bảng còn thiếu", self.stderr.getvalue())

    def test_root_script_passes_main_result_to_system_exit(self) -> None:
        script = Path(__file__).resolve().parents[1] / "check_database.py"
        for exit_code in (0, 1, 2, 3):
            with self.subTest(exit_code=exit_code):
                with patch(
                    "event_manager.check_database.main", return_value=exit_code
                ):
                    with self.assertRaises(SystemExit) as raised:
                        runpy.run_path(str(script), run_name="__main__")

                self.assertEqual(raised.exception.code, exit_code)


if __name__ == "__main__":
    unittest.main()
