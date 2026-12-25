"""Runs the tracker in the background while the window is open or in the tray."""

import logging
import threading
from pathlib import Path

from chroniq import tracker, windows
from chroniq.database import Database
from chroniq.games import GameLibrary
from chroniq.models import App

log = logging.getLogger(__name__)


class Recorder(threading.Thread):
    def __init__(self, database_path: Path):
        super().__init__(name="recorder", daemon=True)
        self.database_path = database_path
        self.watcher = windows.InputWatcher()
        self.paused = threading.Event()
        self.failed = False
        self._stopping = threading.Event()
        self._tracker: tracker.Tracker | None = None

    @property
    def front_app(self) -> App | None:
        return self._tracker.front_app if self._tracker else None

    def run(self) -> None:
        # A SQLite connection must be used in the thread that opened it.
        database = Database(self.database_path)
        library = GameLibrary()
        self._tracker = tracker.Tracker(database)
        try:
            tracker.run(
                self._tracker,
                lambda: windows.take_snapshot(self.watcher, library),
                stop=self._stopping,
                paused=self.paused,
            )
        except Exception:
            log.exception("Recording stopped")
            self.failed = True
        finally:
            database.close()

    def finish(self) -> None:
        """Save what's been recorded and stop."""
        self._stopping.set()
        self.join(timeout=10)
