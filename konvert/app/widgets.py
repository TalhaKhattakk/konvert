"""The handful of hand-drawn controls Konvert is made of."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import (
    Property, QEasingCurve, QEvent, QObject, QPointF, QPropertyAnimation, QRectF, QRunnable, QSize, Qt, QTimer, Signal,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QHBoxLayout, QSizePolicy, QWidget

from konvert.app import theme
from konvert.app.windows import KEYS
from konvert.engine import format_of


def painter_for(widget: QWidget) -> QPainter:
    painter = QPainter(widget)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    return painter


def blend(a: QColor, b: QColor, amount: float) -> QColor:
    mix = lambda x, y: round(x + (y - x) * amount)  # noqa: E731
    return QColor(mix(a.red(), b.red()), mix(a.green(), b.green()), mix(a.blue(), b.blue()), mix(a.alpha(), b.alpha()))


def draw_check(painter: QPainter, center: QPointF, size: float, color: QColor, width: float = 2) -> None:
    painter.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    x, y = center.x(), center.y()
    painter.drawPolyline([
        QPointF(x - size * 0.5, y + size * 0.02),
        QPointF(x - size * 0.14, y + size * 0.38),
        QPointF(x + size * 0.5, y - size * 0.36),
    ])


def draw_cross(painter: QPainter, center: QPointF, size: float, color: QColor, width: float = 1.6) -> None:
    painter.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    half = size / 2
    painter.drawLine(center + QPointF(-half, -half), center + QPointF(half, half))
    painter.drawLine(center + QPointF(-half, half), center + QPointF(half, -half))


class Control(QAbstractButton):
    """A button with a soft hover fade and a focus ring for keyboard users only."""

    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setText(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._hover = 0.0
        self._ring = False
        self._fade = QPropertyAnimation(self, b"hover", self)
        self._fade.setDuration(140)

    def _get_hover(self) -> float:
        return self._hover

    def _set_hover(self, value: float) -> None:
        self._hover = value
        self.update()

    hover = Property(float, _get_hover, _set_hover)

    def _fade_to(self, value: float) -> None:
        self._fade.stop()
        self._fade.setEndValue(value)
        self._fade.start()

    def enterEvent(self, event):
        self._fade_to(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._fade_to(0.0)
        super().leaveEvent(event)

    def focusInEvent(self, event):
        self._ring = event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        self._ring = False
        super().focusOutEvent(event)
        self.update()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def draw_ring(self, painter: QPainter, rect: QRectF, radius: float) -> None:
        if self._ring:
            painter.setPen(QPen(theme.current().link, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), radius, radius)


class PrimaryButton(Control):
    """The one blue button. It fills up like a progress bar while converting."""

    def __init__(self, parent=None):
        super().__init__("", parent)
        self.setFixedHeight(48)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._progress: float | None = None
        self._slide = QPropertyAnimation(self, b"progress", self)
        self._slide.setDuration(350)
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_progress(self) -> float:
        return self._progress or 0.0

    def _set_progress(self, value: float) -> None:
        if self._progress is not None:
            self._progress = value
            self.update()

    progress = Property(float, _get_progress, _set_progress)

    def start_progress(self) -> None:
        self._progress = 0.0
        self.update()

    def slide_to(self, value: float) -> None:
        self._slide.stop()
        self._slide.setEndValue(value)
        self._slide.start()

    def stop_progress(self) -> None:
        self._slide.stop()
        self._progress = None
        self.update()

    def paintEvent(self, _event):
        colors, painter, rect = theme.current(), painter_for(self), QRectF(self.rect())
        shape = QPainterPath()
        shape.addRoundedRect(rect, 13, 13)
        painter.setPen(Qt.PenStyle.NoPen)
        if self._progress is not None:
            painter.fillPath(shape, colors.fill)
            painter.save()
            painter.setClipRect(QRectF(0, 0, rect.width() * self._progress, rect.height()))
            painter.fillPath(shape, colors.accent)
            painter.restore()
            text = blend(colors.text, QColor("white"), min(1.0, max(0.0, (self._progress - 0.35) * 5)))
        elif not self.isEnabled():
            painter.fillPath(shape, colors.fill)
            text = colors.secondary
        else:
            color = blend(colors.accent, colors.accent_hover, self._hover)
            painter.fillPath(shape, color.darker(112) if self.isDown() else color)
            text = QColor("white")
        painter.setPen(text)
        painter.setFont(theme.font(15, QFont.Weight.DemiBold))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())
        self.draw_ring(painter, rect, 12)


class LinkButton(Control):
    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setFont(theme.font(14))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 16, 30)

    def paintEvent(self, _event):
        painter, color = painter_for(self), QColor(theme.current().link)
        color.setAlphaF(0.6 if self.isDown() else 1 - 0.2 * self._hover)
        painter.setPen(color)
        painter.setFont(self.font())
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())
        self.draw_ring(painter, QRectF(self.rect()), 7)


class FormatChip(Control):
    def __init__(self, fmt: str, parent=None):
        super().__init__(fmt.upper(), parent)
        self.format = fmt
        self.setCheckable(True)
        self.setFixedHeight(40)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(f"Convert to {fmt.upper()}")

    def paintEvent(self, _event):
        colors, painter, rect = theme.current(), painter_for(self), QRectF(self.rect())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colors.accent if self.isChecked() else blend(colors.fill, colors.fill_hover, self._hover))
        painter.drawRoundedRect(rect, 11, 11)
        painter.setPen(QColor("white") if self.isChecked() else colors.text)
        painter.setFont(theme.font(13, QFont.Weight.DemiBold))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())
        self.draw_ring(painter, rect.adjusted(-0.5, -0.5, 0.5, 0.5), 11)


class Toggle(Control):
    """An iOS-style switch."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setCheckable(True)
        self.setFixedSize(44, 26)
        self._knob = 0.0
        self._move = QPropertyAnimation(self, b"knob", self)
        self._move.setDuration(180)
        self._move.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.toggled.connect(self._animate)

    def _get_knob(self) -> float:
        return self._knob

    def _set_knob(self, value: float) -> None:
        self._knob = value
        self.update()

    knob = Property(float, _get_knob, _set_knob)

    def _animate(self, on: bool) -> None:
        self._move.stop()
        self._move.setEndValue(1.0 if on else 0.0)
        self._move.start()

    def draw_switch(self, painter: QPainter, x: float, y: float) -> None:
        colors = theme.current()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(blend(colors.fill_hover, colors.success, self._knob))
        painter.drawRoundedRect(QRectF(x, y, 44, 26), 13, 13)
        painter.setBrush(QColor("white"))
        painter.drawEllipse(QRectF(x + 2 + 18 * self._knob, y + 2, 22, 22))

    def paintEvent(self, _event):
        painter = painter_for(self)
        self.draw_switch(painter, 0, 0)
        self.draw_ring(painter, QRectF(self.rect()), 12)


