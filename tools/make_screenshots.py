"""Makes the README pictures in docs/images from the real app, in light and dark.

Run it again after changing the design. Nothing appears on screen, and it uses
throwaway settings and made-up photos.
"""

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["QT_SCALE_FACTOR"] = "2"

from PIL import Image, ImageDraw, ImageFilter
from PySide6.QtCore import QPointF, QRectF, QSettings, Qt, QThreadPool
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

from konvert.app import context_menu, theme, windows
from konvert.app.preferences import Preferences
from konvert.app.settings_window import SettingsWindow
from konvert.app.updates import Updates
from konvert.app.widgets import draw_cross
from konvert.app.window import Window

IMAGES = Path(__file__).parent.parent / "docs" / "images"
TITLE_BAR, MARGIN, GAP, SCALE = 32, 28, 28, 2


def landscape(path: Path, sky: str, sun: str, hills: tuple[str, str]) -> Path:
    picture = Image.new("RGB", (900, 900), sky)
    draw = ImageDraw.Draw(picture)
    draw.ellipse((520, 180, 720, 380), fill=sun)
    draw.ellipse((-300, 480, 700, 1400), fill=hills[0])
    draw.ellipse((300, 580, 1400, 1500), fill=hills[1])
    picture.save(path)
    return path


def settle(app: QApplication, seconds: float = 0.4) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def framed(widget: QWidget) -> QImage:
    """The window as it looks on screen, title bar included."""
    colors, content = theme.current(), widget.grab().toImage()
    content.setDevicePixelRatio(1)
    width, height = content.width(), content.height() + TITLE_BAR * SCALE
    result = QImage(width, height, QImage.Format.Format_ARGB32)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(1, 1, width - 2, height - 2), 8 * SCALE, 8 * SCALE)
    painter.setClipPath(shape)
    painter.fillRect(result.rect(), colors.background)
    painter.drawImage(0, TITLE_BAR * SCALE, content)
    draw_cross(painter, QPointF(width - 23 * SCALE, 16 * SCALE), 10 * SCALE, colors.text, SCALE)
    painter.setClipping(False)
    painter.setPen(QPen(QColor(255, 255, 255, 45) if colors.dark else QColor(0, 0, 0, 35), 2))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(shape)
    painter.end()
    return result


def side_by_side(shots: list[QImage], output: Path) -> None:
    """Windows next to each other on a clear background, each with a soft shadow."""
    pictures = [
        Image.frombuffer("RGBA", (s.width(), s.height()), bytes(s.constBits()), "raw", "BGRA", s.bytesPerLine(), 1)
        for s in shots
    ]
    edge, gap = MARGIN * SCALE, GAP * SCALE
    size = (sum(p.width for p in pictures) + gap * (len(pictures) - 1) + edge * 2, pictures[0].height + edge * 2)
    shadow, windows_layer, x = Image.new("RGBA", size), Image.new("RGBA", size), edge
    for picture in pictures:
        shade = Image.new("RGBA", picture.size, (0, 0, 0, 0))
        shade.putalpha(picture.getchannel("A").point(lambda a: a // 4))
        shadow.paste(shade, (x, edge + 6 * SCALE))
        windows_layer.paste(picture, (x, edge))
        x += picture.width + gap
    Image.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(9 * SCALE)), windows_layer).save(output, optimize=True)
    print(output.name, f"{output.stat().st_size / 1000:.0f} KB")


def main(mode: str) -> None:
    app = QApplication([])
    app.setStyle("Fusion")
    theme.set_appearance(mode)
    IMAGES.mkdir(parents=True, exist_ok=True)
    # Show the same thing on every PC, whatever is really set up there.
    context_menu.installed = lambda: True
    windows.starts_at_sign_in = lambda: False
    hotkeys = {name: windows.Hotkey(lambda: None) for name in SettingsWindow.SHORTCUTS}
    for hotkey in hotkeys.values():
        hotkey.active, hotkey.release, hotkey.set = True, lambda: None, lambda _: True

    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        preferences = Preferences(QSettings(str(work / "settings.ini"), QSettings.Format.IniFormat))
        photos = [
            landscape(work / "Lake 1.jpg", "#BFE3FF", "#FFF3B0", ("#4F9D69", "#2F6F4F")),
            landscape(work / "Lake 2.png", "#FFB88A", "#FFE9C9", ("#A44A5B", "#5B2A4A")),
            landscape(work / "Lake 3.webp", "#2B3A67", "#F4F1DE", ("#3D5A80", "#1B263B")),
        ]
        window = Window(preferences)
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        window.show()
        settle(app)
        shots = [framed(window)]
        window.add_files(photos)
        QThreadPool.globalInstance().waitForDone(5000)
        settle(app)
        shots.append(framed(window))
        next(c for c in window.chip_group.buttons() if c.format == "png").click()
        window.action.click()
        while window.state != "done":
            settle(app, 0.05)
        settle(app)
        shots.append(framed(window))
        side_by_side(shots, IMAGES / f"window-{mode}.png")

        settings = SettingsWindow(preferences, hotkeys, Updates(), QIcon(str(context_menu.ICON)))
        settings.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        shots = []
        for page in ("shortcut", "help"):
            settings.show_page(page)
            settle(app)
            shots.append(framed(settings))
        side_by_side(shots, IMAGES / f"settings-{mode}.png")

    if mode == "light":
        QIcon(str(context_menu.ICON)).pixmap(128, 128).save(str(IMAGES / "icon.png"))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        main(sys.argv[1])
    else:
        import subprocess

        for running in [subprocess.Popen([sys.executable, __file__, mode]) for mode in ("light", "dark")]:
            if running.wait():
                raise SystemExit("A picture couldn't be made")
