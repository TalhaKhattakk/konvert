"""Plain-language descriptions of formats, for people who don't know them."""

DESCRIPTIONS = {
    "pdf": "Looks the same everywhere. Best for sharing and printing.",
    "docx": "A Word document you can edit.",
    "jpg": "Small files that open anywhere. Best for photos.",
    "png": "Sharp, and keeps transparent backgrounds. Best for screenshots.",
    "webp": "Smaller than JPG. Best for websites.",
    "txt": "Just the words, with no formatting.",
    "gif": "Simple pictures and short animations, up to 256 colours.",
    "tiff": "Large, full-quality files for printing and archives.",
    "bmp": "An older, uncompressed format. Files are large.",
    "ico": "Icons for Windows apps and websites, up to 256 pixels.",
    "odt": "A document you can edit in LibreOffice or Google Docs.",
}

IMAGES = {"jpg", "png", "webp", "gif", "tiff", "bmp", "ico", "heic"}


def describe(target: str, sources: set[str]) -> str:
    if target in IMAGES and not sources & IMAGES:
        return "Each page becomes a picture. Several pages go in a folder."
    return DESCRIPTIONS.get(target, "")
