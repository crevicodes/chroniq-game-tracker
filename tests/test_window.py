"""Uses the real window the way you would, without a screen."""

from datetime import date, datetime, timedelta

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea

from chroniq import palettes
from chroniq.database import Database, Session
from chroniq.models import App
from chroniq.steam import LONG_ID, Steam
from chroniq.ui import theme
from chroniq.ui.achievements import AchievementList, GameRow
from chroniq.ui.apps import AppRow, Editor
from chroniq.ui.palette_screen import PaletteCard
from chroniq.ui.pictures import trim_icon
from chroniq.ui.state import State
from chroniq.ui.summary import day_range
from chroniq.ui.widgets import DropDown, PixelButton, short_time
from chroniq.ui.window import MainWindow
from test_steam import ME, UNLOCKED, achievement, add_game


@pytest.fixture(scope="module")
def qt():
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    theme.load_fonts()
    return app


@pytest.fixture
def path(tmp_path):
    path = tmp_path / "test.db"
    database = Database(path)
    start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    for name, minutes, is_game in [("Portal", 90, True), ("OpenJDK", 60, False), ("Overlay", 30, False)]:
        app = App(name.lower(), name, "", is_game)
        end = start + timedelta(minutes=minutes)
        database.save([Session(app, start, end, minutes * 60, minutes * 30)])
    database.close()
    return path


@pytest.fixture
def window(qt, path):
    window = MainWindow(State(path))
    window.show()
    yield window
    window.close()
    window.state.database.close()
    window.deleteLater()


def settle(times=5):
    for _ in range(times):
        QApplication.processEvents()


def click(parent, text):
    [button] = [b for b in parent.findChildren(PixelButton) if b.text() == text and b.isVisible()]
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    settle()


def saved(window, name):
    return next(app for app in window.state.database.apps() if app.original_name == name)


def test_summary_filters(window):
    assert window.summary.total.text() == "1h 30m"
    click(window.summary, "Apps")
    assert window.summary.total.text() == "1h 00m"  # the two apps overlap
    click(window.summary, "7 days")
    assert window.summary.total_note.text() == "of apps in the last 7 days"
    click(window.summary, "All time")
    settle()


@pytest.fixture
def past(window):
    """Portal was also open for 2 hours, 10 days ago."""
    day = date.today() - timedelta(days=10)
    start = datetime(day.year, day.month, day.day, 15)
    portal = App("portal", "Portal", "", True)
    window.state.database.save([Session(portal, start, start + timedelta(hours=2), 7200, 3600)])
    window.summary.refresh()
    return day


def test_picking_a_day_in_the_calendar(window, past):
    summary = window.summary
    assert not summary.forward.isEnabled() and not summary.today_button.isVisible()
    QTest.mouseClick(summary.day_button, Qt.MouseButton.LeftButton)
    settle()
    calendar = summary.calendar
    assert calendar.isVisible()
    if calendar.grid.month != past.replace(day=1):
        QTest.mouseClick(calendar.back, Qt.MouseButton.LeftButton)
    assert not calendar.back.isEnabled()  # nothing was recorded before that
    assert calendar.grid.times[past] == 7200
    if past.day > 1:  # days before the first one can't be picked
        too_early = calendar.grid.area(past - timedelta(days=1)).center()
        QTest.mouseClick(calendar.grid, Qt.MouseButton.LeftButton, pos=too_early)
        assert calendar.isVisible()
    QTest.mouseClick(
        calendar.grid, Qt.MouseButton.LeftButton, pos=calendar.grid.area(past).center()
    )
    settle()
    assert not calendar.isVisible()
    assert summary.total.text() == "2h 00m"
    assert summary.total_note.text() == f"of gaming on {past.day} {past:%B}"
    assert not summary.back.isEnabled()

    click(summary, "Go to today")
    assert summary.total.text() == "1h 30m"
    assert summary.day is None


def test_the_calendar_works_with_the_keyboard(window, past):
    summary = window.summary
    summary.day_button.click()
    grid = summary.calendar.grid
    for key in (Qt.Key.Key_Up, Qt.Key.Key_Left, Qt.Key.Key_Left, Qt.Key.Key_Left):
        QTest.keyClick(grid, key)
    assert grid.day == past and grid.month == past.replace(day=1)
    QTest.keyClick(grid, Qt.Key.Key_Left)
    assert grid.day == past
    QTest.keyClick(grid, Qt.Key.Key_Return)
    assert summary.day == past


