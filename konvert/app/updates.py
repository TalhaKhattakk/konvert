"""Asks GitHub whether there's a newer version, but only if the user wants that."""

from __future__ import annotations

import json
from pathlib import PurePosixPath
from urllib.parse import urlparse

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from konvert import __version__

PROJECT = "https://github.com/TalhaKhattakk/konvert"
LATEST = "https://api.github.com/repos/TalhaKhattakk/konvert/releases/latest"
_DAY = 24 * 60 * 60 * 1000


def _numbers(version: str) -> tuple[int, ...] | None:
    try:
        numbers = [int(part) for part in version.removeprefix("v").split(".")]
    except ValueError:
        return None
    while len(numbers) > 1 and numbers[-1] == 0:
        numbers.pop()
    return tuple(numbers)


def is_newer(version: str, than: str = __version__) -> bool:
    new, old = _numbers(version), _numbers(than)
    return new is not None and old is not None and new > old


def read_release(data: bytes) -> tuple[str, str] | None:
    """The version and page of a release, or None if the answer makes no sense."""
    try:
        release = json.loads(data)
        version, page = release["tag_name"].removeprefix("v"), release["html_url"]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    # Only ever send people to this project's own release pages.
    address, project = urlparse(page), urlparse(PROJECT)
    ours = (address.scheme, address.netloc) == (project.scheme, project.netloc) and PurePosixPath(
        address.path
    ).is_relative_to(PurePosixPath(project.path) / "releases")
    return (version, page) if ours and _numbers(version) else None


class Updates(QObject):
    found = Signal(str, str)  # version, page
    finished = Signal(str)  # What to tell someone who asked: a sentence.

    def __init__(self, parent=None):
        super().__init__(parent)
        self._network = QNetworkAccessManager(self)
        self._reply: QNetworkReply | None = None
        self._daily = QTimer(self, interval=_DAY)
        self._daily.timeout.connect(self.check)

    def set_automatic(self, on: bool) -> None:
        if on and not self._daily.isActive():
            self._daily.start()
            self.check()
        elif not on:
            self._daily.stop()

    def check(self) -> None:
        if self._reply is not None:
            return
        request = QNetworkRequest(QUrl(LATEST))
        request.setTransferTimeout(15_000)
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "Konvert")  # GitHub requires a name.
        self._reply = self._network.get(request)
        self._reply.finished.connect(self._answered)

    def _answered(self) -> None:
        reply, self._reply = self._reply, None
        worked = reply.error() == QNetworkReply.NetworkError.NoError
        release = read_release(bytes(reply.readAll())) if worked else None
        reply.deleteLater()
        if release is None:
            self.finished.emit("Couldn't check. Are you online?")
        elif is_newer(release[0]):
            self.found.emit(*release)
            self.finished.emit(f"Version {release[0]} is available.")
        else:
            self.finished.emit("You have the latest version.")
