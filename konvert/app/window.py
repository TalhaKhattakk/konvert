"""The Konvert window: drop files, pick a format, convert."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QSizePolicy,
    QStackedWidget, QVBoxLayout, QWidget,
)

from konvert import engine
from konvert.app import theme, windows
from konvert.app.formats import IMAGES, describe
from konvert.app.instant import count
from konvert.app.preferences import Preferences
from konvert.app.widgets import (
    Card, DropZone, FileRow, FormatChip, IconButton, KeyCaps, LinkButton, PrimaryButton, SoftButton, Steps,
    Switch, ThumbnailJob,
)
from konvert.app.worker import Worker
from konvert.converters import office

CHIPS_PER_ROW = 4
VISIBLE_ROWS = 3.5  # The half row shows there is more to scroll to.
BATCH_SECONDS = 1.5  # Files sent from Explorer this close together belong to one selection.


def natural_order(path: Path) -> list:
    """Sort like Explorer: "Photo 2" before "Photo 10"."""
    return [(0, int(part), "") if part.isdigit() else (1, 0, part) for part in re.split(r"(\d+)", path.name.lower())]


class Window(QWidget):
    closed = Signal()
    converted = Signal()  # A conversion ended.
    open_settings = Signal(str)  # Which page to show.

    def __init__(self, preferences: Preferences):
        super().__init__(objectName="root")
        self.preferences = preferences
        self.rows: list[FileRow] = []
        self.results: list[Path] = []
        self.failures = 0
        self.state = "empty"  # empty, ready, busy or done
        self.worker: Worker | None = None
        self._jobs: list[ThumbnailJob] = []
        self._waiting: list[Path] = []
        self._last_arrival = 0.0
        self._shortcut: str | None = None
        self._offer_answer: Callable[[bool], None] | None = None

        self.setWindowTitle("Konvert")
        self.setFixedSize(440, 650)
        self.setWindowFlags(
            Qt.WindowType.Window | Qt.WindowType.WindowTitleHint | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setAcceptDrops(True)
        self._build()
        self._apply_theme()
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._apply_theme)
        QShortcut(QKeySequence.StandardKey.Open, self, self.choose_files)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self.close)
        QShortcut(QKeySequence("Ctrl+,"), self, lambda: self.open_settings.emit("general"))
        QShortcut(QKeySequence(Qt.Key.Key_F1), self, lambda: self.open_settings.emit("help"))
        preferences.changed.connect(self.refresh_preferences)
        self.refresh_preferences()
        self._show_state("empty")

    # --- Layout ---------------------------------------------------------

    def _build(self) -> None:
        self.title = QLabel()
        self.title.setFont(theme.font(26, QFont.Weight.Bold))
        self.help_button = IconButton("\uE897", "How Konvert works (F1)")
        self.help_button.clicked.connect(lambda: self.open_settings.emit("help"))
        self.settings_button = IconButton("\uE713", "Settings (Ctrl+,)")
        self.settings_button.clicked.connect(lambda: self.open_settings.emit("general"))
        header = QHBoxLayout()
        header.setContentsMargins(22, 0, 16, 0)
        header.setSpacing(2)
        header.addWidget(self.title, 1)
        header.addWidget(self.help_button)
        header.addWidget(self.settings_button)

        # Nothing added yet.
        self.drop_zone = DropZone()
        self.drop_zone.clicked.connect(self.choose_files)
        self.tip = Card()
        self.tip.setFixedHeight(56)
        self.tip_text = self._label("Or select files in Explorer and press", 13)
        self.tip_keys = KeyCaps()
        tip_layout = QHBoxLayout(self.tip)
        tip_layout.setContentsMargins(16, 0, 16, 0)
        tip_layout.addWidget(self.tip_text, 1)
        tip_layout.addWidget(self.tip_keys)
        # Takes the tip's place to ask about, or announce, new versions.
        self.offer = Card()
        self.offer.setFixedHeight(56)
        self.offer_text = self._label("", 13)
        self.offer_yes, self.offer_no = SoftButton(), SoftButton("Not now")
        self.offer_yes.clicked.connect(lambda: self._answer_offer(True))
        self.offer_no.clicked.connect(lambda: self._answer_offer(False))
        offer_layout = QHBoxLayout(self.offer)
        offer_layout.setContentsMargins(16, 0, 12, 0)
        offer_layout.addWidget(self.offer_text, 1)
        offer_layout.addWidget(self.offer_no)
        offer_layout.addWidget(self.offer_yes)
        self.offer.hide()
        empty = QWidget()
        layout = QVBoxLayout(empty)
        layout.setContentsMargins(20, 0, 20, 20)
        layout.setSpacing(0)
        layout.addWidget(self.drop_zone, 1)
        layout.addSpacing(18)
        layout.addWidget(Steps())
        layout.addSpacing(12)
        layout.addWidget(self.tip)
        layout.addWidget(self.offer)

        # Files added.
        self.list = QWidget()
        self.list_layout = QVBoxLayout(self.list)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(0)
        self.list_layout.addStretch()
        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll.setWidget(self.list)
        self.card = Card()
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.addWidget(self.scroll)

        self.add_button = LinkButton("Add more files")
        self.add_button.clicked.connect(self.choose_files)
        self.clear_button = LinkButton("Remove all")
        self.clear_button.clicked.connect(self.clear)
        self.list_actions = QWidget()
        actions = QHBoxLayout(self.list_actions)
        actions.setContentsMargins(0, 4, 0, 0)
        actions.addWidget(self.add_button)
        actions.addStretch()
        actions.addWidget(self.clear_button)

        self.notice = self._label("", 13)
        self.section = self._label("Convert to", 13, QFont.Weight.DemiBold)
        self.chips = QWidget()
        self.chip_grid = QGridLayout(self.chips)
        self.chip_grid.setContentsMargins(0, 0, 0, 0)
        self.chip_grid.setSpacing(8)
        for column in range(CHIPS_PER_ROW):
            self.chip_grid.setColumnStretch(column, 1)
        self.chip_group = QButtonGroup(self)
        self.chip_group.buttonClicked.connect(lambda _: self._refresh_action())
        self.about_format = self._label("", 13)
        self.combine = Switch("Combine into one PDF")
        self.combine.setChecked(self.preferences["combine"])
        self.action = PrimaryButton()
        self.action.clicked.connect(self._act)
        self.word_link = LinkButton("Need a Word document? Turn it on in Settings")
        self.word_link.setFont(theme.font(13))
        self.word_link.setFixedWidth(self.word_link.sizeHint().width() - 16)  # Line up with the text above.
        self.word_link.clicked.connect(lambda: self.open_settings.emit("general"))
        self.cancel_button = SoftButton("Cancel", 48)
        self.cancel_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.cancel_button.clicked.connect(self.cancel)
        self.more_button = SoftButton("Convert More Files", 48)
        self.more_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.more_button.clicked.connect(self.clear)
        self.place = LinkButton()
        self.place.setFont(theme.font(12))
        self.place.clicked.connect(lambda: self.open_settings.emit("saving"))

        files = QWidget()
        layout = QVBoxLayout(files)
        layout.setContentsMargins(20, 0, 20, 12)
        layout.setSpacing(0)
        layout.addWidget(self.card)
        layout.addWidget(self.list_actions)
        layout.addWidget(self.notice)
        layout.addStretch()
        layout.addWidget(self.section)
        layout.addSpacing(8)
        layout.addWidget(self.chips)
        layout.addSpacing(8)
        layout.addWidget(self.about_format)
        layout.addWidget(self.word_link, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addSpacing(12)
        layout.addWidget(self.combine)
        layout.addSpacing(10)
        layout.addWidget(self.action)
        layout.addSpacing(8)
        layout.addWidget(self.cancel_button)
        layout.addWidget(self.more_button)
        layout.addWidget(self.place, 0, Qt.AlignmentFlag.AlignHCenter)

        self.pages = QStackedWidget()
        self.pages.addWidget(empty)
        self.pages.addWidget(files)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)
        root.addLayout(header)
        root.addWidget(self.pages, 1)

    @staticmethod
    def _label(text: str, size: int, weight=QFont.Weight.Normal) -> QLabel:
        label = QLabel(text)
        label.setFont(theme.font(size, weight))
        label.setWordWrap(True)
        label.setProperty("quiet", True)
        return label

    def _apply_theme(self, *_args) -> None:
        colors = theme.current()
        self.setStyleSheet(theme.stylesheet())
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        windows.blend_title_bar(int(self.winId()), colors.background, colors.dark)
        for child in self.findChildren(QWidget):
            child.update()

    def refresh_preferences(self, name: str = "") -> None:
        if name == "pdf_to_word" and self.state == "ready":
            self._offer_formats()
            self._refresh_action()
        folder = self.preferences.output_folder
        self.place.setText(f"Saves in {folder.name or folder}" if folder else "Saves next to the original")
        self.place.setToolTip(str(folder) if folder else "Click to save somewhere else")
        self.place.updateGeometry()
        self.combine.setChecked(self.preferences["combine"])

    def set_shortcut(self, shortcut: str | None) -> None:
        """Show the shortcut on the first screen, or None when it isn't working."""
        self._shortcut = shortcut
        if shortcut:
            self.tip_keys.set_shortcut(shortcut)
        self._show_tip()

    def make_offer(self, text: str, yes: str, answer: Callable[[bool], None]) -> None:
        """Ask something at the bottom of the first screen."""
        self._offer_answer = answer
        self.offer_text.setText(text)
        self.offer_yes.setText(yes)
        self.offer_yes.updateGeometry()
        self._show_tip()

    def _answer_offer(self, yes: bool) -> None:
        answer, self._offer_answer = self._offer_answer, None
        self._show_tip()
        answer(yes)

    def _show_tip(self) -> None:
        self.offer.setVisible(self._offer_answer is not None)
        self.tip.setVisible(self._offer_answer is None and self._shortcut is not None)

    # --- Files ------------------------------------------------------------

    def choose_files(self) -> None:
        if self.state == "busy":
            return
        patterns = " ".join(f"*.{ext}" for ext in engine.supported_sources())
        names, _ = QFileDialog.getOpenFileNames(self, "Choose files", "", f"Files Konvert can read ({patterns})")
        if names:
            self.add_files([Path(name) for name in names])

    def receive(self, paths: Sequence[Path]) -> None:
        """Files sent from Explorer. A new selection replaces the previous one."""
        now = time.monotonic()
        same_selection = now - self._last_arrival < BATCH_SECONDS
        self._last_arrival = now
        if not paths:
            return
        if self.state == "busy":
            self._waiting += paths
            return
        if not same_selection:
            self.clear()
        self.add_files(paths)

    def add_files(self, paths: Sequence[Path]) -> None:
        if self.state == "busy":
            return
        if self.state == "done":
            self.clear()
        known = {row.path for row in self.rows}
        refused = []
        for path in dict.fromkeys(paths):
            if path in known:
                continue
            if path.is_file() and engine.targets_for(path):
                self._add_row(path)
            else:
                refused.append(path)
        # Explorer sends a selection in no particular order, and order matters in a combined PDF.
        self.rows.sort(key=lambda row: natural_order(row.path))
        for index, row in enumerate(self.rows):
            self.list_layout.insertWidget(index, row)
        self._files_changed()
        self.scroll.verticalScrollBar().setValue(0)
        if refused:
            self._tell(self._refusal(refused))

    @staticmethod
    def _refusal(paths: list[Path]) -> str:
        if len(paths) > 1:
            return f"{count(len(paths), 'item')} can't be converted."
        path = paths[0]
        if path.is_dir():
            return "Open the folder and choose the files inside it."
        if not path.exists():
            return f"Can't find {path.name}."
        return f"Konvert can't convert {path.suffix.lstrip('.').upper() or 'this kind of'} files."

    def _tell(self, message: str) -> None:
        if self.state == "empty":
            self.drop_zone.set_problem(message)
        else:
            self.notice.setText(message)

    def _add_row(self, path: Path) -> None:
        row = FileRow(path)
        row.remove.connect(self._remove_row)
        self.rows.append(row)
        self.list_layout.insertWidget(self.list_layout.count() - 1, row)
        if engine.format_of(path) in IMAGES:
            job = ThumbnailJob(path)
            job.setAutoDelete(False)
            job.signals.ready.connect(row.set_thumbnail)
            self._jobs.append(job)
            QThreadPool.globalInstance().start(job)

    def _remove_row(self, row: FileRow) -> None:
        self.rows.remove(row)
        self._discard(row)
        self._files_changed()

    def _discard(self, row: FileRow) -> None:
        self.list_layout.removeWidget(row)
        row.hide()
        row.deleteLater()

    def clear(self) -> None:
        if self.state == "busy":
            return
        for row in self.rows:
            self._discard(row)
        self.rows, self.results, self.failures, self._jobs = [], [], 0, []
        self._show_state("empty")
        waiting, self._waiting = self._waiting, []
        if waiting:
            self.add_files(waiting)

    # --- States -----------------------------------------------------------

    def _files_changed(self) -> None:
        for index, row in enumerate(self.rows):
            row.first = index == 0
            row.update()
        self.card.setFixedHeight(int(min(len(self.rows), VISIBLE_ROWS) * FileRow.HEIGHT))
        self.notice.clear()
        if self.rows:
            self._offer_formats()
        self._show_state("ready" if self.rows else "empty")

    def _offer_formats(self) -> None:
        previous = self.target
        for chip in self.chip_group.buttons():
            self.chip_group.removeButton(chip)
            self.chip_grid.removeWidget(chip)
            chip.hide()
            chip.deleteLater()
        targets = engine.targets_for([row.path for row in self.rows])
        remembered = self.preferences.last_target(engine.format_of(self.rows[0].path))
        chosen = next((t for t in (previous, remembered, *targets) if t in targets), None)
        for index, target in enumerate(targets):
            chip = FormatChip(target)
            chip.setChecked(target == chosen)
            self.chip_group.addButton(chip)
            self.chip_grid.addWidget(chip, index // CHIPS_PER_ROW, index % CHIPS_PER_ROW)
        if not targets:
            self.notice.setText("These files can't all become the same format. Convert each kind separately.")

    @property
    def target(self) -> str | None:
        chip = self.chip_group.checkedButton()
        return chip.format if chip else None

    def _show_state(self, state: str) -> None:
        self.state = state
        self.pages.setCurrentIndex(0 if state == "empty" else 1)
        ready = state == "ready"
        self.section.setVisible(ready and self.target is not None)
        self.chips.setVisible(ready)
        self.list_actions.setVisible(ready)
        self.about_format.setVisible(ready)
        self.cancel_button.setVisible(state == "busy")
        self.cancel_button.setEnabled(True)
        self.cancel_button.setText("Cancel")
        self.more_button.setVisible(state == "done")
        self.place.setVisible(ready)
        if ready:
            self.title.setText(count(len(self.rows)))
            self._refresh_action()
        else:
            self.combine.hide()
            self.word_link.hide()
        if state == "empty":
            self.title.setText("Konvert")
            self.drop_zone.set_problem("")

    def _refresh_action(self) -> None:
        target = self.target
        self.combine.setVisible(
            target is not None and engine.can_combine([row.path for row in self.rows], target)
        )
        sources = {engine.format_of(row.path) for row in self.rows}
        self.about_format.setText(describe(target, sources) if target else "")
        self.word_link.setVisible(sources == {"pdf"} and office.word_can_open_pdfs() and not office.word_opens_pdfs())
        self.action.stop_progress()
        self.action.setEnabled(target is not None)
        self.action.setText(f"Convert to {target.upper()}" if target else "Convert")

    # --- Converting ---------------------------------------------------------

    def _act(self) -> None:
        if self.state == "ready":
            self._convert()
        elif self.state == "done":
            windows.show_in_explorer(self.results[-1]) if self.results else self._retry()

    def _retry(self) -> None:
        self.results, self.failures = [], 0
        for row in self.rows:
            row.set_state("ready", "")
        self._files_changed()

    def _convert(self) -> None:
        paths, target = [row.path for row in self.rows], self.target
        self._combining = not self.combine.isHidden() and self.combine.isChecked()
        self.preferences["combine"] = self.combine.isChecked()
        for path in paths:
            self.preferences.remember_target(engine.format_of(path), target)
        self.results, self.failures, self._finished = [], 0, 0
        for row in self.rows:
            row.set_state("working" if self._combining else "waiting", "Waiting" if not self._combining else "Combining")
        self.notice.clear()
        self._show_state("busy")
        self.title.setText("Converting")
        self.action.setEnabled(False)
        self.action.start_progress()
        self.action.setText("Combining" if self._combining else f"1 of {len(paths)}")

        self.worker = Worker(
            [(path, target) for path in paths], self._combining, self.preferences.output_folder,
            self.preferences["quality"], self,
        )
        self.worker.started_file.connect(self._on_started)
        self.worker.converted.connect(self._on_converted)
        self.worker.skipped.connect(self._on_skipped)
        self.worker.failed.connect(self._on_failed)
        self.worker.finished.connect(self._on_finished)
        self.worker.start()

    def cancel(self) -> None:
        if self.worker:
            self.worker.cancel()
            self.cancel_button.setEnabled(False)
            self.cancel_button.setText("Stopping")

    def _on_started(self, index: int) -> None:
        if self._combining:
            return
        self.rows[index].set_state("working", "Converting")
        self.action.setText(f"{index + 1} of {len(self.rows)}")
        self.scroll.ensureWidgetVisible(self.rows[index])
        # Creep part of the way so a single slow file still shows movement.
        self.action.slide_to((index + 0.4) / len(self.rows))

    def _on_converted(self, index: int, result: Path) -> None:
        self.results.append(result)
        for row in self.rows if self._combining else [self.rows[index]]:
            row.set_state("done", result.name)
        self._step()

    def _on_skipped(self, index: int) -> None:
        self.rows[index].set_state("done", f"Already {self.target.upper()}")
        self._step()

    def _on_failed(self, index: int, message: str) -> None:
        rows = self.rows if self._combining else [self.rows[index]]
        self.failures += len(rows)
        for row in rows:
            row.set_state("failed", message)
        self._step()

    def _step(self) -> None:
        self._finished += 1
        self.action.slide_to(1.0 if self._combining else self._finished / len(self.rows))

    def _on_finished(self) -> None:
        self._cancelled = self.worker.cancelled and self._finished < (1 if self._combining else len(self.rows))
        self.worker = None
        for row in self.rows:
            if row.state in ("waiting", "working"):
                row.set_state("stopped", "Cancelled")
        QTimer.singleShot(400, self._show_done)  # Let the bar reach the end.

    def _show_done(self) -> None:
        self._show_state("done")
        self.action.stop_progress()
        self.action.setEnabled(True)
        done = sum(row.state == "done" for row in self.rows)
        if self._cancelled:
            self.title.setText("Cancelled")
            self.action.setText("Show in Folder" if self.results else "Try Again")
        elif not self.results:
            self.title.setText("Couldn't convert")
            self.action.setText("Try Again")
        else:
            self.title.setText("Done" if not self.failures else f"{done} of {len(self.rows)} done")
            self.action.setText("Show in Folder")
        if self.results and self.preferences["open_folder"]:
            windows.show_in_explorer(self.results[-1])
        if self._waiting:
            self.notice.setText(f"{count(len(self._waiting))} waiting.")
        self.converted.emit()

    # --- Window -------------------------------------------------------------

    def present(self) -> None:
        """Bring the window to the front of the screen the mouse is on."""
        if not self.isVisible():
            screen = QGuiApplication.screenAt(self.cursor().pos()) or QGuiApplication.primaryScreen()
            area = screen.availableGeometry()
            self.move(area.center().x() - self.width() // 2, area.center().y() - self.height() // 2 - 16)
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and self.state != "busy":
            event.acceptProposedAction()
            self.drop_zone.set_active(True)

    def dragLeaveEvent(self, _event):
        self.drop_zone.set_active(False)

    def dropEvent(self, event):
        self.drop_zone.set_active(False)
        self.add_files([Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()])
        event.acceptProposedAction()

    def closeEvent(self, event):
        super().closeEvent(event)
        self.closed.emit()