def test_stepping_through_days_and_weeks(window, past):
    summary = window.summary
    summary.back.click()
    assert summary.total_note.text() == "of gaming yesterday"
    summary.forward.click()
    assert summary.day is None
    click(summary, "7 days")
    summary.back.click()
    assert summary.total.text() == "2h 00m"
    assert summary.week_grid.isVisible() and not summary.timeline.isVisible()
    summary.forward.click()
    assert summary.total_note.text() == "of gaming in the last 7 days"


def test_clicking_the_chart_and_all_time_lead_to_a_day(window, past):
    summary = window.summary
    chart = summary.chart
    QTest.mouseClick(chart, Qt.MouseButton.LeftButton, pos=chart.rect().center())
    assert summary.day == date.today() - timedelta(days=3)
    click(summary, "All time")
    summary._pick(past)
    assert summary.period == "day" and summary.periods.buttons["day"].isChecked()
    assert "Portal: 3:00 pm to 5:00 pm (2h 00m)" == summary.timeline.note_at(
        summary.timeline._x(datetime(past.year, past.month, past.day, 16)), 10
    )


def test_day_ranges():
    assert day_range(date(2026, 12, 10), date(2026, 12, 16)) == "10 to 16 December"
    assert day_range(date(2026, 11, 28), date(2026, 12, 4)) == "28 November to 4 December"


def test_customising_an_app(window):
    window.menu_buttons[1].click()
    settle()
    [row] = [
        r
        for r in window.apps.findChildren(AppRow)
        if r.accessibleName() == "Customise OpenJDK" and r.isVisible()
    ]
    row.click()
    settle()

    def editor():
        return next(e for e in window.apps.findChildren(Editor) if e.isVisible())

    editor().name.setText("Minecraft")
    editor().name.editingFinished.emit()
    settle()
    click(editor(), "Game")
    click(editor(), "In front")
    app = saved(window, "OpenJDK")
    assert (app.name, app.kind, app.count_as) == ("Minecraft", "game", "front")
    window.menu_buttons[0].click()
    assert window.summary.top_rows.itemAtPosition(3, 1).widget().text() == "Minecraft"

    window.menu_buttons[1].click()
    settle()
    click(editor(), "Undo all changes")
    assert saved(window, "OpenJDK").name == "OpenJDK"


def test_the_list_can_stop_recording_an_app(window):
    window.menu_buttons[1].click()
    settle()
    [kind] = [
        d
        for d in window.apps.findChildren(DropDown)
        if d.accessibleName() == "What Overlay counts as" and d.isVisible()
    ]
    kind.setCurrentIndex(2)
    kind.activated.emit(2)
    settle()
    assert saved(window, "Overlay").kind == "off"


def test_choosing_an_image(window, tmp_path):
    image = QImage(40, 20, QImage.Format.Format_RGB32)
    image.fill(QColor("#123456"))
    image.save(str(tmp_path / "photo.png"))
    app = saved(window, "Portal")
    assert window.state.pictures.add(app, str(tmp_path / "test.db")) is None
    window.state.customise(app.id, picture=window.state.pictures.add(app, str(tmp_path / "photo.png")))
    copy = QImage(str(tmp_path / "pictures" / f"{app.id}.png"))
    assert (copy.width(), copy.height()) == (20, 20)


@pytest.fixture
def steam_window(qt, path, tmp_path):
    folder = tmp_path / "steam"
    (folder / "config").mkdir(parents=True)
    (folder / "config" / "loginusers.vdf").write_text(
        f'"users" {{ "{LONG_ID + ME}" {{ "PersonaName" "Gordon" "Timestamp" "1" }} }}'
    )
    three = [achievement("One", "Easy"), achievement("Two"), achievement("Three", "Shh", hidden=1)]
    add_game(folder, 400, three, data=0b1, times={"0": UNLOCKED}, name="Portal")
    add_game(folder, 500, three, data=0b111, name="Half-Life")
    window = MainWindow(State(path, steam=Steam(folder)))
    window.show()
    window.menu_buttons[2].click()
    settle()
    yield window
    window.close()
    window.state.database.close()
    window.deleteLater()


def shown(parent, kind):
    return [widget for widget in parent.findChildren(kind) if widget.isVisible()]


