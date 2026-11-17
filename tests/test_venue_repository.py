"""Kiểm thử SQL và quản lý cursor mà không ghi MySQL thật."""

import unittest
from datetime import datetime
from unittest.mock import MagicMock

from event_manager.venue import VenueInput
from event_manager.venue_repository import VenueRepository


class VenueRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = MagicMock()
        self.cursor = self.connection.cursor.return_value
        self.repository = VenueRepository(self.connection)
        self.data = VenueInput("Hội trường A", "Hà Nội", 100)
        self.row = {
            "venue_id": 1, "name": "Hội trường A", "address": "Hà Nội",
            "capacity": 100, "contact_phone": None, "description": None,
            "is_active": 1, "created_at": datetime(2026, 1, 1),
            "updated_at": datetime(2026, 1, 1),
        }
        self.cursor.fetchone.return_value = self.row
        self.cursor.fetchall.return_value = [self.row]

    def test_list_maps_rows_and_orders_results(self) -> None:
        venues = self.repository.list_venues()

        self.assertEqual(len(venues), 1)
        self.assertEqual(venues[0].venue_id, 1)
        self.assertEqual(venues[0].name, "Hội trường A")
        self.assertIs(venues[0].is_active, True)
        query, parameters = self.cursor.execute.call_args.args
        self.assertIn("ORDER BY name, venue_id", query)
        self.assertEqual(parameters, ())
        self.cursor.close.assert_called_once_with()

    def test_search_escapes_like_wildcards_and_uses_parameters(self) -> None:
        search = "x!%_' OR 1=1 --"
        self.repository.list_venues(search, False)

        query, parameters = self.cursor.execute.call_args.args
        self.assertNotIn(search, query)
        self.assertIn("name LIKE %s", query)
        self.assertIn("address LIKE %s", query)
        self.assertIn("is_active = %s", query)
        self.assertEqual(
            parameters,
            ("%x!!!%!_' OR 1=1 --%", "%x!!!%!_' OR 1=1 --%", False),
        )

    def test_filters_both_active_states_and_empty_results(self) -> None:
        self.cursor.fetchall.return_value = []
        for active in (True, False):
            with self.subTest(active=active):
                self.assertEqual(self.repository.list_venues("", active), [])
                self.assertEqual(
                    self.cursor.execute.call_args.args[1], (active,),
                )

    def test_get_returns_none_when_missing(self) -> None:
        self.cursor.fetchone.return_value = None
        self.assertIsNone(self.repository.get(1))

    def test_get_locks_only_when_requested(self) -> None:
        for lock in (False, True):
            with self.subTest(lock=lock):
                self.repository.get(1, for_update=lock)
                query, parameters = self.cursor.execute.call_args.args
                self.assertEqual("FOR UPDATE" in query, lock)
                self.assertEqual(parameters, (1,))

    def test_create_uses_parameters_and_returns_id(self) -> None:
        self.cursor.lastrowid = 7
        data = VenueInput("O'Brien", "Địa chỉ", 50, "0123", "Mô tả")

        self.assertEqual(self.repository.create(data), 7)

        query, parameters = self.cursor.execute.call_args.args
        self.assertNotIn(data.name, query)
        self.assertEqual(
            parameters, ("O'Brien", "Địa chỉ", 50, "0123", "Mô tả"),
        )
        self.cursor.close.assert_called_once_with()

    def test_update_preserves_status_and_identity(self) -> None:
        self.repository.update(8, self.data)
        query, parameters = self.cursor.execute.call_args.args
        self.assertNotIn("is_active", query)
        self.assertEqual(
            parameters, ("Hội trường A", "Hà Nội", 100, None, None, 8),
        )
        self.assertIn("WHERE venue_id = %s", query)

    def test_set_active_only_changes_venue_status(self) -> None:
        self.repository.set_active(8, False)
        query, parameters = self.cursor.execute.call_args.args
        self.assertEqual(parameters, (False, 8))
        self.assertIn("UPDATE venues SET is_active = %s", query)
        self.assertNotIn("events", query)
        self.cursor.execute.assert_called_once()

    def test_delete_targets_one_id(self) -> None:
        self.repository.delete(8)
        self.cursor.execute.assert_called_once_with(
            "DELETE FROM venues WHERE venue_id = %s", (8,),
        )

    def test_has_events_checks_all_statuses_with_lock(self) -> None:
        for row, expected in (((4,), True), (None, False)):
            with self.subTest(row=row):
                self.cursor.fetchone.return_value = row
                self.assertEqual(self.repository.has_events(8), expected)
                query, parameters = self.cursor.execute.call_args.args
                self.assertNotIn("status", query)
                self.assertIn("FOR UPDATE", query)
                self.assertEqual(parameters, (8,))

    def test_capacity_requirements_locks_and_counts_each_event(self) -> None:
        self.cursor.fetchall.side_effect = [
            [{"event_id": 2, "capacity_limit": 30},
             {"event_id": 3, "capacity_limit": None}],
            [{"registration_id": 5}, {"registration_id": 6}],
            [],
        ]

        self.assertEqual(
            self.repository.capacity_requirements(8), [(30, 2), (0, 0)],
        )

        calls = self.cursor.execute.call_args_list
        self.assertEqual(calls[0].args[1], (8, "draft", "scheduled"))
        self.assertIn("ORDER BY event_id FOR UPDATE", calls[0].args[0])
        self.assertEqual(calls[1].args[1], (2, "cancelled"))
        self.assertEqual(calls[2].args[1], (3, "cancelled"))
        self.assertIn("status <> %s", calls[1].args[0])
        self.assertIn("FOR UPDATE", calls[1].args[0])
        self.cursor.close.assert_called_once_with()

    def test_no_capacity_requirements_without_active_events(self) -> None:
        self.cursor.fetchall.return_value = []
        self.assertEqual(self.repository.capacity_requirements(8), [])
        self.cursor.execute.assert_called_once()

    def test_all_operations_close_cursor_on_query_error(self) -> None:
        operations = (
            lambda: self.repository.list_venues(),
            lambda: self.repository.get(1),
            lambda: self.repository.create(self.data),
            lambda: self.repository.update(1, self.data),
            lambda: self.repository.delete(1),
            lambda: self.repository.set_active(1, False),
            lambda: self.repository.has_events(1),
            lambda: self.repository.capacity_requirements(1),
        )
        for index, operation in enumerate(operations):
            with self.subTest(operation=index):
                self.cursor.reset_mock()
                self.cursor.execute.side_effect = RuntimeError("query failed")
                with self.assertRaises(RuntimeError):
                    operation()
                self.cursor.close.assert_called_once_with()
        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_not_called()
        self.connection.close.assert_not_called()

    def test_read_failure_closes_cursor(self) -> None:
        self.cursor.fetchall.side_effect = RuntimeError("read failed")
        with self.assertRaises(RuntimeError):
            self.repository.list_venues()
        self.cursor.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
