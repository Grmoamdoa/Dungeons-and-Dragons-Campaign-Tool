"""Emberwood grips with matching native scrollbar paint and hit geometry."""
from PyQt6.QtCore import QRect, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QStyle

from .textures import reduced_decoration

SC = QStyle.SubControl


def regions(option):
    vertical = option.orientation == Qt.Orientation.Vertical
    rect = option.rect
    length = rect.height() if vertical else rect.width()
    span = option.maximum - option.minimum
    size = length
    if span > 0:
        proportional = round(length * option.pageStep / (span + option.pageStep))
        size = min(max(92, proportional), 132, int(length * .65))
    offset = QStyle.sliderPositionFromValue(option.minimum, option.maximum,
                                             option.sliderPosition, length - size, option.upsideDown)

    def part(start, extent):
        if vertical:
            return QRect(rect.x(), rect.y() + start, rect.width(), extent)
        logical = QRect(rect.x() + start, rect.y(), extent, rect.height())
        return QStyle.visualRect(option.direction, rect, logical)

    return {
        SC.SC_ScrollBarSlider: part(offset, size),
        SC.SC_ScrollBarSubPage: part(0, offset),
        SC.SC_ScrollBarAddPage: part(offset + size, length - offset - size),
        SC.SC_ScrollBarGroove: rect,
    }


def paint_grip(painter, option, widget, image):
    vertical = option.orientation == Qt.Orientation.Vertical
    grip = regions(option)[SC.SC_ScrollBarSlider]
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.translate(QRectF(option.rect).center())
    if not vertical:
        painter.rotate(90)
    length = option.rect.height() if vertical else option.rect.width()
    size = grip.height() if vertical else grip.width()
    start = grip.top() - option.rect.top() if vertical else grip.left() - option.rect.left()
    painter.setPen(QPen(QColor("#916337"), 1))
    painter.setBrush(QColor("#211711"))
    painter.drawRoundedRect(QRectF(-3, -length/2 + 1, 6, max(0, length-2)), 3, 3)
    if option.maximum <= option.minimum:
        painter.restore()
        return
    painter.translate(0, start - length/2)
    hot = option.state & (QStyle.StateFlag.State_HasFocus | QStyle.StateFlag.State_Sunken |
                          QStyle.StateFlag.State_MouseOver)
    if not option.state & QStyle.StateFlag.State_Enabled:
        painter.setOpacity(.5)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#ffbb55" if hot else "#ba8845"))
    if image.isNull() or size < 50 or reduced_decoration(widget):
        painter.drawRoundedRect(QRectF(-4, 0, 8, size), 4, 4)
    else:
        if hot:
            painter.drawRoundedRect(QRectF(-4, 2, 8, size-4), 4, 4)
        # Preserve the tapered tip and fused grip. Only the shaft changes length.
        for y, height, source_y, source_h in ((0, 35, 0, 210), (35, size-50, 210, 324),
                                               (size-15, 15, 534, 90)):
            painter.drawImage(QRectF(-13, y, 26, height), image, QRectF(0, source_y, 156, source_h))
    painter.restore()
