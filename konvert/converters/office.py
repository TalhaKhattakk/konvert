"""Office documents, using Microsoft Office if present and LibreOffice if not."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import traceback
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from konvert.engine import ConversionError, register

WORD = {"docx", "doc", "rtf", "odt"}
EXCEL = {"xlsx", "xls", "ods"}
POWERPOINT = {"pptx", "ppt", "odp"}
OFFICE_SOURCES = WORD | EXCEL | POWERPOINT

OFFICE_TIMEOUT = 180  # Seconds.
_PROGRAMS = {"Word": "winword.exe", "Excel": "excel.exe", "PowerPoint": "powerpnt.exe"}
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


def word_opens_pdfs() -> bool:
    """Whether Word will open a PDF without stopping to show a message.

    Word explains that it "will now convert your PDF" and waits for a click,
    even when alerts are off. Ticking "Don't show this message again" there
    sets the value read here. Konvert never changes it.
    """
    if not has_office("Word"):
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Office\16.0\Word\Options") as key:
            return winreg.QueryValueEx(key, "DisableConvertPdfWarning")[0] == 1
    except OSError:
        return False


def _running(program: str) -> set[int]:
    import win32ts

    return {
        pid for _, pid, name, _ in win32ts.WTSEnumerateProcesses(win32ts.WTS_CURRENT_SERVER_HANDLE)
        if name.lower() == program
    }


def _stop(pid: int) -> None:
    subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, creationflags=_NO_WINDOW)


def _use_office(app_name: str, source: Path, job: Callable[[object], None]) -> None:
    """Run `job` with a private, hidden Office app, and close the app whatever happens.

    `job` must keep Office objects in its own local variables: they have to be
    released before the app quits.
    """
    import pythoncom
    import pywintypes
    import win32com.client

    timed_out = threading.Event()
    failed = False
    pythoncom.CoInitialize()
    try:
        before = _running(_PROGRAMS[app_name])
        try:
            app = win32com.client.DispatchEx(f"{app_name}.Application")
        except pywintypes.com_error:
            raise ConversionError(f"{app_name} wouldn't start.") from None

        # If Office gets stuck on a box nobody can see, stop it. Only do so when
        # the process is certainly ours, never one the user has open.
        ours = _running(_PROGRAMS[app_name]) - before

        def give_up() -> None:
            if len(ours) == 1:
                timed_out.set()
                _stop(next(iter(ours)))

        watchdog = threading.Timer(OFFICE_TIMEOUT, give_up)
        watchdog.daemon = True
        watchdog.start()
        try:
            app.AutomationSecurity = _DISABLE_MACROS
            job(app)
        except (pywintypes.com_error, AttributeError) as error:
            if isinstance(error, AttributeError) and not timed_out.is_set():
                raise
            failed = True
            traceback.clear_frames(error.__traceback__)  # Lets go of the job's Office objects.
        finally:
            try:
                # PowerPoint shares one instance, so leave it alone if the user has work open.
                if app_name != "PowerPoint" or app.Presentations.Count == 0:
                    app.Quit()
            except (pywintypes.com_error, AttributeError):
                pass  # Already gone.
            app = None
            watchdog.cancel()
    finally:
        pythoncom.CoUninitialize()

    if timed_out.is_set():
        raise ConversionError(f"{app_name} took too long on {source.name}.")
    if failed:
        raise ConversionError(
            f"{app_name} couldn't convert {source.name}. It may be damaged or password protected."
        )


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
        document.SaveAs2(str(output), FileFormat=_WORD_FORMATS[target], AddToRecentFiles=False)
        document.Close(SaveChanges=0)

    _use_office("Word", source, job)
    return [output]


@register(EXCEL, {"pdf"}, available=lambda: has_office("Excel"))
def with_excel(source: Path, folder: Path, target: str) -> list[Path]:
    output = folder / "workbook.pdf"

    def job(excel) -> None:
        excel.DisplayAlerts = False
        workbook = excel.Workbooks.Open(str(source), UpdateLinks=0, ReadOnly=True, Password=_NO_PASSWORD)
        workbook.ExportAsFixedFormat(0, str(output))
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
    try:
        subprocess.run(
            [_soffice(), f"-env:UserInstallation={profile}", "--headless", "--norestore",
             "--convert-to", target, "--outdir", str(folder), str(source)],
            check=True, capture_output=True, timeout=180,
            creationflags=_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as error:
        raise ConversionError(f"LibreOffice took too long on {source.name}.") from error
    except subprocess.CalledProcessError as error:
        raise ConversionError(f"LibreOffice couldn't convert {source.name}.") from error
    return list(folder.glob(f"*.{target}"))


def office_hint() -> str | None:
    if _soffice() or has_office("Word"):
        return None
    return "Install LibreOffice (free) or Microsoft Office to convert this kind of file."
