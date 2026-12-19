"""Inline vectors and painter paths shared by the DM/editor theme."""

from functools import lru_cache

from PyQt6.QtCore import QByteArray, QPointF, QRect, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QIcon, QIconEngine, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QApplication

from .textures import brushed_brass_gradient
from .tokens import BRASS_DARK, INK_ON_DARK

_ICON_PATHS = {
    "play": "M7 4l13 8-13 8Z",
    "stop": "M6 6h12v12H6Z",
    "next-scene": "M4 5l12 7-12 7ZM20 5v14",
    "clock": "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 7v5l3 2",
    "skip-range": "M3 5v14M21 5v14M6 12h12m-4-4 4 4-4 4",
    "music": "M9 17V5l11-2v12M9 17c0-3-6-2-6 1s6 3 6-1Zm11-2c0-3-6-2-6 1s6 3 6-1Z",
    "volume": "M3 9h4l5-4v14l-5-4H3Zm12 0a4 4 0 0 1 0 6m3-9a8 8 0 0 1 0 12",
    "image": "M3 4h18v16H3Zm0 12 5-5 4 4 3-3 6 5M17 8h.1",
    "crossed-swords": "m4 3 4 1 11 11-3 3L5 7Zm16 0-4 1-4 4m-3 4-4 4 3 3 4-4m2 5 7-7m-1 5 2 2m-19-7 7 7m-6-2-2 2",
    "upload-import": "M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5",
    "folder-open": "M3 19V5h7l2 3h8v3M3 19l3-8h16l-3 8Z",
    "save": "M4 3h13l4 4v14H3V3Zm3 0v6h10V3M7 21v-7h10v7",
    "trash": "M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7",
    "plus": "M12 5v14M5 12h14",
    "minus": "M5 12h14",
    "edit-pencil": "m4 16-1 5 5-1L21 7l-4-4Zm10-10 4 4",
    "refresh": "M20 8a8 8 0 0 0-14-2L3 9m0-5v5h5m-4 7a8 8 0 0 0 14 2l3-3m0 5v-5h-5",
    "check": "m4 12 5 5L20 6",
    "close": "m5 5 14 14M19 5 5 19",
    "relink": "m10 7 2-2a5 5 0 0 1 7 7l-2 2m-3 3-2 2a5 5 0 0 1-7-7l2-2m1 6 8-8",
    "move-up": "M12 20V4m-6 6 6-6 6 6",
    "move-down": "M12 4v16m-6-6 6 6 6-6",
    "layers-stage": "m3 8 9-5 9 5-9 5Zm0 5 9 5 9-5M3 18l9 4 9-4",
    "stage-transfer": "M3 4h7v6H3zm11 10h7v6h-7zM6 13v4h5m-2-2 2 2-2 2m9-8V7h-5m2-2-2 2 2 2",
    "grid": "M4 4h16v16H4ZM9.33 4v16m5.34-16v16M4 9.33h16M4 14.67h16",
    "coordinates": "M3 3v18h18M8 18v3m5-3v3m5-3v3M3 6h3m-3 5h3m-3 5h3m6-4h6m-3-3v6",
    "fit-view": "M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6m5-7h8v8H8Z",
    "fog-cloud": "M5 13a3 3 0 0 1 0-6 5 5 0 0 1 9-1 4 4 0 0 1 5 7ZM3 17h18M7 21h10",
    "terrain-hatch": "M3 3h18v18H3Zm0 7 7-7M3 16 16 3M4 21 21 4m-11 17 11-11m-5 11 5-5",
    "move-arrows": "M12 3v18M3 12h18M9 6l3-3 3 3m-6 12 3 3 3-3M6 9l-3 3 3 3m12-6 3 3-3 3",
    "zoom-in": "M16 10a6 6 0 1 1-12 0 6 6 0 0 1 12 0Zm-2 4 6 6M7 10h6m-3-3v6",
    "zoom-out": "M16 10a6 6 0 1 1-12 0 6 6 0 0 1 12 0Zm-2 4 6 6M7 10h6",
    "active-turn": "M20 10a8 8 0 1 1-4-5m0-3v5h5m-5 0-4 5",
    "eye-visible": "M2 12s4-6 10-6 10 6 10 6-4 6-10 6-10-6-10-6Zm13 0a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z",
    "eye-hidden": "m3 3 18 18M8 7a11 11 0 0 1 4-1c6 0 10 6 10 6a17 17 0 0 1-4 4m-4 2h-2c-6 0-10-6-10-6a16 16 0 0 1 3-3",
    "hourglass-reserve": "M5 3h14M5 21h14M7 3v4l5 5-5 5v4m10-18v4l-5 5 5 5v4",
    "shield-ac": "m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6Zm-3 9 2 2 4-4",
    "heart-hp": "M12 20C9 17 3 13 3 8a5 5 0 0 1 9-2 5 5 0 0 1 9 2c0 5-6 9-9 12Z",
    "users-teams": "M15 7a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM6 20v-2a6 6 0 0 1 12 0v2Zm-4-1v-2a4 4 0 0 1 3-4m17 6v-2a4 4 0 0 0-3-4M5 6a2 2 0 1 0 0 4m14-4a2 2 0 1 1 0 4",
    "sliders-manual": "M5 3v5m0 4v9m7-18v11m0 4v3m7-18v3m0 4v11M3 8h4v4H3zm7 6h4v4h-4zm7-8h4v4h-4Z",
    "condition-ring": "M21 12a9 9 0 1 1-9-9m6 0v6m-3-3h6m-9 2 4 4-4 4-4-4Z",
    "concentration": "M12 4v3m0 10v3M4 12h3m10 0h3m-2-6 3-3M6 18l-3 3M6 6 3 3m15 15 3 3m-9-13 4 4-4 4-4-4Z",
    "reaction": "m13 2-9 12h7l-1 8 10-13h-7Z",
    "notes-scroll": "M8 3h10a2 2 0 0 1 0 4h-2v11a3 3 0 0 1-3 3H5a2 2 0 0 1 0-4h2V5a2 2 0 0 1 4 0v2h5M10 11h3m-3 3h3",
    "skull-death": "M7 17a8 8 0 1 1 10 0v4H7Zm2-6h.1m5.9 0h.1M10 18v3m4-3v3m-3-6 1-2 1 2",
    "death-save-pass": "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-13 0 3 3 5-6",
    "death-save-fail": "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-12-3 6 6m0-6-6 6",
    "missing-asset": "M21 10V4H3v16h9m-9-4 5-5 4 4m4-7h.1M18 13c-2-2 5-3 3 1-.6 1-2 1-2 3m0 3h.1",
    "default-token": "M12 3l8 4v10l-8 4-8-4V7Zm2.5 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0ZM8 16a4 4 0 0 1 8 0",
    "warning-triangle": "M12 3 2 20h20Zm0 6v5m0 3h.1",
    "panel-dock": "M3 4h18v16H3Zm6 0v16m-3-12h.1m-.1 4h.1",
    "keyboard-hotkey": "M3 6h18v12H3Zm3 4h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M6 14h.1M10 14h8",
    "book-manual": "M12 6c-3-2-6-2-9-1v14c3-1 6-1 9 1 3-2 6-2 9-1V5c-3-1-6-1-9 1Zm0 0v14",
    "feedback-bug": "M8 8a4 4 0 0 1 8 0v7a4 4 0 0 1-8 0Zm0 2L4 7m12 3 4-3M8 13H3m13 0h5M8 16l-4 3m12-3 4 3M9 5 7 3m8 2 2-2m-5 6v10",
    "download-update": "M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5",
    "chevron-down": "m5 9 7 7 7-7",
    "chevron-right": "m9 5 7 7-7 7",
}

