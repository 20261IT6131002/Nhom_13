"""Cấu hình bảng màu, kiểu chữ và style giao diện dùng chung."""

from __future__ import annotations

from tkinter import font, ttk
from typing import Final


# Bảng màu chuẩn
COLOR_SIDEBAR: Final[str] = "#1E293B"
COLOR_SIDEBAR_ACTIVE: Final[str] = "#334155"
COLOR_APP_BG: Final[str] = "#F8FAFC"
COLOR_CARD_BG: Final[str] = "#FFFFFF"
COLOR_BORDER: Final[str] = "#E2E8F0"
COLOR_PRIMARY: Final[str] = "#2563EB"
COLOR_PRIMARY_HOVER: Final[str] = "#1D4ED8"
COLOR_TEXT_PRIMARY: Final[str] = "#0F172A"
COLOR_TEXT_MUTED: Final[str] = "#64748B"
COLOR_SUCCESS: Final[str] = "#16A34A"
COLOR_DANGER: Final[str] = "#DC2626"
COLOR_DANGER_HOVER: Final[str] = "#B91C1C"
COLOR_WARNING: Final[str] = "#D97706"
COLOR_DISABLED: Final[str] = "#94A3B8"
COLOR_ROW_SELECTED_BG: Final[str] = "#DBEAFE"
COLOR_ROW_SELECTED_FG: Final[str] = "#1E40AF"

# Kiểu chữ chuẩn (Segoe UI hệ thống Windows)
FONT_FAMILY: Final[str] = "Segoe UI"
FONT_APP_TITLE: Final[tuple[str, int]] = ("Segoe UI Semibold", 18)
FONT_PAGE_TITLE: Final[tuple[str, int]] = ("Segoe UI Semibold", 18)
FONT_PAGE_SUBTITLE: Final[tuple[str, int]] = ("Segoe UI", 10)
FONT_SECTION: Final[tuple[str, int]] = ("Segoe UI Semibold", 11)
FONT_BODY: Final[tuple[str, int]] = ("Segoe UI", 10)
FONT_BODY_BOLD: Final[tuple[str, int]] = ("Segoe UI Semibold", 10)
FONT_SMALL: Final[tuple[str, int]] = ("Segoe UI", 9)


