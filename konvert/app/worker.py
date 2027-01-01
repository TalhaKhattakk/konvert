"""Runs conversions away from the interface, one after another."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from konvert import engine
from konvert.converters import office

# Two workers can exist at once, but they would share the PDF library and PowerPoint.
_one_at_a_time = threading.Lock()


class Worker(QThread):
    started_file = Signal(int)
    converted = Signal(int, object)  # index, Path
    skipped = Signal(int)  # Already in the right format.
    failed = Signal(int, str)

    def __init__(self, jobs: list[tuple[Path, str]], combine: bool, folder: Path | None, quality: str, parent=None):
        """`jobs` pairs each file with the format it should become."""
        super().__init__(parent)
        self.jobs, self.combine = jobs, combine
        self.folder, self.quality = folder, quality
        self._cancelling = threading.Event()

    @property
    def cancelled(self) -> bool:
        return self._cancelling.is_set()

    def cancel(self) -> None:
        """Stop as soon as possible. Finished files are kept."""
        self._cancelling.set()

    def run(self) -> None:
        engine.quality.set(engine.QUALITIES[self.quality])
        engine.cancelling.set(self._cancelling)
        while not _one_at_a_time.acquire(timeout=0.1):
            if self.cancelled:
                return
        try:
            self._convert_all()
        finally:
            _one_at_a_time.release()

    def _convert_all(self) -> None:
        if self.combine:
            self._attempt(0, lambda: engine.combine([path for path, _ in self.jobs], self.folder))
            return
        with office.keep_open():
            for index, (path, target) in enumerate(self.jobs):
                if self.cancelled:
                    return
                if engine.format_of(path) == target:
                    self.skipped.emit(index)
                else:
                    self._attempt(index, lambda: engine.convert(path, target, self.folder))

    def _attempt(self, index: int, job) -> None:
        self.started_file.emit(index)
        try:
            self.converted.emit(index, job())
        except engine.Cancelled:
            pass
        except engine.ConversionError as error:
            self.failed.emit(index, str(error))
        except Exception as error:  # Never leave the window waiting for ever.
            self.failed.emit(index, f"Something went wrong: {error}")
