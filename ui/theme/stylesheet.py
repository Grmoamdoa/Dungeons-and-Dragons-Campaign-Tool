"""Scoped QSS and vector glyphs for stock Qt controls."""

from functools import lru_cache

from PyQt6.QtCore import QEvent, QLineF, QRect, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPalette, QPen
from PyQt6.QtWidgets import (
    QAbstractSpinBox, QComboBox, QHeaderView, QProxyStyle, QStyle, QStyleOptionComboBox,
    QStyleOptionHeader, QStyleOptionSpinBox, QWidget,
)

from . import tokens as t
from .scrollbar import paint_grip, regions
from .icons import draw_checkmark, draw_chevron


def _surface_colors(light):
    if light:
        return (t.PARCHMENT_BASE, t.PARCHMENT_INPUT, t.PARCHMENT_HEADER, t.PARCHMENT_ALT_ROW,
                t.INK_ON_PARCHMENT, t.INK_MUTED_PARCHMENT, t.PARCHMENT_CONTROL_EDGE,
                t.FOCUS_ON_LIGHT, t.DISABLED_LIGHT_BG, t.DISABLED_LIGHT_FG)
    return (t.LEATHER_DEEP, t.LEATHER_BASE, t.LEATHER_RAISED, t.LEATHER_RAISED,
            t.INK_ON_DARK, t.INK_MUTED_DARK, t.BRASS_MID,
            t.FOCUS_ON_DARK, t.DISABLED_DARK_BG, t.DISABLED_DARK_FG)


def theme_palette(light=False):
    window, base, raised, alt, ink, muted, edge, _, disabled_bg, disabled_fg = _surface_colors(light)
    palette = QPalette()
    role = QPalette.ColorRole
    for key, color in (
        (role.Window, window), (role.Base, base), (role.AlternateBase, alt), (role.Button, raised),
        (role.WindowText, ink), (role.Text, ink), (role.ButtonText, ink), (role.PlaceholderText, muted),
        (role.Highlight, t.BRASS_BRIGHT), (role.HighlightedText, t.INK_ON_PARCHMENT),
        (role.ToolTipBase, t.LEATHER_RAISED), (role.ToolTipText, t.INK_ON_DARK),
        (role.Mid, edge), (role.Light, t.BRASS_BRIGHT), (role.Dark, t.BRASS_DARK),
    ):
        palette.setColor(key, QColor(color))
    for key in (role.Base, role.AlternateBase, role.Button, role.Window):
        palette.setColor(QPalette.ColorGroup.Disabled, key, QColor(disabled_bg))
    for key in (role.Text, role.WindowText, role.ButtonText, role.PlaceholderText):
        palette.setColor(QPalette.ColorGroup.Disabled, key, QColor(disabled_fg))
    return palette


def _gradient(colors):
    top, bottom = colors
    return f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {top}, stop:1 {bottom})"


