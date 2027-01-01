"""Settings, How It Works and About, in one window with a sidebar."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QGuiApplication, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QLabel, QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)

from konvert import __version__, engine
from konvert.app import context_menu, theme, windows
from konvert.app.preferences import DEFAULTS, Preferences
from konvert.app.updates import Updates
from konvert.app.widgets import (
    Card, KeyCaps, LinkButton, Segmented, ShortcutRecorder, SidebarItem, SoftButton, Toggle, painter_for,
)
from konvert.converters import office

LICENSES = (
    ("Qt and PySide6", "The window and its controls. LGPL 3"),
    ("Pillow", "Reading and saving images. MIT-CMU"),
    ("pi-heif, libheif and libde265", "iPhone photos. BSD 3-Clause, LGPL 3"),
    ("PDFium and pypdfium2", "Reading PDFs. BSD 3-Clause, Apache 2.0"),
    ("img2pdf and pikepdf", "Making PDFs. LGPL 3, MPL 2.0"),
    ("python-docx", "Reading Word documents. MIT"),
    ("pywin32", "Talking to Windows and Office. PSF"),
)


def label(text: str, size: int = 14, weight=QFont.Weight.Normal, quiet: bool = False) -> QLabel:
    result = QLabel(text)
    result.setFont(theme.font(size, weight))
    result.setWordWrap(True)
    result.setProperty("quiet", quiet)
    return result


class Row(QWidget):
    """A title, an explanation under it, and optionally a control on the right."""

    def __init__(self, title: str, detail: str = "", control: QWidget | None = None, number: int | None = None):
        super().__init__()
        self.first = False
        self._number = number
        self.control = control
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16 if number is None else 54, 12, 16, 12)
        layout.setSpacing(16)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.title = label(title)
        self.detail = label(detail, 12, quiet=True)
        self.detail.setVisible(bool(detail))
        texts.addWidget(self.title)
        texts.addWidget(self.detail)
        layout.addLayout(texts, 1)
        if control:
            control.setAccessibleName(control.accessibleName() or title)
            layout.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)

    def explain(self, text: str, bad: bool = False) -> None:
        self.detail.setText(text)
        self.detail.setVisible(bool(text))
        self.detail.setProperty("bad", bad)
        self.detail.style().polish(self.detail)

    def mouseReleaseEvent(self, event):
        if isinstance(self.control, Toggle) and self.rect().contains(event.position().toPoint()):
            self.control.click()

    def paintEvent(self, _event):
        colors, painter = theme.current(), painter_for(self)
        if not self.first:
            left = 16 if self._number is None else 54
            painter.fillRect(QRectF(left, 0, self.width() - left, 1), colors.separator)
        if self._number is not None:
            circle = QRectF(16, self.height() / 2 - 13, 26, 26)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colors.accent)
            painter.drawEllipse(circle)
            painter.setPen(QColor("white"))
            painter.setFont(theme.font(13, QFont.Weight.DemiBold))
            painter.drawText(circle, Qt.AlignmentFlag.AlignCenter, str(self._number))


class Page(QScrollArea):
    def __init__(self, title: str):
        super().__init__()
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        body = QWidget()
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(12, 4, 24, 24)
        self.body.setSpacing(0)
        if title:
            self.body.addWidget(label(title, 24, QFont.Weight.Bold))
            self.body.addSpacing(14)
        self.setWidget(body)

    def group(self, heading: str, *rows: Row) -> Card:
        if heading:
            text = label(heading, 13, QFont.Weight.DemiBold, quiet=True)
            text.setContentsMargins(4, 0, 0, 0)
            self.body.addWidget(text)
            self.body.addSpacing(7)
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        for index, row in enumerate(rows):
            row.first = index == 0
            layout.addWidget(row)
        self.body.addWidget(card)
        self.body.addSpacing(20)
        return card


class SettingsWindow(QWidget):
    PAGES = ("general", "shortcut", "saving", "help", "about")

    # Each shortcut: the preference holding its keys, and the one that turns it on.
    SHORTCUTS = {"hotkey": "hotkey_on", "instant_hotkey": "instant_on"}
    HELP = {
        "hotkey": "Select files in Explorer or on the desktop, then press this.",
        "instant_hotkey": "Select files and press this. They become the format you last chose for that kind of file.",
    }

    def __init__(self, preferences: Preferences, hotkeys: dict[str, windows.Hotkey], updates: Updates, icon: QIcon):
        super().__init__(objectName="root")
        self.preferences, self.hotkeys, self.updates = preferences, hotkeys, updates
        self._new_version = ""  # The page of a newer version, once one is found.
        self.setWindowTitle("Konvert Settings")
        self.setWindowFlags(
            Qt.WindowType.Window | Qt.WindowType.WindowTitleHint | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setFixedSize(720, 560)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)

        sidebar = QVBoxLayout()
        sidebar.setContentsMargins(14, 8, 8, 14)
        sidebar.setSpacing(3)
        self.stack = QStackedWidget()
        self._items = QButtonGroup(self)
        entries = (
            ("\uE713", "General", "#8E8E93", self._general()),
            ("\uE765", "Shortcut", "#5E5CE6", self._shortcut()),
            ("\uE8B7", "Saving", "#1C8CF0", self._saving()),
            ("\uE897", "How It Works", "#28A745", self._help()),
            ("\uE946", "About", "#FF7A1A", self._about(icon)),
        )
        for index, (glyph, text, color, page) in enumerate(entries):
            item = SidebarItem(glyph, text, color)
            self._items.addButton(item, index)
            sidebar.addWidget(item)
            self.stack.addWidget(page)
        sidebar.addStretch()
        self._items.idClicked.connect(self.stack.setCurrentIndex)

        side = QWidget()
        side.setFixedWidth(196)
        side.setLayout(sidebar)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(side)
        layout.addWidget(self.stack, 1)

        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self.close)
        preferences.changed.connect(self.refresh)
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._apply_theme)
        self._apply_theme()
        self.refresh()

    # --- Pages ------------------------------------------------------------

    def _switch(self, name: str) -> Toggle:
        toggle = Toggle()
        toggle.clicked.connect(lambda on: self._set(name, on))
        return toggle

    def _set(self, name: str, value) -> None:
        self.preferences[name] = value

    def _general(self) -> Page:
        page = Page("General")
        self.appearance = Segmented({"system": "Automatic", "light": "Light", "dark": "Dark"})
        self.appearance.picked.connect(lambda value: self._set("appearance", value))
        page.group("", Row("Appearance", "Automatic follows your Windows setting.", self.appearance))

        self.sign_in, self.menu_entry = Toggle(), Toggle()
        self.background = self._switch("background")
        self.sign_in_row = Row("Open when I sign in", "Konvert starts quietly by the clock, ready to use.", self.sign_in)
        self.menu_row = Row("Show in the right-click menu", "", self.menu_entry)
        self.sign_in.clicked.connect(lambda on: self._change_windows(
            self.sign_in_row, lambda: windows.start_at_sign_in(on, context_menu.launch_command())))
        self.menu_entry.clicked.connect(lambda on: self._change_windows(
            self.menu_row, context_menu.install if on else context_menu.remove))
        page.group(
            "Windows",
            self.sign_in_row,
            Row("Keep running when closed", "The shortcut only works while Konvert is running.", self.background),
            self.menu_row,
        )

        self.pdf_to_word = Toggle()
        self.pdf_to_word.clicked.connect(self._set_pdf_to_word)
        self.pdf_row = Row("Turn PDFs into Word documents", "", self.pdf_to_word)
        if office.word_can_open_pdfs():
            page.group("Microsoft Word", self.pdf_row)

        self.reset_button = SoftButton("Reset")
        self.reset_button.clicked.connect(self._reset)
        page.group("", Row("Reset settings", "Puts everything back to how it was when you first opened Konvert.",
                           self.reset_button))
        page.body.addStretch()
        return page

    def _shortcut(self) -> Page:
        page = Page("Shortcut")
        self.switches: dict[str, Toggle] = {}
        self.recorders: dict[str, ShortcutRecorder] = {}
        self.recorder_rows: dict[str, Row] = {}
        self._shortcut_group(page, "hotkey", "Open Konvert", "Select files in Explorer or on the desktop, then "
                             "press it to choose a format.")
        self._shortcut_group(page, "instant_hotkey", "Convert straight away", "Repeats the format you last chose for "
                             "that kind of file, without opening the window.")
        self.default_shortcuts = SoftButton("Use Defaults")
        self.default_shortcuts.clicked.connect(self._use_default_shortcuts)
        self.default_row = Row("Default shortcuts", " and ".join(
            DEFAULTS[name].replace("+", " + ") for name in self.SHORTCUTS), self.default_shortcuts)
        page.group("", self.default_row)
        page.group(
            "Inside Konvert",
            Row("Choose files", control=KeyCaps("Ctrl+O")),
            Row("Open settings", control=KeyCaps("Ctrl+,")),
            Row("Open How It Works", control=KeyCaps("F1")),
            Row("Close the window", control=KeyCaps("Esc")),
        )
        page.body.addStretch()
        return page

    def _shortcut_group(self, page: Page, name: str, title: str, detail: str) -> None:
        self.switches[name] = self._switch(self.SHORTCUTS[name])
        recorder = self.recorders[name] = ShortcutRecorder()
        row = self.recorder_rows[name] = Row("Keys", "", recorder)
        recorder.recording.connect(lambda on: self._recording(name, on))
        recorder.recorded.connect(lambda shortcut: self._recorded(name, shortcut))
        recorder.problem.connect(lambda text: row.explain(text, bad=True))
        page.group("", Row(title, detail, self.switches[name]), row)

    def _saving(self) -> Page:
        page = Page("Saving")
        self.place = Segmented({"original": "Next to original", "folder": "One folder"})
        self.place.picked.connect(self._pick_place)
        self.choose_folder = SoftButton("Change")
        self.choose_folder.clicked.connect(self._choose_folder)
        self.folder_row = Row("Folder", "", self.choose_folder)
        self.open_folder = self._switch("open_folder")
        page.group(
            "Where files go",
            Row("Save new files", "Your original files are never changed or replaced.", self.place),
            self.folder_row,
            Row("Show in Explorer when done", "Opens the folder with your new file selected.", self.open_folder),
        )
        self.quality = Segmented({"small": "Smaller", "balanced": "Balanced", "best": "Best"})
        self.quality.picked.connect(lambda value: self._set("quality", value))
        self.quality_row = Row("Image quality", "", self.quality)
        page.group("Pictures", self.quality_row)
        page.body.addStretch()
        return page

    def _help(self) -> Page:
        page = Page("How It Works")
        page.group(
            "Three steps",
            Row("Add your files", "Drop them on the window, or click it to choose. You can add several at once.", number=1),
            Row("Pick a format", "Konvert only shows formats your files can become, and says what each is good for.", number=2),
            Row("Press Convert", "The new file is saved for you. Your original stays exactly as it was.", number=3),
        )
        self.help_keys = {name: KeyCaps() for name in self.SHORTCUTS}
        self.help_rows = {
            "hotkey": Row("Use the shortcut", "", self.help_keys["hotkey"]),
            "instant_hotkey": Row("Convert straight away", "", self.help_keys["instant_hotkey"]),
        }
        to_general = SoftButton("Settings")
        to_general.clicked.connect(lambda: self.show_page("general"))
        page.group(
            "Faster ways to start",
            *self.help_rows.values(),
            Row("Right-click a file", "Choose Convert with Konvert. On Windows 11 it's under Show more options. "
                "Turn this on in General.", to_general),
            Row("From the clock", "Konvert's icon sits by the clock. Click it to open the window, or right-click it "
                "for more."),
        )
        self.conversion_rows = {}  # Filled in by refresh.
        for fmt, name, reads in (
            ("png", "Photos and pictures", "JPG, PNG, WEBP, GIF, TIFF, BMP, ICO and iPhone HEIC"),
            ("pdf", "PDF", "Each page becomes a picture, or all the words become text"),
            ("docx", "Word", "DOCX, DOC, RTF and ODT"),
            ("xlsx", "Excel", "XLSX, XLS and ODS"),
            ("pptx", "PowerPoint", "PPTX, PPT and ODP"),
        ):
            self.conversion_rows[fmt] = (reads, Row(name))
        page.group("What you can convert", *(row for _, row in self.conversion_rows.values()))
        page.group(
            "Questions",
            Row("Are my files uploaded anywhere?", "No. Konvert does all the work on this PC, even with no internet. It only goes "
                "online to look for a new version, and only if you let it."),
            Row("Can I turn several photos into one PDF?", "Yes. Add them all, pick PDF and turn on Combine into one "
                "PDF. Pages follow the order of the file names."),
            Row("Why can't I turn a PDF into Word?", "Turn it on in General, under Microsoft Word. It needs Word "
                "2013 or later. Simple pages come out best, and complicated layouts may shift."),
            Row("Can I stop a conversion?", "Yes. Press Cancel. Files that are already finished are kept."),
            Row("Why is there no text in my PDF?", "It's probably a scan, which is a picture of a page. Konvert can't "
                "read words in pictures yet."),
            Row("Why did a file fail?", "It may be damaged, protected by a password, or open in another app. "
                "Konvert shows the reason under the file's name."),
        )
        page.body.addStretch()
        return page

    def _about(self, icon: QIcon) -> Page:
        page = Page("")
        picture = QLabel()
        picture.setPixmap(icon.pixmap(96, 96))
        page.body.addSpacing(10)
        for widget, gap in (
            (picture, 10),
            (label("Konvert", 26, QFont.Weight.Bold), 2),
            (label(f"Version {__version__}", 13, quiet=True), 10),
            (label("Select a file, press a shortcut, get another format."), 24),
        ):
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
            page.body.addWidget(widget)
            page.body.addSpacing(gap)
        page.group(
            "",
            Row("Private by design", "Files are converted on this PC. Konvert has no account, no ads and no tracking."),
            Row("Microsoft Office", self._found(office.has_office("Word"))),
            Row("LibreOffice", self._found(office.has_libreoffice(), "Not found. You only need it if you don't have "
                                           "Microsoft Office.")),
        )
        self.update_switch = Toggle()
        self.update_switch.clicked.connect(lambda on: self._set("updates", "on" if on else "off"))
        self.update_button = SoftButton("Check Now")
        self.update_button.clicked.connect(self._update_clicked)
        self.update_row = Row("Check for a new version", "", self.update_button)
        self.updates.found.connect(self._update_found)
        self.updates.finished.connect(self._update_checked)
        page.group(
            "Updates",
            Row("Tell me about new versions", "Asks GitHub once a day. Your files are never sent.",
                self.update_switch),
            self.update_row,
        )
        licenses = page.group("", *(Row(name, detail) for name, detail in LICENSES))
        licenses.hide()
        link = LinkButton("Open-source licences")
        link.clicked.connect(lambda: (licenses.setVisible(licenses.isHidden()), link.setText(
            "Open-source licences" if licenses.isHidden() else "Hide licences"), link.updateGeometry()))
        page.body.addWidget(link, 0, Qt.AlignmentFlag.AlignHCenter)
        page.body.addStretch()
        return page

    @staticmethod
    def _becomes(fmt: str) -> str:
        """Asked of the engine, so it's always true for this PC."""
        targets = [target.upper() for target in engine.targets_for(Path(f"x.{fmt}"))]
        if fmt == "png":
            targets.insert(2, "PNG")
        return f"Becomes {', '.join(targets)}." if targets else "Needs Microsoft Office or LibreOffice."

    @staticmethod
    def _found(found: bool, missing: str = "Not found. Word, Excel and PowerPoint files need it, or LibreOffice.") -> str:
        return "Found. Konvert uses it for Word, Excel and PowerPoint files." if found else missing

    # --- Actions ------------------------------------------------------------

    def _change_windows(self, row: Row, change: Callable[[], None]) -> None:
        try:
            change()
        except OSError:
            self.refresh()
            row.explain("Windows didn't allow this change.", bad=True)
        else:
            self.refresh()

    def _reset(self) -> None:
        if self.reset_button.text() == "Reset":
            self.reset_button.setText("Click to confirm")
            QTimer.singleShot(4000, lambda: self._name_reset("Reset"))
        else:
            self._name_reset("Reset")
            if windows.starts_at_sign_in():
                windows.start_at_sign_in(False, "")
            if context_menu.installed():
                context_menu.remove()
            if self.preferences["pdf_to_word"]:
                office.let_word_open_pdfs(False)
            self.preferences.reset()
        self.reset_button.updateGeometry()

    def _name_reset(self, text: str) -> None:
        self.reset_button.setText(text)
        self.reset_button.updateGeometry()

    def _recording(self, name: str, on: bool) -> None:
        # Let go of the current shortcuts, or pressing one would set it off.
        if on:
            for hotkey in self.hotkeys.values():
                hotkey.release()
            self.recorder_rows[name].explain("Press Esc to cancel.")
        else:
            self._apply_hotkeys()

    def _recorded(self, name: str, shortcut: str) -> None:
        other = next(other for other in self.SHORTCUTS if other != name)
        if shortcut == self.preferences[other]:
            self.recorder_rows[name].explain("Konvert's other shortcut uses those keys. Try different ones.", bad=True)
            return
        if not self.hotkeys[name].set(shortcut):
            self._apply_hotkeys()
            self.recorder_rows[name].explain(f"Another app already uses {shortcut}. Try different keys.", bad=True)
            return
        self.preferences[name] = shortcut
        self.preferences[self.SHORTCUTS[name]] = True
        self.refresh()

    def _use_default_shortcuts(self) -> None:
        for name in self.SHORTCUTS:
            self.preferences[name] = DEFAULTS[name]
        self._apply_hotkeys()

    def _apply_hotkeys(self) -> None:
        for hotkey in self.hotkeys.values():
            hotkey.release()
        for name, switch in self.SHORTCUTS.items():
            if self.preferences[switch]:
                self.hotkeys[name].set(self.preferences[name])
        self.refresh()

    def _set_pdf_to_word(self, on: bool) -> None:
        def change() -> None:
            office.let_word_open_pdfs(on)
            self.preferences["pdf_to_word"] = on
            self.preferences.changed.emit("pdf_to_word")  # Even if Word's setting was changed elsewhere.

        self._change_windows(self.pdf_row, change)

    def _update_clicked(self) -> None:
        if self._new_version:
            QDesktopServices.openUrl(QUrl(self._new_version))
            return
        self.update_button.setEnabled(False)
        self.update_row.explain("Checking.")
        self.updates.check()

    def _update_found(self, _version: str, page: str) -> None:
        self._new_version = page
        self.update_button.setText("Download")
        self.update_button.updateGeometry()

    def _update_checked(self, answer: str) -> None:
        self.update_button.setEnabled(True)
        self.update_row.explain(answer)

    def _pick_place(self, place: str) -> None:
        if place == "folder" and not self.preferences["folder"]:
            self._choose_folder()
        else:
            self._set("save_to_folder", place == "folder")
        self.refresh()

    def _choose_folder(self) -> None:
        start = self.preferences["folder"] or str(Path.home())
        if folder := QFileDialog.getExistingDirectory(self, "Choose where to save", start):
            self._set("folder", str(Path(folder)))
            self._set("save_to_folder", True)

    # --- Window -------------------------------------------------------------

    def refresh(self, *_args) -> None:
        """Make every control show what is actually set."""
        prefs = self.preferences
        self.appearance.choose(prefs["appearance"])
        self.background.setChecked(prefs["background"])
        self.sign_in.setChecked(windows.starts_at_sign_in())
        self.sign_in_row.explain("Konvert starts quietly by the clock, ready to use.")
        self.menu_entry.setChecked(context_menu.installed())
        self.menu_row.explain("On Windows 11 it's under Show more options.")

        self.pdf_to_word.setChecked(office.word_opens_pdfs())
        self.pdf_row.explain("Also stops Word's message about converting when you open a PDF in Word yourself.")

        for name, switch in self.SHORTCUTS.items():
            shortcut = prefs[name]
            self.switches[name].setChecked(prefs[switch])
            self.recorders[name].set_shortcut(shortcut)
            self.help_keys[name].set_shortcut(shortcut)
            if prefs[switch] and not self.hotkeys[name].active:
                self.recorder_rows[name].explain(f"Another app is using {shortcut}. Choose different keys.", bad=True)
            else:
                self.recorder_rows[name].explain("Click the keys to change them.")
            self.help_rows[name].explain(
                self.HELP[name] if prefs[switch] else "It's turned off. You can turn it on in Shortcut."
            )
        changed = any(prefs[name] != DEFAULTS[name] for name in self.SHORTCUTS)
        self.default_row.setEnabled(changed)
        self.default_shortcuts.setEnabled(changed)

        self.update_switch.setChecked(prefs["updates"] == "on")
        for fmt, (reads, row) in self.conversion_rows.items():
            row.explain(f"{reads}.\n{self._becomes(fmt)}")

        in_folder = prefs.output_folder is not None
        self.place.choose("folder" if in_folder else "original")
        self.folder_row.setVisible(in_folder)
        self.folder_row.explain(prefs["folder"])
        self.open_folder.setChecked(prefs["open_folder"])
        self.quality.choose(prefs["quality"])
        self.quality_row.explain({
            "small": "Smallest files. Good for email and chat.",
            "balanced": "Looks great at a sensible size.",
            "best": "Finest detail. Good for printing.",
        }.get(prefs["quality"], ""))

    def show_page(self, name: str) -> None:
        index = self.PAGES.index(name)
        self._items.button(index).setChecked(True)
        self.stack.setCurrentIndex(index)
        self.stack.currentWidget().verticalScrollBar().setValue(0)
        self.refresh()
        if not self.isVisible():
            screen = QGuiApplication.screenAt(self.cursor().pos()) or QGuiApplication.primaryScreen()
            frame = self.rect()
            frame.moveCenter(screen.availableGeometry().center())
            self.move(frame.topLeft())
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _apply_theme(self, *_args) -> None:
        colors = theme.current()
        self.setStyleSheet(theme.stylesheet())
        windows.blend_title_bar(int(self.winId()), colors.background, colors.dark)
        for child in self.findChildren(QWidget):
            child.update()
