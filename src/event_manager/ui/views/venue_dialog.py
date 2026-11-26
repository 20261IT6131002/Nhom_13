"""Hộp thoại thêm và chỉnh sửa thông tin địa điểm."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk, messagebox
from typing import Callable

from event_manager.database import DatabaseError
from event_manager.ui.theme import (
    COLOR_APP_BG,
    COLOR_CARD_BG,
    COLOR_TEXT_PRIMARY,
    FONT_BODY,
)
from event_manager.ui.worker import run_async
from event_manager.venue import Venue, VenueError, VenueInput
from event_manager.venue_service import MAX_UNSIGNED_INT, VenueService


class VenueDialog(tk.Toplevel):
    """Cửa sổ modal thêm hoặc cập nhật thông tin địa điểm."""

    def __init__(
        self,
        parent: tk.Misc,
        service: VenueService,
        venue: Venue | None = None,
        on_success: Callable[[Venue], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._venue = venue
        self._on_success = on_success

        self.title("Chỉnh sửa địa điểm" if venue else "Thêm địa điểm mới")
        self.configure(background=COLOR_APP_BG)
        self.resizable(False, False)

        # Biến giữ giá trị form
        self._name_var = tk.StringVar(value=venue.name if venue else "")
        self._address_var = tk.StringVar(value=venue.address if venue else "")
        self._capacity_var = tk.StringVar(
            value=str(venue.capacity) if venue else ""
        )
        self._phone_var = tk.StringVar(
            value=venue.contact_phone if venue and venue.contact_phone else ""
        )
        self._error_var = tk.StringVar(value="")

        self._build_ui()
        self._setup_window(parent)

    def _setup_window(self, parent: tk.Misc) -> None:
        """Thiết lập tính chất modal và vị trí giữa cửa sổ cha."""
        self.transient(parent.winfo_toplevel())
        self.grab_set()

        self.update_idletasks()
        width = 500
        height = 490

        parent_root = parent.winfo_toplevel()
        parent_x = parent_root.winfo_rootx()
        parent_y = parent_root.winfo_rooty()
        parent_w = parent_root.winfo_width()
        parent_h = parent_root.winfo_height()

        pos_x = parent_x + max(0, (parent_w - width) // 2)
        pos_y = parent_y + max(0, (parent_h - height) // 2)
        self.geometry(f"{width}x{height}+{pos_x}+{pos_y}")

        self.bind("<Escape>", lambda _: self._on_cancel())
        self._name_entry.focus_set()

    def _build_ui(self) -> None:
        """Xây dựng các trường form nhập liệu."""
        container = ttk.Frame(self, style="Content.TFrame", padding=(24, 20))
        container.pack(fill=tk.BOTH, expand=True)

        card = ttk.Frame(container, style="Card.TFrame", padding=(20, 18))
        card.pack(fill=tk.BOTH, expand=True)

        # 1. Tên địa điểm
        name_label_frame = ttk.Frame(card, style="CardInner.TFrame")
        name_label_frame.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(
            name_label_frame, text="Tên địa điểm", style="FormLabel.TLabel"
        ).pack(side=tk.LEFT)
        ttk.Label(
            name_label_frame, text=" *", style="FormRequired.TLabel"
        ).pack(side=tk.LEFT)

        self._name_entry = ttk.Entry(
            card, textvariable=self._name_var, font=FONT_BODY
        )
        self._name_entry.pack(fill=tk.X, pady=(4, 12))

        # 2. Địa chỉ
        addr_label_frame = ttk.Frame(card, style="CardInner.TFrame")
        addr_label_frame.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(
            addr_label_frame, text="Địa chỉ", style="FormLabel.TLabel"
        ).pack(side=tk.LEFT)
        ttk.Label(
            addr_label_frame, text=" *", style="FormRequired.TLabel"
        ).pack(side=tk.LEFT)

        self._address_entry = ttk.Entry(
            card, textvariable=self._address_var, font=FONT_BODY
        )
        self._address_entry.pack(fill=tk.X, pady=(4, 12))

        # 3. Sức chứa và Số điện thoại (xếp 2 cột)
        row_frame = ttk.Frame(card, style="CardInner.TFrame")
        row_frame.pack(fill=tk.X, pady=(0, 12))
        row_frame.columnconfigure(0, weight=1)
        row_frame.columnconfigure(1, weight=1)

        # Sức chứa
        cap_frame = ttk.Frame(row_frame, style="CardInner.TFrame")
        cap_frame.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        cap_header = ttk.Frame(cap_frame, style="CardInner.TFrame")
        cap_header.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(
            cap_header, text="Sức chứa (người)", style="FormLabel.TLabel"
        ).pack(side=tk.LEFT)
        ttk.Label(
            cap_header, text=" *", style="FormRequired.TLabel"
        ).pack(side=tk.LEFT)

        self._capacity_entry = ttk.Entry(
            cap_frame, textvariable=self._capacity_var, font=FONT_BODY
        )
        self._capacity_entry.pack(fill=tk.X, pady=(4, 0))

        # Số điện thoại
        phone_frame = ttk.Frame(row_frame, style="CardInner.TFrame")
        phone_frame.grid(row=0, column=1, sticky="ew", padx=(8, 0))
        ttk.Label(
            phone_frame, text="Số điện thoại liên hệ", style="FormLabel.TLabel"
        ).pack(anchor=tk.W)

        self._phone_entry = ttk.Entry(
            phone_frame, textvariable=self._phone_var, font=FONT_BODY
        )
        self._phone_entry.pack(fill=tk.X, pady=(4, 0))

        # 4. Mô tả
        ttk.Label(
            card, text="Mô tả / Ghi chú", style="FormLabel.TLabel"
        ).pack(anchor=tk.W)
        self._desc_text = tk.Text(
            card,
            height=3,
            font=FONT_BODY,
            wrap=tk.WORD,
            borderwidth=1,
            relief="solid",
            background=COLOR_CARD_BG,
            foreground=COLOR_TEXT_PRIMARY,
        )
        self._desc_text.pack(fill=tk.X, pady=(4, 10))
        if self._venue and self._venue.description:
            self._desc_text.insert("1.0", self._venue.description)

        # Label báo lỗi
        self._error_label = ttk.Label(
            card,
            textvariable=self._error_var,
            style="FormError.TLabel",
            wraplength=420,
            justify=tk.LEFT,
        )
        self._error_label.pack(fill=tk.X, pady=(0, 8))

        # Cụm nút bấm
        btn_panel = ttk.Frame(container, style="Content.TFrame")
        btn_panel.pack(fill=tk.X, pady=(12, 0))

        self._btn_cancel = ttk.Button(
            btn_panel,
            text="Hủy bỏ",
            style="Outline.TButton",
            command=self._on_cancel,
            cursor="hand2",
        )
        self._btn_cancel.pack(side=tk.RIGHT, padx=(8, 0))

        self._btn_save = ttk.Button(
            btn_panel,
            text="Lưu địa điểm",
            style="Primary.TButton",
            command=self._on_save,
            cursor="hand2",
        )
        self._btn_save.pack(side=tk.RIGHT)

        # Gán phím Enter submit trên các Entry
        self._name_entry.bind("<Return>", lambda _: self._on_save())
        self._address_entry.bind("<Return>", lambda _: self._on_save())
        self._capacity_entry.bind("<Return>", lambda _: self._on_save())
        self._phone_entry.bind("<Return>", lambda _: self._on_save())

    def _show_error(self, message: str) -> None:
        """Hiển thị thông báo lỗi trên form."""
        self._error_var.set(message)

    def _clear_error(self) -> None:
        self._error_var.set("")

    def _validate_client(self) -> VenueInput | None:
        """Kiểm tra tính hợp lệ cơ bản của dữ liệu nhập trên client."""
        name = self._name_var.get().strip()
        if not name:
            self._show_error("Vui lòng nhập tên địa điểm.")
            self._name_entry.focus_set()
            return None
        if len(name) > 150:
            self._show_error("Tên địa điểm tối đa 150 ký tự.")
            self._name_entry.focus_set()
            return None

        address = self._address_var.get().strip()
        if not address:
            self._show_error("Vui lòng nhập địa chỉ địa điểm.")
            self._address_entry.focus_set()
            return None
        if len(address) > 255:
            self._show_error("Địa chỉ tối đa 255 ký tự.")
            self._address_entry.focus_set()
            return None

        capacity_str = self._capacity_var.get().strip()
        if not capacity_str:
            self._show_error("Vui lòng nhập sức chứa.")
            self._capacity_entry.focus_set()
            return None
        try:
            capacity = int(capacity_str)
        except ValueError:
            self._show_error("Sức chứa phải là số nguyên.")
            self._capacity_entry.focus_set()
            return None

        if not 1 <= capacity <= MAX_UNSIGNED_INT:
            self._show_error(
                f"Sức chứa phải từ 1 đến {MAX_UNSIGNED_INT:,} người."
            )
            self._capacity_entry.focus_set()
            return None

        phone = self._phone_var.get().strip()
        if phone and len(phone) > 20:
            self._show_error("Số điện thoại tối đa 20 ký tự.")
            self._phone_entry.focus_set()
            return None

        description = self._desc_text.get("1.0", tk.END).strip()
        if description and len(description) > 500:
            self._show_error("Mô tả tối đa 500 ký tự.")
            self._desc_text.focus_set()
            return None

        return VenueInput(
            name=name,
            address=address,
            capacity=capacity,
            contact_phone=phone or None,
            description=description or None,
        )

    def _on_save(self) -> None:
        """Xử lý sự kiện lưu địa điểm."""
        self._clear_error()
        data = self._validate_client()
        if data is None:
            return

        # Vô hiệu hóa nút bấm ngăn click nhiều lần
        self._set_loading(True)

        is_update = self._venue is not None
        venue_id = self._venue.venue_id if self._venue else 0

        def task() -> Venue:
            if is_update:
                return self._service.update_venue(venue_id, data)
            return self._service.create_venue(data)

        def on_success(saved_venue: Venue) -> None:
            if self._on_success:
                self._on_success(saved_venue)
            self.destroy()

        def on_error(exc: Exception) -> None:
            self._set_loading(False)
            if isinstance(exc, VenueError):
                self._show_error(str(exc))
            elif isinstance(exc, DatabaseError):
                self._show_error(f"Lỗi cơ sở dữ liệu: {exc}")
            else:
                self._show_error(f"Đã xảy ra lỗi: {exc}")

        run_async(self, task, on_success, on_error, track_write=True)

    def _set_loading(self, loading: bool) -> None:
        """Bật/tắt trạng thái xử lý trên nút bấm."""
        if loading:
            self._btn_save.configure(state="disabled", text="Đang lưu...")
            self._btn_cancel.configure(state="disabled")
        else:
            self._btn_save.configure(state="normal", text="Lưu địa điểm")
            self._btn_cancel.configure(state="normal")

    def _on_cancel(self) -> None:
        """Đóng hộp thoại khi người dùng hủy bỏ."""
        self.destroy()
