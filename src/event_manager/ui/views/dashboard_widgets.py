"""Các thành phần hiển thị dùng chung trong ba tab Dashboard."""

from decimal import Decimal
import tkinter as tk
from tkinter import ttk

from event_manager.ui.theme import (
    COLOR_APP_BG,
    COLOR_BORDER,
    COLOR_CARD_BG,
    COLOR_PRIMARY,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    FONT_BODY,
    FONT_SMALL,
)
from event_manager.ui.views.expense_dialog import format_currency


def wrapped_label(
    parent: tk.Misc, *, style: str, **options,
) -> ttk.Label:
    label = ttk.Label(parent, style=style, justify="left", **options)
    label.bind(
        "<Configure>",
        lambda event: label.configure(wraplength=max(1, event.width - 2)),
    )
    return label


class ScrollPanel(ttk.Frame):
    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, style="Content.TFrame")
        self.canvas = tk.Canvas(
            self, background=COLOR_APP_BG, highlightthickness=0,
            width=1, height=1, yscrollincrement=24,
        )
        scrollbar = ttk.Scrollbar(
            self, orient="vertical", command=self.canvas.yview,
        )
        self.canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.content = ttk.Frame(
            self.canvas, padding=(1, 7, 8, 10), style="Content.TFrame",
        )
        window = self.canvas.create_window(
            0, 0, anchor="nw", window=self.content,
        )
        self.canvas.bind(
            "<Configure>",
            lambda event: self.canvas.itemconfigure(window, width=event.width),
        )
        self.content.bind("<Configure>", self._update_scroll_region)

    def _update_scroll_region(self, _event: tk.Event) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))


class Metrics(ttk.Frame):
    def __init__(
        self, parent: tk.Misc, fields: dict[str, str], *,
        columns: int, compact: bool = False,
    ) -> None:
        super().__init__(parent, style="Content.TFrame")
        self.values: dict[str, ttk.Label] = {}
        for column in range(columns):
            self.columnconfigure(column, weight=1, uniform="metrics")
        for index, (key, title) in enumerate(fields.items()):
            row, column = divmod(index, columns)
            card = ttk.Frame(self, padding=(8, 5), style="Card.TFrame")
            card.grid(row=row, column=column, sticky="nsew", padx=2, pady=2)
            wrapped_label(card, text=title, style="CardCount.TLabel").pack(
                fill="x",
            )
            value = wrapped_label(
                card, text="—", style="Dashboard.Compact.TLabel" if compact
                else "Dashboard.Value.TLabel",
            )
            value.pack(fill="x", pady=(2, 0))
            self.values[key] = value

    def set_values(self, values: dict[str, str] | None = None) -> None:
        for key, widget in self.values.items():
            widget.configure(text=values[key] if values is not None else "—")


