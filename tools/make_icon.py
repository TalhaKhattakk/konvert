"""Draws konvert/assets/konvert.ico. Run it again after changing the design."""

import io
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen

SIZE = 256


def squircle(rect: QRectF, power: float = 5) -> QPainterPath:
    from math import copysign, cos, pi, sin

    path, steps = QPainterPath(), 360
    for i in range(steps + 1):
        c, s = cos(2 * pi * i / steps), sin(2 * pi * i / steps)
        point = rect.center() + QPointF(
            copysign(abs(c) ** (2 / power), c) * rect.width() / 2,
            copysign(abs(s) ** (2 / power), s) * rect.height() / 2,
        )
        path.lineTo(point) if i else path.moveTo(point)
    return path


def draw() -> QImage:
    image = QImage(SIZE, SIZE, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(0, 8, 0, SIZE - 8)
    gradient.setColorAt(0, QColor("#4FB2FF"))
    gradient.setColorAt(1, QColor("#0062E0"))
    painter.fillPath(squircle(QRectF(8, 8, SIZE - 16, SIZE - 16)), gradient)
    painter.setPen(QPen(QColor("white"), 19, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    for y, direction in ((100, 1), (156, -1)):
        tip = QPointF(128 + 58 * direction, y)
        painter.drawLine(QPointF(128 - 58 * direction, y), tip)
        painter.drawPolyline([tip + QPointF(-28 * direction, -28), tip, tip + QPointF(-28 * direction, 28)]
                             if direction == 1 else [tip + QPointF(28, -28), tip, tip + QPointF(28, 28)])
    painter.end()
    return image


if __name__ == "__main__":
    app = QGuiApplication([])
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    draw().save(buffer, "PNG")
    target = Path(__file__).parent.parent / "konvert" / "assets" / "konvert.ico"
    sizes = [(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)]
    Image.open(io.BytesIO(bytes(buffer.data()))).save(target, sizes=sizes)
    print(target)
