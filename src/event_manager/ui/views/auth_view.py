"""Các màn hình xác thực và tài khoản cá nhân."""

from collections.abc import Callable
import tkinter as tk
from tkinter import ttk

from event_manager.ui.theme import (
    COLOR_CARD_BG, FONT_BODY, FONT_PAGE_TITLE,
)


PASSWORD_POLICY = "Dùng từ 15 đến 128 ký tự."
ROLE_LABELS = {"admin": "Quản trị viên", "user": "Người tham gia"}
MASK = "\u2022"


def _brand(parent: tk.Misc) -> ttk.Frame:
    panel = ttk.Frame(parent, style="Sidebar.TFrame", padding=(26, 32))
    ttk.Label(panel, text="QUẢN LÝ SỰ KIỆN", style="Brand.TLabel").pack(
        anchor="w"
    )
    ttk.Label(
        panel, text="Sự kiện, người tham dự và lịch trình",
        style="BrandSubtitle.TLabel", wraplength=214,
    ).pack(anchor="w", pady=(14, 0))
    ttk.Label(
        panel, text="Python nâng cao · Nhóm 13", style="BrandSubtitle.TLabel",
    ).pack(side="bottom", anchor="w")
    return panel


class AccountForm(ttk.Frame):
    def __init__(
        self, master: tk.Misc, title: str, subtitle: str,
        fields: tuple[tuple[str, str], ...], action: str,
        submit: Callable[[], None], back_label: str,
        back: Callable[[], None], *,
        secret_fields: tuple[str, ...] = (),
        values: dict[str, str] | None = None,
        readonly: tuple[str, ...] = (),
        back_while_busy: bool = False,
    ) -> None:
        super().__init__(master, style="App.TFrame")
        self.entries: dict[str, ttk.Entry] = {}
        self.toggles: dict[str, ttk.Button] = {}
        self.secret_fields = secret_fields
        self.readonly = readonly
        self.back_while_busy = back_while_busy
        self.action = action
        self.busy = False
        self.columnconfigure(0, minsize=270)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        _brand(self).grid(row=0, column=0, sticky="nsew")

        body = ttk.Frame(self, style="CardInner.TFrame")
        body.grid(row=0, column=1, sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(
            body, background=COLOR_CARD_BG, highlightthickness=0,
            borderwidth=0, yscrollincrement=14,
        )
        self.canvas.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(
            body, orient="vertical", command=self.canvas.yview,
            takefocus=False,
        )
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.form = ttk.Frame(
            self.canvas, padding=(32, 22, 32, 20), style="CardInner.TFrame",
        )
        self.form.columnconfigure(0, weight=1)
        self.form_item = self.canvas.create_window(
            0, 0, anchor="nw", window=self.form,
        )
        self.canvas.bind("<Configure>", self._resize)
        self.form.bind("<Configure>", self._scroll_region)
        ttk.Label(
            self.form, text=title, style="CardTitle.TLabel",
            font=FONT_PAGE_TITLE,
        ).pack(anchor="w")
        ttk.Label(
            self.form, text=subtitle, style="Description.TLabel",
            wraplength=530,
        ).pack(anchor="w", pady=(4, 12))

        def submit_on_enter(_event: tk.Event) -> str:
            self.submit_button.invoke()
            return "break"

        for key, label in fields:
            ttk.Label(self.form, text=label, style="FormLabel.TLabel").pack(
                anchor="w"
            )
            row = ttk.Frame(self.form, style="CardInner.TFrame")
            row.pack(fill="x", pady=(2, 6))
            row.columnconfigure(0, weight=1)
            entry = ttk.Entry(row, font=FONT_BODY)
            entry.grid(row=0, column=0, sticky="ew", ipady=4)
            if values and key in values:
                entry.insert(0, values[key])
            if key in readonly:
                entry.state(["readonly"])
            if key in secret_fields:
                entry.configure(show=MASK)
                toggle = ttk.Button(
                    row, text="Hiện", width=5, style="Outline.TButton",
                    command=lambda field=key: self._toggle_password(field),
                )
                toggle.grid(row=0, column=1, padx=(6, 0), sticky="ns")
                self.toggles[key] = toggle
            entry.bind("<Return>", submit_on_enter)
            entry.bind("<FocusIn>", self._ensure_visible)
            self.entries[key] = entry

        self.message = ttk.Label(
            self.form, text="", style="FormError.TLabel",
            wraplength=530, justify="left",
        )
        self.message.pack(anchor="w", fill="x", pady=(4, 5))
        self.submit_button = ttk.Button(
            self.form, text=action, command=submit, style="Primary.TButton",
        )
        self.submit_button.pack(fill="x")
        self.back_button = ttk.Button(
            self.form, text=back_label, command=back, style="Outline.TButton",
        )
        self.back_button.pack(anchor="center", pady=(8, 0))
        self._bind_scroll(body)

    def _bind_scroll(self, widget: tk.Misc) -> None:
        widget.bind("<MouseWheel>", self._scroll, add="+")
        for child in widget.winfo_children():
            self._bind_scroll(child)

    def _scroll(self, event: tk.Event) -> str:
        self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    def _resize(self, event: tk.Event) -> None:
        width = min(event.width, 680)
        self.canvas.itemconfigure(self.form_item, width=width)
        self.message.configure(wraplength=max(180, width - 64))
        self._position_form()

    def _scroll_region(self, _event: tk.Event) -> None:
        self._position_form()

    def _position_form(self) -> None:
        width = self.canvas.winfo_width()
        viewport = self.canvas.winfo_height()
        height = self.form.winfo_reqheight()
        left = max(0, (width - 680) // 2)
        top = max(0, (viewport - height) // 2)
        self.canvas.coords(self.form_item, left, top)
        self.canvas.configure(
            scrollregion=(0, 0, width, max(viewport, height)),
        )

    def _ensure_visible(self, event: tk.Event) -> None:
        height = self.form.winfo_height()
        viewport = self.canvas.winfo_height()
        if height <= viewport:
            return
        top = event.widget.winfo_rooty() - self.form.winfo_rooty()
        bottom = top + event.widget.winfo_height()
        offset = self.canvas.canvasy(0)
        if top < offset:
            self.canvas.yview_moveto(max(0, top - 12) / height)
        elif bottom > offset + viewport:
            self.canvas.yview_moveto((bottom - viewport + 12) / height)

    def _toggle_password(self, key: str) -> None:
        entry = self.entries[key]
        hidden = bool(entry.cget("show"))
        entry.configure(show="" if hidden else MASK)
        self.toggles[key].configure(text="Ẩn" if hidden else "Hiện")

    def clear_secrets(self) -> None:
        for key in self.secret_fields:
            entry = self.entries[key]
            entry.state(["!disabled"])
            entry.delete(0, tk.END)
            entry.configure(show=MASK)
            self.toggles[key].configure(text="Hiện")

    def set_busy(self, busy: bool, description: str = "") -> None:
        self.busy = busy
        for key, entry in self.entries.items():
            if key not in self.readonly:
                entry.state(["disabled" if busy else "!disabled"])
        for button in self.toggles.values():
            button.state(["disabled" if busy else "!disabled"])
        self.submit_button.state(["disabled" if busy else "!disabled"])
        if not self.back_while_busy:
            self.back_button.state(["disabled" if busy else "!disabled"])
        self.submit_button.configure(text=description if busy else self.action)
        if busy:
            self.set_message(description)

    def set_message(self, text: str, *, error: bool = False) -> None:
        self.message.configure(
            text=text,
            style="FormError.TLabel" if error else "Description.TLabel",
        )

    def focus_first(self) -> None:
        for key, entry in self.entries.items():
            if key not in self.readonly:
                entry.focus_set()
                break


class UserHome(ttk.Frame):
    def __init__(
        self, master: tk.Misc, full_name: str, profile: Callable[[], None],
        password: Callable[[], None], logout: Callable[[], None],
    ) -> None:
        super().__init__(master, style="App.TFrame")
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        _brand(self).grid(row=0, column=0, sticky="nsew")
        body = ttk.Frame(self, style="Content.TFrame", padding=(36, 32))
        body.grid(row=0, column=1, sticky="nsew")
        ttk.Label(
            body, text=f"Xin chào, {full_name}", style="PageTitle.TLabel",
            wraplength=520,
        ).pack(anchor="w")
        ttk.Label(
            body, text=ROLE_LABELS["user"], style="PageSubtitle.TLabel",
        ).pack(anchor="w", pady=(6, 20))
        self.buttons = {}
        for text, command, style in (
            ("Tài khoản cá nhân", profile, "Primary.TButton"),
            ("Đổi mật khẩu", password, "Outline.TButton"),
            ("Đăng xuất", logout, "Outline.TButton"),
        ):
            button = ttk.Button(body, text=text, command=command, style=style)
            button.pack(anchor="w", pady=(0, 8))
            self.buttons[text] = button
        ttk.Label(
            body,
            text="Chức năng tham gia sự kiện đang phát triển (Phase 1L.4).",
            style="PageSubtitle.TLabel", wraplength=460,
        ).pack(anchor="w", pady=(16, 0))
