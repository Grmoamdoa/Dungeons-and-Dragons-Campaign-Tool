"""Native Qt controls with painter-owned leather, parchment and brass surfaces."""

from functools import lru_cache
import math
from random import Random
from zlib import crc32

from PyQt6.QtCore import QEasingCurve, QEvent, QObject, QPointF, QRectF, QSize, Qt, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import (
    QBrush, QColor, QFontMetricsF, QImage, QIcon, QKeySequence, QLinearGradient, QPainter, QPainterPath,
    QPen, QPixmap, QPolygonF, QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication, QAbstractButton, QAbstractSpinBox, QButtonGroup, QCheckBox, QDialog, QFrame,
    QHBoxLayout, QLabel, QMenu, QPlainTextEdit, QPushButton, QSizePolicy, QSpinBox, QStyle,
    QStyleOptionButton, QVBoxLayout, QWidget, QWidgetAction,
)

from . import tokens as t
from .icons import (
    draw_checkmark, draw_chevron, draw_corner_bracket, draw_diamond, svg_pixmap,
)
from .stylesheet import surface_stylesheet, theme_palette
from .textures import (
    DPR_CHANGE_EVENTS, PARCHMENT_MARGIN_INK, PARCHMENT_RULE_INK, bake_open_book_spread,
    bake_parchment_sheet, brushed_brass_gradient, forest_baize_tile, gunmetal_plate_tile,
    leather_pebble_tile, parchment_grain_tile, reduced_decoration, walnut_wood_tile, workbench_surface,
)


def _painter(widget):
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    return painter


def _outline(painter, rect, color, width=1, radius=0):
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(color), width))
    painter.drawRoundedRect(rect, radius, radius)


def _light(widget):
    while widget is not None:
        surface = widget.property("surface")
        if surface in ("light", "dark"):
            return surface == "light"
        widget = widget.parentWidget()
    return False


def _focus(painter, rect, light, radius):
    _outline(painter, rect, t.FOCUS_ON_LIGHT if light else t.FOCUS_ON_DARK, 2, radius)


def _mark(widget, surface=None):
    widget.setProperty("_v13_themed", True)
    if surface is not None:
        if surface not in ("dark", "light"):
            raise ValueError(f"Unsupported surface: {surface!r}")
        widget.setProperty("surface", surface)


class _DprPainted:
    def event(self, event):
        if event.type() in DPR_CHANGE_EVENTS:
            self.update()
        return super().event(event)


class LeatherFrame(_DprPainted, QFrame):
    def __init__(self, parent=None, *, show_corners=True, green=False):
        super().__init__(parent)
        _mark(self, "dark")
        self.setPalette(theme_palette())
        self.setStyleSheet(surface_stylesheet())
        self.green = green
        self.show_corners = show_corners
        self.setContentsMargins(*(t.PANEL_PADDING,) * 4)

    def paintEvent(self, event):
        painter = _painter(self)
        minimal = reduced_decoration(self)
        rect = QRectF(self.rect())
        edge = rect.adjusted(.5, .5, -.5, -.5)
        painter.save()
        if not self.show_corners:
            surface = QPainterPath()
            surface.addRoundedRect(edge, 6, 6)
            painter.setClipPath(surface)
        if minimal:
            painter.fillRect(self.rect(), QColor(t.LEATHER_BASE))
        elif self.green and not workbench_surface("leather").isNull():
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            folio = workbench_surface("folio") if rect.height() > 100 else None
            painter.drawImage(rect, folio if folio is not None and not folio.isNull() else workbench_surface("leather"))
        else:
            painter.drawTiledPixmap(self.rect(), leather_pebble_tile(dpr=self.devicePixelRatioF()))
        painter.restore()

        if not self.show_corners:
            _outline(painter, edge, t.INSET_EDGE, 1, 6)
            _outline(painter, edge.adjusted(1, 1, -1, -1), t.LEATHER_DEEP, 1, 5)
            return

        _outline(painter, edge, t.BRASS_DARK)
        _outline(painter, rect.adjusted(1.5, 1.5, -1.5, -1.5), t.BRASS_MID)
        painter.setPen(QPen(QColor(t.LEATHER_STITCH), 1, Qt.PenStyle.DashLine))
        painter.drawRect(rect.adjusted(4.5, 4.5, -4.5, -4.5))
        if not minimal:
            for x, dx in ((2, 1), (self.width() - 2, -1)):
                for y, dy in ((2, 1), (self.height() - 2, -1)):
                    draw_corner_bracket(painter, QPointF(x, y), dx, dy)


class ParchmentSheet(_DprPainted, QWidget):
    def __init__(self, parent, *, seed, ruled):
        super().__init__(parent)
        _mark(self, "light")
        self.setPalette(theme_palette(True))
        self.setStyleSheet(surface_stylesheet(True))
        self.seed = seed
        self.ruled = ruled

    def paintEvent(self, event):
        # A notebook editor owns the ruling so it follows document scrolling.
        ruled = self.ruled and not any(
            editor._ruled and not editor.isHidden()
            for editor in self.findChildren(ParchmentNoteEdit, options=Qt.FindChildOption.FindDirectChildrenOnly)
        )
        image = bake_parchment_sheet(self.width(), self.height(), self.devicePixelRatioF(),
                                     self.seed, ruled, reduced_decoration(self))
        painter = _painter(self)
        painter.drawImage(QPointF(), image)


class _CardContentLayout(QVBoxLayout):
    def __init__(self, body, header_layout, *, top, bottom):
        super().__init__(body)
        self._header_layout = header_layout
        self.setContentsMargins(18, top, 22, bottom)
        self.setSpacing(t.CONTROL_GAP)

    def setContentsMargins(self, *args):
        super().setContentsMargins(*args)
        margins = self.contentsMargins()
        self._header_layout.setContentsMargins(margins.left(), 2, margins.right(), 0)


class ParchmentCard(_DprPainted, QFrame):
    def __init__(self, title="", parent=None, *, header_widget=None, ruled=False, seed=None):
        super().__init__(parent)
        _mark(self, "light")
        self.setPalette(theme_palette(True))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.header = QWidget(self)
        _mark(self.header, "dark")
        self.header.setPalette(theme_palette())
        self.header.setStyleSheet(surface_stylesheet())
        self.header.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        header_layout = QHBoxLayout(self.header)
        self.title_label = QLabel(title, self.header)
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        self.title_label.setFont(t.heading_font())
        header_layout.addWidget(self.title_label, 1)
        self.header_slot = None
        layout.addWidget(self.header)
        self.set_header_widget(header_widget)

        if seed is None:
            seed = crc32(title.encode("utf-8"))
        self.body = ParchmentSheet(self, seed=seed, ruled=ruled)
        layout.addWidget(self.body, 1)
        self.content_layout = _CardContentLayout(self.body, header_layout, top=12,
                                                 bottom=22 if ruled else 24)

    def set_header_widget(self, widget):
        if self.header_slot is not None:
            self.header.layout().removeWidget(self.header_slot)
            self.header_slot.hide()
            self.header_slot.setParent(None)
        self.header_slot = widget
        if widget is not None:
            self.header.layout().addWidget(widget)
            widget.show()
        self.header.setVisible(bool(self.title_label.text() or widget is not None))


