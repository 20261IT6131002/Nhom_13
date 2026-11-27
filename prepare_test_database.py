"""Tạo file SQL chuẩn bị database test; không kết nối MySQL."""

from pathlib import Path
import re
import sys


PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from event_manager.database import EXPECTED_TABLE_NAMES, LEGACY_TABLE_NAMES  # noqa: E402


def build_test_schema(source: str) -> str:
    tables = set(re.findall(r"CREATE TABLE `([^`]+)`", source))
    if tables != LEGACY_TABLE_NAMES:
        raise ValueError("Schema 001 không khớp danh sách bảng baseline.")
    if source.count("`event_management`") != 2:
        raise ValueError("Cần kiểm tra lại tên database trong schema nguồn.")
    schema = source.replace("`event_management`", "`event_management_test`")
    return schema.replace("CREATE DATABASE IF NOT EXISTS", "CREATE DATABASE")


def build_test_grants() -> str:
    return "\n".join(
        "GRANT SELECT, INSERT, UPDATE, DELETE "
        f"ON `event_management_test`.`{table}` "
        "TO 'event_test'@'localhost';"
        for table in sorted(EXPECTED_TABLE_NAMES)
    ) + "\n"


def build_test_migration(source: str) -> str:
    statements = "\n".join(
        line for line in source.splitlines() if not line.lstrip().startswith("--")
    ).strip()
    if not re.fullmatch(
        r"CREATE TABLE `accounts`\s*\([^;]+\)\s*ENGINE\s*=[^;]+;",
        statements, re.DOTALL,
    ):
        raise ValueError("Migration 002 chỉ được tạo bảng accounts.")
    return "USE `event_management_test`;\n\n" + source.strip() + "\n"


def main() -> int:
    source = (PROJECT_ROOT / "sql/001_create_schema.sql").read_text(
        encoding="utf-8"
    )
    schema = build_test_schema(source)
    migration = build_test_migration(
        (PROJECT_ROOT / "sql/002_create_accounts.sql").read_text(encoding="utf-8")
    )
    output = PROJECT_ROOT / "work/mysql-test"
    output.mkdir(parents=True, exist_ok=True)
    (output / "create_schema.sql").write_text(
        schema.rstrip() + "\n\n" + migration, encoding="utf-8",
    )
    (output / "migrate_accounts.sql").write_text(migration, encoding="utf-8")
    (output / "grant_test_user.sql").write_text(
        build_test_grants(), encoding="utf-8"
    )
    print("Created work/mysql-test/create_schema.sql")
    print("Created work/mysql-test/migrate_accounts.sql")
    print("Created work/mysql-test/grant_test_user.sql")
    print("No MySQL connection was opened.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
