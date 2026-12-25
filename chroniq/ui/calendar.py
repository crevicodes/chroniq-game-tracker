"""The calendar that opens from the Summary screen to choose a day."""

from collections.abc import Callable
from datetime import date, timedelta

from PySide6.QtCore import QLocale, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from chroniq.palettes import DARK_TEXT, LIGHT_TEXT, contrast
from chroniq.stats import format_time
from chroniq.ui import pixels, theme
from chroniq.ui.widgets import Panel, PixelButton, label, long_day, shade_for

CELL_WIDTH, CELL_HEIGHT, GAP = 48, 40, 4
STEPS = {
    Qt.Key.Key_Left: -1,
    Qt.Key.Key_Right: 1,
    Qt.Key.Key_Up: -7,
    Qt.Key.Key_Down: 7,
}


def next_month(month: date, step: int) -> date:
    """The first day of the month `step` months after `month`."""
    months = month.year * 12 + month.month - 1 + step
    return date(months // 12, months % 12 + 1, 1)


class MonthGrid(QWidget):
    """The days of one month. The stronger a day's colour, the more time it holds."""

    picked = Signal(object)
    pointed = Signal(object)  # the mouse or arrow keys moved to another day
    left_month = Signal(object)  # the arrow keys moved to a day in another month

    def __init__(self):
        super().__init__()
        self.month = date.today().replace(day=1)
        self.first = self.last = self.day = date.today()
        self.selected: set[date] = set()
        self.times: dict[date, float] = {}
        self.colour = "main"
        # Monday or Sunday, whichever Windows is set to.
        self.week_start = QLocale.system().firstDayOfWeek().value - 1
        self.setFixedSize(7 * CELL_WIDTH + 6 * GAP, 7 * CELL_HEIGHT + 6 * GAP)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def show_month(self, month: date, times: dict[date, float]) -> None:
        self.month, self.times = month, times
        self.update()

    def can_pick(self, day: date) -> bool:
        return self.first <= day <= self.last

    def _days(self) -> list[date]:
        return [
            self.month + timedelta(days=ahead)
            for ahead in range((next_month(self.month, 1) - self.month).days)
        ]

    def area(self, day: date) -> QRect:
        blank = (self.month.weekday() - self.week_start) % 7
        row, column = divmod(blank + day.day - 1, 7)
        # The first row has the names of the weekdays.
        left, top = column * (CELL_WIDTH + GAP), (row + 1) * (CELL_HEIGHT + GAP)
        return QRect(left, top, CELL_WIDTH, CELL_HEIGHT)

    def _day_at(self, point: QPoint) -> date | None:
        for day in self._days():
            if self.area(day).contains(point) and self.can_pick(day):
                return day
        return None

    def point_to(self, day: date) -> None:
        self.day = day
        self.setAccessibleName(f"{long_day(day)}, {format_time(self.times.get(day, 0))}")
        self.pointed.emit(day)
        self.update()

    def mouseMoveEvent(self, event) -> None:
        day = self._day_at(event.position().toPoint())
        self.setCursor(Qt.CursorShape.PointingHandCursor if day else Qt.CursorShape.ArrowCursor)
        if day and day != self.day:
            self.point_to(day)

    def mouseReleaseEvent(self, event) -> None:
        day = self._day_at(event.position().toPoint())
        if day and event.button() == Qt.MouseButton.LeftButton:
            self.picked.emit(day)

    def keyPressEvent(self, event) -> None:
        if event.key() in STEPS:
            day = self.day + timedelta(days=STEPS[event.key()])
            if self.can_pick(day):
                if day.replace(day=1) != self.month:
                    self.left_month.emit(day)
                self.point_to(day)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            if self.can_pick(self.day):
                self.picked.emit(self.day)
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        palette = theme.current()
        painter = QPainter(self)
        painter.setFont(theme.text_font(13))
        painter.setPen(QColor(palette.muted))
        for column in range(7):
            # 5 January 1970 was a Monday.
            name = date(1970, 1, 5 + (self.week_start + column) % 7).strftime("%a")
            slot = QRect(column * (CELL_WIDTH + GAP), 0, CELL_WIDTH, CELL_HEIGHT)
            painter.drawText(slot, Qt.AlignmentFlag.AlignCenter, name)

        painter.setFont(theme.text_font(15, bold=True))
        peak = max(self.times.values(), default=0) or 1
        for day in self._days():
            area = self.area(day)
            if self.can_pick(day):
                fill = shade_for(self.times.get(day, 0), peak, self.colour, palette.raised)
                painter.fillRect(area, QColor(fill))
                ink = max(DARK_TEXT, LIGHT_TEXT, key=lambda colour: contrast(colour, fill))
            else:
                ink = palette.line
            if day in self.selected:
                # The gap keeps the outline visible on a day of the same colour.
                self._outline(painter, area, 5, palette.panel)
                self._outline(painter, area, 3, palette.text)
            elif day == self.day:
                self._outline(painter, area, 1, palette.text)
            painter.setPen(QColor(ink))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, str(day.day))

    @staticmethod
    def _outline(painter: QPainter, area: QRect, size: int, colour: str) -> None:
        ink = QColor(colour)
        left, top, width, height = area.getRect()
        painter.fillRect(left, top, width, size, ink)
        painter.fillRect(left, top + height - size, width, size, ink)
        painter.fillRect(left, top, size, height, ink)
        painter.fillRect(left + width - size, top, size, height, ink)


