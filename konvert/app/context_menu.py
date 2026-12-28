"""The "Convert with Konvert" entry in Explorer's right-click menu.

It lives under the current user's own settings, so it needs no administrator
rights and `remove()` takes out everything `install()` added.
"""

from __future__ import annotations

import sys
import winreg
from pathlib import Path

from konvert import engine

ROOT = r"Software\Classes\SystemFileAssociations"
ICON = Path(__file__).parent.parent / "assets" / "konvert.ico"


def launch_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    folder = Path(sys.executable).parent
    if (app := folder / "konvert-app.exe").exists():
        return f'"{app}"'
    return f'"{folder / "pythonw.exe"}" -m konvert.app.launch'


def install(root: str = ROOT) -> None:
    command = f'{launch_command()} "%1"'
    for extension in engine.supported_sources():
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{root}\.{extension}\shell\Konvert") as key:
            winreg.SetValueEx(key, "MUIVerb", 0, winreg.REG_SZ, "Convert with Konvert")
            winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, str(ICON))
            # Without this Windows hides the entry when more than 15 files are selected.
            winreg.SetValueEx(key, "MultiSelectModel", 0, winreg.REG_SZ, "Player")
            winreg.SetValue(key, "command", winreg.REG_SZ, command)
    _refresh()


def remove(root: str = ROOT) -> None:
    for extension in _extensions(root):
        entry = rf"{root}\{extension}\shell\Konvert"
        for key in (rf"{entry}\command", entry):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
            except FileNotFoundError:
                pass
    _refresh()


def installed(root: str = ROOT) -> bool:
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{root}\.png\shell\Konvert\command"))
        return True
    except OSError:
        return False


def _extensions(root: str) -> list[str]:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, root) as key:
            return [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except FileNotFoundError:
        return []


def _refresh() -> None:
    from win32com.shell import shell, shellcon

    shell.SHChangeNotify(shellcon.SHCNE_ASSOCCHANGED, shellcon.SHCNF_IDLIST, None, None)
