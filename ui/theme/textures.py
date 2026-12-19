"""Lazy procedural surface textures, drawn in logical pixels."""

from dataclasses import dataclass
from functools import lru_cache
from math import ceil, exp, pi, sin
from random import Random

from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient,
)
from PyQt6.QtWidgets import QApplication, QWidget

from .tokens import (
    BAIZE_BASE, BRASS_BRIGHT, BRASS_DARK, BRASS_MID, FOCUS_ON_DARK, GUNMETAL_BASE,
    LEATHER_BASE, PARCHMENT_BASE, WALNUT_BASE, resource_dir,
)


def reduced_decoration(widget=None):
    """Resolve the nearest explicit preference, then the application default."""
    while widget is not None:
        preference = widget.property("reduced_decoration")
        if preference is not None:
            return bool(preference)
        widget = widget.parentWidget()
    app = QApplication.instance()
    return bool(app and app.property("reduced_decoration"))


def set_reduced_decoration(enabled, widget=None):
    owner = widget if widget is not None else QApplication.instance()
    if owner is None:
        raise RuntimeError("Create QApplication before changing the theme")
    owner.setProperty("reduced_decoration", bool(enabled))
    affected = ([widget, *widget.findChildren(QWidget)]
                if widget is not None else owner.allWidgets())
    for child in affected:
        child.update()


PARCHMENT_RULE_PITCH = 31
PARCHMENT_RULE_INK = (128, 93, 56, 25)
PARCHMENT_MARGIN_INK = (136, 62, 40, 57)

_BOUND_APP_ID = None


def _ensure_texture_cache_binding():
    global _BOUND_APP_ID
    app = QApplication.instance()
    app_id = id(app) if app is not None else None
    if app_id != _BOUND_APP_ID:
        _clear_texture_cache()
        _BOUND_APP_ID = app_id
        if app is not None:
            app.aboutToQuit.connect(_clear_texture_cache)
            app.destroyed.connect(_on_texture_app_destroyed)


