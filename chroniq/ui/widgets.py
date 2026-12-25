"""The retro building blocks that the screens are made of."""

from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta
from html import escape
from typing import Any

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QSizePolicy, QToolTip, QVBoxLayout, QWidget,
)  # fmt: skip

from chroniq.database import SavedApp
from chroniq.palettes import Palette, mix
from chroniq.stats import HOUR_BLOCK, Bar, format_time
from chroniq.ui import pixels, theme
from chroniq.ui.pictures import Pictures

B = theme.BORDER
BLOCK, GAP = 8, 2  # charts are built from small blocks, like an old health bar


def draw_box(painter: QPainter, width: int, height: int, fill: str, line: str) -> None:
    """A filled box whose outline has its corner pixels missing."""
    painter.fillRect(B, B, width - 2 * B, height - 2 * B, QColor(fill))
    outline = QColor(line)
    painter.fillRect(B, 0, width - 2 * B, B, outline)
    painter.fillRect(B, height - B, width - 2 * B, B, outline)
    painter.fillRect(0, B, B, height - 2 * B, outline)
    painter.fillRect(width - B, B, B, height - 2 * B, outline)


def label(text: str = "", look: str = "", wrap: bool = False) -> QLabel:
    """`look` is one of the QLabel styles in theme.py."""
    result = QLabel(text)
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setProperty("look", look)
    result.setWordWrap(wrap)
    return result


class NameLabel(QLabel):
    """One line of text that ends in "…" when it doesn't fit."""

    def __init__(self, text: str, look: str):
        super().__init__(text)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setProperty("look", look)
        self.setToolTip(text)

    def minimumSizeHint(self) -> QSize:
        return QSize(40, super().minimumSizeHint().height())

    def paintEvent(self, event) -> None:
        text = self.fontMetrics().elidedText(
            self.text(), Qt.TextElideMode.ElideRight, self.width()
        )
        QPainter(self).drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter, text)


class BigNumber(QLabel):
    """The main total. A plain label leaves a big gap below this font's digits."""

    def __init__(self):
        super().__init__()
        self.setProperty("look", "huge")
        self.setFixedHeight(64)

    def paintEvent(self, event) -> None:
        QPainter(self).drawText(0, self.height() - 10, self.text())


def scrolled(content: QWidget) -> QScrollArea:
    content.setObjectName("scrolled")
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(content)
    return area


def clear(layout) -> None:
    """Remove everything from a layout."""
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()


class Panel(QFrame):
    """A box with a pixel outline and things stacked inside it."""

    def __init__(self, padding: int = 22, spacing: int = 12):
        super().__init__()
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(padding, padding, padding, padding)
        self.box.setSpacing(spacing)
        self.fill: Callable[[Palette], str] = lambda palette: palette.panel

    def paintEvent(self, event) -> None:
        palette = theme.current()
        draw_box(QPainter(self), self.width(), self.height(), self.fill(palette), palette.line)


class PixelButton(QPushButton):
    """A button with text or an 8 by 8 pixel picture. Lights up when checked."""

    def __init__(self, text: str = "", picture: str | None = None):
        super().__init__(text)
        self.picture = pixels.cells(picture) if picture else None
        self.setFont(theme.text_font(15, bold=True))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        if self.picture:
            return QSize(46, 46)
        metrics = QFontMetrics(theme.text_font(15, bold=True))
        return QSize(metrics.horizontalAdvance(self.text()) + 36, 46)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, event) -> None:
        palette = theme.current()
        painter = QPainter(self)
        fill, line, ink = palette.raised, palette.line, palette.text
        if self.isChecked():
            fill, line, ink = palette.main, palette.shade, palette.on_main
        if not self.isEnabled():
            ink = palette.line
        if self.underMouse() and self.isEnabled() and not self.isDown():
            fill = mix(palette.text, fill, 0.12)
        if self.hasFocus():
            line = palette.text
        draw_box(painter, self.width(), self.height(), fill, line)
        if self.picture:
            area = QRectF((self.width() - 24) // 2, (self.height() - 24) // 2, 24, 24)
            pixels.draw(painter, area, (8, 8), self.picture, ink)
        else:
            painter.setFont(theme.text_font(15, bold=True))
            painter.setPen(QColor(ink))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())


