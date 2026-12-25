"""The palette in use, the fonts, and the styling of Qt's own widgets."""

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from chroniq import palettes
from chroniq.palettes import Palette
from chroniq.ui import pixels

FONTS = Path(__file__).with_name("fonts")
BORDER = 3  # the thickness of every pixel-style outline

_current = palettes.DEFAULT


def current() -> Palette:
    return _current


def load_fonts() -> None:
    for font in FONTS.glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(font))


def pixel_font(size: int) -> QFont:
    """For titles and big numbers."""
    font = QFont("Jersey 15")
    font.setPixelSize(size)
    return font


def text_font(size: int = 15, bold: bool = False) -> QFont:
    """For everything you need to read easily."""
    font = QFont("IBM Plex Sans")
    font.setPixelSize(size)
    font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return font


def use(palette: Palette) -> None:
    """Switch the whole program to a palette."""
    global _current
    _current = palette
    app = QApplication.instance()
    app.setStyleSheet(_style_sheet(palette))
    app.setWindowIcon(app_icon(palette))
    for widget in app.allWidgets():
        widget.update()


def app_icon(palette: Palette) -> QIcon:
    icon = QIcon()
    for size in (24, 48, 72, 240):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        pixels.draw_icon(painter, QRectF(0, 0, size, size), palette, palette.panel)
        painter.end()
        icon.addPixmap(pixmap)
    return icon


def _style_sheet(p: Palette) -> str:
    return f"""
    * {{ font-family: "IBM Plex Sans"; font-size: 15px; color: {p.text}; }}
    QMainWindow, QDialog, QMessageBox, #page, #page QScrollArea, #scrolled {{ background: {p.background}; }}
    #sidebar {{ background: {p.panel}; border-right: {BORDER}px solid {p.line}; }}
    QScrollArea {{ border: 0; background: transparent; }}
    QLabel {{ background: transparent; }}
    QLabel[look="title"] {{ font-family: "Jersey 15"; font-size: 44px; }}
    QLabel[look="heading"] {{ font-family: "Jersey 15"; font-size: 28px; }}
    QLabel[look="number"] {{ font-family: "Jersey 15"; font-size: 26px; }}
    QLabel[look="huge"] {{ font-family: "Jersey 15"; font-size: 84px; color: {p.main}; }}
    QLabel[look="strong"] {{ font-weight: 600; }}
    QLabel[look="lead"] {{ font-size: 17px; }}
    QLabel[look="muted"] {{ font-size: 14px; color: {p.muted}; }}
    QLineEdit, QComboBox {{
        min-height: 38px; padding: 0 10px; border: {BORDER}px solid {p.line};
        background: {p.background}; selection-background-color: {p.main};
        selection-color: {p.on_main};
    }}
    QLineEdit:focus, QComboBox:focus {{ border-color: {p.main}; }}
    QComboBox {{ background: {p.raised}; }}
    QComboBox::drop-down {{ border: 0; width: 24px; }}
    QComboBox QAbstractItemView, QMenu {{
        background: {p.panel}; border: {BORDER}px solid {p.line};
        selection-background-color: {p.main}; selection-color: {p.on_main}; outline: 0;
    }}
    QMenu::item {{ padding: 8px 20px; }}
    QMenu::item:selected {{ background: {p.main}; color: {p.on_main}; }}
    QScrollBar:vertical {{ background: transparent; width: 12px; margin: 0; }}
    QScrollBar::handle:vertical {{ background: {p.line}; min-height: 40px; }}
    QScrollBar::handle:vertical:hover {{ background: {p.muted}; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
        background: none; height: 0;
    }}
    QToolTip {{ background: {p.panel}; color: {p.text}; border: 1px solid {p.line}; }}
    QMessageBox QPushButton, QDialog QPushButton {{
        background: {p.raised}; border: {BORDER}px solid {p.line}; padding: 6px 16px;
    }}
    """
