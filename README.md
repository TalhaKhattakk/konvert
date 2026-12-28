# Konvert

Select a file, press a shortcut, get another format. Everything happens on your
PC; no file is ever uploaded.

## Download

**[Download Konvert for Windows](https://github.com/TalhaKhattakk/konvert/releases/latest/download/Konvert-Setup.exe)**
and open it. It needs 64-bit Windows 10 (1809 or later) or Windows 11, and no
administrator password.

Windows may say it protected your PC, because Konvert isn't code-signed yet. Choose
**More info**, then **Run anyway**. To remove Konvert, uninstall it from Windows
Settings like any other app.

## Use it

Open Konvert, then do any of these:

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

For this, install Konvert with Python (see Develop).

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

Start the app with `konvert-app`.

To build the installer, get [Inno Setup 6](https://jrsoftware.org/isinfo.php), then:

```
.venv\Scripts\pip install -e .[build]
.venv\Scripts\python tools\build.py
```

To publish a new version, change `__version__` in `konvert/__init__.py`, commit, and
push a tag with the same number, such as `v0.2.0`. GitHub builds and releases it.

- `konvert/engine.py` finds and runs conversions; it knows nothing about the window.
- `konvert/converters/` holds the converters. To add a format, write a function and
  mark it with `@register(sources, targets)`.
- `konvert/app/` is the window, hotkey, tray icon and right-click menu.
