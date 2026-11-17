"""Kiểm thử đọc và xác thực cấu hình database."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from event_manager.config import (
    ConfigurationError,
    DatabaseConfig,
    load_database_config,
)


VALID_ENVIRONMENT = {
    "DB_HOST": "localhost",
    "DB_PORT": "3306",
    "DB_NAME": "event_management",
    "DB_USER": "event_app",
    "DB_PASSWORD": "test-value-only",
}


class DatabaseConfigTests(unittest.TestCase):
    def test_loads_valid_environment(self) -> None:
        config = load_database_config(environment=VALID_ENVIRONMENT)

        self.assertEqual(config.host, "localhost")
        self.assertEqual(config.port, 3306)
        self.assertEqual(config.user, "event_app")
        self.assertEqual(config.database, "event_management")

    def test_loads_values_from_env_file(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            env_file = Path(temporary_directory) / ".env"
            env_file.write_text(
                "DB_HOST=127.0.0.1\n"
                "DB_PORT=3307\n"
                "DB_NAME=event_management\n"
                "DB_USER=event_app\n"
                "DB_PASSWORD=test-value-only\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                config = load_database_config(env_file=env_file)

        self.assertEqual(config.host, "127.0.0.1")
        self.assertEqual(config.port, 3307)

    def test_rejects_missing_credentials(self) -> None:
        with self.assertRaisesRegex(ConfigurationError, "DB_USER, DB_PASSWORD"):
            load_database_config(environment={})

    def test_rejects_root_account(self) -> None:
        environment = {**VALID_ENVIRONMENT, "DB_USER": "root"}

        with self.assertRaisesRegex(ConfigurationError, "không dùng root"):
            load_database_config(environment=environment)

    def test_rejects_invalid_port(self) -> None:
        environment = {**VALID_ENVIRONMENT, "DB_PORT": "not-a-port"}

        with self.assertRaisesRegex(ConfigurationError, "số nguyên"):
            load_database_config(environment=environment)

    def test_password_is_hidden_from_repr(self) -> None:
        config = DatabaseConfig(
            host="localhost",
            port=3306,
            user="event_app",
            password="test-value-only",
            database="event_management",
        )

        self.assertNotIn(config.password, repr(config))


if __name__ == "__main__":
    unittest.main()
