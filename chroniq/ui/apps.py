"""The Games and apps screen: sort, rename and customise each app."""

from collections import Counter
from datetime import date, timedelta

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)  # fmt: skip

from chroniq.database import SavedApp
from chroniq.stats import format_time
from chroniq.ui import pixels, theme
from chroniq.ui.state import State
from chroniq.ui.widgets import (
    AppPicture, Choice, DropDown, NameLabel, Panel, PixelButton, clear, label, scrolled,
)  # fmt: skip

KINDS = [("game", "Game"), ("app", "App"), ("off", "Don't record")]
GROUPS = [("all", "All"), ("game", "Games"), ("app", "Apps"), ("off", "Not recorded")]
COUNT_AS = [(None, "Default"), ("open", "Open"), ("front", "In front")]


class AppRow(QPushButton):
    """The clickable part of a row: picture, name and recent time."""

    def __init__(self, state: State, app: SavedApp, note: str, picked: bool):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(picked)
        self.setAccessibleName(f"Customise {app.name}")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(64)
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addStretch()
        for text, look in ((app.name, "strong"), (note, "muted")):
            line = NameLabel(text, look)
            line.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            words.addWidget(line)
        words.addStretch()
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 0, 10, 0)
        row.setSpacing(14)
        row.addWidget(AppPicture(state.pictures, app, 40))
        row.addLayout(words, 1)

    def paintEvent(self, event) -> None:
        palette = theme.current()
        painter = QPainter(self)
        if self.isChecked() or self.underMouse() or self.hasFocus():
            painter.fillRect(self.rect(), QColor(palette.raised))
        if self.isChecked():
            painter.fillRect(0, 0, 4, self.height(), QColor(palette.main))


class Editor(Panel):
    """Everything you can change about one app."""

    def __init__(self, state: State, app: SavedApp):
        super().__init__(padding=22, spacing=8)
        self.state, self.app = state, app

        title, kind = label(app.name, "heading", wrap=True), dict(KINDS)[app.kind]
        renamed = f"Originally {app.original_name}" if app.custom_name else kind
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addWidget(title)
        words.addWidget(label(renamed, "muted", wrap=True))
        head = QHBoxLayout()
        head.setSpacing(16)
        head.addWidget(AppPicture(state.pictures, app, 64))
        head.addLayout(words, 1)
        self.box.addLayout(head)

        self._heading("Name")
        self.name = QLineEdit(app.custom_name or "")
        self.name.setPlaceholderText(app.original_name)
        self.name.setMaxLength(60)
        self.name.setAccessibleName("Name")
        self.name.editingFinished.connect(self._rename)
        self.box.addWidget(self.name)

        self._heading("Picture")
        pictures = QHBoxLayout()
        pictures.setSpacing(4)
        for name, art in pixels.PICTURES.items():
            button = PixelButton(picture=art)
            button.setCheckable(True)
            button.setChecked(app.picture == f"pixel:{name}")
            button.setAccessibleName(f"Use the {name} picture")
            button.setToolTip(name.capitalize())
            button.clicked.connect(lambda _, name=name: self._change(picture=f"pixel:{name}"))
            pictures.addWidget(button)
        pictures.addStretch()
        self.box.addLayout(pictures)
        own, original = PixelButton("Choose an image"), PixelButton("Use its own icon")
        own.clicked.connect(self._choose_image)
        original.clicked.connect(lambda: self._change(picture=None))
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        buttons.addWidget(own)
        buttons.addWidget(original)
        buttons.addStretch()
        self.box.addLayout(buttons)

        self._heading("Counts as")
        kinds = Choice(KINDS, app.kind)
        kinds.chosen.connect(lambda kind: self._change(marked_as=kind))
        self.box.addWidget(kinds)
        note = (
            "Ignored completely. Time from before is kept, and comes back if you record it again."
            if app.kind == "off"
            else "Its past time moves with it."
        )
        self.box.addWidget(label(note, "muted", wrap=True))

        self._heading("Count time when it's")
        count_as = Choice(COUNT_AS, app.count_as)
        count_as.chosen.connect(lambda value: self._change(count_as=value))
        self.box.addWidget(count_as)

        self.box.addSpacing(10)
        undo = PixelButton("Undo all changes")
        undo.clicked.connect(
            lambda: self._change(custom_name=None, picture=None, marked_as=None, count_as=None)
        )
        self.box.addWidget(undo)
        self.box.addStretch()

    def _heading(self, text: str) -> None:
        self.box.addSpacing(8)
        self.box.addWidget(label(text, "strong"))

    def _change(self, **changes: str | None) -> None:
        self.state.customise(self.app.id, **changes)

    def _rename(self) -> None:
        name = self.name.text().strip() or None
        if name == self.app.original_name:
            name = None
        if name != self.app.custom_name:
            self._change(custom_name=name)

    def _choose_image(self) -> None:
        file, _ = QFileDialog.getOpenFileName(
            self, "Choose an image", "", "Images (*.png *.jpg *.jpeg *.bmp *.gif *.ico *.webp)"
        )
        if not file:
            return
        picture = self.state.pictures.add(self.app, file)
        if picture:
            self._change(picture=picture)
        else:
            QMessageBox.warning(self, "ChronIQ", "That file couldn't be opened as an image.")