class Switch(Toggle):
    """A whole row with a label and a switch. Click anywhere on it."""

    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)
        self.setFixedHeight(48)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _event):
        colors, painter, rect = theme.current(), painter_for(self), QRectF(self.rect())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colors.card)
        painter.drawRoundedRect(rect, 14, 14)
        painter.setPen(colors.text)
        painter.setFont(theme.font(14))
        painter.drawText(rect.adjusted(16, 0, -70, 0), Qt.AlignmentFlag.AlignVCenter, self.text())
        self.draw_switch(painter, rect.right() - 58, rect.center().y() - 13)
        self.draw_ring(painter, rect, 13)


class SoftButton(Control):
    """A quiet grey button for secondary actions."""

    def __init__(self, text: str = "", height: int = 30, parent=None):
        super().__init__(text, parent)
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(QFontMetrics(theme.font(13, QFont.Weight.DemiBold)).horizontalAdvance(self.text()) + 28, 30)

    def paintEvent(self, _event):
        colors, painter, rect = theme.current(), painter_for(self), QRectF(self.rect())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(blend(colors.fill, colors.fill_hover, 1.0 if self.isDown() else self._hover))
        radius = 13 if self.height() > 40 else 8
        painter.drawRoundedRect(rect, radius, radius)
        painter.setPen(colors.text if self.isEnabled() else colors.secondary)
        painter.setFont(theme.font(15 if self.height() > 40 else 13, QFont.Weight.DemiBold))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())
        self.draw_ring(painter, rect, radius - 1)


