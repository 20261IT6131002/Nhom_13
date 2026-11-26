"""Kiểm tra các đường lỗi của runner mà không mở Tkinter hoặc MySQL."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import smtplib
import subprocess
import sys
import unittest
from unittest.mock import patch

import run_all_tests as runner


class AllTestsRunnerTests(unittest.TestCase):
    def run_suite(self, suite: unittest.TestSuite) -> tuple[int, str]:
        output = StringIO()
        with (
            patch.object(runner, "load_suite", return_value=suite),
            patch.object(sys, "path", sys.path.copy()),
            redirect_stdout(output),
            redirect_stderr(output),
        ):
            code = runner.run_suite("unit")
        return code, output.getvalue()

    def test_rejects_empty_required_suite(self) -> None:
        code, output = self.run_suite(unittest.TestSuite())
        self.assertEqual(code, 1)
        self.assertIn("TEST_COUNTS [0, 0, 0, 0]", output)

    def test_counts_a_pass_and_skip_but_rejects_required_suite(self) -> None:
        def skipped() -> None:
            raise unittest.SkipTest("Thiếu điều kiện kiểm thử")

        suite = unittest.TestSuite([
            unittest.FunctionTestCase(lambda: None),
            unittest.FunctionTestCase(skipped),
        ])
        code, output = self.run_suite(suite)
        self.assertEqual(code, 1)
        self.assertIn("TEST_COUNTS [1, 0, 0, 1]", output)

    def test_blocks_real_smtp_even_when_code_catches_the_error(self) -> None:
        from event_manager.smtp_sender import load_smtp_config

        def try_config() -> None:
            load_smtp_config(env_file="smtp-test-file-that-does-not-exist")

        for attempt in (
            try_config,
            lambda: smtplib.SMTP("smtp.example.invalid"),
            lambda: smtplib.SMTP_SSL("smtp.example.invalid"),
        ):
            with self.subTest(attempt=attempt):
                def attempt_and_catch() -> None:
                    try:
                        attempt()
                    except (AssertionError, OSError):
                        pass

                suite = unittest.TestSuite([
                    unittest.FunctionTestCase(attempt_and_catch),
                ])
                with (
                    patch.dict("os.environ", {}, clear=True),
                    patch("socket.create_connection") as socket_connect,
                ):
                    code, output = self.run_suite(suite)
                socket_connect.assert_not_called()
                self.assertEqual(code, 1)
                self.assertIn("Đã chặn SMTP thật", output)

    def test_rejects_child_without_summary(self) -> None:
        completed = subprocess.CompletedProcess([], 0, stdout="")
        with patch.object(runner.subprocess, "run", return_value=completed):
            counts, code, _ = runner.run_group("gui_mock", 1)
        self.assertIsNone(counts)
        self.assertEqual(code, 2)

    def test_timeout_is_reported_as_failure(self) -> None:
        timeout = subprocess.TimeoutExpired([], 1)
        with patch.object(runner.subprocess, "run", side_effect=timeout):
            counts, code, status = runner.run_group("gui_mock", 1)
        self.assertIsNone(counts)
        self.assertEqual(code, 124)
        self.assertIn("QUÁ THỜI GIAN", status)
