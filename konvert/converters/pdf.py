"""PDF to images, and PDF to text."""

from __future__ import annotations

from pathlib import Path

import pypdfium2 as pdfium

from konvert.engine import ConversionError, quality, register, stop_if_cancelled

_MAX_SIDE_PX = 10_000  # Keeps a poster-sized page from exhausting memory.


def _open(path: Path) -> pdfium.PdfDocument:
    try:
        return pdfium.PdfDocument(path)
    except pdfium.PdfiumError as error:
        if "password" in str(error).lower():
            raise ConversionError(f"{path.name} is password protected.") from error
        raise ConversionError(f"{path.name} isn't a PDF Konvert can read.") from error


@register({"pdf"}, {"png", "jpg", "webp"}, chain=False)
def pdf_to_images(source: Path, folder: Path, target: str) -> list[Path]:
    options = {} if target == "png" else {"quality": quality.get().compression}
    results = []
    with _open(source) as document:
        for number, page in enumerate(document, 1):
            stop_if_cancelled()
            scale = min(quality.get().dpi / 72, _MAX_SIDE_PX / max(page.get_size()))
            output = folder / f"{number}.{target}"
            page.render(scale=scale).to_pil().convert("RGB").save(output, **options)
            page.close()
            results.append(output)
    return results


@register({"pdf"}, {"txt"}, chain=False)
def pdf_to_text(source: Path, folder: Path, target: str) -> list[Path]:
    with _open(source) as document:
        pages = [page.get_textpage().get_text_bounded().strip() for page in document]
    text = "\n\n".join(p for p in pages if p).replace("\r\n", "\n")
    if not text:
        raise ConversionError(f"{source.name} has no text in it. It's probably a scan.")
    output = folder / "text.txt"
    output.write_text(text + "\n", encoding="utf-8")
    return [output]
