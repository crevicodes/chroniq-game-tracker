"""Asks Windows which apps are open, which is in front, and if you're there."""

import ctypes
import os
import time
from ctypes import wintypes
from functools import lru_cache

import psutil
import pywintypes
import win32api
import win32con
import win32event
import win32gui
import win32process
import winerror

from chroniq.games import GameLibrary
from chroniq.models import App, Snapshot, app_key

AWAY_AFTER = 5 * 60  # default seconds without keyboard, mouse or controller input

# Parts of Windows itself: the desktop, taskbar, Start menu, overlays and so on.
IGNORED_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
IGNORED_PROGRAMS = {
    "dwm.exe",
    "edgegameassist.exe",
    "lockapp.exe",
    "logonui.exe",
    "searchapp.exe",
    "searchhost.exe",
    "shellexperiencehost.exe",
    "startmenuexperiencehost.exe",
    "textinputhost.exe",
}

# Programs whose own name for themselves is confusing.
FRIENDLY_NAMES = {
    "steamwebhelper.exe": "Steam",
    "windowsterminal.exe": "Windows Terminal",
}

# Microsoft Store apps are drawn inside a frame that belongs to this program.
STORE_FRAME = "applicationframehost.exe"
DWMWA_CLOAKED = 14


def take_snapshot(input_watcher: "InputWatcher", library: GameLibrary) -> Snapshot:
    open_apps = set()
    for window in _all_windows():
        if _is_app_window(window):
            app = _app_for_window(window, library)
            if app:
                open_apps.add(app)

    front_app = None
    window = win32gui.GetForegroundWindow()
    if window and not input_watcher.is_away():
        front_app = _app_for_window(window, library)
    return Snapshot(frozenset(open_apps), front_app)


def already_running() -> bool:
    """True if another Chroniq is tracking, which would count time twice."""
    # Windows frees the mutex when this program ends, so keep it until then.
    global _mutex
    _mutex = win32event.CreateMutex(None, False, "ChroniqTracker")
    return win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS


def _all_windows() -> list[int]:
    windows: list[int] = []
    win32gui.EnumWindows(lambda window, _: windows.append(window) or True, None)
    return windows


def _is_app_window(window: int) -> bool:
    """True for windows you'd expect to see on the taskbar, even if minimised."""
    try:
        if not win32gui.IsWindowVisible(window) or not win32gui.GetWindowText(window):
            return False
        if win32gui.GetWindow(window, win32con.GW_OWNER):
            return False  # a dialog that belongs to another window
        style = win32gui.GetWindowLong(window, win32con.GWL_EXSTYLE)
        return not style & win32con.WS_EX_TOOLWINDOW
    except pywintypes.error:
        return False  # the window closed while we were looking at it


def _app_for_window(window: int, library: GameLibrary) -> App | None:
    try:
        if win32gui.GetClassName(window) in IGNORED_CLASSES:
            return None
        _, pid = win32process.GetWindowThreadProcessId(window)
        if pid == os.getpid():
            return None  # Chroniq's own window
        path = _program_path(pid)
        if os.path.basename(path).lower() == STORE_FRAME:
            path = _store_app_path(window, pid)
    except (pywintypes.error, psutil.Error):
        return None  # the window or program closed while we were looking at it
    if not path or os.path.basename(path).lower() in IGNORED_PROGRAMS:
        return None
    game = library.find(path)
    if game:
        folder, name = game
        return App(app_key(folder), name, path, is_game=True)
    return App(app_key(path), _display_name(path), path)


def _program_path(pid: int) -> str:
    process = psutil.Process(pid)
    try:
        return process.exe() or process.name()
    except psutil.AccessDenied:
        return process.name()  # some protected games only reveal their name


# Minimised Store apps leave their frame, so remember what each frame held.
_store_frames: dict[int, str] = {}


def _store_app_path(frame: int, frame_pid: int) -> str | None:
    if _is_cloaked(frame):
        return None  # a hidden leftover, not an app you have open
    found: list[int] = []

    def check(child: int, _) -> bool:
        _, pid = win32process.GetWindowThreadProcessId(child)
        if pid != frame_pid:
            found.append(pid)
        return True

    try:
        win32gui.EnumChildWindows(frame, check, None)
    except pywintypes.error:
        pass  # raised when the frame has no child windows
    if found:
        _store_frames[frame] = _program_path(found[0])
    return _store_frames.get(frame)


def _is_cloaked(window: int) -> bool:
    cloaked = wintypes.DWORD()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(
        wintypes.HWND(window), DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
    )
    return bool(cloaked.value)


@lru_cache(maxsize=None)
def _display_name(path: str) -> str:
    """The name the developer gave the program, or its file name."""
    program = os.path.basename(path)
    if program.lower() in FRIENDLY_NAMES:
        return FRIENDLY_NAMES[program.lower()]
    file_name = os.path.splitext(program)[0]
    try:
        language, codepage = win32api.GetFileVersionInfo(path, r"\VarFileInfo\Translation")[0]
        name = win32api.GetFileVersionInfo(
            path, rf"\StringFileInfo\{language:04x}{codepage:04x}\FileDescription"
        )
    except (pywintypes.error, IndexError, TypeError):
        return file_name
    return (name or "").strip() or file_name


class _Gamepad(ctypes.Structure):
    _fields_ = [
        ("buttons", wintypes.WORD),
        ("left_trigger", ctypes.c_ubyte),
        ("right_trigger", ctypes.c_ubyte),
        ("left_x", ctypes.c_short),
        ("left_y", ctypes.c_short),
        ("right_x", ctypes.c_short),
        ("right_y", ctypes.c_short),
    ]


class _GamepadState(ctypes.Structure):
    _fields_ = [("packet", wintypes.DWORD), ("gamepad", _Gamepad)]


STICK_DRIFT = 8000  # out of 32767; resting sticks are never perfectly still


class InputWatcher:
    """Knows when you last touched the keyboard, mouse or an Xbox controller.

    Windows' own "last input" time ignores controllers, so we check those too.
    """

    def __init__(self) -> None:
        self.away_after: float = AWAY_AFTER
        self.last_controller_use = float("-inf")
        try:
            self.xinput = ctypes.windll.LoadLibrary("xinput1_4.dll")
        except OSError:
            self.xinput = None

    def is_away(self) -> bool:
        if self._controller_in_use():
            self.last_controller_use = time.monotonic()
        # Both numbers are 32-bit and wrap around after 49 days.
        idle_ms = (win32api.GetTickCount() - win32api.GetLastInputInfo()) & 0xFFFFFFFF
        controller_idle = time.monotonic() - self.last_controller_use
        return min(idle_ms / 1000, controller_idle) > self.away_after

    def _controller_in_use(self) -> bool:
        if not self.xinput:
            return False
        for slot in range(4):
            state = _GamepadState()
            if self.xinput.XInputGetState(slot, ctypes.byref(state)) != 0:
                continue  # nothing connected here
            pad = state.gamepad
            sticks = (pad.left_x, pad.left_y, pad.right_x, pad.right_y)
            if pad.buttons or pad.left_trigger > 30 or pad.right_trigger > 30:
                return True
            if any(abs(stick) > STICK_DRIFT for stick in sticks):
                return True
        return False
