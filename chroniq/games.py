"""Works out which programs are games, using the folders launchers install to."""

import json
import logging
import os
import re
import string
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

if sys.platform == "win32":
    import winreg

RESCAN_EVERY = 10 * 60  # seconds, so newly installed games are noticed

# Things Steam installs that aren't games.
STEAM_NOT_GAMES = {
    "228980",  # Steamworks Common Redistributables
    "250820",  # SteamVR
    "431960",  # Wallpaper Engine
}

log = logging.getLogger(__name__)

# Each launcher function below yields a (folder, name of the game) pair per game.
Games = Iterator[tuple[str, str]]


def tidy_folder(folder: str) -> str:
    """Write a folder one standard way, so two spellings of it compare equal."""
    return folder.replace("/", "\\").rstrip("\\").lower()


class GameLibrary:
    """Knows the install folder of every game the launchers told us about."""

    def __init__(self, launchers: "tuple[Callable[[], Games], ...] | None" = None):
        self.launchers = LAUNCHERS if launchers is None else launchers
        self.games: dict[str, str] = {}  # tidy folder -> name of the game
        self.last_scan = float("-inf")

    def scan(self) -> None:
        games = {}
        for launcher in self.launchers:
            try:
                for folder, name in launcher():
                    folder = tidy_folder(folder)
                    # A bare drive such as "d:" would turn everything into a game.
                    if name and "\\" in folder:
                        games[folder] = name
            except Exception:
                # Launchers change their files; one failing shouldn't stop the rest.
                log.exception("Could not read games from %s", launcher.__name__)
        self.games = games
        self.last_scan = time.monotonic()

    def find(self, path: str) -> tuple[str, str] | None:
        """The (folder, name) of the game this program belongs to, if any."""
        if time.monotonic() - self.last_scan > RESCAN_EVERY:
            self.scan()
        folder = tidy_folder(path)
        while "\\" in folder:
            folder = folder.rpartition("\\")[0]
            if folder in self.games:
                return folder, self.games[folder]
        return None


# --- One function per launcher ---


def steam() -> Games:
    steam_folder = _read_value(r"HKCU\Software\Valve\Steam", "SteamPath")
    if steam_folder:
        for app_id, folder, name in steam_games(Path(steam_folder)):
            if app_id not in STEAM_NOT_GAMES:
                yield folder, name


def steam_games(steam_folder: Path) -> Iterator[tuple[str, str, str]]:
    """The (id, folder, name) of everything Steam has installed."""
    libraries = steam_folder / "steamapps" / "libraryfolders.vdf"
    if not libraries.exists():
        return
    for library in steam_values(_read_text(libraries), "path"):
        for manifest in (Path(library) / "steamapps").glob("appmanifest_*.acf"):
            text = _read_text(manifest)
            app_ids = steam_values(text, "appid")
            names = steam_values(text, "name")
            folders = steam_values(text, "installdir")
            if app_ids and names and folders:
                yield app_ids[0], str(Path(library) / "steamapps" / "common" / folders[0]), names[0]


def steam_values(text: str, key: str) -> list[str]:
    """Every value of `key` in Steam's own file format: "key"   "value"."""
    found = re.findall(rf'^\s*"{key}"\s+"((?:\\.|[^"\\])*)"', text, re.MULTILINE | re.IGNORECASE)
    return [re.sub(r"\\(.)", r"\1", value) for value in found]


def epic() -> Games:
    manifests = _program_data() / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"
    for manifest in manifests.glob("*.item"):
        try:
            game = json.loads(_read_text(manifest))
        except json.JSONDecodeError:
            continue  # half-written while something is installing
        # Unreal Engine and its add-ons are listed here too.
        if "games" in game.get("AppCategories", ["games"]):
            yield game.get("InstallLocation", ""), game.get("DisplayName", "")


def riot() -> Games:
    metadata = _program_data() / "Riot Games" / "Metadata"
    for settings in metadata.glob("*/*.product_settings.yaml"):
        folder = riot_folder(_read_text(settings))
        if folder:
            yield folder, folder.rpartition("\\")[2]


def riot_folder(text: str) -> str | None:
    match = re.search(r'^product_install_full_path:\s*"?([^"\r\n]+)', text, re.MULTILINE)
    if not match:
        return None
    folder = match[1].strip().replace("/", "\\").rstrip("\\")
    # VALORANT is in "VALORANT\live" and Teamfight Tactics in "Teamfight Tactics\Live".
    parent, _, last = folder.rpartition("\\")
    if last.lower() == "live":
        folder = parent
    return None if folder.lower().endswith("riot client") else folder


def gog() -> Games:
    for game in _subkeys(r"HKLM\SOFTWARE\WOW6432Node\GOG.com\Games"):
        yield _read_value(game, "path") or "", _read_value(game, "gameName") or ""


def ubisoft() -> Games:
    for game in _subkeys(r"HKLM\SOFTWARE\WOW6432Node\Ubisoft\Launcher\Installs"):
        folder = (_read_value(game, "InstallDir") or "").replace("/", "\\").rstrip("\\")
        yield folder, folder.rpartition("\\")[2]


def ea() -> Games:
    for publisher in ("EA Games", "Origin Games"):
        for game in _subkeys(rf"HKLM\SOFTWARE\WOW6432Node\{publisher}"):
            folder = _read_value(game, "Install Dir") or ""
            name = _read_value(game, "DisplayName") or game.rpartition("\\")[2]
            yield folder, name


def battle_net() -> Games:
    for program in _subkeys(
        r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"
    ):
        name = _read_value(program, "DisplayName") or ""
        if _read_value(program, "Publisher") == "Blizzard Entertainment" and name != "Battle.net":
            yield _read_value(program, "InstallLocation") or "", name


def xbox() -> Games:
    """The Xbox app and Game Pass use an XboxGames folder on each drive."""
    for drive in string.ascii_uppercase:
        games = Path(f"{drive}:\\XboxGames")
        try:
            folders = [folder for folder in games.iterdir() if folder.is_dir()]
        except OSError:
            continue  # no such drive or folder
        for folder in folders:
            if folder.name != "GameSave":
                yield str(folder), folder.name


LAUNCHERS = (steam, epic, riot, gog, ubisoft, ea, battle_net, xbox)


# --- Reading files and the Windows registry ---


def _program_data() -> Path:
    return Path(os.environ["PROGRAMDATA"])


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def _open_key(key: str):
    root, _, rest = key.partition("\\")
    roots = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}
    return winreg.OpenKey(roots[root], rest)


def _read_value(key: str, name: str) -> str | None:
    try:
        with _open_key(key) as opened:
            return str(winreg.QueryValueEx(opened, name)[0])
    except OSError:
        return None  # that launcher isn't installed, or has no such value


def _subkeys(key: str) -> list[str]:
    try:
        with _open_key(key) as opened:
            count = winreg.QueryInfoKey(opened)[0]
            return [f"{key}\\{winreg.EnumKey(opened, i)}" for i in range(count)]
    except OSError:
        return []
