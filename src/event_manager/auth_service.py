"""Xác thực tài khoản, quản lý phiên và các thao tác tài khoản."""

from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
import re
from secrets import token_urlsafe
from threading import Lock
from time import monotonic

from event_manager.account import (
    Account, AccountConflictError, AccountNotFoundError, AccountRole,
    AccountStateError, AccountValidationError, AuthenticationError, LoginSession,
    PermissionDeniedError, SessionExpiredError,
)
from event_manager.account_repository import (
    AccountCredentials, AccountRepository,
)
from event_manager.attendee import AttendeeInput, AttendeeValidationError
from event_manager.attendee_repository import AttendeeRepository
from event_manager.attendee_service import validate_attendee_input
from event_manager.database import DatabaseClient, DatabaseDuplicateError, DatabaseError
from event_manager.passwords import (
    DUMMY_HASH, FORMAT, hash_password, verify_password,
)
from event_manager.venue_service import MAX_UNSIGNED_INT


USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{2,49}", re.ASCII)
LOGIN_ERROR = "Thông tin đăng nhập không hợp lệ hoặc chưa thể đăng nhập."
SESSION_ERROR = "Phiên đã hết hiệu lực. Vui lòng đăng nhập lại."
SESSION_UNVERIFIED = "Không thể xác minh phiên. Vui lòng thử đăng nhập lại."
CONFLICT = (
    "Tên đăng nhập hoặc email chưa thể sử dụng. Hãy liên hệ Ban tổ chức."
)
IDLE_TIMEOUT = 30 * 60
SESSION_TIMEOUT = 8 * 60 * 60
FAILURE_WINDOW = 5 * 60
FAILURE_LIMIT = 5
RETRY_DELAY = 30
MAX_ATTEMPT_KEYS = 1024


class SessionVerificationError(DatabaseError):
    """Không đọc được trạng thái phiên từ MySQL."""


SESSION_ACCESS_ERRORS = (
    SessionExpiredError, PermissionDeniedError, SessionVerificationError,
)


@dataclass(slots=True)
class _Attempt:
    failures: deque[float] = field(default_factory=deque)
    retry_at: float = 0


@dataclass(slots=True)
class _Session:
    user_id: int
    role: AccountRole
    version: int
    started: float
    last_used: float

    def expired(self, now: float) -> bool:
        return (
            now - self.last_used >= IDLE_TIMEOUT
            or now - self.started >= SESSION_TIMEOUT
        )


def _validate_profile(
    full_name: str, email: str, phone: str | None,
) -> AttendeeInput:
    try:
        return validate_attendee_input(AttendeeInput(full_name, email, phone))
    except AttendeeValidationError as error:
        raise AccountValidationError(str(error)) from None


def _username(value: str) -> str:
    if not isinstance(value, str) or not value.isascii():
        raise AccountValidationError("Tên đăng nhập không đúng định dạng.")
    normalized = value.strip().lower()
    if not USERNAME.fullmatch(normalized):
        raise AccountValidationError("Tên đăng nhập không đúng định dạng.")
    return normalized


def _password(password: str, confirmation: str) -> str:
    if password != confirmation:
        raise AccountValidationError("Mật khẩu xác nhận không khớp.")
    return hash_password(password)


def _require_account(account: Account | None) -> Account:
    if account is None:
        raise AccountNotFoundError("Không tìm thấy tài khoản.")
    return account


def _matches(record: AccountCredentials | None, state: _Session) -> bool:
    return (
        record is not None and record.is_active
        and record.account_id == state.user_id and record.role == state.role
        and record.auth_version == state.version
    )


def _lock_admin_actions(repository: AccountRepository) -> None:
    if not repository.acquire_admin_lock():
        raise AccountConflictError("Đang xử lý tài khoản Admin. Hãy thử lại.")


