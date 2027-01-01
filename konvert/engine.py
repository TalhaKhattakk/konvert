"""The conversion engine.

Formats are points and converters are the connections between them. The engine
finds a route from one format to another, runs it, and saves the result next to
the original without ever overwriting a file. It knows nothing about how it was
called: the command line, the window and the hotkey all use `convert()`.
"""

from __future__ import annotations

import shutil
import tempfile
import threading
from collections import deque
from collections.abc import Callable, Iterable, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Quality:
    compression: int  # For JPG and WEBP, out of 100.
    dpi: int  # For turning PDF pages into images.


QUALITIES = {"small": Quality(75, 120), "balanced": Quality(90, 200), "best": Quality(96, 300)}

# Converters read this rather than each taking an extra argument most would ignore.
quality: ContextVar[Quality] = ContextVar("quality", default=QUALITIES["balanced"])


# Set this event to stop the conversion that is running.
cancelling: ContextVar[threading.Event | None] = ContextVar("cancelling", default=None)


class ConversionError(Exception):
    """A conversion failed for a reason worth showing to the user."""


class Cancelled(ConversionError):
    """The user stopped the conversion."""

    def __init__(self):
        super().__init__("Cancelled")


def stop_if_cancelled() -> None:
    """Converters with long loops call this between steps."""
    event = cancelling.get()
    if event is not None and event.is_set():
        raise Cancelled


# A converter reads `source` and writes one or more files into `folder`,
# returning them in order. `target` is the format to produce.
ConvertFunc = Callable[[Path, Path, str], list[Path]]


@dataclass(frozen=True)
class Converter:
    sources: frozenset[str]
    targets: frozenset[str]
    run: ConvertFunc
    available: Callable[[], bool] = lambda: True
    # False when the result is a poor starting point for another conversion.
    # A photo turned into a PDF has no text, so photo -> PDF -> TXT is useless.
    chain: bool = True
    # True when it should only be offered for the original file, not midway along a route.
    first_only: bool = False


_converters: list[Converter] = []
_loaded = False
_loading = threading.Lock()

ALIASES = {"jpeg": "jpg", "jpe": "jpg", "jfif": "jpg", "tif": "tiff", "heif": "heic", "text": "txt"}

# The order formats are offered in, most useful first.
DISPLAY_ORDER = ["pdf", "docx", "jpg", "png", "webp", "txt", "gif", "tiff", "bmp", "ico", "odt"]

MAX_STEPS = 2


def register(
    sources: Iterable[str],
    targets: Iterable[str],
    *,
    available: Callable[[], bool] = lambda: True,
    chain: bool = True,
    first_only: bool = False,
) -> Callable[[ConvertFunc], ConvertFunc]:
    """Add a converter. Earlier registrations win when two can do the same job."""

    def add(func: ConvertFunc) -> ConvertFunc:
        _converters.append(Converter(frozenset(sources), frozenset(targets), func, available, chain, first_only))
        return func

    return add


def _load() -> None:
    global _loaded
    with _loading:  # The app loads these in the background, so others may have to wait.
        if not _loaded:
            from konvert import converters  # noqa: F401  (registers everything)

            _loaded = True


def normalize(fmt: str) -> str:
    fmt = fmt.lower().strip().lstrip(".")
    return ALIASES.get(fmt, fmt)


def format_of(path: Path) -> str:
    return normalize(Path(path).suffix)


def _usable() -> list[Converter]:
    _load()
    return [c for c in _converters if c.available()]


def _routes(source: str) -> dict[str, list[tuple[Converter, str]]]:
    """The shortest route from `source` to every format it can reach."""
    usable = _usable()
    routes: dict[str, list[tuple[Converter, str]]] = {}
    queue: deque[tuple[str, list[tuple[Converter, str]]]] = deque([(source, [])])
    while queue:
        current, steps = queue.popleft()
        if len(steps) == MAX_STEPS or (steps and not steps[-1][0].chain):
            continue
        for converter in usable:
            if current not in converter.sources or (steps and converter.first_only):
                continue
            for target in sorted(converter.targets):
                if target != source and target not in routes:
                    routes[target] = [*steps, (converter, target)]
                    queue.append((target, routes[target]))
    return routes


def _rank(fmt: str) -> tuple[int, str]:
    return (DISPLAY_ORDER.index(fmt) if fmt in DISPLAY_ORDER else len(DISPLAY_ORDER), fmt)


