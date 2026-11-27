"""Màn hình quản trị tài khoản và hộp thoại chi tiết chỉ đọc."""

import tkinter as tk
from tkinter import messagebox, ttk

from event_manager.account import Account, AccountNotFoundError, AccountStateError
from event_manager.authorization import AdminAccounts
from event_manager.ui.worker import run_async


ROLE_FILTERS = {"Tất cả vai trò": None, "Admin": "admin", "User": "user"}
STATE_FILTERS = {"Tất cả trạng thái": None, "Đang hoạt động": True, "Đã khóa": False}
COLUMNS = (
    ("id", "Mã", 58), ("username", "Tên đăng nhập", 135),
    ("name", "Họ và tên", 163), ("email", "Email", 178),
    ("role", "Vai trò", 78), ("status", "Trạng thái", 108),
    ("created", "Ngày tạo", 125),
)


def _account_values(account: Account) -> tuple:
    return (
        account.account_id, account.username, account.full_name, account.email,
        "Admin" if account.role == "admin" else "User",
        "Đang hoạt động" if account.is_active else "Đã khóa",
        account.created_at.strftime("%d/%m/%Y %H:%M"),
    )


class AccountView(ttk.Frame):
    def __init__(
        self, parent: tk.Misc, service: AdminAccounts, actor_id: int,
    ) -> None:
        super().__init__(parent, style="Content.TFrame")
        self._service = service
        self._actor_id = actor_id
        self._accounts: dict[str, Account] = {}
        self._request = 0
        self._loading = False
        self._busy = False
        self._build()
        self.refresh()

    def _build(self) -> None:
        ttk.Label(
            self, text="Quản lý tài khoản", style="PageTitle.TLabel",
        ).pack(anchor="w")
        ttk.Label(
            self, text="Số tài khoản theo bộ lọc", style="PageSubtitle.TLabel",
        ).pack(anchor="w", pady=(2, 6))
        cards = ttk.Frame(self, style="Content.TFrame")
        cards.pack(fill="x", pady=(0, 8))
        self.counts = []
        for index, caption in enumerate(("Tổng tài khoản", "Hoạt động", "Đã khóa")):
            cards.columnconfigure(index, weight=1, uniform="counts")
            card = ttk.Frame(cards, style="Card.TFrame", padding=(9, 5))
            card.grid(row=0, column=index, sticky="ew", padx=(0, 4))
            ttk.Label(card, text=caption, style="CardCount.TLabel").pack(anchor="w")
            count = ttk.Label(card, text="—", style="CardTitle.TLabel")
            count.pack(anchor="w")
            self.counts.append(count)

        search = ttk.Frame(self, style="Content.TFrame")
        search.pack(fill="x", pady=(0, 5))
        ttk.Label(
            search, text="Tên, tên đăng nhập hoặc email", style="Status.TLabel",
        ).pack(side="left", padx=(0, 8))
        self.search = ttk.Entry(search)
        self.search.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.search.bind("<Return>", lambda _: self.refresh())
        ttk.Button(
            search, text="Tìm kiếm", command=self.refresh, style="Outline.TButton",
        ).pack(side="right")

        filters = ttk.Frame(self, style="Content.TFrame")
        filters.pack(fill="x", pady=(0, 8))
        self.role_filter = self._filter(filters, ROLE_FILTERS)
        self.state_filter = self._filter(filters, STATE_FILTERS)
        self.clear_button = ttk.Button(
            filters, text="Xóa bộ lọc", command=self._clear_filters,
            style="Outline.TButton",
        )
        self.clear_button.pack(side="left")

        actions = ttk.Frame(self, style="Content.TFrame")
        actions.pack(side="bottom", fill="x", pady=(6, 0))
        self.refresh_button = self._button(actions, "Làm mới", self.refresh)
        self.unlock_button = self._button(
            actions, "Mở khóa", lambda: self._set_active(True), "Primary.TButton",
        )
        self.lock_button = self._button(
            actions, "Khóa", lambda: self._set_active(False), "Danger.TButton",
        )
        self.detail_button = self._button(actions, "Chi tiết", self._detail)
        self.status = ttk.Label(self, style="Status.TLabel")
        self.status.pack(side="bottom", fill="x", pady=(5, 0))

        table = ttk.Frame(self, style="Card.TFrame")
        table.pack(fill="both", expand=True)
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            table, columns=[key for key, _, _ in COLUMNS], show="headings",
            selectmode="browse", height=4,
        )
        self.tree.grid(row=0, column=0, sticky="nsew")
        for column, title, width in COLUMNS:
            self.tree.heading(column, text=title)
            self.tree.column(column, width=width, minwidth=width, stretch=False)
        self.tree.bind("<<TreeviewSelect>>", lambda _: self._update_buttons())
        vertical = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(table, orient="horizontal", command=self.tree.xview)
        horizontal.grid(row=1, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)

    def _filter(self, parent: ttk.Frame, options: dict) -> ttk.Combobox:
        box = ttk.Combobox(
            parent, values=tuple(options), state="readonly", width=19,
        )
        box.current(0)
        box.pack(side="left", padx=(0, 6))
        box.bind("<<ComboboxSelected>>", lambda _: self.refresh())
        return box

    @staticmethod
    def _button(parent, text, command, style="Outline.TButton") -> ttk.Button:
        button = ttk.Button(parent, text=text, command=command, style=style)
        button.pack(side="right", padx=(5, 0))
        return button

    def _clear_filters(self) -> None:
        self.search.delete(0, tk.END)
        self.role_filter.current(0)
        self.state_filter.current(0)
        self.refresh()

    def refresh(self, notice: str = "") -> None:
        self._request += 1
        request = self._request
        self._loading = True
        self.status.configure(text="Đang tải danh sách tài khoản…")
        self._update_buttons()
        search = self.search.get().strip()
        role = ROLE_FILTERS[self.role_filter.get()]
        active = STATE_FILTERS[self.state_filter.get()]
        list_accounts = self._service.list_accounts

        def loaded(accounts: list[Account]) -> None:
            if request != self._request:
                return
            self._loading = False
            self._show_accounts(accounts)
            status = "Không có tài khoản phù hợp." if not accounts else (
                f"Hiển thị {len(accounts)} tài khoản."
            )
            self.status.configure(text=f"{notice} {status}".strip())

        def failed(_error: Exception) -> None:
            if request != self._request:
                return
            self._loading = False
            status = "Không thể tải danh sách. Hãy thử làm mới."
            if self._accounts:
                status += " Đang hiển thị kết quả lần tải trước."
            self.status.configure(text=f"{notice} {status}".strip())
            self._update_buttons()

        run_async(
            self, lambda: list_accounts(search=search, role=role, is_active=active),
            loaded, failed,
        )

    def _show_accounts(self, accounts: list[Account]) -> None:
        selection = self.tree.selection()
        self._accounts = {str(account.account_id): account for account in accounts}
        self.tree.delete(*self.tree.get_children())
        for key, account in self._accounts.items():
            self.tree.insert("", "end", iid=key, values=_account_values(account))
        if selection and selection[0] in self._accounts:
            self.tree.selection_set(selection[0])
            self.tree.see(selection[0])
        active = sum(account.is_active for account in accounts)
        for label, count in zip(self.counts, (len(accounts), active, len(accounts) - active)):
            label.configure(text=str(count))
        self._update_buttons()

    def _selected(self) -> Account | None:
        selection = self.tree.selection()
        return self._accounts.get(selection[0]) if selection else None

    def _update_buttons(self) -> None:
        account = self._selected()
        available = not self._busy and not self._loading and account is not None
        for button, enabled in (
            (self.detail_button, available),
            (self.lock_button, available and account.is_active
             and account.account_id != self._actor_id),
            (self.unlock_button, available and not account.is_active),
        ):
            button.state(["!disabled" if enabled else "disabled"])

    def _finish(self, message: str = "") -> None:
        self._busy = False
        self._update_buttons()
        if message:
            self.status.configure(text=message)

    def _action_failed(self, error: Exception) -> None:
        if isinstance(error, AccountStateError):
            message = str(error)
        elif isinstance(error, AccountNotFoundError):
            message = "Tài khoản không còn tồn tại. Hãy làm mới danh sách."
        else:
            message = "Không thể thực hiện thao tác. Hãy thử lại."
        self._finish(message)

    def _detail(self) -> None:
        account = self._selected()
        if self._busy or self._loading or account is None:
            return
        self._busy = True
        self._update_buttons()
        get_account, account_id = self._service.get_account, account.account_id

        def loaded(result: Account) -> None:
            self._finish()
            AccountDetail(self, result)

        run_async(
            self, lambda: get_account(account_id), loaded, self._action_failed,
        )

    def _set_active(self, active: bool) -> None:
        account = self._selected()
        if self._busy or self._loading or account is None:
            return
        if account.is_active == active or (
            not active and account.account_id == self._actor_id
        ):
            return
        action = "Mở khóa" if active else "Khóa"
        impact = (
            "Tài khoản có thể đăng nhập lại. Các phiên cũ sẽ không được khôi phục."
            if active else
            "Tài khoản sẽ không thể đăng nhập và các phiên hiện tại sẽ mất hiệu lực."
        )
        self._busy = True
        self._update_buttons()
        confirmed = messagebox.askyesno(
            f"Xác nhận {action.lower()}",
            f"{action} tài khoản {account.username}?\n\n{impact}", parent=self,
        )
        if not self.winfo_exists():
            return
        if not confirmed:
            self._finish()
            return
        self.status.configure(text="Đang cập nhật trạng thái tài khoản…")
        set_active, account_id = self._service.set_account_active, account.account_id

        def saved(_account: Account) -> None:
            self._finish()
            self.refresh(f"Đã {action.lower()} tài khoản.")

        run_async(
            self, lambda: set_active(account_id, active), saved,
            self._action_failed, track_write=True,
        )


class AccountDetail(tk.Toplevel):
    def __init__(self, parent: AccountView, account: Account) -> None:
        super().__init__(parent)
        self.title("Chi tiết tài khoản")
        self.transient(parent.winfo_toplevel())
        self.minsize(455, 330)
        panel = ttk.Frame(self, style="Content.TFrame", padding=16)
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(1, weight=1)
        fields = tuple(title for _, title, _ in COLUMNS) + ("Điện thoại",)
        values = _account_values(account) + (account.phone or "—",)
        for row, (label, value) in enumerate(zip(fields, values)):
            ttk.Label(panel, text=label, style="PageSubtitle.TLabel").grid(
                row=row, column=0, sticky="w", padx=(0, 10), pady=3,
            )
            entry = ttk.Entry(panel)
            entry.insert(0, value)
            entry.state(["readonly"])
            entry.grid(row=row, column=1, sticky="ew", pady=3)
        close = ttk.Button(panel, text="Đóng", command=self.destroy)
        close.grid(row=len(fields), column=1, sticky="e", pady=(10, 0))
        self.bind("<Escape>", lambda _: self.destroy())
        self.grab_set()
        close.focus_set()
