"""Kiểm thử tài trợ với connector giả."""

from dataclasses import asdict, replace
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock

from event_manager.config import DatabaseConfig
from event_manager.database import DatabaseClient, DatabaseUnavailableError
from event_manager.event import Event
from event_manager.sponsorship import (
    Sponsor,
    SponsorDuplicateError,
    SponsorInput,
    SponsorInUseError,
    Sponsorship,
    SponsorshipChangedError,
    SponsorshipInput,
    SponsorshipValidationError,
)
from event_manager.sponsorship_service import (
    SponsorshipService, SponsorService,
)


NOW = datetime(2031, 3, 5, 9)


class FakeConnectorError(Exception):
    def __init__(self, errno: int) -> None:
        super().__init__("Chi tiết riêng của connector")
        self.errno = errno


class SponsorshipServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = MagicMock()
        self.cursor = self.connection.cursor.return_value
        self.connector = SimpleNamespace(
            Error=FakeConnectorError,
            connect=MagicMock(return_value=self.connection),
        )
        self.database = DatabaseClient(DatabaseConfig(
            "localhost", 3306, "event_test", "test-only",
            "event_management_test",
        ), self.connector)
        self.sponsors = SponsorService(self.database)
        self.sponsorships = SponsorshipService(self.database)
        self.sponsor = Sponsor(
            2, "Đối tác", None, None, None, None, None, True, NOW, NOW,
        )
        self.event = Event(
            3, 1, "Hội thảo", None, NOW, NOW, None, Decimal("10.00"),
            "scheduled", NOW, NOW,
        )

    def test_invalid_sponsor_fails_before_connecting(self) -> None:
        for field, values in (
            ("name", (" ", "x" * 151, "\ud800")),
            ("contact_person", ("x" * 151,)),
            ("email", ("a@@b", "x" * 255)),
            ("phone", ("x" * 21,)),
            ("address", ("x" * 256,)),
            ("notes", ("x" * 501,)),
            ("is_active", (1,)),
        ):
            for value in values:
                with self.subTest(field=field), self.assertRaises(
                    SponsorshipValidationError
                ):
                    data = replace(SponsorInput("Đối tác"), **{field: value})
                    self.sponsors.create_sponsor(data)
        self.connector.connect.assert_not_called()

    def test_create_sponsor_normalizes_text_and_commits(self) -> None:
        self.cursor.lastrowid = 2
        self.cursor.fetchone.return_value = asdict(self.sponsor)
        result = self.sponsors.create_sponsor(SponsorInput(
            " Đối tác ", email=" ", phone=" +84 (28) 1234 ",
        ))
        params = self.cursor.execute.call_args_list[0].args[1]
        self.assertEqual(
            params, ("Đối tác", None, None, "+84 (28) 1234", None, None, True),
        )
        self.assertEqual(result, self.sponsor)
        self.connection.commit.assert_called_once_with()
        self.connection.close.assert_called_once_with()
        self.assertEqual(self.cursor.close.call_count, 2)

    def test_constraint_errors_rollback_and_hide_details(self) -> None:
        self.cursor.execute.side_effect = FakeConnectorError(1062)
        with self.assertRaises(SponsorDuplicateError) as caught:
            self.sponsors.create_sponsor(SponsorInput("Đối tác"))
        self.assertNotIn("connector", str(caught.exception))
        self.connection.rollback.assert_called_once_with()
        self.connection.commit.assert_not_called()
        self.connection.reset_mock()

        self.cursor.fetchone.return_value = asdict(self.sponsor)
        self.cursor.execute.side_effect = [None, FakeConnectorError(1451)]
        with self.assertRaises(SponsorInUseError):
            self.sponsors.delete_sponsor(self.sponsor.sponsor_id)
        self.connection.rollback.assert_called_once_with()
        self.connection.commit.assert_not_called()
        self.connection.close.assert_called_once_with()

    def test_connection_error_has_safe_message(self) -> None:
        self.connector.connect.side_effect = FakeConnectorError(2003)
        with self.assertRaises(DatabaseUnavailableError) as caught:
            self.sponsors.list_sponsors()
        self.assertNotIn("connector", str(caught.exception))
        self.connection.cursor.assert_not_called()

    def test_amount_and_received_at_validation(self) -> None:
        data = SponsorshipInput(3, 2, Decimal("0.10"))
        for changes in (
            *({"amount": amount} for amount in (
                0.1, Decimal("0.00"), Decimal("-0.01"), Decimal("0.105"),
                Decimal("NaN"), Decimal("Infinity"),
                Decimal("10000000000000.00"),
            )),
            {"event_id": True}, {"sponsor_id": 0}, {"status": "unknown"},
            {"benefits": "x" * 501}, {"notes": "x" * 501},
            {"status": "pledged", "received_at": NOW},
            {"status": "cancelled", "received_at": NOW},
            {"status": "received"},
            {"status": "received", "received_at": "2031"},
            {"status": "received",
             "received_at": NOW.replace(tzinfo=timezone.utc)},
            {"status": "received", "received_at": NOW.replace(microsecond=1)},
        ):
            with self.subTest(changes=changes), self.assertRaises(
                SponsorshipValidationError
            ):
                self.sponsorships.create_sponsorship(replace(data, **changes))
        self.connector.connect.assert_not_called()

    def test_create_locks_parents_binds_decimal_and_commits(self) -> None:
        item = Sponsorship(
            9, 3, 2, Decimal("0.10"), "pledged", None, None, None, NOW, NOW,
        )
        self.cursor.lastrowid = item.sponsorship_id
        self.cursor.fetchone.side_effect = [
            asdict(self.event), asdict(self.sponsor), asdict(item),
        ]
        result = self.sponsorships.create_sponsorship(SponsorshipInput(
            3, 2, Decimal("0.100"),
        ))
        self.assertEqual(result, item)
        event, sponsor, insert, readback = self.cursor.execute.call_args_list
        self.assertTrue(event.args[0].endswith("FOR UPDATE"))
        self.assertTrue(sponsor.args[0].endswith("FOR UPDATE"))
        self.assertEqual((event.args[1], sponsor.args[1]), ((3,), (2,)))
        self.assertEqual(
            insert.args[1][2].as_tuple(), Decimal("0.10").as_tuple(),
        )
        self.assertEqual(
            insert.args[1], (3, 2, item.amount, "pledged", None, None, None),
        )
        self.assertEqual(readback.args[1], (9,))
        self.connection.commit.assert_called_once_with()
        self.connection.rollback.assert_not_called()
        self.connection.close.assert_called_once_with()

    def test_delete_rejects_record_moved_after_initial_read(self) -> None:
        original = Sponsorship(
            9, 3, 2, Decimal("0.10"), "pledged", None, None, None, NOW, NOW,
        )
        moved = replace(original, event_id=4)
        self.cursor.fetchone.side_effect = [
            asdict(original), asdict(self.event), asdict(moved),
        ]
        with self.assertRaises(SponsorshipChangedError):
            self.sponsorships.delete_sponsorship(9)
        self.assertEqual(self.cursor.execute.call_count, 3)
        self.assertTrue(all(
            call.args[0].startswith("SELECT")
            for call in self.cursor.execute.call_args_list
        ))
        self.connection.rollback.assert_called_once_with()
        self.connection.commit.assert_not_called()
