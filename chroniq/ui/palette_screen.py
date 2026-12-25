"""The Palettes screen: pick a palette or make your own."""

from PySide6.QtCore import QTimer, QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QColorDialog, QGridLayout, QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)  # fmt: skip

from chroniq.palettes import DEFAULT, Palette
from chroniq.ui import pixels, theme
from chroniq.ui.state import State
from chroniq.ui.widgets import Logo, Panel, PixelButton, clear, draw_box, label, scrolled

COLOURS = [
    ("background", "Background"),
    ("panel", "Panels"),
    ("text", 'Text and "Chron"'),
    ("main", 'Main and "IQ"'),
    ("shade", "Shading"),
    ("second", "Apps in charts"),
]
COLUMNS = 3


class PaletteCard(QPushButton):
    def __init__(self, palette: Palette, note: str):
        super().__init__(palette.name)
        self.shown, self.note = palette, note
        self.setCheckable(True)
        self.setChecked(palette.id == theme.current().id)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(80)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        now = theme.current()
        lit = self.isChecked() or self.hasFocus() or self.underMouse()
        edge = now.main if lit else now.line
        draw_box(painter, self.width(), self.height(), self.shown.background, edge)
        pixels.draw_icon(painter, QRectF(16, 16, 48, 48), self.shown, self.shown.panel)
        painter.setPen(QColor(self.shown.text))
        painter.setFont(theme.pixel_font(24))
        words = self.rect().adjusted(78, 14, -10, -14)
        name = painter.fontMetrics().elidedText(
            self.text(), Qt.TextElideMode.ElideRight, words.width()
        )
        painter.drawText(words, Qt.AlignmentFlag.AlignTop, name)
        painter.setFont(theme.text_font(14))
        painter.drawText(words, Qt.AlignmentFlag.AlignBottom, self.note)


class ColourButton(QPushButton):
    def __init__(self, colour: str, name: str):
        super().__init__()
        self.colour = colour
        self.setAccessibleName(f"{name}: {colour}")
        self.setToolTip(colour)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(48)

    def paintEvent(self, event) -> None:
        now = theme.current()
        edge = now.text if self.hasFocus() or self.underMouse() else now.line
        draw_box(QPainter(self), self.width(), self.height(), self.colour, edge)


class PalettesScreen(QWidget):
    def __init__(self, state: State):
        super().__init__()
        self.setObjectName("page")
        self.state = state

        preview = Panel(padding=26)
        preview.fill = lambda palette: palette.background
        logos = QHBoxLayout()
        logos.setSpacing(48)
        logos.addStretch()
        logos.addWidget(Logo(432))
        logos.addWidget(Logo(120, small=True))
        logos.addStretch()
        preview.box.addLayout(logos)

        self.cards = QGridLayout()
        self.cards.setSpacing(14)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        self.editor = QVBoxLayout()

        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(36, 24, 36, 28)
        page.setSpacing(20)
        page.addWidget(label("Palettes", "title"))
        page.addWidget(preview)
        page.addLayout(self.cards)
        page.addLayout(self.actions)
        page.addLayout(self.editor)
        page.addStretch()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scrolled(content))

        state.palettes_changed.connect(lambda: QTimer.singleShot(0, self.refresh))
        self.refresh()

    def refresh(self) -> None:
        clear(self.cards)
        for index, palette in enumerate(self.state.all_palettes()):
            note = "Light" if palette.is_light else "Dark"
            if palette.id == DEFAULT.id:
                note += ", the default"
            elif self.state.is_own(palette):
                note += ", yours"
            card = PaletteCard(palette, note)
            card.clicked.connect(lambda _, palette=palette: self.state.use_palette(palette))
            self.cards.addWidget(card, index // COLUMNS, index % COLUMNS)

        clear(self.actions)
        copy = PixelButton("Make my own from this one")
        copy.clicked.connect(self.state.copy_palette)
        self.actions.addWidget(copy)
        clear(self.editor)
        if self.state.is_own(theme.current()):
            delete = PixelButton("Delete this palette")
            delete.clicked.connect(self.state.delete_palette)
            self.actions.addWidget(delete)
            self.editor.addWidget(self._editor(theme.current()))
        self.actions.addStretch()

    def _editor(self, palette: Palette) -> Panel:
        panel = Panel()
        panel.box.addWidget(label("Palette name", "strong"))
        name = QLineEdit(palette.name)
        name.setMaxLength(24)
        name.setMaximumWidth(320)
        name.setAccessibleName("Palette name")

        def rename() -> None:
            if name.text().strip() not in ("", palette.name):
                self.state.edit_palette(name=name.text().strip())

        name.editingFinished.connect(rename)
        panel.box.addWidget(name)
        grid = QGridLayout()
        grid.setSpacing(12)
        for index, (key, text) in enumerate(COLOURS):
            button = ColourButton(getattr(palette, key), text)
            button.clicked.connect(lambda _, key=key, text=text: self._pick_colour(key, text))
            grid.addWidget(label(text, "strong"), index // 3 * 2, index % 3)
            grid.addWidget(button, index // 3 * 2 + 1, index % 3)
        panel.box.addLayout(grid)
        panel.box.addWidget(
            label(
                "The text is easy to read on this background."
                if palette.is_readable
                else "The text may be hard to read. Try a bigger difference between the text and"
                " the background or panels.",
                wrap=True,
            )
        )
        return panel

    def _pick_colour(self, key: str, text: str) -> None:
        now = QColor(getattr(theme.current(), key))
        colour = QColorDialog.getColor(now, self, text)
        if colour.isValid():
            self.state.edit_palette(**{key: colour.name()})
