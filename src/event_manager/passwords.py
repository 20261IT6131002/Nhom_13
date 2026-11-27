"""Băm và kiểm tra mật khẩu bằng thư viện chuẩn."""

from hashlib import pbkdf2_hmac
from hmac import compare_digest
import re
from secrets import token_bytes

from event_manager.account import AccountValidationError


ITERATIONS = 600_000
FORMAT = re.compile(
    rf"pbkdf2_sha256\${ITERATIONS}\$([0-9a-f]{{32}})\$([0-9a-f]{{64}})"
)
DUMMY_HASH = f"pbkdf2_sha256${ITERATIONS}${'0' * 32}${'0' * 64}"


def _encode(password: str) -> bytes | None:
    if not isinstance(password, str) or len(password) > 128:
        return None
    try:
        return password.encode("utf-8")
    except UnicodeEncodeError:
        return None


def hash_password(password: str) -> str:
    raw = _encode(password)
    if raw is None or len(password) < 15:
        raise AccountValidationError(
            "Mật khẩu phải có từ 15 đến 128 ký tự Unicode hợp lệ."
        )
    salt = token_bytes(16)
    digest = pbkdf2_hmac("sha256", raw, salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    raw = _encode(password)
    match = FORMAT.fullmatch(encoded) if isinstance(encoded, str) else None
    if raw is None or match is None:
        return False
    salt, expected = map(bytes.fromhex, match.groups())
    actual = pbkdf2_hmac("sha256", raw, salt, ITERATIONS)
    return compare_digest(actual, expected)