class DashboardTable(ttk.Frame):
    def __init__(
        self, parent: tk.Misc, columns: tuple[tuple[str, int], ...],
    ) -> None:
        super().__init__(parent, style="CardInner.TFrame", padding=3)
        keys = tuple(f"c{index}" for index in range(len(columns)))
        self.tree = ttk.Treeview(
            self, columns=keys, show="headings", height=4,
            style="Dashboard.Treeview",
        )
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.tree.grid(row=0, column=0, sticky="nsew")
        for axis, orient, method, row, column, sticky in (
            ("y", "vertical", self.tree.yview, 0, 1, "ns"),
            ("x", "horizontal", self.tree.xview, 1, 0, "ew"),
        ):
            bar = ttk.Scrollbar(self, orient=orient, command=method)
            self.tree.configure(**{f"{axis}scrollcommand": bar.set})
            bar.grid(row=row, column=column, sticky=sticky)
        for key, (heading, width) in zip(keys, columns):
            self.tree.heading(key, text=heading, anchor="w")
            self.tree.column(key, width=width, minwidth=width, anchor="w")
        self.note = wrapped_label(self, style="CardCount.TLabel")
        self.note.grid(row=2, column=0, sticky="ew", pady=(3, 0))
        self.tree.bind("<<TreeviewSelect>>", self._show_selection)
        self._batch = None
        self.bind("<Destroy>", self._cancel_batch, add="+")

    def _cancel_batch(self, _event: tk.Event | None = None) -> None:
        if self._batch is not None:
            self.after_cancel(self._batch)
            self._batch = None

    def _show_selection(self, _event: tk.Event) -> None:
        selected = self.tree.selection()
        if selected:
            self.note.configure(text=self.tree.set(selected[0], "c0"))

    def set_rows(
        self, rows: list[tuple[str, tuple[str, ...]]] | None = None, *,
        note: str = "Không có dữ liệu.",
    ) -> None:
        rows = rows or []
        self._cancel_batch()
        self.tree.delete(*self.tree.get_children())
        self.note.configure(text="" if rows else note)

        def insert_batch(start: int) -> None:
            end = min(start + 100, len(rows))
            for key, values in rows[start:end]:
                self.tree.insert("", "end", iid=key, values=values)
            self._batch = (
                self.after(1, insert_batch, end) if end < len(rows) else None
            )

        insert_batch(0)


ChartValue = int | Decimal
ChartRow = tuple[str, tuple[ChartValue, ...]]


