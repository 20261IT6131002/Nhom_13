"""Kiểm thử đơn vị cho các thành phần giao diện quản lý địa điểm."""

from __future__ import annotations

from datetime import datetime
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import MagicMock, patch

from event_manager.ui.main_window import NAVIGATION_ITEMS, MainWindow
from event_manager.ui.theme import setup_theme
from event_manager.ui.views.venue_dialog import VenueDialog
from event_manager.ui.views.venue_view import (
    FILTER_ACTIVE,
    FILTER_ALL,
    FILTER_INACTIVE,
    VenueView,
)
from event_manager.ui.worker import run_async
from event_manager.venue import Venue, VenueInput


_SHARED_ROOT: tk.Tk | None = None


def get_tk_root() -> tk.Tk:
    """Trả về cửa sổ Tkinter gốc dùng chung cho kiểm thử đơn vị."""
    global _SHARED_ROOT
    if _SHARED_ROOT is None:
        _SHARED_ROOT = tk.Tk()
        _SHARED_ROOT.withdraw()
    return _SHARED_ROOT


class UiThemeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()

    def test_setup_theme_configures_styles(self) -> None:
        style = ttk.Style(self.root)
        setup_theme(style)
        self.assertEqual(style.theme_use(), "clam")
        self.assertTrue(style.lookup("App.TFrame", "background"))

    def test_run_async_executes_success_callback(self) -> None:
        result_holder = []

        def task() -> str:
            return "ket_qua"

        def on_success(res: str) -> None:
            result_holder.append(res)

        def on_error(_exc: Exception) -> None:
            pass

        run_async(self.root, task, on_success, on_error, poll_interval_ms=10)

        # Chờ queue và after hoàn tất
        for _ in range(20):
            self.root.update()
            if result_holder:
                break
            self.root.after(20)

        self.assertEqual(result_holder, ["ket_qua"])

    def test_run_async_executes_error_callback(self) -> None:
        error_holder = []

        def task() -> None:
            raise ValueError("Lỗi thử nghiệm")

        def on_success(_res: None) -> None:
            pass

        def on_error(exc: Exception) -> None:
            error_holder.append(str(exc))

        run_async(self.root, task, on_success, on_error, poll_interval_ms=10)

        for _ in range(20):
            self.root.update()
            if error_holder:
                break
            self.root.after(20)

        self.assertEqual(error_holder, ["Lỗi thử nghiệm"])


class VenueDialogValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.mock_service = MagicMock()
        self.dialog = VenueDialog(self.root, self.mock_service)

    def tearDown(self) -> None:
        self.dialog.destroy()

    def test_rejects_empty_name(self) -> None:
        self.dialog._name_var.set("   ")
        self.dialog._address_var.set("123 Đường Láng")
        self.dialog._capacity_var.set("100")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("tên địa điểm", self.dialog._error_var.get().lower())

    def test_rejects_name_exceeding_limit(self) -> None:
        self.dialog._name_var.set("A" * 151)
        self.dialog._address_var.set("123 Đường Láng")
        self.dialog._capacity_var.set("100")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("150 ký tự", self.dialog._error_var.get())

    def test_rejects_empty_address(self) -> None:
        self.dialog._name_var.set("Hội trường A")
        self.dialog._address_var.set("   ")
        self.dialog._capacity_var.set("100")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("địa chỉ", self.dialog._error_var.get().lower())

    def test_rejects_non_integer_capacity(self) -> None:
        self.dialog._name_var.set("Hội trường A")
        self.dialog._address_var.set("123 Đường Láng")
        self.dialog._capacity_var.set("abc")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("số nguyên", self.dialog._error_var.get().lower())

    def test_rejects_zero_or_negative_capacity(self) -> None:
        self.dialog._name_var.set("Hội trường A")
        self.dialog._address_var.set("123 Đường Láng")
        self.dialog._capacity_var.set("0")
        result = self.dialog._validate_client()
        self.assertIsNone(result)
        self.assertIn("sức chứa", self.dialog._error_var.get().lower())

    def test_accepts_valid_inputs(self) -> None:
        self.dialog._name_var.set("  Trung tâm Hội nghị Quốc gia  ")
        self.dialog._address_var.set("  57 Phạm Hùng, Hà Nội  ")
        self.dialog._capacity_var.set("  2000  ")
        self.dialog._phone_var.set("  02438383838  ")
        self.dialog._desc_text.delete("1.0", tk.END)
        self.dialog._desc_text.insert("1.0", "Hội trường hiện đại")

        result = self.dialog._validate_client()
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.name, "Trung tâm Hội nghị Quốc gia")
        self.assertEqual(result.address, "57 Phạm Hùng, Hà Nội")
        self.assertEqual(result.capacity, 2000)
        self.assertEqual(result.contact_phone, "02438383838")
        self.assertEqual(result.description, "Hội trường hiện đại")

    def test_dialog_loads_existing_venue_for_edit(self) -> None:
        sample = Venue(
            venue_id=99,
            name="Cung Điền kinh",
            address="Trần Hữu Dực",
            capacity=3000,
            contact_phone="0988776655",
            description="Có điều hòa trung tâm",
            is_active=True,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        edit_dialog = VenueDialog(self.root, self.mock_service, venue=sample)
        try:
            self.assertEqual(edit_dialog._name_var.get(), "Cung Điền kinh")
            self.assertEqual(edit_dialog._address_var.get(), "Trần Hữu Dực")
            self.assertEqual(edit_dialog._capacity_var.get(), "3000")
            self.assertEqual(edit_dialog._phone_var.get(), "0988776655")
            desc = edit_dialog._desc_text.get("1.0", tk.END).strip()
            self.assertEqual(desc, "Có điều hòa trung tâm")
        finally:
            edit_dialog.destroy()


class VenueViewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()
        self.mock_service = MagicMock()
        self.sample_venues = [
            Venue(
                venue_id=1,
                name="Trung tâm A",
                address="123 Cầu Giấy",
                capacity=500,
                contact_phone="0901234567",
                description="Mô tả A",
                is_active=True,
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
            Venue(
                venue_id=2,
                name="Nhà thi đấu B",
                address="456 Hoàng Mai",
                capacity=1500,
                contact_phone=None,
                description=None,
                is_active=False,
                created_at=datetime.now(),
                updated_at=datetime.now(),
            ),
        ]
        with patch.object(VenueView, "refresh"):
            self.view = VenueView(self.root, service=self.mock_service)

    def tearDown(self) -> None:
        self.view.destroy()

    def test_render_venues_populates_treeview(self) -> None:
        self.view._is_loading = False
        self.view._render_venues(self.sample_venues)
        children = self.view._tree.get_children()
        self.assertEqual(len(children), 2)
        self.assertIn("2 địa điểm", self.view._count_var.get())

        row1 = self.view._tree.item(children[0])
        self.assertEqual(row1["values"][1], "Trung tâm A")
        self.assertEqual(int(row1["values"][3]), 500)
        self.assertEqual(row1["values"][5], "Đang hoạt động")

        row2 = self.view._tree.item(children[1])
        self.assertEqual(row2["values"][1], "Nhà thi đấu B")
        self.assertEqual(row2["values"][4], "-")
        self.assertEqual(row2["values"][5], "Ngừng hoạt động")

    def test_render_empty_venues(self) -> None:
        self.view._is_loading = False
        self.view._render_venues([])
        children = self.view._tree.get_children()
        self.assertEqual(len(children), 0)
        self.assertIn("0 địa điểm", self.view._count_var.get())

    def test_selection_updates_buttons_for_active_venue(self) -> None:
        self.view._is_loading = False
        self.view._render_venues(self.sample_venues)
        self.view._tree.selection_set("1")
        self.view._on_tree_select(MagicMock())

        self.assertEqual(str(self.view._btn_edit["state"]), "normal")
        self.assertEqual(str(self.view._btn_delete["state"]), "normal")
        self.assertEqual(str(self.view._btn_toggle_active["state"]), "normal")
        self.assertEqual(
            str(self.view._btn_toggle_active["text"]), "Ngừng sử dụng"
        )

    def test_selection_updates_buttons_for_inactive_venue(self) -> None:
        self.view._is_loading = False
        self.view._render_venues(self.sample_venues)
        self.view._tree.selection_set("2")
        self.view._on_tree_select(MagicMock())

        self.assertEqual(str(self.view._btn_edit["state"]), "normal")
        self.assertEqual(str(self.view._btn_delete["state"]), "normal")
        self.assertEqual(str(self.view._btn_toggle_active["state"]), "normal")
        self.assertEqual(
            str(self.view._btn_toggle_active["text"]), "Kích hoạt lại"
        )

    def test_refresh_resets_filters(self) -> None:
        self.view._search_var.set("Hà Nội")
        self.view._filter_var.set(FILTER_INACTIVE)
        with patch.object(self.view, "refresh") as mock_refresh:
            self.view._on_refresh()
            self.assertEqual(self.view._search_var.get(), "")
            self.assertEqual(self.view._filter_var.get(), FILTER_ALL)
            mock_refresh.assert_called_once()


class MainWindowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = get_tk_root()

    def test_venues_item_present_in_navigation(self) -> None:
        keys = [item[0] for item in NAVIGATION_ITEMS]
        self.assertIn("venues", keys)

    def test_main_window_renders_venue_view(self) -> None:
        mock_service = MagicMock()
        window = MainWindow(self.root, venue_service=mock_service)
        try:
            with patch.object(VenueView, "refresh"):
                window.show_page("venues")
                children = window._content_panel.winfo_children()
                self.assertEqual(len(children), 1)
                self.assertIsInstance(children[0], VenueView)

            window.show_page("overview")
            children = window._content_panel.winfo_children()
            self.assertEqual(len(children), 1)
            self.assertNotIsInstance(children[0], VenueView)
        finally:
            window.destroy()
