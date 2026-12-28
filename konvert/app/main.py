"""Puts the window, tray icon, hotkey and Explorer together."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from PySide6.QtCore import QDir, QLockFile, QObject
from PySide6.QtGui import QAction, QIcon
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from konvert import engine
from konvert.app import context_menu, explorer, launch, theme, windows
from konvert.app.preferences import Preferences
from konvert.app.settings_window import SettingsWindow
from konvert.app.window import Window


class Konvert(QObject):
    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.preferences = Preferences()
        theme.set_appearance(self.preferences["appearance"])
        self.preferences.changed.connect(self._preference_changed)
        self.window = Window(self.preferences)
        self.window.closed.connect(self._window_closed)
        self.window.open_settings.connect(self.show_settings)
        self.settings_window: SettingsWindow | None = None

        self.hotkey = windows.Hotkey(self.convert_selection)
        app.installNativeEventFilter(self.hotkey)
        self._apply_hotkey()

        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._connected)
        self.server.listen(launch.PIPE)
        self._build_tray()

    def _preference_changed(self, name: str) -> None:
        if name == "appearance":
            theme.set_appearance(self.preferences["appearance"])
        elif name in ("hotkey", "hotkey_on"):
            self._apply_hotkey()

    def _apply_hotkey(self) -> None:
        shortcut = self.preferences["hotkey"]
        if self.preferences["hotkey_on"]:
            self.hotkey.set(shortcut)
        else:
            self.hotkey.release()
        self.window.set_shortcut(shortcut if self.hotkey.active else None)

    def show_settings(self, page: str = "general") -> None:
        if self.settings_window is None:
            self.settings_window = SettingsWindow(self.preferences, self.hotkey, self.app.windowIcon())
        self.settings_window.show_page(page)

    def _build_tray(self) -> None:
        self.menu = QMenu()
        self.menu.addAction("Open Konvert", self.window.present)
        self.menu.addAction("Settings", self.show_settings)
        self.menu.addAction("How It Works", lambda: self.show_settings("help"))
        self.menu.addSeparator()
        self.menu_toggle = QAction("Show in right-click menu", self.menu, checkable=True)
        self.menu_toggle.triggered.connect(self._toggle_context_menu)
        self.menu.addAction(self.menu_toggle)
        self.menu.aboutToShow.connect(lambda: self.menu_toggle.setChecked(context_menu.installed()))
        self.menu.addSeparator()
        self.menu.addAction("Quit Konvert", self.quit)
        self.tray = QSystemTrayIcon(self.app.windowIcon(), self)
        self.tray.setToolTip("Konvert")
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._tray_clicked)
        self.tray.show()

    def _tray_clicked(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.window.present()

    @staticmethod
    def _toggle_context_menu(on: bool) -> None:
        context_menu.install() if on else context_menu.remove()

    def _connected(self) -> None:
        while connection := self.server.nextPendingConnection():
            connection.readChannelFinished.connect(lambda c=connection: self._received(c))
            if connection.state() != connection.LocalSocketState.ConnectedState:
                self._received(connection)

    def _received(self, connection) -> None:
        if connection.property("handled"):
            return
        connection.setProperty("handled", True)
        data = bytes(connection.readAll())
        connection.deleteLater()
        try:
            message = json.loads(data)
            paths = [Path(path) for path in message]
        except (ValueError, TypeError):
            return
        if message == [launch.QUIT]:
            self.quit()
            return
        self.window.receive(paths)
        self.window.present()

    def convert_selection(self) -> None:
        paths = explorer.selected_files()  # Before the window opens and becomes the front one.
        self.window.receive(paths)
        self.window.present()

    def _window_closed(self) -> None:
        if not self.preferences["background"] or not QSystemTrayIcon.isSystemTrayAvailable():
            self.quit()
        elif not self.preferences["explained_tray"]:
            self.preferences["explained_tray"] = True
            self.tray.showMessage(
                "Konvert is still running",
                "Click its icon by the clock to open it, or right-click the icon to quit.",
                self.app.windowIcon(),
            )

    def quit(self) -> None:
        if self.window.worker:
            self.window.worker.requestInterruption()
            self.window.worker.wait()  # Finish the current file rather than cut it off.
        self.hotkey.release()
        self.server.close()
        self.tray.hide()
        self.app.quit()


def run(paths: list[str], background: bool = False) -> int:
    lock = QLockFile(QDir.temp().filePath(f"{launch.PIPE}.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        if background:
            return 0
        # Another copy is just starting, most likely for the next file in the same selection.
        for _ in range(50):
            time.sleep(0.1)
            if launch.send(paths):
                return 0
        return 1

    windows.set_taskbar_identity()
    app = QApplication([])
    app.setApplicationName("Konvert")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(context_menu.ICON)))

    konvert = Konvert(app)
    threading.Thread(target=engine.supported_sources, daemon=True).start()  # Load converters early.
    konvert.window.receive([Path(path) for path in paths])
    if not background:
        konvert.window.present()
    return app.exec()
