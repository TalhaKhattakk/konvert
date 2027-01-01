"""Office documents, using Microsoft Office if present and LibreOffice if not."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

from konvert.engine import Cancelled, ConversionError, cancelling, register

WORD = {"docx", "doc", "rtf", "odt"}
EXCEL = {"xlsx", "xls", "ods"}
POWERPOINT = {"pptx", "ppt", "odp"}
OFFICE_SOURCES = WORD | EXCEL | POWERPOINT

OFFICE_TIMEOUT = 180  # Seconds.
_PROGRAMS = {"Word": "winword.exe", "Excel": "excel.exe", "PowerPoint": "powerpnt.exe"}
_PDF_HELPER = "pdfreflow.exe"  # Word starts this to read a PDF, and it outlives a Word that is stopped.
_NO_PDF_MESSAGE = "DisableConvertPdfWarning"
_MAIN_WINDOWS = {"OpusApp", "XLMAIN", "PPTFrameClass"}  # What Office calls the windows people work in.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_DISABLE_MACROS = 3  # msoAutomationSecurityForceDisable
# Given to every file: ignored if there is no password, and makes a protected
# file fail at once instead of waiting on a password box nobody can see.
_NO_PASSWORD = "konvert-no-password"


# --- Microsoft Office -------------------------------------------------------


@lru_cache
def has_office(app: str) -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{app}.Application\CLSID"))
        return True
    except OSError:
        return False


@lru_cache
def _word_options() -> str | None:
    """Where the installed Word keeps its options. None if it can't open PDFs."""
    if not has_office("Word"):
        return None
    import winreg

    try:
        version = int(winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, r"Word.Application\CurVer").rpartition(".")[2])
    except (OSError, ValueError):
        return None
    return rf"Software\Microsoft\Office\{version}.0\Word\Options" if version >= 15 else None


def word_can_open_pdfs() -> bool:
    """Whether this Word is new enough (2013 or later), whatever its settings."""
    return _word_options() is not None


def word_opens_pdfs() -> bool:
    """Whether Word will open a PDF without stopping to show a message.

    Word explains that it "will now convert your PDF" and waits for a click,
    even when alerts are off. Ticking "Don't show this message again" there
    sets the value read here, and so does `let_word_open_pdfs`.
    """
    if not word_can_open_pdfs():
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _word_options()) as key:
            return winreg.QueryValueEx(key, _NO_PDF_MESSAGE)[0] == 1
    except OSError:
        return False


def let_word_open_pdfs(on: bool) -> None:
    """Turn Word's message off, or back on. Only call this when the user asks:
    it's Word's own setting, so it also applies when they open PDFs in Word."""
    import winreg

    if not word_can_open_pdfs():
        return
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _word_options()) as key:
        if on:
            winreg.SetValueEx(key, _NO_PDF_MESSAGE, 0, winreg.REG_DWORD, 1)
        else:
            try:
                winreg.DeleteValue(key, _NO_PDF_MESSAGE)
            except FileNotFoundError:
                pass


def _running(program: str) -> set[int]:
    import win32ts

    return {
        pid for _, pid, name, _ in win32ts.WTSEnumerateProcesses(win32ts.WTS_CURRENT_SERVER_HANDLE)
        if name.lower() == program
    }


def _stop(pid: int, helpers: bool = False) -> None:
    command = ["taskkill", "/F", *(["/T"] if helpers else []), "/PID", str(pid)]
    subprocess.run(command, capture_output=True, creationflags=_NO_WINDOW)


def _in_use(pid: int) -> bool:
    """Whether someone is working in this copy of Office. Ours is hidden, but
    Windows sometimes opens a file the user double-clicks inside it."""
    import win32gui
    import win32process

    found = []

    def look(window, _) -> None:
        if (
            win32gui.IsWindowVisible(window)
            and win32process.GetWindowThreadProcessId(window)[1] == pid
            and win32gui.GetClassName(window) in _MAIN_WINDOWS
        ):
            found.append(window)

    win32gui.EnumWindows(look, None)
    return bool(found)


