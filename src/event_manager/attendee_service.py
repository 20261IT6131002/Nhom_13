"""Kiểm tra đầu vào và điều phối transaction người tham dự."""

import re

from event_manager.account_repository import AccountRepository
from event_manager.attendee import (
    Attendee,
    AttendeeDuplicateError,
    AttendeeInput,
    AttendeeInUseError,
    AttendeeNotFoundError,
    AttendeeValidationError,
)
from event_manager.attendee_repository import AttendeeRepository
from event_manager.database import (
    DatabaseClient,
    DatabaseDuplicateError,
    DatabaseReferenceError,
)
from event_manager.venue_service import MAX_UNSIGNED_INT


EMAIL_SHAPE = re.compile(r"[^@\s<>\x00-\x1f\x7f]+@[^@\s<>\x00-\x1f\x7f]+")


def _validate_id(attendee_id: int) -> None:
    if (
        type(attendee_id) is not int
        or not 1 <= attendee_id <= MAX_UNSIGNED_INT
    ):
        raise AttendeeValidationError(
            "Mã người tham dự phải là số nguyên dương."
        )


def _clean_text(value: str | None, label: str, limit: int) -> str:
    if not isinstance(value, str):
        raise AttendeeValidationError(f"{label} phải là chuỗi ký tự.")
    value = value.strip()
    if len(value) > limit:
        raise AttendeeValidationError(f"{label} tối đa {limit} ký tự.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise AttendeeValidationError(
            f"{label} chứa ký tự không hợp lệ."
        ) from None
    return value


def _clean_optional(value: str | None, label: str, limit: int) -> str | None:
    return None if value is None else _clean_text(value, label, limit) or None


def validate_attendee_input(data: AttendeeInput) -> AttendeeInput:
    if not isinstance(data, AttendeeInput):
        raise AttendeeValidationError(
            "Dữ liệu người tham dự phải là AttendeeInput."
        )
    full_name = _clean_text(data.full_name, "Họ tên", 150)
    if not full_name:
        raise AttendeeValidationError("Họ tên không được để trống.")
    email = _clean_text(data.email, "Email", 254)
    if not EMAIL_SHAPE.fullmatch(email):
        raise AttendeeValidationError("Email phải có dạng tên@miền.")
    return AttendeeInput(
        full_name=full_name,
        email=email,
        phone=_clean_optional(data.phone, "Điện thoại", 20),
        organization=_clean_optional(data.organization, "Tổ chức", 150),
        notes=_clean_optional(data.notes, "Ghi chú", 500),
    )


def _require_attendee(attendee: Attendee | None) -> Attendee:
    if attendee is None:
        raise AttendeeNotFoundError(
            "Người tham dự không tồn tại hoặc đã bị xóa."
        )
    return attendee


class AttendeeService:
    def __init__(self, database: DatabaseClient) -> None:
        self._database = database

    def list_attendees(self, search: str = "") -> list[Attendee]:
        if not isinstance(search, str):
            raise AttendeeValidationError("Từ khóa tìm kiếm phải là chuỗi.")
        with self._database.connection() as connection:
            repository = AttendeeRepository(connection)
            return repository.list_attendees(search.strip())

    def get_attendee(self, attendee_id: int) -> Attendee:
        _validate_id(attendee_id)
        with self._database.connection() as connection:
            repository = AttendeeRepository(connection)
            return _require_attendee(repository.get(attendee_id))

    def create_attendee(self, data: AttendeeInput) -> Attendee:
        data = validate_attendee_input(data)
        try:
            with self._database.transaction() as connection:
                repository = AttendeeRepository(connection)
                attendee_id = repository.create(data)
                return _require_attendee(repository.get(attendee_id))
        except DatabaseDuplicateError:
            raise AttendeeDuplicateError("Email đã được sử dụng.") from None

    def update_attendee(
        self, attendee_id: int, data: AttendeeInput,
    ) -> Attendee:
        _validate_id(attendee_id)
        data = validate_attendee_input(data)
        try:
            with self._database.transaction() as connection:
                repository = AttendeeRepository(connection)
                current = _require_attendee(
                    repository.get(attendee_id, for_update=True)
                )
                if current.email != data.email and AccountRepository(
                    connection
                ).attendee_is_linked(attendee_id):
                    raise AttendeeValidationError(
                        "Không thể đổi email của hồ sơ đã liên kết tài khoản."
                    )
                repository.update(attendee_id, data)
                return _require_attendee(
                    repository.get(attendee_id, for_update=True)
                )
        except DatabaseDuplicateError:
            raise AttendeeDuplicateError("Email đã được sử dụng.") from None

    def delete_attendee(self, attendee_id: int) -> None:
        _validate_id(attendee_id)
        try:
            with self._database.transaction() as connection:
                repository = AttendeeRepository(connection)
                _require_attendee(repository.get(attendee_id, for_update=True))
                repository.delete(attendee_id)
        except DatabaseReferenceError:
            raise AttendeeInUseError(
                "Không thể xóa người tham dự đã có đăng ký hoặc lịch sử email, "
                "hoặc đang liên kết với tài khoản."
            ) from None
