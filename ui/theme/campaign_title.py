"""Campaign filename lettering for the DM Workbench."""
from unicodedata import normalize

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QPainter, QColor, QFont, QFontMetricsF, QLinearGradient,
                         QPainterPath, QPen, QRawFont, QTransform)

from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QLabel, QSizePolicy

from .textures import reduced_decoration
from .tokens import heading_font, ensure_bundled_fonts, resource_dir

# Face colours run from the polished upper edge to the lower bevel.
FINISHES = {
    'gold': ('#ffefb8', '#ffdb84', '#d79a42', '#ffdf8a', '#ffefba'),
    'ruby': ('#ff8b65', '#ef4336', '#b11216', '#db251f', '#ffda87'),
    'ivory': ('#fffdf4', '#fff6dd', '#f3e5cb', '#fffceb', '#fff4d4'),
}


def campaign_name(filename):
    name = filename or ''
    if name.lower().endswith('.dcp'):
        name = name[:-4]
    return normalize('NFC', name.strip()) or 'Untitled Campaign'


def title_font(text):
    ensure_bundled_fonts()
    font = QFont('Wyrmcrest')
    face = QRawFont.fromFont(font)
    if font.family() != face.familyName() or not all(face.supportsCharacter(c) for c in text):
        # Keep a single style across accented names or other scripts.
        font = heading_font()
    font.setPixelSize(40)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


def title_path(text, rect):
    font = title_font(text)
    metrics = QFontMetricsF(font)
    # Reduce to ~18px capitals before eliding. Preserve the end for numbered saves.
    scale_min = min(1., 18 / max(1, metrics.capHeight()))
    text = metrics.elidedText(text, Qt.TextElideMode.ElideMiddle, int(rect.width()/scale_min))
    path = QPainterPath()
    path.addText(QPointF(), font, text)
    bounds = path.boundingRect()
    if bounds.isEmpty():
        return path
    scale = min(1., rect.height()/bounds.height(), rect.width()/bounds.width())
    path = QTransform.fromScale(scale, scale).map(path)
    ink = path.boundingRect()
    return path.translated(rect.left() - ink.left(), rect.center().y() - ink.center().y())


def paint_title(p, rect, text, finish):
    path = title_path(text, rect)
    bounds = path.boundingRect()
    if bounds.isEmpty():
        return rect.left()
    p.save()
    # A shallow metal edge and a contact shadow release the face from the leather.
    size = bounds.height()/31
    for dy, width, colour in [(2.4, 3.4, '#93070402'), (1.5, 1.9, '#371607'),
                              (.8, 1.1, '#8c4b1e')]:
        edge = path.translated(0, dy*size)
        p.strokePath(edge, QPen(QColor(colour), width*size))
        p.fillPath(edge, QColor(colour))
    colours = FINISHES[finish]
    gradient = QLinearGradient(bounds.topLeft(), bounds.bottomLeft())
    for offset, colour in zip((0, .36, .66, 1), colours):
        gradient.setColorAt(offset, QColor(colour))
    # Let some of the wider gold lip sit on the enamel so adjacent serifs stay separate.
    trim = QColor(colours[-1])
    if finish == 'ruby':
        trim = QLinearGradient(bounds.topLeft(), bounds.bottomLeft())
        for offset, colour in [(0, '#fff0ae'), (.35, '#ffd16b'), (.72, '#edac47'), (1, colours[-1])]:
            trim.setColorAt(offset, QColor(colour))
    p.strokePath(path, QPen(trim, (2.3 if finish == 'ruby' else .85)*size))
    p.fillPath(path, gradient)
    if finish == 'ruby':
        p.strokePath(path, QPen(trim, .55*size))
    p.setClipPath(path, Qt.ClipOperation.IntersectClip)
    p.strokePath(path.translated(.45*size, .8*size), QPen(QColor('#73fff6c6'), .95*size))
    p.restore()
    return bounds.right()


class CampaignTitle(QLabel):
    """Reserve the remaining header width for the name before fitting the dice."""

    def __init__(self, *, show_dice=True):
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setFixedHeight(52)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFont(heading_font())
        folder = resource_dir() / "theme"
        self.keeper = QSvgRenderer(str(folder / "treasure.svg"), self)
        self.dice = QSvgRenderer(str(folder / "roll-toss.svg"), self) if show_dice else None

    def paintEvent(self, event):
        with QPainter(self) as painter:
            if reduced_decoration(self):
                label = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideMiddle, self.width())
                painter.setPen(QColor("#ffe0a1"))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
                return
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            left = 4
            if self.width() > 270:
                self.keeper.render(painter, QRectF(2, 2, 48, 48))
                left = 60
            rect = QRectF(left, 9, max(1, self.width() - left - 6), 32)
            end = paint_title(painter, rect, self.text(), "ruby")
            room = self.width() - end - 20
            if self.dice and room >= 210:
                width = min(room, 300)
                height = width * 46 / 300
                self.dice.render(painter, QRectF(end + 10 + (room-width)*.65,
                                                 (self.height()-height)/2, width, height))