def setup_theme(style: ttk.Style) -> None:
    """Đăng ký các style chuẩn cho toàn bộ ứng dụng."""
    if "clam" in style.theme_names():
        style.theme_use("clam")

    # Frames
    style.configure("App.TFrame", background=COLOR_APP_BG)
    style.configure("Sidebar.TFrame", background=COLOR_SIDEBAR)
    style.configure("Content.TFrame", background=COLOR_APP_BG)
    style.configure(
        "Card.TFrame",
        background=COLOR_CARD_BG,
        bordercolor=COLOR_BORDER,
        borderwidth=1,
        relief="solid",
    )
    style.configure("CardInner.TFrame", background=COLOR_CARD_BG)

    # Sidebar Labels & Buttons
    style.configure(
        "Brand.TLabel",
        background=COLOR_SIDEBAR,
        foreground="#FFFFFF",
        font=FONT_APP_TITLE,
    )
    style.configure(
        "BrandSubtitle.TLabel",
        background=COLOR_SIDEBAR,
        foreground="#94A3B8",
        font=FONT_SMALL,
    )
    style.configure(
        "Navigation.TButton",
        background=COLOR_SIDEBAR,
        foreground="#CBD5E1",
        borderwidth=0,
        anchor="w",
        padding=(18, 11),
        font=FONT_BODY,
    )
    style.map(
        "Navigation.TButton",
        background=[("active", COLOR_SIDEBAR_ACTIVE)],
        foreground=[("active", "#FFFFFF")],
    )
    style.configure(
        "Selected.Navigation.TButton",
        background=COLOR_PRIMARY,
        foreground="#FFFFFF",
        borderwidth=0,
        anchor="w",
        padding=(18, 11),
        font=FONT_BODY_BOLD,
    )
    style.map(
        "Selected.Navigation.TButton",
        background=[("active", COLOR_PRIMARY)],
        foreground=[("active", "#FFFFFF")],
    )

    # General Content Labels
    style.configure(
        "PageTitle.TLabel",
        background=COLOR_APP_BG,
        foreground=COLOR_TEXT_PRIMARY,
        font=FONT_PAGE_TITLE,
    )
    style.configure(
        "PageSubtitle.TLabel",
        background=COLOR_APP_BG,
        foreground=COLOR_TEXT_MUTED,
        font=FONT_PAGE_SUBTITLE,
    )
    style.configure(
        "CardTitle.TLabel",
        background=COLOR_CARD_BG,
        foreground=COLOR_TEXT_PRIMARY,
        font=FONT_SECTION,
    )
    style.configure(
        "CardCount.TLabel",
        background=COLOR_CARD_BG,
        foreground=COLOR_TEXT_MUTED,
        font=FONT_SMALL,
    )
    style.configure(
        "FormLabel.TLabel",
        background=COLOR_CARD_BG,
        foreground=COLOR_TEXT_PRIMARY,
        font=FONT_BODY,
    )
    style.configure(
        "FormRequired.TLabel",
        background=COLOR_CARD_BG,
        foreground=COLOR_DANGER,
        font=FONT_BODY_BOLD,
    )
    style.configure(
        "FormError.TLabel",
        background=COLOR_CARD_BG,
        foreground=COLOR_DANGER,
        font=FONT_SMALL,
    )
    style.configure(
        "Development.TLabel",
        background=COLOR_CARD_BG,
        foreground=COLOR_WARNING,
        font=("Segoe UI Semibold", 14),
    )
    style.configure(
        "Description.TLabel",
        background=COLOR_CARD_BG,
        foreground=COLOR_TEXT_MUTED,
        font=FONT_BODY,
    )
    style.configure(
        "Status.TLabel",
        background=COLOR_APP_BG,
        foreground=COLOR_TEXT_MUTED,
        font=FONT_SMALL,
    )

    # Action Buttons
    style.configure(
        "Primary.TButton",
        background=COLOR_PRIMARY,
        foreground="#FFFFFF",
        bordercolor=COLOR_PRIMARY,
        borderwidth=0,
        padding=(14, 8),
        font=FONT_BODY_BOLD,
    )
    style.map(
        "Primary.TButton",
        background=[
            ("disabled", COLOR_DISABLED),
            ("active", COLOR_PRIMARY_HOVER),
        ],
        foreground=[("disabled", "#FFFFFF"), ("active", "#FFFFFF")],
    )

    style.configure(
        "Secondary.TButton",
        background="#E2E8F0",
        foreground=COLOR_TEXT_PRIMARY,
        bordercolor="#CBD5E1",
        borderwidth=1,
        padding=(12, 6),
        font=FONT_BODY,
    )
    style.map(
        "Secondary.TButton",
        background=[("disabled", "#F1F5F9"), ("active", "#CBD5E1")],
        foreground=[("disabled", COLOR_DISABLED)],
    )

    style.configure(
        "Danger.TButton",
        background=COLOR_DANGER,
        foreground="#FFFFFF",
        bordercolor=COLOR_DANGER,
        borderwidth=0,
        padding=(12, 6),
        font=FONT_BODY_BOLD,
    )
    style.map(
        "Danger.TButton",
        background=[
            ("disabled", COLOR_DISABLED),
            ("active", COLOR_DANGER_HOVER),
        ],
        foreground=[("disabled", "#FFFFFF"), ("active", "#FFFFFF")],
    )

    style.configure(
        "Outline.TButton",
        background=COLOR_CARD_BG,
        foreground=COLOR_TEXT_PRIMARY,
        bordercolor=COLOR_BORDER,
        borderwidth=1,
        padding=(12, 6),
        font=FONT_BODY,
    )
    style.map(
        "Outline.TButton",
        background=[("disabled", "#F8FAFC"), ("active", "#F1F5F9")],
        foreground=[("disabled", COLOR_DISABLED)],
    )

    # Treeview Styles
    linespace = font.Font(root=style.master, font=FONT_BODY).metrics("linespace")
    style.configure(
        "Treeview",
        background=COLOR_CARD_BG,
        foreground=COLOR_TEXT_PRIMARY,
        fieldbackground=COLOR_CARD_BG,
        rowheight=max(32, linespace + 12),
        font=FONT_BODY,
        borderwidth=0,
    )
    style.map(
        "Treeview",
        background=[("selected", COLOR_ROW_SELECTED_BG)],
        foreground=[("selected", COLOR_ROW_SELECTED_FG)],
    )
    style.configure(
        "Treeview.Heading",
        background="#F1F5F9",
        foreground=COLOR_TEXT_PRIMARY,
        font=FONT_SECTION,
        padding=(8, 8),
        borderwidth=0,
        relief="flat",
    )
    style.map(
        "Treeview.Heading",
        background=[("active", "#E2E8F0")],
    )
