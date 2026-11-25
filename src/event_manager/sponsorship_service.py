"""Kiểm tra đầu vào và điều phối transaction quản lý tài trợ."""

from dataclasses import replace
from datetime import datetime
from decimal import Context, Decimal, localcontext
from typing import Any

from event_manager.attendee_service import EMAIL_SHAPE
from event_manager.database import (
    DatabaseClient,
    DatabaseDuplicateError,
    DatabaseReferenceError,
)
from event_manager.event import Event, EventNotFoundError
from event_manager.event_repository import EventRepository
from event_manager.sponsorship import (
    SPONSORSHIP_STATUSES,
    Sponsor,
    SponsorDuplicateError,
    SponsorInactiveError,
    SponsorInput,
    SponsorInUseError,
    SponsorNotFoundError,
    Sponsorship,
    SponsorshipChangedError,
    SponsorshipDuplicateError,
    SponsorshipInput,
    SponsorshipNotFoundError,
    SponsorshipStatus,
    SponsorshipStatusError,
    SponsorshipTotals,
    SponsorshipValidationError,
)
from event_manager.sponsorship_repository import (
    SponsorshipRepository, SponsorRepository,
)
from event_manager.venue_service import MAX_UNSIGNED_INT


CENT = Decimal("0.01")
MAX_AMOUNT = Decimal("9999999999999.99")


def _validate_id(value: int, label: str) -> None:
    if type(value) is not int or not 1 <= value <= MAX_UNSIGNED_INT:
        raise SponsorshipValidationError(
            f"{label} phải là số nguyên dương hợp lệ."
        )


def _clean_text(value: str, label: str, limit: int | None = None) -> str:
    if not isinstance(value, str):
        raise SponsorshipValidationError(f"{label} phải là chuỗi ký tự.")
    value = value.strip()
    if limit is not None and len(value) > limit:
        raise SponsorshipValidationError(f"{label} tối đa {limit} ký tự.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise SponsorshipValidationError(
            f"{label} chứa ký tự không hợp lệ."
        ) from None
    return value


def _optional_text(value: str | None, label: str, limit: int) -> str | None:
    return None if value is None else _clean_text(value, label, limit) or None


def _validate_sponsor(data: SponsorInput) -> SponsorInput:
    if not isinstance(data, SponsorInput):
        raise SponsorshipValidationError("Dữ liệu phải là SponsorInput.")
    if type(data.is_active) is not bool:
        raise SponsorshipValidationError("Trạng thái hoạt động phải là bool.")
    name = _clean_text(data.name, "Tên nhà tài trợ", 150)
    if not name:
        raise SponsorshipValidationError(
            "Tên nhà tài trợ không được để trống."
        )
    email = _optional_text(data.email, "Email", 254)
    if email is not None and not EMAIL_SHAPE.fullmatch(email):
        raise SponsorshipValidationError("Email phải có dạng tên@miền.")
    return replace(
        data,
        name=name,
        contact_person=_optional_text(
            data.contact_person, "Người liên hệ", 150,
        ),
        email=email,
        phone=_optional_text(data.phone, "Điện thoại", 20),
        address=_optional_text(data.address, "Địa chỉ", 255),
        notes=_optional_text(data.notes, "Ghi chú", 500),
    )


def _validate_amount(amount: Decimal) -> Decimal:
    if (
        not isinstance(amount, Decimal)
        or not amount.is_finite()
        or not CENT <= amount <= MAX_AMOUNT
    ):
        raise SponsorshipValidationError(
            "Số tiền phải là Decimal từ 0.01 đến 9999999999999.99."
        )
    with localcontext(Context(prec=15)):
        normalized = amount.quantize(CENT)
    if normalized != amount:
        raise SponsorshipValidationError(
            "Số tiền có tối đa hai chữ số thập phân."
        )
    return normalized


def _validate_status(status: str) -> None:
    if status not in SPONSORSHIP_STATUSES:
        raise SponsorshipValidationError("Trạng thái tài trợ không hợp lệ.")


