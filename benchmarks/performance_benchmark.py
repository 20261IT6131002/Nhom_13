"""Chạy benchmark trên MySQL test, tách biệt với runner hồi quy."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from importlib.metadata import version
import json
from math import ceil
import os
from pathlib import Path
import platform
from statistics import mean, median
import sys
from threading import Barrier
from time import perf_counter
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / path) for path in ("src", "tests", "tests/integration")]

from event_manager.auth_service import AuthService
from event_manager.authorization import ADMIN_SERVICES, AdminAccounts, _require_admin_call
from event_manager.dashboard import DashboardFilter
from event_manager.dashboard_service import DashboardService
from event_manager.email_service import EmailService
from event_manager.registration import RegistrationCapacityError, RegistrationDuplicateError
from event_manager.registration_service import RegistrationService
from event_manager.user_event_service import UserEventService
from fixtures import Fixture, SIZES, cleanup, counts
from mysql_support import TestDatabaseClient, TestDatabaseSafetyError, load_test_config
from smtp_safety import block_real_smtp


def percentile(values, fraction):
    return sorted(values)[ceil(len(values) * fraction) - 1] if values else None


class Measurements:
    def __init__(self):
        self.cases = {}

    def record(self, name, milliseconds, outcome="ok"):
        self.cases.setdefault(name, []).append({"ms": milliseconds, "outcome": outcome})

    def run(self, name, operation, repeats, *, warmup=3, prepare=lambda: None,
            verify=lambda _: None):
        for n in range(warmup + repeats):
            started = perf_counter()
            elapsed = None
            try:
                prepare()
                started = perf_counter()
                result = operation()
                elapsed = (perf_counter() - started) * 1000
                verify(result)
            except Exception as error:
                outcome = type(error).__name__
            else:
                outcome = "ok"
            if n < warmup:
                if outcome != "ok":
                    # Warm-up thất bại là lỗi kịch bản, vẫn ghi để điều tra.
                    self.record(name + ".warmup", elapsed, outcome)
            else:
                self.record(name, elapsed, outcome)

    def result(self):
        summary = {}
        for name, samples in self.cases.items():
            values = [x["ms"] for x in samples if x["outcome"] == "ok"]
            outcomes = [x["outcome"] for x in samples]
            timeout = sum("Timeout" in value for value in outcomes)
            summary[name] = {
                "passed": len(values), "errors": len(samples) - len(values) - timeout,
                "timeouts": timeout,
                "min_ms": min(values) if values else None,
                "max_ms": max(values) if values else None,
                "mean_ms": mean(values) if values else None,
                "p50_ms": median(values) if values else None,
                "p95_ms": percentile(values, .95),
            }
        return {"summary": summary, "samples": self.cases}


@contextmanager
def exclusive(database):
    with database.connection() as connection, closing(connection.cursor()) as cursor:
        cursor.execute("SELECT GET_LOCK(%s, 0)", ("event_management_test:perf",))
        if cursor.fetchone() != (1,):
            raise TestDatabaseSafetyError("Đang có benchmark khác trên database test.")
        try:
            yield
        finally:
            cursor.execute("SELECT RELEASE_LOCK(%s)", ("event_management_test:perf",))
            cursor.fetchone()


def protected_services(database, auth, token, anchor):
    result = {}
    for key, cls, methods in ADMIN_SERVICES:
        options = {"clock": lambda: anchor} if cls in (
            DashboardService, RegistrationService, EmailService,
        ) else {}
        service = cls(database, **options)
        result[key] = SimpleNamespace(**{
            name: _require_admin_call(auth, token, getattr(service, name))
            for name in methods
        })
    return result


def sql_bench(fixture, measures, repeats):
    plans = {}
    queries = {
        "registrations.all": (
            "SELECT registration_id,event_id,attendee_id,status,registered_at,"
            "check_in_at,notes,updated_at FROM registrations ORDER BY registered_at,registration_id", (),
        ),
        "registrations.event": (
            "SELECT registration_id,event_id,attendee_id,status,registered_at,"
            "check_in_at,notes,updated_at FROM registrations WHERE event_id=%s "
            "ORDER BY registered_at,registration_id", (fixture.events[8],),
        ),
        "attendees.all": (
            "SELECT attendee_id,full_name,email,phone,organization,notes,created_at,updated_at "
            "FROM attendees ORDER BY full_name,attendee_id", (),
        ),
        "attendees.search": (
            "SELECT attendee_id,full_name,email,phone,organization,notes,created_at,updated_at "
            "FROM attendees WHERE full_name LIKE %s OR email LIKE %s OR phone LIKE %s "
            "OR organization LIKE %s OR notes LIKE %s ORDER BY full_name,attendee_id",
            ("%att00000%",) * 5,
        ),
    }
    with fixture.database.connection() as conn, closing(conn.cursor()) as cur:
        for name, (query, args) in queries.items():
            cur.execute("EXPLAIN " + query, args)
            keys = [column[0] for column in cur.description]
            plans[name] = [dict(zip(keys, row)) for row in cur.fetchall()]

            def fetch():
                cur.execute(query, args)
                cur.fetchall()

            measures.run("sql." + name, fetch, repeats)
    return plans


def reads(f, measures, repeat, services, accounts, auth, user, token):
    s = lambda name: services[name + "_service"]
    d, e, r = s("dashboard"), s("event"), s("registration")
    v, a = s("venue"), s("attendee")
    ex, sp, mail = s("expense"), s("sponsorship"), s("email")
    event = f.events[8]
    future = f.events[0]
    date_filter = DashboardFilter(
        start_from=f.anchor.date(), start_to=(f.anchor + timedelta(days=45)).date(),
    )
    own = user.list_my_registrations()[0].registration_id

    def login(identifier):
        session = auth.login(identifier, f.password)
        return session.token

    cases = {
        "admin.dashboard.overview": d.get_overview,
        "admin.dashboard.charts": d.get_chart_data,
        "admin.dashboard.report": lambda: d.get_event_report(event),
        "admin.dashboard.event": lambda: d.get_overview(DashboardFilter(event_id=event)),
        "admin.dashboard.status": lambda: d.get_overview(DashboardFilter(status="scheduled")),
        "admin.dashboard.dates": lambda: d.get_overview(date_filter),
        "admin.venues.list": v.list_venues,
        "admin.venues.search": lambda: v.list_venues(search="venue00000"),
        "admin.venues.active": lambda: v.list_venues(is_active=True),
        "admin.venues.detail": lambda: v.get_venue(f.venues[0]),
        "admin.events.list": e.list_events,
        "admin.events.search": lambda: e.list_events(search="evt00000"),
        "admin.events.status": lambda: e.list_events(status="scheduled"),
        "admin.events.detail": lambda: e.get_event(event),
        "admin.events.availability": lambda: r.get_availability(event),
        "admin.attendees.list": a.list_attendees,
        "admin.attendees.name": lambda: a.list_attendees(search="att00000"),
        "admin.attendees.email": lambda: a.list_attendees(search=f.email(0)),
        "admin.attendees.detail": lambda: a.get_attendee(f.attendees[0]),
        "admin.registrations.list": r.list_registrations,
        "admin.registrations.event": lambda: r.list_registrations(event_id=event),
        "admin.registrations.status": lambda: r.list_registrations(status="attended"),
        "admin.expenses.list": ex.list_expenses,
        "admin.expenses.event": lambda: ex.list_expenses(event_id=event),
        "admin.expenses.total": lambda: ex.total_for_event(event),
        "admin.sponsors.list": s("sponsor").list_sponsors,
        "admin.sponsorships.list": sp.list_sponsorships,
        "admin.sponsorships.event": lambda: sp.list_sponsorships(event_id=event),
        "admin.sponsorships.total": lambda: sp.totals_for_event(event),
        "admin.email.recipients": lambda: mail.list_recipients(future, "invitation"),
        "admin.email.preview": lambda: mail.build_email(future, "invitation"),
        "admin.email.logs": mail.list_logs,
        "admin.email.filter": lambda: mail.list_logs(status="sent"),
        "admin.accounts.list": accounts.list_accounts,
        "admin.accounts.search": lambda: accounts.list_accounts(search="usr00000"),
        "admin.accounts.role": lambda: accounts.list_accounts(role="user"),
        "admin.accounts.active": lambda: accounts.list_accounts(is_active=False),
        "admin.accounts.detail": lambda: accounts.get_account(f.accounts[1]),
        "user.home": user.get_home,
        "user.events.list": user.list_public_events,
        "user.events.search": lambda: user.list_public_events("evt00000"),
        "user.events.dates": lambda: user.list_public_events(days=30),
        "user.events.detail": lambda: user.get_public_event(future),
        "user.registrations.list": user.list_my_registrations,
        "user.registrations.detail": lambda: user.get_my_registration(own),
        "auth.session": lambda: auth.require_session(token, role="user"),
        "auth.session.passive": lambda: auth.require_session(token, role="user", touch=False),
    }
    for name, call in cases.items():
        measures.run("service." + name, call, repeat)
    for name, identifier in (("username", f.name("usr", 0)), ("email", f.email(0))):
        measures.run("service.auth.login_" + name, lambda: login(identifier), repeat,
                     verify=auth.logout)


def writes(f, measures, repeat, registrations, user, auth):
    event, checkin = f.events[:2]
    attendee = f.attendees[0]
    reference = {}

    def query_statement(query, params, *, write=False):
        access = f.database.transaction if write else f.database.connection
        with access() as conn, closing(conn.cursor()) as cursor:
            cursor.execute(query, params)
            return [] if write else cursor.fetchall()

    def setup(target, state):
        query_statement(
            "DELETE FROM registrations WHERE event_id=%s AND attendee_id=%s",
            (target, attendee), write=True,
        )
        if state is not None:
            query_statement(
                "INSERT INTO registrations (event_id,attendee_id,status,registered_at) "
                "VALUES (%s,%s,%s,%s)", (target, attendee, state, f.anchor - timedelta(days=1)),
                write=True,
            )
            reference["id"], = query_statement(
                "SELECT registration_id FROM registrations WHERE event_id=%s AND attendee_id=%s",
                (target, attendee),
            )[0]

    def verify(result, target, status, preserve):
        identity = result if isinstance(result, int) else result.registration_id
        rows = query_statement(
            "SELECT registration_id,status,check_in_at FROM registrations "
            "WHERE event_id=%s AND attendee_id=%s", (target, attendee),
        )
        expected = f.anchor if status == "attended" else None
        if rows != [(identity, status, expected)] or (preserve and identity != reference["id"]):
            raise AssertionError("Kết quả ghi không khớp dữ liệu độc lập.")

    for name, target, before, status, operation in (
        ("admin.register", event, None, "registered", lambda: registrations.register(event, attendee)),
        ("admin.cancel", event, "registered", "cancelled", lambda: registrations.cancel_registration(reference["id"])),
        ("admin.reactivate", event, "cancelled", "registered", lambda: registrations.reactivate_registration(reference["id"])),
        ("admin.check_in", checkin, "registered", "attended", lambda: registrations.check_in(checkin, attendee)),
        ("user.register", event, None, "registered", lambda: user.register_for_event(event)),
        ("user.cancel", event, "registered", "cancelled", lambda: user.cancel_my_registration(reference["id"])),
        ("user.reactivate", event, "cancelled", "registered", lambda: user.register_for_event(event)),
    ):
        measures.run("service." + name, operation, repeat, warmup=0,
                     prepare=lambda: setup(target, before),
                     verify=lambda result: verify(result, target, status, before is not None))
    setup(event, None)
    setup(checkin, None)

    username = f.prefix + "signup"
    email = username + "@example.invalid"

    def verify_signup(account):
        if query_statement(
            "SELECT a.role FROM accounts a JOIN attendees t USING(attendee_id) "
            "WHERE a.username=%s AND t.email=%s", (username, email),
        ) != [("user",)]:
            raise AssertionError("Tài khoản ghi không khớp.")
        query_statement("DELETE FROM accounts WHERE account_id=%s", (account.account_id,), write=True)
        query_statement("DELETE FROM attendees WHERE attendee_id=%s", (account.attendee_id,), write=True)

    measures.run("service.auth.signup", lambda: auth.register(
        username, email, username, f.password, f.password,
    ), repeat, warmup=0, verify=verify_signup)
    password = f.password
    session = None
    alternate = f.password + "!"

    def prepare_password():
        nonlocal session
        session = auth.login(f.name("usr", 1), password)

    def change_password():
        new = alternate if password == f.password else f.password
        auth.change_password(session.token, password, new, new)

    def verify_password_change(_):
        nonlocal password
        password = alternate if password == f.password else f.password
        verified = auth.login(f.name("usr", 1), password)
        auth.logout(verified.token)
        if query_statement(
            "SELECT auth_version FROM accounts WHERE username=%s", (f.name("usr", 1),),
        ) != [(verify_password_change.version + 1,)]:
            raise AssertionError("Phiên bản xác thực chưa tăng.")
        verify_password_change.version += 1

    verify_password_change.version = 1
    measures.run("service.auth.change_password", change_password, repeat, warmup=0,
                 prepare=prepare_password, verify=verify_password_change)


def concurrency(f, services):
    records = []
    regs = services["registration_service"]
    for workers in (2, 5, 10):
        for name, index in (("read", 8), ("room", 3), ("last_seat", 2), ("same_pair", 4)):
            event = f.events[index]
            if name != "read":
                with f.database.transaction() as conn, closing(conn.cursor()) as cur:
                    cur.execute("DELETE FROM registrations WHERE event_id=%s", (event,))
            barrier = Barrier(workers, timeout=12)

            def task(i):
                barrier.wait()
                start = perf_counter()
                try:
                    if name == "read":
                        services["event_service"].get_event(event)
                    else:
                        regs.register(event, f.attendees[0 if name == "same_pair" else i])
                except (RegistrationCapacityError, RegistrationDuplicateError):
                    outcome = "business_rejection"
                except Exception as error:
                    outcome = type(error).__name__
                else:
                    outcome = "ok"
                return {"ms": (perf_counter() - start) * 1000, "outcome": outcome}

            start = perf_counter()
            with ThreadPoolExecutor(max_workers=workers) as pool:
                samples = list(pool.map(task, range(workers)))
            elapsed = perf_counter() - start
            passed = sum(row["outcome"] == "ok" for row in samples)
            denied = sum(row["outcome"] == "business_rejection" for row in samples)
            expected = workers if name in ("read", "room") else 1
            row_count = None
            if name != "read":
                with f.database.connection() as conn, closing(conn.cursor()) as cur:
                    cur.execute("SELECT COUNT(*) FROM registrations WHERE event_id=%s", (event,))
                    row_count = cur.fetchone()[0]
            records.append({
                "case": name, "workers": workers, "elapsed_ms": elapsed * 1000,
                "throughput_per_s": workers / elapsed,
                "p95_ms": percentile([row["ms"] for row in samples], .95),
                "success": passed, "business_rejections": denied,
                "errors": workers - passed - denied, "rows": row_count,
                "expected": expected, "samples": samples,
                "verified": passed == expected and (row_count is None or row_count == expected),
            })
    return records


def run_scale(f, args):
    start = perf_counter()
    actual = f.seed()
    setup_ms = (perf_counter() - start) * 1000
    auth = AuthService(f.database)
    admin = auth.login(f.prefix + "admin", f.password)
    member = auth.login(f.name("usr", 0), f.password)
    services = protected_services(f.database, auth, admin.token, f.anchor)
    accounts = AdminAccounts(auth, admin.token)
    user = UserEventService(f.database, auth, member.token, clock=lambda: f.anchor)
    measures = Measurements()
    plans = {}
    races = []
    if not args.gui_only:
        plans = sql_bench(f, measures, args.reads)
        reads(f, measures, args.reads, services, accounts, auth, user, member.token)
    if args.gui:
        from desktop import gui_bench
        admin_account = auth.require_session(admin.token, role="admin", touch=False)
        gui_bench(f, measures, services, accounts, admin_account, user, args.gui)
    if not args.gui_only:
        writes(f, measures, args.writes, services["registration_service"], user, auth)
        races = concurrency(f, services)
    return {"counts": actual, "seed_ms": setup_ms, "explain": plans,
            "measurements": measures.result(), "concurrency": races}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--run", action="store_true")
    mode.add_argument("--cleanup", metavar="RUN_ID")
    parser.add_argument("--size", choices=(*SIZES, "all"), default="all")
    parser.add_argument("--seed", type=int, default=1302)
    parser.add_argument("--anchor", type=datetime.fromisoformat, default=datetime(2035, 4, 12, 8))
    parser.add_argument("--reads", type=int, default=30)
    parser.add_argument("--writes", type=int, default=6)
    parser.add_argument("--gui", type=int, default=5)
    parser.add_argument("--gui-only", action="store_true",
                        help="Chỉ đo GUI với cùng fixture để so sánh thay đổi render.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 1 <= args.reads <= 200 or not 1 <= args.writes <= 30 or not 0 <= args.gui <= 30:
        parser.error("Số lượt đo ngoài giới hạn.")
    if args.anchor.tzinfo is not None or args.anchor.microsecond:
        parser.error("Anchor dùng giờ Việt Nam không kèm múi giờ, chính xác đến giây.")
    if args.gui_only and (not args.run or args.gui == 0):
        parser.error("--gui-only yêu cầu --run và ít nhất một mẫu GUI.")
    if args.run and (args.output is None or args.output.exists()):
        parser.error("Chỉ định đường dẫn --output mới để bảo toàn số liệu cũ.")
    database = TestDatabaseClient(load_test_config())
    info = database.inspect()
    if not info.has_expected_tables:
        raise TestDatabaseSafetyError("Schema test chưa đúng.")
    with exclusive(database), block_real_smtp() as smtp_attempted:
        if args.cleanup:
            print(json.dumps(cleanup(database, args.cleanup), ensure_ascii=False))
            return 0
        if any(counts(database).values()):
            raise TestDatabaseSafetyError("Database test không trống.")
        if args.check:
            print("Preflight đạt: event_management_test, event_test, 10 bảng trống.")
            return 0
        results = {
            "environment": {
                "platform": platform.platform(), "processor": platform.processor(),
                "logical_cpu": os.cpu_count(), "python": platform.python_version(),
                "mysql": info.server_version, "driver": version("mysql-connector-python"),
                "database": info.database_name, "connection_timeout_s": 5,
            },
            "seed": args.seed, "anchor": args.anchor.isoformat(), "reads": args.reads,
            "writes": args.writes, "gui": args.gui, "gui_only": args.gui_only, "scales": {},
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(results, out, ensure_ascii=False, indent=2)
        for size in SIZES if args.size == "all" else (args.size,):
            f = Fixture(database, size, args.seed, args.anchor)
            print(f"{size}: run_id={f.run_id}", flush=True)
            try:
                data = run_scale(f, args)
            finally:
                removed = cleanup(database, f.run_id)
                if any(counts(database).values()):
                    raise TestDatabaseSafetyError("Database test chưa sạch sau cleanup.")
                print(f"{size}: 10 bảng test đã sạch.", flush=True)
            data["removed"] = removed
            results["scales"][size] = data
            args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str),
                                   encoding="utf-8")
            if smtp_attempted():
                raise TestDatabaseSafetyError("Phát hiện yêu cầu SMTP thật.")
        if any(
            any(row["errors"] or row["timeouts"] for row in scale["measurements"]["summary"].values())
            or any(not row["verified"] or row["errors"] for row in scale["concurrency"])
            for scale in results["scales"].values()
        ):
            return 1
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        # Không ghi exception của connector có thể kèm giá trị truy vấn.
        print(f"Benchmark dừng: {type(error).__name__}", file=sys.stderr)
        raise SystemExit(1) from None
