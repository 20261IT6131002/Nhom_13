"""Hỗ trợ thực thi tác vụ nền bất đồng bộ cho giao diện Tkinter."""

from __future__ import annotations

import queue
import threading
from typing import Any, Callable
import tkinter as tk
from tkinter import messagebox
from weakref import WeakKeyDictionary


_active_writes: WeakKeyDictionary[tk.Misc, set[threading.Thread]] = (
    WeakKeyDictionary()
)


def request_window_close(root: tk.Tk) -> None:
    """Giữ cửa sổ mở nếu thao tác ghi hoặc gửi vẫn đang chạy."""
    if any(thread.is_alive() for thread in _active_writes.get(root, ())):
        messagebox.showwarning(
            "Tác vụ đang xử lý",
            "Ứng dụng đang lưu dữ liệu hoặc gửi email. "
            "Hãy chờ tác vụ kết thúc rồi đóng lại cửa sổ.",
            parent=root,
        )
        return
    root.destroy()


def run_async(
    widget: tk.Misc,
    task_func: Callable[[], Any],
    on_success: Callable[[Any], None],
    on_error: Callable[[Exception], None],
    poll_interval_ms: int = 40,
    *,
    track_write: bool = False,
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
    if track_write:
        root = widget._root()
        active = {
            other for other in _active_writes.get(root, ()) if other.is_alive()
        }
        _active_writes[root] = active | {thread}
    thread.start()
    pending_poll = widget.after(poll_interval_ms, poll_result)
