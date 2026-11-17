"""Đọc và kiểm tra cấu hình ứng dụng từ biến môi trường."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"


class ConfigurationError(ValueError):
    """Cấu hình bắt buộc bị thiếu hoặc không hợp lệ."""


@dataclass(frozen=True, slots=True)
class DatabaseConfig:
    """Các tham số cần thiết để mở kết nối MySQL."""

    host: str
    port: int
    user: str
    password: str = field(repr=False)
    database: str
    connection_timeout: int = 5

    def as_connection_kwargs(self) -> dict[str, object]:
        """Chuyển cấu hình sang tham số của ``mysql.connector.connect``."""
        return {
            "host": self.host,
            "port": self.port,
            "user": self.user,
            "password": self.password,
            "database": self.database,
            "charset": "utf8mb4",
            "use_unicode": True,
            "connection_timeout": self.connection_timeout,
            "autocommit": False,
        }


def load_database_config(
    env_file: str | Path | None = None,
    environment: Mapping[str, str] | None = None,
) -> DatabaseConfig:
    """Đọc cấu hình database từ môi trường hoặc file ``.env`` cục bộ.

    Biến môi trường của hệ điều hành được ưu tiên hơn giá trị trong ``.env``.
    Tham số ``environment`` dành cho kiểm thử và không làm thay đổi môi trường
    của tiến trình.
    """
    if environment is None:
        dotenv_path = Path(env_file) if env_file is not None else DEFAULT_ENV_FILE
        load_dotenv(dotenv_path=dotenv_path, override=False)
        values: Mapping[str, str] = os.environ
    else:
        values = environment

    user = values.get("DB_USER", "").strip()
    password = values.get("DB_PASSWORD", "")
    missing = [
        name
        for name, value in (("DB_USER", user), ("DB_PASSWORD", password))
        if not value
    ]
    if missing:
        missing_names = ", ".join(missing)
        raise ConfigurationError(
            f"Thiếu biến môi trường bắt buộc: {missing_names}."
        )

    if user.casefold() == "root":
        raise ConfigurationError(
            "DB_USER phải là tài khoản riêng của ứng dụng, không dùng root."
        )

    host = values.get("DB_HOST", "localhost").strip()
    database = values.get("DB_NAME", "event_management").strip()
    if not host:
        raise ConfigurationError("DB_HOST không được để trống.")
    if not database:
        raise ConfigurationError("DB_NAME không được để trống.")

    port_text = values.get("DB_PORT", "3306").strip()
    try:
        port = int(port_text)
    except ValueError as exc:
        raise ConfigurationError("DB_PORT phải là số nguyên.") from exc
    if not 1 <= port <= 65535:
        raise ConfigurationError("DB_PORT phải nằm trong khoảng 1 đến 65535.")

    return DatabaseConfig(
        host=host,
        port=port,
        user=user,
        password=password,
        database=database,
    )