class AuthService:
    def __init__(
        self, database: DatabaseClient, *,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._database = database
        self._clock = clock
        self._login_lock = Lock()
        self._session_lock = Lock()
        self._sessions: dict[str, _Session] = {}
        self._attempts: OrderedDict[int | str, _Attempt] = OrderedDict()

    def admin_exists(self) -> bool:
        """Cho biết bước bootstrap đã hoàn thành, không trả dữ liệu Admin."""
        with self._database.connection() as connection:
            return AccountRepository(connection).has_admin(for_update=False)

    def register(
        self, username: str, email: str, full_name: str,
        password: str, confirmation: str, *, phone: str | None = None,
    ) -> Account:
        username = _username(username)
        profile = _validate_profile(full_name, email, phone)
        password_hash = _password(password, confirmation)
        try:
            with self._database.transaction() as connection:
                attendees = AttendeeRepository(connection)
                attendee_id = attendees.create(profile)
                accounts = AccountRepository(connection)
                account_id = accounts.create(
                    username, profile.email, password_hash, role="user",
                    attendee_id=attendee_id, display_name=None,
                )
                return _require_account(accounts.get(account_id))
        except DatabaseDuplicateError:
            raise AccountConflictError(CONFLICT) from None

    def login(self, identifier: str, password: str) -> LoginSession:
        if not isinstance(identifier, str) or not isinstance(password, str):
            raise AuthenticationError(LOGIN_ERROR)
        identifier = identifier.strip()
        if not 1 <= len(identifier) <= 254 or len(password) > 128:
            raise AuthenticationError(LOGIN_ERROR)
        try:
            identifier.encode("utf-8")
        except UnicodeEncodeError:
            raise AuthenticationError(LOGIN_ERROR) from None

        with self._login_lock:
            return self._login(identifier, password)

    def _login(self, identifier: str, password: str) -> LoginSession:
        record = None
        username = identifier.lower()
        is_email = "@" in identifier
        if is_email or (identifier.isascii() and USERNAME.fullmatch(username)):
            with self._database.connection() as connection:
                record = AccountRepository(connection).find_login(
                    identifier if is_email else username,
                )
        key = record.account_id if record else identifier.casefold()
        now = self._clock()
        attempt = self._attempts.get(key)
        if attempt is not None and now < attempt.retry_at:
            raise AuthenticationError(LOGIN_ERROR)

        can_authenticate = (
            record is not None and record.is_active
            and FORMAT.fullmatch(record.password_hash) is not None
        )
        encoded = (
            record.password_hash if record is not None and can_authenticate
            else DUMMY_HASH
        )
        valid = verify_password(password, encoded)
        if not valid or not can_authenticate or record is None:
            self._record_failure(key)
            raise AuthenticationError(LOGIN_ERROR)

        now = self._clock()
        state = _Session(
            record.account_id, record.role, record.auth_version, now, now,
        )
        with self._database.connection() as connection:
            current = AccountRepository(connection).credentials(
                record.account_id
            )
        if not _matches(current, state):
            self._record_failure(key)
            raise AuthenticationError(LOGIN_ERROR)
        self._attempts.pop(key, None)
        token = token_urlsafe(32)
        with self._session_lock:
            self._sessions = {
                key: item for key, item in self._sessions.items()
                if not item.expired(now)
            }
            self._sessions[token] = state
        return LoginSession(token, state.user_id, state.role)

    def _record_failure(self, key: int | str) -> None:
        now = self._clock()
        attempt = self._attempts.setdefault(key, _Attempt())
        while attempt.failures and now - attempt.failures[0] >= FAILURE_WINDOW:
            attempt.failures.popleft()
        attempt.failures.append(now)
        if len(attempt.failures) >= FAILURE_LIMIT:
            attempt.retry_at = now + RETRY_DELAY
        self._attempts.move_to_end(key)
        if len(self._attempts) > MAX_ATTEMPT_KEYS:
            self._attempts.popitem(last=False)

    def _live_session(self, token: str) -> _Session:
        if not isinstance(token, str):
            raise SessionExpiredError(SESSION_ERROR)
        with self._session_lock:
            state = self._sessions.get(token)
            if state is not None and not state.expired(self._clock()):
                return state
            self._sessions.pop(token, None)
        raise SessionExpiredError(SESSION_ERROR)

    def _check_session(
        self, token: str, state: _Session, record: AccountCredentials | None,
        *, touch: bool = True,
    ) -> None:
        with self._session_lock:
            now = self._clock()
            if (
                self._sessions.get(token) is not state or state.expired(now)
                or not _matches(record, state)
            ):
                self._sessions.pop(token, None)
                raise SessionExpiredError(SESSION_ERROR)
            if touch:
                state.last_used = now

    def logout(self, token: str) -> None:
        if isinstance(token, str):
            with self._session_lock:
                self._sessions.pop(token, None)

    def require_session(
        self, token: str, *, role: AccountRole | None = None,
        touch: bool = True,
    ) -> Account:
        """Kiểm tra quyền. Dùng touch=False cho kiểm tra nền."""
        state = self._live_session(token)
        try:
            with self._database.connection() as connection:
                accounts = AccountRepository(connection)
                record = accounts.credentials(state.user_id)
                if role is not None and state.role != role:
                    self._check_session(token, state, record, touch=False)
                    raise PermissionDeniedError(
                        "Bạn không có quyền thực hiện thao tác."
                    )
                account = accounts.get(state.user_id) if _matches(
                    record, state,
                ) else None
        except DatabaseError:
            raise SessionVerificationError(SESSION_UNVERIFIED) from None
        self._check_session(token, state, record, touch=touch)
        if account is None:
            self.logout(token)
            raise SessionExpiredError(SESSION_ERROR)
        return account

    def update_profile(
        self, token: str, full_name: str, phone: str | None,
    ) -> Account:
        state = self._live_session(token)
        account = self.require_session(token)
        profile = _validate_profile(full_name, account.email, phone)
        with self._database.transaction() as connection:
            accounts = AccountRepository(connection)
            attendees = AttendeeRepository(connection)
            attendee_id = account.attendee_id
            if attendee_id is not None:
                attendees.get(attendee_id, for_update=True)
            record = accounts.credentials(account.account_id, for_update=True)
            self._check_session(token, state, record)
            if record is None or record.attendee_id != attendee_id:
                raise SessionExpiredError(SESSION_ERROR)
            if attendee_id is not None:
                attendees.update_profile(
                    attendee_id, profile.full_name, profile.phone,
                )
            elif profile.phone is not None:
                raise AccountValidationError(
                    "Tài khoản chưa có hồ sơ người tham dự để lưu điện thoại."
                )
            else:
                accounts.set_display_name(
                    account.account_id, profile.full_name,
                )
            return _require_account(accounts.get(account.account_id))

    def change_password(
        self, token: str, current_password: str,
        new_password: str, confirmation: str,
    ) -> None:
        state = self._live_session(token)
        with self._database.connection() as connection:
            record = AccountRepository(connection).credentials(state.user_id)
        self._check_session(token, state, record)
        if record is None or not verify_password(
            current_password, record.password_hash,
        ):
            raise AuthenticationError("Mật khẩu hiện tại không đúng.")
        encoded = _password(new_password, confirmation)
        with self._database.transaction() as connection:
            accounts = AccountRepository(connection)
            current = accounts.credentials(state.user_id, for_update=True)
            self._check_session(token, state, current)
            accounts.set_password(state.user_id, encoded)
        self._revoke_account(state.user_id, state.version)

    def _revoke_account(self, account_id: int, version: int) -> None:
        with self._session_lock:
            self._sessions = {
                token: state for token, state in self._sessions.items()
                if state.user_id != account_id or state.version > version
            }

    def list_accounts(
        self, token: str, *, search: str = "", role: AccountRole | None = None,
        is_active: bool | None = None,
    ) -> list[Account]:
        self.require_session(token, role="admin")
        if (
            not isinstance(search, str) or len(search) > 254
            or role not in (None, "admin", "user")
            or (is_active is not None and type(is_active) is not bool)
        ):
            raise AccountValidationError("Bộ lọc tài khoản không hợp lệ.")
        with self._database.connection() as connection:
            return AccountRepository(connection).list_accounts(
                search.strip(), role, is_active,
            )

    def get_account(self, token: str, account_id: int) -> Account:
        self.require_session(token, role="admin")
        _validate_id(account_id)
        with self._database.connection() as connection:
            accounts = AccountRepository(connection)
            return _require_account(accounts.get(account_id))

    def set_account_active(
        self, token: str, account_id: int, is_active: bool,
    ) -> Account:
        state = self._live_session(token)
        self.require_session(token, role="admin")
        _validate_id(account_id)
        if type(is_active) is not bool:
            raise AccountValidationError("Trạng thái tài khoản không hợp lệ.")
        if account_id == state.user_id and not is_active:
            raise AccountStateError(
                "Không thể tự khóa tài khoản của mình."
            )
        with self._database.transaction() as connection:
            accounts = AccountRepository(connection)
            _lock_admin_actions(accounts)
            actor = accounts.credentials(state.user_id, for_update=True)
            self._check_session(token, state, actor)
            target = accounts.credentials(account_id, for_update=True)
            if target is None:
                raise AccountNotFoundError("Không tìm thấy tài khoản.")
            if bool(target.is_active) != is_active:
                accounts.set_active(account_id, is_active)
                if (
                    not is_active and target.role == "admin"
                    and not accounts.has_admin(active_only=True)
                ):
                    raise AccountStateError(
                        "Cần ít nhất một Admin hoạt động."
                    )
            account = _require_account(accounts.get(account_id))
        if bool(target.is_active) != is_active:
            self._revoke_account(account_id, target.auth_version)
        return account


def _validate_id(account_id: int) -> None:
    if type(account_id) is not int or not 1 <= account_id <= MAX_UNSIGNED_INT:
        raise AccountValidationError("Mã tài khoản không hợp lệ.")


def bootstrap_first_admin(
    database: DatabaseClient, username: str, email: str, full_name: str,
    password: str, confirmation: str,
) -> Account:
    """Dành cho lệnh vận hành riêng, không gắn vào AuthService của ứng dụng."""
    username = _username(username)
    profile = _validate_profile(full_name, email, None)
    password_hash = _password(password, confirmation)
    try:
        with database.transaction() as connection:
            accounts = AccountRepository(connection)
            _lock_admin_actions(accounts)
            if accounts.has_admin():
                raise AccountConflictError("Hệ thống đã có tài khoản Admin.")
            account_id = accounts.create(
                username, profile.email, password_hash, role="admin",
                attendee_id=None, display_name=profile.full_name,
            )
            return _require_account(accounts.get(account_id))
    except DatabaseDuplicateError:
        raise AccountConflictError(CONFLICT) from None