class BrassDivider(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(9)
        self.setAccessibleName("Section divider")

    def paintEvent(self, event):
        painter = _painter(self)
        y = self.height() // 2 + .5
        painter.setPen(QColor(t.PARCHMENT_DIVIDER if _light(self) else t.BRASS_MID))
        painter.drawLine(QPointF(0, y), QPointF(self.width(), y))
        draw_diamond(painter, QPointF(self.width() / 2, y), 6,
                     t.BRASS_DARK if _light(self) else t.BRASS_BRIGHT)


class EnamelButton(_DprPainted, QPushButton):
    def __init__(self, text="", parent=None, *, variant="secondary", icon_name=None,
                 surface=None, compact=False):
        super().__init__(text, parent)
        _mark(self, surface)
        self.setFont(t.ui_font())
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setAttribute(Qt.WidgetAttribute.WA_LayoutUsesWidgetRect)
        self.setAttribute(Qt.WidgetAttribute.WA_MacShowFocusRect, False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.icon_name = icon_name
        self._compact = compact
        self._keyboard_focus = False
        self.set_variant(variant)
        if not text and icon_name:
            self.setAccessibleName(icon_name.replace("-", " ").capitalize())

    def focusInEvent(self, event):
        self._keyboard_focus = event.reason() in (
            Qt.FocusReason.TabFocusReason,
            Qt.FocusReason.BacktabFocusReason,
            Qt.FocusReason.ShortcutFocusReason,
        )
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        self._keyboard_focus = False
        super().focusOutEvent(event)
        self.update()

    def set_variant(self, variant):
        if variant not in t.ENAMEL_RAMPS:
            raise ValueError(f"Unknown enamel role: {variant!r}")
        self.variant = variant
        self.update()

    def set_compact(self, compact):
        self._compact = bool(compact)
        self.updateGeometry()
        self.update()

    def sizeHint(self):
        metrics = QFontMetricsF(self.font())
        width = metrics.size(Qt.TextFlag.TextShowMnemonic, self.text()).width()
        if self.icon_name or not self.icon().isNull():
            width += 16 + (6 if self.text() else 0)
        padding = 8 if self._compact else 12
        return QSize(round(width + 26), max(28 if self._compact else 32, round(metrics.height() + padding)))

    def minimumSizeHint(self):
        return QSize(32, self.sizeHint().height())

    def paintEvent(self, event):
        painter = _painter(self)
        light = _light(self)
        enabled = self.isEnabled()
        hovered = self.underMouse() or self.property("showcaseHover") is True
        pressed = self.isDown() or self.property("showcasePressed") is True
        checked = self.isChecked()
        dpr = self.devicePixelRatioF()
        seed = crc32(f"{self.variant}:{self.text()}:{self.icon_name or ''}".encode("utf-8"))
        _ensure_enamel_cache_binding()
        background = _enamel_background(
            self.width(), self.height(), dpr, self.variant, seed,
            enabled, hovered, pressed, checked, light, reduced_decoration(self),
            self.width() >= max(110, self.sizeHint().width() + self.height() - 16),
        )
        painter.drawPixmap(0, 0, background)
        rect = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        if self.hasFocus() and self._keyboard_focus:
            _focus(painter, rect.adjusted(-2, -2, 2, 2), light, 7)

        if enabled:
            ink = t.ENAMEL_RAMPS[self.variant].foreground
        else:
            ink = t.DISABLED_LIGHT_FG if light else t.DISABLED_DARK_FG
        self._paint_content(painter, rect.adjusted(1.5, 1.5, -1.5, -1.5), ink, pressed, dpr)
        painter.end()

    def _paint_content(self, painter, inside, ink, pressed, dpr):
        painter.setFont(self.font())
        painter.setPen(QColor(ink))
        flags = Qt.TextFlag.TextShowMnemonic
        icon = self.icon()
        has_icon = self.icon_name is not None or not icon.isNull()
        available = max(0, int(inside.width() - 12 - (22 if has_icon else 0)))
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, available, flags)
        text_width = QFontMetricsF(self.font()).size(flags, text).width()
        x = inside.center().x() - (text_width + (22 if text and has_icon else 16 if has_icon else 0)) / 2
        y = inside.center().y() + int(pressed)
        painter.setClipRect(inside.adjusted(2, 2, -2, -2))
        if has_icon:
            pixmap = (svg_pixmap(self.icon_name, 16, ink, dpr) if self.icon_name else
                      icon.pixmap(QSize(16, 16), dpr, _icon_mode(self.isEnabled())))
            painter.drawPixmap(QPointF(x, y - 8), pixmap)
            x += 22
        painter.drawText(QRectF(x, y - inside.height() / 2, text_width + 1, inside.height()),
                         int(flags | Qt.AlignmentFlag.AlignVCenter), text)


_ENAMEL_APP_ID = None


def _ensure_enamel_cache_binding():
    global _ENAMEL_APP_ID
    app = QApplication.instance()
    app_id = id(app) if app is not None else None
    if app_id != _ENAMEL_APP_ID:
        _clear_enamel_cache()
        _ENAMEL_APP_ID = app_id
        if app is not None:
            app.aboutToQuit.connect(_clear_enamel_cache)
            app.destroyed.connect(_on_enamel_app_destroyed)


def _clear_enamel_cache():
    _enamel_background.cache_clear()
    _button_skin.cache_clear()


def _on_enamel_app_destroyed(*_args):
    global _ENAMEL_APP_ID
    _clear_enamel_cache()
    _ENAMEL_APP_ID = None


@lru_cache(maxsize=8)
def _button_skin(variant, down):
    # B from the reproducible button_cycles.py --worn bake.
    tone = {"secondary": 0, "primary": 1, "destructive": 2, "accent": 3}[variant]
    state = "pressed" if down else "rest"
    skin = QPixmap(str(t.resource_dir() / "theme" / f"1-{tone}-{state}.png"))
    if variant == "accent" and not skin.isNull():
        # Preserve the dark glyph contrast across the mottled honey brass.
        with QPainter(skin) as painter:
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
            painter.fillRect(skin.rect(), QColor(255, 215, 130, 24))
    return skin


def _draw_button_skin(painter, skin, width, height, studs, hover):
    # The 800 x 224 render has a 752 x 177 face. Keep both ends at
    # their original aspect ratio and stretch only the empty middle.
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    cap = 91 if studs else 30
    end = min(width / 3, round(cap * height / 177))
    for x, w, sx, sw in ((0, end, 24, cap), (end, width - 2 * end, 115, 570),
                         (width - end, end, 776 - cap, cap)):
        painter.drawPixmap(QRectF(x, 0, w, height), skin, QRectF(sx, 30, sw, 177))
    if hover:
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
        painter.fillRect(QRectF(0, 0, width, height), QColor(255, 211, 124, 25))


@lru_cache(maxsize=96)
def _enamel_background(width, height, dpr, variant, seed, enabled, hovered, pressed,
                       checked, light, reduced, studs=False):
    pixmap = QPixmap(max(1, round(width * dpr)), max(1, round(height * dpr)))
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = _painter(pixmap)
    if enabled and not reduced and height >= 26:
        skin = _button_skin(variant, pressed or checked)
        if not skin.isNull():
            _draw_button_skin(painter, skin, width, height, studs, hovered and not pressed)
            painter.end()
            return pixmap
    rect = QRectF(0, 0, width, height).adjusted(3, 3, -3, -3)
    inside = rect.adjusted(1.5, 1.5, -1.5, -1.5)
    ramp = t.ENAMEL_RAMPS[variant]
    if enabled:
        fill = ramp.pressed if pressed or checked else ramp.hover if hovered else ramp.default
        if checked and hovered and not pressed:
            fill = (ramp.default[0], ramp.pressed[1])
        edge = t.PARCHMENT_CONTROL_EDGE if light else (
            t.FOCUS_ON_DARK if variant == "accent" else ramp.rim
        )
    else:
        fill = (t.DISABLED_LIGHT_BG if light else t.DISABLED_DARK_BG,) * 2
        edge = t.PARCHMENT_CONTROL_EDGE if light else t.BRASS_BRIGHT
    outer = QPainterPath()
    outer.addRoundedRect(rect, 6, 6)
    if enabled and variant == "secondary":
        painter.fillPath(outer, QColor(t.SEAM_DARK))
    else:
        painter.fillPath(outer, brushed_brass_gradient(rect) if enabled else QColor(edge))
    painter.strokePath(outer, QPen(QColor(edge), 1))

    inset = QPainterPath()
    inset.addRoundedRect(inside, 4.5, 4.5)
    gradient = QLinearGradient(inside.topLeft(), inside.bottomLeft())
    top, bottom = (QColor(color) for color in fill)
    gradient.setColorAt(0, top)
    gradient.setColorAt(1, bottom)
    painter.fillPath(inset, gradient)
    if enabled and not reduced and variant == "secondary":
        painter.save()
        painter.setClipPath(inset)
        painter.setPen(QColor(245, 223, 186, 19 if not (pressed or checked) else 8))
        painter.drawLine(inside.topLeft() + QPointF(3, .5), inside.topRight() + QPointF(-3, .5))
        painter.restore()
    elif enabled and not reduced:
        _paint_enamel_patina(
            painter, outer, inset, rect, inside,
            seed=seed, variant=variant, hovered=hovered, pressed=pressed or checked,
        )
        # Keep the full patina at the bezel and taper it under the label and icon.
        # Bronze needs more attenuation because its ink is dark.
        quiet = QLinearGradient(inside.topLeft(), inside.bottomLeft())
        shoulder = min(0.2, 2.0 / max(1.0, inside.height()))
        coverage = {"accent": 0.90, "primary": 0.84}.get(variant, 0.78)
        for position, opacity in ((0.0, 0.0), (shoulder, coverage),
                                  (1.0 - shoulder, coverage), (1.0, 0.0)):
            color = QColor.fromRgbF(
                top.redF() + (bottom.redF() - top.redF()) * position,
                top.greenF() + (bottom.greenF() - top.greenF()) * position,
                top.blueF() + (bottom.blueF() - top.blueF()) * position,
                opacity,
            )
            quiet.setColorAt(position, color)
        painter.fillPath(inset, quiet)
    if checked:
        marker = t.BRASS_DARK if light or variant == "accent" else t.BRASS_BRIGHT
        _outline(painter, rect.adjusted(.8, .8, -.8, -.8), marker, 1.3, 5)
    painter.end()
    return pixmap


def _clamp_alpha(value):
    return max(0, min(255, int(round(value))))


def _paint_enamel_patina(painter, outer, inset, rect, inside, *, seed, variant, hovered, pressed):
    """Paint fired-enamel gloss hotspots, antique scuffs/scratches, and worn brass rim polish."""
    rng = Random(seed)
    is_bronze = variant == "accent"
    k = 1.10 if pressed else (1.68 if hovered else 1.55)

    painter.save()
    painter.setClipPath(inset)

    # 1) Curved fired-enamel glass reflection across upper surface + lower depth vignette.
    glaze = QLinearGradient(
        QPointF(inside.left() + inside.width() * 0.10, inside.top()),
        QPointF(inside.left() + inside.width() * 0.32, inside.bottom()),
    )
    glaze.setColorAt(0.0, QColor(255, 251, 240, _clamp_alpha(42 * k)))
    glaze.setColorAt(0.36, QColor(255, 249, 232, _clamp_alpha(18 * k)))
    glaze.setColorAt(0.49, QColor(255, 249, 232, 0))
    glaze.setColorAt(1.0, QColor(10, 6, 3, _clamp_alpha(30 if pressed else 54 * k)))
    painter.fillRect(inside, glaze)

    # 2) Localized shiny specular gloss spot (varies naturally per button seed).
    spot_x = inside.left() + inside.width() * rng.uniform(0.18, 0.44)
    spot_y = inside.top() + inside.height() * rng.uniform(0.08, 0.24)
    spot_r = max(20.0, inside.width() * rng.uniform(0.24, 0.36))
    spot = QRadialGradient(QPointF(spot_x, spot_y), spot_r)
    spot.setColorAt(0.0, QColor(255, 253, 245, _clamp_alpha(46 * k)))
    spot.setColorAt(0.5, QColor(255, 249, 234, _clamp_alpha(16 * k)))
    spot.setColorAt(1.0, QColor(255, 249, 234, 0))
    painter.fillRect(inside, spot)

    # 3) Horizontal brushed-metal micro-streaks for brushed bronze buttons.
    if is_bronze:
        for _ in range(max(10, int(inside.height() * 0.8))):
            by = rng.uniform(inside.top() + 1.5, inside.bottom() - 1.5)
            bx0 = rng.uniform(inside.left(), inside.left() + inside.width() * 0.40)
            bx1 = min(inside.right(), bx0 + rng.uniform(inside.width() * 0.28, inside.width() * 0.78))
            bright = rng.random() < 0.55
            col = (
                QColor(255, 249, 226, _clamp_alpha(rng.randint(16, 30) * k))
                if bright
                else QColor(64, 40, 16, _clamp_alpha(rng.randint(14, 26) * k))
            )
            painter.setPen(QPen(col, 0.55))
            painter.drawLine(QPointF(bx0, by), QPointF(bx1, by))

    # 4) Subtle matte wear scuffs near left/right shoulders and corners.
    painter.setPen(Qt.PenStyle.NoPen)
    for _ in range(5):
        side_left = rng.random() < 0.5
        sx = (
            inside.left() + rng.uniform(3.0, max(6.0, inside.width() * 0.26))
            if side_left
            else inside.right() - rng.uniform(3.0, max(6.0, inside.width() * 0.26))
        )
        sy = inside.top() + rng.uniform(2.0, max(5.0, inside.height() - 2.0))
        sr = rng.uniform(5.5, 13.0)
        scuff = QRadialGradient(QPointF(sx, sy), sr)
        scuff_col = (
            QColor(238, 220, 186, _clamp_alpha(22 * k))
            if not is_bronze
            else QColor(72, 46, 18, _clamp_alpha(26 * k))
        )
        scuff_clear = QColor(scuff_col)
        scuff_clear.setAlpha(0)
        scuff.setColorAt(0.0, scuff_col)
        scuff.setColorAt(1.0, scuff_clear)
        painter.setBrush(scuff)
        painter.drawEllipse(QPointF(sx, sy), sr, sr * rng.uniform(0.5, 0.85))

    # 5) Fine hairline micro-scratches (paired dark groove + offset specular glint).
    for i in range(7):
        if i < 2:
            x0 = (
                inside.left() + rng.uniform(3.0, max(6.0, inside.width() * 0.24))
                if i == 0
                else inside.right() - rng.uniform(7.0, max(12.0, inside.width() * 0.26))
            )
            y0 = inside.top() + rng.uniform(2.5, max(5.0, inside.height() - 3.0))
        else:
            x0 = inside.left() + rng.uniform(inside.width() * 0.08, inside.width() * 0.90)
            y0 = (
                inside.top() + rng.uniform(1.5, 6.5)
                if rng.random() < 0.5
                else inside.bottom() - rng.uniform(1.5, 6.5)
            )
        length = rng.uniform(4.5, 13.0)
        angle = rng.uniform(-0.85, 0.85)
        dx = length * 0.88
        dy = length * angle * 0.60
        p0 = QPointF(x0, y0)
        p1 = QPointF(x0 + dx, y0 + dy)
        ctrl = QPointF((p0.x() + p1.x()) * 0.5, (p0.y() + p1.y()) * 0.5 + rng.uniform(-1.2, 1.2))
        groove = QPainterPath(p0)
        groove.quadTo(ctrl, p1)
        glint = groove.translated(0.45, 0.55)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(
            QPen(QColor(16, 9, 4, _clamp_alpha((48 if is_bronze else 42) * k)), 0.65,
                 cap=Qt.PenCapStyle.RoundCap)
        )
        painter.drawPath(groove)
        painter.setPen(
            QPen(QColor(255, 249, 228, _clamp_alpha((64 if is_bronze else 50) * k)), 0.58,
                 cap=Qt.PenCapStyle.RoundCap)
        )
        painter.drawPath(glint)

    # Top inner specular bevel & bottom shadow recess.
    if not pressed:
        painter.setPen(QPen(QColor(255, 249, 228, _clamp_alpha(76 * min(1.3, k))), 1.0))
        painter.drawLine(inside.topLeft() + QPointF(4.5, 0.8), inside.topRight() + QPointF(-4.5, 0.8))
        painter.setPen(QPen(QColor(12, 7, 4, _clamp_alpha(115 * min(1.3, k))), 1.0))
        painter.drawLine(inside.bottomLeft() + QPointF(4.5, -0.8), inside.bottomRight() + QPointF(-4.5, -0.8))
    painter.restore()

    # 6) Varied brass rim: shiny burnished polish hotspots + dark antique wear nicks.
    rim_clip = outer.subtracted(inset)
    painter.save()
    painter.setClipPath(rim_clip)
    for fx, fy, radius, alpha in (
        (rng.uniform(0.10, 0.28), 0.0, 20.0, _clamp_alpha(155 * k)),
        (rng.uniform(0.72, 0.90), 1.0, 16.0, _clamp_alpha(115 * k)),
    ):
        gx = rect.left() + rect.width() * fx
        gy = rect.top() + rect.height() * fy
        gleam = QRadialGradient(QPointF(gx, gy), radius)
        gleam.setColorAt(0.0, QColor(255, 252, 236, alpha))
        gleam.setColorAt(1.0, QColor(255, 252, 236, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gleam)
        painter.drawEllipse(QPointF(gx, gy), radius, radius * 0.75)

    for _ in range(5):
        nx = rect.left() + rect.width() * rng.uniform(0.06, 0.94)
        ny = rect.top() if rng.random() < 0.45 else rect.bottom()
        nw = rng.uniform(2.0, 5.5)
        painter.setPen(
            QPen(QColor(34, 20, 8, _clamp_alpha(rng.randint(95, 145) * min(1.3, k))), 1.35,
                 cap=Qt.PenCapStyle.RoundCap)
        )
        painter.drawLine(QPointF(nx, ny - 0.8), QPointF(nx + nw, ny + 0.8))
    painter.restore()


def _icon_mode(enabled):
    return QIcon.Mode.Normal if enabled else QIcon.Mode.Disabled


class BrassToggleSwitch(QAbstractButton):
    def __init__(self, text="", parent=None, *, checked=False, surface=None):
        super().__init__(parent)
        _mark(self, surface)
        self.setText(text)
        self.setFont(t.ui_font())
        self.setCheckable(True)
        self._pos = 1.0 if checked else 0.0
        self._keyboard_focus = False
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(230)
        self._anim.setEasingCurve(QEasingCurve.Type.OutBack)
        self._anim.valueChanged.connect(self._on_anim_value)
        self.setChecked(checked)
        self.toggled.connect(self._start_anim)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setAttribute(Qt.WidgetAttribute.WA_MacShowFocusRect, False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _on_anim_value(self, value):
        self._pos = float(value)
        self.update()

    def _start_anim(self, checked):
        target = 1.0 if checked else 0.0
        self._anim.stop()
        if not self.isVisible() or reduced_decoration(self):
            self._pos = target
            self.update()
            return
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(target)
        self._anim.start()

    def setChecked(self, checked):
        super().setChecked(checked)
        if self.signalsBlocked() or not self.isVisible() or reduced_decoration(self):
            self._anim.stop()
            self._pos = 1.0 if checked else 0.0
            self.update()

    def hideEvent(self, event):
        if self._anim.state() == QVariantAnimation.State.Running:
            self._anim.stop()
            self._pos = 1.0 if self.isChecked() else 0.0
        super().hideEvent(event)

    def sizeHint(self):
        text_w = self.fontMetrics().horizontalAdvance(self.text())
        return QSize(108 + (10 + text_w if text_w else 0), 38)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
            if not event.isAutoRepeat():
                self.setDown(True)
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
            if not event.isAutoRepeat() and self.isDown():
                self.click()
            return
        super().keyReleaseEvent(event)

    def focusInEvent(self, event):
        self._keyboard_focus = event.reason() in (
            Qt.FocusReason.TabFocusReason,
            Qt.FocusReason.BacktabFocusReason,
            Qt.FocusReason.ShortcutFocusReason,
        )
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        self.setDown(False)
        self._keyboard_focus = False
        super().focusOutEvent(event)
        self.update()

    def paintEvent(self, event):
        painter = _painter(self)
        light = _light(self)
        enabled = self.isEnabled()
        minimal = reduced_decoration(self)
        p_raw = (1.0 if self.isChecked() else 0.0) if minimal else self._pos
        p = max(-0.10, min(1.10, p_raw))
        p01 = max(0.0, min(1.0, p_raw))

        label_width = self.fontMetrics().horizontalAdvance(self.text())
        x = label_width + 10 if self.text() else 3
        plate = QRectF(x, self.height() / 2 - 14.0, 102.0, 28.0)

        ink = t.INK_ON_PARCHMENT if light else t.INK_ON_DARK
        if not enabled:
            ink = t.DISABLED_LIGHT_FG if light else t.DISABLED_DARK_FG

        if self.hasFocus() and self._keyboard_focus:
            _focus(painter, plate.adjusted(-2.5, -2.5, 2.5, 2.5), light, 8)

        # Riveted antique-brass mounting plate
        if enabled:
            plate_grad = QLinearGradient(plate.topLeft(), plate.bottomLeft())
            hover_lift = 12 if self.underMouse() else 0
            plate_grad.setColorAt(0.0, QColor(min(255, 126 + hover_lift), min(255, 96 + hover_lift), 55))
            plate_grad.setColorAt(0.18, QColor(min(255, 194 + hover_lift), min(255, 156 + hover_lift), 93))
            plate_grad.setColorAt(0.58, QColor(126, 95, 53))
            plate_grad.setColorAt(1.0, QColor(74, 53, 28))
            painter.setBrush(plate_grad)
            painter.setPen(QPen(QColor("#22170E"), 1.2))
        else:
            painter.setBrush(QColor(t.DISABLED_LIGHT_BG if light else t.DISABLED_DARK_BG))
            painter.setPen(QPen(QColor(t.PARCHMENT_CONTROL_EDGE if light else t.BRASS_DARK), 1.0))
        painter.drawRoundedRect(plate, 6.0, 6.0)

        if enabled and not minimal:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(255, 240, 200, 72), 0.8))
            painter.drawRoundedRect(plate.adjusted(1.2, 1.2, -1.2, -1.2), 5.0, 5.0)
            for rx, ry in (
                (plate.left() + 4.2, plate.top() + 4.2),
                (plate.right() - 4.2, plate.top() + 4.2),
                (plate.left() + 4.2, plate.bottom() - 4.2),
                (plate.right() - 4.2, plate.bottom() - 4.2),
            ):
                painter.setBrush(QColor("#E8CC8E"))
                painter.setPen(QPen(QColor("#362511"), 0.7))
                painter.drawEllipse(QPointF(rx, ry), 1.5, 1.5)

        # Recessed glowing emerald indicator jewel on the left bezel
        jewel_c = QPointF(plate.left() + 14.5, plate.center().y())
        bezel = QLinearGradient(jewel_c - QPointF(0, 6.5), jewel_c + QPointF(0, 6.5))
        bezel.setColorAt(0.0, QColor("#4A351B" if enabled else "#3A3128"))
        bezel.setColorAt(1.0, QColor("#E2C27E" if enabled else "#6C5E50"))
        painter.setBrush(bezel)
        painter.setPen(QPen(QColor("#1D140D"), 0.9))
        painter.drawEllipse(jewel_c, 6.4, 6.4)

        if enabled and not minimal and p01 > 0.05:
            halo = QRadialGradient(jewel_c, 10.5)
            halo.setColorAt(0.0, QColor(86, 224, 146, int(118 * p01)))
            halo.setColorAt(1.0, QColor(86, 224, 146, 0))
            painter.setBrush(halo)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(jewel_c, 10.5, 10.5)

        if enabled:
            jr = int(42 + (78 - 42) * p01)
            jg = int(38 + (212 - 38) * p01)
            jb = int(35 + (134 - 35) * p01)
            lens = QRadialGradient(jewel_c - QPointF(1.5, 1.7), 5.8)
            lens.setColorAt(0.0, QColor(min(255, jr + 135), min(255, jg + 75), min(255, jb + 95)))
            lens.setColorAt(0.55, QColor(jr, jg, jb))
            lens.setColorAt(1.0, QColor(max(0, jr - 30), max(0, jg - 75), max(0, jb - 45)))
            painter.setBrush(lens)
        else:
            painter.setBrush(QColor("#4C433A"))
        painter.setPen(QPen(QColor("#1D140D"), 0.8))
        painter.drawEllipse(jewel_c, 4.6, 4.6)

        if enabled and not minimal:
            painter.setBrush(QColor(255, 255, 255, 195))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(jewel_c - QPointF(1.4, 1.5), 1.15, 0.85)

        # Recessed dark machined mechanical slot
        slot = QRectF(plate.left() + 26.0, plate.top() + 7.0, plate.width() - 35.0, plate.height() - 14.0)
        slot_grad = QLinearGradient(slot.topLeft(), slot.bottomLeft())
        slot_grad.setColorAt(0.0, QColor("#0C0907"))
        slot_grad.setColorAt(0.6, QColor("#1F1813"))
        slot_grad.setColorAt(1.0, QColor("#33271D"))
        painter.setBrush(slot_grad)
        painter.setPen(QPen(QColor("#1A130D"), 1.0))
        painter.drawRoundedRect(slot, 5.0, 5.0)

        # Subtle emerald detent accent on the ON end of the slot
        if enabled:
            glow_w = 21.0
            glow_rect = QRectF(slot.right() - glow_w - 1.5, slot.top() + 1.5, glow_w, slot.height() - 3.0)
            painter.setBrush(QColor(42, 162, 98, int(20 + 165 * p01)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(glow_rect, 3.8, 3.8)

        # High-contrast ON / OFF markings inside the exposed side of the recessed slot
        small = t.ui_font(8.5)
        small.setBold(True)
        painter.setFont(small)
        if p01 > 0.35:
            alpha = int(245 * min(1.0, (p01 - 0.25) / 0.55))
            painter.setPen(QColor(246, 236, 212, alpha) if enabled else QColor(t.DISABLED_DARK_FG))
            painter.drawText(slot.adjusted(5, 0, -25, 0),
                             int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), "ON")
        if p01 < 0.65:
            alpha = int(245 * min(1.0, (0.75 - p01) / 0.55))
            painter.setPen(QColor(214, 200, 178, alpha) if enabled else QColor(t.DISABLED_DARK_FG))
            painter.drawText(slot.adjusted(25, 0, -4, 0),
                             int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight), "OFF")

        # Visible pivoting 3D brass lever arm
        pivot = slot.center()
        theta = -1.04 + 2.08 * p
        arm_dx = math.sin(theta) * 26.5
        arm_dy = -math.cos(theta) * 3.8
        grip_center = QPointF(pivot.x() + arm_dx, pivot.y() + arm_dy)

        if not minimal:
            painter.setPen(QPen(QColor(0, 0, 0, 95), 5.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(pivot + QPointF(0, 2.2), grip_center + QPointF(1.3, 4.0))

        knuckle = QRadialGradient(pivot - QPointF(1.4, 1.4), 7.0)
        knuckle.setColorAt(0.0, QColor("#F0D79E" if enabled else "#8B7D6E"))
        knuckle.setColorAt(0.58, QColor("#8F6C38" if enabled else "#5E5348"))
        knuckle.setColorAt(1.0, QColor("#3A2813"))
        painter.setBrush(knuckle)
        painter.setPen(QPen(QColor("#22170D"), 0.9))
        painter.drawEllipse(pivot, 5.0, 5.0)

        shaft_grad = QLinearGradient(pivot, grip_center)
        if enabled:
            shaft_grad.setColorAt(0.0, QColor("#7A5B2F"))
            shaft_grad.setColorAt(0.5, QColor("#F2D99C"))
            shaft_grad.setColorAt(1.0, QColor("#A27B3F"))
        else:
            shaft_grad.setColorAt(0.0, QColor("#584E45"))
            shaft_grad.setColorAt(1.0, QColor("#7C7064"))
        painter.setPen(QPen(QColor("#2A1D0E"), 6.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(pivot, grip_center)
        painter.setPen(QPen(shaft_grad, 4.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(pivot, grip_center)

        # Upright (zero angular tilt) chunky brass-capped enamel T-bar handle
        pop = 1.0 + (0.0 if minimal else 0.14 * math.cos(theta))
        bw = 11.0 * pop
        bh = 22.0 * pop
        barrel = QRectF(grip_center.x() - bw / 2, grip_center.y() - bh / 2, bw, bh)

        if not minimal:
            painter.setBrush(QColor(0, 0, 0, 98))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(barrel.translated(1.4, 2.2), 4.2, 4.2)

        painter.setBrush(brushed_brass_gradient(barrel) if enabled else QColor("#6C6054"))
        painter.setPen(QPen(QColor("#24180D"), 1.1))
        painter.drawRoundedRect(barrel, 4.0, 4.0)

        enamel_band = barrel.adjusted(1.5, 4.0, -1.5, -4.0)
        band_grad = QLinearGradient(enamel_band.topLeft(), enamel_band.topRight())
        if not enabled:
            band_grad.setColorAt(0.0, QColor("#4A423A"))
            band_grad.setColorAt(1.0, QColor("#5E544B"))
        elif p01 >= 0.5:
            band_grad.setColorAt(0.0, QColor("#144229"))
            band_grad.setColorAt(0.45, QColor("#2E8F59"))
            band_grad.setColorAt(1.0, QColor("#0F311E"))
        else:
            band_grad.setColorAt(0.0, QColor("#4A1416"))
            band_grad.setColorAt(0.45, QColor("#9F3538"))
            band_grad.setColorAt(1.0, QColor("#3A0E10"))
        painter.setBrush(band_grad)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(enamel_band, 2.0, 2.0)

        if enabled and not minimal:
            painter.setBrush(QColor(255, 248, 232, 95))
            painter.drawRoundedRect(enamel_band.adjusted(1.5, 1.0, -enamel_band.width() * 0.55, -1.0), 1.0, 1.0)

        if self.text():
            painter.setFont(self.font())
            painter.setPen(QColor(ink))
            painter.drawText(QRectF(0, 0, label_width + 1, self.height()),
                             int(Qt.AlignmentFlag.AlignVCenter), self.text())


class BrassCheckBox(QCheckBox):
    def __init__(self, text="", parent=None, *, surface=None):
        super().__init__(text, parent)
        _mark(self, surface)
        self.setFont(t.ui_font())
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 36,
                     max(28, self.fontMetrics().height() + 8))

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        option = QStyleOptionButton()
        self.initStyleOption(option)
        painter = _painter(self)
        light = _light(self)
        rect = QRectF(3.5, self.height() / 2 - 8, 16, 16)
        if self.layoutDirection() == Qt.LayoutDirection.RightToLeft:
            rect.moveRight(self.width() - 3.5)
        checked = self.checkState() != Qt.CheckState.Unchecked
        ink = t.INK_ON_PARCHMENT if light else t.INK_ON_DARK
        edge = t.PARCHMENT_CONTROL_EDGE if light else t.BRASS_MID
        if not self.isEnabled():
            fill = t.DISABLED_LIGHT_BG if light else t.DISABLED_DARK_BG
            ink = t.DISABLED_LIGHT_FG if light else t.DISABLED_DARK_FG
            glyph = ink
        elif checked:
            fill = t.BRASS_BRIGHT if self.underMouse() else t.AMBER_LABEL_FILL
            glyph = t.INK_ON_PARCHMENT
        else:
            fill = t.PARCHMENT_INPUT if light else t.LEATHER_DEEP
            if self.underMouse():
                fill = t.PARCHMENT_HEADER if light else t.LEATHER_RAISED
            glyph = ink
        painter.setBrush(QColor(fill))
        painter.setPen(QPen(QColor(edge), 1))
        painter.drawRoundedRect(rect, 2, 2)
        if option.state & QStyle.StateFlag.State_Sunken:
            _outline(painter, rect.adjusted(1, 1, -1, -1), edge, 1, 2)
        if self.checkState() == Qt.CheckState.Checked:
            draw_checkmark(painter, rect, glyph)
        elif self.checkState() == Qt.CheckState.PartiallyChecked:
            painter.fillRect(rect.adjusted(4, 7, -4, -7), QColor(glyph))
        if self.hasFocus():
            _focus(painter, rect.adjusted(-2, -2, 2, 2), light, 3)
        text_rect = QRectF(self.rect())
        rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        alignment = Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft
        if rtl:
            text_rect.adjust(0, 0, -27, 0)
        else:
            text_rect.adjust(27, 0, 0, 0)
        painter.setFont(self.font())
        painter.setPen(QColor(ink))
        painter.drawText(text_rect, int(alignment | Qt.AlignmentFlag.AlignVCenter |
                                        Qt.TextFlag.TextShowMnemonic), self.text())


class _SegmentButton(EnamelButton):
    def paintEvent(self, event):
        painter = _painter(self)
        light = _light(self)
        enabled = self.isEnabled()
        hovered = self.underMouse() or self.property("showcaseHover") is True
        pressed = self.isDown() or self.property("showcasePressed") is True
        checked = self.isChecked()
        rect = QRectF(self.rect()).adjusted(2.5, 2.5, -2.5, -2.5)
        ink = t.INK_ON_PARCHMENT if light else t.INK_ON_DARK
        fill = None
        if not enabled:
            ink = t.DISABLED_LIGHT_FG if light else t.DISABLED_DARK_FG
            if checked:
                fill = t.DISABLED_LIGHT_BG if light else t.DISABLED_DARK_BG
        elif checked:
            if light:
                fill = "#523A25" if pressed else "#795B38" if hovered else "#6C5030"
                ink = t.INK_ON_DARK
            else:
                fill = "#AF8A50" if pressed else t.FOCUS_ON_DARK if hovered else t.BRASS_BRIGHT
                ink = t.INK_ON_PARCHMENT
        elif hovered or pressed:
            fill = t.PARCHMENT_ALT_ROW if light else t.LEATHER_RAISED

        if fill is not None:
            pill = QPainterPath()
            pill.addRoundedRect(rect, 4, 4)
            if checked:
                painter.fillPath(pill.translated(.5, 1), QColor(16, 9, 4, 85))
            painter.fillPath(pill, QColor(fill))
        if self.hasFocus() and self._keyboard_focus:
            focus_rect = rect.adjusted(-1.5, -1.5, 1.5, 1.5)
            focus_ink = t.INK_ON_PARCHMENT if light else t.INK_ON_DARK
            _outline(painter, focus_rect, focus_ink, 1.5, 5)
        self._paint_content(painter, rect, ink, pressed, self.devicePixelRatioF())


class SegmentedToggleGroup(QWidget):
    currentChanged = pyqtSignal(int)

    def __init__(self, labels, parent=None, *, surface=None, current=0):
        super().__init__(parent)
        _mark(self, surface)
        self.setAccessibleName("Segmented control")
        self.button_group = QButtonGroup(self)
        self.button_group.setExclusive(True)
        self.buttons = []
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 2, 3, 2)
        layout.setSpacing(0)
        for i, label in enumerate(labels):
            button = _SegmentButton(label, self, compact=True)
            button.setCheckable(True)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.toggled.connect(lambda on, b=button: self._sync_button(b, on))
            button.installEventFilter(self)
            self.button_group.addButton(button, i)
            self.buttons.append(button)
            layout.addWidget(button)
        self.button_group.idToggled.connect(self._emit_current)
        if self.buttons:
            self.setCurrentIndex(current)

    def _sync_button(self, button, checked):
        index = self.button_group.id(button)
        tab_stop = checked or (index == 0 and self.currentIndex() == -1)
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus if tab_stop else Qt.FocusPolicy.ClickFocus)
        button.update()

    def _emit_current(self, index, checked):
        if checked:
            self.currentChanged.emit(index)

    def currentIndex(self):
        return self.button_group.checkedId()

    def setCurrentIndex(self, index):
        button = self.button_group.button(index)
        if button is None:
            raise IndexError(index)
        button.setChecked(True)
        for button in self.buttons:
            self._sync_button(button, button.isChecked())

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress and obj in self.buttons:
            key = event.key()
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                obj.click()
                return True
            order = self.buttons if self.layoutDirection() == Qt.LayoutDirection.LeftToRight else self.buttons[::-1]
            direction = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1,
                         Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1}.get(key)
            if direction is not None:
                start = order.index(obj)
                candidates = [order[(start + direction * i) % len(order)] for i in range(1, len(order) + 1)]
            elif key in (Qt.Key.Key_Home, Qt.Key.Key_End):
                candidates = order if key == Qt.Key.Key_Home else order[::-1]
            else:
                return super().eventFilter(obj, event)
            for button in candidates:
                if button.isEnabled() and not button.isHidden():
                    button.setChecked(True)
                    button.setFocus(Qt.FocusReason.TabFocusReason)
                    break
            return True
        return super().eventFilter(obj, event)

    def paintEvent(self, event):
        painter = _painter(self)
        light = _light(self)
        rect = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        track = QPainterPath()
        track.addRoundedRect(rect, 6, 6)
        groove = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        groove.setColorAt(0, QColor("#D6C2A0" if light else "#150F0C"))
        groove.setColorAt(.45, QColor("#E5D6BA" if light else t.LEATHER_DEEP))
        groove.setColorAt(1, QColor("#EBDCBE" if light else t.LEATHER_BASE))
        painter.fillPath(track, groove)
        edge = t.PARCHMENT_CONTROL_EDGE if light else t.SCROLL_THUMB_HOVER
        _outline(painter, rect, edge, 1, 6)
        painter.setPen(QColor(t.PARCHMENT_DIVIDER if light else t.SEAM_DARK))
        segments = sorted((button.x() for button in self.buttons if not button.isHidden()))
        for x in segments[1:]:
            painter.drawLine(QPointF(x - .5, rect.top() + 6), QPointF(x - .5, rect.bottom() - 6))


class ScopeBadge(QLabel):
    def __init__(self, text, parent=None, *, kind="authored"):
        super().__init__(text, parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFont(t.ui_font(11))
        self.set_kind(kind)

    def set_kind(self, kind):
        ink, fill = t.BADGE_COLORS[kind]
        self.kind = kind
        self.setStyleSheet(f"QLabel {{ color: {ink}; background: {fill}; "
                           "border-radius: 8px; padding: 3px 8px; }")


class StyledMenu(_DprPainted, QMenu):
    def __init__(self, title="", parent=None):
        super().__init__(title, parent)
        _mark(self, "dark")
        _set_menu_style(self)

    def add_header(self, text):
        action = QWidgetAction(self)
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        font = t.ui_font(11)
        font.setBold(True)
        label.setFont(font)
        label.setStyleSheet(f"color: {t.FOCUS_ON_DARK}; padding: 6px 10px;")
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        action.setDefaultWidget(label)
        action.setEnabled(False)
        self.addAction(action)
        return action

    def addMenu(self, menu, *args):
        if isinstance(menu, str) or args:
            title = args[0] if args else menu
            submenu = StyledMenu(title, self)
            if args:
                submenu.setIcon(menu)
            super().addMenu(submenu)
            return submenu
        if self._owns_submenu(menu):
            self.style_submenu(menu, owner=self)
        return super().addMenu(menu)

    @staticmethod
    def _owns_submenu(menu, owner=None):
        if menu is None or menu.property("_audience_view") or menu.property("_legacy_themed"):
            return False
        if menu.styleSheet().strip() and not menu.property("_v13_themed"):
            return False
        parent = menu.parentWidget()
        if parent is None:
            return True
        cur = parent
        while cur is not None:
            if cur.property("_legacy_themed") or cur.property("_audience_view"):
                return False
            if (
                isinstance(cur, (QDialog, QMenu))
                and cur.styleSheet().strip()
                and not cur.property("_v13_themed")
            ):
                return False
            if cur is owner or cur.property("_v13_themed"):
                return True
            cur = cur.parentWidget()
        return False

    @classmethod
    def style_submenu(cls, menu, owner=None):
        if not cls._owns_submenu(menu, owner=owner):
            return
        _mark(menu, "dark")
        if not isinstance(menu, cls) and not hasattr(menu, "_v13_menu_painter"):
            _set_menu_style(menu)
            menu._v13_menu_painter = _ExistingMenuPainter(menu)
        for action in menu.actions():
            if action.menu() is not None and cls._owns_submenu(action.menu(), owner=menu):
                cls.style_submenu(action.menu(), owner=menu)

    def actionEvent(self, event):
        super().actionEvent(event)
        menu = event.action().menu()
        if event.type() == QEvent.Type.ActionAdded and menu is not None:
            if self._owns_submenu(menu, owner=self):
                self.style_submenu(menu, owner=self)

    def paintEvent(self, event):
        _paint_menu(self)


def _set_menu_style(menu):
    menu.setFont(t.ui_font())
    menu.setStyleSheet(f"""
        QMenu {{ background: {t.LEATHER_BASE}; color: {t.INK_ON_DARK};
                border: 1px solid {t.BRASS_MID}; padding: 5px; }}
        QMenu::item {{ padding: 6px 27px 6px 25px; }}
        QMenu::separator {{ height: 1px; margin: 4px 6px; }}
    """)


class _ExistingMenuPainter(QObject):
    def __init__(self, menu):
        super().__init__(menu)
        menu.installEventFilter(self)

    def eventFilter(self, menu, event):
        if event.type() == QEvent.Type.Paint:
            _paint_menu(menu)
            return True
        if event.type() == QEvent.Type.ActionAdded and event.action().menu() is not None:
            StyledMenu.style_submenu(event.action().menu(), owner=menu)
        elif event.type() in DPR_CHANGE_EVENTS:
            menu.update()
        return False


def _paint_menu(menu):
    painter = _painter(menu)
    painter.fillRect(menu.rect(), QColor(t.LEATHER_BASE))
    _outline(painter, QRectF(menu.rect()).adjusted(.5, .5, -.5, -.5), t.BRASS_MID)
    dpr = menu.devicePixelRatioF()
    for action in menu.actions():
        rect = QRectF(menu.actionGeometry(action))
        if rect.isEmpty() or isinstance(action, QWidgetAction):
            continue
        if action.isSeparator():
            painter.setPen(QColor(t.BRASS_MID))
            painter.drawLine(rect.center() - QPointF(rect.width() / 2 - 6, 0),
                             rect.center() + QPointF(rect.width() / 2 - 6, 0))
            continue
        selected = action.isEnabled() and action == menu.activeAction()
        ink = t.INK_ON_PARCHMENT if selected else t.INK_ON_DARK
        caption = ink if selected else t.INK_MUTED_DARK
        if selected:
            painter.fillRect(rect, QColor(t.BRASS_BRIGHT))
        elif not action.isEnabled():
            painter.fillRect(rect, QColor(t.DISABLED_DARK_BG))
            ink = caption = t.DISABLED_DARK_FG
        marker = QRectF(rect.left() + 6, rect.center().y() - 8, 16, 16)
        if action.isChecked():
            draw_checkmark(painter, marker, ink)
        elif not action.icon().isNull():
            pixmap = action.icon().pixmap(QSize(16, 16), dpr, _icon_mode(action.isEnabled()))
            pix_dpr = max(1.0, float(pixmap.devicePixelRatio()))
            tint = QPainter(pixmap)
            tint.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            tint.fillRect(QRectF(0, 0, pixmap.width() / pix_dpr, pixmap.height() / pix_dpr), QColor(ink))
            tint.end()
            painter.drawPixmap(marker.topLeft(), pixmap)
        base_font = action.font().resolve(menu.font())
        painter.setFont(base_font)
        painter.setPen(QColor(ink))
        text, _, explicit_shortcut = action.text().partition("\t")
        shortcut = explicit_shortcut or action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
        painter.drawText(rect.adjusted(26, 0, -25, 0),
                         int(Qt.TextFlag.TextShowMnemonic | Qt.AlignmentFlag.AlignVCenter), text)
        if shortcut:
            painter.setPen(QColor(caption))
            painter.drawText(rect.adjusted(25, 0, -9, 0),
                             int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), shortcut)
        if action.menu() is not None:
            arrow = QRectF(rect.right() - 18, rect.center().y() - 5, 10, 10)
            draw_chevron(painter, arrow, ink, "right")


class ParchmentNoteEdit(QPlainTextEdit):
    """Plain text with notebook lines laid out against the visible document."""

    def __init__(self, parent=None, *, ruled=True):
        super().__init__(parent)
        self._ruled = bool(ruled)
        _mark(self, "light")
        self.setPalette(theme_palette(True))
        self.setFont(t.heading_font(13, bold=False))
        self.document().setDocumentMargin(18)
        self.viewport().setAutoFillBackground(False)
        self.setStyleSheet(
            f"ParchmentNoteEdit {{"
            f"background: transparent; color: {t.INK_ON_PARCHMENT};"
            f"border: 1px solid transparent; border-radius: 3px; padding: 0;"
            f"selection-background-color: {t.BRASS_BRIGHT};"
            f"selection-color: {t.INK_ON_PARCHMENT};"
            f"placeholder-text-color: {t.INK_MUTED_PARCHMENT}; }}"
            f"ParchmentNoteEdit:focus {{ border-color: {t.FOCUS_ON_LIGHT}; }}"
        )
        self.verticalScrollBar().valueChanged.connect(self.viewport().update)
        self.textChanged.connect(self.viewport().update)

    def event(self, event):
        if event.type() in DPR_CHANGE_EVENTS:
            self.viewport().update()
        return super().event(event)

    def paintEvent(self, event):
        viewport = self.viewport()
        painter = _painter(viewport)
        painter.setClipRegion(event.region())
        minimal = reduced_decoration(self)
        if not isinstance(self.parentWidget(), ParchmentSheet):
            image = bake_parchment_sheet(viewport.width(), viewport.height(), self.devicePixelRatioF(),
                                         29, reduced=minimal)
            painter.drawImage(QPointF(), image)
        if self._ruled and not minimal:
            self._draw_rules(painter, viewport.width(), viewport.height())
        painter.end()
        super().paintEvent(event)

    def _draw_rules(self, painter, width, height):
        painter.setPen(QPen(QColor(*PARCHMENT_RULE_INK), .5))
        block = self.firstVisibleBlock()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        metrics = self.fontMetrics()
        pitch = metrics.lineSpacing()
        y = top + metrics.height()
        while block.isValid() and top < height:
            bounds = self.blockBoundingRect(block)
            if block.isVisible():
                layout = block.layout()
                for index in range(layout.lineCount()):
                    line = layout.lineAt(index)
                    y = top + line.y() + line.height()
                    if y >= height:
                        break
                    if y >= 4:
                        painter.drawLine(QPointF(2, y), QPointF(width - 3, y))
            top += bounds.height()
            block = block.next()
        y += pitch
        while y < height - 3:
            painter.drawLine(QPointF(2, y), QPointF(width - 3, y))
            y += pitch
        painter.setPen(QPen(QColor(*PARCHMENT_MARGIN_INK), .65))
        painter.drawLine(QPointF(10, 3), QPointF(10, height - 3))


class ThemedMiniTimeline(_DprPainted, QWidget):
    seekRequested = pyqtSignal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        _mark(self, "dark")
        self.setAccessibleName("Campaign timeline")
        self.setAccessibleDescription("Use Left and Right to move the playhead.")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFont(t.ui_font(11, tabular=True))
        self.playhead = .57
        self.selected_lane = "Image"
        self._hidden_lanes = set()
        self.setMinimumSize(390, 156)

    def sizeHint(self):
        return QSize(520, 164)

    def set_playhead(self, progress):
        self.playhead = min(1., max(0., progress))
        self.update()

    def set_lane_hidden(self, lane, hidden):
        if lane not in t.TIMELINE_CLIP_FILLS:
            raise KeyError(lane)
        if hidden:
            self._hidden_lanes.add(lane)
        else:
            self._hidden_lanes.discard(lane)
        self.update()

    def _seek(self, progress):
        self.set_playhead(progress)
        self.seekRequested.emit(self.playhead)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if pos.y() >= 28:
                row = min(2, (int(pos.y()) - 28) // 37)
                self.selected_lane = tuple(t.TIMELINE_CLIP_FILLS)[row]
            self._seek((pos.x() - 69) / (self.width() - 82))
        else:
            super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self._seek(self.playhead + (.025 if event.key() == Qt.Key.Key_Right else -.025))
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        painter = _painter(self)
        painter.fillRect(self.rect(), QColor(t.LEATHER_DEEP))
        painter.setFont(self.font())
        width = self.width() - 82
        x0 = 69
        for i in range(5):
            x = x0 + width * i / 4
            painter.setPen(QColor(t.INK_MUTED_DARK))
            painter.drawText(QPointF(min(x, self.width() - 35), 18), f"{i:02}:00")
            painter.setPen(QColor(t.LEATHER_STITCH))
            painter.drawLine(QPointF(x, 24), QPointF(x, 139))
        skip_x = x0 + width * .71
        skip_width = width * .27
        amber = t.AMBER_LABEL_FILL
        tint = QColor(amber)
        tint.setAlpha(55)
        clips = ((.03, .42, "Citadel", "image"), (.12, .72, "Arrival", "music"),
                 (.40, .31, "Gate ambush", "crossed-swords"))
        for i, ((lane, color), (start, length, text, icon)) in enumerate(zip(t.TIMELINE_CLIP_FILLS.items(), clips)):
            y = 28 + 37 * i
            painter.fillRect(QRectF(x0, y, width, 32), QColor(t.LEATHER_BASE))
            painter.fillRect(QRectF(skip_x, y, skip_width, 32), tint)
            painter.setPen(QColor(t.INK_ON_DARK))
            painter.drawText(QRectF(9, y, 58, 32), int(Qt.AlignmentFlag.AlignVCenter), lane)
            rect = QRectF(x0 + start * width, y + 3, length * width if i < 2 else 112, 26)
            hidden = lane in self._hidden_lanes
            painter.fillRect(rect, QColor(t.TIMELINE_HIDDEN_FILL if hidden else color))
            edge = t.FOCUS_ON_DARK if lane == self.selected_lane else t.INK_ON_DARK
            if hidden:
                painter.fillRect(rect, QBrush(QColor(194, 160, 105, 24), Qt.BrushStyle.BDiagPattern))
                painter.setPen(QPen(QColor(t.BRASS_BRIGHT), 1, Qt.PenStyle.DashLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(rect)
                icon, text = "eye-hidden", "Hidden"
            else:
                _outline(painter, rect, edge)
            painter.drawPixmap(rect.topLeft() + QPointF(6, 6),
                               svg_pixmap(icon, 14, t.INK_ON_DARK, self.devicePixelRatioF()))
            painter.setPen(QColor(t.INK_ON_DARK))
            painter.drawText(rect.adjusted(24, 0, -3, 0), int(Qt.AlignmentFlag.AlignVCenter), text)
        _outline(painter, QRectF(skip_x, 28, skip_width, 106), amber)
        label = QRectF(skip_x, 139, skip_width, 18)
        painter.fillRect(label, QColor(amber))
        painter.setPen(QColor(t.INK_ON_PARCHMENT))
        painter.drawText(label, int(Qt.AlignmentFlag.AlignCenter), "Skip range")
        x = x0 + width * self.playhead
        painter.setPen(QPen(QColor(t.LEATHER_DEEP), 3))
        painter.drawLine(QPointF(x, 26), QPointF(x, 138))
        painter.setPen(QColor(t.TIMELINE_PLAYHEAD))
        painter.drawLine(QPointF(x, 26), QPointF(x, 138))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(t.TIMELINE_PLAYHEAD))
        painter.drawPolygon(QPolygonF([QPointF(x - 5, 20), QPointF(x + 5, 20), QPointF(x, 27)]))
        if self.hasFocus():
            _focus(painter, QRectF(self.rect()).adjusted(1, 1, -1, -1), False, 3)


def _draw_mini_rivet(painter, center: QPointF, radius: float = 2.6):
    """Paint a tiny 3D antique-brass rivet head."""
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(18, 12, 7, 165))
    painter.drawEllipse(center + QPointF(0.4, 0.7), radius + 0.6, radius + 0.6)
    dome = QRadialGradient(center - QPointF(radius * 0.35, radius * 0.35), radius * 1.55)
    dome.setColorAt(0.0, QColor("#F8E8BC"))
    dome.setColorAt(0.45, QColor("#C69F59"))
    dome.setColorAt(1.0, QColor("#5F4520"))
    painter.setBrush(dome)
    painter.setPen(QPen(QColor("#3E2B12"), 0.7))
    painter.drawEllipse(center, radius, radius)
    painter.restore()


class RivetedBrassPlaque(_DprPainted, QWidget):
    """Riveted antique-brass or deep-emerald engraved nameplate."""

    def __init__(self, text: str = "", parent=None, *, variant: str = "brass"):
        super().__init__(parent)
        self._text = text
        self._variant = variant if variant in ("brass", "emerald") else "brass"
        _mark(self, "light" if self._variant == "brass" else "dark")
        font = t.display_font(12 if self._variant == "emerald" else 13.5)
        font.setLetterSpacing(font.SpacingType.AbsoluteSpacing, 1.3 if self._variant == "emerald" else 0.9)
        self.setFont(font)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(text)

    def setText(self, text: str) -> None:
        self._text = text
        self.setAccessibleName(text)
        self.updateGeometry()
        self.update()

    def text(self) -> str:
        return self._text

    def sizeHint(self) -> QSize:
        fm = QFontMetricsF(self.font())
        w = fm.horizontalAdvance(self._text.upper()) + 44
        h = 26 if self._variant == "emerald" else 30
        return QSize(max(132, round(w)), h)

    def paintEvent(self, event) -> None:
        painter = _painter(self)
        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        radius = 4.5
        # Soft drop shadow
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(12, 8, 5, 110))
        painter.drawRoundedRect(rect.translated(0.0, 1.4), radius, radius)

        if self._variant == "brass":
            fill = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            fill.setColorAt(0.0, QColor("#E4CB93"))
            fill.setColorAt(0.45, QColor("#C6A05B"))
            fill.setColorAt(1.0, QColor("#9F7A3D"))
            outer_edge = "#4B3516"
            inner_edge = "#F6E5BC"
            ink = "#231A10"
        else:
            fill = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            fill.setColorAt(0.0, QColor("#294536"))
            fill.setColorAt(0.5, QColor("#1D3327"))
            fill.setColorAt(1.0, QColor("#13241B"))
            outer_edge = "#7E6030"
            inner_edge = "#B89452"
            ink = "#F2E6CC"

        painter.setBrush(fill)
        painter.setPen(QPen(QColor(outer_edge), 1.3))
        painter.drawRoundedRect(rect, radius, radius)
        _outline(painter, rect.adjusted(1.5, 1.5, -1.5, -1.5), inner_edge, 0.85, radius - 1.2)

        if not reduced_decoration(self):
            cy = rect.center().y()
            _draw_mini_rivet(painter, QPointF(rect.left() + 9.5, cy), 2.3)
            _draw_mini_rivet(painter, QPointF(rect.right() - 9.5, cy), 2.3)

        painter.setFont(self.font())
        painter.setPen(QColor(ink))
        painter.drawText(rect.adjusted(16, 0, -16, 0), int(Qt.AlignmentFlag.AlignCenter), self._text.upper())


class RivetedBrassHeaderBar(_DprPainted, QWidget):
    """Full-width brushed-brass panel header strip with corner rivets and engraved display text."""

    def __init__(self, text: str = "", parent=None, *, centered: bool = False):
        super().__init__(parent)
        self._text = text
        self.bare_ink = None
        self._centered = centered
        _mark(self, "light")
        font = t.display_font(14.5)
        font.setLetterSpacing(font.SpacingType.AbsoluteSpacing, 1.0)
        self.setFont(font)
        self.setFixedHeight(34)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(text)

    def setText(self, text: str) -> None:
        self._text = text
        self.setAccessibleName(text)
        self.update()

    def text(self) -> str:
        return self._text

    def paintEvent(self, event) -> None:
        painter = _painter(self)
        w = float(self.width())
        h = float(self.height())
        if w < 16 or h < 12:
            return
        if self.bare_ink:
            painter.setFont(self.font())
            painter.setPen(QColor(self.bare_ink))
            label = self.fontMetrics().elidedText(self._text.title(), Qt.TextElideMode.ElideRight, self.width()-6)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, label)
            return
        minimal = reduced_decoration(self)
        rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        radius = 4.0

        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)
        painter.save()
        painter.setClipPath(clip)
        if minimal:
            painter.fillRect(rect, QColor("#D2B176"))
        else:
            fill = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            fill.setColorAt(0.00, QColor("#EEDCAF"))
            fill.setColorAt(0.32, QColor("#DFC186"))
            fill.setColorAt(0.72, QColor("#C69F5F"))
            fill.setColorAt(1.00, QColor("#A98143"))
            painter.fillRect(rect, fill)
            # Soft directional brushed luster across the brass bar
            sheen = QLinearGradient(rect.topLeft(), rect.topRight())
            sheen.setColorAt(0.00, QColor(255, 250, 232, 34))
            sheen.setColorAt(0.35, QColor(255, 248, 224, 58))
            sheen.setColorAt(0.68, QColor(120, 82, 32, 20))
            sheen.setColorAt(1.00, QColor(90, 60, 22, 36))
            painter.fillRect(rect, sheen)
            # Subtle top specular rim and dark bottom bevel
            painter.setPen(QPen(QColor(255, 250, 232, 165), 1.0))
            painter.drawLine(QPointF(rect.left() + 2.0, rect.top() + 1.2),
                             QPointF(rect.right() - 2.0, rect.top() + 1.2))
            painter.setPen(QPen(QColor(74, 50, 20, 170), 1.1))
            painter.drawLine(QPointF(rect.left() + 1.0, rect.bottom() - 1.0),
                             QPointF(rect.right() - 1.0, rect.bottom() - 1.0))
        painter.restore()

        _outline(painter, rect, "#4D3618", 1.2, radius)
        if not minimal:
            cy = rect.center().y()
            _draw_mini_rivet(painter, QPointF(rect.left() + 11.0, cy), 2.5)
            _draw_mini_rivet(painter, QPointF(rect.right() - 11.0, cy), 2.5)

        text_rect = rect.adjusted(24.0, 0.0, -24.0, 0.0)
        align = int(Qt.AlignmentFlag.AlignCenter if self._centered
                    else (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter))
        label = self._text.upper()
        painter.setFont(self.font())
        if not minimal:
            painter.setPen(QColor(255, 246, 218, 128))
            painter.drawText(text_rect.translated(0.0, 1.0), align, label)
        painter.setPen(QColor("#22170C"))
        painter.drawText(text_rect, align, label)


class _FramedBrassBody(_DprPainted, QWidget):
    """Recessed espresso-leather or full-bleed aged-parchment body for FramedBrassPanel."""

    def __init__(self, parent=None, *, body_surface: str = "leather", seed: int = 19):
        super().__init__(parent)
        self._body_surface = body_surface if body_surface in ("parchment", "felt") else "leather"
        self._seed = seed
        light = self._body_surface == "parchment"
        _mark(self, "light" if light else "dark")
        self.setObjectName("framedBrassBody")
        self.setPalette(theme_palette(light))
        self.setStyleSheet(
            surface_stylesheet(light)
            + "\nQWidget#framedBrassBody { background: transparent; }"
        )

    def paintEvent(self, event) -> None:
        painter = _painter(self)
        w = float(self.width())
        h = float(self.height())
        if w < 10 or h < 10:
            return
        rect = QRectF(0.0, 0.0, w, h)
        minimal = reduced_decoration(self)
        dpr = self.devicePixelRatioF()
        if self._body_surface == "parchment":
            if minimal:
                painter.fillRect(rect, QColor(t.PARCHMENT_BASE))
                return
            if not workbench_surface("paper").isNull():
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                painter.drawImage(rect, workbench_surface("paper"))
            else:
                painter.drawTiledPixmap(self.rect(), parchment_grain_tile(dpr=dpr))
            # Soft warm archival edge shading so parchment sits cleanly inside its brass frame
            top_shadow = QLinearGradient(0.0, 0.0, 0.0, 14.0)
            top_shadow.setColorAt(0.0, QColor(62, 42, 18, 72))
            top_shadow.setColorAt(1.0, QColor(62, 42, 18, 0))
            painter.fillRect(QRectF(0.0, 0.0, w, 14.0), top_shadow)
            vignette = QRadialGradient(rect.center(), max(w, h) * 0.72)
            vignette.setColorAt(0.0, QColor(255, 250, 236, 26))
            vignette.setColorAt(0.75, QColor(148, 114, 68, 18))
            vignette.setColorAt(1.0, QColor(112, 82, 44, 62))
            painter.fillRect(rect, vignette)
        elif self._body_surface == "felt":
            if minimal:
                painter.fillRect(rect, QColor(t.BAIZE_BASE))
            elif not workbench_surface("felt").isNull():
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                painter.drawImage(rect, workbench_surface("felt"))
            else:
                painter.drawTiledPixmap(self.rect(), forest_baize_tile(dpr=dpr))
        else:
            if minimal:
                painter.fillRect(rect, QColor(t.LEATHER_BASE))
                return
            painter.drawTiledPixmap(self.rect(), leather_pebble_tile(dpr=dpr))
            top_shadow = QLinearGradient(0.0, 0.0, 0.0, 12.0)
            top_shadow.setColorAt(0.0, QColor(10, 6, 3, 95))
            top_shadow.setColorAt(1.0, QColor(10, 6, 3, 0))
            painter.fillRect(QRectF(0.0, 0.0, w, 12.0), top_shadow)
            vignette = QRadialGradient(rect.center(), max(w, h) * 0.78)
            vignette.setColorAt(0.0, QColor(255, 232, 194, 8))
            vignette.setColorAt(0.72, QColor(14, 9, 5, 24))
            vignette.setColorAt(1.0, QColor(8, 5, 3, 92))
            painter.fillRect(rect, vignette)


class FramedBrassPanel(_DprPainted, QFrame):
    """Antique-brass framed workbench panel with integrated riveted brass header bar."""

    def __init__(self, title: str = "", parent=None, *, body_surface: str = "leather",
                 seed=None, centered_header: bool = False, bare_header=False):
        super().__init__(parent)
        self._body_surface = body_surface if body_surface in ("parchment", "felt") else "leather"
        _mark(self, "light" if self._body_surface == "parchment" else "dark")
        self.setPalette(theme_palette(self._body_surface == "parchment"))

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(0)

        self.header_bar = RivetedBrassHeaderBar(title, self, centered=centered_header)
        if not bare_header:
            outer.addWidget(self.header_bar)

        if seed is None:
            seed = 3109 + (crc32(title.encode("utf-8")) % 997)
        self.body = _FramedBrassBody(self, body_surface=self._body_surface, seed=seed)
        outer.addWidget(self.body, 1)

        self.content_layout = QVBoxLayout(self.body)
        margins = (14, 10, 14, 12) if self._body_surface == "parchment" else (10, 10, 10, 10)
        self.content_layout.setContentsMargins(*margins)
        if bare_header:
            self.header_bar.bare_ink = t.INK_ON_PARCHMENT if self._body_surface == "parchment" else t.INK_ON_DARK
            self.header_bar.setFont(t.display_font(17))
            self.content_layout.addWidget(self.header_bar)
        self.content_layout.setSpacing(t.CONTROL_GAP)

    def paintEvent(self, event) -> None:
        painter = _painter(self)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        minimal = reduced_decoration(self)
        radius = 6.0

        # Outer dark frame backing behind the 4px brass bezel
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#1B130D"))
        painter.drawRoundedRect(rect, radius, radius)

        # Double-beveled antique brass panel rim matching 01-campaign-workbench.png
        _outline(painter, rect, "#4D371A", 1.3, radius)
        _outline(painter, rect.adjusted(1.5, 1.5, -1.5, -1.5), t.BRASS_MID, 1.1, radius - 1.2)
        if not minimal:
            _outline(painter, rect.adjusted(3.0, 3.0, -3.0, -3.0), QColor(238, 214, 162, 68), 0.75, radius - 2.2)


def _paint_seated_material(painter, bounds, base, tile):
    rect = QRectF(bounds).adjusted(.5, .5, -1.5, -1.5)
    surface = QPainterPath()
    surface.addRoundedRect(rect, 6, 6)
    painter.fillPath(surface.translated(.8, 1.1), QColor(12, 8, 5, 140))
    if tile is None:
        painter.fillPath(surface, QColor(base))
    else:
        painter.save()
        painter.setClipPath(surface)
        if isinstance(tile, QImage):
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(bounds, tile)
        else:
            painter.drawTiledPixmap(bounds, tile)
        light = QLinearGradient(rect.topLeft(), rect.bottomRight())
        light.setColorAt(0, QColor(241, 216, 177, 23))
        light.setColorAt(.48, QColor(241, 216, 177, 0))
        light.setColorAt(1, QColor(12, 8, 5, 48))
        painter.fillRect(rect, light)
        painter.restore()
    painter.strokePath(surface, QPen(QColor("#18120F"), 1))

    bevel = QPainterPath()
    bevel.addRoundedRect(rect.adjusted(1, 1, -1, -1), 5, 5)
    bevel_ink = QLinearGradient(rect.topLeft(), rect.bottomRight())
    bevel_ink.setColorAt(0, QColor(159, 122, 76, 126))
    bevel_ink.setColorAt(.48, QColor(t.INSET_EDGE))
    bevel_ink.setColorAt(1, QColor(24, 18, 15, 185))
    painter.strokePath(bevel, QPen(QBrush(bevel_ink), 1))
    return rect


class ForestBaizeTray(_DprPainted, QFrame):
    """Deep forest-emerald baize/felt compendium sidebar tray with brass rim and rivets."""

    def __init__(self, parent=None, *, lined=False):
        super().__init__(parent)
        self.lined = lined
        _mark(self, "dark")
        self.setPalette(theme_palette())
        self.setStyleSheet(surface_stylesheet())
        self.setContentsMargins(13, 12, 13, 12)

    def paintEvent(self, event) -> None:
        painter = _painter(self)
        minimal = reduced_decoration(self)
        tile = None
        if not minimal:
            tile = workbench_surface("felt") if self.lined else None
            if tile is None or tile.isNull():
                tile = forest_baize_tile(dpr=self.devicePixelRatioF())
        rect = _paint_seated_material(painter, self.rect(), t.BAIZE_BASE, tile)
        if not minimal and not self.lined:
            for rx in (rect.left() + 8.0, rect.right() - 8.0):
                for ry in (rect.top() + 8.0, rect.bottom() - 8.0):
                    _draw_mini_rivet(painter, QPointF(rx, ry), 2.1)


def _dark_plate_control_stylesheet(object_name: str, well_color: str) -> str:
    return (
        surface_stylesheet(False)
        + f"\nQWidget#{object_name} {{ background: transparent; }}"
        + f"\nQLabel {{ background: transparent; color: {t.INK_ON_DARK}; }}"
        + f"\nQLineEdit, QAbstractSpinBox, QComboBox, QPlainTextEdit, QTextEdit, QListView, QTableView {{"
        + f" background-color: {well_color}; }}"
    )


class _RivetedMetalBody(_DprPainted, QWidget):
    """Dark brushed gunmetal / blackened-bronze plate body with 4 corner brass rivets."""

    def __init__(self, parent=None, *, seed: int = 5309):
        super().__init__(parent)
        _mark(self, "dark")
        self._seed = seed
        self.setObjectName("rivetedMetalBody")
        self.setPalette(theme_palette(False))
        self.setStyleSheet(_dark_plate_control_stylesheet("rivetedMetalBody", t.GUNMETAL_WELL))

    def paintEvent(self, event) -> None:
        if min(self.width(), self.height()) < 12:
            return
        painter = _painter(self)
        minimal = reduced_decoration(self)
        tile = None if minimal else gunmetal_plate_tile(seed=self._seed, dpr=self.devicePixelRatioF())
        rect = _paint_seated_material(painter, self.rect(), t.GUNMETAL_BASE, tile)
        if not minimal:
            inset = 9.5
            for rx in (rect.left() + inset, rect.right() - inset):
                for ry in (rect.top() + inset, rect.bottom() - inset):
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor(10, 8, 6, 150))
                    painter.drawEllipse(QPointF(rx, ry + 0.5), 3.3, 3.3)
                    _draw_mini_rivet(painter, QPointF(rx, ry), 2.4)


