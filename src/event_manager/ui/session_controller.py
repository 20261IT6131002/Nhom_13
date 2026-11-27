"""Điều phối màn hình xác thực và các tác vụ thuộc phiên Tkinter."""

from collections.abc import Callable
from time import monotonic
import tkinter as tk
from tkinter import messagebox, ttk

from event_manager.account import (
    Account, AccountConflictError, AccountNotFoundError,
    AccountValidationError, AuthenticationError, LoginSession,
    PermissionDeniedError, SessionExpiredError,
)
from event_manager.auth_service import AuthService, LOGIN_ERROR, SESSION_UNVERIFIED
from event_manager.config import ConfigurationError
from event_manager.database import DatabaseClient
from event_manager.ui.theme import setup_theme
from event_manager.ui.views.auth_view import (
    AccountForm, PASSWORD_POLICY, ROLE_LABELS,
)
from event_manager.ui.views.user_portal import UserHome
from event_manager.ui.worker import (
    has_active_writes, request_window_close, run_async,
)
from event_manager.user_event_service import UserEventService


SESSION_CHECK_MS = 30_000
SESSION_ENDED = "Phiên đã hết hiệu lực. Vui lòng đăng nhập lại."
ACCOUNT_SCHEMA_MISSING = (
    "Cơ sở dữ liệu chưa có bảng tài khoản. Hãy nhờ quản trị viên "
    "chuẩn bị schema rồi thử lại."
)
ADMIN_MISSING = (
    "Chưa khởi tạo Admin. Hãy liên hệ người vận hành nếu cần quyền quản trị."
)
CONFIG_MISSING = "Cấu hình MySQL chưa đầy đủ. Hãy kiểm tra rồi thử lại."
SESSION_ERRORS = (
    SessionExpiredError, PermissionDeniedError, AccountNotFoundError,
)


