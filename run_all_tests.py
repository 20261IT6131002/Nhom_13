"""Chạy toàn bộ kiểm thử hồi quy bắt buộc của ứng dụng."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic
from typing import Sequence
import unittest


ROOT = Path(__file__).resolve().parent
TESTS = ROOT / "tests"
GROUPS = {
    "unit": ("Unit test", 60),
    "integration": ("Integration MySQL", 120),
    "gui_components": ("GUI thành phần", 60),
    "gui_mock": ("GUI luồng thao tác (mock)", 60),
    "gui_mysql": ("GUI luồng thao tác (MySQL)", 120),
}
RESULT_PREFIX = "TEST_COUNTS "
COUNT_LABELS = ("Passed", "Failed", "Errors", "Skipped")
Counts = tuple[int, int, int, int]


class TestResult(unittest.TextTestResult):
    def __init__(self, stream, descriptions: bool, verbosity: int) -> None:
        super().__init__(stream, descriptions, verbosity)
        self.passed = 0

    def addSuccess(self, test: unittest.TestCase) -> None:
        super().addSuccess(test)
        self.passed += 1

    def counts(self) -> Counts:
        return (
            self.passed,
            len(self.failures),
            len(self.errors) + len(self.unexpectedSuccesses),
            len(self.skipped) + len(self.expectedFailures),
        )


def load_suite(group: str) -> unittest.TestSuite:
    loader = unittest.TestLoader()
    if group == "unit":
        names = [
            path.stem for path in sorted(TESTS.glob("test_*.py"))
            if path.stem not in {"test_ui_views", "test_auth_ui"}
        ]
        return loader.loadTestsFromNames(names)
    if group == "gui_components":
        return loader.loadTestsFromNames(("test_ui_views", "test_auth_ui"))
    if group == "gui_mock":
        return loader.loadTestsFromNames((
            "test_venues_gui.VenueWidgetTests",
            "test_events_gui.EventWidgetTests",
            "test_attendees_gui.AttendeeWidgetTests",
            "test_registrations_gui.RegistrationWidgetTests",
            "test_expenses_gui.ExpenseWidgetTests",
            "test_sponsorships_gui.SponsorshipWidgetTests",
            "test_email_gui.EmailWidgetTests",
            "test_dashboard_gui.DashboardWidgetTests",
            "test_accounts_gui.AccountWidgetTests",
            "test_user_portal_gui.UserPortalWidgetTests",
        ))

    from mysql_support import (
        TestDatabaseClient,
        TestDatabaseSafetyError,
        load_test_config,
    )

    database = TestDatabaseClient(load_test_config())
    if not database.inspect().has_expected_tables:
        raise TestDatabaseSafetyError("Database test chưa đúng schema 10 bảng.")
    if group == "integration":
        from test_accounts_mysql import AccountIntegrationTests
        from test_attendees_mysql import AttendeeIntegrationTests
        from test_dashboard_mysql import DashboardIntegrationTests
        from test_email_mysql import EmailIntegrationTests
        from test_events_mysql import EventIntegrationTests
        from test_expenses_mysql import ExpenseIntegrationTests
        from test_registrations_mysql import RegistrationIntegrationTests
        from test_sponsorships_mysql import SponsorshipIntegrationTests
        from test_user_portal_mysql import UserPortalIntegrationTests
        from test_venues_mysql import VenueIntegrationTests

        cases = (
            VenueIntegrationTests,
            EventIntegrationTests,
            AttendeeIntegrationTests,
            RegistrationIntegrationTests,
            ExpenseIntegrationTests,
            SponsorshipIntegrationTests,
            EmailIntegrationTests,
            DashboardIntegrationTests,
            AccountIntegrationTests,
            UserPortalIntegrationTests,
        )
    else:
        from test_accounts_gui import AccountMySQLGuiTests
        from test_authentication_e2e import AuthenticationMySQLE2ETests
        from test_attendees_gui import AttendeeMySQLGuiTests
        from test_dashboard_gui import DashboardMySQLGuiTests
        from test_email_gui import EmailMySQLGuiTests
        from test_events_gui import EventMySQLGuiTests
        from test_expenses_gui import ExpenseMySQLGuiTests
        from test_registrations_gui import RegistrationMySQLGuiTests
        from test_sponsorships_gui import SponsorshipMySQLGuiTests
        from test_user_portal_gui import UserPortalMySQLGuiTests
        from test_venues_gui import VenueMySQLGuiTests

        cases = (
            VenueMySQLGuiTests, EventMySQLGuiTests, AttendeeMySQLGuiTests,
            RegistrationMySQLGuiTests, ExpenseMySQLGuiTests,
            SponsorshipMySQLGuiTests, EmailMySQLGuiTests,
            DashboardMySQLGuiTests, AccountMySQLGuiTests,
            UserPortalMySQLGuiTests,
            AuthenticationMySQLE2ETests,
        )
    for test_case in cases:
        test_case.database = database
    return unittest.TestSuite(
        loader.loadTestsFromTestCase(case) for case in cases
    )


def run_suite(group: str) -> int:
    sys.path[:0] = [
        str(ROOT / "src"),
        str(TESTS),
        str(TESTS / "integration"),
        str(TESTS / "gui"),
    ]
    from event_manager.config import ConfigurationError
    from event_manager.database import DatabaseError
    from mysql_support import TestDatabaseSafetyError
    from smtp_safety import SMTP_BLOCKED, block_real_smtp

    with block_real_smtp() as smtp_attempted:
        try:
            suite = load_suite(group)
        except (
            ConfigurationError, DatabaseError, TestDatabaseSafetyError,
        ) as exc:
            print(f"Không chạy được nhóm bắt buộc: {exc}", file=sys.stderr)
            return 2
        expected = suite.countTestCases()
        result = unittest.TextTestRunner(
            verbosity=2, resultclass=TestResult,
        ).run(suite)
    counts = result.counts()
    print(RESULT_PREFIX + json.dumps(counts))
    if smtp_attempted():
        print(SMTP_BLOCKED, file=sys.stderr)
        return 1
    if expected and result.passed == expected and not any(counts[1:]):
        return 0
    if not expected or result.testsRun < expected:
        print(f"Nhóm bắt buộc chạy {result.testsRun}/{expected} test.")
    return 1


def run_group(
    group: str, timeout: int,
) -> tuple[Counts | None, int, str]:
    try:
        completed = subprocess.run(
            [sys.executable, "-X", "utf8", "-u", str(Path(__file__).resolve()),
             "--group", group],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        if exc.stdout:
            print(exc.stdout.decode("utf-8", errors="replace"), end="")
        return None, 124, f"QUÁ THỜI GIAN ({timeout} giây)"

    counts = None
    for line in completed.stdout.splitlines():
        if line.startswith(RESULT_PREFIX):
            counts = tuple(json.loads(line[len(RESULT_PREFIX):]))
        else:
            print(line)
    code = completed.returncode
    if counts is None:
        return None, code or 2, "THIẾU KẾT QUẢ"
    if code or not counts[0] or any(counts[1:]):
        return counts, code or 1, "KHÔNG ĐẠT"
    return counts, code, "ĐẠT"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", choices=GROUPS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    if args.group:
        return run_suite(args.group)

    start = monotonic()
    summaries = []
    for group, (name, timeout) in GROUPS.items():
        print(f"\n--- {name} ---", flush=True)
        group_start = monotonic()
        counts, code, status = run_group(group, timeout)
        elapsed = monotonic() - group_start
        summaries.append((name, counts, code, status, elapsed))

    print("\n--- Tổng hợp kiểm thử hồi quy ---")
    totals = [0] * len(COUNT_LABELS)
    for name, counts, code, status, elapsed in summaries:
        print(f"{name}: {status} | {elapsed:.2f} giây | mã nhóm {code}")
        if counts is not None:
            for index, count in enumerate(counts):
                totals[index] += count
            print("  " + format_counts(counts))
    code = int(any(summary[2] for summary in summaries))
    print("Tổng từ các nhóm có kết quả: " + format_counts(totals))
    print(f"Thời gian: {monotonic() - start:.2f} giây | Mã thoát: {code}")
    return code


def format_counts(counts: Sequence[int]) -> str:
    return " | ".join(
        f"{label}: {count}" for label, count in zip(COUNT_LABELS, counts)
    )


if __name__ == "__main__":
    raise SystemExit(main())