class IconButton(Control):
    def __init__(self, glyph: str, name: str, parent=None):
        super().__init__("", parent)
        self._glyph = glyph
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setFixedSize(34, 34)

    def paintEvent(self, _event):
        colors, painter, rect = theme.current(), painter_for(self), QRectF(self.rect())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(blend(QColor(118, 118, 128, 0), colors.fill, self._hover))
        painter.drawRoundedRect(rect, 10, 10)
        painter.setPen(blend(colors.secondary, colors.text, self._hover))
        painter.setFont(theme.icon_font(17))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._glyph)
        self.draw_ring(painter, rect, 9)


class _Segment(Control):
    def __init__(self, text: str, value: str):
        super().__init__(text)
        self.value = value
        self.setCheckable(True)
        self.setFixedHeight(28)
        width = QFontMetrics(theme.font(13, QFont.Weight.DemiBold)).horizontalAdvance(text)
        self.setFixedWidth(width + 26)

    def paintEvent(self, _event):
        colors, painter, rect = theme.current(), painter_for(self), QRectF(self.rect())
        if self.isChecked():
            painter.setPen(QPen(colors.separator, 1))
            painter.setBrush(QColor("#636366") if colors.dark else QColor("white"))
            painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 7, 7)
        painter.setPen(colors.text)
        painter.setFont(theme.font(13, QFont.Weight.DemiBold if self.isChecked() else QFont.Weight.Normal))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())
        self.draw_ring(painter, rect, 6)


class Segmented(QWidget):
    """Pick one of a few options, all in view."""

    picked = Signal(str)

    def __init__(self, options: dict[str, str], parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(0)
        self._group = QButtonGroup(self)
        for value, text in options.items():
            segment = _Segment(text, value)
            layout.addWidget(segment)
            self._group.addButton(segment)
        self._group.buttonClicked.connect(lambda segment: self.picked.emit(segment.value))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def choose(self, value: str) -> None:
        for segment in self._group.buttons():
            segment.setChecked(segment.value == value)

    def paintEvent(self, _event):
        painter = painter_for(self)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.current().fill)
        painter.drawRoundedRect(QRectF(self.rect()), 9, 9)


def _cap_widths(shortcut: str) -> list[int]:
    metrics = QFontMetrics(theme.font(12, QFont.Weight.DemiBold))
    return [max(26, metrics.horizontalAdvance(key) + 16) for key in shortcut.split("+")]


def draw_keys(painter: QPainter, x: float, y: float, shortcut: str) -> None:
    colors = theme.current()
    painter.setFont(theme.font(12, QFont.Weight.DemiBold))
    for key, width in zip(shortcut.split("+"), _cap_widths(shortcut)):
        painter.setPen(QPen(colors.separator, 1))
        painter.setBrush(colors.fill)
        painter.drawRoundedRect(QRectF(x + 0.5, y + 0.5, width - 1, 25), 6, 6)
        painter.setPen(colors.text)
        painter.drawText(QRectF(x, y, width, 26), Qt.AlignmentFlag.AlignCenter, key)
        x += width + 5


def keys_width(shortcut: str) -> int:
    widths = _cap_widths(shortcut)
    return sum(widths) + 5 * (len(widths) - 1)


class KeyCaps(QWidget):
    """A shortcut drawn as little keys."""

    def __init__(self, shortcut: str = "Ctrl+Alt+K", parent=None):
        super().__init__(parent)
        self.set_shortcut(shortcut)

    def set_shortcut(self, shortcut: str) -> None:
        self._shortcut = shortcut
        self.setAccessibleName(shortcut)
        self.setFixedSize(keys_width(shortcut), 26)
        self.update()

    def paintEvent(self, _event):
        draw_keys(painter_for(self), 0, 0, self._shortcut)


