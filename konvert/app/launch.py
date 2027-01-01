"""Starts the app, or hands the files to the copy that is already running.

Explorer starts this once for every selected file, so it does the handing over
before loading anything heavy.
"""

from __future__ import annotations

import ctypes
import getpass
import json
import os
import sys
import time

PIPE = f"konvert-{getpass.getuser()}"
QUIT = "--quit"
_COMMAND_LINE = {"-t", "--to", "--install-menu", "--remove-menu"}  # Handled without a window.


def send(paths: list[str]) -> bool:
    """Give `paths` to a running Konvert. False when there isn't one."""
    ctypes.windll.user32.AllowSetForegroundWindow(-1)  # Let it come to the front.
    for _ in range(40):
        try:
            with open(rf"\\.\pipe\{PIPE}", "wb", buffering=0) as pipe:
                pipe.write(json.dumps(paths).encode("utf-8"))
            return True
        except FileNotFoundError:
            return False
        except OSError:  # Busy with another file from the same selection.
            time.sleep(0.05)
    return False


def quit_running() -> None:
    """Close Konvert if it's open and wait for it, so its files can be replaced."""
    if send([QUIT]):
        for _ in range(100):
            if not os.path.exists(rf"\\.\pipe\{PIPE}"):
                break
            time.sleep(0.1)


def clean_up() -> None:
    """Undo everything Konvert added to Windows. The uninstaller runs this."""
    from konvert.app import context_menu, windows
    from konvert.app.preferences import Preferences
    from konvert.converters import office

    quit_running()
    context_menu.remove()
    windows.start_at_sign_in(False, "")
    preferences = Preferences()
    if preferences["pdf_to_word"]:
        office.let_word_open_pdfs(False)
        preferences["pdf_to_word"] = False


def main() -> int:
    arguments = sys.argv[1:]
    if "--quit" in arguments:
        quit_running()
        return 0
    if "--clean-up" in arguments:
        clean_up()
        return 0
    if _COMMAND_LINE.intersection(arguments):
        from konvert.cli import main as command_line

        return command_line(arguments)
    background = "--background" in arguments  # Started at sign-in: stay out of the way.
    paths = [os.path.abspath(argument) for argument in arguments if argument != "--background"]
    if background and os.path.exists(rf"\\.\pipe\{PIPE}"):
        return 0
    if not background and send(paths):
        return 0

    from konvert.app.main import run

    return run(paths, background)


if __name__ == "__main__":
    raise SystemExit(main())
