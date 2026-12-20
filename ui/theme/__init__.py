"""Opt-in v1.3 Qt theme. Call apply_v13_theme after creating QApplication."""

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, Qt, QTimer
from PyQt6.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QApplication, QCheckBox, QColorDialog, QComboBox, QDialog,
    QFileDialog, QHeaderView, QInputDialog, QMenu, QMessageBox, QRadioButton, QScrollBar, QWidget,
)

from .icons import _clear_icon_cache, svg_pixmap
from .stylesheet import StockControlGlyphs, ThemeGlyphStyle, build_theme_stylesheet, theme_palette
from .textures import _clear_texture_cache, set_reduced_decoration
from .tokens import (
    ICON_CRIMSON_ON_DARK, INK_ON_DARK, INK_ON_PARCHMENT, display_font, ensure_bundled_fonts,
    heading_font, ui_font,
)
from .widgets import (
    BrassCheckBox, BrassDivider, BrassToggleSwitch, D20ModifierSpinBox, EnamelButton,
    ForestBaizeTray, FramedBrassPanel, LeatherFrame, OpenBookSpread, ParchmentCard,
    ParchmentNoteEdit, RivetedBrassHeaderBar, RivetedBrassPlaque, RivetedPlateCard, ScopeBadge,
    SegmentedToggleGroup, StyledMenu, ThemedMiniTimeline, WalnutCard, WalnutFrame,
    _clear_enamel_cache,
)

__all__ = [
    "apply_v13_theme", "build_theme_stylesheet", "build_themed_message_box",
    "build_themed_input_dialog", "clear_render_caches", "display_font", "ensure_bundled_fonts",
    "heading_font", "set_reduced_decoration", "ui_font", "BrassCheckBox", "BrassDivider",
    "BrassToggleSwitch", "D20ModifierSpinBox", "EnamelButton", "ForestBaizeTray",
    "FramedBrassPanel", "LeatherFrame", "OpenBookSpread", "ParchmentCard", "ParchmentNoteEdit",
    "RivetedBrassHeaderBar", "RivetedBrassPlaque", "RivetedPlateCard", "ScopeBadge",
    "SegmentedToggleGroup", "StyledMenu", "ThemedMiniTimeline", "WalnutCard", "WalnutFrame",
]


def clear_render_caches():
    """Release paint assets before a QApplication is torn down."""
    _clear_icon_cache()
    _clear_texture_cache()
    _clear_enamel_cache()


def _application_glyph_style():
    app = QApplication.instance()
    style = getattr(app, "_v13_glyph_style", None)
    if style is None or sip.isdeleted(style):
        style = app._v13_glyph_style = ThemeGlyphStyle("Fusion")
        style.setParent(app)
        app.aboutToQuit.connect(clear_render_caches)
    return style


_STYLED_CONTROLS = (QScrollBar, QComboBox, QAbstractSpinBox, QHeaderView, QAbstractItemView, QCheckBox, QRadioButton)
_TRACKED_WIDGETS = (QMenu, QDialog, *_STYLED_CONTROLS)


