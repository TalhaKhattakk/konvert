"""The command line: `konvert photo.heic --to jpg`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from konvert import engine


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="konvert", description="Convert files from one format to another.")
    parser.add_argument("files", nargs="*", type=Path, help="files to convert")
    parser.add_argument("-t", "--to", metavar="FORMAT", help="format to convert to, such as pdf or jpg")
    parser.add_argument("-o", "--out", metavar="FOLDER", type=Path, help="where to save (default: next to the original)")
    parser.add_argument("-q", "--quality", choices=engine.QUALITIES, default="balanced", help="image quality")
    parser.add_argument("--combine", action="store_true", help="put several images into one PDF")
    menu = parser.add_mutually_exclusive_group()
    menu.add_argument("--install-menu", action="store_true", help="add Konvert to the right-click menu")
    menu.add_argument("--remove-menu", action="store_true", help="remove Konvert from the right-click menu")
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # File names can hold characters the console code page lacks.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = _parser()
    args = parser.parse_args(argv)

    if args.install_menu or args.remove_menu:
        from konvert.app import context_menu

        if args.install_menu:
            context_menu.install()
            print('Added "Convert with Konvert" to the right-click menu.')
        else:
            context_menu.remove()
            print("Removed Konvert from the right-click menu.")
        return 0

    if not args.files:
        parser.print_help()
        return 0

    if not args.to:
        for path in args.files:
            targets = engine.targets_for(path)
            print(f"{path.name}: {', '.join(targets) if targets else 'not supported'}")
        return 0

    engine.quality.set(engine.QUALITIES[args.quality])
    if args.combine:
        if not engine.can_combine(args.files, args.to):
            parser.error("--combine needs two or more images and --to pdf")
        jobs = [(None, lambda: engine.combine(args.files, args.out))]
    else:
        target = engine.normalize(args.to)
        mixed = len({engine.format_of(p) for p in args.files}) > 1
        jobs = []
        for path in args.files:
            if mixed and engine.format_of(path) == target:
                print(f"{path.name} is already {target.upper()}")
            else:
                jobs.append((path, lambda path=path: engine.convert(path, target, args.out)))

    failed = 0
    for path, job in jobs:
        try:
            print(f"{path.name if path else 'Combined'} -> {job()}")
        except engine.ConversionError as error:
            failed += 1
            print(f"Failed: {error}", file=sys.stderr)
    return 1 if failed else 0
