"""Puts the window, tray icon, hotkey and Explorer together."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from PySide6.QtCore import QDir, QLockFile, QObject, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QIcon
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from konvert import engine
from konvert.app import context_menu, explorer, launch, theme, windows
from konvert.app.instant import InstantConvert
from konvert.app.preferences import Preferences
from konvert.app.settings_window import SettingsWindow
from konvert.app.updates import Updates, is_newer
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
        self.instant_hotkey = windows.Hotkey(self.convert_instantly, 1)
        for hotkey in (self.hotkey, self.instant_hotkey):
            app.installNativeEventFilter(hotkey)
        self._apply_hotkeys()

        self.instant = InstantConvert(self.preferences, self)
        self.instant.message.connect(self._notify)
        self.instant.finished.connect(self._instantly_converted)
        self._message_clicked = None

        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._connected)
        self.server.listen(launch.PIPE)
        self._build_tray()

    def _preference_changed(self, name: str) -> None:
        if name == "appearance":
            theme.set_appearance(self.preferences["appearance"])
        elif name in ("hotkey", "hotkey_on", "instant_hotkey", "instant_on"):
            self._apply_hotkeys()
        elif name == "updates":
            self.updates.set_automatic(self.preferences["updates"] == "on")

    def _apply_hotkeys(self) -> None:
        # Let go of both first, so that swapping them works.
        self.hotkey.release()
        self.instant_hotkey.release()
        if self.preferences["hotkey_on"]:
            self.hotkey.set(self.preferences["hotkey"])
        if self.preferences["instant_on"]:
            self.instant_hotkey.set(self.preferences["instant_hotkey"])
        self.window.set_shortcut(self.preferences["hotkey"] if self.hotkey.active else None)

    def show_settings(self, page: str = "general") -> None:
        if self.settings_window is None:
            self.settings_window = SettingsWindow(
                self.preferences, {"hotkey": self.hotkey, "instant_hotkey": self.instant_hotkey}, self.updates,
                self.app.windowIcon(),
            )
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
        self.tray.messageClicked.connect(lambda: self._message_clicked and self._message_clicked())
        self.tray.show()

        self.updates = Updates(self)
        self.updates.found.connect(self._new_version)
        self.updates.set_automatic(self.preferences["updates"] == "on")
        self.window.converted.connect(self._ask_about_updates)

    def _notify(self, title: str, details: str, clicked=None) -> None:
        self._message_clicked = clicked
        self.tray.showMessage(title, details, self.app.windowIcon())

    def _ask_about_updates(self) -> None:
        # Wait until Konvert has been useful once. Until the answer is yes, nothing goes online.
        if self.preferences["updates"] == "ask":
            self.window.make_offer("Tell you about new versions?", "Yes", self._answer_updates)

    def _answer_updates(self, yes: bool) -> None:
        self.preferences["updates"] = "on" if yes else "off"

    def _new_version(self, version: str, page: str) -> None:
        def open_page(yes: bool = True) -> None:
            if yes:
                QDesktopServices.openUrl(QUrl(page))

        self.window.make_offer(f"Konvert {version} is available", "Download", open_page)
        if is_newer(version, self.preferences["told_about"] or "0"):
            self.preferences["told_about"] = version
            self._notify("A new version of Konvert", f"Click to download version {version}.", open_page)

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

    def convert_instantly(self) -> None:
        paths = explorer.selected_files()
        if not paths:
            self._notify("No files selected", f"Select files in Explorer, then press {self.preferences['instant_hotkey']}.")
        elif not self.instant.convert(paths):
            # Nothing to repeat yet for this kind of file, so let the user choose once.
            self.window.receive(paths)
            self.window.present()

    def _instantly_converted(self, results: list[Path]) -> None:
        if not results:
            return
        self._message_clicked = lambda: windows.show_in_explorer(results[-1])
        if self.preferences["open_folder"]:
            windows.show_in_explorer(results[-1])

    def _window_closed(self) -> None:
        if not self.preferences["background"] or not QSystemTrayIcon.isSystemTrayAvailable():
            self.quit()
        elif not self.preferences["explained_tray"]:
            self.preferences["explained_tray"] = True
            self._notify(
                "Konvert is still running",
                "Click its icon by the clock to open it, or right-click the icon to quit.",
            )

    def quit(self) -> None:
        for worker in (self.window.worker, self.instant.worker):
            if worker:
                worker.cancel()
                worker.wait()
        self.hotkey.release()
        self.instant_hotkey.release()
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