@lru_cache(maxsize=96)
def _tile(name, seed, logical_size, cache_dpr):
    size = int(round(logical_size * cache_dpr))
    pixmap = QPixmap(size, size)
    pixmap.setDevicePixelRatio(cache_dpr)
    base_colors = {
        "leather": LEATHER_BASE,
        "parchment": PARCHMENT_BASE,
        "baize": BAIZE_BASE,
        "gunmetal": GUNMETAL_BASE,
        "walnut": WALNUT_BASE,
    }
    if name not in base_colors:
        raise ValueError(f"Unknown procedural texture tile: {name!r}")
    pixmap.fill(QColor(base_colors[name]))
    rng = Random(seed)

    if name == "baize":
        # Seamless deep forest-emerald woven felt / gaming-table baize.
        grain = QPixmap(size, size)
        grain.setDevicePixelRatio(cache_dpr)
        grain.fill(Qt.GlobalColor.transparent)
        painter = QPainter(grain)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        for _ in range(logical_size ** 2 // 5):
            x, y = rng.uniform(0, logical_size), rng.uniform(0, logical_size)
            length = rng.uniform(1.0, 3.2)
            dy = rng.uniform(-0.8, 0.8)
            light_nap = rng.random() < 0.48
            color = QColor("#356149" if light_nap else "#0A150F")
            color.setAlphaF(rng.uniform(0.055, 0.10) if light_nap else rng.uniform(0.06, 0.12))
            painter.setPen(QPen(color, 0.7))
            for ox in (0, -logical_size):
                for oy in (0, -logical_size):
                    if x + ox + length < 0 or y + oy + abs(dy) < 0:
                        continue
                    painter.drawLine(QPointF(x + ox, y + oy), QPointF(x + ox + length, y + oy + dy))
        painter.setPen(QPen(QColor(232, 246, 236, 7), 0.55))
        for y_line in range(0, logical_size, 4):
            painter.drawLine(QPointF(0, y_line), QPointF(logical_size, y_line))
        painter.end()
        out = QPainter(pixmap)
        out.drawPixmap(QPointF(0, 0), grain)
        out.end()
        return pixmap

    if name == "gunmetal":
        # Seamless dark brushed gunmetal / blackened bronze metal plate.
        grain = QPixmap(size, size)
        grain.setDevicePixelRatio(cache_dpr)
        grain.fill(Qt.GlobalColor.transparent)
        painter = QPainter(grain)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        # Fine brushed horizontal metallic streaks wrapping across tile boundaries.
        for _ in range(logical_size * 5):
            x = rng.uniform(0, logical_size)
            y = rng.uniform(0, logical_size)
            span = rng.uniform(logical_size * 0.16, logical_size * 0.62)
            roll = rng.random()
            if roll < 0.42:
                color = QColor("#BAB5AC")
                color.setAlphaF(rng.uniform(0.025, 0.055))
            elif roll < 0.82:
                color = QColor("#0A0908")
                color.setAlphaF(rng.uniform(0.075, 0.145))
            else:
                color = QColor("#9C855E")
                color.setAlphaF(rng.uniform(0.022, 0.042))
            painter.setPen(QPen(color, rng.uniform(0.45, 0.95)))
            for ox in (0, -logical_size):
                if x + ox + span < 0:
                    continue
                painter.drawLine(QPointF(x + ox, y), QPointF(x + ox + span, y))
        painter.end()
        out = QPainter(pixmap)
        out.setOpacity(2 / 3)
        out.drawPixmap(QPointF(0, 0), grain)
        out.end()
        return pixmap

    if name == "walnut":
        # Seamless rich oiled dark walnut wood grain with flowing figure & fine pores.
        grain = QPixmap(size, size)
        grain.setDevicePixelRatio(cache_dpr)
        grain.fill(Qt.GlobalColor.transparent)
        painter = QPainter(grain)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        phase1 = rng.uniform(0.0, 2.0 * pi)
        phase2 = rng.uniform(0.0, 2.0 * pi)
        # Flowing seamless horizontal wood bands (periodic in both x and y).
        for y_idx in range(0, logical_size, 2):
            y = float(y_idx)
            wave = (
                sin(2.0 * pi * (y / logical_size) * 2.0 + phase1) * 0.65
                + sin(2.0 * pi * (y / logical_size) * 5.0 + phase2) * 0.35
            )
            if wave >= 0:
                color = QColor("#6E492B")
                color.setAlphaF(0.045 + 0.065 * wave)
            else:
                color = QColor("#120A05")
                color.setAlphaF(0.07 + 0.11 * (-wave))
            painter.setPen(QPen(color, 1.8))
            path = QPainterPath(QPointF(0.0, y))
            steps = 8
            for step in range(1, steps + 1):
                sx = (logical_size * step) / steps
                dy = 1.6 * sin(2.0 * pi * (step / steps) + phase1 + y * 0.09)
                path.lineTo(QPointF(sx, y + dy))
            for oy in (-logical_size, 0, logical_size):
                painter.drawPath(path.translated(0.0, oy))
        # Subtle dark open-grain walnut pores.
        for _ in range(logical_size * 2):
            x = rng.uniform(0, logical_size)
            y = rng.uniform(0, logical_size)
            span = rng.uniform(4.0, 14.0)
            color = QColor("#110904")
            color.setAlphaF(rng.uniform(0.09, 0.16))
            painter.setPen(QPen(color, 0.6))
            for ox in (0, -logical_size):
                if x + ox + span < 0:
                    continue
                painter.drawLine(QPointF(x + ox, y), QPointF(x + ox + span, y))
        painter.end()
        out = QPainter(pixmap)
        out.setOpacity(2 / 3)
        out.drawPixmap(QPointF(0, 0), grain)
        out.end()
        return pixmap

    leather = name == "leather"
    if not leather:
        # Subtle seamless archival paper mottling (soft warm & light clouds) before fiber grain.
        mottle = QPainter(pixmap)
        mottle.setRenderHint(QPainter.RenderHint.Antialiasing)
        mottle.setPen(Qt.PenStyle.NoPen)
        for _ in range(18):
            cx = rng.uniform(0, logical_size)
            cy = rng.uniform(0, logical_size)
            radius = rng.uniform(logical_size * 0.16, logical_size * 0.34)
            warm = rng.random() < 0.55
            center_col = QColor("#C9AA7A" if warm else "#FFFBF0")
            center_col.setAlphaF(rng.uniform(0.055, 0.085) if warm else rng.uniform(0.06, 0.10))
            edge_col = QColor(center_col)
            edge_col.setAlphaF(0.0)
            for dx in (-logical_size, 0, logical_size):
                for dy in (-logical_size, 0, logical_size):
                    px, py = cx + dx, cy + dy
                    if px + radius < 0 or py + radius < 0 or px - radius > logical_size or py - radius > logical_size:
                        continue
                    grad = QRadialGradient(QPointF(px, py), radius)
                    grad.setColorAt(0.0, center_col)
                    grad.setColorAt(1.0, edge_col)
                    mottle.setBrush(grad)
                    mottle.drawEllipse(QPointF(px, py), radius, radius)
        mottle.end()
    grain = QPixmap(size, size)
    grain.setDevicePixelRatio(cache_dpr)
    grain.fill(Qt.GlobalColor.transparent)
    painter = QPainter(grain)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    # Adjacent marks share a single texture layer so overlapping pebbles cannot
    # accumulate opacity above the contrast budget.
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
    # Wrap the marks at the tile boundary to avoid seams in large panels.
    for _ in range(logical_size ** 2 // (6 if leather else 7)):
        x, y = rng.uniform(0, logical_size), rng.uniform(0, logical_size)
        width = rng.uniform(0.6, 2.8) if leather else rng.uniform(1.2, 5.2)
        height = rng.uniform(0.7, 2.1) if leather else rng.uniform(0.5, 1.8)
        if leather:
            color = QColor("#F1CD9C" if rng.random() < 0.5 else "#170B04")
            color.setAlphaF(rng.uniform(0.04, 0.06))
        else:
            dark_fiber = rng.random() < 0.65
            color = QColor("#8F6E42" if dark_fiber else "#FFFDF6")
            color.setAlphaF(rng.uniform(0.035, 0.065) if dark_fiber else rng.uniform(0.04, 0.07))
        for dx in (0, -logical_size):
            for dy in (0, -logical_size):
                if x + dx + width < 0 or y + dy + height < 0:
                    continue
                if leather:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(color)
                    painter.drawEllipse(QRectF(x + dx, y + dy, width, height))
                else:
                    painter.setPen(QPen(color, 0.65))
                    painter.drawLine(QPointF(x + dx, y + dy),
                                     QPointF(x + dx + width, y + dy + height / 3))
    painter.end()
    painter = QPainter(pixmap)
    if leather:
        painter.setOpacity(2 / 3)
    painter.drawPixmap(QPointF(0, 0), grain)
    painter.end()
    return pixmap


def _tile_at_dpr(name, logical_size, seed, dpr):
    _ensure_texture_cache_binding()
    # Windows may report more digits than the cache uses. Preserve the caller's
    # exact physical dimensions and device ratio when they differ.
    rounded_dpr = round(dpr, 2)
    tile = QPixmap(_tile(name, seed, logical_size, rounded_dpr))
    if dpr != rounded_dpr:
        size = int(round(logical_size * dpr))
        tile = tile.scaled(size, size, transformMode=Qt.TransformationMode.SmoothTransformation)
        tile.setDevicePixelRatio(dpr)
    return tile


def leather_pebble_tile(logical_size=96, seed=13, dpr=1.0):
    return _tile_at_dpr("leather", logical_size, seed, dpr)


def parchment_grain_tile(logical_size=96, seed=29, dpr=1.0):
    return _tile_at_dpr("parchment", logical_size, seed, dpr)


def forest_baize_tile(logical_size=96, seed=4207, dpr=1.0):
    return _tile_at_dpr("baize", logical_size, seed, dpr)


def gunmetal_plate_tile(logical_size=96, seed=5309, dpr=1.0):
    return _tile_at_dpr("gunmetal", logical_size, seed, dpr)


def walnut_wood_tile(logical_size=96, seed=6413, dpr=1.0):
    return _tile_at_dpr("walnut", logical_size, seed, dpr)


def edge_profile(length, rng):
    """Blend broad waviness, torn clusters, and fine tooth along a paper edge."""
    samples = [0.0] * (length + 1)
    for spacing, amplitude in ((46, 1.4), (13, 0.72), (4, 0.40), (1, 0.27)):
        knots = [rng.uniform(-amplitude, amplitude) for _ in range(length // spacing + 2)]
        for position in range(length + 1):
            knot, remainder = divmod(position, spacing)
            t = remainder / spacing
            t = t * t * (3 - 2 * t)
            samples[position] += knots[knot] * (1 - t) + knots[knot + 1] * t
    return samples


@dataclass
class Sheet:
    x: int
    y: int
    width: int
    height: int
    top: list[float]
    right: list[float]
    bottom: list[float]
    left: list[float]

    @classmethod
    def make(cls, x, y, width, height, rng):
        return cls(x, y, width, height, edge_profile(width, rng),
                   edge_profile(height, rng), edge_profile(width, rng),
                   edge_profile(height, rng))

    def outline(self):
        # Cut off a few millimeters at each corner with a shallow curved join.
        w, h = self.width, self.height
        x, y = self.x, self.y
        cut = min(4, w // 2, h // 2)
        path = QPainterPath(QPointF(x + cut, y + self.top[cut]))
        for i in range(cut + 1, w - cut + 1):
            path.lineTo(x + i, y + self.top[i])
        path.quadTo(x + w + self.right[0], y + self.top[w],
                    x + w + self.right[cut], y + cut)
        for i in range(cut + 1, h - cut + 1):
            path.lineTo(x + w + self.right[i], y + i)
        path.quadTo(x + w + self.right[h], y + h + self.bottom[w],
                    x + w - cut, y + h + self.bottom[w - cut])
        for i in range(w - cut - 1, cut - 1, -1):
            path.lineTo(x + i, y + h + self.bottom[i])
        path.quadTo(x + self.left[h], y + h + self.bottom[0],
                    x + self.left[h - cut], y + h - cut)
        for i in range(h - cut - 1, cut - 1, -1):
            path.lineTo(x + self.left[i], y + i)
        path.quadTo(x + self.left[0], y + self.top[0],
                    x + cut, y + self.top[cut])
        path.closeSubpath()
        return path


def noise_plane(width, height, spacing, rng):
    """Interpolate deterministic, padded noise grids using Qt's raster scaler."""
    cols = ceil(width / max(1, spacing)) + 1
    rows = ceil(height / max(1, spacing)) + 1
    small = QImage(cols, rows, QImage.Format.Format_Grayscale8)
    data = rng.randbytes(small.sizeInBytes())
    memoryview(small.bits().asarray(len(data))).cast("B")[:] = data
    return small.scaled(width, height, Qt.AspectRatioMode.IgnoreAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)


def paper_grain(width, height, sheet, rng):
    # Cap the logical grain work during resize. Qt scales this wash under
    # native-resolution outlines and individual fibers.
    scale = min(1.0, (24_000 / (width * height)) ** .5)
    width, height = max(1, round(width * scale)), max(1, round(height * scale))
    clouds = [noise_plane(width, height, spacing * scale, rng) for spacing in (95, 26, 6, 2)]
    # Keep the planes alive while reading their raw scanlines.
    layers = [plane.constBits().asstring(plane.sizeInBytes()) for plane in clouds]
    strides = [plane.bytesPerLine() for plane in clouds]
    fine = rng.randbytes(width * height)
    image = QImage(width, height, QImage.Format.Format_RGB888)
    stride = image.bytesPerLine()
    pixels = bytearray(stride * height)
    columns = [(x / scale, min(sheet.width, max(0, round(x / scale - sheet.x))))
               for x in range(width)]
    edge_falloff = [11 * exp(-distance / 2.7) + 6 * exp(-distance / 15)
                    for distance in range(100)]
    for y in range(height):
        logical_y = y / scale
        side = min(sheet.height, max(0, round(logical_y - sheet.y)))
        left = sheet.x + sheet.left[side]
        right = sheet.x + sheet.width + sheet.right[side]
        vertical_tone = 1.5 * logical_y / sheet.height
        fine_row = y * width
        a, b, c, d = (y * pitch for pitch in strides)
        row = y * stride
        for x, (logical_x, end) in enumerate(columns):
            distance = min(logical_x - left, right - logical_x,
                           logical_y - sheet.y - sheet.top[end],
                           sheet.y + sheet.height + sheet.bottom[end] - logical_y)
            mottling = (
                (layers[0][a + x] - 128) * 0.102
                + (layers[1][b + x] - 128) * 0.043
                + (layers[2][c + x] - 128) * 0.020
                + (layers[3][d + x] - 128) * 0.012
                + (fine[fine_row + x] - 128) * 0.019
            )
            patina = edge_falloff[min(99, max(0, int(distance)))]
            patina *= 0.58 + layers[1][b + x] / 300
            index = row + 3 * x
            # Keep the reading area bright enough for muted ink over ruling and grain.
            tone = 244 + max(-4, mottling) - vertical_tone
            pixels[index] = min(255, round(tone - patina * 0.64))
            pixels[index + 1] = round(tone - 17 - patina * 1.22)
            pixels[index + 2] = round(tone - 49 - patina * 1.45)
    memoryview(image.bits().asarray(len(pixels))).cast("B")[:] = pixels
    return image


def draw_fibers(painter, sheet, rng):
    count = sheet.width * sheet.height // 56
    for color, width, fraction in (((137, 96, 52, 18), 0.43, .55),
                                   ((255, 248, 223, 88), 0.48, .37),
                                   ((140, 99, 57, 23), 0.50, .08)):
        pen = QPen(QColor(*color), width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        for _ in range(round(fraction * count)):
            x = sheet.x + rng.random() * sheet.width
            y = sheet.y + rng.random() * sheet.height
            dx = rng.uniform(0.35, 3.8)
            dy = rng.uniform(-1.5, 1.5)
            if rng.random() < 0.16:
                dx, dy = dy, dx
            strand = QPainterPath(QPointF(x, y))
            strand.quadTo(x + dx * 0.48, y + dy * 0.54 + rng.uniform(-.45, .45),
                          x + dx, y + dy)
            painter.drawPath(strand)


def bake_parchment_sheet(width, height, dpr, seed, ruled=False, reduced=False):
    """Return an implicitly shared, DPR-aware image with transparent paper edges."""
    _ensure_texture_cache_binding()
    if width <= 0 or height <= 0:
        return QImage()
    return QImage(_bake_parchment_sheet(width, height, dpr, seed, bool(ruled), bool(reduced)))


@lru_cache(maxsize=8)
def _bake_parchment_sheet(width, height, dpr, seed, ruled, reduced):
    rng = Random(seed)
    pixels_w, pixels_h = ceil(width * dpr), ceil(height * dpr)
    image = QImage(pixels_w, pixels_h, QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(dpr)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    try:
        if reduced or min(width, height) <= 20:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            painter.fillRect(QRectF(0, 0, width, height), QColor(PARCHMENT_BASE))
            painter.setPen(QPen(QColor(BRASS_MID), 1))
            painter.drawRect(QRectF(.5, .5, width - 1, height - 1))
            return image

        sheet = Sheet.make(7, 5, width - 20, height - 20, rng)
        face = sheet.outline()
        grain = paper_grain(width, height, sheet, Random(seed))
        backing = Sheet.make(9, 8, width - 20, height - 19, rng).outline()
        # Use the stack silhouette for the broad penumbra. The narrow contact
        # shadow still follows the torn backing sheet.
        shadow = QPainterPath()
        shadow.addRoundedRect(QRectF(10, 10, width - 20, height - 19), 4, 4)
        for weight, opacity in ((12, 10), (9, 16), (6, 25), (3, 54)):
            painter.strokePath(shadow, QPen(QColor(15, 9, 5, opacity), weight))
        painter.fillPath(backing.translated(1, 2), QColor(17, 10, 6, 115))

        for path, top, bottom in (
            (backing, "#C2A274", "#9D7449"),
            (Sheet.make(8, 7, width - 20, height - 20, rng).outline(), "#E6C998", "#C2A071"),
        ):
            gradient = QLinearGradient(0, 0, width * .38, height)
            gradient.setColorAt(0, QColor(top))
            gradient.setColorAt(1, QColor(bottom))
            painter.fillPath(path, gradient)
            painter.strokePath(path, QPen(QColor(77, 44, 22, 148), .5))
            painter.strokePath(path.translated(0, -.55), QPen(QColor(253, 228, 184, 112), .45))

        painter.save()
        painter.setClipPath(face)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(QRectF(0, 0, width, height), grain)
        # Adjacent fibers share one layer to keep overlapping dark strands
        # from reducing contrast for muted text painted over the sheet.
        fibers = QImage(image.size(), QImage.Format.Format_ARGB32_Premultiplied)
        fibers.setDevicePixelRatio(dpr)
        fibers.fill(Qt.GlobalColor.transparent)
        with QPainter(fibers) as fiber_painter:
            fiber_painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            fiber_painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            draw_fibers(fiber_painter, sheet, rng)
        painter.drawImage(QPointF(), fibers)
        if ruled:
            painter.setPen(QPen(QColor(*PARCHMENT_RULE_INK), .5))
            for y in range(58, height - 29, PARCHMENT_RULE_PITCH):
                painter.drawLine(QPointF(23, y), QPointF(width - 27, y))
            painter.setPen(QPen(QColor(*PARCHMENT_MARGIN_INK), .65))
            painter.drawLine(QPointF(31, 19), QPointF(31, height - 30))
        painter.strokePath(face.translated(0, .7), QPen(QColor(255, 240, 200, 149), .5))
        painter.restore()
        painter.strokePath(face, QPen(QColor(90, 53, 26, 173), .5))
    finally:
        painter.end()
    return image


def _apply_spine_notch(sheet, spine_x, notch_depth=6.5, half_width=18.0):
    """Add a smooth book-binding V-notch to a Sheet's top and bottom deckle profiles."""
    local_cx = float(spine_x) - sheet.x
    if local_cx <= 4.0 or local_cx >= sheet.width - 4.0:
        return
    for i in range(sheet.width + 1):
        dx = abs(i - local_cx)
        if dx < half_width:
            u = 1.0 - dx / half_width
            dip = notch_depth * (u ** 1.65)
            sheet.top[i] += dip
            sheet.bottom[i] -= dip


def bake_open_book_spread(width, height, spine_x, dpr, seed, reduced=False):
    """Return a DPR-aware deckled-parchment two-page open-book spread image."""
    _ensure_texture_cache_binding()
    if width <= 0 or height <= 0:
        return QImage()
    return QImage(_bake_open_book_spread(width, height, int(round(spine_x)), dpr, seed, bool(reduced)))


@lru_cache(maxsize=2)
def _bake_open_book_spread(width, height, spine_x, dpr, seed, reduced):
    rng = Random(seed)
    pixels_w, pixels_h = ceil(width * dpr), ceil(height * dpr)
    image = QImage(pixels_w, pixels_h, QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(dpr)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    try:
        if reduced or min(width, height) <= 40:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            rect = QRectF(8, 6, max(1, width - 16), max(1, height - 12))
            painter.fillRect(rect, QColor(PARCHMENT_BASE))
            painter.setPen(QPen(QColor(BRASS_MID), 1))
            painter.drawRect(rect.adjusted(.5, .5, -.5, -.5))
            if rect.left() < spine_x < rect.right():
                painter.drawLine(QPointF(spine_x, rect.top()), QPointF(spine_x, rect.bottom()))
            return image

        sheet_x, sheet_y = 12, 9
        sheet_w, sheet_h = max(24, width - 24), max(24, height - 23)
        cx = max(sheet_x + 24.0, min(sheet_x + sheet_w - 24.0, float(spine_x)))

        sheet = Sheet.make(sheet_x, sheet_y, sheet_w, sheet_h, rng)
        _apply_spine_notch(sheet, cx, notch_depth=6.5, half_width=19.0)
        face = sheet.outline()
        grain = paper_grain(width, height, sheet, Random(seed))

        # Stacked deckled backing spreads fanning slightly outward on left, right, and bottom
        back_deep = Sheet.make(sheet_x - 4, sheet_y + 3, sheet_w + 8, sheet_h + 2, rng)
        _apply_spine_notch(back_deep, cx, notch_depth=4.2, half_width=17.0)
        back_deep_path = back_deep.outline()

        back_mid = Sheet.make(sheet_x - 2, sheet_y + 1, sheet_w + 4, sheet_h + 1, rng)
        _apply_spine_notch(back_mid, cx, notch_depth=5.4, half_width=18.0)
        back_mid_path = back_mid.outline()

        # Broad penumbra + tight torn-edge contact shadow onto the hardcover beneath
        shadow = QPainterPath()
        shadow.addRoundedRect(QRectF(sheet_x - 3, sheet_y + 4, sheet_w + 6, sheet_h + 2), 4, 4)
        for weight, opacity in ((12, 12), (9, 18), (6, 28), (3, 58)):
            painter.strokePath(shadow, QPen(QColor(12, 7, 4, opacity), weight))
        painter.fillPath(back_deep_path.translated(0, 2), QColor(14, 8, 4, 122))

        for path, top, bottom in (
            (back_deep_path, "#C2A274", "#9D7449"),
            (back_mid_path, "#E6C998", "#C2A071"),
        ):
            gradient = QLinearGradient(0, 0, width * .38, height)
            gradient.setColorAt(0, QColor(top))
            gradient.setColorAt(1, QColor(bottom))
            painter.fillPath(path, gradient)
            painter.strokePath(path, QPen(QColor(77, 44, 22, 152), .5))
            painter.strokePath(path.translated(0, -.55), QPen(QColor(253, 228, 184, 112), .45))

        painter.save()
        painter.setClipPath(face)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(QRectF(0, 0, width, height), grain)

        # Shared rag-paper fiber layer matching ParchmentSheet
        fibers = QImage(image.size(), QImage.Format.Format_ARGB32_Premultiplied)
        fibers.setDevicePixelRatio(dpr)
        fibers.fill(Qt.GlobalColor.transparent)
        with QPainter(fibers) as fiber_painter:
            fiber_painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            fiber_painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            draw_fibers(fiber_painter, sheet, rng)
        painter.drawImage(QPointF(), fibers)

        # Soft convex page-belly light on left and right pages
        for page_cx, half_w in (
            ((sheet_x + cx) * 0.5, max(40.0, (cx - sheet_x) * 0.55)),
            ((cx + sheet_x + sheet_w) * 0.5, max(40.0, (sheet_x + sheet_w - cx) * 0.55)),
        ):
            sheen = QRadialGradient(QPointF(page_cx, sheet_y + sheet_h * 0.48), half_w * 1.15)
            sheen.setColorAt(0.0, QColor(255, 250, 236, 34))
            sheen.setColorAt(1.0, QColor(255, 250, 236, 0))
            painter.fillRect(QRectF(sheet_x - 4, sheet_y - 4, sheet_w + 8, sheet_h + 8), sheen)

        # Curved 3D center book spine / gutter shadow
        gutter_half = 36.0
        gutter_rect = QRectF(cx - gutter_half, sheet_y - 4, gutter_half * 2.0, sheet_h + 8)
        gutter = QLinearGradient(QPointF(cx - gutter_half, sheet_y), QPointF(cx + gutter_half, sheet_y))
        gutter.setColorAt(0.00, QColor(72, 48, 24, 0))
        gutter.setColorAt(0.22, QColor(72, 48, 24, 18))
        gutter.setColorAt(0.41, QColor(52, 33, 15, 64))
        gutter.setColorAt(0.488, QColor(34, 20, 8, 136))
        gutter.setColorAt(0.500, QColor(22, 13, 5, 168))
        gutter.setColorAt(0.512, QColor(34, 20, 8, 122))
        gutter.setColorAt(0.58, QColor(52, 33, 15, 56))
        gutter.setColorAt(0.78, QColor(72, 48, 24, 16))
        gutter.setColorAt(1.00, QColor(72, 48, 24, 0))
        painter.fillRect(gutter_rect, gutter)

        # Crisp center spine crease + subtle directional lip highlight on rising right page
        local_i = min(sheet.width, max(0, round(cx - sheet.x)))
        crease_top = sheet.y + sheet.top[local_i]
        crease_bot = sheet.y + sheet.height + sheet.bottom[local_i]
        painter.setPen(QPen(QColor(42, 26, 12, 165), 1.1))
        painter.drawLine(QPointF(cx, crease_top), QPointF(cx, crease_bot))
        painter.setPen(QPen(QColor(255, 244, 214, 72), 0.8))
        painter.drawLine(QPointF(cx + 1.5, crease_top + 2.0), QPointF(cx + 1.5, crease_bot - 2.0))

        # Inner cream deckled-edge highlight matching ParchmentSheet
        painter.strokePath(face.translated(0, .7), QPen(QColor(255, 240, 200, 149), .5))
        painter.restore()
        painter.strokePath(face, QPen(QColor(90, 53, 26, 173), .5))
    finally:
        painter.end()
    return image


def brushed_brass_gradient(rect, vertical=True):
    rect = QRectF(rect)
    end = rect.bottomLeft() if vertical else rect.topRight()
    gradient = QLinearGradient(rect.topLeft(), end)
    for stop, color in ((0, FOCUS_ON_DARK), (0.25, BRASS_BRIGHT), (0.7, BRASS_MID),
                        (1, BRASS_DARK)):
        gradient.setColorAt(stop, QColor(color))
    return gradient


DPR_CHANGE_EVENTS = {QEvent.Type.DevicePixelRatioChange}
# ScreenChangeInternal is exposed by some bindings; Qt's event ID is 216.
DPR_CHANGE_EVENTS.add(getattr(QEvent.Type, "ScreenChangeInternal", QEvent.Type(216)))


@lru_cache(maxsize=7)
def workbench_surface(name):
    """Original 2x material exports. A null image falls back to the procedural tile."""
    return QImage(str(resource_dir() / "theme" / f"{name}.webp"))


def _clear_texture_cache():
    workbench_surface.cache_clear()
    _tile.cache_clear()
    _bake_parchment_sheet.cache_clear()
    _bake_open_book_spread.cache_clear()


def _on_texture_app_destroyed(*_args):
    global _BOUND_APP_ID
    _clear_texture_cache()
    _BOUND_APP_ID = None
