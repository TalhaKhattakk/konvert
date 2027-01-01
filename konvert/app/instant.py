"""Converts a selection straight away, to whatever each kind of file became last time."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from konvert import engine
from konvert.app.preferences import Preferences
from konvert.app.worker import Worker

_SLOW = 1200  # Milliseconds before mentioning that it's still working.


def count(number: int, noun: str = "file") -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


class InstantConvert(QObject):
    message = Signal(str, str)  # title, details
    finished = Signal(list)  # The new files.

    def __init__(self, preferences: Preferences, parent=None):
        super().__init__(parent)
        self.preferences = preferences
        self.worker: Worker | None = None
        self._waiting: list[list[Path]] = []

    def plan(self, paths: Sequence[Path]) -> list[tuple[Path, str]] | None:
        """What each file becomes, or None if the user has to choose first."""
        jobs = []
        for path in paths:
            target = self.preferences.last_target(engine.format_of(path))
            if not target or target not in engine.targets_for(path):
                return None
            jobs.append((path, target))
        return jobs or None

    def convert(self, paths: Sequence[Path]) -> bool:
        """Start converting. False if the user has to choose a format first."""
        jobs = self.plan(paths)
        if jobs is None:
            return False
        if self.worker:
            self._waiting.append(list(paths))
            return True
        combine = self.preferences["combine"] and all(target == "pdf" for _, target in jobs) and engine.can_combine(
            paths, "pdf"
        )
        self._total, self._results, self._problems = len(jobs), [], []
        self.worker = Worker(jobs, combine, self.preferences.output_folder, self.preferences["quality"], self)
        self.worker.converted.connect(lambda _, result: self._results.append(result))
        self.worker.failed.connect(lambda _, problem: self._problems.append(problem))
        self.worker.finished.connect(self._done)
        worker = self.worker
        QTimer.singleShot(_SLOW, lambda: self._still_working(worker))
        self.worker.start()
        return True

    def _still_working(self, worker: Worker) -> None:
        if self.worker is worker:
            self.message.emit(f"Converting {count(self._total)}", "Konvert will tell you when it's done.")

    def _done(self) -> None:
        cancelled = self.worker.cancelled
        self.worker = None
        if not cancelled:
            self.message.emit(*self._summary())
            self.finished.emit(self._results)
        if self._waiting:
            self.convert(self._waiting.pop(0))

    def _summary(self) -> tuple[str, str]:
        made = len(self._results)
        if not made:
            return "Couldn't convert", self._problems[0] if self._problems else ""
        if self._problems:
            return f"{made} of {self._total} converted", self._problems[0]
        if made == 1:
            return "Converted", self._results[0].name
        return f"{count(made)} converted", f"{self._results[0].name} and {made - 1} more"