class RivetedPlateCard(_DprPainted, QFrame):
    """Riveted brushed gunmetal/bronze instrument plate card (dark-surface sibling of ParchmentCard)."""

    def __init__(self, title="", parent=None, *, header_widget=None, seed=None, compact=False):
        super().__init__(parent)
        _mark(self, "dark")
        self.setPalette(theme_palette(False))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self.header = QWidget(self)
        _mark(self.header, "dark")
        self.header.setPalette(theme_palette(False))
        self.header.setStyleSheet(surface_stylesheet(False))
        self.header.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        header_layout = QHBoxLayout(self.header)
        self.title_label = QLabel(title, self.header)
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        self.title_label.setFont(t.heading_font())
        header_layout.addWidget(self.title_label, 1)
        self.header_slot = None
        layout.addWidget(self.header)
        self.set_header_widget(header_widget)

        if seed is None:
            seed = 5309 + (crc32(title.encode("utf-8")) % 997)
        self.body = _RivetedMetalBody(self, seed=seed)
        layout.addWidget(self.body, 1)
        self.content_layout = _CardContentLayout(self.body, header_layout,
                                                 top=10 if compact else 12, bottom=12 if compact else 15)

    def set_header_widget(self, widget):
        if self.header_slot is not None:
            self.header.layout().removeWidget(self.header_slot)
            self.header_slot.hide()
            self.header_slot.setParent(None)
        self.header_slot = widget
        if widget is not None:
            self.header.layout().addWidget(widget)
            widget.show()
        self.header.setVisible(bool(self.title_label.text() or widget is not None))


