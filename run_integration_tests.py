"""Chạy riêng integration test MySQL khi người dùng yêu cầu rõ ràng."""

import argparse
from pathlib import Path
import sys
import unittest


PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT / "tests"))
sys.path.insert(0, str(PROJECT_ROOT / "tests/integration"))

from event_manager.config import ConfigurationError  # noqa: E402
from event_manager.database import DatabaseError  # noqa: E402
from mysql_support import (  # noqa: E402
    TestDatabaseClient,
    TestDatabaseSafetyError,
    load_test_config,
)
from smtp_safety import SMTP_BLOCKED, block_real_smtp  # noqa: E402
from test_accounts_mysql import AccountIntegrationTests  # noqa: E402
from test_attendees_mysql import AttendeeIntegrationTests  # noqa: E402
from test_dashboard_mysql import DashboardIntegrationTests  # noqa: E402
from test_email_mysql import EmailIntegrationTests  # noqa: E402
from test_events_mysql import EventIntegrationTests  # noqa: E402
from test_expenses_mysql import ExpenseIntegrationTests  # noqa: E402
from test_registrations_mysql import RegistrationIntegrationTests  # noqa: E402
from test_sponsorships_mysql import SponsorshipIntegrationTests  # noqa: E402
from test_user_portal_mysql import UserPortalIntegrationTests  # noqa: E402
from test_venues_mysql import VenueIntegrationTests  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check", action="store_true", help="Read-only preflight",
    )
    mode.add_argument(
        "--run", action="store_true", help="Run tests with writes",
    )
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        database = TestDatabaseClient(load_test_config())
        info = database.inspect()
        if not info.has_expected_tables:
            raise TestDatabaseSafetyError("Database test chưa đúng schema 10 bảng.")
    except (ConfigurationError, DatabaseError, TestDatabaseSafetyError) as exc:
        print(f"Không chạy integration test: {exc}", file=sys.stderr)
        return 2
    print("Preflight OK: event_management_test / event_test, đúng 10 bảng.")
    if args.check:
        return 0
    cases = (
        VenueIntegrationTests, EventIntegrationTests, AttendeeIntegrationTests,
        RegistrationIntegrationTests, ExpenseIntegrationTests,
        SponsorshipIntegrationTests, EmailIntegrationTests,
        DashboardIntegrationTests,
        AccountIntegrationTests,
        UserPortalIntegrationTests,
    )
    for case in cases:
        case.database = database
    try:
        with block_real_smtp() as smtp_attempted:
            suite = unittest.TestSuite(
                unittest.defaultTestLoader.loadTestsFromTestCase(case)
                for case in cases
            )
            result = unittest.TextTestRunner(verbosity=2).run(suite)
        if smtp_attempted():
            print(SMTP_BLOCKED, file=sys.stderr)
            return 1
        return 0 if result.wasSuccessful() else 1
    finally:
        for case in cases:
            case.database = None


if __name__ == "__main__":
    raise SystemExit(main())
