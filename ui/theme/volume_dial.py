"""Music volume with native slider semantics and relative circular dragging."""
import math

from PyQt6.QtCore import QEvent, QRectF, QSignalBlocker, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QDial

from . import tokens
from .textures import reduced_decoration, workbench_surface


class VolumeDial(QDial):
    DEFAULT_RESTORE = 65
    HELP = ("Turn clockwise to raise the volume or counterclockwise to lower it. "
            "Scroll or use the arrow keys to adjust. Hold Shift while scrolling for 1% steps. "
            "Click or press Space to mute or restore.")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRange(0, 100)
        self.setPageStep(10)
        self.setFixedSize(100, 100)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Battle music volume")
        self.setAccessibleDescription(self.HELP)
        self.setToolTip(self.HELP)
        self._restore = self.DEFAULT_RESTORE
        self._press = None
        self._wheel = 0
        self.valueChanged.connect(self._remember)

    def _remember(self, value):
        if value:
            self._restore = value

    def set_value_with_restore(self, value: int, restore: int | None = None) -> None:
        """Reflect a selected clip without sending another volume edit."""
        with QSignalBlocker(self):
            self.setValue(value)
        previous = restore if restore is not None and restore > 0 else self.value()
        self._restore = min(self.maximum(), previous) if previous > 0 else self.DEFAULT_RESTORE

    def _mute(self):
        self.setValue(0 if self.value() else self._restore)

    def paintEvent(self, event):
        sheet = None if reduced_decoration(self) else workbench_surface("volume")
        if sheet is None or sheet.isNull():
            super().paintEvent(event)
            return
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            cell = sheet.width() // 10
            row, col = divmod(self.value(), 10)
            if not self.isEnabled():
                painter.setOpacity(.48)
            painter.drawImage(QRectF(self.rect()), sheet, QRectF(col*cell, row*cell, cell, cell))
            if self.hasFocus():
                painter.setPen(QPen(QColor(tokens.FOCUS_ON_LIGHT), 2))
                painter.drawEllipse(self.rect().adjusted(1, 1, -1, -1))

    def _angle(self, point):
        offset = point - QRectF(self.rect()).center()
        if math.hypot(offset.x(), offset.y()) < self.width() * .11:
            return None
        return math.degrees(math.atan2(offset.x(), -offset.y()))

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            event.ignore()
            return
        self._press = event.position()
        self._last = self._angle(self._press)
        self._position = float(self.value())
        self._drag = False
        self.setSliderDown(True)

    def mouseMoveEvent(self, event):
        if self._press is None:
            return
        delta = event.position() - self._press
        if not self._drag and math.hypot(delta.x(), delta.y()) < 4:
            return
        self._drag = True
        previous, self._last = self._last, self._angle(event.position())
        if previous is None or self._last is None:
            return
        turn = (self._last - previous + 180) % 360 - 180
        if abs(turn) <= 150:
            self._position = max(0., min(100., self._position + turn / 2.7))
            self.setValue(round(self._position))

    def mouseReleaseEvent(self, event):
        if self._press is not None and event.button() == Qt.MouseButton.LeftButton:
            self.mouseMoveEvent(event)
            self._press = None
            self.setSliderDown(False)
            if not self._drag:
                self._mute()

    def event(self, event):
        if event.type() in (QEvent.Type.UngrabMouse, QEvent.Type.WindowDeactivate, QEvent.Type.Hide):
            self._press = None
            self.setSliderDown(False)
        return super().event(event)

    def wheelEvent(self, event):
        if not event.angleDelta().y() or event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            event.ignore()
            return
        self._wheel += event.angleDelta().y()
        steps = math.trunc(self._wheel / 120)
        self._wheel -= steps * 120
        increment = 1 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 2
        self.setValue(self.value() + steps * increment)
        event.accept()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat():
                self._mute()
            event.accept()
        else:
            super().keyPressEvent(event)