SVG_ICONS = {
    name: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
          'stroke="currentColor" stroke-width="1.75" stroke-linecap="round" '
          f'stroke-linejoin="round"><path d="{path}"/></svg>'
    for name, path in _ICON_PATHS.items()
}


_BOUND_APP_ID = None


def _ensure_icon_cache_binding():
    global _BOUND_APP_ID
    app = QApplication.instance()
    app_id = id(app) if app is not None else None
    if app_id != _BOUND_APP_ID:
        _svg_pixmap.cache_clear()
        _BOUND_APP_ID = app_id
        if app is not None:
            app.aboutToQuit.connect(_clear_icon_cache)
            app.destroyed.connect(_clear_icon_cache)


@lru_cache(maxsize=1024)
def _svg_pixmap(name, size, color, dpr):
    pixels = max(1, int(round(size * dpr)))
    pixmap = QPixmap(pixels, pixels)
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    svg = SVG_ICONS[name].replace("currentColor", color)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    painter = QPainter(pixmap)
    renderer.render(painter, QRectF(0, 0, pixels / dpr, pixels / dpr))
    painter.end()
    return pixmap


def svg_pixmap(name, size=18, color=INK_ON_DARK, dpr=1.0):
    _ensure_icon_cache_binding()
    return QPixmap(_svg_pixmap(name, size, QColor(color).name(), round(float(dpr), 2)))


