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


def main() -> int:
    arguments = sys.argv[1:]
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
