"""The main window: the side menu and the five screens."""

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup, QHBoxLayout, QMainWindow, QStackedWidget, QVBoxLayout, QWidget,
)  # fmt: skip

from chroniq.ui import pixels
from chroniq.ui.achievements import AchievementsScreen
from chroniq.ui.apps import AppsScreen
from chroniq.ui.palette_screen import PalettesScreen
from chroniq.ui.settings import SettingsScreen
from chroniq.ui.state import State
from chroniq.ui.summary import SummaryScreen
from chroniq.ui.widgets import Logo, MenuButton, PixelButton, label

WIDE, NARROW = 251, 83
STATUS_EVERY = 2_000  # milliseconds
SUMMARY_EVERY = 15_000


class MainWindow(QMainWindow):
    closed = Signal()

    def __init__(self, state: State):
        super().__init__()
        self.state = state
        self.setWindowTitle("ChronIQ")
        self.setMinimumSize(1180, 640)
        # Fit the smallest monitor, with room for the title bar.
        room = min(s.availableGeometry().height() for s in QGuiApplication.screens())
        self.resize(1280, min(900, room - 40))

        self.summary = SummaryScreen(state)
        self.apps = AppsScreen(state)
        self.achievements = AchievementsScreen(state)
        self.screens = QStackedWidget()
        body = QWidget()
        row = QHBoxLayout(body)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._side_menu())
        row.addWidget(self.screens, 1)
        self.setCentralWidget(body)
        self.set_narrow(state.database.setting("narrow_menu", False))

        self._repeat(STATUS_EVERY, self._show_status)
        self._repeat(SUMMARY_EVERY, self._refresh_summary)
        self._show_status()

    def _side_menu(self) -> QWidget:
        self.menu = QWidget()
        self.menu.setObjectName("sidebar")
        column = QVBoxLayout(self.menu)
        column.setContentsMargins(16, 24, 19, 16)
        column.setSpacing(6)
        self.logo, self.small_logo = Logo(216), Logo(48, small=True)
        column.addWidget(self.logo)
        column.addWidget(self.small_logo)
        column.addSpacing(18)

        group = QButtonGroup(self)
        self.menu_buttons = []
        for name, key, screen in (
            ("Summary", "summary", self.summary),
            ("Games and apps", "apps", self.apps),
            ("Achievements", "achievements", self.achievements),
            ("Palettes", "palettes", PalettesScreen(self.state)),
            ("Settings", "settings", SettingsScreen(self.state)),
        ):
            self.screens.addWidget(screen)
            button = MenuButton(name, pixels.MENU[key])
            button.clicked.connect(lambda _, screen=screen: self.show_screen(screen))
            group.addButton(button)
            self.menu_buttons.append(button)
            column.addWidget(button)
        self.menu_buttons[0].setChecked(True)

        column.addStretch()
        self.status, self.now = label(look="muted", wrap=True), label(look="strong", wrap=True)
        self.pause = PixelButton("Pause")
        self.pause.setFixedWidth(216)
        self.pause.clicked.connect(self.toggle_pause)
        self.shrink = PixelButton("Shrink menu")
        self.shrink.clicked.connect(lambda: self.set_narrow(not self.narrow))
        for widget in (self.status, self.now, self.pause, self.shrink):
            column.addWidget(widget)
        return self.menu

    def set_narrow(self, narrow: bool) -> None:
        self.narrow = narrow
        self.menu.setFixedWidth(NARROW if narrow else WIDE)
        self.small_logo.setVisible(narrow)
        for widget in (self.logo, self.status, self.now, self.pause):
            widget.setVisible(not narrow)
        for button in self.menu_buttons:
            button.small = narrow
            button.update()
        self.shrink.setText(">>" if narrow else "Shrink menu")
        self.shrink.setAccessibleName("Widen menu" if narrow else "Shrink menu")
        self.shrink.setFixedWidth(48 if narrow else 216)
        self.state.database.save_setting("narrow_menu", narrow)

    def show_screen(self, screen: QWidget) -> None:
        self.screens.setCurrentWidget(screen)
        if screen in (self.summary, self.apps, self.achievements):
            screen.refresh()

    def _repeat(self, every: int, action) -> None:
        timer = QTimer(self)
        timer.timeout.connect(action)
        timer.start(every)

    def _refresh_summary(self) -> None:
        if self.isVisible() and self.screens.currentWidget() is self.summary:
            self.summary.refresh()

    # --- Recording ---

    def toggle_pause(self) -> None:
        recorder = self.state.recorder
        if recorder:
            recorder.paused.clear() if recorder.paused.is_set() else recorder.paused.set()
            self._show_status()

    def _show_status(self) -> None:
        recorder = self.state.recorder
        self.pause.setEnabled(bool(recorder and not recorder.failed))
        if not recorder or recorder.failed or not recorder.is_alive():
            self.status.setText("Not recording")
            self.now.setText("Restart ChronIQ to try again" if recorder else "Needs Windows")
            return
        paused = recorder.paused.is_set()
        self.pause.setText("Resume" if paused else "Pause")
        self.status.setText("Recording is paused" if paused else "Recording now")
        front = recorder.front_app
        name = self.state.database.shown_name(front) if front else "Nothing in front"
        self.now.setText("No time is being added" if paused else name)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._refresh_summary()
        if self.screens.currentWidget() is self.achievements:
            self.achievements.refresh()

    def closeEvent(self, event) -> None:
        super().closeEvent(event)
        self.closed.emit()
