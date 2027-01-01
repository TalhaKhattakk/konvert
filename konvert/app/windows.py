"""Small pieces of Windows integration: title bar, taskbar, Explorer, hotkey."""

from __future__ import annotations

import ctypes
import subprocess
import winreg
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import QAbstractNativeEventFilter
from PySide6.QtGui import QColor

_DARK_MODE, _CAPTION_COLOR = 20, 35  # DwmSetWindowAttribute


def blend_title_bar(hwnd: int, color: QColor, dark: bool) -> None:
    """Paint the title bar the same colour as the window and hide its text and icon.

    The bar stays a real one, so the shadow, rounded corners and dragging all
    work as usual. Older versions of Windows simply ignore this.
    """
    handle = wintypes.HWND(hwnd)
    for attribute, value in (
        (_DARK_MODE, int(dark)),
        (_CAPTION_COLOR, color.red() | color.green() << 8 | color.blue() << 16),
    ):
        data = ctypes.c_int(value)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, attribute, ctypes.byref(data), ctypes.sizeof(data))
    no_text, no_icon = 0x1, 0x2
    options = (wintypes.DWORD * 2)(no_text | no_icon, no_text | no_icon)
    ctypes.windll.uxtheme.SetWindowThemeAttribute(handle, 1, ctypes.byref(options), ctypes.sizeof(options))


def set_taskbar_identity() -> None:
    """Show Konvert's own icon in the taskbar rather than Python's."""
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Konvert.Konvert")


def show_in_explorer(path: Path) -> None:
    subprocess.Popen(f'explorer.exe /select,"{path}"')


def open_folder(path: Path) -> None:
    subprocess.Popen(f'explorer.exe "{path}"')


_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def starts_at_sign_in(key: str = _RUN_KEY) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as run:
            winreg.QueryValueEx(run, "Konvert")
        return True
    except OSError:
        return False


def start_at_sign_in(on: bool, command: str, key: str = _RUN_KEY) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as run:
        if on:
            winreg.SetValueEx(run, "Konvert", 0, winreg.REG_SZ, f"{command} --background")
        elif starts_at_sign_in(key):
            winreg.DeleteValue(run, "Konvert")


_MODIFIERS = {"Ctrl": 0x2, "Alt": 0x1, "Shift": 0x4}
_NO_REPEAT = 0x4000
KEYS = (
    {chr(code): code for code in (*range(0x30, 0x3A), *range(0x41, 0x5B))}
    | {f"F{n}": 0x6F + n for n in range(1, 13)}
    | {"Space": 0x20, "PgUp": 0x21, "PgDn": 0x22, "End": 0x23, "Home": 0x24,
       "Left": 0x25, "Up": 0x26, "Right": 0x27, "Down": 0x28, "Insert": 0x2D}
)


def parse_shortcut(shortcut: str) -> tuple[int, int] | None:
    """Turn "Ctrl+Alt+K" into the numbers Windows wants.

    Two modifiers are required, so that nobody loses Ctrl+C in every app.
    """
    *modifiers, key = shortcut.split("+")
    if key not in KEYS or len(set(modifiers)) < 2 or not set(modifiers) <= set(_MODIFIERS):
        return None
    return sum(_MODIFIERS[m] for m in set(modifiers)), KEYS[key]


class Hotkey(QAbstractNativeEventFilter):
    """A shortcut that works everywhere in Windows."""

    _WM_HOTKEY = 0x0312

    def __init__(self, action: Callable[[], None], number: int = 0):
        """Each shortcut in the app needs its own `number`."""
        super().__init__()
        self._ID = 0x4B4F + number
        self._action = action
        self.active = False

    def set(self, shortcut: str) -> bool:
        """Switch to `shortcut`. False if it's invalid or another app has it."""
        self.release()
        if parsed := parse_shortcut(shortcut):
            modifiers, key = parsed
            self.active = bool(
                ctypes.windll.user32.RegisterHotKey(None, self._ID, modifiers | _NO_REPEAT, key)
            )
        return self.active

    def nativeEventFilter(self, event_type, message):
        if event_type == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == self._WM_HOTKEY and msg.wParam == self._ID:
                self._action()
                return True, 0
        return False, 0

    def release(self) -> None:
        if self.active:
            ctypes.windll.user32.UnregisterHotKey(None, self._ID)
            self.active = False