class ShortcutRecorder(Control):
    """Click it, press the keys you want, done."""

    recording = Signal(bool)
    recorded = Signal(str)
    problem = Signal(str)

    def __init__(self, parent=None):
        super().__init__("", parent)
        self.setFixedSize(210, 40)
        self.setCheckable(True)
        self._shortcut = ""
        self.toggled.connect(self._toggled)

    def set_shortcut(self, shortcut: str) -> None:
        self._shortcut = shortcut
        self.setAccessibleName(f"Shortcut, {shortcut}. Click to change it.")
        self.update()

    def _toggled(self, on: bool) -> None:
        self.recording.emit(on)
        self.update()

    def event(self, event):
        # Claim every key while recording, so Esc or Tab don't act on the window.
        if self.isChecked() and event.type() == QEvent.Type.ShortcutOverride:
            event.accept()
            return True
        if self.isChecked() and event.type() == QEvent.Type.KeyPress:
            self.keyPressEvent(event)
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        if not self.isChecked():
            super().keyPressEvent(event)
            return
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.setChecked(False)
            return
        if key in (Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_AltGr, Qt.Key.Key_Shift, Qt.Key.Key_Meta):
            return
        held = event.modifiers()
        names = [
            name for name, flag in (
                ("Ctrl", Qt.KeyboardModifier.ControlModifier),
                ("Alt", Qt.KeyboardModifier.AltModifier),
                ("Shift", Qt.KeyboardModifier.ShiftModifier),
            ) if held & flag
        ]
        code = event.nativeVirtualKey()
        name = next((name for name, value in KEYS.items() if value == code), None)
        if name is None:
            self.problem.emit("That key can't be used. Try a letter, a number or an F key.")
        elif len(names) < 2:
            self.problem.emit("Hold two of Ctrl, Alt and Shift, then press another key.")
        else:
            shortcut = "+".join([*names, name])
            self.setChecked(False)
            self.recorded.emit(shortcut)

    def focusOutEvent(self, event):
        self.setChecked(False)
        super().focusOutEvent(event)

    def paintEvent(self, _event):
        colors, painter, rect = theme.current(), painter_for(self), QRectF(self.rect())
        on = self.isChecked()
        painter.setPen(QPen(colors.link, 2) if on else Qt.PenStyle.NoPen)
        painter.setBrush(blend(colors.fill, colors.fill_hover, self._hover * 0.6))
        painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 10, 10)
        if on:
            painter.setPen(colors.link)
            painter.setFont(theme.font(13, QFont.Weight.DemiBold))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "Press the new keys")
        else:
            draw_keys(painter, (rect.width() - keys_width(self._shortcut)) / 2, 7, self._shortcut)
            self.draw_ring(painter, rect, 9)


class SidebarItem(Control):
    def __init__(self, glyph: str, text: str, color: str, parent=None):
        super().__init__(text, parent)
        self._glyph, self._color = glyph, QColor(color)
        self.setCheckable(True)
        self.setFixedHeight(38)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _event):
        colors, painter, rect = theme.current(), painter_for(self), QRectF(self.rect())
        painter.setPen(Qt.PenStyle.NoPen)
        clear = QColor(118, 118, 128, 0)
        painter.setBrush(colors.accent if self.isChecked() else blend(clear, colors.fill, self._hover))
        painter.drawRoundedRect(rect, 10, 10)
        tile = QRectF(8, rect.center().y() - 11.5, 23, 23)
        painter.setBrush(self._color)
        painter.drawRoundedRect(tile, 6, 6)
        painter.setPen(QColor("white"))
        painter.setFont(theme.icon_font(13))
        painter.drawText(tile, Qt.AlignmentFlag.AlignCenter, self._glyph)
        painter.setPen(QColor("white") if self.isChecked() else colors.text)
        painter.setFont(theme.font(14))
        painter.drawText(rect.adjusted(40, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter, self.text())
        self.draw_ring(painter, rect, 9)


class Steps(QWidget):
    """1, 2, 3: the whole app at a glance."""

    TEXTS = ("Add files", "Pick a format", "Convert")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(62)
        self.setAccessibleName("Add files, pick a format, convert")

    def paintEvent(self, _event):
        colors, painter = theme.current(), painter_for(self)
        width = self.width() / len(self.TEXTS)
        painter.setPen(QPen(colors.separator, 1.5))
        painter.drawLine(QPointF(width / 2 + 22, 15), QPointF(width * 1.5 - 22, 15))
        painter.drawLine(QPointF(width * 1.5 + 22, 15), QPointF(width * 2.5 - 22, 15))
        for index, text in enumerate(self.TEXTS):
            middle = width * (index + 0.5)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colors.fill)
            painter.drawEllipse(QPointF(middle, 15), 14, 14)
            painter.setPen(colors.text)
            painter.setFont(theme.font(13, QFont.Weight.DemiBold))
            painter.drawText(QRectF(middle - 14, 1, 28, 28), Qt.AlignmentFlag.AlignCenter, str(index + 1))
            painter.setPen(colors.secondary)
            painter.setFont(theme.font(13))
            painter.drawText(QRectF(middle - width / 2, 36, width, 22), Qt.AlignmentFlag.AlignCenter, text)