class _Watch:
    """Runs `stop` if the work takes too long or the user cancels it."""

    def __init__(self, stop: Callable[[], None]):
        self.reason: type[ConversionError] | None = None
        self._stop, self._finished = stop, threading.Event()
        self._cancelling = cancelling.get()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        deadline = time.monotonic() + OFFICE_TIMEOUT
        while not self._finished.wait(0.1):
            if self._cancelling is not None and self._cancelling.is_set():
                self.reason = Cancelled
            elif time.monotonic() > deadline:
                self.reason = ConversionError
            if self.reason:
                self._stop()
                return

    def __enter__(self) -> _Watch:
        self._thread.start()
        return self

    def __exit__(self, *_) -> None:
        self._finished.set()
        self._thread.join()


class _OfficeApp:
    """A private, hidden copy of Word, Excel or PowerPoint."""

    _OPEN_FILES = {"Word": "Documents", "Excel": "Workbooks", "PowerPoint": "Presentations"}

    def __init__(self, name: str):
        import pythoncom
        import pywintypes
        import win32com.client

        self.name = name
        pythoncom.CoInitialize()
        before = _running(_PROGRAMS[name])
        self._other_helpers = _running(_PDF_HELPER)
        try:
            self._app = win32com.client.DispatchEx(f"{name}.Application")
            self._app.AutomationSecurity = _DISABLE_MACROS
        except pywintypes.com_error:
            self._app = None
            pythoncom.CoUninitialize()
            raise ConversionError(f"{name} wouldn't start.") from None
        # Only ever stop a process that is certainly ours, never one the user has open.
        started = _running(_PROGRAMS[name]) - before
        self._process = next(iter(started)) if len(started) == 1 else None

    def run(self, source: Path, job: Callable[[object], None]) -> None:
        """`job` must keep Office objects in its own local variables, so they
        are released before the app quits."""
        import pywintypes

        failed = False
        with _Watch(self._stop) as watch:
            try:
                job(self._app)
            except (pywintypes.com_error, AttributeError) as error:
                if isinstance(error, AttributeError) and not watch.reason:
                    raise
                failed = True
                traceback.clear_frames(error.__traceback__)  # Lets go of the job's Office objects.
        if watch.reason is Cancelled:
            raise Cancelled
        if watch.reason:
            raise ConversionError(f"{self.name} took too long on {source.name}.")
        if failed:
            raise ConversionError(
                f"{self.name} couldn't convert {source.name}. It may be damaged or password protected."
            )

    def _stop(self) -> None:
        # With the user's own work open in it, let the file finish instead.
        if self._process and not _in_use(self._process):
            _stop(self._process)
            helpers = _running(_PDF_HELPER) - self._other_helpers
            if len(helpers) == 1:  # With more, one may be the user's.
                _stop(helpers.pop())

    def close(self) -> None:
        import pythoncom
        import pywintypes

        try:
            if getattr(self._app, self._OPEN_FILES[self.name]).Count == 0:
                self._app.Quit()
            elif self.name != "PowerPoint":
                # Windows can open the user's own file in our hidden copy. Hand it over to them.
                self._app.Visible = True
        except (pywintypes.com_error, AttributeError):
            pass  # Already gone.
        finally:
            self._app = None
            pythoncom.CoUninitialize()


_batch: ContextVar[dict[str, _OfficeApp] | None] = ContextVar("batch", default=None)


@contextmanager
def keep_open():
    """Reuse each Office app for every file converted inside this block.

    Starting Word takes longer than most conversions, so this makes a batch
    several times faster. Use it on the thread that does the converting.
    """
    apps: dict[str, _OfficeApp] = {}
    token = _batch.set(apps)
    try:
        yield
    finally:
        _batch.reset(token)
        for app in apps.values():
            app.close()