class WalnutFrame(_DprPainted, QFrame):
    """Oiled dark walnut wood panel/surround with thin antique-brass inlay trim."""

    def __init__(self, parent=None, *, show_corners=False, seed: int = 6413, oiled=False):
        super().__init__(parent)
        _mark(self, "dark")
        self._seed = seed
        self.show_corners = show_corners
        self.oiled = oiled
        self.setObjectName("walnutFrame")
        self.setPalette(theme_palette(False))
        self.setStyleSheet(_dark_plate_control_stylesheet("walnutFrame", "#1A120C"))
        self.setContentsMargins(10, 10, 10, 10)

    def paintEvent(self, event) -> None:
        painter = _painter(self)
        minimal = reduced_decoration(self)
        tile = None
        if not minimal:
            tile = workbench_surface("walnut") if self.oiled else None
            if tile is None or tile.isNull():
                tile = walnut_wood_tile(seed=self._seed, dpr=self.devicePixelRatioF())
        _paint_seated_material(painter, self.rect(), t.WALNUT_BASE, tile)
        if self.show_corners and not minimal:
            for x, dx in ((3, 1), (self.width() - 3, -1)):
                for y, dy in ((3, 1), (self.height() - 3, -1)):
                    draw_corner_bracket(painter, QPointF(x, y), dx, dy)


