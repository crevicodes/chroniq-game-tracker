"""Saves usage to a SQLite file and adds up totals."""

import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from chroniq.models import App

SCHEMA = """
CREATE TABLE IF NOT EXISTS apps (
    id   INTEGER PRIMARY KEY,
    key  TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    path TEXT NOT NULL
);
-- One row per stretch of use. A stretch that passes midnight becomes two rows,
-- so each row belongs to exactly one day.
CREATE TABLE IF NOT EXISTS sessions (
    id            INTEGER PRIMARY KEY,
    app_id        INTEGER NOT NULL REFERENCES apps(id),
    day           TEXT NOT NULL,
    started_at    TEXT NOT NULL,
    ended_at      TEXT NOT NULL,
    open_seconds  REAL NOT NULL,
    front_seconds REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_by_day ON sessions(day);
"""

# Changes made to the tables since the first version, oldest first. Databases
# remember how many they have had, so never edit or reorder these: add to the end.
UPGRADES = [
    [
        # What Chroniq thinks (1 = game), and what you said: 'game', 'app',
        # 'off' (don't record it) or nothing.
        "ALTER TABLE apps ADD COLUMN detected_game INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE apps ADD COLUMN marked_as TEXT",
    ],
    [
        # Your changes to an app. Empty means "use the original".
        "ALTER TABLE apps ADD COLUMN custom_name TEXT",
        "ALTER TABLE apps ADD COLUMN picture TEXT",  # see ui/pictures.py
        "ALTER TABLE apps ADD COLUMN count_as TEXT",  # 'open' or 'front'
        "CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    ],
]

CUSTOM_COLUMNS = ("marked_as", "custom_name", "picture", "count_as")
KIND = "COALESCE(marked_as, CASE detected_game WHEN 1 THEN 'game' ELSE 'app' END)"


@dataclass
class Session:
    """One stretch of time in which an app was open."""

    app: App
    started_at: datetime
    ended_at: datetime
    open_seconds: float = 0
    front_seconds: float = 0
    id: int | None = None  # set once the session has been saved


@dataclass(frozen=True)
class Total:
    name: str
    open_seconds: float
    front_seconds: float
    is_game: bool = False


@dataclass(frozen=True)
class SavedApp:
    """An app as it's stored, including your changes to it."""

    id: int
    original_name: str
    path: str
    kind: str  # 'game', 'app' or 'off'
    custom_name: str | None
    picture: str | None
    count_as: str | None

    @property
    def name(self) -> str:
        return self.custom_name or self.original_name


@dataclass(frozen=True)
class SavedSession:
    app_id: int
    started_at: datetime
    ended_at: datetime
    open_seconds: float
    front_seconds: float


def default_path() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "Chroniq" / "chroniq.db"


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        # WAL lets you read totals while the tracker is writing.
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.executescript(SCHEMA)
        self._upgrade()

    def _upgrade(self) -> None:
        with self.connection:
            # Take the lock first, in case the tracker and a report both upgrade.
            self.connection.execute("BEGIN IMMEDIATE")
            done = self.connection.execute("PRAGMA user_version").fetchone()[0]
            for upgrade in UPGRADES[done:]:
                for statement in upgrade:
                    self.connection.execute(statement)
            if done < len(UPGRADES):
                self.connection.execute(f"PRAGMA user_version = {len(UPGRADES)}")

    def close(self) -> None:
        self.connection.close()

    def save(self, sessions: list[Session]) -> None:
        """Add new sessions and update the ones saved before."""
        with self.connection:  # commits at the end, or undoes it all on an error
            for session in sessions:
                if session.id is None:
                    self._insert(session)
                else:
                    self.connection.execute(
                        "UPDATE sessions SET ended_at = ?, open_seconds = ?,"
                        " front_seconds = ? WHERE id = ?",
                        (
                            session.ended_at.isoformat(timespec="seconds"),
                            session.open_seconds,
                            session.front_seconds,
                            session.id,
                        ),
                    )

    def _insert(self, session: Session) -> None:
        app = session.app
        app_id = self.connection.execute(
            "INSERT INTO apps (key, name, path, detected_game) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (key) DO UPDATE SET name = excluded.name,"
            " path = excluded.path, detected_game = excluded.detected_game"
            " RETURNING id",
            (app.key, app.name, app.path, app.is_game),
        ).fetchone()[0]
        if app.is_game:
            self._absorb_programs(app_id, app.key)
        session.id = self.connection.execute(
            "INSERT INTO sessions"
            " (app_id, day, started_at, ended_at, open_seconds, front_seconds)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                app_id,
                session.started_at.date().isoformat(),
                session.started_at.isoformat(timespec="seconds"),
                session.ended_at.isoformat(timespec="seconds"),
                session.open_seconds,
                session.front_seconds,
            ),
        ).lastrowid

    def _absorb_programs(self, game_id: int, folder: str) -> None:
        """Move time to a game that was saved before we knew it was one.

        Until then, each program in the game's folder was a separate app.
        """
        inside = "SELECT id FROM apps WHERE substr(key, 1, length(?)) = ?"
        prefix = folder + "\\"
        for column in CUSTOM_COLUMNS:
            self.connection.execute(
                f"UPDATE apps SET {column} = COALESCE({column},"
                f" (SELECT MAX({column}) FROM apps WHERE id IN ({inside}))) WHERE id = ?",
                (prefix, prefix, game_id),
            )
        self.connection.execute(
            f"UPDATE sessions SET app_id = ? WHERE app_id IN ({inside})",
            (game_id, prefix, prefix),
        )
        self.connection.execute(f"DELETE FROM apps WHERE id IN ({inside})", (prefix, prefix))

    def find_apps(self, name: str) -> list[tuple[int, str]]:
        """Apps called `name`, or if there are none, apps with `name` in theirs."""
        apps = self.connection.execute(
            "SELECT id, COALESCE(custom_name, name) AS shown FROM apps ORDER BY shown"
        ).fetchall()
        wanted = name.lower()
        exact = [app for app in apps if app[1].lower() == wanted]
        return exact or [app for app in apps if wanted in app[1].lower()]

    def customise(self, app_id: int, **changes: str | None) -> None:
        """Change any of CUSTOM_COLUMNS for one app. None undoes a change."""
        with self.connection:
            for column, value in changes.items():
                if column not in CUSTOM_COLUMNS:
                    raise ValueError(f"unknown column {column}")
                self.connection.execute(
                    f"UPDATE apps SET {column} = ? WHERE id = ?", (value, app_id)
                )

    def ignored_keys(self) -> set[str]:
        """Apps you asked Chroniq not to record."""
        rows = self.connection.execute("SELECT key FROM apps WHERE marked_as = 'off'")
        return {key for (key,) in rows}

    def apps(self) -> list[SavedApp]:
        rows = self.connection.execute(
            f"SELECT id, name, path, {KIND}, custom_name, picture, count_as FROM apps"
        )
        return [SavedApp(*row) for row in rows]

    def shown_name(self, app: App) -> str:
        """The name you gave an app that is being recorded, or its own."""
        row = self.connection.execute(
            "SELECT custom_name FROM apps WHERE key = ?", (app.key,)
        ).fetchone()
        return (row and row[0]) or app.name

    def sessions(self, since: date | None = None, until: date | None = None) -> list[SavedSession]:
        """Sessions from `since` up to and including `until`, or all of them."""
        rows = self.connection.execute(
            "SELECT app_id, started_at, ended_at, open_seconds, front_seconds"
            " FROM sessions WHERE day >= ? AND day <= ? ORDER BY started_at",
            ((since or date.min).isoformat(), (until or date.max).isoformat()),
        )
        return [
            SavedSession(
                app_id, datetime.fromisoformat(start), datetime.fromisoformat(end), open_, front
            )
            for app_id, start, end, open_, front in rows
        ]

    def first_day(self) -> date | None:
        """The first day with anything recorded."""
        day = self.connection.execute("SELECT MIN(day) FROM sessions").fetchone()[0]
        return date.fromisoformat(day) if day else None

    def daily_totals(self) -> list[tuple[date, int, float, float]]:
        """Each day's open and front seconds for each app."""
        rows = self.connection.execute(
            "SELECT day, app_id, SUM(open_seconds), SUM(front_seconds)"
            " FROM sessions GROUP BY day, app_id"
        )
        return [(date.fromisoformat(day), *amounts) for day, *amounts in rows]

    def setting(self, key: str, default: Any) -> Any:
        row = self.connection.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return json.loads(row[0]) if row else default

    def save_setting(self, key: str, value: Any) -> None:
        with self.connection:
            self.connection.execute(
                "INSERT INTO settings VALUES (?, ?)"
                " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)),
            )

    def totals(self, since: date | None = None) -> list[Total]:
        """Time per app from `since` until now, or for all time."""
        rows = self.connection.execute(
            "SELECT COALESCE(custom_name, name), SUM(open_seconds), SUM(front_seconds),"
            f" {KIND} = 'game'"
            " FROM sessions JOIN apps ON apps.id = sessions.app_id"
            f" WHERE day >= ? AND {KIND} != 'off' GROUP BY apps.id",
            (since.isoformat() if since else "",),
        )
        return [Total(name, open_, front, bool(game)) for name, open_, front, game in rows]