def _validate_sponsorship(data: SponsorshipInput) -> SponsorshipInput:
    if not isinstance(data, SponsorshipInput):
        raise SponsorshipValidationError("Dữ liệu phải là SponsorshipInput.")
    _validate_id(data.event_id, "Mã sự kiện")
    _validate_id(data.sponsor_id, "Mã nhà tài trợ")
    _validate_status(data.status)
    received_at = data.received_at
    if data.status == "received":
        if (
            not isinstance(received_at, datetime)
            or received_at.tzinfo is not None
            or received_at.year < 1000
            or received_at.microsecond
        ):
            raise SponsorshipValidationError(
                "Ngày nhận phải là datetime giờ Việt Nam, chính xác đến giây."
            )
    elif received_at is not None:
        raise SponsorshipValidationError(
            "Chỉ khoản tài trợ đã nhận mới được có ngày nhận."
        )
    return replace(
        data,
        amount=_validate_amount(data.amount),
        benefits=_optional_text(data.benefits, "Quyền lợi", 500),
        notes=_optional_text(data.notes, "Ghi chú", 500),
    )


def _require_sponsor(sponsor: Sponsor | None) -> Sponsor:
    if sponsor is None:
        raise SponsorNotFoundError("Nhà tài trợ không tồn tại hoặc đã bị xóa.")
    return sponsor


class SponsorService:
    def __init__(self, database: DatabaseClient) -> None:
        self._database = database

    def list_sponsors(
        self, search: str = "", is_active: bool | None = None,
    ) -> list[Sponsor]:
        search = _clean_text(search, "Từ khóa tìm kiếm")
        if is_active is not None and type(is_active) is not bool:
            raise SponsorshipValidationError("Bộ lọc hoạt động phải là bool.")
        with self._database.connection() as connection:
            repository = SponsorRepository(connection)
            return repository.list_sponsors(search, is_active)

    def get_sponsor(self, sponsor_id: int) -> Sponsor:
        _validate_id(sponsor_id, "Mã nhà tài trợ")
        with self._database.connection() as connection:
            repository = SponsorRepository(connection)
            return _require_sponsor(repository.get(sponsor_id))

    def create_sponsor(self, data: SponsorInput) -> Sponsor:
        data = _validate_sponsor(data)
        try:
            with self._database.transaction() as connection:
                repository = SponsorRepository(connection)
                sponsor_id = repository.create(data)
                return _require_sponsor(repository.get(sponsor_id))
        except DatabaseDuplicateError:
            raise SponsorDuplicateError(
                "Tên nhà tài trợ đã được sử dụng."
            ) from None

    def update_sponsor(self, sponsor_id: int, data: SponsorInput) -> Sponsor:
        _validate_id(sponsor_id, "Mã nhà tài trợ")
        data = _validate_sponsor(data)
        try:
            with self._database.transaction() as connection:
                repository = SponsorRepository(connection)
                _require_sponsor(repository.get(sponsor_id, for_update=True))
                repository.update(sponsor_id, data)
                return _require_sponsor(repository.get(sponsor_id))
        except DatabaseDuplicateError:
            raise SponsorDuplicateError(
                "Tên nhà tài trợ đã được sử dụng."
            ) from None

    def delete_sponsor(self, sponsor_id: int) -> None:
        _validate_id(sponsor_id, "Mã nhà tài trợ")
        try:
            with self._database.transaction() as connection:
                repository = SponsorRepository(connection)
                _require_sponsor(repository.get(sponsor_id, for_update=True))
                repository.delete(sponsor_id)
        except DatabaseReferenceError:
            raise SponsorInUseError(
                "Nhà tài trợ đã có khoản tài trợ. "
                "Có thể ngừng hoạt động để giữ lịch sử."
            ) from None


def _require_sponsorship(item: Sponsorship | None) -> Sponsorship:
    if item is None:
        raise SponsorshipNotFoundError("Khoản tài trợ không tồn tại.")
    return item


def _require_event(event: Event | None) -> Event:
    if event is None:
        raise EventNotFoundError("Sự kiện không tồn tại hoặc đã bị xóa.")
    return event


def _lock_events(connection: Any, *event_ids: int) -> None:
    events = EventRepository(connection)
    for event_id in sorted(set(event_ids)):
        event = _require_event(events.get(event_id, for_update=True))
        if event.status == "cancelled":
            raise SponsorshipStatusError(
                "Tài trợ của sự kiện đã hủy chỉ được xem."
            )


def _lock_sponsor(connection: Any, sponsor_id: int) -> Sponsor:
    repository = SponsorRepository(connection)
    return _require_sponsor(repository.get(sponsor_id, for_update=True))


def _require_active(sponsor: Sponsor) -> None:
    if not sponsor.is_active:
        raise SponsorInactiveError("Nhà tài trợ đã ngừng hoạt động.")