class WalnutCard(_DprPainted, QFrame):
    """Oiled dark walnut framed card with optional header bar (sibling of ParchmentCard)."""

    def __init__(self, title="", parent=None, *, header_widget=None, seed=None):
        super().__init__(parent)
        _mark(self, "dark")
        self.setPalette(theme_palette(False))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self.header = QWidget(self)
        _mark(self.header, "dark")
        self.header.setPalette(theme_palette(False))
        self.header.setStyleSheet(surface_stylesheet(False))
        self.header.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        header_layout = QHBoxLayout(self.header)
        self.title_label = QLabel(title, self.header)
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        self.title_label.setFont(t.heading_font())
        header_layout.addWidget(self.title_label, 1)
        self.header_slot = None
        layout.addWidget(self.header)
        self.set_header_widget(header_widget)

        if seed is None:
            seed = 6413 + (crc32(title.encode("utf-8")) % 997)
        self.body = WalnutFrame(self, show_corners=False, seed=seed)
        self.body.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.body, 1)
        self.content_layout = _CardContentLayout(self.body, header_layout, top=12, bottom=12)

    def set_header_widget(self, widget):
        if self.header_slot is not None:
            self.header.layout().removeWidget(self.header_slot)
            self.header_slot.hide()
            self.header_slot.setParent(None)
        self.header_slot = widget
        if widget is not None:
            self.header.layout().addWidget(widget)
            widget.show()
        self.header.setVisible(bool(self.title_label.text() or widget is not None))


