"""Reads your achievements from the files Steam keeps on this PC.

Nothing is sent anywhere and no password is needed. Steam updates these files
itself while it runs. Their format isn't documented, so anything that can't be
read is skipped rather than guessed.
"""

import hashlib
import logging
import re
import struct
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from chroniq import games

# Steam's long account ids are its short ones plus this.
LONG_ID = 76561197960265728
APP_INFO = 0x0756442A  # the first bytes of the files with every game's name
UNREADABLE = (OSError, ValueError, IndexError, KeyError, AttributeError, TypeError, struct.error)

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Account:
    id: int
    name: str


@dataclass(frozen=True)
class Achievement:
    name: str
    description: str
    hidden: bool
    unlocked: bool
    unlocked_at: datetime | None  # Steam doesn't always know when
    picture: Path  # exists only once Steam has shown it


@dataclass(frozen=True)
class Game:
    id: int
    name: str
    folder: str | None  # as written by tidy_folder, while the game is installed
    picture: Path | None
    achievements: tuple[Achievement, ...]

    @property
    def unlocked(self) -> int:
        return sum(a.unlocked for a in self.achievements)

    @property
    def percent(self) -> int:
        """Rounded down, so only a completed game shows 100."""
        return 100 * self.unlocked // len(self.achievements)

    @property
    def status(self) -> str:
        """'completed', 'started' or 'none'."""
        if self.unlocked == len(self.achievements):
            return "completed"
        return "started" if self.unlocked else "none"

    @property
    def last_unlocked(self) -> datetime | None:
        return max((a.unlocked_at for a in self.achievements if a.unlocked_at), default=None)


def find_folder() -> Path | None:
    """Where Steam is installed, if it is."""
    if sys.platform != "win32":
        return None
    folder = games._read_value(r"HKCU\Software\Valve\Steam", "SteamPath")
    return Path(folder) if folder and Path(folder).is_dir() else None


class Steam:
    def __init__(self, folder: Path):
        self.folder = folder
        self.stats = folder / "appcache" / "stats"
        self._read: dict[Path, tuple[tuple[int, int], Any]] = {}
        self._names: dict[int, tuple[str, str]] = {}  # id -> (name, type)

    def accounts(self) -> list[Account]:
        """Everyone who has signed in to Steam on this PC, most recent first."""
        try:
            text = games._read_text(self.folder / "config" / "loginusers.vdf")
        except OSError:
            return []
        found = []
        for long_id, details in re.findall(
            r'"(\d{17})"\s*\{((?:\s*"(?:\\.|[^"\\])*")*)\s*\}', text
        ):
            name = games.steam_values(details, "PersonaName")
            used = games.steam_values(details, "Timestamp")
            when = int(used[0]) if used and used[0].isdigit() else 0
            account = Account(int(long_id) - LONG_ID, name[0] if name else long_id)
            found.append((when, account))
        return [account for _, account in sorted(found, key=lambda pair: -pair[0])]

    def games(self, account_id: int) -> list[Game]:
        """Every game with achievements that Steam has details of for this account."""
        progress = {}
        for file in self.stats.glob(f"UserGameStats_{account_id}_*.bin"):
            game_id = file.stem.rpartition("_")[2]
            if game_id.isdigit() and game_id not in games.STEAM_NOT_GAMES:
                progress[int(game_id)] = file
        self._find_names(progress)
        installed = self._installed()
        result = []
        for game_id, file in progress.items():
            try:
                game = self._game(game_id, file, installed.get(game_id))
            except UNREADABLE:
                log.exception("Could not read the achievements of Steam game %s", game_id)
                continue
            if game:
                result.append(game)
        return result

    def _game(self, game_id: int, progress: Path, installed: tuple[str, str] | None) -> Game | None:
        details_file = self.stats / f"UserGameStatsSchema_{game_id}.bin"
        if not details_file.exists():
            return None
        original, details = self._once(details_file, lambda data: _details(data, game_id))
        name, kind = self._names.get(game_id, ("", ""))
        if not details or kind.lower() not in ("", "game", "demo"):
            return None
        done = self._once(progress, lambda data: read_values(data)["cache"])
        pictures = self.folder / "appcache" / "achievementscache" / str(game_id)
        achievements = []
        for (group, bit), (title, description, hidden, picture) in details.items():
            state = done.get(group, {})
            when = state.get("AchievementTimes", {}).get(str(bit))
            achievements.append(
                Achievement(
                    title,
                    description,
                    hidden,
                    bool(when or state.get("data", 0) >> bit & 1),
                    datetime.fromtimestamp(when) if when else None,
                    pictures / hashlib.sha1(picture.encode()).hexdigest(),
                )
            )
        folder, installed_name = installed or (None, "")
        return Game(
            game_id,
            installed_name or name or original or f"Steam game {game_id}",
            folder,
            self._picture(game_id),
            tuple(achievements),
        )

    def _picture(self, game_id: int) -> Path | None:
        """The game's small icon, which is named after its contents."""
        folder = self.folder / "appcache" / "librarycache" / str(game_id)
        return next((f for f in folder.glob("*.jpg") if len(f.stem) == 40), None)

    def _installed(self) -> dict[int, tuple[str, str]]:
        """The (folder, name) of each installed game."""
        try:
            return {
                int(game_id): (games.tidy_folder(folder), name)
                for game_id, folder, name in games.steam_games(self.folder)
            }
        except OSError:
            log.exception("Could not read which Steam games are installed")
            return {}

    def _find_names(self, wanted: Iterable[int]) -> None:
        missing = set(wanted) - self._names.keys()
        if not missing:
            return
        for file in (self.folder / "appcache" / "appinfo").glob("appinfo_*.vdf"):
            try:
                self._names.update(read_names(file.read_bytes(), missing))
            except UNREADABLE:
                log.exception("Could not read the names in %s", file.name)
        for game_id in missing - self._names.keys():
            self._names[game_id] = ("", "")  # don't look again

    def _once(self, file: Path, read: Callable[[bytes], Any]) -> Any:
        """What `read` makes of a file, remembered until the file changes."""
        info = file.stat()
        version = info.st_mtime_ns, info.st_size
        if self._read.get(file, (None,))[0] != version:
            self._read[file] = version, read(file.read_bytes())
        return self._read[file][1]


