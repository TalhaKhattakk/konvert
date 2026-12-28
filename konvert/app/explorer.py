"""Asks File Explorer which files are selected right now."""

from __future__ import annotations

from pathlib import Path

import pythoncom
import pywintypes
import win32com.client
import win32gui
from win32com.shell import shell

_DESKTOP = 8  # SWC_DESKTOP


def selected_files() -> list[Path]:
    """Files selected in the front Explorer window or on the desktop."""
    front = win32gui.GetForegroundWindow()
    if not front:
        return []
    try:
        windows = win32com.client.Dispatch("Shell.Application").Windows()
        if win32gui.GetClassName(front) in ("Progman", "WorkerW"):
            return _selection(windows.Item(win32com.client.VARIANT(pythoncom.VT_UI4, _DESKTOP)))
        tabs = [w for w in windows if w is not None and w.HWND == front]
        if len(tabs) > 1:
            tabs = [w for w in tabs if _is_front_tab(w, front)] or tabs[:1]
        return _selection(tabs[0]) if tabs else []
    except (pywintypes.com_error, pywintypes.error, AttributeError):
        return []


def _selection(window) -> list[Path]:
    paths = [Path(item.Path) for item in window.Document.SelectedItems()]
    return [path for path in paths if path.is_file()]


def _is_front_tab(window, front: int) -> bool:
    """Every tab of a Windows 11 Explorer window reports the same handle, so
    compare its own view with the tab that is on top."""
    top = win32gui.FindWindowEx(front, 0, "ShellTabWindowClass", None)
    services = window._oleobj_.QueryInterface(pythoncom.IID_IServiceProvider)
    browser = services.QueryService(shell.SID_STopLevelBrowser, shell.IID_IShellBrowser)
    return browser.GetWindow() == top
