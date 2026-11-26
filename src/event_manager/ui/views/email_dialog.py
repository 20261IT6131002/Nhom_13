"""Hộp thoại xem trước, lịch sử và kết quả gửi email."""

from collections import Counter
from datetime import datetime
import tkinter as tk
from tkinter import ttk

from event_manager.email_log import EmailSendResult
from event_manager.smtp_sender import SMTPResult
from event_manager.ui.theme import FONT_BODY


EMAIL_TYPES = {"invitation": "Thư mời", "reminder": "Nhắc lịch"}
LOG_STATUSES = {
    "pending": "Đang xử lý / Cần đối soát",
    "sent": "Đã gửi",
    "failed": "Thất bại",
}
SENT = "Đã gửi"
SENT_UNRECORDED = "SMTP đã tiếp nhận · lịch sử chưa xác nhận"
FAILED = "Gửi thất bại"
FAILED_UNRECORDED = "Gửi thất bại · lịch sử chưa xác nhận"
UNKNOWN = "Chưa xác định kết quả gửi – cần đối soát"
NOT_SENT = "Không gửi"
RESULT_LABELS = (
    SENT, FAILED, UNKNOWN, SENT_UNRECORDED, FAILED_UNRECORDED, NOT_SENT,
)


def format_email_time(value: datetime | None) -> str:
    return value.strftime("%H:%M:%S %d/%m/%Y") if value else "—"


def safe_log_error(message: str | None) -> str:
    if not message:
        return "—"
    if any(message == item.value for item in SMTPResult):
        return message
    return "Thông tin lỗi chi tiết đã được ẩn."


def result_label(result: EmailSendResult) -> str:
    if result.status == "sent":
        return SENT if result.history_updated else SENT_UNRECORDED
    if result.status == "failed":
        return FAILED if result.history_updated else FAILED_UNRECORDED
    if result.status == "unknown":
        return UNKNOWN
    return NOT_SENT


def _result_note(result: EmailSendResult) -> str:
    if result.status == "unknown" or (
        result.email_log_id is not None and not result.history_updated
    ):
        return "Cần đối soát lịch sử trước khi gửi lại."
    if result.status == "failed":
        return safe_log_error(result.message)
    if result.status == "not_sent":
        return "Kiểm tra điều kiện người nhận và lịch sử gửi."
    return "Máy chủ SMTP đã tiếp nhận thư."


def scrolling_table(
    parent: ttk.Frame, columns: tuple[tuple[str, str, int], ...],
    *, selectmode: str = "browse",
) -> ttk.Treeview:
    frame = ttk.Frame(parent, padding=4, style="CardInner.TFrame")
    frame.pack(fill=tk.BOTH, expand=True)
    frame.columnconfigure(0, weight=1)
    frame.rowconfigure(0, weight=1)
    style = ttk.Style(frame)
    style.configure("Email.Treeview", rowheight=24)
    style.configure("Email.Treeview.Heading", padding=(6, 4))
    tree = ttk.Treeview(
        frame, columns=tuple(key for key, _, _ in columns),
        show="headings", height=2, selectmode=selectmode,
        style="Email.Treeview",
    )
    vertical = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    horizontal = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    tree.grid(row=0, column=0, sticky="nsew")
    vertical.grid(row=0, column=1, sticky="ns")
    horizontal.grid(row=1, column=0, sticky="ew")
    for key, label, width in columns:
        tree.heading(key, text=label, anchor="w")
        tree.column(key, width=width, minwidth=width, stretch=key != "order")
    return tree


def _dialog(
    parent: tk.Misc, title: str, width: int, height: int,
) -> tuple[tk.Toplevel, ttk.Frame]:
    dialog = tk.Toplevel(parent)
    dialog.withdraw()
    dialog.title(title)
    dialog.transient(parent.winfo_toplevel())
    dialog.minsize(430, 280)
    dialog.geometry(f"{width}x{height}")
    area = ttk.Frame(dialog, style="Content.TFrame", padding=14)
    area.pack(fill=tk.BOTH, expand=True)
    ttk.Label(area, text=title, style="PageTitle.TLabel").pack(anchor="w")
    ttk.Button(
        area, text="Đóng", style="Outline.TButton", command=dialog.destroy,
    ).pack(side=tk.BOTTOM, anchor="e", pady=(8, 0))
    dialog.bind("<Escape>", lambda _: dialog.destroy())
    return dialog, area


def _show(dialog: tk.Toplevel) -> tk.Toplevel:
    dialog.deiconify()
    dialog.grab_set()
    return dialog


def show_email_text(parent: tk.Misc, title: str, text: str) -> tk.Toplevel:
    dialog, area = _dialog(parent, title, 640, 420)
    frame = ttk.Frame(area, padding=(0, 8, 0, 0), style="Content.TFrame")
    frame.pack(fill=tk.BOTH, expand=True)
    scrollbar = ttk.Scrollbar(frame, orient="vertical")
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
    viewer = tk.Text(
        frame, font=FONT_BODY, wrap="word", padx=10, pady=8,
        yscrollcommand=scrollbar.set, width=1, height=1,
    )
    viewer.pack(fill=tk.BOTH, expand=True)
    scrollbar.configure(command=viewer.yview)
    viewer.insert("1.0", text)
    viewer.configure(state="disabled")
    return _show(dialog)


def show_send_results(
    parent: tk.Misc, results: list[EmailSendResult], names: dict[int, str],
) -> tk.Toplevel:
    dialog, area = _dialog(parent, "Kết quả gửi email", 730, 440)
    counts = Counter(result_label(item) for item in results)
    summary = "  |  ".join(
        f"{counts[label]} {label.lower()}"
        for label in RESULT_LABELS if counts[label]
    ) or "Chưa có kết quả gửi."
    ttk.Label(
        area, text=summary, wraplength=650, style="PageSubtitle.TLabel",
        justify="left",
    ).pack(anchor="w", pady=(4, 8))
    selection_info = tk.StringVar(dialog)
    ttk.Label(
        area, textvariable=selection_info, wraplength=650,
        style="PageSubtitle.TLabel", justify="left",
    ).pack(side=tk.BOTTOM, fill=tk.X, pady=(5, 0))
    tree = scrolling_table(area, (
        ("recipient", "Người nhận", 206),
        ("status", "Kết quả", 300),
        ("log", "Mã lịch sử", 100),
    ))
    for index, item in enumerate(results):
        name = names.get(item.attendee_id, f"Hồ sơ #{item.attendee_id}")
        tree.insert("", tk.END, iid=str(index), values=(
            name, result_label(item), item.email_log_id or "—",
        ))

    def show_note(_event: tk.Event | None = None) -> None:
        selected = tree.selection()
        note = _result_note(results[int(selected[0])]) if selected else ""
        selection_info.set(note)

    tree.bind("<<TreeviewSelect>>", show_note)
    if results:
        tree.selection_set("0")
        show_note()
    return _show(dialog)
