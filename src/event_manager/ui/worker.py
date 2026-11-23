"""Hỗ trợ thực thi tác vụ nền bất đồng bộ cho giao diện Tkinter."""

from __future__ import annotations

import queue
import threading
from typing import Any, Callable
import tkinter as tk


def run_async(
    widget: tk.Misc,
    task_func: Callable[[], Any],
    on_success: Callable[[Any], None],
    on_error: Callable[[Exception], None],
    poll_interval_ms: int = 40,
) -> None:
    """Thực thi tác vụ trong worker thread và gọi callback trên Tkinter main thread.

    Worker thread không bao giờ thao tác trực tiếp với các widget Tkinter.
    Kết quả hoặc ngoại lệ được đưa vào queue và kiểm tra định kỳ bằng after().
    """
    result_queue: queue.Queue[tuple[bool, Any]] = queue.Queue()

    def worker() -> None:
        try:
            result = task_func()
            result_queue.put((True, result))
        except Exception as exc:
            result_queue.put((False, exc))

    def poll_result() -> None:
        try:
            if not widget.winfo_exists():
                return
        except tk.TclError:
            return

        try:
            success, payload = result_queue.get_nowait()
        except queue.Empty:
            widget.after(poll_interval_ms, poll_result)
            return

        if success:
            on_success(payload)
        else:
            on_error(payload)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    widget.after(poll_interval_ms, poll_result)
