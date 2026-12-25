"""The Settings screen."""

import logging
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QMessageBox, QVBoxLayout, QWidget

from chroniq.ui.state import AWAY_CHOICES, State
from chroniq.ui.widgets import Choice, DropDown, Panel, Switch, clear, label, scrolled

log = logging.getLogger(__name__)


class SettingsScreen(QWidget):
    def __init__(self, state: State):
        super().__init__()
        self.setObjectName("page")
        self.state = state
        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(36, 24, 36, 28)
        page.setSpacing(16)
        page.addWidget(label("Settings", "title"))

        count = Panel()
        count.box.addWidget(label("Count time when an app is", "strong"))
        choice = Choice([("open", "Open, even if minimised"), ("front", "In front")], state.count_as)
        choice.chosen.connect(state.set_count_as)
        count.box.addWidget(choice)
        count.box.addWidget(
            label(
                "Both are always recorded, so switching also updates your past totals. You can"
                " set it differently for each app in Games and apps.",
                "muted",
                wrap=True,
            )
        )
        page.addWidget(count)

        away = DropDown(AWAY_CHOICES, state.away_minutes)
        away.setAccessibleName("Pause time in front when I'm away for")
        away.activated.connect(lambda: state.set_away_minutes(away.currentData()))
        page.addWidget(
            self._row(
                'Pause "in front" time when I\'m away for',
                "Away means no keyboard, mouse or Xbox controller input.",
                away,
            )
        )

        self.steam_row = QVBoxLayout()
        page.addLayout(self.steam_row)
        self._show_steam()
        state.steam_changed.connect(lambda: QTimer.singleShot(0, self._show_steam))

        if sys.platform == "win32":
            from chroniq import startup

            name = "Start with Windows"
            switch = Switch(startup.is_on(), name)
            switch.clicked.connect(lambda on: self._set_startup(switch, on))
            page.addWidget(self._row(name, "Records from the moment you sign in.", switch))

        name = "Keep recording when I close the window"
        tray = Switch(state.keep_in_tray, name)
        tray.clicked.connect(state.set_keep_in_tray)
        page.addWidget(self._row(name, "ChronIQ stays next to the clock on your taskbar.", tray))
        page.addStretch()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scrolled(content))

    def _show_steam(self) -> None:
        clear(self.steam_row)
        accounts = self.state.steam.accounts() if self.state.steam else []
        options = [(None, "Not linked"), *((a.id, a.name) for a in accounts)]
        choice = DropDown(options, self.state.steam_account)
        choice.setFixedWidth(220)
        choice.setEnabled(bool(accounts))
        choice.setAccessibleName("Steam account")
        choice.activated.connect(lambda: self.state.link_steam(choice.currentData()))
        note = (
            "Shows your achievements, read from Steam's files on this PC."
            if accounts
            else "Sign in to Steam on this PC first, then restart ChronIQ."
        )
        self.steam_row.addWidget(self._row("Steam account", note, choice))

    def _row(self, name: str, note: str, control: QWidget) -> Panel:
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(label(name, "strong"))
        words.addWidget(label(note, "muted", wrap=True))
        row = QHBoxLayout()
        row.addLayout(words, 1)
        row.addWidget(control)
        panel = Panel(padding=18)
        panel.box.addLayout(row)
        return panel

    def _set_startup(self, switch: Switch, on: bool) -> None:
        from chroniq import startup

        try:
            startup.turn_on() if on else startup.turn_off()
        except OSError:
            log.exception("Could not change the startup setting")
            QMessageBox.warning(self, "ChronIQ", "Windows didn't allow that change.")
            switch.setChecked(startup.is_on())