class AppsScreen(QWidget):
    def __init__(self, state: State):
        super().__init__()
        self.setObjectName("page")
        self.state = state
        self.group = "all"
        self.picked: int | None = None

        groups = Choice(GROUPS, self.group)
        groups.chosen.connect(self._choose_group)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by name")
        self.search.setAccessibleName("Search by name")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh)

        content = QWidget()
        self.rows = QVBoxLayout(content)
        self.rows.setContentsMargins(0, 0, 6, 0)
        self.rows.setSpacing(3)
        left = QVBoxLayout()
        left.setSpacing(12)
        left.addWidget(groups)
        left.addWidget(self.search)
        left.addWidget(scrolled(content), 1)

        content = QWidget()
        self.editor = QVBoxLayout(content)
        self.editor.setContentsMargins(0, 0, 6, 0)
        editor = scrolled(content)
        editor.setFixedWidth(424)

        columns = QHBoxLayout()
        columns.setSpacing(24)
        columns.addLayout(left, 1)
        columns.addWidget(editor)
        page = QVBoxLayout(self)
        page.setContentsMargins(36, 24, 30, 24)
        page.setSpacing(14)
        page.addWidget(label("Games and apps", "title"))
        page.addLayout(columns, 1)

        # Wait a moment before redrawing, because the change came from a
        # button or drop-down that redrawing will replace.
        state.apps_changed.connect(lambda: QTimer.singleShot(0, self.refresh))
        self.refresh()

    def _choose_group(self, group: str) -> None:
        self.group = group
        self.refresh()

    def _pick(self, app_id: int) -> None:
        self.picked = app_id
        QTimer.singleShot(0, self.refresh)

    def refresh(self) -> None:
        apps = self.state.database.apps()
        week: Counter[int] = Counter()
        front_only = {a.id for a in apps if (a.count_as or self.state.count_as) == "front"}
        for session in self.state.database.sessions(date.today() - timedelta(days=6)):
            front = session.app_id in front_only
            week[session.app_id] += session.front_seconds if front else session.open_seconds
        apps.sort(key=lambda app: (-week[app.id], app.name.lower()))

        wanted = self.search.text().strip().lower()
        shown = [
            app
            for app in apps
            if self.group in (app.kind, "all")
            and (wanted in app.name.lower() or wanted in app.original_name.lower())
        ]
        if apps and self.picked not in {app.id for app in apps}:
            self.picked = (shown or apps)[0].id

        clear(self.rows)
        for app in shown:
            time = f"{format_time(week[app.id])} in the last 7 days"
            row = AppRow(
                self.state, app, "Not recorded" if app.kind == "off" else time, app.id == self.picked
            )
            row.clicked.connect(lambda _, app_id=app.id: self._pick(app_id))
            kind = DropDown(KINDS, app.kind)
            kind.setFixedWidth(150)
            kind.setAccessibleName(f"What {app.name} counts as")
            kind.activated.connect(
                lambda _, kind=kind, app_id=app.id: self.state.customise(
                    app_id, marked_as=kind.currentData()
                )
            )
            line = QWidget()
            layout = QHBoxLayout(line)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(row, 1)
            layout.addWidget(kind)
            self.rows.addWidget(line)
        if not shown:
            text = "Nothing here matches." if apps else "Apps show up here once they're recorded."
            self.rows.addWidget(label(text, "muted"))
        self.rows.addStretch()

        clear(self.editor)
        for app in apps:
            if app.id == self.picked:
                self.editor.addWidget(Editor(self.state, app))
        self.editor.addStretch()
