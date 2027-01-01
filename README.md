<div align="center">

<img src="docs/images/icon.png" width="96" alt="">

# Konvert

**Select a file, press a shortcut, get another format.**

A small, private file converter for Windows.<br>
Photos, PDFs, Word, Excel and PowerPoint, all converted on your own PC.

[![Latest release](https://img.shields.io/github/v/release/TalhaKhattakk/konvert?label=release&color=0071E3)](https://github.com/TalhaKhattakk/konvert/releases/latest)
[![Build](https://img.shields.io/github/actions/workflow/status/TalhaKhattakk/konvert/build.yml?branch=main&label=build)](https://github.com/TalhaKhattakk/konvert/actions/workflows/build.yml)
![Windows 10 and 11](https://img.shields.io/badge/Windows-10%20%7C%2011-0071E3)
![Python 3.11 or later](https://img.shields.io/badge/Python-3.11%2B-0071E3)

### [Download for Windows](https://github.com/TalhaKhattakk/konvert/releases/latest/download/Konvert-Setup.exe)

[Features](#features) · [Using Konvert](#using-konvert) · [Formats](#supported-formats) · [Questions](#questions) · [Development](#development)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/window-dark.png">
  <img src="docs/images/window-light.png" alt="Konvert in three steps: drop files on the window, pick a format, and get the converted files">
</picture>

</div>

## Features

- **Works from anywhere.** Select files in Explorer or on the desktop and press <kbd>Ctrl</kbd> <kbd>Alt</kbd> <kbd>K</kbd>. You can also drag and drop, or use the right-click menu.
- **One step when you repeat yourself.** Add <kbd>Shift</kbd> to the shortcut to convert straight away, to the format you chose last time.
- **Private.** Files are converted on your PC and never uploaded. No account, no ads, no tracking.
- **Safe.** Originals are never changed, and existing files are never overwritten.
- **Handles many files at once.** Convert a whole selection together, stop it whenever you like, or combine several images into one PDF.
- **Easy to understand.** You only see formats your files can become, each with a plain explanation of what it's good for.
- **Looks at home.** A clean window that follows your light or dark setting.

## Installation

1. Download [**Konvert-Setup.exe**](https://github.com/TalhaKhattakk/konvert/releases/latest/download/Konvert-Setup.exe).
2. Open it and follow the steps. It doesn't need an administrator password.
3. Press <kbd>Ctrl</kbd> <kbd>Alt</kbd> <kbd>K</kbd> with a file selected, or open Konvert from the Start menu.

> [!NOTE]
> Windows may say it protected your PC, because Konvert isn't code-signed yet. Choose **More info**, then **Run anyway**. Each [release](https://github.com/TalhaKhattakk/konvert/releases) lists a SHA-256 checksum, so you can check your download.

**You need** 64-bit Windows 10 (version 1809 or later) or Windows 11. Word, Excel and PowerPoint files also need Microsoft Office or [LibreOffice](https://www.libreoffice.org/), which is free.

**To remove Konvert,** uninstall it from Windows Settings like any other app. Its right-click menu entry goes too.

## Using Konvert

| To start | Do this |
|---|---|
| **With the shortcut** | Select files in Explorer or on the desktop, then press <kbd>Ctrl</kbd> <kbd>Alt</kbd> <kbd>K</kbd> |
| **Straight away** | Select files, then press <kbd>Ctrl</kbd> <kbd>Alt</kbd> <kbd>Shift</kbd> <kbd>K</kbd>. They become the format you last chose for that kind of file, without opening the window |
| **By dragging** | Drop files on the window, or click it to choose them |
| **By right-clicking** | Choose **Convert with Konvert**. On Windows 11 it's under **Show more options** |

Then pick a format and press **Convert**. New files are saved next to the originals, unless you choose another folder in Settings.

Closing the window leaves Konvert running by the clock, so the shortcut keeps working. To quit, right-click its icon there.

### Settings

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/settings-dark.png">
  <img src="docs/images/settings-light.png" alt="The Shortcut and How It Works pages in Konvert's settings">
</picture>

Open them with the gear, or press <kbd>Ctrl</kbd> <kbd>,</kbd>.

| Page | What you can do |
|---|---|
| **General** | Choose light or dark, open Konvert when you sign in, and turn the right-click menu or PDF to Word on or off |
| **Shortcut** | Change the keys of both shortcuts, or turn them off |
| **Saving** | Save next to the original or in one folder, and set the image quality |
| **How It Works** | Read a short guide and answers to common questions |
| **About** | See the version, look for a newer one, and check whether Office or LibreOffice was found |

## Supported formats

| From | To |
|---|---|
| **Images:** JPG, PNG, WEBP, GIF, TIFF, BMP, ICO | Each other, and PDF |
| **iPhone photos:** HEIC | JPG, PNG, WEBP, GIF, TIFF, BMP, ICO, PDF |
| **Several images** | One PDF, a page each |
| **PDF** | JPG, PNG or WEBP (a picture of each page), TXT, and [DOCX](#how-do-i-turn-a-pdf-into-word) |
| **Word:** DOCX, DOC, RTF, ODT | PDF, DOCX, ODT, TXT, JPG, PNG, WEBP |
| **Excel:** XLSX, XLS, ODS | PDF, TXT, JPG, PNG, WEBP |
| **PowerPoint:** PPTX, PPT, ODP | PDF, TXT, JPG, PNG, WEBP |

## Questions

#### Are my files uploaded anywhere?

No. Konvert does all the work on your PC and works without an internet connection. The only time it goes online is to ask GitHub whether there's a new version, and only if you turn that on.

#### How do I turn a PDF into Word?

Open **Settings**, then **General**, and turn on **Turn PDFs into Word documents**. It needs Microsoft Word 2013 or later. Simple pages come out best, and complicated layouts may shift.

It's off at first because Word shows a message whenever it opens a PDF, and Konvert has to switch that message off. That also applies when you open PDFs in Word yourself. Turning it off, or uninstalling Konvert, brings the message back.

#### Why does it say my PDF has no text?

It's probably a scan, which is a picture of a page. Konvert can't read words in pictures yet.

#### The shortcut doesn't work. What can I do?

Another app may be using the same keys. Open **Settings**, then **Shortcut**: Konvert tells you if that's the case, and you can choose different keys. Konvert also has to be running, so consider turning on **Open when I sign in**.

#### Something else went wrong

[Open an issue](https://github.com/TalhaKhattakk/konvert/issues) and say which format you converted from and to, and what message you saw.

## Command line

Install Konvert with Python, as described in [Development](#development), to use it in a terminal or script:

```powershell
konvert photo.heic --to jpg
konvert a.png b.png --to pdf --combine
konvert slides.pdf --to jpg --quality best
konvert report.docx --to pdf --out C:\Converted
konvert report.docx    # Lists the formats it can become
```

## Development

You need Windows and Python 3.11 or later.

```powershell
git clone https://github.com/TalhaKhattakk/konvert.git
cd konvert
python -m venv .venv
.venv\Scripts\activate
pip install -e .[dev]
konvert-app
```

If PowerShell blocks `activate`, run `Set-ExecutionPolicy -Scope Process Bypass` first. It only affects that window.

### Tests

```powershell
pytest -m "not office"    # Quick
pytest                    # Also drives the real Word, Excel and PowerPoint
```

### How it's built

The engine knows nothing about how it was started. Each converter says which formats it reads and writes, and the engine finds the shortest route between two formats, such as DOCX to PDF to PNG.

| Path | What's there |
|---|---|
| [`konvert/engine.py`](konvert/engine.py) | Finds and runs conversions, and saves the results safely |
| [`konvert/converters/`](konvert/converters) | One file for each kind of format |
| [`konvert/app/`](konvert/app) | The window, settings, shortcut, tray icon and right-click menu |
| [`installer/`](installer) | The Windows installer |
| [`tools/`](tools) | Scripts that build the app, its icon and these screenshots |

To add a format, write a function that saves its results in `folder`, and register it:

```python
@register({"svg"}, {"png"})
def svg_to_png(source: Path, folder: Path, target: str) -> list[Path]:
    ...
```

Import its file in [`konvert/converters/__init__.py`](konvert/converters/__init__.py), and the window and command line both offer it. For a new input format, turn the right-click menu off and on again to add it there.

### Building the installer

Install [Inno Setup 6](https://jrsoftware.org/isinfo.php), then run:

```powershell
pip install -e .[build]
python tools\build.py
```

This makes `dist\Konvert-Setup.exe`.

### Releasing a new version

1. Change `__version__` in [`konvert/__init__.py`](konvert/__init__.py) and commit it.
2. Push a tag with the same number, such as `v0.2.0`.

GitHub then tests it, builds the installer on a clean PC and publishes the release.

## Built with

[Qt for Python](https://doc.qt.io/qtforpython-6/), [Pillow](https://python-pillow.org/), [pi-heif](https://github.com/bigcat88/pillow_heif), [pypdfium2](https://github.com/pypdfium2-team/pypdfium2), [img2pdf](https://gitlab.mister-muffin.de/josch/img2pdf) and [python-docx](https://github.com/python-openxml/python-docx). Their licences are in the `licenses` folder of the installed app.
