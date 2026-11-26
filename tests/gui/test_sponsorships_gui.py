"""Luồng quản lý tài trợ qua widget Tkinter và worker."""

from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from threading import Event as ThreadEvent
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import Mock
from uuid import uuid4

from event_manager.database import (
    DatabaseOperationError, DatabaseUnavailableError,
)
from event_manager.event import Event, EventInput
from event_manager.event_service import EventService
from event_manager.sponsorship import (
    Sponsor, SponsorInput, SponsorNotFoundError, Sponsorship,
    SponsorshipInput, SponsorshipNotFoundError, SponsorshipTotals,
)
from event_manager.sponsorship_service import (
    SponsorshipService, SponsorService,
)
from event_manager.ui.main_window import MainWindow
from event_manager.ui.views.sponsorship_dialog import (
    SponsorDialog, SponsorshipDialog,
)
from event_manager.ui.views.sponsorship_view import SponsorshipView
from event_manager.venue import VenueInput
from event_manager.venue_service import VenueService
from mysql_support import TestDatabaseClient
from tk_support import TkGuiCase, enter_text


START = datetime(2030, 5, 20, 9)
END = START + timedelta(hours=2)
RECEIVED = datetime(2030, 5, 20, 11, 20, 31)
PRIVATE = (
    "SELECT *", "host=internal.invalid", "password=sample", "token=sample",
)


def choose(combo: ttk.Combobox, index: int) -> None:
    combo.current(index)
    combo.event_generate("<<ComboboxSelected>>")


def choose_id(combo: ttk.Combobox, record_id: int) -> None:
    (index,) = (
        i for i, label in enumerate(combo["values"])
        if f"[#{record_id}]" in label
    )
    choose(combo, index)


def set_text(widget: tk.Text, text: str) -> None:
    widget.delete("1.0", tk.END)
    widget.insert("1.0", text)


class SponsorshipGuiCase(TkGuiCase):
    def open_view(self) -> None:
        self.window = MainWindow(
            self.root, event_service=self.events,
            sponsor_service=self.sponsors,
            sponsorship_service=self.service,
        )
        self.window.pack(fill=tk.BOTH, expand=True)
        self.window._navigation_buttons["sponsors"].invoke()
        self.view, = self.window._content_panel.winfo_children()
        self.assertIsInstance(self.view, SponsorshipView)
        self.wait_for_lists()

    def wait_for_lists(self) -> None:
        self.wait_for(
            lambda: not self.view._loading_sponsors
            and not self.view._loading_sponsorships and not self.view._writing,
            "tải xong danh sách tài trợ",
        )

    def select_tab(self, index: int) -> None:
        self.view.notebook.select(index)
        self.root.update()
        self.assertEqual(self.view.notebook.index("current"), index)

    def select_row(self, tree: ttk.Treeview, record_id: int) -> None:
        tree.selection_set(str(record_id))
        self.root.update()
        self.assertEqual(tree.selection(), (str(record_id),))

    def select_event(self, event_id: int) -> None:
        choose_id(self.view.event_filter, event_id)
        self.wait_for_lists()

    def click_filter(self, combo: ttk.Combobox, label: str) -> None:
        (button,) = (
            child for child in combo.master.winfo_children()
            if isinstance(child, ttk.Button) and child.cget("text") == label
        )
        button.invoke()
        self.wait_for_lists()

    def dialog(self, button: ttk.Button, kind: type[tk.Toplevel]):
        self.assertTrue(button.instate(["!disabled"]), button.cget("text"))
        button.invoke()
        (dialog,) = [
            child for child in self.view.winfo_children()
            if isinstance(child, kind)
        ]
        self.root.update()
        return dialog

    def save(self, dialog: SponsorDialog | SponsorshipDialog) -> None:
        dialog.save_button.invoke()
        self.wait_for(lambda: not dialog.winfo_exists(), "lưu form thành công")
        self.wait_for_lists()

    def expect_error(self, dialog, message: str) -> None:
        dialog.save_button.invoke()
        self.wait_for(
            lambda: dialog.winfo_exists()
            and dialog.save_button.instate(["!disabled"])
            and message in dialog._error.cget("text"),
            message,
        )

    def assert_summary(
        self, committed: str, received: str, pending: str,
    ) -> None:
        self.assertEqual(
            [value.get() for value in self.view.summary_values],
            [f"{money} VNĐ" for money in (committed, received, pending)],
        )

    def assert_safe(self, text: str) -> None:
        for marker in PRIVATE:
            self.assertNotIn(marker, text)


