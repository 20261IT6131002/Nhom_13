"""Kiểm thử tài trợ trên MySQL test đã xác minh."""

from contextlib import closing
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
import unittest
from unittest.mock import patch
from uuid import uuid4

from event_manager.database import DatabaseOperationError
from event_manager.event import (
    Event, EventInput, EventInUseError, EventNotFoundError,
)
from event_manager.event_service import EventService
from event_manager.sponsorship import (
    Sponsor,
    SponsorInactiveError,
    SponsorDuplicateError,
    SponsorInput,
    SponsorInUseError,
    SponsorNotFoundError,
    SponsorshipDuplicateError,
    SponsorshipInput,
    SponsorshipNotFoundError,
    SponsorshipStatusError,
    SponsorshipTotals,
)
from event_manager.sponsorship_repository import SponsorshipRepository
from event_manager.sponsorship_service import (
    SponsorshipService, SponsorService,
)
from event_manager.venue import VenueInput
from event_manager.venue_service import VenueService
from mysql_support import TestDatabaseClient


START = datetime(2099, 3, 5, 9)
END = datetime(2099, 3, 5, 11)
RECEIVED = datetime(2099, 3, 5, 12)


class SponsorshipIntegrationTests(unittest.TestCase):
    database: TestDatabaseClient | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if cls.database is None:
            raise unittest.SkipTest("Dùng python run_all_tests.py.")

    def setUp(self) -> None:
        self.prefix = f"sponsor_it_{uuid4().hex}_"
        self.sponsors = SponsorService(self.database)
        self.sponsorships = SponsorshipService(self.database)
        self.events = EventService(self.database)
        self.venues = VenueService(self.database)
        self.addCleanup(self.cleanup_data)

    def cleanup_data(self) -> None:
        prefix = (len(self.prefix), self.prefix)
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "DELETE x FROM sponsorships x "
                    "JOIN events e ON e.event_id = x.event_id "
                    "JOIN sponsors s ON s.sponsor_id = x.sponsor_id "
                    "WHERE LEFT(e.title, %s) = %s AND LEFT(s.name, %s) = %s",
                    prefix * 2,
                )
                for table, column in (
                    ("sponsors", "name"), ("events", "title"),
                    ("venues", "name"),
                ):
                    cursor.execute(
                        f"DELETE FROM {table} WHERE LEFT({column}, %s) = %s",
                        prefix,
                    )
                    cursor.execute(
                        f"SELECT COUNT(*) FROM {table} "
                        f"WHERE LEFT({column}, %s) = %s",
                        prefix,
                    )
                    self.assertEqual(cursor.fetchone()[0], 0, table)

    def sponsor(self, suffix: str = "Đối tác") -> Sponsor:
        return self.sponsors.create_sponsor(SponsorInput(self.prefix + suffix))

    def event(self, suffix: str = "Hội thảo") -> Event:
        venue = self.venues.create_venue(VenueInput(
            self.prefix + suffix, "Phòng kiểm thử", 20,
        ))
        return self.events.create_event(EventInput(
            venue.venue_id, self.prefix + suffix, START, END,
            budget=Decimal("0.15"),
        ))

    def data(self) -> SponsorshipInput:
        return SponsorshipInput(
            self.event().event_id, self.sponsor().sponsor_id, Decimal("0.10"),
            benefits="Logo tài trợ", notes="Liên hệ trước sự kiện",
        )

    def test_sponsor_crud_search_and_name_collation(self) -> None:
        email = self.prefix + "team@example.invalid"
        data = SponsorInput(
            self.prefix + "Thiết bị", contact_person=self.prefix + "%_! An",
            email=email, phone="+84 (28) 1234",
            address="Địa chỉ", notes="Ghi chú",
        )
        sponsor = self.sponsors.create_sponsor(data)
        other = self.sponsors.create_sponsor(SponsorInput(
            self.prefix + "Khác", email=email,
        ))
        self.assertEqual(
            self.sponsors.get_sponsor(sponsor.sponsor_id), sponsor,
        )
        self.assertEqual(sponsor.address, data.address)
        self.assertEqual(sponsor.notes, data.notes)
        for search in (data.name, data.contact_person):
            self.assertEqual(self.sponsors.list_sponsors(search), [sponsor])
        self.assertEqual(
            {row.sponsor_id for row in self.sponsors.list_sponsors(email)},
            {sponsor.sponsor_id, other.sponsor_id},
        )
        self.assertIn(sponsor, self.sponsors.list_sponsors(data.phone))
        duplicate = replace(data, name=self.prefix + "THIET BI")
        with self.assertRaises(SponsorDuplicateError):
            self.sponsors.create_sponsor(duplicate)
        with self.assertRaises(SponsorDuplicateError):
            self.sponsors.update_sponsor(other.sponsor_id, duplicate)
        self.assertEqual(self.sponsors.get_sponsor(other.sponsor_id), other)

        updated = self.sponsors.update_sponsor(sponsor.sponsor_id, replace(
            data, name=self.prefix + "Tên mới", is_active=False,
        ))
        self.assertEqual(updated.created_at, sponsor.created_at)
        self.assertEqual(
            self.sponsors.list_sponsors(self.prefix, False), [updated],
        )
        self.assertEqual(
            self.sponsors.list_sponsors(self.prefix, True), [other],
        )
        self.sponsors.delete_sponsor(updated.sponsor_id)
        with self.assertRaises(SponsorNotFoundError):
            self.sponsors.get_sponsor(updated.sponsor_id)
        with self.assertRaises(SponsorNotFoundError):
            self.sponsors.delete_sponsor(updated.sponsor_id)
        with self.assertRaises(SponsorNotFoundError):
            self.sponsors.update_sponsor(updated.sponsor_id, data)

    def test_pledged_crud_filters_and_pair_uniqueness(self) -> None:
        data = self.data()
        item = self.sponsorships.create_sponsorship(data)
        second_event = self.event("Triển lãm")
        second_sponsor = self.sponsor("Khác")
        same_sponsor = self.sponsorships.create_sponsorship(replace(
            data, event_id=second_event.event_id,
        ))
        same_event = self.sponsorships.create_sponsorship(replace(
            data, sponsor_id=second_sponsor.sponsor_id,
        ))
        with self.assertRaises(SponsorshipDuplicateError):
            self.sponsorships.create_sponsorship(data)
        with self.assertRaises(SponsorshipDuplicateError):
            self.sponsorships.update_sponsorship(
                same_event.sponsorship_id, data,
            )
        self.assertEqual(
            self.sponsorships.get_sponsorship(same_event.sponsorship_id),
            same_event,
        )
        self.assertEqual(
            self.sponsorships.list_sponsorships(event_id=data.event_id),
            [same_event, item],
        )
        self.assertEqual(
            self.sponsorships.list_sponsorships(sponsor_id=data.sponsor_id),
            [same_sponsor, item],
        )
        self.assertEqual(self.sponsorships.list_sponsorships(
            data.event_id, data.sponsor_id, status="pledged",
        ), [item])
        changed = replace(
            data, event_id=second_event.event_id,
            sponsor_id=second_sponsor.sponsor_id, amount=Decimal("1.23"),
            benefits=" Gian hàng ", notes=None,
        )
        item_id = item.sponsorship_id
        updated = self.sponsorships.update_sponsorship(item_id, changed)
        self.assertEqual(updated.created_at, item.created_at)
        self.assertEqual(
            (updated.event_id, updated.sponsor_id),
            (changed.event_id, changed.sponsor_id),
        )
        self.assertEqual(updated.amount, Decimal("1.23"))
        self.assertEqual(updated.benefits, "Gian hàng")
        self.assertIsNone(updated.notes)
        self.sponsorships.delete_sponsorship(item_id)
        for method, args in (
            (self.sponsorships.get_sponsorship, (item_id,)),
            (self.sponsorships.update_sponsorship, (item_id, data)),
            (self.sponsorships.delete_sponsorship, (item_id,)),
        ):
            with self.assertRaises(SponsorshipNotFoundError):
                method(*args)

    def test_totals_follow_status_and_include_inactive_sponsor(self) -> None:
        data = self.data()
        event_id = data.event_id
        self.assertEqual(
            self.sponsorships.totals_for_event(event_id),
            SponsorshipTotals(Decimal("0.00"), Decimal("0.00")),
        )
        received = self.sponsorships.create_sponsorship(data)
        self.sponsorships.update_sponsorship(received.sponsorship_id, replace(
            data, status="received", received_at=RECEIVED,
        ))
        self.sponsors.update_sponsor(data.sponsor_id, SponsorInput(
            self.prefix + "Đối tác", is_active=False,
        ))
        pledged_data = replace(
            data, sponsor_id=self.sponsor("Cam kết").sponsor_id,
            amount=Decimal("0.20"),
        )
        self.sponsorships.create_sponsorship(pledged_data)
        cancelled_data = replace(
            data, sponsor_id=self.sponsor("Hủy").sponsor_id,
            amount=Decimal("8.00"),
        )
        cancelled = self.sponsorships.create_sponsorship(cancelled_data)
        self.sponsorships.update_sponsorship(cancelled.sponsorship_id, replace(
            cancelled_data, status="cancelled",
        ))
        self.sponsorships.create_sponsorship(replace(
            pledged_data, event_id=self.event("Khác").event_id,
        ))
        totals = self.sponsorships.totals_for_event(event_id)
        self.assertIsInstance(totals.committed, Decimal)
        self.assertIsInstance(totals.received, Decimal)
        self.assertEqual(
            totals, SponsorshipTotals(Decimal("0.30"), Decimal("0.10")),
        )
        self.assertEqual(
            self.events.get_event(event_id).budget, Decimal("0.15"),
        )

    def test_terminal_records_only_allow_metadata(self) -> None:
        data = self.data()
        event = self.event("Sự kiện khác")
        sponsor = self.sponsor("Nhà tài trợ khác")
        for status, received_at, source in (
            ("received", RECEIVED, data),
            ("cancelled", None, replace(data, sponsor_id=sponsor.sponsor_id)),
        ):
            with self.subTest(status=status):
                terminal = replace(
                    source, status=status, received_at=received_at,
                )
                with self.assertRaises(SponsorshipStatusError):
                    self.sponsorships.create_sponsorship(terminal)
                item = self.sponsorships.create_sponsorship(source)
                item_id = item.sponsorship_id
                terminal = replace(terminal, notes="Đối soát", benefits="Logo")
                self.sponsorships.update_sponsorship(item_id, terminal)
                terminal = replace(
                    terminal, notes="Đã đối soát", benefits="Bảng tên",
                )
                saved = self.sponsorships.update_sponsorship(item_id, terminal)
                self.assertEqual(
                    (saved.status, saved.received_at,
                     saved.notes, saved.benefits),
                    (status, received_at, terminal.notes, terminal.benefits),
                )
                alternatives = [
                    replace(terminal, amount=Decimal("1.00")),
                    replace(terminal, event_id=event.event_id),
                    replace(terminal, sponsor_id=(
                        sponsor.sponsor_id if source == data
                        else data.sponsor_id
                    )),
                    replace(terminal, status="pledged", received_at=None),
                ]
                if received_at is not None:
                    alternatives.append(replace(terminal, received_at=START))
                for invalid in alternatives:
                    with self.assertRaises(SponsorshipStatusError):
                        self.sponsorships.update_sponsorship(item_id, invalid)
                with self.assertRaises(SponsorshipStatusError):
                    self.sponsorships.delete_sponsorship(item_id)
                self.assertEqual(
                    self.sponsorships.get_sponsorship(item_id), saved,
                )

    def test_completed_reconciliation_and_cancelled_event(self) -> None:
        data = self.data()
        self.events.set_status(data.event_id, "scheduled")
        self.events.set_status(data.event_id, "completed")
        item = self.sponsorships.create_sponsorship(data)
        received = replace(data, status="received", received_at=RECEIVED)
        result = self.sponsorships.update_sponsorship(
            item.sponsorship_id, received,
        )
        self.assertEqual(result.status, "received")
        second_event = self.event("Sự kiện đã hủy")
        second = replace(data, event_id=second_event.event_id)
        existing = self.sponsorships.create_sponsorship(second)
        self.events.set_status(second.event_id, "cancelled")
        item_id = existing.sponsorship_id
        moved = replace(second, event_id=data.event_id)
        for method, args in (
            (self.sponsorships.create_sponsorship,
             (replace(second, sponsor_id=self.sponsor("Mới").sponsor_id),)),
            (self.sponsorships.delete_sponsorship, (item_id,)),
            (self.sponsorships.update_sponsorship,
             (item_id, replace(second, notes="Sửa"))),
            (self.sponsorships.update_sponsorship, (item_id, moved)),
        ):
            with self.assertRaises(SponsorshipStatusError):
                method(*args)
        self.assertEqual(
            self.sponsorships.list_sponsorships(event_id=second.event_id),
            [existing],
        )
        self.assertEqual(
            self.sponsorships.totals_for_event(second.event_id).committed,
            data.amount,
        )

    def test_inactive_sponsor_history_and_delete_restriction(self) -> None:
        data = self.data()
        inactive = self.sponsor("Ngừng hoạt động")
        item = self.sponsorships.create_sponsorship(data)
        item_id = item.sponsorship_id
        self.sponsors.update_sponsor(inactive.sponsor_id, SponsorInput(
            inactive.name, is_active=False,
        ))
        different = replace(data, sponsor_id=inactive.sponsor_id)
        with self.assertRaises(SponsorInactiveError):
            self.sponsorships.create_sponsorship(different)
        with self.assertRaises(SponsorInactiveError):
            self.sponsorships.update_sponsorship(item_id, different)
        self.sponsors.update_sponsor(data.sponsor_id, SponsorInput(
            self.prefix + "Đối tác", is_active=False,
        ))
        with self.assertRaises(SponsorInUseError):
            self.sponsors.delete_sponsor(data.sponsor_id)
        with self.assertRaises(EventInUseError):
            self.events.delete_event(data.event_id)
        self.assertEqual(self.sponsorships.get_sponsorship(item_id), item)
        updated = self.sponsorships.update_sponsorship(
            item_id, replace(data, amount=Decimal("0.20")),
        )
        self.assertEqual(updated.sponsor_id, item.sponsor_id)
        self.assertEqual(updated.amount, Decimal("0.20"))

    def test_missing_parents_and_mysql_constraints(self) -> None:
        data = self.data()
        event = self.event("Đã xóa")
        sponsor = self.sponsor("Đã xóa")
        self.events.delete_event(event.event_id)
        self.sponsors.delete_sponsor(sponsor.sponsor_id)
        for invalid, error in (
            (replace(data, event_id=event.event_id), EventNotFoundError),
            (replace(data, sponsor_id=sponsor.sponsor_id),
             SponsorNotFoundError),
        ):
            with self.assertRaises(error):
                self.sponsorships.create_sponsorship(invalid)
            with self.assertRaises(DatabaseOperationError) as caught:
                with self.database.transaction() as connection:
                    SponsorshipRepository(connection).create(invalid)
            self.assertEqual(caught.exception.__cause__.errno, 1452)
        with self.assertRaises(EventNotFoundError):
            self.sponsorships.totals_for_event(event.event_id)
        with self.assertRaises(DatabaseOperationError) as caught:
            with self.database.transaction() as connection:
                SponsorshipRepository(connection).create(
                    replace(data, status="received")
                )
        self.assertEqual(caught.exception.__cause__.errno, 3819)
        self.assertEqual(
            self.sponsorships.list_sponsorships(data.event_id), [],
        )

    def test_write_rolls_back_when_readback_fails(self) -> None:
        data = self.data()
        error = DatabaseOperationError("Không đọc lại được khoản tài trợ.")
        with patch.object(SponsorshipRepository, "get", side_effect=error):
            with self.assertRaises(DatabaseOperationError):
                self.sponsorships.create_sponsorship(data)
        self.assertEqual(
            self.sponsorships.list_sponsorships(data.event_id), [],
        )
