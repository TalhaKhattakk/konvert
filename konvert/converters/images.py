"""Image to image, and image to PDF."""

from __future__ import annotations

import io
from collections.abc import Sequence
from pathlib import Path

import img2pdf
from PIL import Image, ImageOps, ImageSequence, UnidentifiedImageError
from pi_heif import register_heif_opener  # Reads HEIC only, so it needs no GPL encoder.

from konvert.engine import ConversionError, format_of, quality, register, stop_if_cancelled

register_heif_opener()

IMAGE_TARGETS = {"jpg", "png", "webp", "bmp", "gif", "tiff", "ico"}
IMAGE_SOURCES = IMAGE_TARGETS | {"heic"}

_PILLOW_NAMES = {"jpg": "JPEG", "tiff": "TIFF"}
_SAVE_OPTIONS = {
    "jpg": {"optimize": True},
    "png": {"optimize": True},
    "tiff": {"compression": "tiff_lzw"},
}
_ADJUSTABLE = {"jpg", "webp"}
_ANIMATED = {"gif", "webp"}
_KEEPS_EXIF = {"jpg", "png", "webp"}
_LONG_EDGE_POINTS = 842  # The long side of an A4 page.


def _open(path: Path) -> Image.Image:
    try:
        return Image.open(path)
    except UnidentifiedImageError as error:
        raise ConversionError(f"{path.name} isn't an image Konvert can read.") from error


def _has_alpha(image: Image.Image) -> bool:
    return image.mode in {"RGBA", "LA", "PA"} or "transparency" in image.info


def _eight_bit(image: Image.Image) -> Image.Image:
    """Scale 16-bit greyscale down. Pillow's own convert() clips it to white."""
    if image.mode.startswith("I;16"):
        return image.convert("I").point(lambda v: v / 256).convert("L")
    return image


def _flatten(image: Image.Image) -> Image.Image:
    """Plain RGB or greyscale, with transparent areas turned white."""
    image = _eight_bit(image)
    if _has_alpha(image):
        rgba = image.convert("RGBA")
        white = Image.new("RGB", rgba.size, "white")
        white.paste(rgba, mask=rgba.getchannel("A"))
        return white
    return image if image.mode in {"RGB", "L"} else image.convert("RGB")


def _prepare(image: Image.Image, target: str) -> Image.Image:
    if target in {"jpg", "bmp"}:
        return _flatten(image)
    image = _eight_bit(image)
    if target == "ico":
        # Icons are square and at most 256 px, so centre the picture on a clear square.
        image = image.convert("RGBA")
        image.thumbnail((256, 256), Image.Resampling.LANCZOS)
        side = max(image.size)
        square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        square.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
        return square
    if image.mode in {"RGB", "RGBA", "L"}:
        return image
    return image.convert("RGBA" if _has_alpha(image) else "RGB")


@register(IMAGE_SOURCES, IMAGE_TARGETS)
def convert_image(source: Path, folder: Path, target: str) -> list[Path]:
    output = folder / f"image.{target}"
    pillow_name = _PILLOW_NAMES.get(target, target.upper())
    options = dict(_SAVE_OPTIONS.get(target, {}))
    if target in _ADJUSTABLE:
        options["quality"] = quality.get().compression

    with _open(source) as image:
        if target in _ANIMATED and getattr(image, "n_frames", 1) > 1 and format_of(source) in _ANIMATED:
            frames, durations = [], []
            for frame in ImageSequence.Iterator(image):
                frames.append(frame.convert("RGBA"))
                durations.append(frame.info.get("duration", 100))
            frames[0].save(
                output, pillow_name, save_all=True, append_images=frames[1:],
                duration=durations, loop=image.info.get("loop", 0), **options,
            )
            return [output]

        profile = image.info.get("icc_profile")
        upright = ImageOps.exif_transpose(image)
        exif = upright.getexif()
        ready = _prepare(upright, target)
        # A CMYK or greyscale profile would describe the wrong colours after a change of mode.
        if profile and target != "ico" and ready.mode[:3] == upright.mode[:3]:
            options["icc_profile"] = profile
        if exif and target in _KEEPS_EXIF and format_of(source) != "tiff":
            options["exif"] = exif
        ready.save(output, pillow_name, **options)
    return [output]


def _page_layout(width_px: int, height_px: int, _dpi):
    """A page shaped like the picture, no larger than A4."""
    scale = min(_LONG_EDGE_POINTS / max(width_px, height_px), 0.75)  # 0.75 pt per px is 96 dpi.
    page = (max(width_px * scale, 3), max(height_px * scale, 3))
    return (*page, *page)


def _pdf_pages(source: Path) -> list[bytes]:
    """The picture as JPEG or PNG data that can go into a PDF unchanged."""
    with _open(source) as image:
        orientation = image.getexif().get(0x0112, 1)
        if image.format == "JPEG" and image.mode in {"RGB", "L"} and orientation in (0, 1):
            return [source.read_bytes()]  # Already ideal: embed it with no quality loss.

        photo = format_of(source) in {"jpg", "heic", "webp"}
        frames = ImageSequence.Iterator(image) if format_of(source) == "tiff" else [image]
        pages = []
        for frame in frames:
            page, buffer = _flatten(ImageOps.exif_transpose(frame)), io.BytesIO()
            if photo:
                page.save(buffer, "JPEG", quality=95)
            else:
                page.save(buffer, "PNG")
            pages.append(buffer.getvalue())
        return pages


def images_to_pdf(sources: Sequence[Path], output: Path) -> Path:
    pages = []
    for source in sources:
        stop_if_cancelled()
        pages += _pdf_pages(source)
    output.write_bytes(img2pdf.convert(pages, layout_fun=_page_layout))
    return output


@register(IMAGE_SOURCES, {"pdf"}, chain=False)
def image_to_pdf(source: Path, folder: Path, target: str) -> list[Path]:
    return [images_to_pdf([source], folder / "image.pdf")]
