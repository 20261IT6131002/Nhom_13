"""Khởi tạo Admin đầu tiên bằng thao tác tương tác của người vận hành."""

import argparse
from getpass import GetPassWarning, getpass
from pathlib import Path
import sys
import warnings


sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from event_manager.account import AccountError  # noqa: E402
from event_manager.auth_service import bootstrap_first_admin  # noqa: E402
from event_manager.config import (  # noqa: E402
    ConfigurationError, load_database_config,
)
from event_manager.database import DatabaseClient, DatabaseError  # noqa: E402


def read_password(label: str, *, visible: bool) -> str:
    if visible:
        password = input(f"{label}: ")
    else:
        password = getpass(f"{label}: ")
        if sys.platform == "win32":
            # getpass on Windows can return a UTF-16 surrogate pair.
            password = password.encode("utf-16-le", "surrogatepass").decode(
                "utf-16-le", "surrogatepass",
            )
    print(f"{label}: {len(password)} ký tự.")
    return password


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database", required=True,
        choices=("event_management", "event_management_test"),
    )
    parser.add_argument(
        "--show-password", action="store_true",
        help="Hiện mật khẩu và xác nhận khi nhập trên terminal.",
    )
    args = parser.parse_args()
    if args.show_password and not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("Chế độ hiện mật khẩu cần terminal tương tác.", file=sys.stderr)
        return 2
    try:
        config = load_database_config()
        if config.database != args.database:
            raise ConfigurationError("DB_NAME không khớp database đã chọn.")
        database = DatabaseClient(config)
        info = database.inspect()
        if info.database_name != args.database or not info.has_expected_tables:
            raise ConfigurationError(
                "Database đích chưa đúng schema tài khoản."
            )
        confirmation = input(f"Nhập lại tên database {args.database}: ")
        if confirmation != args.database:
            print("Đã hủy khởi tạo Admin.")
            return 2
        username = input("Tên đăng nhập: ")
        email = input("Email: ")
        full_name = input("Họ và tên: ")
        if args.show_password:
            print("Hai trường mật khẩu sẽ hiển thị trực tiếp trên terminal.")
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            password = read_password("Mật khẩu", visible=args.show_password)
            repeated = read_password(
                "Nhập lại mật khẩu", visible=args.show_password,
            )
        bootstrap_first_admin(
            database, username, email, full_name, password, repeated,
        )
    except (
        ConfigurationError, DatabaseError, AccountError, EOFError,
    ) as error:
        print(f"Không thể khởi tạo Admin. {error}", file=sys.stderr)
        return 1
    except GetPassWarning:
        print("Terminal không hỗ trợ nhập mật khẩu kín.", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nĐã hủy khởi tạo Admin.", file=sys.stderr)
        return 2
    print("Đã khởi tạo Admin đầu tiên.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
