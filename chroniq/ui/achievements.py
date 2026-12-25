"""The Achievements screen: how complete each Steam game is, and what's left."""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QRectF, QTimer, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from chroniq.database import SavedApp
from chroniq.games import tidy_folder
from chroniq.stats import format_time
from chroniq.steam import Achievement, Game
from chroniq.ui import pixels, theme
from chroniq.ui.pictures import Pictures
from chroniq.ui.state import State
from chroniq.ui.widgets import (
    AppPicture, Chart, Choice, DropDown, ListRow, Meter, NameLabel, Panel, PixelButton, clear,
    label, scrolled,
)  # fmt: skip

STATUSES = {"completed": "Completed", "started": "In progress", "none": "None unlocked"}
GROUPS = [("all", "All"), ("started", "In progress"), ("completed", "Completed")]
SORTS = [
    ("recent", "Latest unlock first"),
    ("percent", "Most complete first"),
    ("time", "Most played first"),
    ("name", "By name"),
]
SHOWN = [("all", "All"), ("unlocked", "Unlocked"), ("locked", "Locked")]


def short_day(day: datetime) -> str:
    return f"{day.day} {day:%b %Y}"


class GamePicture(AppPicture):
    """The picture the game has in Games and apps, or else the one Steam has."""

    def __init__(self, pictures: Pictures, game: Game, app: SavedApp | None, size: int):
        stand_in = SavedApp(0, game.name, "", "game", None, None, None)
        super().__init__(pictures, app or stand_in, size)
        self.image = QPixmap(str(game.picture)) if game.picture and not app else QPixmap()

    def paintEvent(self, event) -> None:
        if self.image.isNull():
            super().paintEvent(event)
        else:
            QPainter(self).drawPixmap(self.rect(), self.image)


class GameRow(ListRow):
    def __init__(self, pictures: Pictures, game: Game, app: SavedApp | None, time: float, picked: bool):
        name = app.name if app else game.name
        count = f"{game.unlocked} of {len(game.achievements)}"
        super().__init__(f"{name}, {count} achievements, {STATUSES[game.status]}", picked, height=78)
        self.game = game
        title = QHBoxLayout()
        title.setSpacing(10)
        title.addWidget(NameLabel(name, "strong"), 1)
        title.addWidget(label(f"{game.percent}%", "strong"))
        played = f", {format_time(time)} played" if time >= 60 else ""
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addStretch()
        words.addLayout(title)
        words.addWidget(NameLabel(f"{STATUSES[game.status]}, {count}{played}", "muted"))
        words.addSpacing(3)
        words.addWidget(Meter(game.unlocked / len(game.achievements), "main"))
        words.addStretch()
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 0, 12, 0)
        row.setSpacing(14)
        row.addWidget(GamePicture(pictures, game, app, 44))
        row.addLayout(words, 1)
        for part in self.findChildren(QWidget):
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


class AchievementList(Chart):
    """Draws only the rows on screen, because some games have hundreds."""

    ROW, PICTURE, DAY = 66, 44, 96

    def __init__(self, achievements: Sequence[Achievement]):
        super().__init__()
        self.achievements = achievements
        self.pictures: dict[Path, QPixmap] = {}
        self.setFixedHeight(len(achievements) * self.ROW)
        self.setAccessibleName(
            ". ".join(
                f"{a.name}, {'unlocked' if a.unlocked else 'locked'}: {self.explain(a)}"
                for a in achievements
            )
        )

    @staticmethod
    def explain(achievement: Achievement) -> str:
        if achievement.hidden and not achievement.unlocked:
            return "Hidden until you unlock it"
        return achievement.description or "No description"

    def note_at(self, x: float, y: float) -> str:
        index = int(y // self.ROW)
        if not 0 <= index < len(self.achievements):
            return ""
        achievement = self.achievements[index]
        return f"{achievement.name}: {self.explain(achievement)}"

    def _picture(self, file: Path) -> QPixmap:
        if file not in self.pictures:
            # The files have no extension, so read the bytes to find the format.
            picture = QPixmap()
            if file.is_file():
                picture.loadFromData(file.read_bytes())
            self.pictures[file] = picture
        return self.pictures[file]

    def paintEvent(self, event) -> None:
        palette = theme.current()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        first, last = event.rect().top() // self.ROW, event.rect().bottom() // self.ROW
        for index in range(max(0, first), min(last + 1, len(self.achievements))):
            achievement = self.achievements[index]
            top = index * self.ROW
            area = QRectF(0, top + (self.ROW - self.PICTURE) / 2, self.PICTURE, self.PICTURE)
            picture = self._picture(achievement.picture) if achievement.unlocked else QPixmap()
            if picture.isNull():
                fill = palette.main if achievement.unlocked else palette.raised
                ink = palette.on_main if achievement.unlocked else palette.muted
                painter.fillRect(area, QColor(fill))
                inner = area.adjusted(10, 10, -10, -10)
                trophy = pixels.cells(pixels.MENU["achievements"])
                pixels.draw(painter, inner, (8, 8), trophy, ink)
            else:
                painter.drawPixmap(area, picture, QRectF(picture.rect()))

            left = self.PICTURE + 14
            width = self.width() - left - self.DAY - 10
            name_colour = palette.text if achievement.unlocked else palette.muted
            lines = (
                (achievement.name, theme.text_font(15, bold=True), name_colour, 10),
                (self.explain(achievement), theme.text_font(14), palette.muted, 33),
            )
            for text, font, colour, down in lines:
                painter.setFont(font)
                painter.setPen(QColor(colour))
                text = painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, width)
                painter.drawText(
                    QRectF(left, top + down, width, 22), Qt.AlignmentFlag.AlignVCenter, text
                )
            day = "Locked"
            if achievement.unlocked:
                when = achievement.unlocked_at
                day = short_day(when) if when else "Unlocked"
            slot = QRectF(self.width() - self.DAY, top, self.DAY, self.ROW)
            align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight
            painter.setFont(theme.text_font(13))
            painter.setPen(QColor(palette.muted))
            painter.drawText(slot, align, day)