@lru_cache(maxsize=4)
def surface_stylesheet(light=False, prefix=""):
    bg, base, raised, alt, ink, muted, edge, focus, off_bg, off_ink = _surface_colors(light)
    inactive_selection = t.PARCHMENT_HEADER if light else t.BRASS_DARK
    inactive_ink = ink
    well_lip = "#725331" if light else "#876739"
    cap = (_gradient(("#f4d59e", "#bb8749")) if light else _gradient(("#60432a", "#291b11")))
    field = (f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #d5b381, "
             f"stop:0.23 {t.PARCHMENT_INPUT}, stop:1 {t.PARCHMENT_INPUT})"
             if light else _gradient(("#110e0c", "#30251c")))
    cap_hover = t.PARCHMENT_HEADER if light else "#3C3026"
    cap_divider = t.PARCHMENT_DIVIDER if light else t.INSET_EDGE
    table_rule = t.PARCHMENT_DIVIDER if light else t.SEAM_DARK
    table_selection = "#D6BD93" if light else "#5A4430"
    table_header = t.PARCHMENT_HEADER if light else "#3C3026"
    table_header_active = "#DAC7A2" if light else "#4D3B2A"
    control = ("QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QAbstractSpinBox")
    view = "QTableView, QListView, QTreeView"
    caps = "QComboBox::drop-down, QAbstractSpinBox::up-button, QAbstractSpinBox::down-button"
    rules = []

    def rule(selectors, properties):
        scoped = ", ".join(prefix + selector.strip() for selector in selectors.split(","))
        rules.append(f"{scoped} {{ {properties} }}")

    def state(selectors, state_name, properties):
        rule(", ".join(selector.strip() + state_name for selector in selectors.split(",")), properties)

    rule("QLabel, QCheckBox, QRadioButton, QGroupBox", f"color: {ink};")
    rule("QLabel[themeMuted=true]", f"color: {muted};")
    rule("QLabel[themeError=true]",
         f"color: {t.ERROR_FG}; background: {t.ERROR_BG}; border: 1px solid {t.ERROR_FG}; padding: 4px 7px;")
    rule("QLabel[themeOverride=true]",
         f"color: {t.INK_ON_PARCHMENT}; background: {t.AMBER_LABEL_FILL}; padding: 4px 7px;")
    rule(control, f"background: {base}; color: {ink}; border: 1px solid {edge};"
         f"border-top-color: {well_lip}; border-radius: 4px;"
         f"padding: 3px 7px; selection-background-color: {t.BRASS_BRIGHT};"
         f"selection-color: {t.INK_ON_PARCHMENT}; placeholder-text-color: {muted};")
    rule("QLineEdit, QComboBox, QAbstractSpinBox", f"min-height: 24px; background: {field};")
    rule("QLineEdit[themeRoll=true]",
         f"background: {t.AMBER_OVERRIDE.hover[0]}; color: {t.INK_ON_PARCHMENT}; border-color: {edge};")
    state(control, ":hover:enabled", f"border-color: {focus};")
    state(control, ":focus", f"border: 2px solid {focus}; padding: 2px 6px;")
    rule("QLineEdit[themeRoll=true]:focus",
         f"background: {t.AMBER_OVERRIDE.hover[0]}; color: {t.INK_ON_PARCHMENT};"
         f"border: 2px solid {t.FOCUS_ON_LIGHT}; padding: 2px 6px;")
    state(control, ":disabled", f"background: {off_bg}; color: {off_ink}; border-color: {edge};")
    state("QLineEdit, QPlainTextEdit, QTextEdit, QAbstractSpinBox", ":read-only",
          f"background: {alt}; border-style: dashed;")
    rule("QPlainTextEdit[themeReadingPane=true], QTextEdit[themeReadingPane=true], QTextBrowser[themeReadingPane=true]",
         f"background: {alt}; border: 1px solid {t.PARCHMENT_DIVIDER if light else edge};"
         f"border-style: solid; padding: 6px 8px;")
    rule("QPlainTextEdit[themeReadingPane=true]:focus, QTextEdit[themeReadingPane=true]:focus,"
         "QTextBrowser[themeReadingPane=true]:focus",
         f"background: {alt}; border: 2px solid {focus}; border-style: solid; padding: 5px 7px;")
    invalid_edge = t.ERROR_FG if light else t.ICON_CRIMSON_ON_DARK
    state(control, "[themeInvalid=true]", f"border: 2px solid {invalid_edge}; background: {t.ERROR_BG};"
          f"color: {t.ERROR_FG}; padding: 2px 6px;")
    rule("QLineEdit[themeRoll=true][themeInvalid=true]",
         f"border: 2px solid {invalid_edge}; background: {t.ERROR_BG};"
         f"color: {t.ERROR_FG}; padding: 2px 6px;")
    rule("QComboBox:editable QLineEdit",
         "background: transparent; border: none; padding: 0; min-height: 0;")
    rule("QComboBox", "padding-right: 27px;")
    rule("QComboBox:focus, QComboBox[themeInvalid=true]", "padding-right: 26px;")
    rule(caps, f"subcontrol-origin: padding; background: {cap}; border-left: 1px solid {cap_divider}; width: 21px;")
    rule("QComboBox::drop-down", "subcontrol-position: top right; border-top-right-radius: 3px;"
         "border-bottom-right-radius: 3px;")
    rule("QComboBox::down-arrow, QAbstractSpinBox::up-arrow, QAbstractSpinBox::down-arrow",
         "width: 12px; height: 8px;")
    rule("QAbstractSpinBox", "padding-right: 25px;")
    rule("QAbstractSpinBox:focus, QAbstractSpinBox[themeInvalid=true]", "padding-right: 24px;")
    rule("QAbstractSpinBox::up-button", "subcontrol-position: top right; border-top-right-radius: 3px;")
    rule("QAbstractSpinBox::down-button", "subcontrol-position: bottom right; border-bottom-right-radius: 3px;")
    state(caps, ":hover", f"background: {cap_hover};")
    state(caps, ":pressed", f"background: {bg};")
    state(caps, ":disabled", f"background: {off_bg};")
    rule("QComboBox QAbstractItemView", f"background: {base}; color: {ink}; border: 1px solid {edge};"
         f"selection-background-color: {t.BRASS_BRIGHT}; selection-color: {t.INK_ON_PARCHMENT}; outline: 0;")
    rule(view, f"background: {base}; alternate-background-color: {alt}; color: {ink};"
         f"border: 1px solid {edge}; selection-background-color: {t.BRASS_BRIGHT};"
         f"selection-color: {t.INK_ON_PARCHMENT}; outline: 0;")
    state(view, "::item", "padding: 3px 6px;")
    state(view, "::item:hover:!selected", f"background: {raised}; color: {ink};")
    state(view, "::item:selected", f"background: {t.BRASS_BRIGHT}; color: {t.INK_ON_PARCHMENT};")
    state(view, "::item:selected:!active", f"background: {inactive_selection}; color: {inactive_ink};")
    state(view, "::item:focus", f"border: 2px solid {focus}; padding: 1px 4px;")
    state(view, "::item:selected:focus", f"border: 2px solid {t.FOCUS_ON_LIGHT}; padding: 1px 4px;")
    state(view, ":disabled", f"background: {off_bg}; color: {off_ink};")
    rule("QTableView, QTableWidget", f"qproperty-showGrid: false; selection-background-color: {table_selection};"
         f"selection-color: {ink};")
    rule("QTableView::item", f"border-bottom: 1px solid {table_rule}; padding: 3px 6px 2px;")
    rule("QTableView::item:selected", f"background: {table_selection}; color: {ink}; border-bottom: 1px solid {edge};")
    rule("QTableView::item:selected:!active", f"background: {inactive_selection}; color: {ink};")
    rule("QTableView::item:focus, QTableView::item:selected:focus",
         f"border: 2px solid {focus}; padding: 1px 4px;")
    rule("QHeaderView, QHeaderView::section, QTableCornerButton::section",
         f"background: {table_header}; color: {ink}; border: none;")
    rule("QHeaderView::section", f"border-bottom: 1px solid {table_rule}; padding: 5px 7px; font-weight: bold;")
    rule("QHeaderView::section:hover, QHeaderView::section:pressed, QHeaderView::section:checked",
         f"background: {table_header_active};")
    rule("QHeaderView::up-arrow, QHeaderView::down-arrow", "width: 11px; height: 11px;")
    rule("QSlider", "min-height: 26px; min-width: 20px; border: 2px solid transparent; border-radius: 4px;")
    rule("QSlider:focus", f"border-color: {focus};")
    groove = t.PARCHMENT_ALT_ROW if light else t.GUNMETAL_WELL
    rule("QSlider::groove:horizontal, QSlider::groove:vertical",
         f"background: {groove}; border: 1px solid {edge}; border-radius: 2px;")
    # Qt adds the painted border to the groove and the handle's long axis.
    rule("QSlider::groove:horizontal", "height: 3px;")
    rule("QSlider::groove:vertical", "width: 3px;")
    rule("QSlider::sub-page:horizontal, QSlider::add-page:vertical",
         f"background: {t.BRASS_BRIGHT if not light else t.BRASS_DARK}; border-radius: 2px;")
    burnished_brass = _gradient((t.BRASS_BRIGHT, t.BRASS_MID))
    rule("QSlider::handle:horizontal, QSlider::handle:vertical",
         f"background: {burnished_brass}; border: 1px solid {t.BRASS_DARK if light else t.BRASS_BRIGHT};"
         "border-radius: 7px;")
    rule("QSlider::handle:horizontal", "width: 12px; margin: -5px 0 -6px;")
    rule("QSlider::handle:vertical", "height: 12px; margin: 0 -6px 0 -5px;")
    state("QSlider::handle:horizontal, QSlider::handle:vertical", ":hover",
          f"background: {t.FOCUS_ON_DARK};")
    state("QSlider::handle:horizontal, QSlider::handle:vertical", ":pressed",
          f"background: {t.BRASS_MID};")
    rule("QSlider::handle:disabled, QSlider::groove:disabled, QSlider::sub-page:disabled,"
         "QSlider::add-page:disabled", f"background: {off_bg}; border-color: {edge};")
    pane_edge = t.PARCHMENT_DIVIDER if light else t.INSET_EDGE
    tab_accent = t.BRASS_DARK if light else t.BRASS_BRIGHT
    rule("QTabWidget::pane", f"background: {bg}; border: 1px solid {pane_edge};")
    rule("QTabBar::tab", f"background: {raised}; color: {muted}; border: 1px solid {pane_edge};"
         "min-height: 26px; padding: 2px 12px;")
    rule("QTabBar::tab:hover:!selected", f"background: {table_header_active}; color: {ink};")
    rule("QTabBar::tab:selected", f"background: {bg}; color: {ink};")
    rule("QTabBar::tab:selected:focus", f"border-color: {focus};")
    for position, outer, join in (
        ("top", "top", "bottom"), ("bottom", "bottom", "top"),
        ("left", "left", "right"), ("right", "right", "left"),
    ):
        rule(f"QTabWidget::pane:{position}", f"{outer}: -1px;")
        rule(f"QTabBar::tab:{position}", f"padding-{outer}: 3px; border-{outer}-color: {pane_edge};")
        rule(f"QTabBar::tab:{position}:selected",
             f"border-{join}-color: {bg}; border-{outer}: 2px solid {tab_accent}; padding-{outer}: 2px;")
        rule(f"QTabBar::tab:{position}:selected:focus",
             f"border-{join}-color: {focus};")
    rule("QTabBar::tab:disabled", f"background: {off_bg}; color: {off_ink};")
    for orientation, direction, dimension in (
        ("horizontal", "x2:1, y2:0", "width"), ("vertical", "x2:0, y2:1", "height"),
    ):
        handle = f"QSplitter::handle:{orientation}"
        rule(handle, f"{dimension}: 4px;")
        for selectors, hairline in ((handle, "#4B3929"), (f"{handle}:hover, {handle}:pressed", "#85683F")):
            seam = t.LEATHER_DEEP
            rule(selectors, f"background: qlineargradient(x1:0, y1:0, {direction}, stop:0 {seam},"
                 f" stop:0.37 {seam}, stop:0.38 {hairline}, stop:0.62 {hairline},"
                 f" stop:0.63 {seam}, stop:1 {seam});")
    rule("QProgressBar", f"background: {base}; color: {ink}; border: 1px solid {edge}; border-radius: 4px;"
         "min-height: 15px; text-align: center;")
    # Keep one text color readable over both the filled and unfilled path.
    progress_fill = t.BRASS_BRIGHT if light else t.ENAMEL_RAMPS["primary"].hover[0]
    rule("QProgressBar::chunk", f"background: {progress_fill}; border-radius: 3px;")
    rule("QProgressBar:disabled, QProgressBar::chunk:disabled", f"background: {off_bg}; color: {off_ink};")
    rule("QToolButton", f"background: {raised}; color: {ink}; border: 1px solid {edge}; padding: 4px;")
    rule("QToolButton:hover, QToolButton:checked", f"background: {t.BRASS_BRIGHT}; color: {t.INK_ON_PARCHMENT};")
    rule("QToolButton:pressed", f"background: {t.ENAMEL_RAMPS['accent'].pressed[1]}; color: {t.INK_ON_PARCHMENT};")
    rule("QToolButton:focus, QCheckBox:focus, QRadioButton:focus", f"border: 2px solid {focus};")
    rule("QToolButton:disabled, QCheckBox:disabled, QRadioButton:disabled", f"color: {off_ink};")
    rule("QDialogButtonBox QPushButton",
         f"color: {t.INK_ON_DARK}; background: {_gradient(t.ENAMEL_RAMPS['secondary'].default)};"
         f"border: 1px solid {edge}; border-radius: 5px; padding: 4px 10px; min-height: 22px;")
    rule("QDialogButtonBox QPushButton:hover",
         f"background: {_gradient(t.ENAMEL_RAMPS['secondary'].hover)};")
    rule("QDialogButtonBox QPushButton:pressed",
         f"background: {_gradient(t.ENAMEL_RAMPS['secondary'].pressed)};")
    rule("QDialogButtonBox QPushButton:default",
         f"background: {_gradient(t.ENAMEL_RAMPS['primary'].default)}; border: 2px solid {focus};")
    rule("QDialogButtonBox QPushButton:default:hover",
         f"background: {_gradient(t.ENAMEL_RAMPS['primary'].hover)};")
    rule("QDialogButtonBox QPushButton:default:pressed",
         f"background: {_gradient(t.ENAMEL_RAMPS['primary'].pressed)};")
    rule("QDialogButtonBox QPushButton:focus", f"border: 2px solid {focus};")
    rule("QDialogButtonBox QPushButton:disabled", f"background: {off_bg}; color: {off_ink};")
    return "\n".join(rules)


