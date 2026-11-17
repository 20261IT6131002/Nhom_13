"""Kiểm tra đầu vào và điều phối nghiệp vụ địa điểm."""

from event_manager.database import (
    DatabaseClient,
    DatabaseDuplicateError,
    DatabaseReferenceError,
)
from event_manager.venue import (
    Venue,
    VenueCapacityError,
    VenueDuplicateError,
    VenueInactiveError,
    VenueInput,
    VenueInUseError,
    VenueNotFoundError,
    VenueValidationError,
)
from event_manager.venue_repository import VenueRepository


MAX_UNSIGNED_INT = 4_294_967_295


def _validate_id(venue_id: int) -> None:
    if type(venue_id) is not int or not 1 <= venue_id <= MAX_UNSIGNED_INT:
        raise VenueValidationError("Mã địa điểm phải là số nguyên dương.")


def _validate_input(data: VenueInput) -> VenueInput:
    if not isinstance(data, VenueInput):
        raise VenueValidationError("Dữ liệu địa điểm phải là VenueInput.")
    fields = (
        ("name", "Tên địa điểm", 150, True),
        ("address", "Địa chỉ", 255, True),
        ("contact_phone", "Số điện thoại", 20, False),
        ("description", "Mô tả", 500, False),
    )
    cleaned = {}
    for key, label, limit, required in fields:
        value = getattr(data, key)
        if value is None and not required:
            cleaned[key] = None
            continue
        if not isinstance(value, str):
            raise VenueValidationError(f"{label} phải là chuỗi ký tự.")
        value = value.strip()
        if required and not value:
            raise VenueValidationError(f"{label} không được để trống.")
        if len(value) > limit:
            raise VenueValidationError(f"{label} tối đa {limit} ký tự.")
        cleaned[key] = value or None
    if (
        type(data.capacity) is not int
        or not 1 <= data.capacity <= MAX_UNSIGNED_INT
    ):
        raise VenueValidationError(
            f"Sức chứa phải là số nguyên từ 1 đến {MAX_UNSIGNED_INT}."
        )
    return VenueInput(capacity=data.capacity, **cleaned)


def _require_venue(venue: Venue | None) -> Venue:
    if venue is None:
        raise VenueNotFoundError("Địa điểm không tồn tại hoặc đã bị xóa.")
    return venue


class VenueService:
    def __init__(self, database: DatabaseClient) -> None:
        self._database = database

    def list_venues(
        self, search: str = "", is_active: bool | None = None,
    ) -> list[Venue]:
        if not isinstance(search, str):
            raise VenueValidationError("Từ khóa tìm kiếm phải là chuỗi ký tự.")
        if is_active is not None and type(is_active) is not bool:
            raise VenueValidationError(
                "Bộ lọc hoạt động phải là bool hoặc None."
            )
        with self._database.connection() as connection:
            return VenueRepository(connection).list_venues(
                search.strip(), is_active,
            )

    def get_venue(self, venue_id: int) -> Venue:
        _validate_id(venue_id)
        with self._database.connection() as connection:
            return _require_venue(VenueRepository(connection).get(venue_id))

    def get_for_new_event(self, venue_id: int) -> Venue:
        """Kiểm tra lựa chọn; service sự kiện cần kiểm tra lại khi lưu."""
        venue = self.get_venue(venue_id)
        if not venue.is_active:
            raise VenueInactiveError("Địa điểm đã ngừng hoạt động.")
        return venue

    def create_venue(self, data: VenueInput) -> Venue:
        data = _validate_input(data)
        try:
            with self._database.transaction() as connection:
                repository = VenueRepository(connection)
                venue_id = repository.create(data)
                venue = _require_venue(repository.get(venue_id))
        except DatabaseDuplicateError:
            raise VenueDuplicateError(
                "Tên và địa chỉ trùng với địa điểm đã có."
            ) from None
        return venue

    def update_venue(self, venue_id: int, data: VenueInput) -> Venue:
        _validate_id(venue_id)
        data = _validate_input(data)
        try:
            with self._database.transaction() as connection:
                repository = VenueRepository(connection)
                current = _require_venue(repository.get(venue_id, True))
                if data.capacity < current.capacity:
                    for limit, count in repository.capacity_requirements(
                        venue_id
                    ):
                        if data.capacity < max(limit, count):
                            raise VenueCapacityError(
                                "Sức chứa mới thấp hơn giới hạn hoặc số "
                                "đăng ký chưa hủy của sự kiện đang hoạt động."
                            )
                repository.update(venue_id, data)
                venue = _require_venue(repository.get(venue_id))
        except DatabaseDuplicateError:
            raise VenueDuplicateError(
                "Tên và địa chỉ trùng với địa điểm đã có."
            ) from None
        return venue

    def set_active(self, venue_id: int, is_active: bool) -> Venue:
        _validate_id(venue_id)
        if type(is_active) is not bool:
            raise VenueValidationError("Trạng thái hoạt động phải là bool.")
        with self._database.transaction() as connection:
            repository = VenueRepository(connection)
            _require_venue(repository.get(venue_id, True))
            repository.set_active(venue_id, is_active)
            venue = _require_venue(repository.get(venue_id))
        return venue

    def delete_venue(self, venue_id: int) -> None:
        _validate_id(venue_id)
        try:
            with self._database.transaction() as connection:
                repository = VenueRepository(connection)
                _require_venue(repository.get(venue_id, True))
                if repository.has_events(venue_id):
                    raise VenueInUseError(
                        "Địa điểm đã có sự kiện. "
                        "Hãy ngừng sử dụng thay vì xóa."
                    )
                repository.delete(venue_id)
        except DatabaseReferenceError:
            raise VenueInUseError(
                "Địa điểm đã có sự kiện. Hãy ngừng sử dụng thay vì xóa."
            ) from None
