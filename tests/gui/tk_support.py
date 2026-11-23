"""Hỗ trợ chờ widget và tự động trả lời hộp thoại Tkinter."""

import gc
from time import monotonic, sleep
import tkinter as tk
from tkinter import messagebox, ttk
import unittest
from unittest.mock import Mock, patch


def enter_text(entry: ttk.Entry, text: str) -> None:
    entry.delete(0, tk.END)
    entry.insert(0, text)


class TkGuiCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # Giải phóng các vòng tham chiếu Tkinter trên luồng chính.
        if gc.isenabled():
            gc.disable()
            cls.addClassCleanup(gc.enable)
        cls.addClassCleanup(gc.collect)

    def setUp(self) -> None:
        gc.collect()
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.callback_error = self.patch_mock(
            self.root, "report_callback_exception"
        )
        self.confirm = self.patch_mock(
            messagebox, "askyesno", return_value=True
        )
        self.info = self.patch_mock(messagebox, "showinfo")
        self.warning = self.patch_mock(messagebox, "showwarning")
        self.error = self.patch_mock(messagebox, "showerror")
        self.addCleanup(self.assert_callbacks_ok)

    def patch_mock(self, target, name: str, **kwargs) -> Mock:
        patcher = patch.object(target, name, **kwargs)
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock

    def assert_callbacks_ok(self) -> None:
        if self.callback_error.called:
            _, exc, traceback = self.callback_error.call_args.args
            raise exc.with_traceback(traceback)

    def wait_for(self, condition, description: str) -> None:
        deadline = monotonic() + 12
        while monotonic() < deadline:
            self.root.update()
            self.assert_callbacks_ok()
            if condition():
                return
            sleep(0.01)
        self.fail(f"Hết thời gian chờ: {description}")
