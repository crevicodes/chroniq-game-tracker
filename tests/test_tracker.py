from datetime import date, datetime, timedelta

import pytest

from chroniq.__main__ import format_report, format_time, period_start
from chroniq.database import Database, Total
from chroniq.models import App, Snapshot, app_key
from chroniq.tracker import Tracker

GAME = App("game", "Game", r"C:\game.exe")
CHAT = App("chat", "Chat", r"C:\chat.exe")
NOON = datetime(2026, 12, 25, 12, 0)


@pytest.fixture
def database(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


def play(tracker, start, ticks, open_apps, front, seconds=2):
    for tick in range(ticks):
        now = start + timedelta(seconds=tick * seconds)
        tracker.record(Snapshot(frozenset(open_apps), front), now, seconds)


def totals(database, since=None):
    return {t.name: (t.open_seconds, t.front_seconds) for t in database.totals(since)}


def test_records_open_and_front_time_separately(database):
    tracker = Tracker(database)
    play(tracker, NOON, 10, {GAME, CHAT}, GAME)
    play(tracker, NOON + timedelta(seconds=20), 5, {GAME, CHAT}, CHAT)
    tracker.finish()
    assert totals(database) == {"Game": (30, 20), "Chat": (30, 10)}


def test_being_away_stops_front_time_only(database):
    tracker = Tracker(database)
    play(tracker, NOON, 5, {GAME}, None)
    tracker.finish()
    assert totals(database) == {"Game": (10, 0)}


def test_front_app_counts_as_open_even_if_its_window_is_unusual(database):
    tracker = Tracker(database)
    play(tracker, NOON, 5, set(), GAME)
    tracker.finish()
    assert totals(database) == {"Game": (10, 10)}


def test_sleep_is_not_counted(database):
    tracker = Tracker(database)
    play(tracker, NOON, 5, {GAME}, GAME)
    tracker.record(Snapshot(frozenset({GAME}), GAME), NOON + timedelta(hours=8), 8 * 3600)
    tracker.finish()
    assert totals(database) == {"Game": (10, 10)}


def test_time_is_split_at_midnight(database):
    tracker = Tracker(database)
    midnight = datetime(2026, 12, 26)
    play(tracker, midnight - timedelta(seconds=10), 10, {GAME}, GAME)
    tracker.finish()
    assert totals(database) == {"Game": (20, 20)}
    assert totals(database, since=date(2026, 12, 26)) == {"Game": (10, 10)}


def test_repeated_saves_do_not_count_twice(database):
    tracker = Tracker(database)
    play(tracker, NOON, 5, {GAME}, GAME)
    tracker.save()
    tracker.save()
    play(tracker, NOON + timedelta(seconds=10), 5, {GAME}, GAME)
    tracker.finish()
    assert totals(database) == {"Game": (20, 20)}


def test_reopening_an_app_starts_a_new_session(database):
    tracker = Tracker(database)
    play(tracker, NOON, 5, {GAME}, GAME)
    play(tracker, NOON + timedelta(minutes=1), 5, set(), None)
    play(tracker, NOON + timedelta(minutes=2), 5, {GAME}, GAME)
    tracker.finish()
    count = database.connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    assert count == 2


@pytest.mark.parametrize(
    "old, new",
    [
        (r"C:\Discord\app-1.0.9164\Discord.exe", r"C:\Discord\app-1.0.9200\Discord.exe"),
        (
            r"C:\WindowsApps\Microsoft.Calc_11.1.0.0_x64__8wekyb3d8bbwe\Calc.exe",
            r"C:\WindowsApps\Microsoft.Calc_11.2.0.0_x64__8wekyb3d8bbwe\Calc.exe",
        ),
    ],
)
def test_updates_keep_the_same_app(old, new):
    assert app_key(old) == app_key(new)


def test_different_games_with_the_same_file_name_stay_apart():
    assert app_key(r"D:\Games\Half-Life 2\game.exe") != app_key(r"D:\Games\Portal 2\game.exe")


def test_report_sorts_and_switches_between_open_and_front():
    data = [Total("Chat", 7200, 60), Total("Game", 3660, 3600)]
    assert format_report(data, front_only=False).split("\n")[0].strip() == "2h 00m  Chat"
    assert format_report(data, front_only=True).split("\n")[0].strip() == "1h 00m  Game"
    assert format_report([], front_only=False) == "Nothing tracked yet."


def test_periods_and_times():
    today = date(2026, 12, 25)
    assert period_start("today", today) == today
    assert period_start("week", today) == date(2026, 12, 19)
    assert period_start("all", today) is None
    assert format_time(59) == "0m 59s"
