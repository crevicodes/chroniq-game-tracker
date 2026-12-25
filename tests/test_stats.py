from datetime import date, datetime

import pytest

from chroniq.database import Database, SavedApp, SavedSession, Session
from chroniq.models import App, Snapshot
from chroniq.palettes import BUILT_IN, contrast, mix
from chroniq.stats import format_time, summarise
from chroniq.tracker import Tracker

TODAY = date(2026, 12, 25)
HOUR = 3600


def app(id, kind="game", count_as=None):
    return SavedApp(id, f"App {id}", "", kind, None, None, count_as)


def session(app_id, start, end, front_share=1.0, day=25, month=12):
    """Hours as decimals, so 13.5 is half past one."""

    def at(hour):
        return datetime(2026, month, day, int(hour), int(hour % 1 * 60))

    length = (at(end) - at(start)).total_seconds()
    return SavedSession(app_id, at(start), at(end), length, length * front_share)


def summary(sessions, apps=(app(1), app(2)), period="today", count_as="open"):
    return summarise(list(apps), sessions, period, count_as, TODAY)


def test_overlapping_open_time_counts_once():
    result = summary([session(1, 13, 15), session(2, 14, 16)])
    assert result.total == 3 * HOUR
    assert [(top.id, amount) for top, amount in result.top] == [(1, 2 * HOUR), (2, 2 * HOUR)]


def test_front_time_adds_up():
    result = summary([session(1, 13, 15, 0.5), session(2, 13, 15, 0.25)], count_as="front")
    assert result.total == pytest.approx(1.5 * HOUR)


def test_one_app_counted_in_front_while_the_other_is_counted_open():
    apps = [app(1), app(2, count_as="front")]
    # App 2 is half in front from 2 to 4, but app 1 already covers 2 to 3.
    result = summary([session(1, 13, 15), session(2, 14, 16, 0.5)], apps)
    assert result.total == pytest.approx(2.5 * HOUR)
    assert dict((top.id, amount) for top, amount in result.top)[2] == pytest.approx(HOUR)


def test_front_time_around_several_open_stretches():
    apps = [app(1), app(2, count_as="front")]
    result = summary([session(1, 10, 11), session(1, 12, 13), session(2, 9, 14)], apps)
    assert result.total == pytest.approx(5 * HOUR)


def test_apps_that_are_not_shown_are_left_out():
    assert summary([session(1, 13, 14), session(9, 10, 20)]).total == HOUR


def test_time_of_day_and_days():
    result = summary([session(1, 14, 16), session(1, 9, 10, day=24)], period="week")
    assert result.hours[4] == HOUR and result.hours[5] == HOUR and result.hours[3] == HOUR
    assert [bar.label for bar in result.bars][-2:] == ["Thu", "Today"]
    assert [bar.seconds for bar in result.bars][-2:] == [HOUR, 2 * HOUR]
    assert result.yesterday == HOUR
    assert result.daily_average == pytest.approx(3 * HOUR / 7)


def test_all_time_uses_months_and_counts_from_the_first_day():
    result = summary([session(1, 10, 12, day=30, month=10), session(1, 10, 11)], period="all")
    assert [(bar.label, bar.seconds) for bar in result.bars] == [
        ("Oct", 2 * HOUR), ("Nov", 0), ("Dec", HOUR),
    ]
    assert result.since == date(2026, 10, 30)
    assert result.daily_average == pytest.approx(3 * HOUR / 57)


def test_a_session_past_midnight_is_one_session():
    before = SavedSession(1, datetime(2026, 12, 24, 23), datetime(2026, 12, 24, 23, 59, 59), HOUR, HOUR)
    after = SavedSession(1, datetime(2026, 12, 25), datetime(2026, 12, 25, 1), HOUR, HOUR)
    assert summary([before, after], period="week").longest[1] == 2 * HOUR


def test_nothing_recorded_yet():
    result = summary([], period="all")
    assert (result.total, result.top, result.longest, len(result.bars)) == (0, [], None, 1)


def test_the_tracker_and_the_summary_agree(tmp_path):
    database = Database(tmp_path / "test.db")
    tracker = Tracker(database)
    game = App("game", "Game", "", is_game=True)
    for second in range(2, 62, 2):
        tracker.record(Snapshot(frozenset({game}), game), datetime(2026, 12, 25, 12, 0, second % 60, 0).replace(minute=second // 60), 2)
    tracker.finish()
    result = summarise(database.apps(), database.sessions(), "today", "open", TODAY)
    assert result.total == result.top[0][1] == 60
    database.close()


def test_ignored_apps_are_not_recorded_but_keep_their_past(tmp_path):
    database = Database(tmp_path / "test.db")
    overlay = App("overlay", "Overlay", "")
    now = datetime(2026, 12, 25, 12)
    database.save([Session(overlay, now, now, 60, 0)])
    [saved] = database.apps()
    database.customise(saved.id, marked_as="off")
    tracker = Tracker(database)
    tracker.record(Snapshot(frozenset({overlay}), overlay), now, 2)
    tracker.finish()
    assert tracker.front_app is None
    assert database.totals() == []
    database.customise(saved.id, marked_as=None)
    assert database.totals()[0].open_seconds == 60
    database.close()


def test_customising_and_settings_are_saved(tmp_path):
    path = tmp_path / "test.db"
    database = Database(path)
    now = datetime(2026, 12, 25, 12)
    database.save([Session(App("java", "OpenJDK", ""), now, now, 60, 60)])
    [saved] = database.apps()
    database.customise(saved.id, custom_name="Minecraft", marked_as="game", count_as="front")
    database.save_setting("palette", "sea")
    with pytest.raises(ValueError):
        database.customise(saved.id, key="oops")
    database.close()
    database = Database(path)
    [saved] = database.apps()
    assert (saved.name, saved.original_name, saved.kind, saved.count_as) == (
        "Minecraft", "OpenJDK", "game", "front",
    )
    assert database.setting("palette", "gold") == "sea"
    assert database.setting("missing", 5) == 5
    database.close()


def test_every_palette_is_readable():
    for palette in BUILT_IN:
        assert palette.is_readable, palette.name
        assert contrast(palette.muted, palette.raised) >= 4.5, palette.name
        assert contrast(palette.on_main, palette.main) >= 4.5, palette.name
    assert mix("#ffffff", "#000000", 0.5) == "#808080"


def test_format_time():
    assert [format_time(s) for s in (0, 20, 90, 3660, 36000)] == ["0m", "<1m", "2m", "1h 01m", "10h 00m"]