def test_linking_steam_and_browsing_achievements(steam_window):
    screen = steam_window.achievements
    assert not shown(screen, GameRow)
    click(screen, "Link account")
    assert steam_window.state.database.setting("steam_account", None) == ME
    assert screen.totals.text().startswith("4 achievements unlocked in 2 Steam games, 1 completed")
    portal, half_life = shown(screen, GameRow)
    assert portal.accessibleName() == "Portal, 1 of 3 achievements, In progress"
    assert portal.isChecked()
    assert screen.times == {400: 90 * 60}

    [achievements] = shown(screen, AchievementList)
    assert [a.name for a in achievements.achievements] == ["One", "Two", "Three"]
    assert achievements.note_at(5, 5) == "One: Easy"
    assert "Shh" not in achievements.accessibleName()
    click(screen, "Locked")
    assert [a.name for a in shown(screen, AchievementList)[0].achievements] == ["Two", "Three"]
    half_life.click()
    settle()
    assert not shown(screen, AchievementList)

    click(screen, "Completed")
    assert [row.game.name for row in shown(screen, GameRow)] == ["Half-Life"]
    screen.search.setText("portal")
    settle()
    assert not shown(screen, GameRow) and not shown(screen, AchievementList)


def test_unlinking_steam_in_settings(steam_window):
    click(steam_window.achievements, "Link account")
    steam_window.menu_buttons[4].click()
    settle()
    [account] = [
        d for d in shown(steam_window, DropDown) if d.accessibleName() == "Steam account"
    ]
    assert account.currentText() == "Gordon"
    account.setCurrentIndex(0)
    account.activated.emit(0)
    settle()
    assert steam_window.state.steam_account is None
    steam_window.menu_buttons[2].click()
    settle()
    assert not shown(steam_window.achievements, GameRow)


def test_achievements_fit_at_the_smallest_size(steam_window):
    click(steam_window.achievements, "Link account")
    steam_window.resize(steam_window.minimumSize())
    settle()
    for area in shown(steam_window.achievements, QScrollArea):
        assert area.widget().width() <= area.viewport().width()
        assert area.geometry().right() < steam_window.screens.width()


def test_palettes_recolour_the_logo_and_are_remembered(window, path):
    def logo_colours():
        image = window.logo.grab().toImage()
        return {
            image.pixelColor(x, y).name() for x in range(image.width()) for y in range(image.height())
        }

    window.menu_buttons[3].click()
    settle()
    assert palettes.DEFAULT.main in logo_colours()
    [sea] = [c for c in window.findChildren(PaletteCard) if c.text() == "Water Level"]
    sea.click()
    settle()
    assert {"#e2f4fa", "#4fc8e8", "#2a92c4"} <= logo_colours()

    click(window, "Make my own from this one")
    window.state.edit_palette(main="#00ff00", name="Slime")
    settle()
    assert "#00ff00" in logo_colours()
    again = State(path)
    assert theme.current().name == "Slime"
    again.delete_palette()
    assert theme.current() == palettes.DEFAULT
    again.database.close()


def test_the_menu_shrinks(window):
    click(window, "Shrink menu")
    assert window.small_logo.isVisible() and not window.logo.isVisible()
    click(window, ">>")
    assert window.logo.isVisible()


def test_nothing_recorded_yet(qt, tmp_path):
    window = MainWindow(State(tmp_path / "empty.db"))
    window.show()
    for button in window.menu_buttons:
        button.click()
        settle()
    assert window.summary.total.text() == "0m"
    window.close()
    window.state.database.close()


def test_small_icons_are_cut_out_of_their_empty_image(qt):
    icon = QPixmap(256, 256)
    icon.fill(Qt.GlobalColor.transparent)
    painter = QPainter(icon)
    painter.fillRect(2, 3, 45, 45, QColor("#ff0000"))
    painter.end()
    trimmed = trim_icon(icon)
    assert trimmed.width() == trimmed.height() == 45
    assert trimmed.toImage().pixelColor(0, 0).name() == "#ff0000"

    icon.fill(QColor("#00ff00"))
    assert trim_icon(icon).width() == 96


def test_short_times():
    times = [0, 42 * 60, 59.8 * 60, 114 * 60, 137 * 3600]
    assert [short_time(seconds) for seconds in times] == ["0m", "42m", "1.0h", "1.9h", "137h"]


def test_everything_fits_at_the_smallest_size(window):
    window.resize(window.minimumSize())
    for button in window.menu_buttons:
        button.click()
        settle()
        for area in window.screens.currentWidget().findChildren(QScrollArea):
            assert area.widget().width() <= area.viewport().width()
            assert area.geometry().right() < window.screens.width()