def _details(data: bytes, game_id: int) -> tuple[str, dict]:
    """A game's own name, and its achievements by their (group, bit)."""
    game = read_values(data)[str(game_id)]
    found = {}
    for group, stat in game.get("stats", {}).items():
        for bit, achievement in stat.get("bits", {}).items():
            shown = achievement.get("display", {})
            found[group, int(bit)] = (
                _in_english(shown.get("name")) or achievement.get("name", ""),
                _in_english(shown.get("desc")),
                str(shown.get("hidden", 0)) == "1",
                str(shown.get("icon", "")),
            )
    return game.get("gamename", ""), found


def _in_english(text: Any) -> str:
    """Games write either plain text or one text per language."""
    if isinstance(text, dict):
        others = (value for language, value in text.items() if language != "token")
        text = text.get("english") or next(others, "")
    return str(text or "").strip()


# --- Steam's own file formats ---


def read_values(data: bytes, start: int = 0, keys: list[str] | None = None) -> dict[str, Any]:
    """Read Steam's binary lists of names and values, which can be nested.

    With `keys`, each name is a position in that list instead of text.
    """
    at = start

    def text() -> str:
        nonlocal at
        end = data.index(0, at)
        found = data[at:end].decode("utf-8", "replace")
        at = end + 1
        return found

    def number(kind: str) -> Any:
        nonlocal at
        [found] = struct.unpack_from(kind, data, at)
        at += struct.calcsize(kind)
        return found

    def group() -> dict[str, Any]:
        nonlocal at
        values: dict[str, Any] = {}
        while at < len(data):
            kind = data[at]
            at += 1
            if kind == 8:  # the end of this group
                break
            key = keys[number("<I")] if keys else text()
            if kind == 0:
                values[key] = group()
            elif kind == 1:
                values[key] = text()
            elif kind in (2, 4, 6):
                values[key] = number("<I")
            elif kind == 3:
                values[key] = number("<f")
            elif kind in (7, 10):
                values[key] = number("<Q")
            else:
                raise ValueError(f"unknown kind of value {kind}")
        return values

    return group()


def read_names(data: bytes, wanted: set[int]) -> dict[int, tuple[str, str]]:
    """The name and type of any `wanted` games in one of Steam's appinfo files.

    A file has a header, an 80-byte entry per game, the keys, and then the
    details of each game, which start with a 20-byte checksum.
    """
    header = struct.Struct("<9I")
    if len(data) < header.size:
        return {}
    magic, _, _, _, count, entries_size, _, keys_size, _ = header.unpack_from(data)
    if magic != APP_INFO:
        return {}
    entries = header.size + 8
    keys_start = entries + entries_size
    details = keys_start + keys_size
    keys = None
    found = {}
    for index in range(count):
        game_id, offset = struct.unpack_from("<2I", data, entries + index * 80)
        if game_id in wanted:
            keys = keys or data[keys_start:details].decode("utf-8", "replace").split("\0")
            values = read_values(data, details + offset + 20, keys)
            common = values.get("appinfo", {}).get("common", {})
            found[game_id] = str(common.get("name", "")), str(common.get("type", ""))
    return found
