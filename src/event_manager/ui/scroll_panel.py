"""Khung cuộn dọc cho nội dung Tkinter có chiều cao thay đổi."""

import tkinter as tk
from tkinter import ttk

from event_manager.ui.theme import COLOR_APP_BG


class ScrollPanel(ttk.Frame):
    def __init__(
        self, parent: tk.Misc, *, style: str = "Content.TFrame",
        background: str = COLOR_APP_BG, padding: tuple[int, ...] = (1, 7, 8, 10),
    ) -> None:
        super().__init__(parent, style=style)
        self.canvas = tk.Canvas(
            self, background=background, highlightthickness=0,
            width=1, height=1, yscrollincrement=24,
        )
        bar = ttk.Scrollbar(
            self, orient="vertical", command=self.canvas.yview, takefocus=False,
        )
        self.canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.content = ttk.Frame(self.canvas, padding=padding, style=style)
        window = self.canvas.create_window(0, 0, anchor="nw", window=self.content)
        self.canvas.bind(
            "<Configure>",
            lambda event: self.canvas.itemconfigure(window, width=event.width),
        )
        self.content.bind("<Configure>", self._update_scroll_region)
        self.canvas.bind("<MouseWheel>", self.scroll)
        self.content.bind("<MouseWheel>", self.scroll)

    def _update_scroll_region(self, _event: tk.Event) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def scroll(self, event: tk.Event) -> str:
        self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    def reveal(self, event: tk.Event) -> None:
        """Cuộn đủ để điều khiển vừa nhận focus nằm trong viewport."""
        widget = event.widget
        top = widget.winfo_rooty() - self.content.winfo_rooty()
        bottom = top + widget.winfo_height()
        offset = self.canvas.canvasy(0)
        viewport = self.canvas.winfo_height()
        height = self.content.winfo_height()
        if height <= viewport:
            return
        if top < offset:
            self.canvas.yview_moveto(max(0, top - 24) / height)
        elif bottom > offset + viewport:
            self.canvas.yview_moveto((bottom - viewport + 24) / height)
