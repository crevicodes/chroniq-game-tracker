"""The commands: `python -m chroniq run` and `python -m chroniq report`."""

import argparse
import logging
import sys
from datetime import date, timedelta

from chroniq.database import Database, Total, default_path


def main() -> int:
    parser = argparse.ArgumentParser(prog="chroniq")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run", help="track apps until stopped with Ctrl+C")
    report = commands.add_parser("report", help="show time per app")
    report.add_argument("period", nargs="?", choices=["today", "week", "all"], default="today")
    report.add_argument(
        "--front", action="store_true", help="count only time in front, not all time open"
    )
    args = parser.parse_args()

    if args.command == "run":
        return track()
    database = Database(default_path())
    try:
        print(format_report(database.totals(period_start(args.period, date.today())), args.front))
    finally:
        database.close()
    return 0


def track() -> int:
    if sys.platform != "win32":
        print("Chroniq can only track apps on Windows.")
        return 1
    from chroniq import windows
    from chroniq.tracker import Tracker, run

    if windows.already_running():
        print("Chroniq is already running.")
        return 1
    path = default_path()
    database = Database(path)
    # A log file, because there is no console when run with pythonw.
    logging.basicConfig(
        filename=path.with_name("chroniq.log"), format="%(asctime)s %(levelname)s %(message)s"
    )
    watcher = windows.InputWatcher()
    print("Chroniq is tracking. Press Ctrl+C to stop.")
    try:
        run(Tracker(database), lambda: windows.take_snapshot(watcher))
    except KeyboardInterrupt:
        print("Stopped. Your time has been saved.")
    finally:
        database.close()
    return 0


def period_start(period: str, today: date) -> date | None:
    """The first day to count. "week" means today and the six days before."""
    if period == "today":
        return today
    if period == "week":
        return today - timedelta(days=6)
    return None


def format_report(totals: list[Total], front_only: bool) -> str:
    times = [(t.front_seconds if front_only else t.open_seconds, t.name) for t in totals]
    times = sorted((time for time in times if time[0] >= 1), reverse=True)
    if not times:
        return "Nothing tracked yet."
    return "\n".join(f"{format_time(seconds):>10}  {name}" for seconds, name in times)


def format_time(seconds: float) -> str:
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes:02}m"
    return f"{minutes}m {seconds:02}s"


if __name__ == "__main__":
    sys.exit(main())