class MenuButton(QPushButton):
    """An entry in the side menu, which shrinks to only its picture."""

    def __init__(self, text: str, picture: str):
        super().__init__(text)
        self.picture = pixels.cells(picture)
        self.small = False
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(48)
        self.setToolTip(text)

    def paintEvent(self, event) -> None:
        palette = theme.current()
        painter = QPainter(self)
        ink = palette.on_main if self.isChecked() else palette.text
        if self.isChecked():
            painter.fillRect(self.rect(), QColor(palette.main))
        elif self.underMouse() or self.hasFocus():
            painter.fillRect(self.rect(), QColor(palette.raised))
        pixels.draw(painter, QRectF(12, 12, 24, 24), (8, 8), self.picture, ink)
        if not self.small:
            painter.setPen(QColor(ink))
            painter.setFont(theme.pixel_font(24))
            area = self.rect().adjusted(48, 0, 0, 0)
            painter.drawText(area, Qt.AlignmentFlag.AlignVCenter, self.text())


class ListRow(QPushButton):
    """A clickable row in a list, marked while it's the picked one."""

    def __init__(self, name: str, picked: bool, height: int):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(picked)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(height)

    def paintEvent(self, event) -> None:
        palette = theme.current()
        painter = QPainter(self)
        if self.isChecked() or self.underMouse() or self.hasFocus():
            painter.fillRect(self.rect(), QColor(palette.raised))
        if self.isChecked():
            painter.fillRect(0, 0, 4, self.height(), QColor(palette.main))


class Choice(QWidget):
    """A row of buttons of which one is always chosen."""

    chosen = Signal(object)

    def __init__(self, options: Sequence[tuple[Any, str]], value: Any):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.group = QButtonGroup(self)
        self.buttons: dict[Any, PixelButton] = {}
        for option, text in options:
            button = PixelButton(text)
            button.setCheckable(True)
            button.clicked.connect(lambda _, option=option: self.chosen.emit(option))
            self.group.addButton(button)
            self.buttons[option] = button
            row.addWidget(button)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.set_value(value)

    def set_value(self, value: Any) -> None:
        self.buttons[value].setChecked(True)


class Switch(PixelButton):
    def __init__(self, on: bool, name: str):
        super().__init__("On" if on else "Off")
        self.setCheckable(True)
        self.setChecked(on)
        self.setAccessibleName(name)
        self.setFixedWidth(76)
        self.toggled.connect(lambda on: self.setText("On" if on else "Off"))


