"""Colours and type. Light and dark follow the Windows setting."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication


@dataclass(frozen=True)
class Theme:
    dark: bool
    background: QColor
    card: QColor
    text: QColor
    secondary: QColor
    separator: QColor
    fill: QColor
    fill_hover: QColor
    accent: QColor
    accent_hover: QColor
    link: QColor
    success: QColor
    error: QColor


LIGHT = Theme(
    dark=False,
    background=QColor("#F5F5F7"),
    card=QColor("#FFFFFF"),
    text=QColor("#1D1D1F"),
    secondary=QColor("#6E6E73"),
    separator=QColor(0, 0, 0, 20),
    fill=QColor(118, 118, 128, 30),
    fill_hover=QColor(118, 118, 128, 50),
    accent=QColor("#0071E3"),
    accent_hover=QColor("#0077ED"),
    link=QColor("#0066CC"),
    success=QColor("#34C759"),
    error=QColor("#D70015"),
)

DARK = Theme(
    dark=True,
    background=QColor("#1C1C1E"),
    card=QColor("#2C2C2E"),
    text=QColor("#F5F5F7"),
    secondary=QColor("#A1A1A6"),
    separator=QColor(255, 255, 255, 24),
    fill=QColor(118, 118, 128, 61),
    fill_hover=QColor(118, 118, 128, 92),
    accent=QColor("#0071E3"),
    accent_hover=QColor("#1580EB"),
    link=QColor("#409CFF"),
    success=QColor("#30D158"),
    error=QColor("#FF6961"),
)


def current() -> Theme:
    return DARK if QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark else LIGHT


def set_appearance(choice: str) -> None:
    """`choice` is system, light or dark."""
    schemes = {"light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}
    QGuiApplication.styleHints().setColorScheme(schemes.get(choice, Qt.ColorScheme.Unknown))


def stylesheet() -> str:
    """The look of plain labels and scroll bars. Everything else draws itself."""
    colors = current()

    def css(color: QColor) -> str:
        return f"rgba({color.red()},{color.green()},{color.blue()},{color.alpha()})"

    return f"""
        QWidget#root {{ background: {css(colors.background)}; }}
        QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; }}
        QLabel {{ color: {css(colors.text)}; background: transparent; }}
        QLabel[quiet="true"] {{ color: {css(colors.secondary)}; }}
        QLabel[bad="true"] {{ color: {css(colors.error)}; }}
        QScrollBar:vertical {{ background: transparent; width: 8px; margin: 6px 2px 6px 0; }}
        QScrollBar::handle:vertical {{ background: {css(colors.fill_hover)}; border-radius: 3px; min-height: 28px; }}
        QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
            background: none; height: 0; }}
        QToolTip {{ background: {css(colors.card)}; color: {css(colors.text)}; border: none; padding: 5px; }}
    """


def icon_font(size: int) -> QFont:
    """Windows' own icon set. The older name covers Windows 10."""
    families = QFontDatabase.families()
    result = QFont("Segoe Fluent Icons" if "Segoe Fluent Icons" in families else "Segoe MDL2 Assets")
    result.setPixelSize(size)
    return result


def font(size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """Segoe UI Variable is Windows 11's counterpart to Apple's San Francisco."""
    style = "Display" if size >= 20 else "Text"
    wanted = f"Segoe UI Variable {style}"
    result = QFont(wanted if wanted in QFontDatabase.families() else "Segoe UI")
    result.setPixelSize(size)
    result.setWeight(weight)
    if size >= 20:
        result.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 98.5)
    return result


# The colour of the badge for each kind of file.
def kind_color(fmt: str) -> QColor:
    kinds = {
        "#FF453A": {"pdf"},
        "#0A84FF": {"docx", "doc", "odt", "rtf"},
        "#30B350": {"xlsx", "xls", "ods"},
        "#FF7A1A": {"pptx", "ppt", "odp"},
        "#AF52DE": {"jpg", "png", "webp", "gif", "heic", "tiff", "bmp", "ico"},
    }
    return QColor(next((color for color, formats in kinds.items() if fmt in formats), "#8E8E93"))