def targets_for(paths: Path | Sequence[Path]) -> list[str]:
    """Formats that every one of `paths` can become, most useful first.

    With a mix of formats, one that some files already have still counts: for a
    JPG and a PNG, "JPG" converts the PNG and leaves the JPG alone.
    """
    if isinstance(paths, (str, Path)):
        paths = [paths]
    sources = {format_of(p) for p in paths}
    if not sources:
        return []
    common = set.intersection(*({s, *_routes(s)} for s in sources))
    if len(sources) == 1:
        common -= sources
    return sorted(common, key=_rank)


def supported_sources() -> list[str]:
    """Every file extension Konvert can read, including alternate spellings."""
    formats = {s for c in _usable() for s in c.sources}
    return sorted(formats | {alias for alias, fmt in ALIASES.items() if fmt in formats})


def free_path(path: Path) -> Path:
    """`path`, or `name (1)`, `name (2)`... if it is already taken."""
    candidate, n = path, 1
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        n += 1
    return candidate


def _free_folder(path: Path) -> Path:
    candidate, n = path, 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name} ({n})")
        n += 1
    return candidate


def _deliver(results: list[Path], name: str, target: str, folder: Path) -> Path:
    """Move finished files to their final place. Several files share a folder."""
    if not results:
        raise ConversionError("The conversion produced no file.")
    if len(results) == 1:
        final = free_path(folder / f"{name}.{target}")
        shutil.move(results[0], final)
        return final
    final = _free_folder(folder / f"{name} ({target.upper()})")
    final.mkdir()
    width = max(2, len(str(len(results))))
    for number, result in enumerate(results, 1):
        shutil.move(result, final / f"{name} - {number:0{width}}.{target}")
    return final


def _output_folder(source: Path, folder: Path | None) -> Path:
    folder = Path(folder) if folder else source.parent
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise ConversionError(f"Can't save to {folder}. Check that the folder still exists.") from error
    return folder


def _checked(path: Path) -> Path:
    path = Path(path).resolve()
    if not path.is_file():
        raise ConversionError(f"Can't find {path.name}.")
    return path


def convert(source: Path, target: str, folder: Path | None = None) -> Path:
    """Convert one file and return what was created.

    That is a file, or a folder when a PDF with several pages becomes images.
    Work happens in a temporary folder, so a failure never leaves half a file.
    """
    source, target = _checked(source), normalize(target)
    fmt = format_of(source)
    if fmt == target:
        raise ConversionError(f"{source.name} is already {target.upper()}.")
    route = _routes(fmt).get(target)
    if route is None:
        raise ConversionError(_no_route_message(fmt, target))

    try:
        destination = _output_folder(source, folder)
        with tempfile.TemporaryDirectory(prefix="konvert-") as tmp:
            current = [source]
            for step, (converter, step_target) in enumerate(route):
                step_folder = Path(tmp) / str(step)
                step_folder.mkdir()
                stop_if_cancelled()
                current = converter.run(current[0], step_folder, step_target)
            stop_if_cancelled()
            return _deliver(current, source.stem, target, destination)
    except ConversionError:
        raise
    except PermissionError as error:
        raise ConversionError(f"Windows blocked access to {source.name} or its folder.") from error
    except Exception as error:
        raise ConversionError(f"Couldn't convert {source.name}. The file may be damaged.") from error


def can_combine(paths: Sequence[Path], target: str) -> bool:
    from konvert.converters.images import IMAGE_SOURCES

    return normalize(target) == "pdf" and len(paths) > 1 and all(format_of(p) in IMAGE_SOURCES for p in paths)


def combine(sources: Sequence[Path], folder: Path | None = None) -> Path:
    """Put several images into one PDF, a page each, in the order given."""
    from konvert.converters.images import images_to_pdf

    sources = [_checked(p) for p in sources]
    if not can_combine(sources, "pdf"):
        raise ConversionError("Only images can be combined into one PDF.")
    try:
        destination = _output_folder(sources[0], folder)
        with tempfile.TemporaryDirectory(prefix="konvert-") as tmp:
            result = images_to_pdf(sources, Path(tmp) / "combined.pdf")
            stop_if_cancelled()
            return _deliver([result], f"{sources[0].stem} + {len(sources) - 1} more", "pdf", destination)
    except ConversionError:
        raise
    except PermissionError as error:
        raise ConversionError("Windows blocked access to one of the images or its folder.") from error
    except Exception as error:
        raise ConversionError("Couldn't combine these images. One may be damaged.") from error


def _no_route_message(source: str, target: str) -> str:
    from konvert.converters.office import OFFICE_SOURCES, office_hint

    if source in OFFICE_SOURCES or target in OFFICE_SOURCES:
        hint = office_hint()
        if hint:
            return hint
    if not source:
        return "This file has no extension, so Konvert can't tell what it is."
    return f"Konvert can't turn {source.upper()} into {target.upper()}."