class _SvgIconEngine(QIconEngine):
    def __init__(self, name, color, disabled_color=None):
        super().__init__()
        self._name = name
        self._color = QColor(color).name()
        self._disabled_color = QColor(disabled_color).name() if disabled_color is not None else self._color

    def _color_for_mode(self, mode):
        return self._disabled_color if mode == QIcon.Mode.Disabled else self._color

    def clone(self):
        return _SvgIconEngine(self._name, self._color, self._disabled_color)

    def pixmap(self, size, mode, state):
        return self.scaledPixmap(size, mode, state, 1.0)

    def scaledPixmap(self, size, mode, state, scale):
        logical = max(1, min(size.width(), size.height()))
        dpr = max(1.0, float(scale or 1.0))
        return svg_pixmap(self._name, logical, self._color_for_mode(mode), dpr)

    def paint(self, painter, rect, mode, state):
        if rect.isEmpty():
            return
        device = painter.device()
        dpr = float(device.devicePixelRatioF()) if device is not None else 1.0
        logical = max(1, min(rect.width(), rect.height()))
        pixmap = svg_pixmap(self._name, logical, self._color_for_mode(mode), dpr)
        painter.drawPixmap(QRect(rect), pixmap)


def svg_icon(name, size=18, color=INK_ON_DARK, disabled_color=None, dpr=1.0):
    _ = size, dpr
    if name not in SVG_ICONS:
        raise KeyError(name)
    return QIcon(_SvgIconEngine(name, color, disabled_color))


def _stroke(painter, points, color, width):
    path = QPainterPath(points[0])
    for point in points[1:]:
        path.lineTo(point)
    painter.save()
    painter.setPen(QPen(QColor(color), width, cap=Qt.PenCapStyle.RoundCap,
                        join=Qt.PenJoinStyle.RoundJoin))
    painter.drawPath(path)
    painter.restore()


def draw_checkmark(painter, rect, color):
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    _stroke(painter, [QPointF(x + w * .18, y + h * .54), QPointF(x + w * .41, y + h * .76),
                      QPointF(x + w * .83, y + h * .25)], color, 1.75)


def draw_chevron(painter, rect, color, direction="down"):
    painter.save()
    painter.translate(QRectF(rect).center())
    painter.rotate({"down": 0, "up": 180, "right": -90, "left": 90}[direction])
    _stroke(painter, [QPointF(-3, -1.5), QPointF(0, 1.5), QPointF(3, -1.5)], color, 1.5)
    painter.restore()


def draw_diamond(painter, center, size, color):
    half = size / 2
    path = QPainterPath(center + QPointF(0, -half))
    path.lineTo(center + QPointF(half, 0))
    path.lineTo(center + QPointF(0, half))
    path.lineTo(center + QPointF(-half, 0))
    path.closeSubpath()
    painter.fillPath(path, QColor(color))


def draw_rivet(painter, center, size=2.5):
    rect = QRectF(center.x() - size / 2, center.y() - size / 2, size, size)
    path = QPainterPath()
    path.addEllipse(rect)
    painter.fillPath(path, brushed_brass_gradient(rect))
    painter.strokePath(path, QPen(QColor(BRASS_DARK), .5))


def draw_corner_bracket(painter, origin, horizontal=1, vertical=1):
    painter.save()
    painter.translate(origin)
    painter.scale(horizontal, vertical)
    path = QPainterPath(QPointF(0, 0))
    for x, y in ((10, 0), (10, 2.5), (3, 2.5), (3, 10), (0, 10)):
        path.lineTo(x, y)
    path.closeSubpath()
    painter.fillPath(path, brushed_brass_gradient(QRectF(0, 0, 10, 10)))
    draw_rivet(painter, QPointF(1.65, 1.65))
    painter.restore()


def _clear_icon_cache(*_args):
    global _BOUND_APP_ID
    _svg_pixmap.cache_clear()
    _BOUND_APP_ID = None
