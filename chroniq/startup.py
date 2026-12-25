"""Starts Chroniq when you sign in, using the Windows registry's Run list."""

import sys
import winreg
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "Chroniq"


def command() -> str:
    if getattr(sys, "frozen", False):  # the installed app, which has no separate Python
        return f'"{sys.executable}" --hidden'
    # pythonw is Python without a black console window.
    python = Path(sys.executable).with_name("pythonw.exe")
    return f'"{python}" -m chroniq --hidden'


def is_on() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, VALUE)
            return True
    except FileNotFoundError:
        return False


def turn_on() -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        winreg.SetValueEx(key, VALUE, 0, winreg.REG_SZ, command())


def turn_off() -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, VALUE)
    except FileNotFoundError:
        pass  # it was already off
