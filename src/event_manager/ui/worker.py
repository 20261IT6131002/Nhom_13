"""Hỗ trợ thực thi tác vụ nền bất đồng bộ cho giao diện Tkinter."""

from __future__ import annotations

import queue
import threading
from typing import Any, Callable
import tkinter as tk
from tkinter import messagebox
from weakref import WeakKeyDictionary

from event_manager.account import AccountStateError
from event_manager.auth_service import SESSION_ACCESS_ERRORS


_active_writes: WeakKeyDictionary[tk.Misc, set[threading.Thread]] = (
    WeakKeyDictionary()
)


def has_active_writes(root: tk.Tk) -> bool:
    return any(thread.is_alive() for thread in _active_writes.get(root, ()))


def _handle_session_error(widget: tk.Misc, error: Exception) -> bool:
    if not isinstance(error, SESSION_ACCESS_ERRORS) or isinstance(
        error, AccountStateError,
    ):
        return False
    while widget is not None:
        handler = getattr(widget, "on_session_error", None)
        if handler is not None:
            handler(error)
            return True
        widget = widget.master
    return False


def request_window_close(
    root: tk.Tk, before_close: Callable[[], None] | None = None,
) -> None:
    """Giữ cửa sổ mở nếu thao tác ghi hoặc gửi vẫn đang chạy."""
    if has_active_writes(root):
        messagebox.showwarning(
            "Tác vụ đang xử lý",
            "Ứng dụng đang lưu dữ liệu hoặc gửi email. "
            "Hãy chờ tác vụ kết thúc rồi đóng lại cửa sổ.",
            parent=root,
        )
        return
    if before_close is not None:
        before_close()
    root.destroy()


def run_async(
    widget: tk.Misc,
    task_func: Callable[[], Any],
    on_success: Callable[[Any], None],
    on_error: Callable[[Exception], None],
    poll_interval_ms: int = 40,
    *,
    track_write: bool = False,
    on_discard: Callable[[Any], None] | None = None,
) -> None:
    """Chạy tác vụ nền và gọi callback trên Tkinter main thread.

    Worker thread không bao giờ thao tác trực tiếp với các widget Tkinter.
    Kết quả hoặc ngoại lệ được đưa vào queue và kiểm tra định kỳ bằng after().
    on_discard có thể chạy trên worker và chỉ dùng để dọn kết quả không có UI.
    """
    result_queue: queue.Queue[tuple[bool, Any]] = queue.Queue()
    pending_poll: str | None = None
    result_lock = threading.Lock()
    cancelled = False

    def worker() -> None:
        try:
            outcome = (True, task_func())
        except Exception as exc:
            outcome = (False, exc.with_traceback(None))
        with result_lock:
            if not cancelled:
                result_queue.put(outcome)
                return
        discard(outcome)

    def discard(outcome: tuple[bool, Any]) -> None:
        if outcome[0] and on_discard is not None:
            on_discard(outcome[1])

    def cancel_poll(event: tk.Event) -> None:
        nonlocal cancelled
        if event.widget is not widget:
            return
        if pending_poll is not None:
            widget.after_cancel(pending_poll)
        with result_lock:
            cancelled = True
            try:
                outcome = result_queue.get_nowait()
            except queue.Empty:
                return
        discard(outcome)

    def poll_result() -> None:
        nonlocal pending_poll
        pending_poll = None
        try:
            if not widget.winfo_exists():
                return
        except tk.TclError:
            return

        if thread.is_alive():
            pending_poll = widget.after(poll_interval_ms, poll_result)
            return

        try:
            success, payload = result_queue.get_nowait()
        except queue.Empty:
            pending_poll = widget.after(poll_interval_ms, poll_result)
            return

        widget.unbind("<Destroy>", destroy_handler)
        if success:
            on_success(payload)
        elif not _handle_session_error(widget, payload):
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
