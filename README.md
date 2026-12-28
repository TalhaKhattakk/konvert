# Konvert

Select a file, press a shortcut, get another format. Everything happens on your
PC; no file is ever uploaded.

## Use it

Start `konvert-app`, then do any of these:

- Select files in Explorer and press **Ctrl+Alt+K**
- Drop files on the window, or click it to choose some
- Right-click a file and pick **Convert with Konvert** (on Windows 11 it is under
  *Show more options*). Turn this on in Settings, under General.

Closing the window leaves Konvert running by the clock so the shortcut keeps
working. Results are saved next to the original, and nothing is ever overwritten.

## Settings

Open them with the gear, **Ctrl+,** or the icon by the clock.

- **General:** light or dark, open at sign-in, right-click menu, reset
- **Shortcut:** change the keys, or turn the shortcut off
- **Saving:** next to the original or in one folder, and image quality
- **How It Works:** a short guide and answers to common questions
- **About:** version, and whether Microsoft Office or LibreOffice was found

## What it converts

| From | To |
|---|---|
| JPG, PNG, WEBP, GIF, TIFF, BMP, ICO, HEIC | Each other (except to HEIC), and PDF |
| Several images | One PDF |
| PDF | PNG, JPG, WEBP, TXT |
| PDF | DOCX, with Word (see below) |
| DOCX, DOC, RTF, ODT | PDF, DOCX, ODT, images, TXT |
| XLSX, XLS, ODS, PPTX, PPT, ODP | PDF, images, TXT |

Word, Excel and PowerPoint files need Microsoft Office or LibreOffice.

**PDF to DOCX** uses Word, which first shows a message saying it will convert your
PDF. Open any PDF in Word once and tick *Don't show this message again*; Konvert
then offers DOCX for PDFs.

## Command line

```
konvert photo.heic --to jpg
konvert a.png b.png --to pdf --combine
konvert slides.pdf --to jpg --quality best
konvert report.docx            # lists the formats it can become
```

## Develop

```
python -m venv .venv
.venv\Scripts\pip install -e .[dev]
.venv\Scripts\pytest -m "not office"   # quick
.venv\Scripts\pytest                   # also drives the real Office apps
```

- `konvert/engine.py` finds and runs conversions; it knows nothing about the window.
- `konvert/converters/` holds the converters. To add a format, write a function and
  mark it with `@register(sources, targets)`.
- `konvert/app/` is the window, hotkey, tray icon and right-click menu.
