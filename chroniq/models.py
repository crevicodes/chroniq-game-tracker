"""The small data types that the rest of Chroniq passes around."""

import re
from dataclasses import dataclass

# "app-1.0.9164" (Discord), "1.2.3" and similar folders that change on update.
VERSION_FOLDER = re.compile(r"^(app-|v)?\d+(\.\d+)+$")
# "Microsoft.WindowsCalculator_11.2_x64__8wekyb3d8bbwe" (Microsoft Store apps).
STORE_FOLDER = re.compile(r"^(?P<name>[^_]+)_\d+(\.\d+)+_.*__(?P<publisher>\w+)$")


@dataclass(frozen=True)
class App:
    """A program or game on this PC.

    `key` stays the same when the program updates. For a game it's the game's
    folder, so its launcher, anti-cheat and main program count as one game.
    """

    key: str
    name: str
    path: str
    is_game: bool = False  # a guess, which you can overrule with `chroniq mark`


@dataclass(frozen=True)
class Snapshot:
    """What was on the screen at one moment."""

    open_apps: frozenset[App]
    front_app: App | None  # None when you are away or on the desktop


def app_key(path: str) -> str:
    """Turn a program's path into an id that survives updates.

    Some programs install each version in a new folder. Without this, every
    update would show up as a brand new app with zero hours.
    """
    parts = []
    for part in path.lower().replace("/", "\\").split("\\"):
        store = STORE_FOLDER.match(part)
        if store:
            part = f"{store['name']}__{store['publisher']}"
        elif VERSION_FOLDER.match(part):
            part = "*"
        parts.append(part)
    return "\\".join(parts)
