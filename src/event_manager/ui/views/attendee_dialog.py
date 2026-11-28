"""Hộp thoại thêm, chỉnh sửa và xem chi tiết người tham dự."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk, messagebox
from typing import Callable, Final

from event_manager.attendee import (
    Attendee,
    AttendeeDuplicateError,
    AttendeeError,
    AttendeeInput,
    AttendeeInUseError,
    AttendeeNotFoundError,
    AttendeeValidationError,
)
from event_manager.attendee_service import AttendeeService, EMAIL_SHAPE
from event_manager.database import DatabaseError
from event_manager.ui.theme import (
    COLOR_APP_BG,
    COLOR_CARD_BG,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    FONT_BODY,
    FONT_BODY_BOLD,
    FONT_PAGE_TITLE,
    FONT_SECTION,
    FONT_SMALL,
)
from event_manager.ui.worker import run_async


class AttendeeDialog(tk.Toplevel):
    """Cửa sổ modal thêm hoặc cập nhật thông tin người tham dự."""

    def __init__(
        self,
        parent: tk.Misc,
        service: AttendeeService,
        attendee: Attendee | None = None,
        on_success: Callable[[Attendee], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._attendee = attendee
        self._on_success = on_success

        is_edit = attendee is not None
        self.title("Chỉnh sửa người tham dự" if is_edit else "Thêm người tham dự mới")
        self.configure(background=COLOR_APP_BG)
        self.resizable(False, False)

        # Biến form
        self._name_var = tk.StringVar(value=attendee.full_name if attendee else "")
        self._email_var = tk.StringVar(value=attendee.email if attendee else "")
        self._phone_var = tk.StringVar(
            value=attendee.phone if attendee and attendee.phone else ""
        )
        self._org_var = tk.StringVar(
            value=attendee.organization if attendee and attendee.organization else ""
        )
        self._error_var = tk.StringVar(value="")

        self._build_ui()
        self._setup_window(parent)

    def _setup_window(self, parent: tk.Misc) -> None:
        self.transient(parent.winfo_toplevel())
        self.grab_set()
        self.update_idletasks()

        width = 520
        height = 540
        parent_root = parent.winfo_toplevel()
        pos_x = parent_root.winfo_rootx() + max(0, (parent_root.winfo_width() - width) // 2)
        pos_y = parent_root.winfo_rooty() + max(0, (parent_root.winfo_height() - height) // 2)
        self.geometry(f"{width}x{height}+{pos_x}+{pos_y}")

        self.bind("<Escape>", lambda _: self._on_cancel())
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self._name_entry.focus_set()

    def _build_ui(self) -> None:
        container = ttk.Frame(self, style="Content.TFrame", padding=(24, 16))
        container.pack(fill=tk.BOTH, expand=True)

        card = ttk.Frame(container, style="Card.TFrame", padding=(20, 16))
        card.pack(fill=tk.BOTH, expand=True)

        # 1. Họ và tên
        name_box = ttk.Frame(card, style="CardInner.TFrame")
        name_box.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(name_box, text="Họ và tên", style="FormLabel.TLabel").pack(side=tk.LEFT)
        ttk.Label(name_box, text=" *", style="FormRequired.TLabel").pack(side=tk.LEFT)

        self._name_entry = ttk.Entry(card, textvariable=self._name_var, font=FONT_BODY)
        self._name_entry.pack(fill=tk.X, pady=(4, 10))

        # 2. Email
        email_box = ttk.Frame(card, style="CardInner.TFrame")
        email_box.pack(fill=tk.X, anchor=tk.W)
        ttk.Label(email_box, text="Địa chỉ Email", style="FormLabel.TLabel").pack(side=tk.LEFT)
        ttk.Label(email_box, text=" *", style="FormRequired.TLabel").pack(side=tk.LEFT)

        self._email_entry = ttk.Entry(card, textvariable=self._email_var, font=FONT_BODY)
        self._email_entry.pack(fill=tk.X, pady=(4, 10))

        # 3. Số điện thoại và Tổ chức (2 cột)
        row_frame = ttk.Frame(card, style="CardInner.TFrame")
        row_frame.pack(fill=tk.X, pady=(0, 10))
        row_frame.columnconfigure(0, weight=1)
        row_frame.columnconfigure(1, weight=1)

        phone_col = ttk.Frame(row_frame, style="CardInner.TFrame")
        phone_col.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ttk.Label(phone_col, text="Số điện thoại", style="FormLabel.TLabel").pack(anchor=tk.W)
        self._phone_entry = ttk.Entry(phone_col, textvariable=self._phone_var, font=FONT_BODY)
        self._phone_entry.pack(fill=tk.X, pady=(4, 0))

        org_col = ttk.Frame(row_frame, style="CardInner.TFrame")
        org_col.grid(row=0, column=1, sticky="ew", padx=(8, 0))
        ttk.Label(org_col, text="Cơ quan / Tổ chức", style="FormLabel.TLabel").pack(anchor=tk.W)
        self._org_entry = ttk.Entry(org_col, textvariable=self._org_var, font=FONT_BODY)
        self._org_entry.pack(fill=tk.X, pady=(4, 0))

        # 4. Ghi chú
        ttk.Label(card, text="Ghi chú", style="FormLabel.TLabel").pack(anchor=tk.W, pady=(4, 0))
        self._notes_text = tk.Text(
            card,
            height=3,
            font=FONT_BODY,
            wrap=tk.WORD,
            borderwidth=1,
            relief="solid",
            background=COLOR_CARD_BG,
            foreground=COLOR_TEXT_PRIMARY,
        )
        self._notes_text.pack(fill=tk.X, pady=(4, 8))
        if self._attendee and self._attendee.notes:
            self._notes_text.insert("1.0", self._attendee.notes)

        # 5. Thông báo lỗi
        self._error_label = ttk.Label(
            card,
            textvariable=self._error_var,
            style="FormError.TLabel",
            wraplength=440,
            justify=tk.LEFT,
        )
        self._error_label.pack(fill=tk.X, pady=(0, 4))

        # 6. Cụm nút thao tác
        btn_panel = ttk.Frame(container, style="Content.TFrame")
        btn_panel.pack(fill=tk.X, pady=(8, 0))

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
            text="Lưu người tham dự",
            style="Primary.TButton",
            command=self._on_save,
            cursor="hand2",
        )
        self._btn_save.pack(side=tk.RIGHT)

        # Phím tắt Enter lưu
        self._name_entry.bind("<Return>", lambda _: self._on_save())
        self._email_entry.bind("<Return>", lambda _: self._on_save())
        self._phone_entry.bind("<Return>", lambda _: self._on_save())
        self._org_entry.bind("<Return>", lambda _: self._on_save())

    def _show_error(self, message: str) -> None:
        self._error_var.set(message)

    def _clear_error(self) -> None:
        self._error_var.set("")

    def _validate_client(self) -> AttendeeInput | None:
        """Kiểm tra tính hợp lệ cơ bản của dữ liệu nhập phía giao diện."""
        name = self._name_var.get().strip()
        if not name:
            self._show_error("Vui lòng nhập họ và tên người tham dự.")
            self._name_entry.focus_set()
            return None
        if len(name) > 150:
            self._show_error("Họ và tên tối đa 150 ký tự.")
            self._name_entry.focus_set()
            return None

        email = self._email_var.get().strip()
        if not email:
            self._show_error("Vui lòng nhập địa chỉ email.")
            self._email_entry.focus_set()
            return None
        if len(email) > 254:
            self._show_error("Email tối đa 254 ký tự.")
            self._email_entry.focus_set()
            return None
        if not EMAIL_SHAPE.fullmatch(email):
            self._show_error("Email phải có dạng tên@miền (ví dụ: nguyen.van.a@example.com).")
            self._email_entry.focus_set()
            return None

        phone = self._phone_var.get().strip()
        if phone and len(phone) > 20:
            self._show_error("Số điện thoại tối đa 20 ký tự.")
            self._phone_entry.focus_set()
            return None

        org = self._org_var.get().strip()
        if org and len(org) > 150:
            self._show_error("Tên tổ chức tối đa 150 ký tự.")
            self._org_entry.focus_set()
            return None

        notes = self._notes_text.get("1.0", tk.END).strip()
        if notes and len(notes) > 500:
            self._show_error("Ghi chú tối đa 500 ký tự.")
            self._notes_text.focus_set()
            return None

        return AttendeeInput(
            full_name=name,
            email=email,
            phone=phone or None,
            organization=org or None,
            notes=notes or None,
        )

    def _on_save(self) -> None:
        """Xử lý sự kiện lưu người tham dự qua AttendeeService."""
        if self._btn_save.instate(["disabled"]):
            return

        self._clear_error()
        data = self._validate_client()
        if data is None:
            return

        self._set_loading(True)

        is_edit = self._attendee is not None
        attendee_id = self._attendee.attendee_id if self._attendee else 0

        def task() -> Attendee:
            if is_edit:
                return self._service.update_attendee(attendee_id, data)
            return self._service.create_attendee(data)

        def on_success(saved_attendee: Attendee) -> None:
            if self._on_success:
                self._on_success(saved_attendee)
            self.destroy()

        def on_error(exc: Exception) -> None:
            self._set_loading(False)
            if isinstance(exc, AttendeeDuplicateError):
                self._show_error("Email này đã được sử dụng bởi một người tham dự khác.")
                self._email_entry.focus_set()
            elif isinstance(exc, AttendeeNotFoundError):
                self._show_error("Người tham dự không tồn tại hoặc đã bị xóa.")
            elif isinstance(exc, (AttendeeValidationError, AttendeeError)):
                self._show_error(str(exc))
            elif isinstance(exc, DatabaseError):
                self._show_error("Lỗi cơ sở dữ liệu. Không thể lưu người tham dự.")
            else:
                self._show_error("Không thể lưu người tham dự. Hãy thử lại.")

        run_async(self, task, on_success, on_error, track_write=True)

    def _set_loading(self, loading: bool) -> None:
        if loading:
            self._btn_save.configure(state="disabled", text="Đang lưu...")
            self._btn_cancel.configure(state="disabled")
        else:
            self._btn_save.configure(state="normal", text="Lưu người tham dự")
            self._btn_cancel.configure(state="normal")

    def _on_cancel(self) -> None:
        if self._btn_cancel.instate(["!disabled"]):
            self.destroy()


class AttendeeDetailDialog(tk.Toplevel):
    """Cửa sổ modal hiển thị đầy đủ thông tin chi tiết của một người tham dự."""

    def __init__(
        self,
        parent: tk.Misc,
        attendee: Attendee,
        on_edit_request: Callable[[Attendee], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._attendee = attendee
        self._on_edit_request = on_edit_request

        self.title("Chi tiết người tham dự")
        self.configure(background=COLOR_APP_BG)
        self.resizable(False, False)

        self._build_ui()
        self._setup_window(parent)

    def _setup_window(self, parent: tk.Misc) -> None:
        self.transient(parent.winfo_toplevel())
        self.grab_set()
        self.update_idletasks()

        width = 500
        height = 460
        parent_root = parent.winfo_toplevel()
        pos_x = parent_root.winfo_rootx() + max(0, (parent_root.winfo_width() - width) // 2)
        pos_y = parent_root.winfo_rooty() + max(0, (parent_root.winfo_height() - height) // 2)
        self.geometry(f"{width}x{height}+{pos_x}+{pos_y}")

        self.bind("<Escape>", lambda _: self.destroy())

    def _build_ui(self) -> None:
        container = ttk.Frame(self, style="Content.TFrame", padding=(24, 20))
        container.pack(fill=tk.BOTH, expand=True)

        card = ttk.Frame(container, style="Card.TFrame", padding=(20, 18))
        card.pack(fill=tk.BOTH, expand=True)

        # Header: Họ tên và mã người tham dự
        ttk.Label(
            card,
            text=self._attendee.full_name,
            style="CardTitle.TLabel",
            font=FONT_PAGE_TITLE,
            wraplength=440,
        ).pack(anchor=tk.W)

        ttk.Label(
            card,
            text=f"Mã người tham dự: #{self._attendee.attendee_id}",
            style="Status.TLabel",
            font=FONT_BODY_BOLD,
        ).pack(anchor=tk.W, pady=(4, 12))

        ttk.Separator(card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 12))

        # Chi tiết theo bảng lưới
        grid_frame = ttk.Frame(card, style="CardInner.TFrame")
        grid_frame.pack(fill=tk.X)
        grid_frame.columnconfigure(1, weight=1)

        phone_val = self._attendee.phone if self._attendee.phone else "(Chưa cập nhật)"
        org_val = self._attendee.organization if self._attendee.organization else "(Chưa cập nhật)"

        rows = [
            ("Email:", self._attendee.email),
            ("Số điện thoại:", phone_val),
            ("Tổ chức / Cơ quan:", org_val),
            ("Thời điểm tạo:", self._attendee.created_at.strftime("%Y-%m-%d %H:%M:%S")),
            ("Cập nhật lần cuối:", self._attendee.updated_at.strftime("%Y-%m-%d %H:%M:%S")),
        ]

        for idx, (label, val) in enumerate(rows):
            ttk.Label(
                grid_frame,
                text=label,
                style="FormLabel.TLabel",
                font=FONT_BODY_BOLD,
            ).grid(row=idx, column=0, sticky="w", pady=3, padx=(0, 12))
            ttk.Label(
                grid_frame,
                text=val,
                style="FormLabel.TLabel",
                font=FONT_BODY,
            ).grid(row=idx, column=1, sticky="w", pady=3)

        ttk.Separator(card, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(12, 10))

        # Ghi chú
        ttk.Label(
            card,
            text="Ghi chú:",
            style="FormLabel.TLabel",
            font=FONT_BODY_BOLD,
        ).pack(anchor=tk.W)
        notes_content = self._attendee.notes or "(Không có ghi chú)"
        ttk.Label(
            card,
            text=notes_content,
            style="Description.TLabel",
            font=FONT_BODY,
            wraplength=440,
            justify=tk.LEFT,
        ).pack(anchor=tk.W, pady=(4, 0))

        # Nút bấm
        btn_panel = ttk.Frame(container, style="Content.TFrame")
        btn_panel.pack(fill=tk.X, pady=(16, 0))

        ttk.Button(
            btn_panel,
            text="Đóng",
            style="Outline.TButton",
            command=self.destroy,
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        if self._on_edit_request:
            ttk.Button(
                btn_panel,
                text="Chỉnh sửa",
                style="Primary.TButton",
                command=self._handle_edit,
                cursor="hand2",
            ).pack(side=tk.RIGHT, padx=(0, 8))

    def _handle_edit(self) -> None:
        self.destroy()
        if self._on_edit_request:
            self._on_edit_request(self._attendee)