class SessionController:
    def __init__(
        self, root: tk.Tk, connect: Callable[[], DatabaseClient],
        make_admin: Callable[..., ttk.Frame],
    ) -> None:
        self.root = root
        self.connect = connect
        self.make_admin = make_admin
        self.database: DatabaseClient | None = None
        self.auth: AuthService | None = None
        self.session: LoginSession | None = None
        self.account: Account | None = None
        self.screen: ttk.Frame | None = None
        self.page = ""
        self.admin_notice = ""
        self.login_pending = False
        self.navigation_pending = False
        self.session_job: str | None = None
        self.next_activity_check = 0.0
        setup_theme(ttk.Style(root))
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Destroy>", self._on_destroy, add="+")
        root.bind("<KeyPress>", self._note_activity, add="+")
        root.bind("<ButtonRelease-1>", self._note_activity, add="+")
        self.show_login()
        self._submit_login()

    def _show(self, name: str, view: ttk.Frame) -> None:
        if self.screen is not None:
            if isinstance(self.screen, AccountForm):
                self.screen.clear_secrets()
            self.screen.destroy()
        self.screen = view
        self.page = name
        view.pack(fill=tk.BOTH, expand=True)
        if isinstance(view, AccountForm):
            view.focus_first()

    def _prepare(self, form: AccountForm) -> None:
        if form.busy:
            return
        form.clear_secrets()
        form.set_busy(True, "Đang kiểm tra cơ sở dữ liệu…")
        connect = self.connect

        def task() -> tuple[DatabaseClient, AuthService, bool] | str:
            try:
                database = connect()
            except ConfigurationError:
                return CONFIG_MISSING
            info = database.inspect()
            if "accounts" in info.missing_tables:
                return ACCOUNT_SCHEMA_MISSING
            if not info.has_expected_tables:
                return "Schema chưa đầy đủ. Hãy kiểm tra cấu hình MySQL."
            auth = AuthService(database)
            return database, auth, auth.admin_exists()

        def ready(
            result: tuple[DatabaseClient, AuthService, bool] | str,
        ) -> None:
            if isinstance(result, str):
                unavailable(result)
                return
            self.database, self.auth, has_admin = result
            self.admin_notice = "" if has_admin else ADMIN_MISSING
            self.show_login()

        def unavailable(text: str) -> None:
            form.set_busy(False)
            form.back_button.state(["disabled"])
            form.set_message(text, error=True)

        run_async(
            form, task, ready,
            lambda _: unavailable(
                "Không thể kết nối MySQL. Hãy kiểm tra cấu hình rồi thử lại."
            ),
        )

    def show_login(self, identifier: str = "", notice: str = "") -> None:
        if self.session is not None:
            return
        action = "Đăng nhập" if self.auth else "Thử lại kết nối"
        form = AccountForm(
            self.root, "Đăng nhập", "Dùng tài khoản để truy cập hệ thống.",
            (("identifier", "Tên đăng nhập hoặc email"),
             ("password", "Mật khẩu")),
            action, self._submit_login, "Đăng ký ngay", self.show_registration,
            secret_fields=("password",), values={"identifier": identifier},
            back_while_busy=self.auth is not None,
        )
        self._show("login", form)
        if self.login_pending:
            form.set_busy(True, "Đang kết thúc lần đăng nhập trước…")
        elif notice or self.admin_notice:
            form.set_message(notice or self.admin_notice)

    def _submit_login(self) -> None:
        form = self._current_form("login")
        if form is None:
            return
        auth = self.auth
        if auth is None:
            self._prepare(form)
            return
        if self.login_pending:
            return
        identifier = form.entries["identifier"].get().strip()
        password = form.entries["password"].get()
        if not identifier or not password:
            form.set_message("Hãy nhập tên đăng nhập và mật khẩu.", error=True)
            return
        form.clear_secrets()
        form.set_busy(True, "Đang xác thực…")
        self.login_pending = True

        def task() -> tuple[LoginSession, Account]:
            session = auth.login(identifier, password)
            try:
                account = auth.require_session(
                    session.token, role=session.role,
                )
                if (
                    account.account_id != session.user_id
                    or account.role != session.role
                    or account.role not in ROLE_LABELS
                ):
                    raise PermissionDeniedError(SESSION_ENDED)
                return session, account
            except Exception:
                auth.logout(session.token)
                raise

        def discard(result: tuple[LoginSession, Account]) -> None:
            auth.logout(result[0].token)

        def release() -> bool:
            self.login_pending = False
            if self.screen is form:
                form.set_busy(False)
                return True
            if self.page == "login":
                self.screen.set_busy(False)
                self.screen.set_message(self.admin_notice)
            return False

        def ready(result: tuple[LoginSession, Account]) -> None:
            if not release():
                discard(result)
                return
            self.session, self.account = result
            self.next_activity_check = monotonic() + SESSION_CHECK_MS / 1000
            self._show_home(self.account)
            self._schedule_check()

        def failed(error: Exception) -> None:
            if release():
                message = self._safe_error(error, "đăng nhập")
                form.set_message(message, error=True)
                form.entries["password"].focus_set()

        run_async(self.root, task, ready, failed, on_discard=discard)

    def show_registration(self) -> None:
        if self.session is not None or self.auth is None:
            return
        form = AccountForm(
            self.root, "Tạo tài khoản", PASSWORD_POLICY,
            (
                ("full_name", "Họ và tên"), ("username", "Tên đăng nhập"),
                ("email", "Email"),
                ("phone", "Số điện thoại (không bắt buộc)"),
                ("password", "Mật khẩu"),
                ("confirmation", "Xác nhận mật khẩu"),
            ),
            "Đăng ký tài khoản", self._register, "Quay lại đăng nhập",
            self.show_login, secret_fields=("password", "confirmation"),
        )
        self._show("registration", form)

    def _register(self) -> None:
        form = self._current_form("registration")
        auth = self.auth
        if form is None or auth is None:
            return
        fields = {key: widget.get() for key, widget in form.entries.items()}
        required = ("full_name", "username", "email")
        if not all(fields[key].strip() for key in required):
            form.set_message(
                "Hãy nhập họ tên, tên đăng nhập và email.", error=True,
            )
            return
        if not self._valid_new_password(
            form, fields["password"], fields["confirmation"],
        ):
            return
        form.clear_secrets()
        form.set_busy(True, "Đang tạo tài khoản…")
        run_async(
            form, lambda: auth.register(**fields),
            lambda account: self.show_login(
                account.username, "Đã tạo tài khoản. Bạn có thể đăng nhập.",
            ),
            lambda error: self._form_failed(form, error, "tạo tài khoản"),
            track_write=True,
        )

    def _show_home(self, account: Account) -> None:
        self.account = account
        session = self.session
        assert session is not None and self.auth is not None
        assert self.database is not None

        def session_failed(error: Exception) -> None:
            if self.session is session and self.screen is view:
                self._end_session(self._session_error(error))

        if account.role == "admin":
            def authorize(go: Callable[[], None]) -> None:
                if self.session is session and self.screen is view:
                    self._navigate(lambda _: go())

            view = self.make_admin(
                self.root, self.database, account=account,
                auth=self.auth, session_token=session.token,
                on_profile=self.open_profile, on_logout=self.logout,
                authorize_navigation=authorize,
                on_session_error=session_failed,
            )
            self._show("admin", view)
        else:
            service = UserEventService(self.database, self.auth, session.token)
            view = UserHome(
                self.root, account.full_name, self.open_profile,
                self.open_password, self.logout, service,
                on_session_error=session_failed,
            )
            self._show("user", view)

    def _navigate(self, show: Callable[[Account], None]) -> None:
        auth, session, page = self.auth, self.session, self.screen
        if auth is None or session is None or self.navigation_pending:
            return
        self.navigation_pending = True

        def ready(account: Account) -> None:
            if self.session is session:
                self.navigation_pending = False
                if self.screen is page:
                    if (
                        account.account_id == session.user_id
                        and account.role == session.role
                    ):
                        show(account)
                    else:
                        self._end_session(SESSION_ENDED)

        def failed(error: Exception) -> None:
            if self.session is session:
                self.navigation_pending = False
                self._end_session(self._session_error(error))

        run_async(
            self.root,
            lambda: auth.require_session(session.token, role=session.role),
            ready, failed,
        )

    def open_profile(self) -> None:
        self._navigate(self._show_profile)

    def _show_profile(self, account: Account) -> None:
        self.account = account
        fields = (
            ("username", "Tên đăng nhập"), ("email", "Email"),
            ("role", "Vai trò"), ("full_name", "Họ và tên"),
        )
        values = {
            "username": account.username, "email": account.email,
            "role": ROLE_LABELS[account.role], "full_name": account.full_name,
        }
        if account.attendee_id is not None:
            fields += (("phone", "Số điện thoại"),)
            values["phone"] = account.phone or ""
        form = AccountForm(
            self.root, "Tài khoản cá nhân", "Quản lý thông tin hồ sơ của bạn.",
            fields, "Lưu thông tin", self._save_profile, "Quay lại",
            lambda: self._navigate(self._show_home), values=values,
            readonly=("username", "email", "role"),
        )
        form.password_button = ttk.Button(
            form.form, text="Đổi mật khẩu", command=self.open_password,
            style="Outline.TButton",
        )
        form.password_button.pack(anchor="center", pady=(6, 0))
        self._show("profile", form)

    def _save_profile(self) -> None:
        form = self._current_form("profile")
        auth, session = self.auth, self.session
        if form is None or auth is None or session is None:
            return
        name = form.entries["full_name"].get()
        phone_entry = form.entries.get("phone")
        phone = phone_entry.get() if phone_entry is not None else None
        if not name.strip():
            form.set_message("Hãy nhập họ và tên.", error=True)
            return
        form.set_busy(True, "Đang lưu hồ sơ…")
        form.password_button.state(["disabled"])

        def ready(account: Account) -> None:
            if self.session is session and self.screen is form:
                self._show_profile(account)
                self.screen.set_message("Đã cập nhật thông tin cá nhân.")

        def failed(error: Exception) -> None:
            form.password_button.state(["!disabled"])
            self._form_failed(form, error, "lưu hồ sơ")

        run_async(
            form, lambda: auth.update_profile(session.token, name, phone),
            ready, failed, track_write=True,
        )

    def open_password(self) -> None:
        if self.page == "profile" and self.screen.busy:
            return
        self._navigate(self._show_password)

    def _show_password(self, _account: Account) -> None:
        form = AccountForm(
            self.root, "Đổi mật khẩu", PASSWORD_POLICY,
            (("current", "Mật khẩu hiện tại"), ("new", "Mật khẩu mới"),
             ("confirmation", "Xác nhận mật khẩu mới")),
            "Cập nhật mật khẩu", self._change_password,
            "Quay lại tài khoản", self.open_profile,
            secret_fields=("current", "new", "confirmation"),
        )
        self._show("password", form)

    def _change_password(self) -> None:
        form = self._current_form("password")
        auth, session = self.auth, self.session
        if form is None or auth is None or session is None:
            return
        current = form.entries["current"].get()
        new = form.entries["new"].get()
        confirmation = form.entries["confirmation"].get()
        if not current:
            form.set_message("Hãy nhập mật khẩu hiện tại.", error=True)
            return
        if not self._valid_new_password(form, new, confirmation):
            return
        form.clear_secrets()
        form.set_busy(True, "Đang đổi mật khẩu…")
        def task() -> None:
            auth.change_password(session.token, current, new, confirmation)

        run_async(
            form, task,
            lambda _: self._end_session("Đã đổi mật khẩu. Hãy đăng nhập lại."),
            lambda error: self._form_failed(form, error, "đổi mật khẩu"),
            track_write=True,
        )

    def _current_form(self, name: str) -> AccountForm | None:
        if self.page == name and isinstance(self.screen, AccountForm):
            if not self.screen.busy:
                return self.screen
        return None

    @staticmethod
    def _valid_new_password(
        form: AccountForm, new: str, confirmation: str,
    ) -> bool:
        if not 15 <= len(new) <= 128:
            form.set_message(PASSWORD_POLICY, error=True)
            return False
        if new != confirmation:
            form.set_message("Mật khẩu xác nhận không khớp.", error=True)
            return False
        return True

    @staticmethod
    def _safe_error(error: Exception, action: str) -> str:
        if action == "đăng nhập" and isinstance(
            error, (AuthenticationError, *SESSION_ERRORS),
        ):
            return LOGIN_ERROR
        if isinstance(error, AuthenticationError):
            return "Mật khẩu hiện tại không đúng."
        if isinstance(error, (AccountConflictError, AccountValidationError)):
            return str(error)
        return f"Không thể {action}. Hãy kiểm tra kết nối rồi thử lại."

    @staticmethod
    def _session_error(error: Exception) -> str:
        if isinstance(error, SESSION_ERRORS):
            return SESSION_ENDED
        return SESSION_UNVERIFIED

    def _form_failed(
        self, form: AccountForm, error: Exception, action: str,
    ) -> None:
        if isinstance(error, SESSION_ERRORS):
            self._end_session(self._session_error(error))
        else:
            form.set_busy(False)
            form.set_message(self._safe_error(error, action), error=True)

    def _schedule_check(self) -> None:
        self.session_job = self.root.after(SESSION_CHECK_MS, self._check)

    def _check(self) -> None:
        self.session_job = None
        self._verify_session(touch=False)

    def _note_activity(self, _event: tk.Event) -> None:
        now = monotonic()
        if self.session is not None and now >= self.next_activity_check:
            self.next_activity_check = now + SESSION_CHECK_MS / 1000
            self._verify_session(touch=True)

    def _verify_session(self, *, touch: bool) -> None:
        auth, session = self.auth, self.session
        if auth is None or session is None:
            return

        def ready(_account: Account) -> None:
            if self.session is session and not touch:
                self._schedule_check()

        def failed(error: Exception) -> None:
            if self.session is not session:
                return
            # Sau commit, backend thu hồi token trước khi widget nhận kết quả.
            if self.page == "password" and self.screen.busy:
                if not touch:
                    self._schedule_check()
            else:
                self._end_session(self._session_error(error))

        run_async(
            self.root, lambda: auth.require_session(
                session.token, role=session.role, touch=touch,
            ),
            ready, failed,
        )

    def logout(self) -> None:
        if self.session is None:
            return
        if has_active_writes(self.root):
            messagebox.showwarning(
                "Tác vụ đang xử lý",
                "Hãy chờ lưu dữ liệu hoặc gửi email xong rồi đăng xuất.",
                parent=self.root,
            )
            return
        self._end_session("Bạn đã đăng xuất.")

    def _end_session(self, notice: str) -> None:
        self._forget_session()
        self.show_login(notice=notice)

    def _forget_session(self) -> None:
        if self.session_job is not None:
            self.root.after_cancel(self.session_job)
            self.session_job = None
        if self.session is not None and self.auth is not None:
            self.auth.logout(self.session.token)
        self.session = None
        self.account = None
        self.navigation_pending = False

    def _on_destroy(self, event: tk.Event) -> None:
        if event.widget is self.root:
            self._forget_session()

    def close(self) -> None:
        request_window_close(self.root, self._forget_session)