def build_theme_stylesheet(surface="dark"):
    if surface not in ("dark", "light", "mixed"):
        raise ValueError(f"Unsupported theme surface: {surface!r}")
    light = surface == "light"
    bg = t.PARCHMENT_BASE if light else t.LEATHER_DEEP
    return f"""
        QWidget[themeRoot=true], QMessageBox[themeRoot=true], QInputDialog[themeRoot=true] {{
            background: {bg}; }}
        QToolTip {{ background: {t.LEATHER_RAISED}; color: {t.INK_ON_DARK};
                    border: 1px solid {t.BRASS_MID}; padding: 4px; }}
        {surface_stylesheet(light)}
        {surface_stylesheet(True, '[surface="light"] ') if surface == 'mixed' else ''}
    """


class ThemeGlyphStyle(QProxyStyle):
    """Draw stock Qt indicator primitives with the scoped palette."""

    def pixelMetric(self, metric, option=None, widget=None):
        if metric == QStyle.PixelMetric.PM_ScrollBarExtent:
            return 14
        return super().pixelMetric(metric, option, widget)

    def subControlRect(self, control, option, subcontrol, widget=None):
        if control == QStyle.ComplexControl.CC_ScrollBar:
            return regions(option).get(subcontrol, QRect())
        return super().subControlRect(control, option, subcontrol, widget)

    def hitTestComplexControl(self, control, option, pos, widget=None):
        if control == QStyle.ComplexControl.CC_ScrollBar:
            for part, rect in regions(option).items():
                if rect.contains(pos):
                    return part
            return QStyle.SubControl.SC_None
        return super().hitTestComplexControl(control, option, pos, widget)

    def drawComplexControl(self, control, option, painter, widget=None):
        if control == QStyle.ComplexControl.CC_ScrollBar:
            if not hasattr(self, "_wand"):
                self._wand = QImage(str(t.resource_dir() / "theme" / "emberwood.png"))
            paint_grip(painter, option, widget, self._wand)
            return
        super().drawComplexControl(control, option, painter, widget)

    def drawPrimitive(self, element, option, painter, widget=None):
        primitive = QStyle.PrimitiveElement
        arrows = {
            primitive.PE_IndicatorArrowDown: "down", primitive.PE_IndicatorArrowUp: "up",
            primitive.PE_IndicatorArrowLeft: "left", primitive.PE_IndicatorArrowRight: "right",
        }
        if element in arrows or element == primitive.PE_IndicatorHeaderArrow:
            if element == primitive.PE_IndicatorHeaderArrow:
                direction = "up" if option.sortIndicator == QStyleOptionHeader.SortIndicator.SortUp else "down"
            else:
                direction = arrows[element]
            if option.state & QStyle.StateFlag.State_Selected:
                color = option.palette.highlightedText().color()
            else:
                color = option.palette.buttonText().color()
            painter.save()
            draw_chevron(painter, option.rect, color, direction)
            painter.restore()
            return
        if element in (primitive.PE_IndicatorCheckBox, primitive.PE_IndicatorRadioButton):
            self._draw_indicator(element, option, painter)
            return
        super().drawPrimitive(element, option, painter, widget)

    def _draw_indicator(self, element, option, painter):
        state = option.state
        checked = bool(state & QStyle.StateFlag.State_On)
        enabled = bool(state & QStyle.StateFlag.State_Enabled)
        radio = element == QStyle.PrimitiveElement.PE_IndicatorRadioButton
        rect = QRectF(option.rect).adjusted(.5, .5, -.5, -.5)
        fill = QColor(t.BRASS_BRIGHT) if checked and enabled else option.palette.base().color()
        ink = QColor(t.INK_ON_PARCHMENT) if checked and enabled else option.palette.text().color()
        painter.save()
        painter.setPen(QPen(option.palette.mid().color(), 1))
        painter.setBrush(fill)
        if radio:
            painter.drawEllipse(rect)
            if checked:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(ink)
                painter.drawEllipse(rect.adjusted(4, 4, -4, -4))
        else:
            painter.drawRoundedRect(rect, 2, 2)
            if checked:
                draw_checkmark(painter, rect, ink)
            elif state & QStyle.StateFlag.State_NoChange:
                painter.fillRect(rect.adjusted(3, 6, -3, -6), ink)
        painter.restore()


