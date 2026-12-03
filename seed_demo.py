"""Tạo một bộ dữ liệu tiếng Việt trên database mới, qua các service có sẵn."""

from contextlib import closing, contextmanager
from datetime import timedelta
from decimal import Decimal

from event_manager.attendee import AttendeeInput
from event_manager.attendee_service import AttendeeService
from event_manager.database import DatabaseClient, LEGACY_TABLE_NAMES
from event_manager.email_service import EmailService
from event_manager.event import EventInput
from event_manager.event_service import EventService
from event_manager.expense import ExpenseCategoryInput, ExpenseInput
from event_manager.expense_service import ExpenseCategoryService, ExpenseService
from event_manager.registration_service import RegistrationService, _now_vietnam
from event_manager.smtp_sender import SMTPResult
from event_manager.sponsorship import SponsorInput, SponsorshipInput
from event_manager.sponsorship_service import SponsorService, SponsorshipService
from event_manager.venue import VenueInput
from event_manager.venue_service import VenueService


class DemoTransaction:
    """Cho các service dùng chung một transaction, để demo thành công toàn bộ."""

    def __init__(self, connection):
        self._connection = connection

    @contextmanager
    def connection(self):
        yield self._connection

    transaction = connection


class DemoSender:
    def send(self, recipient, content):
        return SMTPResult.CONNECTION_FAILED


def load_demo(database: DatabaseClient, expected_identity: tuple) -> str:
    with database.transaction() as connection:
        with closing(connection.cursor()) as cursor:
            cursor.execute(
                "SELECT @@server_uuid, @@port, DATABASE(), CURRENT_USER()",
            )
            if cursor.fetchone() != expected_identity:
                raise RuntimeError("Database thay đổi. Dừng trước khi ghi demo.")
            cursor.execute("SELECT GET_LOCK('nhom13-local-demo', 5)")
            if cursor.fetchone() != (1,):
                raise RuntimeError("Đang có một tiến trình khác nạp demo.")
            for table in sorted(LEGACY_TABLE_NAMES):
                cursor.execute(f"SELECT EXISTS(SELECT 1 FROM `{table}`)")
                if cursor.fetchone() != (0,):
                    return "Đã có dữ liệu nghiệp vụ. Bỏ qua demo."
        insert_demo(DemoTransaction(connection))
    return "Đã thêm demo tiếng Việt. Tìm theo [Demo Nhóm 13] trong ứng dụng."


def insert_demo(database):
    prefix = "[Demo Nhóm 13] "
    now = _now_vietnam()
    next_week = (now + timedelta(days=7)).replace(hour=9, minute=0, second=0)
    past = next_week - timedelta(days=14)
    venue = VenueService(database).create_venue(
        VenueInput(prefix + "Hội trường Mùa Thu", "Khu A, địa chỉ giả lập", 100),
    )
    events = EventService(database)

    def event(title, start, budget):
        return events.create_event(EventInput(
            venue.venue_id, prefix + title, start, start + timedelta(hours=3),
            "Nội dung minh họa cho bài tập lớn.", 60, Decimal(budget),
        ))

    upcoming = event("Ngày hội Công nghệ", next_week, "6000000")
    history = event("Hội thảo Kết nối sinh viên", past, "3500000")
    event("Xưởng thực hành Python", next_week + timedelta(days=2), "2000000")
    events.set_status(upcoming.event_id, "scheduled")
    events.set_status(history.event_id, "scheduled")

    attendees = AttendeeService(database)
    first = attendees.create_attendee(AttendeeInput(
        "[Demo] Nguyễn Minh An", "minh-an@example.invalid",
        organization="CLB Công nghệ giả lập",
    ))
    second = attendees.create_attendee(AttendeeInput(
        "[Demo] Trần Hải Vy", "hai-vy@example.invalid",
        organization="Nhóm thiết kế giả lập",
    ))
    RegistrationService(database).register(upcoming.event_id, first.attendee_id)
    RegistrationService(database, clock=lambda: past - timedelta(days=1)).register(
        history.event_id, second.attendee_id,
    )
    check_in = RegistrationService(
        database, clock=lambda: past + timedelta(minutes=15),
    )
    check_in.check_in(history.event_id, second.attendee_id)
    events.set_status(history.event_id, "completed")

    category = ExpenseCategoryService(database).create_category(
        ExpenseCategoryInput(prefix + "Thiết bị và âm thanh"),
    )
    ExpenseService(database).create_expense(ExpenseInput(
        upcoming.event_id, category.category_id, "Thuê thiết bị âm thanh",
        Decimal("1500000"), now.date(),
    ))
    sponsor = SponsorService(database).create_sponsor(
        SponsorInput(prefix + "Sao Mai Lab"),
    )
    SponsorshipService(database).create_sponsorship(SponsorshipInput(
        upcoming.event_id, sponsor.sponsor_id, Decimal("2500000"),
        benefits="Hiển thị tên trong tài liệu demo",
    ))
    email = EmailService(database, sender=DemoSender())
    content = email.build_email(upcoming.event_id, "reminder")
    result = email.send_email(
        upcoming.event_id, first.attendee_id, "reminder",
        type(content)("[Mô phỏng, không gửi] " + content.subject, content.body),
    )
    if result.status != "failed" or not result.history_updated:
        raise RuntimeError("Không ghi được lịch sử email mô phỏng.")
