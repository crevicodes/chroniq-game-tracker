"""Turns a stream of snapshots into sessions. Has no Windows code in it."""

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta

from chroniq.database import Database, Session
from chroniq.models import App, Snapshot

CHECK_EVERY = 2  # seconds between looks at the screen
SAVE_EVERY = 10  # seconds between saves, so a crash loses very little
LONGEST_GAP = 15  # a longer gap means the PC was asleep, so it isn't counted

log = logging.getLogger(__name__)


class Tracker:
    def __init__(self, database: Database):
        self.database = database
        self.sessions: dict[str, Session] = {}  # app key -> session in progress
        self.front_app: App | None = None  # what you're using right now

    def record(self, snapshot: Snapshot, now: datetime, elapsed: float) -> None:
        """Add the `elapsed` seconds since the last snapshot to each open app."""
        if elapsed > LONGEST_GAP:
            self.finish()
            elapsed = 0

        ignored = self.database.ignored_keys()
        open_apps = {app.key: app for app in snapshot.open_apps if app.key not in ignored}
        front_app = snapshot.front_app
        if front_app and front_app.key in ignored:
            front_app = None
        if front_app:
            open_apps[front_app.key] = front_app
        self.front_app = front_app

        # End sessions for apps that were closed, or that began yesterday.
        ended = [
            key
            for key, session in self.sessions.items()
            if key not in open_apps or session.started_at.date() != now.date()
        ]
        if ended:
            self.database.save([self.sessions[key] for key in ended])
            for key in ended:
                del self.sessions[key]

        # A new session began just after the last look, but never on the day before.
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        began = max(now - timedelta(seconds=elapsed), midnight)
        for key, app in open_apps.items():
            session = self.sessions.setdefault(key, Session(app, began, now))
            session.ended_at = now
            session.open_seconds += elapsed
            if front_app and key == front_app.key:
                session.front_seconds += elapsed

    def save(self) -> None:
        self.database.save(list(self.sessions.values()))

    def finish(self) -> None:
        """Save everything and end all sessions."""
        self.front_app = None
        self.save()
        self.sessions.clear()


def run(
    tracker: Tracker,
    take_snapshot: Callable[[], Snapshot],
    stop: threading.Event,
    paused: threading.Event,
) -> None:
    """Track until `stop` is set, except while `paused` is set."""
    last_check = last_save = time.monotonic()
    try:
        while not stop.wait(CHECK_EVERY):
            if paused.is_set():
                tracker.finish()
                last_check = time.monotonic()
                continue
            try:
                snapshot = take_snapshot()
            except Exception:
                # One bad look at the screen shouldn't end a day of tracking.
                log.exception("Could not check which apps are open")
                continue
            clock = time.monotonic()
            tracker.record(snapshot, datetime.now(), clock - last_check)
            last_check = clock
            if clock - last_save >= SAVE_EVERY:
                tracker.save()
                last_save = clock
    finally:
        tracker.finish()
