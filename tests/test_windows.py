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
    snapshot = windows.take_snapshot(windows.InputWatcher())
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
    assert windows.take_snapshot(watcher).front_app.path.lower().endswith("python.exe")
    monkeypatch.setattr(watcher, "is_away", lambda: True)
    assert windows.take_snapshot(watcher).front_app is None


def test_away_check_reads_real_input_state():
    assert windows.InputWatcher().is_away() in (True, False)


def test_uses_the_developers_name_for_a_program():
    assert windows._display_name(r"C:\Windows\explorer.exe") == "Windows Explorer"


def test_only_one_tracker_can_run():
    assert not windows.already_running()
    code = "from chroniq import windows; print(windows.already_running())"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.stdout.strip() == "True"
