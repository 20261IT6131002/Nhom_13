"""Cài đặt MySQL cục bộ và khởi động ứng dụng trên Windows."""

from contextlib import closing
from getpass import GetPassWarning, getpass
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import warnings

from dotenv import dotenv_values
import mysql.connector


ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / ".env"
SCHEMA = "event_management"
APP_USER = "event_app"
LOCAL_HOSTS = {"127.0.0.1", "localhost"}
sys.path.insert(0, str(ROOT / "src"))

from event_manager.auth_service import AuthService  # noqa: E402
from event_manager.config import (  # noqa: E402
    ConfigurationError, load_database_config,
)
from event_manager.database import (  # noqa: E402
    DatabaseClient, DatabaseError, EXPECTED_TABLE_NAMES, LEGACY_TABLE_NAMES,
)
from seed_demo import load_demo  # noqa: E402


def query(connection, statement, params=()):
    with closing(connection.cursor()) as cursor:
        cursor.execute(statement, params)
        return cursor.fetchall() if cursor.with_rows else []


def table_names(connection):
    return {name for name, in query(
        connection,
        "SELECT TABLE_NAME FROM information_schema.TABLES "
        "WHERE TABLE_SCHEMA=%s AND TABLE_TYPE='BASE TABLE'", (SCHEMA,),
    )}


def apply_sql(connection, source):
    with closing(connection.cursor()) as cursor:
        cursor.execute(source, map_results=True)
        while True:
            if cursor.with_rows:
                cursor.fetchall()
            if not cursor.nextset():
                break


def identity(connection):
    return query(
        connection, "SELECT @@server_uuid, @@port, DATABASE(), CURRENT_USER()",
    )[0]


def write_configuration(config, path=ENV_FILE):
    template = path.with_name(".env.example").read_text(encoding="utf-8")
    replacements = {
        "DB_HOST": config.host,
        "DB_PORT": str(config.port),
        "DB_NAME": config.database,
        "DB_USER": config.user,
        "DB_PASSWORD": config.password,
    }
    lines = []
    for line in template.splitlines():
        key = line.partition("=")[0]
        if key in replacements:
            line = f"{key}={replacements.pop(key)}"
        lines.append(line)
    if replacements:
        raise RuntimeError("Tệp .env.example thiếu trường cấu hình.")
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(lines) + "\n")


def provision(connection, port):
    """Tạo đúng một schema mới. Dừng trước DDL khi trùng schema hoặc user."""
    uuid, actual_port, selected, _ = identity(connection)
    if not uuid or actual_port != port or selected is not None:
        raise RuntimeError("Không xác nhận được MySQL hoặc cổng đích.")
    if query(connection, "SELECT 1 FROM information_schema.SCHEMATA "
             "WHERE SCHEMA_NAME=%s", (SCHEMA,)):
        count = len(table_names(connection))
        raise RuntimeError(
            f"Database {SCHEMA} đã tồn tại ({count} bảng). "
            "Hãy cấu hình .env cho database đang dùng theo README."
        )
    if query(
        connection, "SELECT 1 FROM mysql.user WHERE User=%s AND Host='localhost'",
        (APP_USER,),
    ):
        raise RuntimeError(
            f"Tài khoản {APP_USER}@localhost đã tồn tại. Xem README.",
        )

    source = (ROOT / "sql/001_create_schema.sql").read_text(encoding="utf-8")
    original = "CREATE DATABASE IF NOT EXISTS `event_management`"
    if source.count(original) != 1:
        raise RuntimeError("Định nghĩa tạo database trong 001 không khớp.")
    migration = (ROOT / "sql/002_create_accounts.sql").read_text(encoding="utf-8")
    password = secrets.token_hex(24) + "!aZ9"
    # Nếu schema xuất hiện giữa lúc kiểm tra và chạy 001, CREATE phải lỗi.
    fresh_schema = source.replace(original, "CREATE DATABASE `event_management`", 1)
    apply_sql(connection, fresh_schema)
    if (identity(connection)[:3] != (uuid, port, SCHEMA)
            or table_names(connection) != LEGACY_TABLE_NAMES):
        raise RuntimeError("001 chưa tạo đúng chín bảng. Xem README.")
    apply_sql(connection, migration)
    if table_names(connection) != EXPECTED_TABLE_NAMES:
        raise RuntimeError("002 chưa tạo đúng schema 10 bảng. Xem README.")

    query(
        connection, "CREATE USER 'event_app'@'localhost' IDENTIFIED BY %s",
        (password,),
    )
    for table in sorted(EXPECTED_TABLE_NAMES):
        permissions = "SELECT, INSERT, UPDATE"
        if table not in {"accounts", "email_logs", "registrations"}:
            permissions += ", DELETE"
        query(
            connection,
            f"GRANT {permissions} ON `{SCHEMA}`.`{table}` "
            "TO 'event_app'@'localhost'",
        )
    config = load_database_config(environment={
        "DB_NAME": SCHEMA, "DB_HOST": "127.0.0.1", "DB_PORT": str(port),
        "DB_USER": APP_USER, "DB_PASSWORD": password,
    })
    database = DatabaseClient(config)
    expected = (uuid, port, SCHEMA, f"{APP_USER}@localhost")
    with database.connection() as app_connection:
        if identity(app_connection) != expected:
            raise RuntimeError("Không xác minh được tài khoản MySQL của ứng dụng.")
    return config


