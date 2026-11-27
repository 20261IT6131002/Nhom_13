"""Lệnh kiểm tra kết nối MySQL bằng các truy vấn chỉ đọc."""

from __future__ import annotations

import sys

from event_manager.config import ConfigurationError, load_database_config
from event_manager.database import (
    EXPECTED_TABLE_COUNT, DatabaseClient, DatabaseError,
)


def _configure_console_encoding() -> None:
    """Giữ thông báo tiếng Việt rõ ràng trên Windows terminal."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    """Chạy kiểm tra kết nối và trả về mã thoát phù hợp."""
    _configure_console_encoding()
    try:
        config = load_database_config()
    except ConfigurationError as exc:
        print(f"Cấu hình database không hợp lệ: {exc}", file=sys.stderr)
        return 2

    try:
        database_info = DatabaseClient(config).inspect()
    except DatabaseError as exc:
        print(f"Kiểm tra kết nối thất bại: {exc}", file=sys.stderr)
        return 1

    print("Kết nối MySQL thành công.")
    print(f"Phiên bản server: {database_info.server_version}")
    print(f"Database hiện tại: {database_info.database_name}")
    print(f"Số bảng cơ sở: {database_info.table_count}")
    print(f"Tên các bảng: {', '.join(database_info.table_names)}")

    if not database_info.has_expected_tables:
        print(
            "Kiểm tra tên bảng thất bại: danh sách bảng không khớp schema.",
            file=sys.stderr,
        )
        if database_info.missing_tables:
            print(
                f"Bảng còn thiếu: {', '.join(database_info.missing_tables)}",
                file=sys.stderr,
            )
        if database_info.unexpected_tables:
            print(
                "Bảng ngoài danh sách yêu cầu: "
                f"{', '.join(database_info.unexpected_tables)}",
                file=sys.stderr,
            )
        return 3

    print(f"Database có đúng tên {EXPECTED_TABLE_COUNT} bảng theo schema SQL.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