class DropZone(Control):
    """The empty state. Click it to choose files, or drop some anywhere."""

    def __init__(self, parent=None):
        super().__init__("Choose files to convert", parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.problem = ""
        self._active = False

    def set_active(self, active: bool) -> None:
        self._active = active
        self.update()

    def set_problem(self, text: str) -> None:
        self.problem = text
        self.update()

    def paintEvent(self, _event):
        colors, painter, rect = theme.current(), painter_for(self), QRectF(self.rect())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colors.card)
        painter.drawRoundedRect(rect, 20, 20)
        if self._active:
            tint = QColor(colors.link)
            tint.setAlpha(22)
            painter.setBrush(tint)
            painter.setPen(QPen(colors.link, 2))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 19, 19)

        middle = QPointF(rect.center().x(), rect.center().y() - 58)
        lift = 3 * (1.0 if self._active else self._hover)
        # A sheet of paper with an arrow going into it.
        sheet = QRectF(middle.x() - 25, middle.y() - 33, 50, 64)
        fold, path = 15, QPainterPath()
        path.moveTo(sheet.left() + 9, sheet.top())
        path.lineTo(sheet.right() - fold, sheet.top())
        path.lineTo(sheet.right(), sheet.top() + fold)
        path.lineTo(sheet.right(), sheet.bottom() - 9)
        path.quadTo(sheet.bottomRight(), QPointF(sheet.right() - 9, sheet.bottom()))
        path.lineTo(sheet.left() + 9, sheet.bottom())
        path.quadTo(sheet.bottomLeft(), QPointF(sheet.left(), sheet.bottom() - 9))
        path.lineTo(sheet.left(), sheet.top() + 9)
        path.quadTo(sheet.topLeft(), QPointF(sheet.left() + 9, sheet.top()))
        pen = QPen(colors.link, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.drawPolyline([
            QPointF(sheet.right() - fold, sheet.top()),
            QPointF(sheet.right() - fold, sheet.top() + fold),
            QPointF(sheet.right(), sheet.top() + fold),
        ])
        tip = QPointF(middle.x(), middle.y() + 15 + lift)
        painter.drawLine(QPointF(tip.x(), tip.y() - 21), tip)
        painter.drawPolyline([tip + QPointF(-8, -8), tip, tip + QPointF(8, -8)])

        center = Qt.AlignmentFlag.AlignHCenter
        painter.setPen(colors.text)
        painter.setFont(theme.font(20, QFont.Weight.DemiBold))
        painter.drawText(QRectF(0, middle.y() + 56, rect.width(), 30), center, "Drop files here")
        painter.setPen(colors.link)
        painter.setFont(theme.font(14))
        painter.drawText(QRectF(0, middle.y() + 88, rect.width(), 24), center, "or click to choose them")
        painter.setPen(colors.error if self.problem else colors.secondary)
        painter.setFont(theme.font(13))
        painter.drawText(
            QRectF(24, rect.bottom() - 54, rect.width() - 48, 40),
            center | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap, self.problem or "Photos, PDFs, Word, Excel and PowerPoint",
        )
        self.draw_ring(painter, rect, 19)


class _ThumbnailSignals(QObject):
    ready = Signal(QImage)


class ThumbnailJob(QRunnable):
    """Loads a small preview away from the interface so it never stutters."""

    def __init__(self, path: Path):
        super().__init__()
        self.path = path
        self.signals = _ThumbnailSignals()

    def run(self) -> None:
        try:
            from PIL import Image, ImageOps

            with Image.open(self.path) as image:
                image.draft("RGB", (160, 160))
                small = ImageOps.fit(ImageOps.exif_transpose(image).convert("RGBA"), (108, 108))
            data = small.tobytes()
            result = QImage(data, 108, 108, 108 * 4, QImage.Format.Format_RGBA8888).copy()
        except Exception:
            return  # The coloured badge stays.
        try:
            self.signals.ready.emit(result)
        except RuntimeError:
            pass  # The window closed first.


def readable_size(size: int) -> str:
    amount = float(size)
    for unit in ("bytes", "KB", "MB", "GB"):
        if amount < 1000 or unit == "GB":
            return f"{amount:.0f} {unit}" if unit in ("bytes", "KB") else f"{amount:.1f} {unit}"
        amount /= 1000
    return ""


class FileRow(QWidget):
    remove = Signal(object)
    HEIGHT = 60

    def __init__(self, path: Path, parent=None):
        super().__init__(parent)
        self.path = path
        self.setFixedHeight(self.HEIGHT)
        self.setToolTip(str(path))
        self.first = False
        self._thumbnail: QPixmap | None = None
        self.state = "ready"
        try:
            self._detail = readable_size(path.stat().st_size)
        except OSError:
            self._detail = ""
        self._angle = 0
        self._spin = QTimer(self, interval=16)
        self._spin.timeout.connect(self._turn)
        self._remove = _RemoveButton(self)
        self._remove.setAccessibleName(f"Remove {path.name}")
        self._remove.clicked.connect(lambda: self.remove.emit(self))

    def set_thumbnail(self, image: QImage) -> None:
        self._thumbnail = QPixmap.fromImage(image)
        self.update()

    def set_state(self, state: str, detail: str | None = None) -> None:
        """`state` is ready, waiting, working, done, failed or stopped."""
        self.state = state
        if detail is not None:
            self._detail = detail
        self._remove.setVisible(state == "ready")
        self._spin.start() if state == "working" else self._spin.stop()
        if state == "failed":
            self.setToolTip(self._detail)
        self.setAccessibleName(f"{self.path.name}, {self._detail}")
        self.update()

    def _turn(self) -> None:
        self._angle = (self._angle + 6) % 360
        self.update()

    def resizeEvent(self, event):
        self._remove.move(self.width() - 40, (self.height() - 28) // 2)
        super().resizeEvent(event)

    def paintEvent(self, _event):
        colors, painter = theme.current(), painter_for(self)
        if not self.first:
            painter.fillRect(QRectF(62, 0, self.width() - 62, 1), colors.separator)

        badge = QRectF(14, (self.height() - 36) / 2, 36, 36)
        shape = QPainterPath()
        shape.addRoundedRect(badge, 8, 8)
        if self._thumbnail:
            painter.save()
            painter.setClipPath(shape)
            painter.drawPixmap(badge.toRect(), self._thumbnail)
            painter.restore()
        else:
            fmt = format_of(self.path)
            painter.fillPath(shape, theme.kind_color(fmt))
            painter.setPen(QColor("white"))
            painter.setFont(theme.font(10, QFont.Weight.Bold))
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, fmt.upper()[:4])

        width = self.width() - 62 - 48
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        painter.setFont(theme.font(14))
        painter.setPen(colors.text)
        name = painter.fontMetrics().elidedText(self.path.name, Qt.TextElideMode.ElideMiddle, width)
        painter.drawText(QRectF(62, 11, width, 20), left, name)
        painter.setFont(theme.font(12))
        painter.setPen(colors.error if self.state == "failed" else colors.secondary)
        detail = painter.fontMetrics().elidedText(self._detail, Qt.TextElideMode.ElideRight, width)
        painter.drawText(QRectF(62, 31, width, 18), left, detail)

        spot = QPointF(self.width() - 26, self.height() / 2)
        if self.state == "working":
            painter.setPen(QPen(colors.link, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(QRectF(spot.x() - 8, spot.y() - 8, 16, 16), -self._angle * 16, 270 * 16)
        elif self.state in ("done", "failed"):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colors.success if self.state == "done" else colors.error)
            painter.drawEllipse(spot, 10, 10)
            if self.state == "done":
                draw_check(painter, spot, 8, QColor("white"))
            else:
                draw_cross(painter, spot, 6, colors.card if colors.dark else QColor("white"), 2)


class _RemoveButton(Control):
    def __init__(self, parent=None):
        super().__init__("", parent)
        self.setFixedSize(28, 28)

    def paintEvent(self, _event):
        colors, painter = theme.current(), painter_for(self)
        center = QPointF(self.width() / 2, self.height() / 2)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(blend(QColor(118, 118, 128, 0), colors.fill_hover, self._hover))
        painter.drawEllipse(center, 11, 11)
        draw_cross(painter, center, 7, colors.secondary)
        self.draw_ring(painter, QRectF(self.rect()), 13)


class Card(QWidget):
    """A rounded panel."""

    def paintEvent(self, _event):
        painter = painter_for(self)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.current().card)
        painter.drawRoundedRect(QRectF(self.rect()), 14, 14)