class AchievementsScreen(QWidget):
    def __init__(self, state: State):
        super().__init__()
        self.setObjectName("page")
        self.state = state
        self.group, self.shown = "all", "all"
        self.picked: int | None = None
        self.games: list[Game] = []
        self.apps: dict[int, SavedApp] = {}  # by the Steam game's id
        self.times: dict[int, float] = {}

        self.totals = label(look="muted", wrap=True)
        self.link = QVBoxLayout()

        groups = Choice(GROUPS, self.group)
        groups.chosen.connect(self._choose_group)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by game")
        self.search.setAccessibleName("Search by game")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._show_games)
        self.sort = DropDown(SORTS, "recent")
        self.sort.setAccessibleName("Sort games")
        self.sort.activated.connect(self._show_games)
        content = QWidget()
        self.rows = QVBoxLayout(content)
        self.rows.setContentsMargins(0, 0, 6, 0)
        self.rows.setSpacing(3)
        left = QVBoxLayout()
        left.setSpacing(12)
        left.addWidget(groups)
        left.addWidget(self.search)
        left.addWidget(self.sort)
        left.addWidget(scrolled(content), 1)

        content = QWidget()
        self.details = QVBoxLayout(content)
        self.details.setContentsMargins(0, 0, 6, 0)
        self.details_area = scrolled(content)

        self.browser = QWidget()
        columns = QHBoxLayout(self.browser)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(24)
        columns.addLayout(left, 4)
        columns.addWidget(self.details_area, 5)

        page = QVBoxLayout(self)
        page.setContentsMargins(36, 24, 30, 24)
        page.setSpacing(14)
        page.addWidget(label("Achievements", "title"))
        page.addWidget(self.totals)
        page.addLayout(self.link)
        page.addWidget(self.browser, 1)
        page.addStretch()

        # Wait a moment, because the change came from a button this replaces.
        state.steam_changed.connect(lambda: QTimer.singleShot(0, self._account_changed))

    def _account_changed(self) -> None:
        if self.isVisible():  # otherwise it's read when you open this screen
            self.refresh()

    def refresh(self) -> None:
        """Read everything again. Only called while this screen is open."""
        self.games = self.state.steam_games()
        self._match_apps()
        clear(self.link)
        linked = self.state.steam and self.state.steam_account is not None
        self.browser.setVisible(bool(self.games))
        self.totals.setVisible(bool(self.games))
        if not linked:
            self.link.addWidget(self._link_panel())
        elif not self.games:
            self.link.addWidget(
                self._message(
                    "No achievements found",
                    "Steam has no saved achievements for this account on this PC. They show up"
                    " here after you play a game with achievements. You can link another account"
                    " in Settings.",
                )
            )
        unlocked = sum(game.unlocked for game in self.games)
        completed = sum(game.status == "completed" for game in self.games)
        self.totals.setText(
            f"{unlocked:,} achievements unlocked in {len(self.games)} Steam games,"
            f" {completed} completed. Only games you've had on this PC are listed."
        )
        self._show_games()

    def _match_apps(self) -> None:
        """Find the time and picture ChronIQ has for each game."""
        apps = [app for app in self.state.database.apps() if app.kind == "game"]
        by_name = {app.original_name.lower(): app for app in apps}
        self.apps = {}
        for game in self.games:
            inside = f"{game.folder}\\"
            app = next(
                (a for a in apps if game.folder and tidy_folder(a.path).startswith(inside)),
                by_name.get(game.name.lower()),
            )
            if app:
                self.apps[game.id] = app
        front = {a.id for a in apps if (a.count_as or self.state.count_as) == "front"}
        totals: dict[int, float] = {}
        for _, app_id, open_seconds, front_seconds in self.state.database.daily_totals():
            seconds = front_seconds if app_id in front else open_seconds
            totals[app_id] = totals.get(app_id, 0) + seconds
        self.times = {game: totals.get(app.id, 0) for game, app in self.apps.items()}

    def _message(self, title: str, text: str) -> Panel:
        panel = Panel(spacing=10)
        panel.box.addWidget(label(title, "heading"))
        panel.box.addWidget(label(text, wrap=True))
        return panel

    def _link_panel(self) -> Panel:
        accounts = self.state.steam.accounts() if self.state.steam else []
        if not accounts:
            return self._message(
                "Steam isn't set up on this PC",
                "Install Steam and sign in, then restart ChronIQ to link your account.",
            )
        panel = self._message(
            "Link your Steam account",
            "ChronIQ reads the achievements that Steam already keeps on this PC. It doesn't need"
            " your password, and nothing leaves your PC.",
        )
        account = DropDown([(a.id, a.name) for a in accounts], accounts[0].id)
        account.setFixedWidth(260)
        account.setAccessibleName("Steam account")
        button = PixelButton("Link account")
        button.clicked.connect(lambda: self.state.link_steam(account.currentData()))
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(account)
        row.addWidget(button)
        row.addStretch()
        panel.box.addLayout(row)
        panel.box.addWidget(
            label("Epic has no official way for other apps to read achievements.", "muted", wrap=True)
        )
        return panel

    # --- Browsing ---

    def _choose_group(self, group: str) -> None:
        self.group = group
        self._show_games()

    def _name(self, game: Game) -> str:
        return self.apps[game.id].name if game.id in self.apps else game.name

    def _order(self, game: Game) -> tuple:
        first = {
            "recent": -(game.last_unlocked.timestamp() if game.last_unlocked else 0),
            "percent": -game.unlocked / len(game.achievements),
            "time": -self.times.get(game.id, 0),
            "name": 0,
        }[self.sort.currentData()]
        return first, self._name(game).lower()

    def _show_games(self) -> None:
        wanted = self.search.text().strip().lower()
        games = [
            game
            for game in sorted(self.games, key=self._order)
            if self.group in (game.status, "all")
            and (wanted in self._name(game).lower() or wanted in game.name.lower())
        ]
        if self.picked not in {game.id for game in games}:
            self.picked = games[0].id if games else None
        clear(self.rows)
        for game in games:
            row = GameRow(
                self.state.pictures,
                game,
                self.apps.get(game.id),
                self.times.get(game.id, 0),
                game.id == self.picked,
            )
            row.clicked.connect(lambda _, game=game: self._pick(game))
            self.rows.addWidget(row)
        if not games:
            self.rows.addWidget(label("Nothing here matches.", "muted"))
        self.rows.addStretch()
        self._show_details()

    def _pick(self, game: Game) -> None:
        self.picked = game.id
        for row in self.findChildren(GameRow):
            row.setChecked(row.game.id == game.id)
        self.details_area.verticalScrollBar().setValue(0)
        self._show_details()

    def _choose_shown(self, shown: str) -> None:
        self.shown = shown
        QTimer.singleShot(0, self._show_details)

    def _show_details(self) -> None:
        clear(self.details)
        game = next((game for game in self.games if game.id == self.picked), None)
        if game:
            self.details.addWidget(self._details_of(game))
        self.details.addStretch()

    def _details_of(self, game: Game) -> Panel:
        count = f"{game.unlocked} of {len(game.achievements)} achievements"
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addWidget(label(self._name(game), "heading", wrap=True))
        words.addWidget(label(f"{STATUSES[game.status]}, {count}", "muted", wrap=True))
        head = QHBoxLayout()
        head.setSpacing(16)
        head.addWidget(GamePicture(self.state.pictures, game, self.apps.get(game.id), 64))
        head.addLayout(words, 1)
        shown = Choice(SHOWN, self.shown)
        shown.chosen.connect(self._choose_shown)
        achievements = [
            a
            for a in game.achievements
            if self.shown == "all" or a.unlocked == (self.shown == "unlocked")
        ]
        # Unlocked first, latest at the top. The rest stay in the game's own order.
        achievements.sort(
            key=lambda a: (not a.unlocked, -(a.unlocked_at.timestamp() if a.unlocked_at else 0))
        )
        panel = Panel(spacing=14)
        panel.box.addLayout(head)
        panel.box.addWidget(Meter(game.unlocked / len(game.achievements), "main"))
        panel.box.addWidget(shown)
        if achievements:
            panel.box.addWidget(AchievementList(achievements))
        else:
            left = "You've unlocked them all." if self.shown == "locked" else "None unlocked yet."
            panel.box.addWidget(label(left, "muted"))
        return panel
