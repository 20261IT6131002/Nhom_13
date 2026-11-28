"""Đo worker, callback render và heartbeat bằng cửa sổ Tkinter thật."""

from contextlib import ExitStack
import gc
from threading import current_thread
from time import perf_counter, sleep
import tkinter as tk
from tkinter import messagebox, ttk
from unittest.mock import patch

from event_manager.ui.theme import setup_theme
from event_manager.ui.views import (
    account_view, attendee_view, dashboard_view, registration_view, user_portal,
)
from event_manager.ui.worker import run_async


MODULES = (account_view, attendee_view, dashboard_view, registration_view, user_portal)


def gui_bench(f, measures, services, accounts, admin, user, repeats):
    root = tk.Tk()
    root.geometry("1180x720")
    root.attributes("-alpha", 0)
    setup_theme(ttk.Style(root))
    problem = []
    work = []
    render = []
    active = set()
    heartbeat = []
    root.report_callback_exception = lambda kind, *_: problem.append(kind.__name__)
    last_tick = perf_counter()

    def tick():
        nonlocal last_tick, tick_id
        now = perf_counter()
        heartbeat.append(max(0, (now - last_tick) * 1000 - 20))
        last_tick = now
        tick_id = root.after(20, tick)

    tick_id = root.after(20, tick)

    def observe(widget, action, on_success, on_error, *args, **kwargs):
        def timed_task():
            active.add(current_thread())
            start = perf_counter()
            try:
                return action()
            finally:
                work.append((perf_counter() - start) * 1000)

        def timed_success(result):
            start = perf_counter()
            try:
                on_success(result)
            finally:
                render.append((perf_counter() - start) * 1000)

        def failed(error):
            problem.append(type(error).__name__)
            on_error(error)

        run_async(widget, timed_task, timed_success, failed, *args, **kwargs)

    def pump(ready):
        stop = perf_counter() + 20
        while perf_counter() < stop:
            root.update()
            if problem:
                raise RuntimeError("Worker hoặc callback Tkinter báo lỗi.")
            if ready():
                return
            sleep(.002)
        raise TimeoutError("Tkinter chưa hiển thị dữ liệu trong 20 giây.")

    def measured(name, action):
        for i in range(repeats + 1):
            root.update()
            work.clear()
            render.clear()
            active.clear()
            heartbeat.clear()
            nonlocal last_tick
            last_tick = perf_counter()
            start = perf_counter()
            outcome = "ok"
            try:
                action()
            except TimeoutError:
                outcome = "TimeoutError"
            except Exception:
                outcome = "GuiError"
            elapsed = (perf_counter() - start) * 1000
            if i or outcome != "ok":
                key = "gui." + name + (".warmup" if i == 0 else "")
                measures.record(key, elapsed, outcome)
                if outcome == "ok":
                    for scope, samples in (
                        ("worker", work), ("callback", render), ("heartbeat", heartbeat),
                    ):
                        for observation in samples:
                            measures.record(key + "." + scope, observation)
            problem.clear()
            for widget in root.winfo_children():
                widget.destroy()
            if active:
                pump(lambda: all(not thread.is_alive() for thread in tuple(active)))
        gc.collect()

    def dashboard():
        view = dashboard_view.DashboardView(
            root, services["dashboard_service"], services["event_service"],
        )
        view.pack(fill="both", expand=True)
        pump(lambda: not view._catalog_loading and view.refresh_button.instate(["!disabled"]))
        if len(view._events) != len(f.events):
            raise AssertionError("Danh sách sự kiện Dashboard chưa đủ.")

    def attendee(search=False):
        view = attendee_view.AttendeeView(root, services["attendee_service"])
        view.pack(fill="both", expand=True)
        pump(lambda: len(view._tree.get_children()) == len(f.attendees))
        if search:
            view._search_entry.insert(0, "att00000")
            view._btn_search.invoke()
            pump(lambda: len(view._tree.get_children()) == 1)

    def registrations(filtered=False, switch=False):
        view = registration_view.RegistrationView(
            root, services["registration_service"], services["event_service"],
            services["attendee_service"],
        )
        view.pack(fill="both", expand=True)
        if switch:
            view.destroy()
            attendee()
            return
        pump(lambda: len(view._tree.get_children()) == len(f.ids["registrations"]))
        if filtered:
            view._event_combo.set(f"[{f.events[5]}] {f.name('evt', 5)}")
            view._btn_search.invoke()
            pump(lambda: len(view._tree.get_children()) == 3)

    def account_list():
        view = account_view.AccountView(root, accounts, admin.account_id)
        view.pack(fill="both", expand=True)
        pump(lambda: len(view.tree.get_children()) == len(f.accounts))

    def user_shell():
        view = user_portal.UserHome(
            root, "User benchmark", lambda: None, lambda: None, lambda: None, user,
        )
        view.pack(fill="both", expand=True)
        pump(lambda: hasattr(view, "tree") and len(view.tree.get_children()) == 4)

    was_enabled = gc.isenabled()
    gc.disable()
    try:
        with ExitStack() as stack:
            for module in MODULES:
                stack.enter_context(patch.object(module, "run_async", observe))
            for name in ("showerror", "showinfo", "showwarning"):
                stack.enter_context(patch.object(messagebox, name, lambda *_a, **_k: None))
            for name, action in (
                ("dashboard", dashboard), ("attendees", attendee),
                ("attendee_search", lambda: attendee(search=True)),
                ("registrations", registrations),
                ("registration_filter", lambda: registrations(filtered=True)),
                ("accounts", account_list), ("user_home", user_shell),
                ("switch_during_io", lambda: registrations(switch=True)),
            ):
                measured(name, action)
    finally:
        root.after_cancel(tick_id)
        root.destroy()
        gc.collect()
        if was_enabled:
            gc.enable()
