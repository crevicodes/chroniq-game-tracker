"""Checks against real Windows windows. Skipped on other systems."""

import subprocess
import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("needs Windows", allow_module_level=True)

import win32con
import win32gui

from chroniq import windows
from chroniq.games import GameLibrary

NO_GAMES = GameLibrary(launchers=())
WINDOW_SCRIPT = (
    "import tkinter; root = tkinter.Tk(); root.title('Chroniq test window'); root.mainloop()"
)


@pytest.fixture
def test_window():
    program = subprocess.Popen([sys.executable, "-c", WINDOW_SCRIPT])
    try:
        for _ in range(100):
            window = win32gui.FindWindow(None, "Chroniq test window")
            if window and win32gui.IsWindowVisible(window):
                break
            time.sleep(0.1)
        else:
            pytest.fail("the test window did not open")
        yield window
    finally:
        program.kill()
        program.wait()


def python_is_open():
    snapshot = windows.take_snapshot(windows.InputWatcher(), NO_GAMES)
    return any(app.path.lower().endswith("python.exe") for app in snapshot.open_apps)


def test_sees_an_open_window_and_a_minimised_one(test_window):
    assert python_is_open()
    win32gui.ShowWindow(test_window, win32con.SW_MINIMIZE)
    time.sleep(0.5)
    assert python_is_open()


def test_does_not_see_a_hidden_window(test_window):
    win32gui.ShowWindow(test_window, win32con.SW_HIDE)
    time.sleep(0.5)
    assert not python_is_open()


def test_sees_the_app_in_front(test_window, monkeypatch):
    monkeypatch.setattr(win32gui, "GetForegroundWindow", lambda: test_window)
    watcher = windows.InputWatcher()
    monkeypatch.setattr(watcher, "is_away", lambda: False)
    front_app = windows.take_snapshot(watcher, NO_GAMES).front_app
    assert front_app.path.lower().endswith("python.exe")
    assert not front_app.is_game
    monkeypatch.setattr(watcher, "is_away", lambda: True)
    assert windows.take_snapshot(watcher, NO_GAMES).front_app is None


def test_away_check_reads_real_input_state():
    assert windows.InputWatcher().is_away() in (True, False)


def test_uses_the_developers_name_for_a_program():
    assert windows._display_name(r"C:\Windows\explorer.exe") == "Windows Explorer"


def test_only_one_tracker_can_run():
    assert not windows.already_running()
    code = "from chroniq import windows; print(windows.already_running())"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.stdout.strip() == "True"
    windows._mutex.Close()  # or later tests couldn't start a tracker


def test_a_window_from_a_game_folder_is_a_game(test_window):
    before = windows.take_snapshot(windows.InputWatcher(), NO_GAMES)
    python = next(app for app in before.open_apps if app.path.lower().endswith("python.exe"))
    folder = python.path.rpartition("\\")[0]

    def fake_launcher():
        yield folder, "Snake"

    library = GameLibrary(launchers=(fake_launcher,))
    snapshot = windows.take_snapshot(windows.InputWatcher(), library)
    assert [app.name for app in snapshot.open_apps if app.is_game] == ["Snake"]


def test_reading_the_real_launchers_does_not_fail(caplog):
    GameLibrary().scan()
    assert not caplog.records


def test_reads_the_registry():
    from chroniq import games

    key = r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    assert games._read_value(key, "ProductName").startswith("Windows")
    assert games._subkeys(key)
    assert games._read_value(key, "No such value") is None
    assert games._subkeys(r"HKLM\SOFTWARE\No such key") == []


def test_the_recorder_saves_real_time(test_window, tmp_path, monkeypatch):
    from chroniq import tracker
    from chroniq.database import Database
    from chroniq.recorder import Recorder

    monkeypatch.setattr(tracker, "CHECK_EVERY", 0.2)
    recorder = Recorder(tmp_path / "test.db")
    recorder.start()
    time.sleep(3)
    recorder.finish()
    assert not recorder.is_alive() and not recorder.failed
    database = Database(tmp_path / "test.db")
    longest = max(total.open_seconds for total in database.totals())
    assert 1 < longest < 4
    database.close()


def test_start_with_windows_can_be_switched(monkeypatch):
    from chroniq import startup

    monkeypatch.setattr(startup, "VALUE", "ChroniqTest")
    startup.turn_off()
    assert not startup.is_on()
    startup.turn_on()
    assert startup.is_on()
    startup.turn_off()
    startup.turn_off()
    assert not startup.is_on()


def test_the_program_opens_and_a_second_copy_defers_to_it(tmp_path):
    import os

    environment = os.environ | {"LOCALAPPDATA": str(tmp_path), "QT_QPA_PLATFORM": "windows"}
    command = [sys.executable, "-m", "chroniq"]
    first = subprocess.Popen(command, env=environment)
    try:
        for _ in range(200):
            if win32gui.FindWindow(None, "ChronIQ"):
                break
            assert first.poll() is None, "it closed by itself"
            time.sleep(0.1)
        else:
            pytest.fail("the window did not open")
        time.sleep(4)
        assert subprocess.run(command, env=environment, timeout=30).returncode == 0
        assert first.poll() is None
        assert (tmp_path / "Chroniq" / "chroniq.db").exists()
        log = tmp_path / "Chroniq" / "chroniq.log"
        assert not log.exists() or log.read_text() == ""
    finally:
        first.kill()
        first.wait()


def test_the_installed_app_starts_itself_with_windows(monkeypatch):
    from chroniq import startup

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Apps\ChronIQ.exe")
    assert startup.command() == r'"C:\Apps\ChronIQ.exe" --hidden'
