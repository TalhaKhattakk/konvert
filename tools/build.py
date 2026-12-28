"""Builds dist/Konvert (the app) and dist/Konvert-Setup.exe (its installer).

Needs `pip install -e .[build]` and Inno Setup 6 (https://jrsoftware.org/isinfo.php).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from konvert import __version__  # noqa: E402

APP = ROOT / "dist" / "Konvert"

# Everything that ends up inside the app, for its licence files.
SHIPPED = [
    "pillow", "pi-heif", "pypdfium2", "img2pdf", "pikepdf", "python-docx", "lxml", "typing-extensions",
    "PySide6-Essentials", "shiboken6", "pywin32", "pyinstaller", "packaging",
]
# Parts of Qt that PyInstaller brings along and Konvert never uses.
UNUSED = ["opengl32sw.dll", "Qt6Pdf.dll", "Qt6Qml*.dll", "Qt6Quick*.dll", "Qt6VirtualKeyboard.dll", "translations"]

VERSION_INFO = """VSVersionInfo(
  ffi=FixedFileInfo(filevers=({numbers}, 0), prodvers=({numbers}, 0)),
  kids=[
    StringFileInfo([StringTable("040904B0", [
      StringStruct("FileDescription", "Konvert"), StringStruct("ProductName", "Konvert"),
      StringStruct("CompanyName", "Talha Khattak"), StringStruct("OriginalFilename", "Konvert.exe"),
      StringStruct("FileVersion", "{version}"), StringStruct("ProductVersion", "{version}")])]),
    VarFileInfo([VarStruct("Translation", [1033, 1200])])
  ])
"""


def build_app() -> None:
    work = ROOT / "build"
    work.mkdir(exist_ok=True)
    info = work / "version.txt"
    info.write_text(VERSION_INFO.format(numbers=__version__.replace(".", ", "), version=__version__), "utf-8")
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
         "--windowed", "--noupx", "--name", "Konvert",
         "--icon", str(ROOT / "konvert/assets/konvert.ico"),
         "--add-data", f"{ROOT / 'konvert/assets'}{os.pathsep}konvert/assets",
         "--version-file", str(info),
         "--exclude-module", "tkinter", "--exclude-module", "numpy",
         "--distpath", str(ROOT / "dist"), "--workpath", str(work), "--specpath", str(work),
         str(ROOT / "installer/start.py")],
        check=True, cwd=ROOT,
    )
    for pattern in UNUSED:
        for path in (APP / "_internal/PySide6").glob(pattern):
            shutil.rmtree(path) if path.is_dir() else path.unlink()


def add_licenses() -> None:
    folder = APP / "licenses"
    for name in SHIPPED:
        package = distribution(name)
        files = [f for f in package.files or [] if ".dist-info" in str(f)
                 and any(word in str(f).lower() for word in ("licen", "copying", "notice"))]
        if not files:
            raise SystemExit(f"{name} has no licence file")
        for file in files:
            # Long nested paths would break the installer, so flatten them.
            parts = [p for p in file.parts[1:] if p.lower() != "licenses"]
            target = folder / name / "-".join(parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(package.locate_file(file), target)
    python = Path(sys.base_prefix) / "LICENSE.txt"
    (folder / "python").mkdir()
    shutil.copy(python, folder / "python")
    # Qt's packages only point to the LGPL, so include its text. img2pdf and pikepdf carry it.
    shutil.copy(distribution("img2pdf").locate_file(
        next(f for f in distribution("img2pdf").files if f.name == "LICENSE")), folder / "LGPL-3.0.txt")
    shutil.copy(distribution("pikepdf").locate_file(
        next(f for f in distribution("pikepdf").files if f.name == "GPL-3.0.txt")), folder / "GPL-3.0.txt")
    (folder / "README.txt").write_text(
        "Konvert is built with the open-source software in these folders.\n\n"
        "Qt and PySide6 are used under the LGPL 3 (LGPL-3.0.txt, which builds on GPL-3.0.txt).\n"
        "Their source code is at https://download.qt.io/official_releases/QtForPython/ and\n"
        "https://download.qt.io/official_releases/qt/. libheif and libde265 are also LGPL 3:\n"
        "https://github.com/strukturag. All of them are separate DLL files in _internal,\n"
        "so you can replace them with your own versions.\n", "utf-8")


def find_inno() -> str:
    for base in ("LOCALAPPDATA", "ProgramFiles(x86)", "ProgramFiles"):
        root = Path(os.environ.get(base, ""), "Programs" if base == "LOCALAPPDATA" else "")
        if (compiler := root / "Inno Setup 6" / "ISCC.exe").exists():
            return str(compiler)
    raise SystemExit("Inno Setup 6 isn't installed. Get it from https://jrsoftware.org/isinfo.php")


def build_installer() -> None:
    subprocess.run([find_inno(), "/Qp", f"/DVersion={__version__}", str(ROOT / "installer/konvert.iss")], check=True)


if __name__ == "__main__":
    build_app()
    add_licenses()
    build_installer()
    setup = ROOT / "dist" / "Konvert-Setup.exe"
    print(f"{setup} ({setup.stat().st_size / 1e6:.0f} MB)")
