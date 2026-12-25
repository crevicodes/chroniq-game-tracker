"""Opens the window, or runs a command: `python -m chroniq run`, `report` or `mark`."""

import argparse
import logging
import sys
import threading
from datetime import date, timedelta

from chroniq.database import Database, Total, default_path


def main() -> int:
    parser = argparse.ArgumentParser(prog="chroniq")
    parser.add_argument("--hidden", action="store_true", help="start in the tray, with no window")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("run", help="track without a window until stopped with Ctrl+C")
    report = commands.add_parser("report", help="show time per app")
    report.add_argument("period", nargs="?", choices=["today", "week", "all"], default="today")
    report.add_argument(
        "--front", action="store_true", help="count only time in front, not all time open"
    )
    only = report.add_mutually_exclusive_group()
    only.add_argument("--games", action="store_true", help="show only games")
    only.add_argument("--apps", action="store_true", help="show only apps that aren't games")
    mark = commands.add_parser("mark", help="correct what counts as a game")
    mark.add_argument("name", help='the name in the report, such as "Minecraft"')
    mark.add_argument(
        "kind",
        choices=["game", "app", "off", "auto"],
        help="off stops recording it, auto lets Chroniq decide again",
    )
    args = parser.parse_args()

    if args.command is None:
        from chroniq.ui.app import open_app

        return open_app(hidden=args.hidden)
    if args.command == "run":
        return track()
    database = Database(default_path())
    try:
        if args.command == "mark":
            return mark_app(database, args.name, args.kind)
        totals = database.totals(period_start(args.period, date.today()))
        if args.games or args.apps:
            totals = [total for total in totals if total.is_game == args.games]
        print(format_report(totals, args.front))
    finally:
        database.close()
    return 0


def mark_app(database: Database, name: str, kind: str) -> int:
    matches = database.find_apps(name)
    if not matches:
        print(f'No app called "{name}" has been tracked yet.')
        return 1
    if len({found.lower() for _, found in matches}) > 1:
        print(f'"{name}" could be any of these. Use the full name:')
        print("\n".join(f"  {found}" for _, found in matches))
        return 1
    # Two programs can share a name and look identical in the report, so mark both.
    for app_id, _ in matches:
        database.customise(app_id, marked_as=None if kind == "auto" else kind)
    outcome = {
        "game": "now counts as a game, including its past time.",
        "app": "now counts as an app, including its past time.",
        "off": "is no longer recorded. Its past time is kept.",
        "auto": "is back to Chroniq's own guess.",
    }
    print(f"{matches[0][1]} {outcome[kind]}")
    return 0


def track() -> int:
    if sys.platform != "win32":
        print("Chroniq can only track apps on Windows.")
        return 1
    from chroniq import windows
    from chroniq.games import GameLibrary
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
    library = GameLibrary()
    print("Chroniq is tracking. Press Ctrl+C to stop.")
    try:
        run(
            Tracker(database),
            lambda: windows.take_snapshot(watcher, library),
            stop=threading.Event(),
            paused=threading.Event(),
        )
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
