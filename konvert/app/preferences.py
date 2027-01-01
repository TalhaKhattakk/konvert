"""What the user has chosen, saved between runs."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Signal

DEFAULTS = {
    "appearance": "system",  # system, light or dark
    "background": True,  # Keep running by the clock when the window is closed.
    "hotkey_on": True,
    "hotkey": "Ctrl+Alt+K",
    "instant_on": True,
    "instant_hotkey": "Ctrl+Alt+Shift+K",
    "updates": "ask",  # ask, on or off. Nothing goes online until it's on.
    "told_about": "",  # The newest version already announced.
    "pdf_to_word": False,  # Konvert changed Word's setting, so it should change it back.
    "save_to_folder": False,  # False saves next to the original.
    "folder": "",
    "open_folder": False,  # Show the result in Explorer when done.
    "quality": "balanced",
    "combine": False,
    "explained_tray": False,
}


class Preferences(QObject):
    changed = Signal(str)

    def __init__(self, settings: QSettings | None = None):
        super().__init__()
        self._settings = settings or QSettings(
            QSettings.Format.IniFormat, QSettings.Scope.UserScope, "Konvert", "Konvert"
        )

    def __getitem__(self, name: str):
        default = DEFAULTS[name]
        return self._settings.value(name, default, type(default))

    def __setitem__(self, name: str, value) -> None:
        if self[name] != value:
            self._settings.setValue(name, value)
            self.changed.emit(name)

    @property
    def output_folder(self) -> Path | None:
        """Where results go, or None for next to the original."""
        return Path(self["folder"]) if self["save_to_folder"] and self["folder"] else None

    def last_target(self, source: str) -> str:
        return self._settings.value(f"last/{source}", "", str)

    def remember_target(self, source: str, target: str) -> None:
        self._settings.setValue(f"last/{source}", target)

    def reset(self) -> None:
        self._settings.clear()
        for name in DEFAULTS:
            self.changed.emit(name)