def install_database():
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise RuntimeError("Hãy chạy setup.bat trong cửa sổ tương tác.")
    port_text = input("Cổng MySQL trên máy này [3306]: ").strip() or "3306"
    if not port_text.isdecimal() or not 1 <= int(port_text) <= 65535:
        raise RuntimeError("Cổng MySQL phải từ 1 đến 65535.")
    port = int(port_text)
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=3):
            pass
    except OSError:
        raise RuntimeError(
            "Không thấy MySQL trên máy ở cổng này. Hãy cài hoặc bật dịch vụ MySQL.",
        ) from None
    print("Setup chỉ tạo database và tài khoản MySQL khi hai tên còn trống.")
    admin_user = input("Tên tài khoản quản trị MySQL [root]: ").strip() or "root"
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        admin_password = getpass("Mật khẩu quản trị MySQL: ")
    with closing(mysql.connector.connect(
        host="127.0.0.1", port=port, user=admin_user, password=admin_password,
        autocommit=True, connection_timeout=5, charset="utf8mb4",
    )) as connection:
        version, has_collation = query(
            connection,
            "SELECT VERSION(), EXISTS(SELECT 1 FROM information_schema.COLLATIONS "
            "WHERE COLLATION_NAME='utf8mb4_0900_ai_ci')",
        )[0]
        match = re.match(r"^(\d+)\.(\d+)\.(\d+)", version)
        if (match is None or tuple(map(int, match.groups())) < (8, 0, 16)
                or "mariadb" in version.lower() or not has_collation):
            raise RuntimeError(
                "Cần MySQL Server 8.0.16 trở lên với utf8mb4_0900_ai_ci.",
            )
        print(f"Đã kết nối MySQL {version} ở 127.0.0.1:{port}.")
        if ENV_FILE.exists() or ENV_FILE.is_symlink():
            raise RuntimeError(".env đã xuất hiện. Hãy chạy lại để dùng tệp này.")
        config = provision(connection, port)
    write_configuration(config)
    print("Đã tạo database, tài khoản ứng dụng giới hạn quyền và .env cục bộ.")
    return config


def main():
    if ENV_FILE.exists() or ENV_FILE.is_symlink():
        if not ENV_FILE.is_file() or ENV_FILE.is_symlink():
            raise RuntimeError(".env phải là tệp cấu hình cục bộ thông thường.")
        print("Đã có .env. Giữ nguyên tệp và kiểm tra database hiện hữu.")
        config = load_database_config(
            environment=dotenv_values(ENV_FILE, interpolate=False),
        )
    else:
        config = install_database()
    if config.host not in LOCAL_HOSTS or config.database != SCHEMA:
        raise RuntimeError("Setup chỉ hỗ trợ event_management trên máy này.")
    database = DatabaseClient(config)
    if not database.inspect().has_expected_tables:
        raise RuntimeError(
            "Database hiện có chưa đủ schema 10 bảng. Xem README để nâng cấp.",
        )
    with database.connection() as connection:
        server = identity(connection)
        if server[1:] != (config.port, SCHEMA, f"{config.user}@localhost"):
            raise RuntimeError("Định danh MySQL không đúng cấu hình cục bộ.")

    # Child processes must use the same connection values we just verified.
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith("DB_")}
    environment.update({
        "DB_HOST": config.host, "DB_PORT": str(config.port), "DB_NAME": SCHEMA,
        "DB_USER": config.user, "DB_PASSWORD": config.password,
    })

    def run(script, *args):
        status = subprocess.run(
            [sys.executable, "-X", "utf8", str(ROOT / script), *args],
            cwd=ROOT, env=environment, check=False,
        ).returncode
        if status:
            raise RuntimeError(f"{script} dừng với mã {status}.")

    run("check_database.py")
    if not AuthService(database).admin_exists():
        print(f"Nhập lại {SCHEMA} và tạo mật khẩu Admin tối thiểu 15 ký tự.")
        run("bootstrap_admin.py", "--database", SCHEMA)
    else:
        print("Đã có Admin. Bỏ qua bước khởi tạo tài khoản.")
    demo = input("Nạp demo nếu các bảng nghiệp vụ còn trống? [c/K]: ")
    if demo.strip().lower() == "c":
        print(load_demo(database, server))
    print("Cài đặt xong. Các lần sau, nhấn đúp run.bat.")
    if input("Mở ứng dụng ngay? [C/k]: ").strip().lower() in {"", "c"}:
        run("main.py")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ConfigurationError, DatabaseError) as error:
        print(f"Dừng cài đặt: {error}", file=sys.stderr)
        raise SystemExit(1)
    except mysql.connector.Error as error:
        print(
            f"MySQL từ chối thao tác (mã {error.errno}). Kiểm tra mật khẩu, "
            "quyền quản trị và trạng thái database trước khi thử lại.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    except (OSError, EOFError, KeyboardInterrupt, GetPassWarning):
        print(
            "Cài đặt đã dừng. Hãy kiểm tra terminal và trạng thái hệ thống.",
            file=sys.stderr,
        )
        raise SystemExit(1)
