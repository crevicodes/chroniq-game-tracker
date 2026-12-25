"""Saves usage to a SQLite file and adds up totals."""

import os
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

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
        # What Chroniq thinks (1 = game), and what you said ('game', 'app' or nothing).
        "ALTER TABLE apps ADD COLUMN detected_game INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE apps ADD COLUMN marked_as TEXT",
    ],
]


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
        self.connection.execute(
            "UPDATE apps SET marked_as = COALESCE(marked_as,"
            f" (SELECT MAX(marked_as) FROM apps WHERE id IN ({inside}))) WHERE id = ?",
            (prefix, prefix, game_id),
        )
        self.connection.execute(
            f"UPDATE sessions SET app_id = ? WHERE app_id IN ({inside})",
            (game_id, prefix, prefix),
        )
        self.connection.execute(f"DELETE FROM apps WHERE id IN ({inside})", (prefix, prefix))

    def find_apps(self, name: str) -> list[tuple[int, str]]:
        """Apps called `name`, or if there are none, apps with `name` in theirs."""
        apps = self.connection.execute("SELECT id, name FROM apps ORDER BY name").fetchall()
        wanted = name.lower()
        exact = [app for app in apps if app[1].lower() == wanted]
        return exact or [app for app in apps if wanted in app[1].lower()]

    def mark(self, app_id: int, marked_as: str | None) -> None:
        """Say that an app is a 'game' or an 'app'. None goes back to the guess."""
        with self.connection:
            self.connection.execute(
                "UPDATE apps SET marked_as = ? WHERE id = ?", (marked_as, app_id)
            )

    def totals(self, since: date | None = None) -> list[Total]:
        """Time per app from `since` until now, or for all time."""
        rows = self.connection.execute(
            "SELECT apps.name, SUM(open_seconds), SUM(front_seconds),"
            " CASE WHEN marked_as IS NULL THEN detected_game ELSE marked_as = 'game' END"
            " FROM sessions JOIN apps ON apps.id = sessions.app_id"
            " WHERE day >= ? GROUP BY apps.id",
            (since.isoformat() if since else "",),
        )
        return [Total(name, open_, front, bool(game)) for name, open_, front, game in rows]