class SponsorshipWidgetTests(SponsorshipGuiCase):
    def setUp(self) -> None:
        super().setUp()
        self.sponsors = Mock(spec=SponsorService)
        self.service = Mock(spec=SponsorshipService)
        self.events = Mock(spec=EventService)
        self.event = Event(
            1, 1, "Hội thảo", None, START, END, None, Decimal("50.00"),
            "scheduled", START, START,
        )
        self.other = replace(self.event, event_id=2, title="Triển lãm")
        self.sponsor = Sponsor(
            7, "Nhà tài trợ", None, None, None, None, None, True, START, START,
        )
        self.item = Sponsorship(
            10, 1, 7, Decimal("0.20"), "pledged", "Logo", None, "Ghi chú",
            START, START,
        )
        self.events.list_events.return_value = [self.event, self.other]
        self.sponsors.list_sponsors.return_value = [self.sponsor]
        self.service.list_sponsorships.return_value = [self.item]
        self.service.totals_for_event.return_value = SponsorshipTotals(
            Decimal("0.20"), Decimal("0.00"),
        )

    def test_empty_tabs_and_validation_through_save_widgets(self) -> None:
        self.service.list_sponsorships.return_value = []
        self.sponsors.list_sponsors.side_effect = (
            lambda search="", active=None: [] if search else [self.sponsor]
        )
        self.open_view()
        self.assertEqual(self.view.notebook.index("current"), 0)
        self.assertEqual(self.view.sponsorship_tree.get_children(), ())
        self.assertIn("Chọn một sự kiện", self.view.summary_context.get())
        self.service.totals_for_event.assert_not_called()
        self.select_tab(1)
        enter_text(self.view.search_entry, "Không khớp")
        self.click_filter(self.view.activity_filter, "Tìm kiếm")
        self.assertEqual(self.view.sponsor_tree.get_children(), ())
        self.assertIn("Không có", self.view.sponsor_count.get())
        sponsor = self.dialog(self.view.add_sponsor_button, SponsorDialog)
        self.expect_error(sponsor, "tên nhà tài trợ")
        enter_text(sponsor.name_entry, "Đối tác")
        enter_text(sponsor.email_entry, "sai")
        self.expect_error(sponsor, "tên@miền")
        self.sponsors.create_sponsor.assert_not_called()
        sponsor.cancel_button.invoke()
        self.select_tab(0)
        form = self.dialog(self.view.add_sponsorship_button, SponsorshipDialog)
        self.expect_error(form, "chọn sự kiện và nhà tài trợ")
        choose_id(form.event_combo, 1)
        choose_id(form.sponsor_combo, 7)
        for value in (
            "0", "-1", "0,10", "1.000,25", "0.101", "10000000000000.00",
            "0,100",
        ):
            with self.subTest(amount=value):
                enter_text(form.amount_entry, value)
                form.save_button.invoke()
                self.assertIn("tiền", str(form._error.cget("text")).lower())
                self.assertTrue(form.save_button.instate(["!disabled"]))
        self.service.create_sponsorship.assert_not_called()

    def test_receive_blocks_keys_and_recovers_from_error(self) -> None:
        self.root.deiconify()
        self.open_view()
        self.select_row(self.view.sponsorship_tree, 10)
        form = self.dialog(self.view.receive_button, SponsorshipDialog)
        enter_text(form.received_entry, RECEIVED.isoformat(sep=" "))
        started, release = ThreadEvent(), ThreadEvent()
        self.addCleanup(release.set)
        saved = replace(self.item, status="received", received_at=RECEIVED)

        def receive(_item_id, _data):
            if not started.is_set():
                started.set()
                if not release.wait(8):
                    raise TimeoutError("Chưa giải phóng worker nhận tài trợ.")
                raise DatabaseOperationError("Deadlock " + " ".join(PRIVATE))
            self.service.list_sponsorships.return_value = [saved]
            return saved

        self.service.update_sponsorship.side_effect = receive
        form.save_button.invoke()
        self.wait_for(started.is_set, "worker nhận tài trợ bắt đầu")
        keys = []
        form.bind_class(
            "ReceiveProbe", "<Return>", lambda _: keys.append("Enter"),
        )
        form.bind_class(
            "ReceiveProbe", "<Escape>", lambda _: keys.append("Escape"),
        )
        form.bindtags(("ReceiveProbe", *form.bindtags()))
        form.focus_force()
        self.root.update()
        for _ in range(2):
            form.save_button.invoke()
            form.event_generate("<Return>")
        form.event_generate("<Escape>")
        self.assertEqual(keys, ["Enter", "Enter", "Escape"])
        self.assertTrue(form.winfo_exists())
        form.tk.call(form.protocol("WM_DELETE_WINDOW"))
        self.assertTrue(form.winfo_exists())
        self.assertEqual(self.service.update_sponsorship.call_count, 1)
        release.set()
        self.wait_for(
            lambda: "cơ sở dữ liệu" in form._error.cget("text"),
            "lỗi transaction hiển thị",
        )
        self.assert_safe(form._error.cget("text"))
        self.assertEqual(
            form.received_entry.get(), RECEIVED.isoformat(sep=" "),
        )
        tree = self.view.sponsorship_tree
        self.assertEqual(tree.set("10", "status"), "Đã cam kết")
        self.info.assert_not_called()
        self.save(form)
        self.assertEqual(self.service.update_sponsorship.call_count, 2)
        self.assertEqual(tree.set("10", "status"), "Đã nhận")
        self.select_row(self.view.sponsorship_tree, 10)
        self.assertTrue(self.view.receive_button.instate(["disabled"]))

    def test_toolbar_mutations_ignore_reselection_and_repeat(self) -> None:
        self.open_view()
        for tab, tree, key, button, operation in (
            (1, self.view.sponsor_tree, 7, self.view.toggle_sponsor_button,
             self.sponsors.update_sponsor),
            (1, self.view.sponsor_tree, 7, self.view.delete_sponsor_button,
             self.sponsors.delete_sponsor),
            (0, self.view.sponsorship_tree, 10, self.view.cancel_button,
             self.service.update_sponsorship),
            (0, self.view.sponsorship_tree, 10,
             self.view.delete_sponsorship_button,
             self.service.delete_sponsorship),
        ):
            with self.subTest(action=button.cget("text")):
                self.select_tab(tab)
                self.select_row(tree, key)
                started, release = ThreadEvent(), ThreadEvent()
                self.addCleanup(release.set)

                def fail(*_args):
                    started.set()
                    if not release.wait(8):
                        raise TimeoutError("Chưa giải phóng worker ghi.")
                    raise DatabaseOperationError(" ".join(PRIVATE))

                operation.side_effect = fail
                self.confirm.reset_mock()
                self.error.reset_mock()
                button.invoke()
                self.wait_for(started.is_set, "worker ghi bắt đầu")
                tree.selection_remove(str(key))
                self.select_tab(1 - tab)
                self.select_tab(tab)
                self.select_row(tree, key)
                self.assertTrue(button.instate(["disabled"]))
                button.invoke()
                operation.assert_called_once()
                self.confirm.assert_called_once()
                release.set()
                self.wait_for(lambda: self.error.called, "lỗi ghi hiển thị")
                self.assert_safe(self.error.call_args.args[1])
                self.assertTrue(tree.exists(str(key)))
                self.assertTrue(button.instate(["!disabled"]))
                self.info.assert_not_called()

    def test_stale_filter_and_view_destruction_with_real_worker(self) -> None:
        entered, release, returned = (
            ThreadEvent(), ThreadEvent(), ThreadEvent(),
        )
        self.addCleanup(release.set)
        newer = replace(self.item, sponsorship_id=11, event_id=2)
        self.open_view()

        def load(event_id, _sponsor_id, _status):
            if event_id == 1:
                entered.set()
                if not release.wait(8):
                    raise TimeoutError("Chưa giải phóng worker truy vấn.")
                returned.set()
                return [self.item]
            return [newer]

        self.service.list_sponsorships.side_effect = load
        self.service.totals_for_event.side_effect = lambda event_id: (
            SponsorshipTotals(Decimal(f"0.{event_id}0"), Decimal("0.00"))
        )
        choose_id(self.view.event_filter, 1)
        self.wait_for(entered.is_set, "truy vấn cũ bắt đầu")
        self.select_tab(1)
        self.select_tab(0)
        self.select_event(2)
        self.assertEqual(self.view.sponsorship_tree.get_children(), ("11",))
        release.set()
        self.wait_for(
            lambda: returned.is_set()
            and not self.root.tk.call("after", "info"),
            "callback cũ đã hoàn tất",
        )
        self.assertEqual(self.view.sponsorship_tree.get_children(), ("11",))
        self.assertIn(self.other.title, self.view.summary_context.get())
        self.assert_summary("0.20", "0.00", "0.20")

        entered.clear()
        release.clear()
        returned.clear()
        choose_id(self.view.event_filter, 1)
        self.wait_for(entered.is_set, "worker trước khi rời màn hình")
        timers = self.pending_timers()
        self.assertTrue(timers)
        self.window._navigation_buttons["overview"].invoke()
        self.assertFalse(self.view.winfo_exists())
        self.assertFalse(timers & self.pending_timers())
        release.set()
        self.wait_for(
            returned.is_set, "worker đã trả kết quả sau khi rời trang",
        )
        self.error.assert_not_called()

    def pending_timers(self) -> set[str]:
        return set(self.root.tk.splitlist(self.root.tk.call("after", "info")))

    def test_summary_connection_error_shows_dashes_and_retries(self) -> None:
        self.open_view()
        self.service.totals_for_event.side_effect = DatabaseUnavailableError(
            " ".join(PRIVATE)
        )
        self.select_event(1)
        self.error.assert_called_once()
        self.assert_safe(self.error.call_args.args[1])
        self.assertEqual(
            [v.get() for v in self.view.summary_values], ["—"] * 3,
        )
        self.assertIn("Không thể tải", self.view.summary_context.get())
        self.service.totals_for_event.side_effect = None
        self.select_event(1)
        self.assert_summary("0.20", "0.00", "0.20")


