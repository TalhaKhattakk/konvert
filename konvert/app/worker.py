"""Runs conversions away from the interface, one after another."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThread, Signal

from konvert import engine


class Worker(QThread):
    started_file = Signal(int)
    converted = Signal(int, object)  # index, Path
    skipped = Signal(int)  # Already in the right format.
    failed = Signal(int, str)

    def __init__(self, paths: list[Path], target: str, combine: bool, folder: Path | None, quality: str, parent=None):
        super().__init__(parent)
        self.paths, self.target, self.combine = paths, target, combine
        self.folder, self.quality = folder, quality

    def run(self) -> None:
        engine.quality.set(engine.QUALITIES[self.quality])
        if self.combine:
            self._attempt(0, lambda: engine.combine(self.paths, self.folder))
            return
        for index, path in enumerate(self.paths):
            if self.isInterruptionRequested():
                return
            if engine.format_of(path) == self.target:
                self.skipped.emit(index)
                continue
            self._attempt(index, lambda path=path: engine.convert(path, self.target, self.folder))

    def _attempt(self, index: int, job) -> None:
        self.started_file.emit(index)
        try:
            self.converted.emit(index, job())
        except engine.ConversionError as error:
            self.failed.emit(index, str(error))
        except Exception as error:  # Never leave the window waiting for ever.
            self.failed.emit(index, f"Something went wrong: {error}")