class BarChart(ttk.Frame):
    """Biểu đồ thanh theo trang, dùng một thang đo cho toàn bộ dữ liệu."""

    PAGE_SIZE = 6

    def __init__(
        self, parent: tk.Misc, title: str, unit: str, *,
        colors: tuple[str, ...] = (COLOR_PRIMARY,),
        legends: tuple[str, ...] = (),
        money: bool = False,
    ) -> None:
        super().__init__(parent, style="Card.TFrame", padding=8)
        header = ttk.Frame(self, style="CardInner.TFrame")
        header.pack(fill="x")
        ttk.Label(header, text=title, style="CardTitle.TLabel").pack(
            anchor="w",
        )
        ttk.Label(header, text=unit, style="CardCount.TLabel").pack(anchor="w")
        if legends:
            legend = ttk.Frame(self, style="CardInner.TFrame")
            legend.pack(fill="x", pady=(5, 0))
            for color, label in zip(colors, legends):
                swatch = tk.Frame(legend, width=9, height=9, background=color)
                swatch.pack(side="left", padx=(0, 4))
                ttk.Label(legend, text=label, style="CardCount.TLabel").pack(
                    side="left", padx=(0, 12),
                )
        self.canvas = tk.Canvas(
            self, background=COLOR_CARD_BG, highlightthickness=0,
            width=1, height=54,
        )
        self.canvas.pack(fill="x", pady=(3, 0))
        self.canvas.bind("<Configure>", self._draw)
        self.canvas.bind("<Button-1>", self._select_row)
        self.detail = wrapped_label(self, text="", style="CardCount.TLabel")
        self.footer = ttk.Frame(self, style="CardInner.TFrame")
        self.page_label = ttk.Label(self.footer, style="CardCount.TLabel")
        self.page_label.pack(side="left", padx=(0, 8))
        self.previous = ttk.Button(
            self.footer, text="Trước", style="Outline.TButton",
            command=lambda: self._change_page(-1),
        )
        self.previous.pack(side="left")
        self.next = ttk.Button(
            self.footer, text="Sau", style="Outline.TButton",
            command=lambda: self._change_page(1),
        )
        self.next.pack(side="left", padx=4)
        self._colors = colors
        self._money = money
        self._rows: list[ChartRow] = []
        self._message = ""
        self._row_colors: tuple[str, ...] = ()
        self._page = 0
        self._maximum: ChartValue = 0
        self._row_height = 28 if len(colors) == 1 else 45

    def set_data(
        self, rows: list[ChartRow], *,
        row_colors: tuple[str, ...] = (),
        message: str = "Không có dữ liệu.",
    ) -> None:
        self._rows = rows
        self._message = message
        self._row_colors = row_colors
        self._maximum = max(
            (value for _, values in rows for value in values), default=0,
        )
        self._page = 0
        self._show_page()

    def _change_page(self, step: int) -> None:
        self._page += step
        self._show_page()

    def _page_rows(self) -> list[ChartRow]:
        start = self._page * self.PAGE_SIZE
        return self._rows[start:start + self.PAGE_SIZE]

    def _show_page(self) -> None:
        self.detail.pack_forget()
        pages = (len(self._rows) + self.PAGE_SIZE - 1) // self.PAGE_SIZE
        if pages > 1:
            self.page_label.configure(text=f"Trang {self._page + 1}/{pages}")
            self.previous.state([
                "disabled" if not self._page else "!disabled",
            ])
            self.next.state([
                "disabled" if self._page == pages - 1 else "!disabled",
            ])
            self.footer.pack(fill="x", pady=(5, 0))
        else:
            self.footer.pack_forget()
        height = len(self._page_rows()) * self._row_height + 8
        self.canvas.configure(height=max(46, height))
        self._draw()

    def _value_text(self, value: ChartValue) -> str:
        return format_currency(value) if self._money else str(value)

    def _measure(self, text: str) -> int:
        return int(self.tk.call("font", "measure", FONT_SMALL, text))

    def _fit_label(self, label: str, width: int) -> str:
        if self._measure(label) <= width:
            return label
        lower, upper = 0, len(label)
        while lower < upper:
            mid = (lower + upper + 1) // 2
            if self._measure(label[:mid] + "…") <= width:
                lower = mid
            else:
                upper = mid - 1
        return label[:lower] + "…"

    def _draw(self, _event: tk.Event | None = None) -> None:
        canvas = self.canvas
        canvas.delete("all")
        width = canvas.winfo_width()
        if not self._rows:
            canvas.create_text(
                5, 20, text=self._message, anchor="w",
                fill=COLOR_TEXT_MUTED, font=FONT_BODY,
                width=max(1, width - 10),
            )
            return
        rows = self._page_rows()
        label_width = min(230, max(55, width // 3))
        value_width = max(
            self._measure(self._value_text(v))
            for _, values in rows for v in values
        )
        bar_start = label_width + 17
        bar_width = max(0, width - bar_start - value_width - 14)
        for index, (name, values) in enumerate(rows):
            y = 5 + index * self._row_height
            color = self._row_colors[index] if self._row_colors else ""
            if color:
                canvas.create_oval(
                    4, y + 10, 11, y + 17, fill=color, outline="",
                )
            canvas.create_text(
                15 if color else 4, y + self._row_height / 2,
                text=self._fit_label(name, label_width - 4), anchor="w",
                font=FONT_SMALL, fill=COLOR_TEXT_PRIMARY,
            )
            for series, value in enumerate(values):
                center = y + (14 if len(values) == 1 else 11 + 18 * series)
                length = (
                    int(bar_width * value / self._maximum)
                    if self._maximum else 0
                )
                if bar_width:
                    canvas.create_rectangle(
                        bar_start, center - 4, bar_start + bar_width,
                        center + 4, fill=COLOR_APP_BG, outline=COLOR_BORDER,
                    )
                if length:
                    canvas.create_rectangle(
                        bar_start, center - 4, bar_start + length, center + 4,
                        fill=color or self._colors[series], outline="",
                    )
                canvas.create_text(
                    width - 4, center, text=self._value_text(value),
                    anchor="e", fill=COLOR_TEXT_PRIMARY, font=FONT_SMALL,
                )

    def _select_row(self, event: tk.Event) -> None:
        index = (event.y - 5) // self._row_height
        rows = self._page_rows()
        if 0 <= index < len(rows):
            label, _ = rows[index]
            self.detail.configure(text=label)
            if self.footer.winfo_manager():
                self.detail.pack(fill="x", before=self.footer)
            else:
                self.detail.pack(fill="x")
