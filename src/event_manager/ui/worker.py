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
    pending_poll: str | None = None

    def worker() -> None:
        try:
            result = task_func()
            result_queue.put((True, result))
        except Exception as exc:
            result_queue.put((False, exc))

    def cancel_poll(event: tk.Event) -> None:
        if event.widget is widget and pending_poll is not None:
            widget.after_cancel(pending_poll)

    def poll_result() -> None:
        nonlocal pending_poll
        pending_poll = None
        try:
            if not widget.winfo_exists():
                return
        except tk.TclError:
            return

        try:
            success, payload = result_queue.get_nowait()
        except queue.Empty:
            pending_poll = widget.after(poll_interval_ms, poll_result)
            return

        widget.unbind("<Destroy>", destroy_handler)
        if success:
            on_success(payload)
        else:
            on_error(payload)

    destroy_handler = widget.bind("<Destroy>", cancel_poll, add="+")
    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    pending_poll = widget.after(poll_interval_ms, poll_result)