class _OwnedPopupTheme(QObject):
    def __init__(self, root, surface):
        super().__init__(root)
        self.surface = surface
        self.glyph_style = _application_glyph_style()
        self.glyph_overlays = {}
        self._pending_headers = set()
        QApplication.instance().installEventFilter(self)

    def _ownership(self, widget):
        root = self.parent()
        if root is None or sip.isdeleted(root):
            return None
        owner = widget
        nearest_surface = None
        while owner is not None:
            if owner.property("_audience_view") or owner.property("_legacy_themed"):
                return None
            if (
                owner is not root
                and isinstance(owner, (QDialog, QMenu))
                and owner.styleSheet().strip()
                and not owner.property("_v13_themed")
            ):
                return None
            if nearest_surface is None:
                nearest_surface = owner.property("surface")
            if owner is root:
                return nearest_surface or self.surface
            if owner.property("themeRoot"):
                return None
            if isinstance(owner, (QFileDialog, QColorDialog)):
                return None
            owner = owner.parentWidget()
        return None

    def _schedule_header_prepare(self, header):
        header_id = id(header)
        if header_id in self._pending_headers:
            return
        self._pending_headers.add(header_id)

        def _run():
            self._pending_headers.discard(header_id)
            if not sip.isdeleted(self) and not sip.isdeleted(header):
                self.prepare(header)

        QTimer.singleShot(0, _run)

    def prepare(self, widget):
        if sip.isdeleted(self) or widget is None or sip.isdeleted(widget):
            return
        surface = self._ownership(widget)
        if surface is None:
            return
        light = surface == "light"
        if isinstance(widget, QMenu):
            StyledMenu.style_submenu(widget)
        elif isinstance(widget, _STYLED_CONTROLS):
            if widget.property("_custom_painted_control"):
                return
            if self.glyph_style is None or sip.isdeleted(self.glyph_style):
                self.glyph_style = _application_glyph_style()
            widget.setPalette(theme_palette(light))
            style_id = id(self.glyph_style)
            if widget.property("_v13_glyph_style_id") != style_id:
                widget.setStyle(self.glyph_style)
                widget.setProperty("_v13_glyph_style_id", style_id)
            if isinstance(widget, (QComboBox, QAbstractSpinBox, QHeaderView)):
                glyphs = self.glyph_overlays.get(widget)
                expected_parent = widget.viewport() if isinstance(widget, QHeaderView) else widget
                if expected_parent is None or sip.isdeleted(expected_parent):
                    return
                stale = (
                    glyphs is not None
                    and (sip.isdeleted(glyphs) or glyphs.parentWidget() is not expected_parent)
                )
                if stale:
                    self.glyph_overlays.pop(widget, None)
                    glyphs = None
                if glyphs is None:
                    existing = expected_parent.findChild(
                        StockControlGlyphs,
                        options=Qt.FindChildOption.FindDirectChildrenOnly,
                    )
                    if existing is not None and not sip.isdeleted(existing):
                        glyphs = existing
                        overlays = self.glyph_overlays
                        overlays[widget] = glyphs
                        widget.destroyed.connect(lambda _object, key=widget: overlays.pop(key, None))
                        glyphs.destroyed.connect(
                            lambda _object, key=widget, ref=glyphs: (
                                overlays.pop(key, None) if overlays.get(key) is ref else None
                            )
                        )
                if glyphs is None:
                    # Some controls belong to C++ dialogs and their Python wrappers
                    # would otherwise disappear between Polish and Show.
                    overlays = self.glyph_overlays
                    new_glyphs = StockControlGlyphs(widget, light)
                    overlays[widget] = new_glyphs
                    widget.destroyed.connect(lambda _object, key=widget: overlays.pop(key, None))
                    new_glyphs.destroyed.connect(
                        lambda _object, key=widget, ref=new_glyphs: (
                            overlays.pop(key, None) if overlays.get(key) is ref else None
                        )
                    )
                else:
                    glyphs.light = light
                    glyphs.raise_()
                    glyphs.update()
        elif widget is not self.parent() and widget.isWindow():
            if isinstance(widget, QDialog):
                apply_v13_theme(widget, surface)
            elif widget.windowType() == Qt.WindowType.Popup:
                widget.setProperty("_v13_themed", True)
                widget.setPalette(theme_palette(light))

    def eventFilter(self, obj, event):
        if sip.isdeleted(self) or obj is None or sip.isdeleted(obj):
            return False
        etype = event.type()
        if etype in (QEvent.Type.Polish, QEvent.Type.Show) and isinstance(obj, QWidget):
            if isinstance(obj, _TRACKED_WIDGETS) or (
                obj.isWindow() and obj.windowType() == Qt.WindowType.Popup
            ):
                self.prepare(obj)
        elif (
            etype == QEvent.Type.ChildAdded
            and isinstance(obj, QHeaderView)
            and obj.testAttribute(Qt.WidgetAttribute.WA_WState_Polished)
            and isinstance(event.child(), QWidget)
        ):
            # Defer viewport-replacement reattachment so we never mutate styles
            # synchronously while a QTableWidget/QHeaderView constructor is running.
            self._schedule_header_prepare(obj)
        return False


def apply_v13_theme(widget, surface="dark"):
    """Theme a DM/editor root and its owned Qt popups before the first show."""
    ensure_bundled_fonts()
    stylesheet = build_theme_stylesheet(surface)
    widget.setProperty("_v13_themed", True)
    widget.setProperty("themeRoot", True)
    widget.setProperty("surface", "light" if surface == "light" else "dark")
    widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    widget.setPalette(theme_palette(surface == "light"))
    widget.setFont(ui_font())
    widget.setStyleSheet(stylesheet)
    helper = getattr(widget, "_v13_popup_theme", None)
    if helper is None:
        helper = widget._v13_popup_theme = _OwnedPopupTheme(widget, surface)
    else:
        helper.surface = surface
    for child in widget.findChildren(QWidget):
        if isinstance(child, _TRACKED_WIDGETS):
            helper.prepare(child)
    return widget


def build_themed_message_box(parent, title, text, *, icon=QMessageBox.Icon.Question,
                             buttons=QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                             default_button=None, surface="dark"):
    dialog = QMessageBox(icon, title, text, buttons, parent)
    dialog.setTextFormat(Qt.TextFormat.PlainText)
    if icon != QMessageBox.Icon.NoIcon:
        glyph = {
            QMessageBox.Icon.Question: "notes-scroll", QMessageBox.Icon.Information: "notes-scroll",
            QMessageBox.Icon.Warning: "warning-triangle", QMessageBox.Icon.Critical: "warning-triangle",
        }[icon]
        color = INK_ON_PARCHMENT if surface == "light" else INK_ON_DARK
        if icon in (QMessageBox.Icon.Warning, QMessageBox.Icon.Critical) and surface != "light":
            color = ICON_CRIMSON_ON_DARK
        dialog.setIconPixmap(svg_pixmap(glyph, 32, color, dialog.devicePixelRatioF()))
    if default_button is not None:
        dialog.setDefaultButton(default_button)
    elif buttons & QMessageBox.StandardButton.No:
        dialog.setDefaultButton(QMessageBox.StandardButton.No)
    return apply_v13_theme(dialog, surface)


def build_themed_input_dialog(parent, title, label, *, value=1, minimum=1, maximum=100,
                              step=1, surface="dark"):
    dialog = QInputDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setLabelText(label)
    dialog.setInputMode(QInputDialog.InputMode.IntInput)
    dialog.setIntRange(minimum, maximum)
    dialog.setIntStep(step)
    dialog.setIntValue(value)
    return apply_v13_theme(dialog, surface)