class SponsorshipMySQLGuiTests(SponsorshipGuiCase):
    database: TestDatabaseClient | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if cls.database is None:
            raise unittest.SkipTest("Dùng python run_all_tests.py.")
        super().setUpClass()

    def setUp(self) -> None:
        super().setUp()
        self.prefix = f"sponsor_gui_{uuid4().hex}_"
        self.sponsors = SponsorService(self.database)
        self.service = SponsorshipService(self.database)
        self.events = EventService(self.database)
        self.venues = VenueService(self.database)
        self.addCleanup(self.cleanup_data)

    def cleanup_data(self) -> None:
        prefix = (len(self.prefix), self.prefix)
        with self.database.transaction() as connection:
            with closing(connection.cursor()) as cursor:
                cursor.execute(
                    "DELETE x FROM sponsorships x "
                    "JOIN sponsors s ON s.sponsor_id = x.sponsor_id "
                    "JOIN events e ON e.event_id = x.event_id "
                    "WHERE LEFT(s.name, %s) = %s AND LEFT(e.title, %s) = %s",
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
                        f"WHERE LEFT({column}, %s) = %s", prefix,
                    )
                    self.assertEqual(cursor.fetchone()[0], 0, table)

    def event(self, suffix: str, status: str = "draft") -> Event:
        title = self.prefix + suffix
        venue = self.venues.create_venue(
            VenueInput(title, "Phòng kiểm thử", 30),
        )
        event = self.events.create_event(EventInput(
            venue.venue_id, title, START, END, budget=Decimal("0.15"),
        ))
        if status == "completed":
            self.events.set_status(event.event_id, "scheduled")
        if status != "draft":
            event = self.events.set_status(event.event_id, status)
        return event

    def sponsor(self, suffix: str, *, active: bool = True) -> Sponsor:
        return self.sponsors.create_sponsor(SponsorInput(
            self.prefix + suffix, is_active=active,
        ))

    def pledge(
        self, event: Event, sponsor: Sponsor, amount: str,
    ) -> Sponsorship:
        return self.service.create_sponsorship(SponsorshipInput(
            event.event_id, sponsor.sponsor_id, Decimal(amount),
            benefits="Logo", notes="Ban đầu",
        ))

    def create_form(self, event: Event, sponsor: Sponsor, amount: str):
        form = self.dialog(self.view.add_sponsorship_button, SponsorshipDialog)
        choose_id(form.event_combo, event.event_id)
        choose_id(form.sponsor_combo, sponsor.sponsor_id)
        enter_text(form.amount_entry, amount)
        return form

    def sponsor_action(self, sponsor: Sponsor, button: ttk.Button) -> None:
        self.select_row(self.view.sponsor_tree, sponsor.sponsor_id)
        self.assertTrue(button.instate(["!disabled"]))
        button.invoke()
        self.wait_for_lists()

    def pledge_action(self, item: Sponsorship, button: ttk.Button) -> None:
        self.select_row(self.view.sponsorship_tree, item.sponsorship_id)
        self.assertTrue(button.instate(["!disabled"]))
        button.invoke()
        self.wait_for_lists()

    def test_sponsor_crud_search_collation_and_confirmation(self) -> None:
        self.open_view()
        self.select_tab(1)
        tree = self.view.sponsor_tree
        name = self.prefix + "Thiết bị"
        contact = self.prefix + "Hà An"
        email = self.prefix + "an@example.invalid"
        phone = "+84 " + str(int(self.prefix[-17:-1], 16))[-10:]
        form = self.dialog(self.view.add_sponsor_button, SponsorDialog)
        for field, value in (
            (form.name_entry, name), (form.contact_entry, contact),
            (form.email_entry, email), (form.phone_entry, phone),
        ):
            enter_text(field, value)
        self.save(form)
        (item,) = self.sponsors.list_sponsors(self.prefix)
        key = str(item.sponsor_id)
        self.assertEqual(
            (item.name, item.contact_person, item.email, item.phone),
            (name, contact, email, phone),
        )
        for term in (name, contact, email, phone):
            with self.subTest(search=term):
                enter_text(self.view.search_entry, term)
                self.click_filter(self.view.activity_filter, "Tìm kiếm")
                self.assertEqual(tree.get_children(), (key,))
        self.click_filter(self.view.activity_filter, "Làm mới")
        self.assertEqual(self.view.search_entry.get(), "")
        self.assertEqual(self.view.activity_filter.current(), 0)
        self.select_row(tree, item.sponsor_id)
        detail = self.dialog(self.view.detail_sponsor_button, SponsorDialog)
        self.assertEqual(detail.email_entry.get(), email)
        self.assertIsNone(detail.save_button)
        detail.cancel_button.invoke()

        duplicate = self.dialog(self.view.add_sponsor_button, SponsorDialog)
        enter_text(duplicate.name_entry, self.prefix + "THIET BI")
        self.expect_error(duplicate, "được sử dụng")
        duplicate.cancel_button.invoke()
        self.assertEqual(self.sponsors.list_sponsors(self.prefix), [item])

        self.select_row(tree, item.sponsor_id)
        edit = self.dialog(self.view.edit_sponsor_button, SponsorDialog)
        renamed = self.prefix + "Tên đã sửa"
        enter_text(edit.name_entry, renamed)
        enter_text(edit.address_entry, "Hà Nội")
        self.save(edit)
        updated = self.sponsors.get_sponsor(item.sponsor_id)
        self.assertEqual((updated.name, updated.address), (renamed, "Hà Nội"))
        self.assertEqual(tree.set(key, "name"), renamed)

        enter_text(self.view.search_entry, self.prefix)
        choose(self.view.activity_filter, 1)
        self.wait_for_lists()
        self.sponsor_action(item, self.view.toggle_sponsor_button)
        self.assertEqual(tree.get_children(), ())
        self.assertFalse(self.sponsors.get_sponsor(item.sponsor_id).is_active)
        choose(self.view.activity_filter, 2)
        self.wait_for_lists()
        self.assertEqual(tree.set(key, "active"), "Đã ngừng hoạt động")
        self.sponsor_action(item, self.view.toggle_sponsor_button)
        self.assertTrue(self.sponsors.get_sponsor(item.sponsor_id).is_active)
        self.assertFalse(tree.exists(key))
        choose(self.view.activity_filter, 0)
        self.wait_for_lists()
        self.confirm.return_value = False
        self.sponsor_action(item, self.view.delete_sponsor_button)
        self.assertTrue(tree.exists(key))
        self.assertEqual(
            self.sponsors.get_sponsor(item.sponsor_id).name, renamed,
        )
        self.confirm.return_value = True
        self.sponsor_action(item, self.view.delete_sponsor_button)
        self.assertIn(renamed, self.confirm.call_args.args[1])
        self.assertFalse(tree.exists(key))
        with self.assertRaises(SponsorNotFoundError):
            self.sponsors.get_sponsor(item.sponsor_id)

    def test_pledge_create_edit_filters_duplicate_and_delete(self) -> None:
        event = self.event("Hội thảo")
        other = self.event("Triển lãm", "scheduled")
        sponsor = self.sponsor("Ánh Dương")
        second = self.sponsor("Đối tác")
        remote = self.pledge(other, sponsor, "0.40")
        self.open_view()
        self.select_event(event.event_id)
        self.assert_summary("0.00", "0.00", "0.00")
        form = self.create_form(event, sponsor, "9,999,999,999,999.99")
        set_text(form.benefits_text, "Logo")
        self.save(form)
        (item,) = self.service.list_sponsorships(event.event_id)
        self.assertEqual(item.amount, Decimal("9999999999999.99"))
        self.assertEqual(item.status, "pledged")
        tree = self.view.sponsorship_tree
        key = str(item.sponsorship_id)
        self.assertEqual(tree.set(key, "event"), event.title)
        self.assertEqual(tree.set(key, "sponsor"), sponsor.name)
        maximum = "9,999,999,999,999.99"
        self.assert_summary(maximum, "0.00", maximum)

        form = self.create_form(event, sponsor, "0.10")
        self.expect_error(form, "đã có khoản tài trợ")
        self.assertEqual(
            self.service.list_sponsorships(event.event_id), [item],
        )
        form.cancel_button.invoke()
        self.select_row(tree, item.sponsorship_id)
        detail = self.dialog(
            self.view.detail_sponsorship_button, SponsorshipDialog,
        )
        self.assertEqual(detail.amount_entry.get(), "9999999999999.99")
        self.assertIn(event.title, detail.event_combo.get())
        self.assertIn(sponsor.name, detail.sponsor_combo.get())
        self.assertIsNone(detail.save_button)
        detail.cancel_button.invoke()

        edit = self.dialog(
            self.view.edit_sponsorship_button, SponsorshipDialog,
        )
        choose_id(edit.sponsor_combo, second.sponsor_id)
        enter_text(edit.amount_entry, "0.20")
        set_text(edit.notes_text, "Đã sửa")
        self.save(edit)
        updated = self.service.get_sponsorship(item.sponsorship_id)
        self.assertEqual(
            (updated.sponsor_id, updated.amount, updated.notes),
            (second.sponsor_id, Decimal("0.20"), "Đã sửa"),
        )
        self.assertEqual(tree.set(str(item.sponsorship_id), "amount"), "0.20")
        self.assert_summary("0.20", "0.00", "0.20")

        self.click_filter(self.view.event_filter, "Làm mới")
        self.assertEqual(self.view.event_filter.current(), 0)
        self.assertIn("Chọn một sự kiện", self.view.summary_context.get())
        choose_id(self.view.sponsor_filter, sponsor.sponsor_id)
        self.wait_for_lists()
        self.assertEqual(tree.get_children(), (str(remote.sponsorship_id),))
        self.select_event(event.event_id)
        self.assertEqual(tree.get_children(), ())
        self.assert_summary("0.20", "0.00", "0.20")
        choose_id(self.view.sponsor_filter, second.sponsor_id)
        choose(self.view.status_filter, 2)
        self.wait_for_lists()
        self.assertEqual(tree.get_children(), ())
        choose(self.view.status_filter, 1)
        self.wait_for_lists()
        self.assertEqual(tree.get_children(), (str(item.sponsorship_id),))
        self.confirm.return_value = False
        self.pledge_action(item, self.view.delete_sponsorship_button)
        self.assertEqual(
            self.service.get_sponsorship(item.sponsorship_id), updated,
        )
        self.confirm.return_value = True
        self.pledge_action(item, self.view.delete_sponsorship_button)
        self.assertIn("0.20 VNĐ", self.confirm.call_args.args[1])
        self.assertEqual(tree.get_children(), ())
        self.assert_summary("0.00", "0.00", "0.00")
        with self.assertRaises(SponsorshipNotFoundError):
            self.service.get_sponsorship(item.sponsorship_id)

    def test_receive_and_cancel_preserve_history_and_totals(self) -> None:
        event = self.event("Đối soát", "completed")
        sponsor = self.sponsor("Lịch sử")
        second = self.sponsor("Cam kết")
        incoming = self.pledge(event, sponsor, "0.10")
        withdrawn = self.pledge(event, second, "0.20")
        self.open_view()
        self.select_tab(1)
        self.sponsor_action(sponsor, self.view.delete_sponsor_button)
        self.assertIn("giữ lịch sử", self.error.call_args.args[1])
        self.sponsor_action(sponsor, self.view.toggle_sponsor_button)
        self.assertFalse(
            self.sponsors.get_sponsor(sponsor.sponsor_id).is_active,
        )
        self.select_tab(0)
        self.select_event(event.event_id)
        self.assert_summary("0.30", "0.00", "0.30")
        tree = self.view.sponsorship_tree
        key = str(incoming.sponsorship_id)
        self.assertEqual(tree.set(key, "sponsor"), sponsor.name)
        self.select_row(tree, incoming.sponsorship_id)
        receive = self.dialog(self.view.receive_button, SponsorshipDialog)
        self.assertEqual(receive.title(), "Xác nhận đã nhận")
        self.assertIn("ngừng hoạt động", receive.sponsor_combo.get())
        receive.cancel_button.invoke()
        self.assertEqual(
            self.service.get_sponsorship(incoming.sponsorship_id), incoming,
        )

        receive = self.dialog(self.view.receive_button, SponsorshipDialog)
        enter_text(receive.received_entry, "2030-02-30 11:20:31")
        self.expect_error(receive, "YYYY-MM-DD")
        enter_text(receive.received_entry, RECEIVED.isoformat(sep=" "))
        self.save(receive)
        self.assertEqual(tree.set(key, "status"), "Đã nhận")
        self.assertEqual(
            tree.set(key, "received"), RECEIVED.isoformat(sep=" "),
        )
        self.assert_summary("0.30", "0.10", "0.20")
        self.confirm.return_value = False
        self.pledge_action(withdrawn, self.view.cancel_button)
        self.assertEqual(
            self.service.get_sponsorship(withdrawn.sponsorship_id), withdrawn,
        )
        self.confirm.return_value = True
        self.pledge_action(withdrawn, self.view.cancel_button)
        self.assertIn("Hủy khoản tài trợ", self.confirm.call_args.args[1])
        cancelled_key = str(withdrawn.sponsorship_id)
        self.assertEqual(tree.set(cancelled_key, "status"), "Đã hủy")
        self.assert_summary("0.10", "0.10", "0.00")
        self.assertEqual(
            self.service.totals_for_event(event.event_id),
            SponsorshipTotals(Decimal("0.10"), Decimal("0.10")),
        )
        self.assertEqual(
            self.events.get_event(event.event_id).budget, Decimal("0.15"),
        )

        for original, status, received_at in (
            (incoming, "received", RECEIVED), (withdrawn, "cancelled", None),
        ):
            item_id = original.sponsorship_id
            self.select_row(tree, item_id)
            for button in (
                self.view.receive_button, self.view.cancel_button,
                self.view.delete_sponsorship_button,
            ):
                self.assertTrue(button.instate(["disabled"]))
                button.invoke()
            edit = self.dialog(
                self.view.edit_sponsorship_button, SponsorshipDialog,
            )
            self.assertTrue(edit.event_combo.instate(["disabled"]))
            self.assertTrue(edit.sponsor_combo.instate(["disabled"]))
            for widget in (edit.amount_entry, edit.received_entry):
                self.assertTrue(widget.instate(["readonly"]))
            (status_entry,) = (
                widget for widget in edit._body.winfo_children()
                if isinstance(widget, ttk.Entry)
                and widget.get() in ("Đã nhận", "Đã hủy")
            )
            self.assertTrue(status_entry.instate(["readonly"]))
            set_text(edit.benefits_text, "Đã đối soát")
            set_text(edit.notes_text, "Cập nhật")
            self.save(edit)
            stored = self.service.get_sponsorship(item_id)
            self.assertEqual(stored, replace(
                original, status=status, received_at=received_at,
                benefits="Đã đối soát", notes="Cập nhật",
                updated_at=stored.updated_at,
            ))

    def test_cancelled_event_choices_and_stale_forms(self) -> None:
        origin = self.event("Sẽ hủy", "scheduled")
        target = self.event("Đã hủy", "cancelled")
        valid = self.event("Đang xử lý")
        stale_target = self.event("Đích sẽ hủy")
        sponsor = self.sponsor("Đối tác")
        item = self.pledge(origin, sponsor, "0.10")
        movable = self.pledge(valid, sponsor, "0.20")
        self.open_view()
        self.select_event(target.event_id)
        form = self.dialog(self.view.add_sponsorship_button, SponsorshipDialog)
        self.assertEqual(form.event_combo.current(), -1)
        self.assertFalse(any(
            f"[#{target.event_id}]" in label
            for label in form.event_combo["values"]
        ))
        form.cancel_button.invoke()

        self.select_event(valid.event_id)
        self.select_row(self.view.sponsorship_tree, movable.sponsorship_id)
        edit = self.dialog(
            self.view.edit_sponsorship_button, SponsorshipDialog,
        )
        self.assertFalse(any(
            f"[#{target.event_id}]" in label
            for label in edit.event_combo["values"]
        ))
        choose_id(edit.event_combo, stale_target.event_id)
        self.events.set_status(stale_target.event_id, "cancelled")
        self.expect_error(edit, "sự kiện đã hủy")
        self.assertEqual(
            self.service.get_sponsorship(movable.sponsorship_id), movable,
        )
        edit.cancel_button.invoke()
        self.select_event(origin.event_id)
        self.select_row(self.view.sponsorship_tree, item.sponsorship_id)
        edit = self.dialog(
            self.view.edit_sponsorship_button, SponsorshipDialog,
        )
        choose_id(edit.event_combo, valid.event_id)
        self.events.set_status(origin.event_id, "cancelled")
        self.expect_error(edit, "sự kiện đã hủy")
        self.assertEqual(
            self.service.get_sponsorship(item.sponsorship_id), item,
        )
        edit.cancel_button.invoke()
        self.select_event(origin.event_id)
        self.select_row(self.view.sponsorship_tree, item.sponsorship_id)
        for button in (
            self.view.edit_sponsorship_button, self.view.receive_button,
            self.view.cancel_button, self.view.delete_sponsorship_button,
        ):
            self.assertTrue(button.instate(["disabled"]))
        detail = self.dialog(
            self.view.detail_sponsorship_button, SponsorshipDialog,
        )
        self.assertIsNone(detail.save_button)
        self.assertEqual(str(detail.notes_text.cget("state")), "disabled")
        detail.cancel_button.invoke()
        self.assert_summary("0.10", "0.00", "0.10")

        fresh_event = self.event("Mới tạo")
        self.click_filter(self.view.event_filter, "Làm mới")
        form = self.create_form(fresh_event, sponsor, "0.10")
        self.events.set_status(fresh_event.event_id, "cancelled")
        self.expect_error(form, "sự kiện đã hủy")
        self.assertEqual(
            self.service.list_sponsorships(fresh_event.event_id), [],
        )

    def test_stale_sponsorship_status_and_inactive_choices(self) -> None:
        event = self.event("Đang lên lịch", "scheduled")
        old = self.sponsor("Cũ")
        target = self.sponsor("Đổi")
        inactive = self.sponsor("Ngừng sẵn", active=False)
        item = self.pledge(event, old, "0.10")
        self.sponsors.update_sponsor(old.sponsor_id, SponsorInput(
            old.name, is_active=False,
        ))
        self.open_view()
        self.select_event(event.event_id)
        self.select_row(self.view.sponsorship_tree, item.sponsorship_id)
        edit_button = self.view.edit_sponsorship_button
        edit = self.dialog(edit_button, SponsorshipDialog)
        self.assertIn(old.name, edit.sponsor_combo.get())
        self.assertFalse(any(f"[#{inactive.sponsor_id}]" in label
                             for label in edit.sponsor_combo["values"]))
        enter_text(edit.amount_entry, "0.25")
        self.save(edit)
        changed = self.service.get_sponsorship(item.sponsorship_id)
        self.assertEqual((changed.sponsor_id, changed.amount),
                         (old.sponsor_id, Decimal("0.25")))

        self.select_row(self.view.sponsorship_tree, item.sponsorship_id)
        edit = self.dialog(edit_button, SponsorshipDialog)
        choose_id(edit.sponsor_combo, target.sponsor_id)
        self.sponsors.update_sponsor(target.sponsor_id, SponsorInput(
            target.name, is_active=False,
        ))
        self.expect_error(edit, "đã ngừng hoạt động")
        self.assertEqual(
            self.service.get_sponsorship(item.sponsorship_id), changed,
        )
        edit.cancel_button.invoke()
        self.select_event(event.event_id)
        self.select_row(self.view.sponsorship_tree, item.sponsorship_id)
        edit = self.dialog(edit_button, SponsorshipDialog)
        terminal = self.service.update_sponsorship(
            item.sponsorship_id, SponsorshipInput(
                event.event_id, old.sponsor_id, changed.amount,
                status="received", benefits=changed.benefits,
                received_at=RECEIVED, notes=changed.notes,
            ),
        )
        enter_text(edit.amount_entry, "0.50")
        self.expect_error(edit, "chỉ được sửa")
        self.assertEqual(
            self.service.get_sponsorship(item.sponsorship_id), terminal,
        )
        edit.cancel_button.invoke()

        active = self.sponsor("Mới")
        self.select_event(event.event_id)
        form = self.create_form(event, active, "0.10")
        choices = form.sponsor_combo["values"]
        for sponsor in (old, target, inactive):
            self.assertFalse(any(
                f"[#{sponsor.sponsor_id}]" in label for label in choices
            ))
        self.sponsors.update_sponsor(active.sponsor_id, SponsorInput(
            active.name, is_active=False,
        ))
        self.expect_error(form, "đã ngừng hoạt động")
        self.assertEqual(
            self.service.list_sponsorships(event.event_id), [terminal],
        )
        form.cancel_button.invoke()
        self.select_event(event.event_id)
        self.assert_summary("0.25", "0.25", "0.00")