def _use_office(name: str, source: Path, job: Callable[[object], None]) -> None:
    apps = _batch.get()
    app = apps.pop(name, None) if apps is not None else None
    app = app or _OfficeApp(name)
    try:
        app.run(source, job)
    except BaseException:
        app.close()  # It may be in a bad state, so the next file gets a fresh one.
        raise
    if apps is None:
        app.close()
    else:
        apps[name] = app


_WORD_FORMATS = {"pdf": 17, "docx": 16, "odt": 23}


@register(WORD, {"pdf", "docx", "odt"}, available=lambda: has_office("Word"))
@register({"pdf"}, {"docx"}, available=lambda: word_opens_pdfs(), chain=False, first_only=True)
def with_word(source: Path, folder: Path, target: str) -> list[Path]:
    output = folder / f"document.{target}"

    def job(word) -> None:
        word.DisplayAlerts = 0
        document = word.Documents.Open(
            str(source), ConfirmConversions=False, ReadOnly=True, AddToRecentFiles=False,
            PasswordDocument=_NO_PASSWORD, Visible=False,
        )
        try:
            document.SaveAs2(str(output), FileFormat=_WORD_FORMATS[target], AddToRecentFiles=False)
        finally:
            document.Close(SaveChanges=0)

    _use_office("Word", source, job)
    return [output]


@register(EXCEL, {"pdf"}, available=lambda: has_office("Excel"))
def with_excel(source: Path, folder: Path, target: str) -> list[Path]:
    output = folder / "workbook.pdf"

    def job(excel) -> None:
        excel.DisplayAlerts = False
        workbook = excel.Workbooks.Open(str(source), UpdateLinks=0, ReadOnly=True, Password=_NO_PASSWORD)
        try:
            workbook.ExportAsFixedFormat(0, str(output))
        finally:
            workbook.Close(SaveChanges=False)

    _use_office("Excel", source, job)
    return [output]


@register(POWERPOINT, {"pdf"}, available=lambda: has_office("PowerPoint"))
def with_powerpoint(source: Path, folder: Path, target: str) -> list[Path]:
    output = folder / "slides.pdf"

    def job(powerpoint) -> None:
        slides = powerpoint.Presentations.Open(str(source), ReadOnly=True, Untitled=False, WithWindow=False)
        try:
            slides.SaveAs(str(output), 32)  # ppSaveAsPDF
        finally:
            slides.Close()

    _use_office("PowerPoint", source, job)
    return [output]


# --- LibreOffice ------------------------------------------------------------


@lru_cache
def _soffice() -> str | None:
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if base and (path := Path(base, "LibreOffice", "program", "soffice.exe")).exists():
            return str(path)
    return shutil.which("soffice")


def has_libreoffice() -> bool:
    return _soffice() is not None


@register(OFFICE_SOURCES, {"pdf"}, available=has_libreoffice)
@register(WORD, {"docx", "odt"}, available=has_libreoffice)
def with_libreoffice(source: Path, folder: Path, target: str) -> list[Path]:
    # A private profile lets this run while the user has LibreOffice open.
    profile = (folder / "profile").as_uri()
    process = subprocess.Popen(
        [_soffice(), f"-env:UserInstallation={profile}", "--headless", "--norestore",
         "--convert-to", target, "--outdir", str(folder), str(source)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW,
    )
    with _Watch(lambda: _stop(process.pid, helpers=True)) as watch:
        process.wait()
    if watch.reason is Cancelled:
        raise Cancelled
    if watch.reason:
        raise ConversionError(f"LibreOffice took too long on {source.name}.")
    if process.returncode:
        raise ConversionError(f"LibreOffice couldn't convert {source.name}.")
    return list(folder.glob(f"*.{target}"))


def office_hint() -> str | None:
    if _soffice() or has_office("Word"):
        return None
    return "Install LibreOffice (free) or Microsoft Office to convert this kind of file."