class OpenBookSpread(_DprPainted, QFrame):
    """Open two-page leather-bound parchment book spread with curved center spine crease."""

    def __init__(self, parent=None, *, seed: int = 7331):
        super().__init__(parent)
        _mark(self, "light")
        self.setPalette(theme_palette(True))
        self._seed = seed

        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 15, 20, 20)
        layout.setSpacing(26)

        self.left_page = QWidget(self)
        self.right_page = QWidget(self)
        for page in (self.left_page, self.right_page):
            _mark(page, "light")
            page.setObjectName("openBookPage")
            page.setPalette(theme_palette(True))
            page.setStyleSheet(
                surface_stylesheet(True)
                + "\nQWidget#openBookPage { background: transparent; }"
            )
            page.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self.left_layout = QVBoxLayout(self.left_page)
        self.left_layout.setContentsMargins(10, 8, 12, 8)
        self.left_layout.setSpacing(8)

        self.right_layout = QVBoxLayout(self.right_page)
        self.right_layout.setContentsMargins(12, 8, 10, 8)
        self.right_layout.setSpacing(7)

        layout.addWidget(self.left_page, 1)
        layout.addWidget(self.right_page, 1)

    def _spine_x(self) -> float:
        if self.left_page.width() > 0 and self.right_page.width() > 0:
            return (self.left_page.geometry().right() + self.right_page.geometry().left()) / 2.0
        return self.width() * 0.5

    def paintEvent(self, event) -> None:
        painter = _painter(self)
        w = float(self.width())
        h = float(self.height())
        if w < 40 or h < 40:
            return
        minimal = reduced_decoration(self)
        dpr = self.devicePixelRatioF()
        cx = self._spine_x()

        # 1) Pebbled-leather hardcover board peeking around the deckled pages
        cover = QRectF(1.0, 1.0, w - 2.0, h - 2.0)
        cover_path = QPainterPath()
        cover_path.addRoundedRect(cover, 7.0, 7.0)
        painter.save()
        painter.setClipPath(cover_path)
        if minimal:
            painter.fillRect(cover, QColor("#211710"))
        else:
            painter.drawTiledPixmap(self.rect(), leather_pebble_tile(dpr=dpr))
            cover_glaze = QLinearGradient(cover.topLeft(), cover.bottomRight())
            cover_glaze.setColorAt(0.0, QColor(36, 24, 15, 115))
            cover_glaze.setColorAt(0.5, QColor(24, 16, 10, 145))
            cover_glaze.setColorAt(1.0, QColor(14, 9, 5, 175))
            painter.fillRect(cover, cover_glaze)
        painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(t.BRASS_DARK), 1.4))
        painter.drawRoundedRect(cover, 7.0, 7.0)
        _outline(painter, cover.adjusted(1.5, 1.5, -1.5, -1.5), t.BRASS_MID, 0.85, 6.0)

        # 2) Full deckled-parchment two-page spread (torn edges, stacked pages, patina, fibers, spine crease)
        spread_img = bake_open_book_spread(
            self.width(),
            self.height(),
            cx,
            dpr,
            self._seed,
            minimal,
        )
        painter.drawImage(QPointF(), spread_img)


