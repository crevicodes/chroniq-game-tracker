"""Uses the real window the way you would, without a screen."""

from datetime import datetime, timedelta

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea

from chroniq import palettes
from chroniq.database import Database, Session
from chroniq.models import App
from chroniq.ui import theme
from chroniq.ui.apps import AppRow, Editor
from chroniq.ui.palette_screen import PaletteCard
from chroniq.ui.pictures import trim_icon
from chroniq.ui.state import State
from chroniq.ui.widgets import DropDown, PixelButton, short_time
from chroniq.ui.window import MainWindow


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


def test_palettes_recolour_the_logo_and_are_remembered(window, path):
    def logo_colours():
        image = window.logo.grab().toImage()
        return {
            image.pixelColor(x, y).name() for x in range(image.width()) for y in range(image.height())
        }

    window.menu_buttons[2].click()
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