class DropDown(QComboBox):
    """A drop-down that the mouse wheel can't change while you scroll past it."""

    def __init__(self, options: Sequence[tuple[Any, str]], value: Any):
        super().__init__()
        for option, text in options:
            self.addItem(text, option)
        self.setCurrentIndex(max(0, self.findData(value)))

    def wheelEvent(self, event) -> None:
        event.ignore()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        area = QRectF(self.width() - 30, (self.height() - 16) // 2, 16, 16)
        pixels.draw(QPainter(self), area, (8, 8), pixels.ARROW, theme.current().text)


class Logo(QWidget):
    """The full logo or, when `small`, the Q icon."""

    def __init__(self, width: int, small: bool = False, palette: Palette | None = None):
        super().__init__()
        self.small = small
        self.palette_shown = palette  # None follows the palette in use
        columns, rows = pixels.ICON_SIZE if small else pixels.LOGO_SIZE
        self.setFixedSize(width, width * rows // columns)
        self.setAccessibleName("ChronIQ")

    def paintEvent(self, event) -> None:
        palette = self.palette_shown or theme.current()
        area = QRectF(self.rect())
        if self.small:
            pixels.draw_icon(QPainter(self), area, palette, palette.panel)
        else:
            pixels.draw_logo(QPainter(self), area, palette)


class AppPicture(QWidget):
    def __init__(self, pictures: Pictures, app: SavedApp, size: int):
        super().__init__()
        self.pictures, self.app = pictures, app
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event) -> None:
        self.pictures.draw(QPainter(self), QRectF(self.rect()), self.app)


class Chart(QWidget):
    """A drawing that explains the part under the mouse."""

    def note_at(self, x: float, y: float) -> str:
        return ""

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            note = self.note_at(event.pos().x(), event.pos().y())
            # App names could look like HTML to Qt, so escape them.
            QToolTip.showText(event.globalPos(), f"<span>{escape(note)}</span>" if note else "", self)
            return True
        return super().event(event)


class BarChart(Chart):
    """Time per day or month, as columns of blocks. You can click a day."""

    day_clicked = Signal(object)

    def __init__(self):
        super().__init__()
        self.bars: list[Bar] = []
        self.colour = "main"
        self.setMinimumSize(300, 190)
        self.setMouseTracking(True)

    def _bar_at(self, x: float) -> Bar | None:
        index = int(x * len(self.bars) // max(1, self.width()))
        return self.bars[index] if 0 <= index < len(self.bars) else None

    def note_at(self, x: float, y: float) -> str:
        bar = self._bar_at(x)
        if not bar:
            return ""
        name = long_day(bar.day) if bar.day else bar.label
        return f"{name}: {format_time(bar.seconds)}"

    def mouseMoveEvent(self, event) -> None:
        bar = self._bar_at(event.position().x())
        clickable = bar and bar.day
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if clickable else Qt.CursorShape.ArrowCursor
        )

    def mouseReleaseEvent(self, event) -> None:
        bar = self._bar_at(event.position().x())
        if event.button() == Qt.MouseButton.LeftButton and bar and bar.day:
            self.day_clicked.emit(bar.day)

    def show_bars(self, bars: list[Bar], colour: str) -> None:
        self.bars, self.colour = bars, colour
        self.setAccessibleName(
            ", ".join(f"{bar.label} {format_time(bar.seconds)}" for bar in bars)
        )
        self.update()

    def paintEvent(self, event) -> None:
        if not self.bars:
            return
        palette = theme.current()
        painter = QPainter(self)
        peak = max(bar.seconds for bar in self.bars) or 1
        column = self.width() / len(self.bars)
        width = int(min(56, column - 10))
        text_height, chart_height = 22, self.height() - 2 * 22 - 8
        # Many columns leave no room for minutes.
        tight = column < 58
        for index, bar in enumerate(self.bars):
            centre = column * (index + 0.5)
            slot = QRectF(centre - column / 2, 0, column, text_height)
            painter.setPen(QColor(palette.text if bar.highlighted else palette.muted))
            painter.setFont(theme.text_font(13, bold=True))
            amount = short_time(bar.seconds) if tight else format_time(bar.seconds)
            painter.drawText(slot, Qt.AlignmentFlag.AlignCenter, amount)
            painter.setFont(theme.text_font(13))
            slot.moveTop(self.height() - text_height)
            painter.drawText(slot, Qt.AlignmentFlag.AlignCenter, bar.label)

            fill = QColor(getattr(palette, self.colour) if bar.highlighted else palette.line)
            blocks = round(chart_height * bar.seconds / peak / (BLOCK + GAP))
            if bar.seconds:
                blocks = max(blocks, 1)
            bottom = text_height + 4 + chart_height
            for block in range(blocks):
                top = bottom - block * (BLOCK + GAP) - BLOCK
                painter.fillRect(round(centre - width / 2), top, width, BLOCK, fill)


class Meter(QWidget):
    """A row of blocks, filled from the left."""

    def __init__(self, share: float, colour: str):
        super().__init__()
        self.share, self.colour = share, colour
        self.setFixedHeight(10)

    def paintEvent(self, event) -> None:
        palette = theme.current()
        painter = QPainter(self)
        filled = max(BLOCK, round(self.width() * self.share)) if self.share else 0
        for left in range(0, self.width(), BLOCK + GAP):
            colour = getattr(palette, self.colour) if left < filled else palette.line
            painter.fillRect(left, 0, min(BLOCK, self.width() - left), 10, QColor(colour))


class HourBlocks(QWidget):
    """Time of day. The stronger a block's colour, the more time it holds."""

    def __init__(self):
        super().__init__()
        self.hours: list[float] = []
        self.colour = "main"
        self.setMinimumSize(250, 210)

    def show_hours(self, hours: list[float], colour: str) -> None:
        self.hours, self.colour = hours, colour
        self.setAccessibleName(
            ", ".join(
                f"from {hour_name(i)} {format_time(seconds)}" for i, seconds in enumerate(hours)
            )
        )
        self.update()

    def paintEvent(self, event) -> None:
        if not self.hours:
            return
        palette = theme.current()
        painter = QPainter(self)
        peak = max(self.hours) or 1
        width, height = self.width() / 4, self.height() / 2
        for index, seconds in enumerate(self.hours):
            left, top = int(index % 4 * width), int(index // 4 * height)
            fill = mix(getattr(palette, self.colour), palette.line, seconds / peak)
            painter.fillRect(left, top, int(width) - 8, int(height) - 56, QColor(fill))
            slot = QRectF(left, top + height - 54, width, 22)
            painter.setPen(QColor(palette.text))
            painter.setFont(theme.text_font(13, bold=True))
            painter.drawText(slot, Qt.AlignmentFlag.AlignVCenter, format_time(seconds))
            slot.translate(0, 19)
            painter.setPen(QColor(palette.muted))
            painter.setFont(theme.text_font(13))
            painter.drawText(slot, Qt.AlignmentFlag.AlignVCenter, hour_name(index))


class Timeline(Chart):
    """When each app was open during one day, with a row for each app."""

    NAMES, ROW, AXIS = 180, 34, 24

    def __init__(self):
        super().__init__()
        self.rows: list[tuple[SavedApp, list[tuple[datetime, datetime]]]] = []
        self.colours: dict[str, str] = {}

    def show_rows(self, rows, colours: dict[str, str]) -> None:
        """`colours` has the palette colour for each kind of app."""
        self.rows, self.colours = rows, colours
        self.setFixedHeight(len(rows) * self.ROW + self.AXIS)
        self.setAccessibleName(
            ". ".join(
                f"{app.name}: "
                + ", ".join(f"{clock_time(start)} to {clock_time(end)}" for start, end in stretches)
                for app, stretches in rows
            )
        )
        self.update()

    def _x(self, moment: datetime) -> float:
        midnight = moment.replace(hour=0, minute=0, second=0, microsecond=0)
        share = (moment - midnight).total_seconds() / 86400
        return self.NAMES + share * (self.width() - self.NAMES)

    def note_at(self, x: float, y: float) -> str:
        index = int(y // self.ROW)
        if not 0 <= index < len(self.rows):
            return ""
        app, stretches = self.rows[index]
        if x < self.NAMES:
            return app.name
        # A short stretch is hard to hit, so allow a few pixels either side.
        near = [s for s in stretches if self._x(s[0]) - 4 <= x <= self._x(s[1]) + 4]
        if not near:
            return ""
        start, end = min(near, key=lambda s: abs((self._x(s[0]) + self._x(s[1])) / 2 - x))
        length = format_time((end - start).total_seconds())
        return f"{app.name}: {clock_time(start)} to {clock_time(end)} ({length})"

    def paintEvent(self, event) -> None:
        palette = theme.current()
        painter = QPainter(self)
        bottom = len(self.rows) * self.ROW
        hour = (self.width() - self.NAMES) / 24
        painter.setFont(theme.text_font(13))
        for block in range(24 // HOUR_BLOCK):
            left = round(self.NAMES + block * HOUR_BLOCK * hour)
            painter.fillRect(left, 0, 1, bottom, QColor(palette.line))
            painter.setPen(QColor(palette.muted))
            slot = QRectF(left, bottom, HOUR_BLOCK * hour, self.AXIS)
            painter.drawText(slot, Qt.AlignmentFlag.AlignVCenter, hour_name(block))
        painter.setFont(theme.text_font(14, bold=True))
        for index, (app, stretches) in enumerate(self.rows):
            top = index * self.ROW
            painter.setPen(QColor(palette.text))
            name = painter.fontMetrics().elidedText(
                app.name, Qt.TextElideMode.ElideRight, self.NAMES - 16
            )
            slot = QRectF(0, top, self.NAMES - 16, self.ROW)
            painter.drawText(slot, Qt.AlignmentFlag.AlignVCenter, name)
            fill = QColor(getattr(palette, self.colours[app.kind]))
            for start, end in stretches:
                left = round(self._x(start))
                width = max(3, round(self._x(end)) - left)
                painter.fillRect(left, top + 9, width, self.ROW - 18, fill)


class WeekGrid(Chart):
    """A block for every hour of each weekday. A stronger colour is more time."""

    NAMES, ROW, AXIS = 52, 22, 24

    def __init__(self):
        super().__init__()
        self.rows: list[tuple[str, list[float]]] = []
        self.colour = "main"
        self.setFixedHeight(7 * self.ROW + self.AXIS)

    def show_rows(self, rows: list[tuple[str, list[float]]], colour: str) -> None:
        self.rows, self.colour = rows, colour
        self.setAccessibleName(
            ", ".join(f"{name} {format_time(sum(hours))}" for name, hours in rows)
        )
        self.update()

    def note_at(self, x: float, y: float) -> str:
        row = int(y // self.ROW)
        hour = int((x - self.NAMES) * 24 // max(1, self.width() - self.NAMES))
        if not (0 <= row < len(self.rows) and 0 <= hour < 24):
            return ""
        name, hours = self.rows[row]
        return f"{name}, {clock_hour(hour)} to {clock_hour(hour + 1)}: {format_time(hours[hour])}"

    def paintEvent(self, event) -> None:
        palette = theme.current()
        painter = QPainter(self)
        painter.setFont(theme.text_font(13))
        painter.setPen(QColor(palette.muted))
        width = (self.width() - self.NAMES) / 24
        peak = max((max(hours) for _, hours in self.rows), default=0) or 1
        for row, (name, hours) in enumerate(self.rows):
            top = row * self.ROW
            slot = QRectF(0, top, self.NAMES, self.ROW - GAP)
            painter.drawText(slot, Qt.AlignmentFlag.AlignVCenter, name)
            for hour, seconds in enumerate(hours):
                left = round(self.NAMES + hour * width)
                right = round(self.NAMES + (hour + 1) * width) - GAP
                fill = shade_for(seconds, peak, self.colour, palette.raised)
                painter.fillRect(left, top, right - left, self.ROW - GAP, QColor(fill))
        for block in range(24 // HOUR_BLOCK):
            left = self.NAMES + block * HOUR_BLOCK * width
            slot = QRectF(left, 7 * self.ROW, HOUR_BLOCK * width, self.AXIS)
            painter.drawText(slot, Qt.AlignmentFlag.AlignVCenter, hour_name(block))


def shade_for(seconds: float, peak: float, colour: str, empty: str) -> str:
    """From `empty` for no time to the full palette colour for the most time."""
    if seconds < 1:
        return empty
    # Start at a quarter, so that even a few minutes can be seen.
    return mix(getattr(theme.current(), colour), empty, 0.25 + 0.75 * seconds / peak)


def long_day(day: date) -> str:
    """Like "Friday 25 December 2026"."""
    return f"{day:%A} {day.day} {day:%B %Y}"


def clock_time(moment: datetime) -> str:
    """Like "9:05 pm"."""
    # The last second of a day is really midnight.
    moment += timedelta(seconds=30)
    return f"{(moment.hour - 1) % 12 + 1}:{moment:%M} {'am' if moment.hour < 12 else 'pm'}"


def short_time(seconds: float) -> str:
    """Like format_time, but short enough for narrow columns: "42m", "1.9h", "137h"."""
    if round(seconds / 60) < 60:
        return format_time(seconds)
    hours = seconds / 3600
    return f"{hours:.1f}h" if hours < 9.95 else f"{hours:.0f}h"


def hour_name(block: int) -> str:
    """The time a 3-hour block starts, like "9 pm"."""
    return clock_hour(block * HOUR_BLOCK)


def clock_hour(hour: int) -> str:
    hour %= 24
    return f"{(hour - 1) % 12 + 1} {'am' if hour < 12 else 'pm'}"
