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


def default_path() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "Chroniq" / "chroniq.db"


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        # WAL lets you read totals while the tracker is writing.
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.executescript(SCHEMA)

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
            "INSERT INTO apps (key, name, path) VALUES (?, ?, ?)"
            " ON CONFLICT (key) DO UPDATE SET name = excluded.name, path = excluded.path"
            " RETURNING id",
            (app.key, app.name, app.path),
        ).fetchone()[0]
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

    def totals(self, since: date | None = None) -> list[Total]:
        """Time per app from `since` until now, or for all time."""
        rows = self.connection.execute(
            "SELECT apps.name, SUM(open_seconds), SUM(front_seconds)"
            " FROM sessions JOIN apps ON apps.id = sessions.app_id"
            " WHERE day >= ? GROUP BY apps.id",
            (since.isoformat() if since else "",),
        )
        return [Total(*row) for row in rows]
