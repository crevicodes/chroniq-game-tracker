"""What all the screens share: the database, your settings and the recorder."""

from dataclasses import replace
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from chroniq import palettes
from chroniq.database import Database
from chroniq.palettes import Palette
from chroniq.steam import Game, Steam
from chroniq.ui import theme
from chroniq.ui.pictures import Pictures

AWAY_CHOICES = [(5, "5 minutes"), (10, "10 minutes"), (20, "20 minutes"), (0, "Never pause")]


class State(QObject):
    apps_changed = Signal()  # an app was renamed, moved and so on
    palettes_changed = Signal()
    steam_changed = Signal()  # another Steam account was linked, or none

    def __init__(self, database_path: Path, recorder=None, steam: Steam | None = None):
        super().__init__()
        self.database = Database(database_path)
        self.pictures = Pictures(database_path.parent / "pictures")
        self.recorder = recorder  # None when not on Windows
        self.steam = steam  # None when Steam isn't installed
        self.steam_account: int | None = self.database.setting("steam_account", None)
        self.count_as: str = self.database.setting("count_as", "open")
        self.keep_in_tray: bool = self.database.setting("keep_in_tray", True)
        self.away_minutes: int = self.database.setting("away_minutes", 5)
        self._apply_away()
        self.own_palettes = [Palette(**p) for p in self.database.setting("own_palettes", [])]
        chosen = self.database.setting("palette", palettes.DEFAULT.id)
        theme.use(
            next((p for p in self.all_palettes() if p.id == chosen), palettes.DEFAULT)
        )

    # --- Settings ---

    def set_count_as(self, value: str) -> None:
        self.count_as = value
        self.database.save_setting("count_as", value)
        self.apps_changed.emit()

    def set_keep_in_tray(self, on: bool) -> None:
        self.keep_in_tray = on
        self.database.save_setting("keep_in_tray", on)

    def set_away_minutes(self, minutes: int) -> None:
        self.away_minutes = minutes
        self.database.save_setting("away_minutes", minutes)
        self._apply_away()

    def _apply_away(self) -> None:
        if self.recorder:
            self.recorder.watcher.away_after = self.away_minutes * 60 or float("inf")

    # --- Steam ---

    def link_steam(self, account_id: int | None) -> None:
        self.steam_account = account_id
        self.database.save_setting("steam_account", account_id)
        self.steam_changed.emit()

    def steam_games(self) -> list[Game]:
        if not self.steam or self.steam_account is None:
            return []
        return self.steam.games(self.steam_account)

    # --- Apps ---

    def customise(self, app_id: int, **changes: str | None) -> None:
        self.database.customise(app_id, **changes)
        self.apps_changed.emit()

    # --- Palettes ---

    def all_palettes(self) -> list[Palette]:
        return palettes.BUILT_IN + self.own_palettes

    def is_own(self, palette: Palette) -> bool:
        return any(own.id == palette.id for own in self.own_palettes)

    def use_palette(self, palette: Palette) -> None:
        self.database.save_setting("palette", palette.id)
        theme.use(palette)
        self.palettes_changed.emit()

    def copy_palette(self) -> None:
        """Make a palette of your own that starts out like the current one."""
        own = replace(
            theme.current(),
            id=f"own-{datetime.now():%Y%m%d%H%M%S%f}",
            name=f"My palette {len(self.own_palettes) + 1}",
        )
        self.own_palettes.append(own)
        self._save_palettes()
        self.use_palette(own)

    def edit_palette(self, **changes: str) -> None:
        edited = replace(theme.current(), **changes)
        self.own_palettes = [edited if p.id == edited.id else p for p in self.own_palettes]
        self._save_palettes()
        self.use_palette(edited)

    def delete_palette(self) -> None:
        self.own_palettes = [p for p in self.own_palettes if p.id != theme.current().id]
        self._save_palettes()
        self.use_palette(palettes.DEFAULT)

    def _save_palettes(self) -> None:
        self.database.save_setting("own_palettes", [p.to_dict() for p in self.own_palettes])