class CalendarPopup(QWidget):
    """Closes by itself when you pick a day or click somewhere else."""

    picked = Signal(object)

    def __init__(self, parent: QWidget, times_between: Callable[[date, date], dict[date, float]]):
        """`times_between` returns the time to show for each day from one to another."""
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # Without this, clicking the button that opened it would open it again.
        self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
        self.times_between = times_between
        self.back = PixelButton(picture=pixels.ARROW_LEFT)
        self.forward = PixelButton(picture=pixels.ARROW_RIGHT)
        self.back.setAccessibleName("Previous month")
        self.forward.setAccessibleName("Next month")
        self.back.clicked.connect(lambda: self._move(-1))
        self.forward.clicked.connect(lambda: self._move(1))
        self.title = label(look="heading")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header = QHBoxLayout()
        header.addWidget(self.back)
        header.addWidget(self.title, 1)
        header.addWidget(self.forward)

        self.grid = MonthGrid()
        self.grid.pointed.connect(self._describe)
        self.grid.left_month.connect(lambda day: self._show_month(day.replace(day=1)))
        self.grid.picked.connect(self._pick)
        self.note = label(look="strong")
        panel = Panel(padding=18)
        panel.box.addLayout(header)
        panel.box.addWidget(self.grid)
        panel.box.addWidget(self.note)
        panel.box.addWidget(label("A stronger colour means more time.", "muted"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(panel)

    def open_below(
        self, button: QWidget, day: date, selected: set[date], first: date, last: date, colour: str
    ) -> None:
        """Show the month of `day`. Only days from `first` to `last` can be picked."""
        grid = self.grid
        grid.first, grid.last, grid.selected, grid.colour = first, last, selected, colour
        self._show_month(day.replace(day=1))
        grid.point_to(day)
        self.adjustSize()
        spot = button.mapToGlobal(QPoint(0, button.height() + 6))
        room = (button.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        spot.setX(max(room.left(), min(spot.x(), room.right() - self.width())))
        spot.setY(max(room.top(), min(spot.y(), room.bottom() - self.height())))
        self.move(spot)
        self.show()
        grid.setFocus()

    def _move(self, step: int) -> None:
        self._show_month(next_month(self.grid.month, step))

    def _show_month(self, month: date) -> None:
        end = next_month(month, 1) - timedelta(days=1)
        self.grid.show_month(month, self.times_between(month, end))
        self.title.setText(f"{month:%B %Y}")
        self.back.setEnabled(month > self.grid.first)
        self.forward.setEnabled(end < self.grid.last)

    def _describe(self, day: date) -> None:
        self.note.setText(f"{long_day(day)}: {format_time(self.grid.times.get(day, 0))}")

    def _pick(self, day: date) -> None:
        self.close()
        self.picked.emit(day)