class StockControlGlyphs(QWidget):
    """Paint over QSS-owned subcontrols whose native glyphs Qt omits."""

    def __init__(self, control, light):
        parent = control.viewport() if isinstance(control, QHeaderView) else control
        super().__init__(parent)
        self._header = isinstance(control, QHeaderView)
        self.light = light
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setGeometry(parent.rect())
        parent.installEventFilter(self)
        if isinstance(control, QHeaderView):
            control.sortIndicatorChanged.connect(self.update)
            control.sectionResized.connect(self.update)
            control.geometriesChanged.connect(self.update)
        self.show()

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.setGeometry(obj.rect())
            self.raise_()
        elif event.type() in (QEvent.Type.EnabledChange, QEvent.Type.StyleChange,
                              QEvent.Type.LayoutDirectionChange):
            self.update()
        return False

    def paintEvent(self, event):
        parent = self.parentWidget()
        control = parent.parentWidget() if self._header else parent
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        _, _, _, _, ink, _, _, _, _, disabled_ink = _surface_colors(self.light)
        if isinstance(control, QHeaderView):
            if not control.isSortIndicatorShown() or control.orientation() != Qt.Orientation.Horizontal:
                return
            section = control.sortIndicatorSection()
            if section < 0 or control.isSectionHidden(section):
                return
            x = control.sectionViewportPosition(section)
            if control.layoutDirection() == Qt.LayoutDirection.LeftToRight:
                x += control.sectionSize(section) - 15
            else:
                x += 5
            rect = QRectF(x, 0, 10, self.height())
            direction = "up" if control.sortIndicatorOrder() == Qt.SortOrder.AscendingOrder else "down"
            draw_chevron(painter, rect, ink if control.isEnabled() else disabled_ink, direction)
            return

        sub = QStyle.SubControl
        complex_control = QStyle.ComplexControl
        if isinstance(control, QComboBox):
            option = QStyleOptionComboBox()
            option.initFrom(control)
            option.editable = control.isEditable()
            option.frame = control.hasFrame()
            kind = complex_control.CC_ComboBox
            arrows = [(sub.SC_ComboBoxArrow, "down")]
        else:
            if control.buttonSymbols() == QAbstractSpinBox.ButtonSymbols.NoButtons:
                return
            option = QStyleOptionSpinBox()
            option.initFrom(control)
            option.frame = control.hasFrame()
            option.buttonSymbols = control.buttonSymbols()
            kind = complex_control.CC_SpinBox
            arrows = [(sub.SC_SpinBoxUp, "up"), (sub.SC_SpinBoxDown, "down")]
        color = ink if control.isEnabled() else disabled_ink
        for subcontrol, direction in arrows:
            rect = control.style().subControlRect(kind, option, subcontrol, control)
            if isinstance(control, QComboBox) or option.buttonSymbols == QAbstractSpinBox.ButtonSymbols.UpDownArrows:
                draw_chevron(painter, rect, color, direction)
            else:
                center = QRectF(rect).center()
                painter.setPen(QColor(color))
                painter.drawLine(QLineF(center.x() - 3, center.y(), center.x() + 3, center.y()))
                if direction == "up":
                    painter.drawLine(QLineF(center.x(), center.y() - 3, center.x(), center.y() + 3))