class D20ModifierSpinBox(_DprPainted, QSpinBox):
    """Editable QSpinBox rendered inside the approved ruby glass d20 die."""

    _ruby_die_cache: QImage | None = None

    @classmethod
    def _ruby_die_image(cls) -> QImage:
        if cls._ruby_die_cache is None or cls._ruby_die_cache.isNull():
            cls._ruby_die_cache = QImage(str(t.resource_dir() / "theme" / "d20-ruby.webp"))
        return cls._ruby_die_cache

    def __init__(self, parent=None):
        super().__init__(parent)
        _mark(self, "light")
        self.setProperty("_custom_painted_control", True)
        self.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setRange(-5, 10)
        self.setFixedSize(94, 60)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._hover_part: str = ""
        self._pressed_part: str = ""
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

        font = t.heading_font()
        font.setPixelSize(13)
        font.setBold(True)
        self.setFont(font)
        self.setStyleSheet(
            "QSpinBox { background: transparent; border: none; padding: 0; }"
            "QSpinBox QLineEdit { background: transparent; border: none; color: #FFF4D0;"
            " selection-background-color: #E3C16F; selection-color: #2B0D10; }"
        )
        le = self.lineEdit()
        if le is not None:
            le.setFont(font)
            le.setAlignment(Qt.AlignmentFlag.AlignCenter)
            le.setFrame(False)
            le.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            le.setStyleSheet(
                "QLineEdit { background: transparent; border: none; color: #FFF4D0;"
                " selection-background-color: #E3C16F; selection-color: #2B0D10; }"
            )
            le.setVisible(False)
            le.installEventFilter(self)

    def eventFilter(self, obj, event):
        if obj is self.lineEdit():
            if event.type() == QEvent.Type.FocusOut:
                obj.setVisible(False)
                self.update()
            elif event.type() == QEvent.Type.FocusIn:
                obj.setVisible(True)
                self.update()
        return super().eventFilter(obj, event)

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        le = self.lineEdit()
        if le is not None and self.isEnabled():
            le.setVisible(True)
            le.setFocus()
            le.selectAll()
            self.update()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        le = self.lineEdit()
        if le is not None and not le.hasFocus():
            le.setVisible(False)
        self.update()

    def textFromValue(self, value: int) -> str:
        return f"+{value}" if value >= 0 else str(value)

    def valueFromText(self, text: str) -> int:
        cleaned = text.strip().replace(" ", "").replace("\u2212", "-")
        if cleaned.startswith("+"):
            cleaned = cleaned[1:]
        try:
            return int(cleaned)
        except ValueError:
            return self.value()

    def sizeHint(self) -> QSize:
        return QSize(94, 60)

    def minimumSizeHint(self) -> QSize:
        return QSize(94, 60)

    def _die_rect(self) -> QRectF:
        return QRectF(2.0, 0.0, 60.0, 60.0)

    def _die_center(self) -> QPointF:
        return self._die_rect().center()

    def _stepper_rects(self) -> tuple[QRectF, QRectF, QRectF]:
        pill = QRectF(69.0, 11.0, 21.0, 38.0)
        up = QRectF(pill.left(), pill.top(), pill.width(), pill.height() / 2.0)
        down = QRectF(pill.left(), pill.center().y(), pill.width(), pill.height() / 2.0)
        return pill, up, down

    def _editor_rect(self) -> QRectF:
        die_rect = self._die_rect()
        cy = die_rect.top() + (37.6 / 72.0) * die_rect.height()
        return QRectF(die_rect.center().x() - 17.0, cy - 10.5, 34.0, 21.0)

    def _position_line_edit(self) -> None:
        le = self.lineEdit()
        if le is not None:
            le.setGeometry(self._editor_rect().toAlignedRect())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_line_edit()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._position_line_edit()

    def _hit_part(self, pos: QPointF) -> str:
        _, up, down = self._stepper_rects()
        if up.contains(pos):
            return "up"
        if down.contains(pos):
            return "down"
        if (pos - self._die_center()).manhattanLength() <= 36.0:
            return "die"
        return ""

    def mouseMoveEvent(self, event) -> None:
        part = self._hit_part(event.position()) if self.isEnabled() else ""
        if part != self._hover_part:
            self._hover_part = part
            self.setCursor(
                Qt.CursorShape.PointingHandCursor
                if part in ("up", "down")
                else Qt.CursorShape.IBeamCursor if part == "die" else Qt.CursorShape.ArrowCursor
            )
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        if self._hover_part or self._pressed_part:
            self._hover_part = ""
            self._pressed_part = ""
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if self.isEnabled() and event.button() == Qt.MouseButton.LeftButton:
            part = self._hit_part(event.position())
            if part == "up":
                self._pressed_part = "up"
                self.stepUp()
                self.setFocus()
                self.update()
                event.accept()
                return
            if part == "down":
                self._pressed_part = "down"
                self.stepDown()
                self.setFocus()
                self.update()
                event.accept()
                return
            if part == "die":
                le = self.lineEdit()
                if le is not None:
                    le.setVisible(True)
                    le.setFocus()
                    le.selectAll()
                self.update()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._pressed_part:
            self._pressed_part = ""
            self.update()
        super().mouseReleaseEvent(event)

    def _build_numeral_path(self, die_rect: QRectF, text: str) -> tuple[QPainterPath, QPointF, float]:
        from PyQt6.QtGui import QFont, QTransform

        die_size = min(die_rect.width(), die_rect.height())
        scale = die_size / 300.0
        # Measured front-face triangle in the 300 px Blender ruby die render.
        apex = 63.0 * scale
        base = 193.0 * scale
        slope = 75.0 / (193.0 - 63.0)
        offset = (37.6 / 72.0) * die_size
        pad = (2.45 / 72.0) * die_size

        font = t.heading_font()
        font.setPixelSize(max(10, round(16.0 * die_size / 72.0)))
        font.setBold(True)
        font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)

        display_text = text.replace("-", "\u2212")
        path = QPainterPath()
        path.addText(QPointF(0.0, 0.0), font, display_text)
        bounds = path.boundingRect()
        center_pt = QPointF(die_rect.center().x(), die_rect.top() + offset)
        if bounds.isEmpty():
            return path, center_pt, 1.0

        centre = bounds.center()
        path.translate(-centre.x(), -centre.y())
        bevel_pad = pad * math.hypot(1.0, slope)
        width_scale = 1.0
        for i in range(path.elementCount()):
            pt = path.elementAt(i)
            available = (offset + pt.y - apex) * slope - bevel_pad
            if abs(pt.x) > 0.0:
                width_scale = min(width_scale, available / abs(pt.x))
        width_scale = max(0.35, min(1.0, width_scale))

        bottom = offset + path.boundingRect().bottom()
        max_bottom = base - pad
        height_scale = 1.0
        if bottom > max_bottom and path.boundingRect().bottom() > 0.0:
            height_scale = max(0.5, (max_bottom - offset) / path.boundingRect().bottom())

        if width_scale < 1.0 or height_scale < 1.0:
            path = QTransform.fromScale(width_scale, height_scale).map(path)
        return path, center_pt, width_scale

    def paintEvent(self, event) -> None:
        painter = _painter(self)
        die_rect = self._die_rect()
        c = die_rect.center()
        r_outer = 28.5
        minimal = reduced_decoration(self)
        enabled = self.isEnabled()

        # Outer regular hexagon matching the point-up icosahedron silhouette.
        outer_pts = [
            QPointF(c.x() + r_outer * math.cos(math.radians(a)),
                    c.y() + r_outer * math.sin(math.radians(a)))
            for a in (-90, -30, 30, 90, 150, 210)
        ]
        outer_poly = QPolygonF(outer_pts)

        le = self.lineEdit()
        has_focus = self.hasFocus() or (le is not None and le.hasFocus())
        if le is not None and le.isVisible() and not has_focus:
            le.setVisible(False)
        editing_text = le is not None and le.isVisible() and has_focus

        die_img = QImage() if minimal else self._ruby_die_image()
        if not minimal and not die_img.isNull():
            # Soft cast shadow under ruby glass die
            shadow = QRadialGradient(QPointF(c.x() + 0.8, c.y() + r_outer * 0.72), r_outer * 0.92)
            shadow.setColorAt(0.0, QColor(42, 14, 12, 72))
            shadow.setColorAt(1.0, QColor(42, 14, 12, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(shadow)
            painter.drawEllipse(QPointF(c.x() + 0.8, c.y() + r_outer * 0.78), r_outer * 0.82, 6.5)

            painter.save()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawImage(die_rect, die_img)
            painter.restore()

            if has_focus:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(t.FOCUS_ON_LIGHT), 2.0, Qt.PenStyle.SolidLine,
                                    Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                painter.drawPolygon(outer_poly)
            elif enabled and self._hover_part == "die":
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(246, 212, 134, 165), 1.35, Qt.PenStyle.SolidLine,
                                    Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                painter.drawPolygon(outer_poly)
        else:
            # Flat ruby fallback for reduced decoration or missing asset
            scale = die_rect.height() / 300.0
            t_top = QPointF(c.x(), die_rect.top() + 63.0 * scale)
            t_br = QPointF(c.x() + 75.0 * scale, die_rect.top() + 193.0 * scale)
            t_bl = QPointF(c.x() - 75.0 * scale, die_rect.top() + 193.0 * scale)
            o0, o1, o2, o3, o4, o5 = outer_pts
            facets = (
                ([o0, o1, t_top], "#941A28"),
                ([o0, t_top, o5], "#A62232"),
                ([t_top, o1, t_br], "#851522"),
                ([o1, o2, t_br], "#72111C"),
                ([t_br, o2, o3], "#5A0B14"),
                ([t_bl, t_br, o3], "#650E18"),
                ([o4, t_bl, o3], "#6D101B"),
                ([o5, t_bl, o4], "#7E1420"),
                ([o5, t_top, t_bl], "#911A27"),
                ([t_top, t_br, t_bl], "#690D18"),
            )
            facet_pen = QPen(QColor("#C69E58"), 0.85, Qt.PenStyle.SolidLine,
                             Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            for pts, hex_color in facets:
                painter.setBrush(QColor(hex_color))
                painter.setPen(facet_pen)
                painter.drawPolygon(QPolygonF(pts))
            rim_color = t.FOCUS_ON_LIGHT if has_focus else (
                "#D8B268" if (enabled and self._hover_part == "die") else "#5C1B1E"
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(rim_color), 2.0 if has_focus else 1.4, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPolygon(outer_poly)

        # Active text editor plate or optically centered padded numeral
        if editing_text:
            edit_box = self._editor_rect().adjusted(-1.0, 0.0, 1.0, 0.0)
            painter.setBrush(QColor(46, 5, 11, 155))
            painter.setPen(QPen(QColor(235, 198, 122, 160), 0.9))
            painter.drawRoundedRect(edit_box, 3.0, 3.0)
        else:
            path, center_pt, _ = self._build_numeral_path(die_rect, self.text())
            if not path.isEmpty():
                if not minimal:
                    painter.fillPath(path.translated(center_pt.x(), center_pt.y() + 0.55), QColor("#8a26070a"))
                painter.fillPath(path.translated(center_pt.x(), center_pt.y()),
                                 QColor("#FFF4D0" if enabled else "#F2E2B8"))

        # Compact aged-brass up/down stepper pill on right
        pill, up_rect, down_rect = self._stepper_rects()
        if enabled and not minimal:
            pill_grad = QLinearGradient(pill.topLeft(), pill.bottomLeft())
            pill_grad.setColorAt(0.0, QColor("#EBD095"))
            pill_grad.setColorAt(0.48, QColor("#C69952"))
            pill_grad.setColorAt(1.0, QColor("#986E31"))
            painter.setBrush(pill_grad)
            painter.setPen(QPen(QColor("#5E421B"), 1.0))
        elif enabled:
            painter.setBrush(QColor("#D9BC82"))
            painter.setPen(QPen(QColor("#6E4F22"), 1.0))
        else:
            painter.setBrush(QColor(225, 212, 184, 130))
            painter.setPen(QPen(QColor(156, 124, 70, 120), 1.0))
        painter.drawRoundedRect(pill, 4.0, 4.0)

        if enabled and not minimal:
            painter.setPen(QPen(QColor(255, 244, 212, 145), 0.9))
            painter.drawLine(QPointF(pill.left() + 2.5, pill.top() + 1.1),
                             QPointF(pill.right() - 2.5, pill.top() + 1.1))

        if enabled:
            for name, rect in (("up", up_rect), ("down", down_rect)):
                if self._pressed_part == name:
                    painter.fillRect(rect.adjusted(1.0, 1.0, -1.0, -1.0), QColor(74, 46, 14, 95))
                elif self._hover_part == name:
                    painter.fillRect(rect.adjusted(1.0, 1.0, -1.0, -1.0), QColor(255, 240, 198, 70))

        # Mid divider inside stepper pill
        painter.setPen(QPen(QColor(94, 66, 27, 150 if enabled else 80), 0.8))
        painter.drawLine(QPointF(pill.left() + 2.0, pill.center().y()), QPointF(pill.right() - 2.0, pill.center().y()))

        arrow_color = "#23160A" if enabled else "#8B785B"
        draw_chevron(painter, up_rect, arrow_color, "up")
        draw_chevron(painter, down_rect, arrow_color, "down")


class LedgerSheet(QFrame):
    """Shared aged paper for settings and battle records."""
    def __init__(self):
        super().__init__()
        _mark(self, "light")
        self.setPalette(theme_palette(True))
        self.setStyleSheet(surface_stylesheet(True) +
                           "QLabel, QComboBox, QSpinBox { font-family: Spectral; font-size: 11pt; }"
                           "QLabel#encounterSectionTitle, QLabel#ledgerHeading { font-family: IM FELL English SC; font-size: 15pt; }")

    def paintEvent(self, event):
        with QPainter(self) as painter:
            paper = workbench_surface("paper")
            if reduced_decoration(self) or paper.isNull():
                painter.fillRect(self.rect(), QColor(t.PARCHMENT_BASE))
            else:
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                painter.drawImage(self.rect(), paper)


class ManualLever(BrassToggleSwitch):
    """Worn brass lever. The dial lamps ignite after the arm reaches its stop."""
    def __init__(self):
        super().__init__("Full Manual", surface="dark")
        self.setAccessibleName("Full Manual")
        self.setFixedSize(150, 75)
        self._anim.setDuration(410)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._spark = QVariantAnimation(self)
        self._spark.setDuration(250)
        self._spark.setKeyValues([(0., .2), (.17, 1.), (.32, .1), (.55, .95), (.7, .4), (1., 1.)])
        self._spark.valueChanged.connect(lambda _: self.update())
        self._anim.finished.connect(self._ignite)

    def _ignite(self):
        if self.isChecked() and not reduced_decoration(self):
            self._spark.start()

    def paintEvent(self, event):
        sheet = workbench_surface("lever")
        if reduced_decoration(self) or sheet.isNull():
            return super().paintEvent(event)
        frame = round(self._pos * 24)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if not self.isEnabled():
                painter.setOpacity(.48)
            painter.drawImage(QRectF(self.rect()), sheet, QRectF(frame % 5 * 320, frame // 5 * 160, 320, 160))
            if frame == 24:
                painter.setPen(Qt.PenStyle.NoPen)
                if self._spark.state() == QVariantAnimation.State.Running:
                    painter.setOpacity(self._spark.currentValue())
                for x in (15.5, 134.5):
                    center = QPointF(x, 36.5)
                    glow = QRadialGradient(center, 9)
                    glow.setColorAt(0, QColor("#eeffcd"))
                    glow.setColorAt(.48, QColor("#46ef85"))
                    glow.setColorAt(1, QColor(37, 245, 110, 0))
                    painter.setBrush(glow)
                    painter.drawEllipse(center, 9, 9)
            if self._keyboard_focus:
                painter.setOpacity(1)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QColor(t.FOCUS_ON_DARK))
                painter.drawRect(self.rect().adjusted(1, 1, -2, -2))