def _lock_current(
    repository: SponsorshipRepository, original: Sponsorship,
) -> Sponsorship:
    current = _require_sponsorship(
        repository.get(original.sponsorship_id, for_update=True)
    )
    if current.event_id != original.event_id:
        raise SponsorshipChangedError(
            "Khoản tài trợ vừa đổi sự kiện. Vui lòng tải lại và thử lại."
        )
    return current


def _check_update(current: Sponsorship, data: SponsorshipInput) -> None:
    if current.status == "pledged":
        return
    if (
        current.event_id != data.event_id
        or current.sponsor_id != data.sponsor_id
        or current.amount != data.amount
        or current.status != data.status
        or current.received_at != data.received_at
    ):
        raise SponsorshipStatusError(
            "Khoản tài trợ đã nhận hoặc đã hủy chỉ được sửa "
            "quyền lợi và ghi chú."
        )


class SponsorshipService:
    def __init__(self, database: DatabaseClient) -> None:
        self._database = database

    def list_sponsorships(
        self,
        event_id: int | None = None,
        sponsor_id: int | None = None,
        status: SponsorshipStatus | None = None,
    ) -> list[Sponsorship]:
        if event_id is not None:
            _validate_id(event_id, "Mã sự kiện")
        if sponsor_id is not None:
            _validate_id(sponsor_id, "Mã nhà tài trợ")
        if status is not None:
            _validate_status(status)
        with self._database.connection() as connection:
            repository = SponsorshipRepository(connection)
            return repository.list_sponsorships(event_id, sponsor_id, status)

    def get_sponsorship(self, sponsorship_id: int) -> Sponsorship:
        _validate_id(sponsorship_id, "Mã khoản tài trợ")
        with self._database.connection() as connection:
            repository = SponsorshipRepository(connection)
            return _require_sponsorship(repository.get(sponsorship_id))

    def create_sponsorship(self, data: SponsorshipInput) -> Sponsorship:
        data = _validate_sponsorship(data)
        if data.status != "pledged":
            raise SponsorshipStatusError(
                "Khoản tài trợ mới phải ở trạng thái cam kết."
            )
        try:
            with self._database.transaction() as connection:
                _lock_events(connection, data.event_id)
                _require_active(_lock_sponsor(connection, data.sponsor_id))
                repository = SponsorshipRepository(connection)
                sponsorship_id = repository.create(data)
                return _require_sponsorship(repository.get(sponsorship_id))
        except DatabaseDuplicateError:
            raise SponsorshipDuplicateError(
                "Sự kiện đã có khoản tài trợ của nhà tài trợ này."
            ) from None

    def update_sponsorship(
        self, sponsorship_id: int, data: SponsorshipInput,
    ) -> Sponsorship:
        _validate_id(sponsorship_id, "Mã khoản tài trợ")
        data = _validate_sponsorship(data)
        try:
            with self._database.transaction() as connection:
                repository = SponsorshipRepository(connection)
                original = _require_sponsorship(repository.get(sponsorship_id))
                _lock_events(connection, original.event_id, data.event_id)
                sponsor = _lock_sponsor(connection, data.sponsor_id)
                current = _lock_current(repository, original)
                _check_update(current, data)
                if current.sponsor_id != data.sponsor_id:
                    _require_active(sponsor)
                repository.update(sponsorship_id, data)
                return _require_sponsorship(
                    repository.get(sponsorship_id, for_update=True)
                )
        except DatabaseDuplicateError:
            raise SponsorshipDuplicateError(
                "Sự kiện đã có khoản tài trợ của nhà tài trợ này."
            ) from None

    def delete_sponsorship(self, sponsorship_id: int) -> None:
        _validate_id(sponsorship_id, "Mã khoản tài trợ")
        with self._database.transaction() as connection:
            repository = SponsorshipRepository(connection)
            original = _require_sponsorship(repository.get(sponsorship_id))
            _lock_events(connection, original.event_id)
            current = _lock_current(repository, original)
            if current.status != "pledged":
                raise SponsorshipStatusError(
                    "Chỉ được xóa khoản tài trợ đang cam kết."
                )
            repository.delete(sponsorship_id)

    def totals_for_event(self, event_id: int) -> SponsorshipTotals:
        _validate_id(event_id, "Mã sự kiện")
        with self._database.connection() as connection:
            _require_event(EventRepository(connection).get(event_id))
            return SponsorshipRepository(connection).totals_for_event(event_id)
