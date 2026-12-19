# ui/encounter_setup_dialog.py
import os
import math
import traceback
from functools import partial
from uuid import uuid4
from typing import Union, TYPE_CHECKING, List, Dict, Tuple, Optional, Callable

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QWidget,
    QSpinBox, QFileDialog, QSizePolicy, QListWidget, QListWidgetItem, QMessageBox,
    QScrollArea, QComboBox, QColorDialog, QLineEdit, QTabBar, QStyle, QGridLayout, QFrame, QToolButton, QToolTip, QBoxLayout
)
from PyQt6.QtGui import (
    QPixmap, QPainter, QPen, QColor, QPaintEvent, QIcon, QDrag, QMouseEvent,
    QDragLeaveEvent, QWheelEvent, QResizeEvent, QPainterPath
)
from PyQt6.QtCore import (
    Qt, QSize, pyqtSlot, QRect, QRectF, QMimeData, pyqtSignal, QPoint, QPointF,
    QByteArray, QSignalBlocker
)

# --- Constants and Import handling ---
# Shared constant for token visual size in preview and drag
PREVIEW_TOKEN_DISPLAY_SIZE = QSize(40, 40)
PREVIEW_MAP_DISPLAY_SIZE = QSize(88, 56)
PREVIEW_TOKEN_CELL_FILL_RATIO = 0.9
PREVIEW_MIN_ZOOM = 1.0
PREVIEW_MAX_ZOOM = 8.0
PREVIEW_ZOOM_FACTOR = 1.15
DEFAULT_PROFILE_TOKEN_SIZE_SQUARES = 1
MAX_PROFILE_TOKEN_SIZE_SQUARES = 10
MAP_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
DEFAULT_TIER_ID = "tier_1"
MAX_MAP_TIERS = 12
COMBAT_PARTICIPATION_ACTIVE = "active"
COMBAT_PARTICIPATION_RESERVE = "reserve"

try:
    MAX_GRID_OFFSET = 500 
    from .battle_map_widget import (
        DEFAULT_MAP_PATH,
        ALL_FOG_TEXTURE_PATH,
        DEFAULT_FOG_COLOR, DEFAULT_FOG_MODE, FOG_MODE_ALL, FOG_MODE_HIDE_TOKEN,
        FOG_MODE_LABELS, DEFAULT_DIFFICULT_TERRAIN_COLOR, BattleMapWidget,
    )
    from .asset_bin import (
        ASSET_PATH_MIME_TYPE, TOKEN_EXTENSIONS, AUDIO_EXTENSIONS, AssetBinWidget, AssetThumbnailDelegate, _has_token_marker,
    )
except ImportError as e:
    print(f"Warning: EncounterSetupDialog could not import dependencies: {e}")
    MAX_GRID_OFFSET = 500; DEFAULT_MAP_PATH = ""; ASSET_PATH_MIME_TYPE = "application/x-dnd-asset-path"; TOKEN_EXTENSIONS = ['.png', '.gif', '.webp']
    AUDIO_EXTENSIONS = ['.mp3', '.ogg', '.wav', '.flac']
    ALL_FOG_TEXTURE_PATH = ""; DEFAULT_FOG_COLOR = "#8f9297"; DEFAULT_FOG_MODE = "hide_token"; FOG_MODE_HIDE_TOKEN = "hide_token"; FOG_MODE_ALL = "all"
    DEFAULT_DIFFICULT_TERRAIN_COLOR = "#7a6f57"
    FOG_MODE_LABELS = {FOG_MODE_HIDE_TOKEN: "Hide Token", FOG_MODE_ALL: "All"}
    BattleMapWidget = None
    if TYPE_CHECKING: AssetBinWidget = QWidget 
    else: AssetBinWidget = type("AssetBinWidget", (QWidget,), {})
    def _has_token_marker(file_stem):
        return False

try:
    from .token_profile_editor_dialog import TokenProfileEditorDialog
except ImportError:
    print("Warning: Could not import TokenProfileEditorDialog.")
    if TYPE_CHECKING: TokenProfileEditorDialog = QDialog 
    else: TokenProfileEditorDialog = None 
from .token_profile_utils import derive_profile_name_from_path, ensure_profile_name
from .token_footprint_utils import (
    DEFAULT_TOKEN_FOOTPRINT_HEIGHT,
    DEFAULT_TOKEN_FOOTPRINT_WIDTH,
    DEFAULT_TOKEN_VISUAL_FIT_MODE,
    MAX_TOKEN_FOOTPRINT_DIMENSION,
    get_footprint_dimensions,
    normalize_visual_fit_mode,
)
from .theme import (
    apply_v13_theme, build_themed_message_box, BrassCheckBox, EnamelButton,
    ForestBaizeTray, LeatherFrame, ParchmentCard, StyledMenu, WalnutFrame, BrassDivider,
)
from .theme import tokens as theme_tokens
from .theme.campaign_title import CampaignTitle
from .theme.widgets import LedgerSheet
from .theme.volume_dial import VolumeDial
from .window_geometry import install_dialog_geometry_persistence


def _asset_mime_path(mime):
    if mime.hasFormat(ASSET_PATH_MIME_TYPE):
        return bytes(mime.data(ASSET_PATH_MIME_TYPE)).decode("utf-8", errors="replace")
    return ""


def _drop_paths(mime):
    # Qt file URLs use forward slashes even on Windows. Match Asset Bin keys.
    for path in (_asset_mime_path(mime), *(url.toLocalFile() for url in mime.urls())):
        if path:
            yield os.path.normpath(path)


def _map_drop_path(mime):
    return next((path for path in _drop_paths(mime)
                 if os.path.splitext(path)[1].lower() in MAP_IMAGE_EXTENSIONS
                 and os.path.isfile(path)), "")


class _ActivationList(QListWidget):
    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            item = self.currentItem()
            if item is not None:
                self.itemActivated.emit(item)
            event.accept()
        else:
            super().keyPressEvent(event)


class _AssetTray(_ActivationList):
    def __init__(self, icon_size, grid_size, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(False)
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setMovement(QListWidget.Movement.Static)
        self.setDragEnabled(True)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setIconSize(icon_size)
        self._base_grid = grid_size
        self.setGridSize(grid_size)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.setMinimumSize(grid_size.width() + 20, 90)
        self.setFixedHeight(98)
        self.setMouseTracking(True)
        self.setStyleSheet(
            f"QListWidget {{ background: transparent; border: none; color: {theme_tokens.INK_ON_DARK}; }}"
            "QListWidget::item { background: transparent; border: 2px solid transparent;"
            "border-radius: 4px; padding: 1px 4px; }"
            f"QListWidget::item:hover:!selected, QListWidget::item:focus {{ background: transparent; "
            f"border-color: {theme_tokens.BRASS_BRIGHT}; color: {theme_tokens.INK_ON_DARK}; }}"
            f"QListWidget::item:selected {{ background: {theme_tokens.ENAMEL_RAMPS['primary'].default[1]}; "
            f"border-color: {theme_tokens.ICON_EMERALD_ON_DARK}; color: {theme_tokens.INK_ON_DARK}; }}"
            f"QListWidget::item:selected:focus {{ border-color: {theme_tokens.FOCUS_ON_DARK}; }}"
        )
        self.viewport().setAutoFillBackground(False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Reserve the scroll gutter before Qt lays out the icon rows. Otherwise
        # adding a scrollbar can wrap the final card and trigger another resize.
        gutter = self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent, None, self)
        available = self.width() - 2 * self.frameWidth() - gutter - 4
        columns = max(1, available // self._base_grid.width())
        cell = QSize(available // columns, self._base_grid.height())
        if available > 0 and cell != self.gridSize():
            self.setGridSize(cell)

    def startDrag(self, supportedActions):
        items = self.selectedItems()
        if not items:
            return
        item = items[0]
        path = item.data(Qt.ItemDataRole.UserRole)
        if not path:
            return
        mime = QMimeData()
        mime.setData(ASSET_PATH_MIME_TYPE, QByteArray(path.encode("utf-8")))
        drag = QDrag(self)
        drag.setMimeData(mime)
        pixmap = item.icon().pixmap(self.iconSize(), self.devicePixelRatioF())
        if not pixmap.isNull():
            drag.setPixmap(pixmap)
            size = pixmap.deviceIndependentSize()
            drag.setHotSpot(QPoint(int(size.width() / 2), int(size.height() / 2)))
        drag.exec(Qt.DropAction.CopyAction, Qt.DropAction.CopyAction)


class DraggableTokenListWidget(_AssetTray):
    def __init__(self, parent=None):
        super().__init__(QSize(64, 64), QSize(100, 92), parent)

    def keyPressEvent(self, event):
        context_key = event.key() == Qt.Key.Key_Menu or (
            event.key() == Qt.Key.Key_F10 and event.modifiers() == Qt.KeyboardModifier.ShiftModifier
        )
        if context_key and self.currentItem() is not None:
            self.customContextMenuRequested.emit(self.visualItemRect(self.currentItem()).center())
            event.accept()
        else:
            super().keyPressEvent(event)


class DraggableMapImageListWidget(_AssetTray):
    def __init__(self, parent=None):
        super().__init__(PREVIEW_MAP_DISPLAY_SIZE, QSize(100, 122), parent)
        self.asset_category = "images"
        self.setItemDelegate(AssetThumbnailDelegate(self))
        self.setFixedHeight(132)
        self.setFont(theme_tokens.ui_font(10))


class _ElidedLabel(QLabel):
    def __init__(self, text=""):
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text):
        self._full_text = text
        self.setAccessibleName(text)
        self._update_elision()

    def _update_elision(self):
        text = self.fontMetrics().elidedText(
            self._full_text, Qt.TextElideMode.ElideMiddle, self.contentsRect().width()
        )
        super().setText(text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_elision()


class _MapDropTarget(QWidget):
    mapDropped = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._dragging = False
        self._selected = False

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        focused = self._dragging or self.hasFocus()
        highlighted = self._selected or self._dragging
        if self.property("surface") == "dark":
            edge = theme_tokens.FOCUS_ON_DARK if focused else theme_tokens.BRASS_MID
            fill = theme_tokens.LEATHER_RAISED if highlighted else theme_tokens.GUNMETAL_WELL
        else:
            edge = theme_tokens.FOCUS_ON_LIGHT if focused else theme_tokens.PARCHMENT_CONTROL_EDGE
            fill = theme_tokens.PARCHMENT_HEADER if highlighted else theme_tokens.PARCHMENT_INPUT
        painter.setPen(QPen(QColor(edge), 2 if focused else 1))
        painter.setBrush(QColor(fill))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 4, 4)

    def dragEnterEvent(self, event):
        if _map_drop_path(event.mimeData()):
            self._dragging = True
            self.update()
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if _map_drop_path(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._dragging = False
        self.update()
        event.accept()

    def dropEvent(self, event):
        self._dragging = False
        self.update()
        path = _map_drop_path(event.mimeData())
        if path:
            self.mapDropped.emit(path)
            event.acceptProposedAction()
        else:
            event.ignore()


class MapImageDropField(_MapDropTarget):
    def __init__(self, label: QLabel, parent=None):
        super().__init__(parent)
        self.setObjectName("MapImageDropField")
        self.setProperty("surface", "light")
        self.setAccessibleName("Current stage map")
        self.setToolTip("Drop a map image here or browse for one.")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(9, 3, 9, 3)
        layout.addWidget(label, 1)


class TierMapDropField(_MapDropTarget):
    selected = pyqtSignal()

    def __init__(self, tier_id: str, parent=None):
        super().__init__(parent)
        self.tier_id = tier_id
        self.setObjectName("TierMapDropField")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(9, 5, 9, 5)
        self._label = _ElidedLabel()
        layout.addWidget(self._label)
        self.setMapPath("")

    def setSelected(self, selected: bool):
        self._selected = selected
        self.update()

    def setMapPath(self, path: str):
        name = os.path.basename(path) if path else "Drop map here"
        self._label.setText(name)
        self.setAccessibleName(name)
        self.setToolTip(path)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.selected.emit()
            event.accept()
        else:
            super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.selected.emit()
            event.accept()
        else:
            super().keyPressEvent(event)



class _EncounterCheckBox(BrassCheckBox):
    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            event.accept()
        else:
            super().keyPressEvent(event)

class _StageTabBar(QTabBar):
    mapDropped = pyqtSignal(str, str)

    def __init__(self):
        super().__init__()
        self.setAccessibleName("Encounter stages")
        self.setExpanding(False)
        self.setUsesScrollButtons(True)
        self.setElideMode(Qt.TextElideMode.ElideRight)
        self.setDrawBase(False)
        self.setAcceptDrops(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def tabSizeHint(self, index):
        size = super().tabSizeHint(index)
        size.setWidth(min(186, size.width()))
        return size

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()  # Arrow keys already activate the focused tab.
        else:
            super().keyPressEvent(event)

    def dragEnterEvent(self, event):
        if not isinstance(event.source(), DraggableTokenListWidget) and _map_drop_path(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self.tabAt(event.position().toPoint()) >= 0:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        index = self.tabAt(event.position().toPoint())
        path = _map_drop_path(event.mimeData())
        if index >= 0 and path and not isinstance(event.source(), DraggableTokenListWidget):
            self.mapDropped.emit(self.tabData(index), path)
            event.acceptProposedAction()
        else:
            event.ignore()


class _StageSwitcher(QComboBox):
    def initStyleOption(self, option):
        super().initStyleOption(option)
        edit_rect = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, option, QStyle.SubControl.SC_ComboBoxEditField, self
        )
        option.currentText = self.fontMetrics().elidedText(
            option.currentText, Qt.TextElideMode.ElideRight, edit_rect.width()
        )


def _button(text, callback, *, variant="secondary", icon_name=None, compact=True):
    button = EnamelButton(text, variant=variant, icon_name=icon_name, compact=compact)
    button.setMinimumWidth(button.sizeHint().width())
    button.clicked.connect(callback)
    return button


class _HelpButton(QToolButton):
    def __init__(self, title, message, *, dark=False):
        super().__init__()
        self.setText("i")
        self.setAccessibleName(f"{title} help")
        self.setAccessibleDescription(message)
        self.setToolTip(f'<qt><b>{title}</b><br>{message}</qt>')
        self.setFixedSize(21, 21)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        ring = "#e0bd79" if dark else "#644326"
        self.setStyleSheet(
            "QToolButton { color: #ffe4a8; background: #23372b; font: bold 14px serif;"
            f"border: 1px solid {ring}; border-radius: 10px; padding: 0; }}"
            "QToolButton:hover, QToolButton:focus { background: #684422; border: 2px solid #efb84e; }"
        )
        self.clicked.connect(self._show_help)

    def _show_help(self):
        QToolTip.showText(self.mapToGlobal(self.rect().bottomLeft()), self.toolTip(), self)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
            self._show_help()

    def focusOutEvent(self, event):
        QToolTip.hideText()
        super().focusOutEvent(event)


class _SettingsSection(QWidget):
    def __init__(self, title, help_text=None):
        super().__init__()
        self.content_layout = QVBoxLayout(self)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(8)
        heading = QHBoxLayout()
        heading.addStretch()
        self.title_label = QLabel(title)
        self.title_label.setObjectName("encounterSectionTitle")
        self.title_label.setFont(theme_tokens.display_font(15))
        heading.addWidget(self.title_label)
        if help_text:
            heading.addWidget(_HelpButton(title, help_text))
        heading.addStretch()
        self.content_layout.addLayout(heading)


def _vertical_scroll(content):
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setWidget(content)
    scroll.viewport().setAutoFillBackground(False)
    content.setAutoFillBackground(False)
    return scroll


# --- MapPreviewLabel Class ---
class MapPreviewLabel(QLabel):
    tokenPlaced = pyqtSignal(str, int, int) 
    tokenRemoved = pyqtSignal(int, int)    
    zoomChanged = pyqtSignal(float)
    mapDropped = pyqtSignal(str)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._pixmap: QPixmap = QPixmap()
        self._grid_visible: bool = True
        self._grid_size: int = 50
        self._grid_offset_x: int = 0
        self._grid_offset_y: int = 0
        self._placed_tokens: List[Dict[str, Union[str, int]]] = []
        self._fog_squares: Dict[Tuple[int, int], Dict[str, Union[str, int]]] = {}
        self._difficult_terrain_squares: Dict[Tuple[int, int], Dict[str, Union[str, int]]] = {}
        self._fog_add_enabled = False
        self._fog_mode = DEFAULT_FOG_MODE
        self._fog_color = DEFAULT_FOG_COLOR
        self._fog_drag_start_grid: Optional[Tuple[int, int]] = None
        self._fog_drag_current_grid: Optional[Tuple[int, int]] = None
        self._fog_drag_mode: Optional[str] = None
        self._terrain_add_enabled = False
        self._terrain_drag_start_grid: Optional[Tuple[int, int]] = None
        self._terrain_drag_current_grid: Optional[Tuple[int, int]] = None
        self._terrain_drag_mode: Optional[str] = None
        self._token_pixmap_cache: Dict[str, Optional[QPixmap]] = {}
        self._scaled_token_pixmap_cache: Dict[Tuple[str, int], Optional[QPixmap]] = {}
        self._all_fog_texture: Optional[QPixmap] = None
        self._zoom_level: float = 1.0
        self._view_center_map: QPointF = QPointF(0.0, 0.0)
        self._is_panning: bool = False
        self._pan_last_pos: QPointF = QPointF()

        # For drag hover highlight
        self._drag_hover_grid_cell: Optional[Tuple[int, int]] = None
        self._drag_hover_footprint: Tuple[int, int] = (DEFAULT_TOKEN_FOOTPRINT_WIDTH, DEFAULT_TOKEN_FOOTPRINT_HEIGHT)
        self._drag_hover_valid = False
        self._token_profile_lookup: Optional[Callable[[str], Dict[str, Union[int, str]]]] = None
        self._token_asset_lookup: Optional[Callable[[str], str]] = None
        self._map_asset_lookup: Optional[Callable[[str], str]] = None

        self._placement_path = None
        self._keyboard_cell = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Encounter map preview")
        self.setAccessibleDescription(
            "Arrow keys move the grid cursor. Activate a token in Available Tokens, "
            "then press Space to place it. Delete removes a token. With a brush active, "
            "Space paints and Delete erases."
        )
        self.setToolTip("Middle-drag to pan · Scroll to zoom · Click a placed token to remove it")
        self.setMinimumSize(280, 190)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAcceptDrops(True) 

    def setTokenProfileLookup(self, profile_lookup: Optional[Callable[[str], Dict[str, Union[int, str]]]]):
        self._token_profile_lookup = profile_lookup

    def setTokenAssetLookup(self, lookup: Callable[[str], str]):
        self._token_asset_lookup = lookup

    def setMapAssetLookup(self, lookup: Callable[[str], str]):
        self._map_asset_lookup = lookup

    def _get_token_entry_footprint(self, token_info: Dict[str, Union[str, int]]) -> Tuple[int, int]:
        return get_footprint_dimensions(token_info)

    def _get_token_entry_visual_fit_mode(self, token_info: Dict[str, Union[str, int]]) -> str:
        return normalize_visual_fit_mode(token_info.get("visual_fit_mode", DEFAULT_TOKEN_VISUAL_FIT_MODE))

    def _iter_footprint_cells(self, grid_x: int, grid_y: int, footprint_w: int, footprint_h: int):
        width, height = get_footprint_dimensions({"footprint_w": footprint_w, "footprint_h": footprint_h})
        for dx in range(width):
            for dy in range(height):
                yield (grid_x + dx, grid_y + dy)

    def _get_token_footprint_rect(self, grid_x: int, grid_y: int, footprint_w: int, footprint_h: int) -> Optional[QRect]:
        draw_rect, scale = self._get_map_draw_rect_and_scale()
        if not draw_rect or scale <= 1e-6 or self._grid_size <= 0:
            return None
        width, height = get_footprint_dimensions({"footprint_w": footprint_w, "footprint_h": footprint_h})
        cell_x_on_map = grid_x * self._grid_size + self._grid_offset_x
        cell_y_on_map = grid_y * self._grid_size + self._grid_offset_y
        footprint_width_on_map = self._grid_size * width
        footprint_height_on_map = self._grid_size * height
        footprint_screen_x = draw_rect.left() + (cell_x_on_map * scale)
        footprint_screen_y = draw_rect.top() + (cell_y_on_map * scale)
        footprint_screen_width = footprint_width_on_map * scale
        footprint_screen_height = footprint_height_on_map * scale
        if footprint_screen_width <= 1e-6 or footprint_screen_height <= 1e-6:
            return None
        token_screen_width = max(1.0, footprint_screen_width * PREVIEW_TOKEN_CELL_FILL_RATIO)
        token_screen_height = max(1.0, footprint_screen_height * PREVIEW_TOKEN_CELL_FILL_RATIO)
        screen_center_x = footprint_screen_x + (footprint_screen_width / 2.0)
        screen_center_y = footprint_screen_y + (footprint_screen_height / 2.0)
        token_rect = QRect(
            int(round(screen_center_x - (token_screen_width / 2.0))),
            int(round(screen_center_y - (token_screen_height / 2.0))),
            int(round(token_screen_width)),
            int(round(token_screen_height)),
        )
        return token_rect if token_rect.width() > 0 and token_rect.height() > 0 else None

    def _find_token_anchor_at_grid(self, grid_x: int, grid_y: int) -> Optional[Tuple[int, int]]:
        for token in reversed(self._placed_tokens):
            try:
                anchor_x = int(token['grid_x'])
                anchor_y = int(token['grid_y'])
            except (KeyError, TypeError, ValueError):
                continue
            width, height = self._get_token_entry_footprint(token)
            if (grid_x, grid_y) in set(self._iter_footprint_cells(anchor_x, anchor_y, width, height)):
                return (anchor_x, anchor_y)
        return None

    def _is_footprint_within_map(self, grid_x: int, grid_y: int, footprint_w: int, footprint_h: int) -> bool:
        if self._pixmap.isNull() or self._grid_size <= 0:
            return True
        width, height = get_footprint_dimensions({"footprint_w": footprint_w, "footprint_h": footprint_h})
        left = float(grid_x) * self._grid_size + self._grid_offset_x
        top = float(grid_y) * self._grid_size + self._grid_offset_y
        right = left + (self._grid_size * width)
        bottom = top + (self._grid_size * height)
        return left >= 0 and top >= 0 and right <= float(self._pixmap.width()) and bottom <= float(self._pixmap.height())

    def _can_place_footprint(self, grid_x: int, grid_y: int, footprint_w: int, footprint_h: int) -> bool:
        if not self._is_footprint_within_map(grid_x, grid_y, footprint_w, footprint_h):
            return False
        target_cells = set(self._iter_footprint_cells(grid_x, grid_y, footprint_w, footprint_h))
        for token in self._placed_tokens:
            try:
                ax = int(token['grid_x']); ay = int(token['grid_y'])
            except (KeyError, TypeError, ValueError):
                continue
            other_width, other_height = self._get_token_entry_footprint(token)
            other_cells = set(self._iter_footprint_cells(ax, ay, other_width, other_height))
            if target_cells.intersection(other_cells):
                return False
        return True

    def setPixmap(self, pixmap: QPixmap):
        self._pixmap = pixmap if pixmap and not pixmap.isNull() else QPixmap()
        self._scaled_token_pixmap_cache.clear()
        self._keyboard_cell = None
        self._reset_view()
        self.update()

    def setGridSettings(self, visible: bool, size: int, offset_x: int, offset_y: int):
        if (size, offset_x, offset_y) != (self._grid_size, self._grid_offset_x, self._grid_offset_y):
            self._keyboard_cell = None
        self._grid_visible = visible
        self._grid_size = max(1, size) 
        self._grid_offset_x = offset_x
        self._grid_offset_y = offset_y
        self._scaled_token_pixmap_cache.clear()
        self.update()

    def updatePlacedTokens(self, tokens_data: List[Dict[str, Union[str, int]]]):
        self._placed_tokens = []
        for token in tokens_data:
            if not (isinstance(token, dict) and 'path' in token and 'grid_x' in token and 'grid_y' in token):
                continue
            token_copy = dict(token)
            token_copy['footprint_w'], token_copy['footprint_h'] = get_footprint_dimensions(token_copy)
            token_copy['visual_fit_mode'] = normalize_visual_fit_mode(
                token_copy.get('visual_fit_mode', DEFAULT_TOKEN_VISUAL_FIT_MODE)
            )
            self._placed_tokens.append(token_copy)
        for token_info in self._placed_tokens:
            self._load_token_pixmap(str(token_info['path']))
        self.update()

    def updateFogSquares(self, fog_squares: List[Dict[str, Union[str, int]]]):
        self._fog_squares = {}
        if BattleMapWidget is not None:
            self._fog_squares = BattleMapWidget.normalize_fog_squares(fog_squares)
        elif isinstance(fog_squares, list):
            for entry in fog_squares:
                if not isinstance(entry, dict):
                    continue
                try:
                    grid_x = int(entry.get("grid_x"))
                    grid_y = int(entry.get("grid_y"))
                except (TypeError, ValueError):
                    continue
                self._fog_squares[(grid_x, grid_y)] = {
                    "grid_x": grid_x,
                    "grid_y": grid_y,
                    "mode": str(entry.get("mode", DEFAULT_FOG_MODE)),
                    "color": str(entry.get("color", DEFAULT_FOG_COLOR)),
                }
        self.update()

    def getFogSquares(self) -> List[Dict[str, Union[str, int]]]:
        if BattleMapWidget is not None:
            return BattleMapWidget.serialize_fog_squares(self._fog_squares)
        return [dict(entry) for entry in self._fog_squares.values()]

    def setFogToolSettings(self, enabled: bool, mode: str, color: str):
        self._fog_add_enabled = bool(enabled)
        if self._fog_add_enabled:
            self.setDifficultTerrainToolEnabled(False)
        self._fog_mode = BattleMapWidget.normalize_fog_mode(mode) if BattleMapWidget is not None else str(mode or DEFAULT_FOG_MODE)
        self._fog_color = BattleMapWidget.normalize_fog_color(color) if BattleMapWidget is not None else str(color or DEFAULT_FOG_COLOR)
        self._fog_drag_start_grid = None
        self._fog_drag_current_grid = None
        self._fog_drag_mode = None
        self.setCursor(Qt.CursorShape.CrossCursor if self._fog_add_enabled else Qt.CursorShape.ArrowCursor)
        self.update()

    def updateDifficultTerrainSquares(self, terrain_squares: List[Dict[str, Union[str, int]]]):
        if BattleMapWidget is not None:
            self._difficult_terrain_squares = BattleMapWidget.normalize_difficult_terrain_squares(terrain_squares)
        else:
            self._difficult_terrain_squares = {}
            if isinstance(terrain_squares, list):
                for entry in terrain_squares:
                    if not isinstance(entry, dict):
                        continue
                    try:
                        grid_x = int(entry.get("grid_x"))
                        grid_y = int(entry.get("grid_y"))
                    except (TypeError, ValueError):
                        continue
                    self._difficult_terrain_squares[(grid_x, grid_y)] = {"grid_x": grid_x, "grid_y": grid_y}
        self.update()

    def getDifficultTerrainSquares(self) -> List[Dict[str, Union[str, int]]]:
        if BattleMapWidget is not None:
            return BattleMapWidget.serialize_difficult_terrain_squares(self._difficult_terrain_squares)
        return [dict(entry) for entry in self._difficult_terrain_squares.values()]

    def setDifficultTerrainToolEnabled(self, enabled: bool):
        self._terrain_add_enabled = bool(enabled)
        if self._terrain_add_enabled:
            self._fog_add_enabled = False
            self._fog_drag_start_grid = None
            self._fog_drag_current_grid = None
            self._fog_drag_mode = None
        self._terrain_drag_start_grid = None
        self._terrain_drag_current_grid = None
        self._terrain_drag_mode = None
        self.setCursor(Qt.CursorShape.CrossCursor if self._terrain_add_enabled else Qt.CursorShape.ArrowCursor)
        self.update()

    def _iter_grid_rect_cells(self, start_grid: Tuple[int, int], end_grid: Tuple[int, int]):
        min_x, max_x = sorted((int(start_grid[0]), int(end_grid[0])))
        min_y, max_y = sorted((int(start_grid[1]), int(end_grid[1])))
        for gx in range(min_x, max_x + 1):
            for gy in range(min_y, max_y + 1):
                yield gx, gy

    def _paint_fog_rect(self, start_grid: Tuple[int, int], end_grid: Tuple[int, int]) -> bool:
        changed = False
        for gx, gy in self._iter_grid_rect_cells(start_grid, end_grid):
            entry = {
                "grid_x": gx,
                "grid_y": gy,
                "mode": self._fog_mode,
                "color": self._fog_color,
            }
            if self._fog_squares.get((gx, gy)) != entry:
                self._fog_squares[(gx, gy)] = entry
                changed = True
        return changed

    def _remove_fog_at_grid(self, grid_coords: Tuple[int, int]) -> bool:
        return self._fog_squares.pop((int(grid_coords[0]), int(grid_coords[1])), None) is not None

    def _remove_fog_rect(self, start_grid: Tuple[int, int], end_grid: Tuple[int, int]) -> bool:
        changed = False
        for cell in self._iter_grid_rect_cells(start_grid, end_grid):
            if self._fog_squares.pop(cell, None) is not None:
                changed = True
        return changed

    def _paint_difficult_terrain_rect(self, start_grid: Tuple[int, int], end_grid: Tuple[int, int]) -> bool:
        changed = False
        for gx, gy in self._iter_grid_rect_cells(start_grid, end_grid):
            entry = {"grid_x": gx, "grid_y": gy}
            if self._difficult_terrain_squares.get((gx, gy)) != entry:
                self._difficult_terrain_squares[(gx, gy)] = entry
                changed = True
        return changed

    def _remove_difficult_terrain_rect(self, start_grid: Tuple[int, int], end_grid: Tuple[int, int]) -> bool:
        changed = False
        for cell in self._iter_grid_rect_cells(start_grid, end_grid):
            if self._difficult_terrain_squares.pop(cell, None) is not None:
                changed = True
        return changed

    def _load_all_fog_texture(self) -> Optional[QPixmap]:
        if self._all_fog_texture is not None:
            return self._all_fog_texture
        texture = QPixmap(ALL_FOG_TEXTURE_PATH) if ALL_FOG_TEXTURE_PATH else QPixmap()
        self._all_fog_texture = texture if not texture.isNull() else None
        return self._all_fog_texture

    def _draw_fog_texture_in_rect(
        self,
        painter: QPainter,
        rect: QRectF,
        color: QColor,
        opacity: int,
        use_image_texture: bool = False,
    ) -> None:
        if use_image_texture:
            texture = self._load_all_fog_texture()
            if texture is not None and not texture.isNull():
                painter.drawPixmap(rect, texture, QRectF(texture.rect()))
                tint = QColor(color)
                painter.save()
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
                tint.setAlpha(165)
                painter.fillRect(rect, tint)
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
                tint.setAlpha(58)
                painter.fillRect(rect, tint)
                painter.restore()
                return

        fog_color = QColor(color)
        fog_color.setAlpha(max(0, min(255, opacity)))
        painter.fillRect(rect, fog_color)
        painter.setPen(QPen(QColor(255, 255, 255, max(20, min(76, opacity // 3))), max(1, int(rect.width() * 0.025))))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(3):
            inset = rect.width() * (0.12 + i * 0.08)
            painter.drawArc(
                rect.adjusted(
                    inset,
                    rect.height() * (0.16 + i * 0.07),
                    -inset * 0.55,
                    -rect.height() * (0.18 + i * 0.04),
                ),
                20 * 16,
                150 * 16,
            )

    def _draw_fog_squares(self, painter: QPainter, draw_rect: QRect, scale: float) -> None:
        if not self._fog_squares or self._grid_size <= 0 or scale <= 1e-6:
            return
        for (gx, gy), entry in self._fog_squares.items():
            cell_map_x = gx * self._grid_size + self._grid_offset_x
            cell_map_y = gy * self._grid_size + self._grid_offset_y
            rect = QRectF(
                draw_rect.left() + (cell_map_x * scale),
                draw_rect.top() + (cell_map_y * scale),
                self._grid_size * scale,
                self._grid_size * scale,
            )
            if not draw_rect.intersects(rect.toRect()):
                continue
            color = QColor(str(entry.get("color", DEFAULT_FOG_COLOR)))
            if not color.isValid():
                color = QColor(DEFAULT_FOG_COLOR)
            self._draw_fog_texture_in_rect(
                painter,
                rect,
                color,
                255 if str(entry.get("mode", DEFAULT_FOG_MODE)) == FOG_MODE_ALL else 118,
                use_image_texture=(str(entry.get("mode", DEFAULT_FOG_MODE)) == FOG_MODE_ALL),
            )

    def _draw_difficult_terrain_texture(self, painter: QPainter, rect: QRectF, scale: float) -> None:
        if rect.isEmpty():
            return
        base = QColor(DEFAULT_DIFFICULT_TERRAIN_COLOR)
        base.setAlpha(62)
        painter.fillRect(rect, base)
        pen_width = max(1.0, self._grid_size * scale * 0.035)
        painter.setPen(QPen(QColor(245, 226, 160, 92), pen_width))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        inset = rect.width() * 0.08
        painter.drawRect(rect.adjusted(inset, inset, -inset, -inset))

        scar_pen = QPen(QColor(55, 45, 35, 150), max(1.0, rect.width() * 0.045))
        scar_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(scar_pen)
        for x1, y1, x2, y2 in (
            (0.18, 0.72, 0.44, 0.30),
            (0.42, 0.82, 0.78, 0.48),
            (0.18, 0.35, 0.36, 0.18),
            (0.62, 0.28, 0.84, 0.18),
        ):
            painter.drawLine(
                QPointF(rect.left() + rect.width() * x1, rect.top() + rect.height() * y1),
                QPointF(rect.left() + rect.width() * x2, rect.top() + rect.height() * y2),
            )

        painter.setPen(QPen(QColor(35, 31, 27, 130), max(0.75, rect.width() * 0.02)))
        painter.setBrush(QColor(210, 199, 166, 102))
        pebble_size = max(1.5, rect.width() * 0.07)
        for px, py, pebble_scale in ((0.27, 0.52, 0.9), (0.53, 0.36, 0.7), (0.72, 0.68, 0.8)):
            center = QPointF(rect.left() + rect.width() * px, rect.top() + rect.height() * py)
            radius = pebble_size * pebble_scale
            painter.drawEllipse(center, radius, radius * 0.72)

    def _draw_difficult_terrain_squares(self, painter: QPainter, draw_rect: QRect, scale: float) -> None:
        if not self._difficult_terrain_squares or self._grid_size <= 0 or scale <= 1e-6:
            return
        for gx, gy in self._difficult_terrain_squares:
            cell_map_x = gx * self._grid_size + self._grid_offset_x
            cell_map_y = gy * self._grid_size + self._grid_offset_y
            rect = QRectF(
                draw_rect.left() + (cell_map_x * scale),
                draw_rect.top() + (cell_map_y * scale),
                self._grid_size * scale,
                self._grid_size * scale,
            )
            if draw_rect.intersects(rect.toRect()):
                self._draw_difficult_terrain_texture(painter, rect, scale)

    def _draw_fog_drag_preview(self, painter: QPainter, draw_rect: QRect, scale: float) -> None:
        if not self._fog_add_enabled or self._fog_drag_start_grid is None or self._fog_drag_current_grid is None:
            return
        if self._fog_drag_mode == "remove":
            color = QColor(255, 70, 70, 70)
            pen_color = QColor(255, 70, 70, 210)
        else:
            color = QColor(self._fog_color)
            color.setAlpha(85)
            pen_color = QColor(255, 255, 255, 180)
        painter.setPen(QPen(pen_color, 1))
        painter.setBrush(color)
        for gx, gy in self._iter_grid_rect_cells(self._fog_drag_start_grid, self._fog_drag_current_grid):
            cell_map_x = gx * self._grid_size + self._grid_offset_x
            cell_map_y = gy * self._grid_size + self._grid_offset_y
            painter.drawRect(QRectF(
                draw_rect.left() + (cell_map_x * scale),
                draw_rect.top() + (cell_map_y * scale),
                self._grid_size * scale,
                self._grid_size * scale,
            ))

    def _draw_difficult_terrain_drag_preview(self, painter: QPainter, draw_rect: QRect, scale: float) -> None:
        if not self._terrain_add_enabled or self._terrain_drag_start_grid is None or self._terrain_drag_current_grid is None:
            return
        if self._terrain_drag_mode == "remove":
            color = QColor(255, 70, 70, 70)
            pen_color = QColor(255, 70, 70, 210)
        else:
            color = QColor(DEFAULT_DIFFICULT_TERRAIN_COLOR)
            color.setAlpha(88)
            pen_color = QColor(245, 226, 160, 210)
        painter.setPen(QPen(pen_color, 1))
        painter.setBrush(color)
        for gx, gy in self._iter_grid_rect_cells(self._terrain_drag_start_grid, self._terrain_drag_current_grid):
            cell_map_x = gx * self._grid_size + self._grid_offset_x
            cell_map_y = gy * self._grid_size + self._grid_offset_y
            painter.drawRect(QRectF(
                draw_rect.left() + (cell_map_x * scale),
                draw_rect.top() + (cell_map_y * scale),
                self._grid_size * scale,
                self._grid_size * scale,
            ))

    def getZoomLevel(self) -> float:
        return self._zoom_level

    @pyqtSlot()
    def zoomIn(self):
        self.setZoomLevel(self._zoom_level * PREVIEW_ZOOM_FACTOR)

    @pyqtSlot()
    def zoomOut(self):
        self.setZoomLevel(self._zoom_level / PREVIEW_ZOOM_FACTOR)

    @pyqtSlot()
    def resetZoom(self):
        if self._pixmap.isNull():
            self._zoom_level = 1.0
            self.zoomChanged.emit(self._zoom_level)
            self.update()
            return
        self._zoom_level = 1.0
        self._view_center_map = QPointF(self._pixmap.width() / 2.0, self._pixmap.height() / 2.0)
        self._clamp_view_center()
        self.zoomChanged.emit(self._zoom_level)
        self.update()

    def setZoomLevel(self, zoom_level: float, anchor_widget_pos: Optional[QPointF] = None):
        if self._pixmap.isNull():
            return
        clamped_zoom = max(PREVIEW_MIN_ZOOM, min(PREVIEW_MAX_ZOOM, float(zoom_level)))
        if abs(clamped_zoom - self._zoom_level) < 1e-6:
            return

        draw_rect, old_scale = self._get_map_draw_rect_and_scale()
        if anchor_widget_pos is None:
            anchor_widget_pos = QPointF(self.width() / 2.0, self.height() / 2.0)

        if draw_rect and old_scale > 1e-6:
            anchor_map_x = (anchor_widget_pos.x() - draw_rect.left()) / old_scale
            anchor_map_y = (anchor_widget_pos.y() - draw_rect.top()) / old_scale
        else:
            anchor_map_x = self._pixmap.width() / 2.0
            anchor_map_y = self._pixmap.height() / 2.0

        self._zoom_level = clamped_zoom
        new_scale = self._get_current_scale()
        if new_scale <= 1e-6:
            self.zoomChanged.emit(self._zoom_level)
            self.update()
            return

        widget_center = QPointF(self.width() / 2.0, self.height() / 2.0)
        self._view_center_map = QPointF(
            anchor_map_x - (anchor_widget_pos.x() - widget_center.x()) / new_scale,
            anchor_map_y - (anchor_widget_pos.y() - widget_center.y()) / new_scale,
        )
        self._clamp_view_center()
        self.zoomChanged.emit(self._zoom_level)
        self.update()

    def _reset_view(self):
        if self._pixmap.isNull():
            self._zoom_level = 1.0
            self._view_center_map = QPointF(0.0, 0.0)
        else:
            self._zoom_level = 1.0
            self._view_center_map = QPointF(self._pixmap.width() / 2.0, self._pixmap.height() / 2.0)
            self._clamp_view_center()
        self.zoomChanged.emit(self._zoom_level)

    def _get_fit_scale(self) -> float:
        if self._pixmap.isNull():
            return 1.0
        pixmap_w = self._pixmap.width()
        pixmap_h = self._pixmap.height()
        if pixmap_w <= 0 or pixmap_h <= 0 or self.width() <= 0 or self.height() <= 0:
            return 1.0
        return min(self.width() / pixmap_w, self.height() / pixmap_h)

    def _get_current_scale(self) -> float:
        return self._get_fit_scale() * self._zoom_level

    def _clamp_view_center(self):
        if self._pixmap.isNull():
            return
        scale = self._get_current_scale()
        if scale <= 1e-6:
            return

        map_w = float(self._pixmap.width())
        map_h = float(self._pixmap.height())
        visible_half_w = self.width() / (2.0 * scale) if self.width() > 0 else map_w / 2.0
        visible_half_h = self.height() / (2.0 * scale) if self.height() > 0 else map_h / 2.0

        min_cx = visible_half_w
        max_cx = map_w - visible_half_w
        if min_cx > max_cx:
            center_x = map_w / 2.0
        else:
            center_x = max(min_cx, min(max_cx, self._view_center_map.x()))

        min_cy = visible_half_h
        max_cy = map_h - visible_half_h
        if min_cy > max_cy:
            center_y = map_h / 2.0
        else:
            center_y = max(min_cy, min(max_cy, self._view_center_map.y()))

        self._view_center_map = QPointF(center_x, center_y)

    def _load_token_pixmap(self, path: str) -> Optional[QPixmap]:
        if path in self._token_pixmap_cache:
            return self._token_pixmap_cache[path]
        pixmap = QPixmap(path)
        source_pixmap = None if pixmap.isNull() else pixmap
        self._token_pixmap_cache[path] = source_pixmap
        return source_pixmap

    def _get_map_draw_rect_and_scale(self) -> Tuple[Optional[QRect], float]:
        if self._pixmap.isNull():
            return None, 1.0
        pixmap_w = self._pixmap.width()
        pixmap_h = self._pixmap.height()
        if pixmap_w <= 0 or pixmap_h <= 0:
            return None, 1.0

        self._clamp_view_center()
        scale = self._get_current_scale()
        if scale <= 1e-6:
            return None, 1.0

        draw_w = int(round(pixmap_w * scale))
        draw_h = int(round(pixmap_h * scale))
        draw_x = int(round((self.width() / 2.0) - (self._view_center_map.x() * scale)))
        draw_y = int(round((self.height() / 2.0) - (self._view_center_map.y() * scale)))
        draw_rect = QRect(draw_x, draw_y, draw_w, draw_h)
        return draw_rect, scale

    def _grid_axis_index(self, screen_coord: int, draw_origin: int, scale: float, offset: int) -> int:
        return math.floor((((screen_coord - draw_origin) / scale) - offset) / self._grid_size)

    def _grid_line_screen_pos(self, map_coord: int, draw_origin: int, scale: float, offset: int) -> int:
        target_cell = round((map_coord - offset) / self._grid_size)
        screen_pos = draw_origin + int(round(map_coord * scale))
        while self._grid_axis_index(screen_pos, draw_origin, scale, offset) < target_cell:
            screen_pos += 1
        while self._grid_axis_index(screen_pos - 1, draw_origin, scale, offset) >= target_cell:
            screen_pos -= 1
        return screen_pos

    def _get_grid_coords_from_pos(self, widget_pos: QPoint) -> Optional[Tuple[int, int]]:
        draw_rect, scale = self._get_map_draw_rect_and_scale()
        if not draw_rect or scale <= 1e-6 or self._grid_size <= 0: return None
        if not draw_rect.contains(widget_pos): return None

        grid_x = self._grid_axis_index(widget_pos.x(), draw_rect.left(), scale, self._grid_offset_x)
        grid_y = self._grid_axis_index(widget_pos.y(), draw_rect.top(), scale, self._grid_offset_y)
        return int(grid_x), int(grid_y)

    def _get_rect_for_grid_cell(self, grid_x: int, grid_y: int) -> Optional[QRect]:
        draw_rect, scale = self._get_map_draw_rect_and_scale()
        if not draw_rect or scale <= 1e-6: return None

        cell_x_on_map = grid_x * self._grid_size + self._grid_offset_x
        cell_y_on_map = grid_y * self._grid_size + self._grid_offset_y
        cell_screen_x = draw_rect.left() + (cell_x_on_map * scale)
        cell_screen_y = draw_rect.top() + (cell_y_on_map * scale)
        cell_screen_size = self._grid_size * scale
        if cell_screen_size <= 1e-6:
            return None

        token_screen_size = max(1.0, cell_screen_size * PREVIEW_TOKEN_CELL_FILL_RATIO)
        screen_center_x = cell_screen_x + (cell_screen_size / 2.0)
        screen_center_y = cell_screen_y + (cell_screen_size / 2.0)

        token_rect = QRect(
            int(round(screen_center_x - (token_screen_size / 2.0))),
            int(round(screen_center_y - (token_screen_size / 2.0))),
            int(round(token_screen_size)),
            int(round(token_screen_size)),
        )
        return token_rect if token_rect.width() > 0 and token_rect.height() > 0 else None

    def paintEvent(self, event: QPaintEvent):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(theme_tokens.LEATHER_DEEP))
        draw_rect, scale = self._get_map_draw_rect_and_scale()
        
        if draw_rect and not self._pixmap.isNull():
            painter.drawPixmap(draw_rect, self._pixmap) 
        else:
            painter.setPen(QColor(theme_tokens.INK_MUTED_DARK))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No map loaded")
            self._draw_viewport_border(painter)
            return

        self._draw_difficult_terrain_squares(painter, draw_rect, scale)

        if self._grid_visible and self._grid_size * scale >= 2:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            painter.setClipRect(draw_rect)
            painter.setPen(QPen(QColor(100, 100, 100, 180), 1))
            start_x = self._grid_offset_x % self._grid_size
            start_y = self._grid_offset_y % self._grid_size
            for x in range(start_x, self._pixmap.width(), self._grid_size):
                screen_x = self._grid_line_screen_pos(x, draw_rect.left(), scale, self._grid_offset_x)
                painter.drawLine(screen_x, draw_rect.top(), screen_x, draw_rect.bottom())
            for y in range(start_y, self._pixmap.height(), self._grid_size):
                screen_y = self._grid_line_screen_pos(y, draw_rect.top(), scale, self._grid_offset_y)
                painter.drawLine(draw_rect.left(), screen_y, draw_rect.right(), screen_y)
            painter.restore()

        for token_info in self._placed_tokens:
            footprint_w, footprint_h = self._get_token_entry_footprint(token_info)
            token_draw_rect = self._get_token_footprint_rect(
                int(token_info['grid_x']),
                int(token_info['grid_y']),
                footprint_w,
                footprint_h,
            )
            if not token_draw_rect:
                continue
            if not draw_rect.intersects(token_draw_rect):
                continue
            token_pixmap = self._load_token_pixmap(str(token_info['path']))
            if token_pixmap:
                draw_rect_f = QRectF(token_draw_rect)
                if self._get_token_entry_visual_fit_mode(token_info) == "contain":
                    scaled_size = token_pixmap.size().scaled(
                        token_draw_rect.size(),
                        Qt.AspectRatioMode.KeepAspectRatio,
                    )
                    draw_rect_f = QRectF(0, 0, float(scaled_size.width()), float(scaled_size.height()))
                    draw_rect_f.moveCenter(QRectF(token_draw_rect).center())
                painter.drawPixmap(draw_rect_f, token_pixmap, QRectF(token_pixmap.rect()))

        self._draw_fog_squares(painter, draw_rect, scale)
        self._draw_fog_drag_preview(painter, draw_rect, scale)
        self._draw_difficult_terrain_drag_preview(painter, draw_rect, scale)
        
        if self._drag_hover_grid_cell is not None:
            self._draw_token_drag_preview(painter, draw_rect, scale)
        
        if self.hasFocus() and self._keyboard_grid_cell() is not None:
            cursor = self._get_rect_for_grid_cell(*self._keyboard_cell)
            if cursor is not None:
                painter.setPen(QPen(QColor(theme_tokens.LEATHER_DEEP), 4))
                painter.drawRect(cursor.adjusted(1, 1, -1, -1))
                painter.setPen(QPen(QColor(theme_tokens.FOCUS_ON_DARK), 2))
                painter.drawRect(cursor.adjusted(1, 1, -1, -1))
        self._draw_viewport_border(painter)

    def _draw_token_drag_preview(self, painter, draw_rect, scale):
        gx, gy = self._drag_hover_grid_cell
        width, height = self._drag_hover_footprint
        cell_size = self._grid_size * scale
        footprint = QRectF(
            draw_rect.left() + (gx * self._grid_size + self._grid_offset_x) * scale,
            draw_rect.top() + (gy * self._grid_size + self._grid_offset_y) * scale,
            width * cell_size, height * cell_size,
        )
        visible_bounds = QRectF(draw_rect).intersected(QRectF(self.rect()))
        if not footprint.intersects(visible_bounds):
            return

        valid = self._drag_hover_valid
        inset = min(2.5, footprint.width() / 4, footprint.height() / 4)
        clipped = footprint.intersected(visible_bounds)
        box_inset = min(inset, clipped.width() / 4, clipped.height() / 4)
        visible_frame = clipped.adjusted(box_inset, box_inset, -box_inset, -box_inset)
        halo = QColor("#14110E")
        line_style = Qt.PenStyle.SolidLine if valid else Qt.PenStyle.DashLine
        painter.save()
        painter.setClipRect(visible_bounds)
        painter.fillRect(footprint, QColor(46, 212, 122, 55) if valid else QColor(255, 90, 82, 55))
        if visible_frame.width() >= 6 and visible_frame.height() >= 6:
            painter.setPen(QPen(halo, 4, line_style, Qt.PenCapStyle.FlatCap))
            painter.drawRect(visible_frame)
            painter.setPen(QPen(
                QColor("#D9F7E6" if valid else "#FFF0EE"), 2,
                line_style, Qt.PenCapStyle.FlatCap,
            ))
            painter.drawRect(visible_frame)

        min_cue = 16.0
        cue_box = QRectF(visible_frame)
        if cue_box.width() < min_cue:
            left = max(visible_bounds.left() + 3.0, min(cue_box.left(), visible_bounds.right() - 3.0 - min_cue))
            cue_box.setLeft(left)
            cue_box.setWidth(min(min_cue, max(4.0, visible_bounds.width() - 6.0)))
        if cue_box.height() < min_cue:
            top = max(visible_bounds.top() + 3.0, min(cue_box.top(), visible_bounds.bottom() - 3.0 - min_cue))
            cue_box.setTop(top)
            cue_box.setHeight(min(min_cue, max(4.0, visible_bounds.height() - 6.0)))

        cue = QPainterPath()
        if valid:
            length = min(9, cue_box.width() / 3, cue_box.height() / 3)
            for corner, dx, dy in (
                (cue_box.topLeft(), 1, 1), (cue_box.topRight(), -1, 1),
                (cue_box.bottomLeft(), 1, -1), (cue_box.bottomRight(), -1, -1),
            ):
                cue.moveTo(corner + QPointF(dx * length, 0))
                cue.lineTo(corner)
                cue.lineTo(corner + QPointF(0, dy * length))
        else:
            center = cue_box.center()
            radius = max(4.0, min(cue_box.width(), cue_box.height()) / 4)
            cue.moveTo(center + QPointF(-radius, -radius))
            cue.lineTo(center + QPointF(radius, radius))
            cue.moveTo(center + QPointF(-radius, radius))
            cue.lineTo(center + QPointF(radius, -radius))
        painter.setPen(QPen(halo, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(cue)
        painter.setPen(QPen(QColor("#D9F7E6" if valid else "#FFF0EE"), 2,
                            Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(cue)
        painter.restore()

    def _draw_viewport_border(self, painter):
        edge = theme_tokens.FOCUS_ON_DARK if self.hasFocus() else theme_tokens.BRASS_MID
        painter.setPen(QPen(QColor(edge), 2 if self.hasFocus() else 1))
        painter.drawRect(self.rect().adjusted(1, 1, -2, -2))

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.update()

    def wheelEvent(self, event: QWheelEvent):
        if self._pixmap.isNull():
            event.ignore()
            return
        delta = event.angleDelta().y()
        if delta == 0:
            event.ignore()
            return
        zoom_factor = PREVIEW_ZOOM_FACTOR if delta > 0 else (1.0 / PREVIEW_ZOOM_FACTOR)
        self.setZoomLevel(self._zoom_level * zoom_factor, event.position())
        event.accept()

    def resizeEvent(self, event: QResizeEvent):
        super().resizeEvent(event)
        if self._pixmap.isNull():
            return
        self._clamp_view_center()
        self.update()

    def _token_drop_path(self, event):
        if isinstance(event.source(), DraggableMapImageListWidget):
            return ""
        mime = event.mimeData()
        asset_path = _asset_mime_path(mime)
        if asset_path and isinstance(event.source(), DraggableTokenListWidget):
            return asset_path
        for path in _drop_paths(mime):
            if not path or not os.path.isfile(path):
                continue
            if self._token_asset_lookup is not None:
                known_path = self._token_asset_lookup(path)
                if known_path:
                    return known_path
            stem, extension = os.path.splitext(os.path.basename(path))
            if extension.lower() in TOKEN_EXTENSIONS and _has_token_marker(stem):
                return path
        return ""

    def _preview_map_drop_path(self, event):
        if isinstance(event.source(), DraggableTokenListWidget):
            return ""
        path = _map_drop_path(event.mimeData())
        if not path:
            return ""
        if isinstance(event.source(), DraggableMapImageListWidget):
            return path
        if self._map_asset_lookup is not None:
            return self._map_asset_lookup(path)
        return ""

    def _placement_footprint(self, path):
        if self._token_profile_lookup is not None:
            return get_footprint_dimensions(self._token_profile_lookup(path))
        return DEFAULT_TOKEN_FOOTPRINT_WIDTH, DEFAULT_TOKEN_FOOTPRINT_HEIGHT

    def dragEnterEvent(self, event):
        if event.possibleActions() & Qt.DropAction.CopyAction and (
            self._token_drop_path(event) or self._preview_map_drop_path(event)
        ):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        path = self._token_drop_path(event)
        if path:
            cell = self._get_grid_coords_from_pos(event.position().toPoint())
            if cell is None:
                self._drag_hover_grid_cell = None
                self.update()
                event.ignore()
                return
            footprint = self._placement_footprint(path)
            self._drag_hover_grid_cell = cell
            self._drag_hover_footprint = footprint
            self._drag_hover_valid = self._can_place_footprint(*cell, *footprint)
            self.update()
            event.acceptProposedAction()
        elif self._preview_map_drop_path(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent):
        self._drag_hover_grid_cell = None
        self.update()
        event.accept()

    def dropEvent(self, event):
        self._drag_hover_grid_cell = None
        self.update()
        token = self._token_drop_path(event)
        if token:
            cell = self._get_grid_coords_from_pos(event.position().toPoint())
            if cell is not None and self._can_place_footprint(*cell, *self._placement_footprint(token)):
                self.tokenPlaced.emit(token, *cell)
                event.acceptProposedAction()
            else:
                event.ignore()
            return
        path = self._preview_map_drop_path(event)
        if path:
            self.mapDropped.emit(path)
            event.acceptProposedAction()
        else:
            event.ignore()

    def armTokenPlacement(self, path):
        self._placement_path = path
        self.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.update()

    def _keyboard_grid_cell(self):
        if self._keyboard_cell is None:
            self._keyboard_cell = self._get_grid_coords_from_pos(self.rect().center())
        return self._keyboard_cell

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Escape and self._placement_path:
            self._placement_path = None
            self.update()
            event.accept()
            return
        cell = self._keyboard_grid_cell()
        directions = {
            Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
            Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1),
        }
        if cell is None or key not in (*directions, Qt.Key.Key_Space, Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            super().keyPressEvent(event)
            return
        if key in directions:
            dx, dy = directions[key]
            target = cell[0] + dx, cell[1] + dy
            rect = self._get_rect_for_grid_cell(*target)
            draw_rect, _ = self._get_map_draw_rect_and_scale()
            if rect is not None and draw_rect.intersects(rect):
                self._keyboard_cell = target
                if not self.rect().contains(rect.center()):
                    self._view_center_map = QPointF(
                        (target[0] + 0.5) * self._grid_size + self._grid_offset_x,
                        (target[1] + 0.5) * self._grid_size + self._grid_offset_y,
                    )
                    self._clamp_view_center()
        elif self._fog_add_enabled or self._terrain_add_enabled:
            if self._fog_add_enabled:
                brush = self._paint_fog_rect if key == Qt.Key.Key_Space else self._remove_fog_rect
            else:
                brush = self._paint_difficult_terrain_rect if key == Qt.Key.Key_Space else self._remove_difficult_terrain_rect
            brush(cell, cell)
        elif key == Qt.Key.Key_Space:
            self._place_armed_token(cell)
        else:
            anchor = self._find_token_anchor_at_grid(*cell)
            if anchor is not None:
                self.tokenRemoved.emit(*anchor)
        self.update()
        event.accept()

    def _place_armed_token(self, cell):
        path = self._placement_path
        if path and self._can_place_footprint(*cell, *self._placement_footprint(path)):
            self._placement_path = None
            self.tokenPlaced.emit(path, *cell)

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.MiddleButton and not self._pixmap.isNull():
            self._is_panning = True
            self._pan_last_pos = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._placement_path:
            grid_coords = self._get_grid_coords_from_pos(event.pos())
            if grid_coords is not None:
                self._place_armed_token(grid_coords)
            event.accept()
            return
        if self._fog_add_enabled:
            grid_coords = self._get_grid_coords_from_pos(event.pos())
            if grid_coords:
                if event.button() == Qt.MouseButton.LeftButton:
                    self._fog_drag_start_grid = grid_coords
                    self._fog_drag_current_grid = grid_coords
                    self._fog_drag_mode = "paint"
                    self.update()
                    event.accept()
                    return
                if event.button() == Qt.MouseButton.RightButton:
                    self._fog_drag_start_grid = grid_coords
                    self._fog_drag_current_grid = grid_coords
                    self._fog_drag_mode = "remove"
                    self.update()
                    event.accept()
                    return
        if self._terrain_add_enabled:
            grid_coords = self._get_grid_coords_from_pos(event.pos())
            if grid_coords:
                if event.button() == Qt.MouseButton.LeftButton:
                    self._terrain_drag_start_grid = grid_coords
                    self._terrain_drag_current_grid = grid_coords
                    self._terrain_drag_mode = "paint"
                    self.update()
                    event.accept()
                    return
                if event.button() == Qt.MouseButton.RightButton:
                    self._terrain_drag_start_grid = grid_coords
                    self._terrain_drag_current_grid = grid_coords
                    self._terrain_drag_mode = "remove"
                    self.update()
                    event.accept()
                    return
        if event.button() == Qt.MouseButton.LeftButton:
            grid_coords = self._get_grid_coords_from_pos(event.pos())
            if grid_coords:
                anchor = self._find_token_anchor_at_grid(grid_coords[0], grid_coords[1])
                if anchor is not None:
                    self.tokenRemoved.emit(anchor[0], anchor[1]); event.accept(); return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._fog_add_enabled and self._fog_drag_start_grid is not None and (event.buttons() & (Qt.MouseButton.LeftButton | Qt.MouseButton.RightButton)):
            grid_coords = self._get_grid_coords_from_pos(event.pos())
            if grid_coords and grid_coords != self._fog_drag_current_grid:
                self._fog_drag_current_grid = grid_coords
                self.update()
            event.accept()
            return
        if self._terrain_add_enabled and self._terrain_drag_start_grid is not None and (event.buttons() & (Qt.MouseButton.LeftButton | Qt.MouseButton.RightButton)):
            grid_coords = self._get_grid_coords_from_pos(event.pos())
            if grid_coords and grid_coords != self._terrain_drag_current_grid:
                self._terrain_drag_current_grid = grid_coords
                self.update()
            event.accept()
            return
        if self._is_panning and not self._pixmap.isNull():
            draw_rect, scale = self._get_map_draw_rect_and_scale()
            if draw_rect and scale > 1e-6:
                delta_widget = event.position() - self._pan_last_pos
                self._view_center_map -= QPointF(delta_widget.x() / scale, delta_widget.y() / scale)
                self._clamp_view_center()
                self._pan_last_pos = event.position()
                self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton) and self._fog_add_enabled and self._fog_drag_start_grid is not None:
            end_grid = self._get_grid_coords_from_pos(event.pos()) or self._fog_drag_current_grid or self._fog_drag_start_grid
            if self._fog_drag_mode == "remove":
                self._remove_fog_rect(self._fog_drag_start_grid, end_grid)
            else:
                self._paint_fog_rect(self._fog_drag_start_grid, end_grid)
            self._fog_drag_start_grid = None
            self._fog_drag_current_grid = None
            self._fog_drag_mode = None
            self.update()
            event.accept()
            return
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton) and self._terrain_add_enabled and self._terrain_drag_start_grid is not None:
            end_grid = self._get_grid_coords_from_pos(event.pos()) or self._terrain_drag_current_grid or self._terrain_drag_start_grid
            if self._terrain_drag_mode == "remove":
                self._remove_difficult_terrain_rect(self._terrain_drag_start_grid, end_grid)
            else:
                self._paint_difficult_terrain_rect(self._terrain_drag_start_grid, end_grid)
            self._terrain_drag_start_grid = None
            self._terrain_drag_current_grid = None
            self._terrain_drag_mode = None
            self.update()
            event.accept()
            return
        if self._is_panning and event.button() == Qt.MouseButton.MiddleButton:
            self._is_panning = False
            self.unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class EncounterSetupDialog(QDialog):
    tokenProfileModified = pyqtSignal()

    @staticmethod
    def _stage_brush_settings(source):
        # Default brush values are implicit in older stage records.
        settings = {}
        mode = source.get("fog_mode")
        if isinstance(mode, str) and mode in FOG_MODE_LABELS and mode != DEFAULT_FOG_MODE:
            settings["fog_mode"] = mode
        color = QColor(str(source.get("fog_color", DEFAULT_FOG_COLOR)))
        if color.isValid() and color.name() != DEFAULT_FOG_COLOR:
            settings["fog_color"] = color.name()
        return settings

    def _default_tier_from_settings(self, settings: Dict) -> Dict:
        return {
            "id": DEFAULT_TIER_ID,
            "name": "Stage 1",
            "map_path": str(settings.get("map_path", DEFAULT_MAP_PATH) or ""),
            "show_grid": bool(settings.get("show_grid", True)),
            "grid_size": int(settings.get("grid_size", 50)),
            "grid_offset_x": int(settings.get("grid_offset_x", 0)),
            "grid_offset_y": int(settings.get("grid_offset_y", 0)),
            **self._stage_brush_settings(settings),
            "tokens": self._normalize_setup_tokens(settings.get("tokens", [])),
            "fog_squares": self._normalize_setup_fog(settings.get("fog_squares", [])),
            "difficult_terrain_squares": self._normalize_setup_difficult_terrain(
                settings.get("difficult_terrain_squares", [])
            ),
        }

    def _normalize_setup_fog(self, raw_fog) -> List[Dict[str, Union[str, int]]]:
        if BattleMapWidget is not None:
            return BattleMapWidget.serialize_fog_squares(BattleMapWidget.normalize_fog_squares(raw_fog))
        if isinstance(raw_fog, list):
            return [dict(entry) for entry in raw_fog if isinstance(entry, dict)]
        return []

    def _normalize_setup_difficult_terrain(self, raw_terrain) -> List[Dict[str, Union[str, int]]]:
        if BattleMapWidget is not None:
            return BattleMapWidget.serialize_difficult_terrain_squares(
                BattleMapWidget.normalize_difficult_terrain_squares(raw_terrain)
            )
        if isinstance(raw_terrain, list):
            return [dict(entry) for entry in raw_terrain if isinstance(entry, dict)]
        return []

    def _normalize_setup_tokens(self, raw_tokens) -> List[Dict[str, Union[str, int]]]:
        normalized: List[Dict[str, Union[str, int]]] = []
        if not isinstance(raw_tokens, list):
            return normalized
        for token_data in raw_tokens:
            if not isinstance(token_data, dict):
                continue
            if not isinstance(token_data.get('path'), str):
                continue
            try:
                grid_x = int(token_data.get('grid_x'))
                grid_y = int(token_data.get('grid_y'))
            except (TypeError, ValueError):
                continue
            token_copy = token_data.copy()
            token_copy['grid_x'] = grid_x
            token_copy['grid_y'] = grid_y
            token_copy['footprint_w'], token_copy['footprint_h'] = get_footprint_dimensions(token_copy)
            token_copy['visual_fit_mode'] = normalize_visual_fit_mode(
                token_copy.get('visual_fit_mode', DEFAULT_TOKEN_VISUAL_FIT_MODE)
            )
            token_copy['combat_participation'] = self._normalize_combat_participation(
                token_copy.get('combat_participation', COMBAT_PARTICIPATION_ACTIVE)
            )
            normalized.append(token_copy)
        return normalized

    def _normalize_combat_participation(self, raw_value) -> str:
        value = str(raw_value or COMBAT_PARTICIPATION_ACTIVE).strip().lower()
        return COMBAT_PARTICIPATION_RESERVE if value == COMBAT_PARTICIPATION_RESERVE else COMBAT_PARTICIPATION_ACTIVE

    def _normalize_map_tiers_from_settings(self, settings: Dict) -> List[Dict]:
        raw_tiers = settings.get("map_tiers", [])
        tiers: List[Dict] = []
        used_ids = set()
        if isinstance(raw_tiers, list):
            for index, raw_tier in enumerate(raw_tiers):
                if not isinstance(raw_tier, dict):
                    continue
                tier_id = str(raw_tier.get("id") or f"tier_{index + 1}")
                if tier_id in used_ids:
                    tier_id = uuid4().hex
                used_ids.add(tier_id)
                tier_name = str(raw_tier.get("name") or f"Stage {index + 1}")
                has_custom_name = (
                    bool(raw_tier["custom_name"])
                    if "custom_name" in raw_tier
                    else tier_name != f"Stage {index + 1}"
                )
                tiers.append({
                    "id": tier_id,
                    "name": tier_name,
                    "custom_name": has_custom_name,
                    "map_path": str(raw_tier.get("map_path") or ""),
                    "show_grid": bool(raw_tier.get("show_grid", True)),
                    "grid_size": int(raw_tier.get("grid_size", 50)),
                    "grid_offset_x": int(raw_tier.get("grid_offset_x", 0)),
                    "grid_offset_y": int(raw_tier.get("grid_offset_y", 0)),
                    **self._stage_brush_settings(raw_tier),
                    "tokens": self._normalize_setup_tokens(raw_tier.get("tokens", [])),
                    "fog_squares": self._normalize_setup_fog(raw_tier.get("fog_squares", [])),
                    "difficult_terrain_squares": self._normalize_setup_difficult_terrain(
                        raw_tier.get("difficult_terrain_squares", [])
                    ),
                })
        if not tiers:
            tiers = [self._default_tier_from_settings(settings)]
        return tiers[:MAX_MAP_TIERS]

    def __init__(self,
                 available_token_paths: List[str],
                 asset_bin_ref: Optional[AssetBinWidget] = None,
                 token_profiles_ref: Optional[Dict] = None,
                 initial_settings: Optional[Dict] = None,
                 parent: Optional[QWidget] = None):
        super().__init__(parent)
        settings = initial_settings or {}
        name = settings.get("name")
        self.setWindowTitle(f"Encounter Setup — {name}" if name else "Encounter Setup")
        self.setMinimumSize(880, 600)

        self.asset_bin = asset_bin_ref
        self.token_profiles = token_profiles_ref if token_profiles_ref is not None else {}
        self._available_token_paths = list(available_token_paths)
        self._map_tiers = self._normalize_map_tiers_from_settings(settings)
        self._custom_stage_name_ids: set[str] = {
            tier["id"]
            for tier in self._map_tiers
            if tier.get("custom_name")
        }
        self._active_tier_id = str(settings.get("active_tier_id") or self._map_tiers[0]["id"])
        self._stage_manager = None
        self._tier_row_widgets = {}
        self._battle_music_path = settings.get("battle_music_path")
        try:
            self._battle_music_volume = max(0.0, min(1.0, float(settings.get("battle_music_volume", 1.0))))
        except (TypeError, ValueError):
            self._battle_music_volume = 1.0
        self._battle_music_loop = bool(settings.get("battle_music_loop", True))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        body = QHBoxLayout()
        body.addWidget(self._build_preview_column(), 1)
        body.addWidget(self._build_inspector())
        layout.addLayout(body, 1)

        banner = LeatherFrame(green=True)
        banner.setContentsMargins(14, 6, 14, 6)
        actions = QHBoxLayout(banner)
        actions.setContentsMargins(0, 0, 0, 0)
        title = CampaignTitle(show_dice=False)
        title.setText("Encounter Setup")
        actions.addWidget(title, 3)
        context = _ElidedLabel(str(name or ""))
        context.setFont(theme_tokens.ui_font(11))
        context.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        context.setToolTip(str(name or ""))
        actions.addWidget(context, 1)
        self._cancel_button = _button("Cancel", self.reject, compact=False)
        self._save_button = _button("Save Encounter", self.accept, variant="primary", compact=False)
        self._save_button.setDefault(True)
        self._cancel_button.setMinimumSize(110, 40)
        self._save_button.setMinimumSize(max(190, self._save_button.minimumWidth()), 42)
        actions.addWidget(self._cancel_button)
        actions.addWidget(self._save_button)
        layout.insertWidget(0, banner)

        self.populate_token_list(self._available_token_paths)
        self.populate_map_asset_list()
        self._rebuild_stage_tabs()
        self._load_active_tier_to_preview()
        self._update_battle_music_label_ui()
        apply_v13_theme(self)

        # Follow the visual order, returning from the map to the asset trays.
        QWidget.setTabOrder(self._preview_label, self._browse_token_button)
        QWidget.setTabOrder(self._map_asset_list, self._browse_map_button)
        self.resize(1200, 850)
        install_dialog_geometry_persistence(self, "encounter_setup")
        self._stage_tabs.setFocus()

    def _build_preview_column(self):
        frame = QWidget()
        stage = ForestBaizeTray(lined=True)
        stage.setContentsMargins(10, 8, 10, 10)
        stage_layout = QVBoxLayout(stage)
        stage_layout.setContentsMargins(0, 0, 0, 0)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(0, 0, 0, 0)
        tabs = QHBoxLayout()
        self._stage_tabs = _StageTabBar()
        self._stage_tabs.setFont(theme_tokens.ui_font(11))
        self._stage_tabs.currentChanged.connect(self._stage_tab_changed)
        self._stage_tabs.mapDropped.connect(self._set_tier_map_path)
        self._stage_overflow_button = _button("", self._open_stage_manager, icon_name="layers-stage")
        self._stage_overflow_button.setToolTip("Manage encounter stages")
        tabs.addWidget(self._stage_overflow_button)
        tabs.addWidget(self._stage_tabs, 1)
        self._toolbar = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._toolbar.addLayout(tabs, 1)
        stage_layout.addLayout(self._toolbar)

        self._preview_label = MapPreviewLabel()
        self._preview_label.setTokenProfileLookup(self._get_profile_token_display)
        self._preview_label.setTokenAssetLookup(self._find_token_asset_path)
        self._preview_label.setMapAssetLookup(self._find_map_asset_path)
        self._preview_label.tokenPlaced.connect(self._handle_token_placed_on_preview)
        self._preview_label.tokenRemoved.connect(self._handle_token_removed_from_preview)
        self._preview_label.mapDropped.connect(self._set_map_path_on_ui)
        self._preview_label.zoomChanged.connect(self._update_preview_zoom_label)
        zoom = QHBoxLayout()
        zoom.setSpacing(4)
        zoom.addStretch(1)
        self._preview_zoom_out_button = _button("−", self._preview_label.zoomOut)
        self._preview_zoom_out_button.setAccessibleName("Zoom out")
        self._preview_zoom_label = QLabel("100%")
        self._preview_zoom_label.setFont(theme_tokens.ui_font(11, tabular=True))
        self._preview_zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview_zoom_label.setFixedWidth(self._preview_zoom_label.fontMetrics().horizontalAdvance("800%") + 8)
        self._preview_zoom_in_button = _button("+", self._preview_label.zoomIn)
        self._preview_zoom_in_button.setAccessibleName("Zoom in")
        self._preview_zoom_fit_button = _button("Fit", self._preview_label.resetZoom)
        for widget in (self._preview_zoom_out_button, self._preview_zoom_label,
                       self._preview_zoom_in_button, self._preview_zoom_fit_button):
            zoom.addWidget(widget)
        zoom.addWidget(_HelpButton("Map navigation", "Scroll to zoom. Middle-drag to pan when zoomed in. "
                                    "Click a placed token to remove it.", dark=True))
        self._toolbar.addLayout(zoom)
        bezel = WalnutFrame(oiled=True)
        inset = QVBoxLayout(bezel)
        inset.setContentsMargins(0, 0, 0, 0)
        inset.addWidget(self._preview_label)
        stage_layout.addWidget(bezel, 1)
        layout.addWidget(stage, 1)

        trays = QHBoxLayout()
        token_frame, token_layout = self._asset_tray("Available Tokens")
        self._browse_token_button = _button("Browse Token…", self._browse_token_assets)
        self._browse_token_button.setToolTip("Add token image files to the project asset bin.")
        self._token_asset_list = DraggableTokenListWidget()
        self._token_asset_list.setFont(theme_tokens.ui_font(11))
        self._token_asset_list.setAccessibleName("Available Tokens")
        self._token_asset_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._token_asset_list.customContextMenuRequested.connect(self._show_token_list_context_menu)
        self._token_asset_list.itemActivated.connect(self._activate_token_item)
        self._token_asset_list.itemDoubleClicked.connect(self._activate_token_item)
        token_layout.addWidget(self._token_asset_list)
        token_layout.addWidget(self._browse_token_button, alignment=Qt.AlignmentFlag.AlignHCenter)
        trays.addWidget(token_frame, 1)

        map_frame, map_layout = self._asset_tray("Battle Map Assets")

        self._map_asset_list = DraggableMapImageListWidget()
        self._map_asset_list.setAccessibleName("Battle Map Assets")
        self._map_asset_list.itemClicked.connect(self._set_map_from_asset_item)
        self._map_asset_list.itemDoubleClicked.connect(self._set_map_from_asset_item)
        self._map_asset_list.itemActivated.connect(self._set_map_from_asset_item)
        map_layout.addWidget(self._map_asset_list)
        trays.addWidget(map_frame, 1)
        layout.addLayout(trays)
        QWidget.setTabOrder(self._preview_zoom_fit_button, self._preview_label)
        return frame

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "_toolbar"):
            narrow = self.width() < 990
            self._toolbar.setDirection(QBoxLayout.Direction.TopToBottom if narrow
                                       else QBoxLayout.Direction.LeftToRight)

    def _asset_tray(self, title):
        frame = ForestBaizeTray(lined=True)
        frame.setContentsMargins(14, 12, 14, 12)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        heading = QLabel(title)
        heading.setFont(theme_tokens.display_font(14))
        heading.setStyleSheet(f"color: {theme_tokens.INK_ON_DARK}; background: transparent;")
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(heading)
        if title == "Available Tokens":
            row.addWidget(_HelpButton(title, "Drag a token onto the map or double-click to arm placement. "
                                      "Right-click a token here to edit its shared profile.", dark=True))
        row.addStretch()
        layout.addLayout(row)
        return frame, layout

    def _build_inspector(self):
        frame = LedgerSheet()
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(21, 16, 15, 16)
        content = QWidget()
        cards = QVBoxLayout(content)
        cards.setContentsMargins(0, 0, 6, 0)
        cards.setSpacing(10)
        for index, build in enumerate((self._build_map_card, self._build_grid_card,
                                       self._build_fog_card, self._build_music_card)):
            if index:
                cards.addWidget(BrassDivider())
            section = build()
            section.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            cards.addWidget(section)
        self._inspector_scroll = _vertical_scroll(content)
        self._inspector_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        layout.addWidget(self._inspector_scroll)
        frame.setFixedWidth(438)
        return frame

    def _build_map_card(self):
        card = _SettingsSection("Map & Stages")
        self._map_path_label = _ElidedLabel("No map selected")
        self._map_path_label.setStyleSheet(f"color: {theme_tokens.INK_ON_PARCHMENT}; background: transparent;")
        self._browse_map_button = _button("Browse Map…", self._browse_map)
        self._map_drop_field = MapImageDropField(self._map_path_label)
        self._map_drop_field.mapDropped.connect(self._set_map_path_on_ui)
        map_row = QHBoxLayout()
        map_row.addWidget(self._map_drop_field, 1)
        map_row.addWidget(self._browse_map_button)
        card.content_layout.addLayout(map_row)

        switcher = QHBoxLayout()
        self._stage_switcher = _StageSwitcher()
        self._stage_switcher.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._stage_switcher.setMinimumContentsLength(9)
        self._stage_switcher.setMinimumWidth(125)
        self._stage_switcher.currentIndexChanged.connect(self._stage_combo_changed)
        self._manage_stages_button = _button("Manage Stages…", self._open_stage_manager)
        self._browse_map_button.setFixedWidth(self._manage_stages_button.sizeHint().width())
        switcher.addWidget(self._stage_switcher, 1)
        switcher.addWidget(self._manage_stages_button)
        card.content_layout.addLayout(switcher)
        return card

    def _build_grid_card(self):
        card = _SettingsSection("Grid Settings")
        self._show_grid_checkbox = _EncounterCheckBox("Show Grid", surface="light")
        self._show_grid_checkbox.toggled.connect(self._update_grid_settings_from_ui)
        form = QGridLayout()
        form.addWidget(self._show_grid_checkbox, 0, 0, 1, 2)
        form.setHorizontalSpacing(8)
        for attr, title, limits in (
            ("_grid_size_spinbox", "Size", (10, 500)),
            ("_grid_offset_x_spinbox", "Offset X", (-MAX_GRID_OFFSET, MAX_GRID_OFFSET)),
            ("_grid_offset_y_spinbox", "Offset Y", (-MAX_GRID_OFFSET, MAX_GRID_OFFSET)),
        ):
            spin = QSpinBox()
            spin.setRange(*limits)
            spin.setSuffix(" px")
            spin.setAccessibleName(title)
            spin.valueChanged.connect(self._update_grid_settings_from_ui)
            setattr(self, attr, spin)
            row, col = {"Size": (0, 2), "Offset X": (1, 0), "Offset Y": (1, 2)}[title]
            label = QLabel(title)
            label.setBuddy(spin)
            form.addWidget(label, row, col)
            form.addWidget(spin, row, col + 1)
        card.content_layout.addLayout(form)
        return card

    def _build_fog_card(self):
        card = _SettingsSection("Fog & Terrain", "Left-drag to paint, right-drag to erase. Only one brush "
                                "is active at a time. Hide Token conceals tokens. All conceals the map too.")
        brushes = QHBoxLayout()
        self._add_fog_checkbox = _EncounterCheckBox("Add Fog", surface="light")
        self._add_difficult_terrain_checkbox = _EncounterCheckBox("Difficult Terrain", surface="light")
        self._add_fog_checkbox.toggled.connect(self._update_fog_tool_from_ui)
        self._add_difficult_terrain_checkbox.toggled.connect(self._update_difficult_terrain_tool_from_ui)
        brushes.addWidget(self._add_fog_checkbox)
        brushes.addWidget(self._add_difficult_terrain_checkbox)
        card.content_layout.addLayout(brushes)

        form = QFormLayout()
        form.setVerticalSpacing(4)
        self._fog_mode_combo = QComboBox()
        self._fog_mode_combo.setAccessibleName("Fog Mode")
        for mode in (FOG_MODE_HIDE_TOKEN, FOG_MODE_ALL):
            self._fog_mode_combo.addItem(FOG_MODE_LABELS[mode], mode)
        self._fog_mode_combo.currentIndexChanged.connect(self._update_fog_tool_from_ui)
        form.addRow("Fog Mode", self._fog_mode_combo)
        self._fog_color_swatch = QLabel()
        self._fog_color_swatch.setFixedSize(22, 22)
        self._fog_color_button = _button("#000000", self._choose_fog_color)
        self._fog_color_button.setToolTip("Choose Fog Color")
        colors = QHBoxLayout()
        colors.setSpacing(8)
        colors.addWidget(self._fog_color_swatch)
        colors.addWidget(self._fog_color_button)
        colors.addStretch()
        form.addRow("Fog Color", colors)
        card.content_layout.addLayout(form)
        return card

    def _build_music_card(self):
        card = _SettingsSection("Battle Music")
        track = QHBoxLayout()
        self._battle_music_label = _ElidedLabel("No track selected")
        self._battle_music_label.setStyleSheet(
            f"background: {theme_tokens.PARCHMENT_INPUT}; padding: 3px 6px;"
            f" border: 1px solid {theme_tokens.PARCHMENT_CONTROL_EDGE}; border-radius: 3px;"
        )
        self._select_music_button = _button("Select…", self._select_battle_music)
        self._remove_music_button = _button("Remove", self._remove_battle_music)
        track.addWidget(self._battle_music_label, 1)
        track.addWidget(self._select_music_button)
        track.addWidget(self._remove_music_button)
        card.content_layout.addLayout(track)

        volume = QGridLayout()
        self._battle_music_volume_slider = VolumeDial()
        self._battle_music_volume_slider.setValue(round(self._battle_music_volume * 100))
        self._volume_label = QLabel()
        self._volume_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._volume_label.setFixedWidth(58)
        self._volume_label.setText(f"{self._battle_music_volume_slider.value()}%")
        self._battle_music_volume_slider.valueChanged.connect(self._update_battle_music_volume_from_ui)
        caption = QHBoxLayout()
        caption.addWidget(QLabel("Volume"))
        caption.addWidget(_HelpButton("Volume", VolumeDial.HELP))
        caption.addStretch()
        volume.addLayout(caption, 0, 0)
        volume.addWidget(self._volume_label, 0, 1)
        volume.addWidget(self._battle_music_volume_slider, 0, 2, 2, 1)
        self._battle_music_loop_checkbox = _EncounterCheckBox("Replay when finished", surface="light")
        self._battle_music_loop_checkbox.setChecked(self._battle_music_loop)
        self._battle_music_loop_checkbox.toggled.connect(self._update_battle_music_loop_from_ui)
        volume.addWidget(self._battle_music_loop_checkbox, 1, 0, 1, 2)
        card.content_layout.addLayout(volume)
        return card

    @pyqtSlot(float)
    def _update_preview_zoom_label(self, zoom_level: float):
        self._preview_zoom_label.setText(f"{int(round(zoom_level * 100.0))}%")

    def _get_active_tier_data(self) -> Dict:
        for tier in self._map_tiers:
            if tier.get("id") == self._active_tier_id:
                return tier
        if not self._map_tiers:
            self._map_tiers = [self._default_tier_from_settings({})]
        self._active_tier_id = self._map_tiers[0]["id"]
        return self._map_tiers[0]

    def _save_current_preview_to_active_tier(self):
        tier = self._get_active_tier_data()
        self._update_grid_settings_from_ui()
        self._fog_squares = self._preview_label.getFogSquares()
        self._difficult_terrain_squares = self._preview_label.getDifficultTerrainSquares()
        tier.pop("fog_mode", None)
        tier.pop("fog_color", None)
        tier.update({
            **self._stage_brush_settings({"fog_mode": self._fog_mode, "fog_color": self._fog_color}),
            "map_path": self._map_path,
            "show_grid": self._show_grid,
            "grid_size": self._grid_size,
            "grid_offset_x": self._grid_offset_x,
            "grid_offset_y": self._grid_offset_y,
            "tokens": [dict(token) for token in self._placed_tokens],
            "fog_squares": list(self._fog_squares),
            "difficult_terrain_squares": list(self._difficult_terrain_squares),
        })

    def _load_active_tier_to_preview(self):
        tier = self._get_active_tier_data()
        self._map_path = str(tier.get("map_path", ""))
        self._show_grid = bool(tier.get("show_grid", True))
        self._grid_size = int(tier.get("grid_size", 50))
        self._grid_offset_x = int(tier.get("grid_offset_x", 0))
        self._grid_offset_y = int(tier.get("grid_offset_y", 0))
        self._fog_squares = list(tier.get("fog_squares", []))
        self._difficult_terrain_squares = list(tier.get("difficult_terrain_squares", []))
        self._placed_tokens = [dict(token) for token in tier.get("tokens", [])]

        for control, setter, value in (
            (self._show_grid_checkbox, self._show_grid_checkbox.setChecked, self._show_grid),
            (self._grid_size_spinbox, self._grid_size_spinbox.setValue, self._grid_size),
            (self._grid_offset_x_spinbox, self._grid_offset_x_spinbox.setValue, self._grid_offset_x),
            (self._grid_offset_y_spinbox, self._grid_offset_y_spinbox.setValue, self._grid_offset_y),
            (self._fog_mode_combo, self._fog_mode_combo.setCurrentIndex,
             self._fog_mode_combo.findData(tier.get("fog_mode", DEFAULT_FOG_MODE))),
        ):
            with QSignalBlocker(control):
                setter(value)
        self._fog_color = tier.get("fog_color", DEFAULT_FOG_COLOR)
        self._refresh_fog_color_button()
        self._update_fog_tool_from_ui()
        self._set_map_path_on_ui(self._map_path, save_to_tier=False)
        self._update_grid_settings_from_ui()
        self._preview_label.updateFogSquares(self._fog_squares)
        self._preview_label.updateDifficultTerrainSquares(self._difficult_terrain_squares)
        self._refresh_placed_token_size_cache()
        self._preview_label.updatePlacedTokens(self._placed_tokens)
        self._refresh_stage_selection()

    def _stage_label(self, index, tier):
        stage = f"Stage {index + 1}"
        name = tier["name"]
        if tier["id"] in self._custom_stage_name_ids:
            return name if name == stage else f"{stage} · {name}"
        if name == stage:
            name = os.path.splitext(os.path.basename(tier["map_path"]))[0]
        return f"{stage} · {name}" if name else stage

    def _rebuild_stage_tabs(self):
        with QSignalBlocker(self._stage_tabs), QSignalBlocker(self._stage_switcher):
            while self._stage_tabs.count():
                self._stage_tabs.removeTab(0)
            self._stage_switcher.clear()
            for index, tier in enumerate(self._map_tiers):
                label = self._stage_label(index, tier)
                filename = os.path.basename(tier["map_path"])
                tooltip = f"{label}\n{filename}" if filename else label
                self._stage_tabs.addTab(label)
                self._stage_tabs.setTabData(index, tier["id"])
                self._stage_tabs.setTabToolTip(index, tooltip)
                self._stage_switcher.addItem(label, tier["id"])
                self._stage_switcher.setItemData(index, tooltip, Qt.ItemDataRole.ToolTipRole)
        self._stage_overflow_button.setText(f"Stages ({len(self._map_tiers)})")
        self._stage_overflow_button.setMinimumWidth(self._stage_overflow_button.sizeHint().width())
        self._refresh_stage_selection()

    def _refresh_stage_selection(self):
        active_index = self._map_tiers.index(self._get_active_tier_data())
        count = len(self._map_tiers)
        active_label = self._stage_label(active_index, self._map_tiers[active_index])
        stages_label = "Stage" if count == 1 else "Stages"
        self._stage_switcher.setAccessibleName(f"{count} {stages_label} · Active: {active_label}")
        self._stage_switcher.setToolTip(self._stage_tabs.tabToolTip(active_index))
        with QSignalBlocker(self._stage_tabs), QSignalBlocker(self._stage_switcher):
            self._stage_tabs.setCurrentIndex(active_index)
            self._stage_switcher.setCurrentIndex(active_index)
        self._stage_switcher.update()
        for tier_id, field in self._tier_row_widgets.items():
            field.setSelected(tier_id == self._active_tier_id)
        if self._stage_manager is not None:
            self._stage_add_button.setEnabled(count < MAX_MAP_TIERS)
            self._stage_remove_button.setEnabled(count > 1)
            self._stage_up_button.setEnabled(active_index > 0)
            self._stage_down_button.setEnabled(active_index < count - 1)
            self._manager_selection.setText(f"Active: Stage {active_index + 1}")

    def _stage_tab_changed(self, index):
        if index >= 0:
            self._select_tier(self._stage_tabs.tabData(index))

    def _stage_combo_changed(self, index):
        if index >= 0:
            self._select_tier(self._stage_switcher.itemData(index))

    def _build_stage_manager(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Manage Stages")
        dialog.resize(680, 620)
        dialog.setMinimumSize(570, 350)
        leather = LeatherFrame()
        outer = QVBoxLayout(dialog)
        outer.addWidget(leather)
        layout = QVBoxLayout(leather)
        layout.setContentsMargins(0, 0, 0, 0)
        card = ParchmentCard(title="Encounter Stages")
        self._manager_selection = QLabel()
        card.content_layout.addWidget(self._manager_selection)
        rows = QWidget()
        self._tier_rows_layout = QVBoxLayout(rows)
        self._tier_rows_layout.setContentsMargins(0, 0, 2, 0)
        self._tier_rows_layout.setSpacing(4)
        self._manager_scroll = _vertical_scroll(rows)
        card.content_layout.addWidget(self._manager_scroll, 1)
        layout.addWidget(card, 1)

        toolbar = QHBoxLayout()
        self._stage_add_button = _button("Add", self._add_stage, icon_name="plus")
        self._stage_remove_button = _button("Remove", self._remove_stage, variant="destructive")
        self._stage_up_button = _button("Move Up", partial(self._move_stage, -1), icon_name="move-up")
        self._stage_down_button = _button("Move Down", partial(self._move_stage, 1), icon_name="move-down")
        done = _button("Done", dialog.accept, variant="primary")
        for button in (self._stage_add_button, self._stage_remove_button,
                       self._stage_up_button, self._stage_down_button, done):
            button.setAutoDefault(False)
            button.setDefault(False)
            if button is done:
                toolbar.addStretch()
            toolbar.addWidget(button)
        layout.addLayout(toolbar)
        apply_v13_theme(dialog)
        return dialog

    def _open_stage_manager(self):
        if self._stage_manager is None:
            self._stage_manager = self._build_stage_manager()
        self._rebuild_tier_rows()
        self._tier_rows_layout.activate()
        self._manager_scroll.ensureWidgetVisible(self._tier_row_widgets[self._active_tier_id])
        self._tier_row_widgets[self._active_tier_id].setFocus()
        self._stage_manager.exec()

    def _rebuild_tier_rows(self):
        if self._stage_manager is None:
            return
        self._tier_row_widgets.clear()
        while self._tier_rows_layout.count():
            widget = self._tier_rows_layout.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        for index, tier in enumerate(self._map_tiers):
            tier_id = tier["id"]
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            number = QLabel(f"{index + 1:02d}")
            number.setFont(theme_tokens.ui_font(tabular=True))
            number.setFixedWidth(number.fontMetrics().horizontalAdvance("00"))
            name = QLineEdit(tier["name"])
            name.setAccessibleName(f"Stage {index + 1} name")
            name.editingFinished.connect(partial(self._update_tier_name, tier, name))
            drop = TierMapDropField(tier_id)
            drop.setMapPath(tier["map_path"])
            drop.selected.connect(partial(self._select_tier, tier_id))
            drop.mapDropped.connect(partial(self._set_tier_map_path, tier_id))
            browse = _button("Browse Map…", partial(self._browse_tier_map, tier_id))
            browse.setAccessibleName(f"Browse map for Stage {index + 1}")
            browse.setAutoDefault(False)
            browse.setDefault(False)
            layout.addWidget(number)
            layout.addWidget(name, 2)
            layout.addWidget(drop, 3)
            layout.addWidget(browse)
            self._tier_rows_layout.addWidget(row)
            self._tier_row_widgets[tier_id] = drop
        self._tier_rows_layout.addStretch()
        self._refresh_stage_selection()

    def _update_tier_name(self, tier, field):
        if tier in self._map_tiers:
            entered = field.text().strip()
            default_name = f"Stage {self._map_tiers.index(tier) + 1}"
            if entered:
                if entered != tier["name"]:
                    self._custom_stage_name_ids.add(tier["id"])
                tier["name"] = entered
            else:
                self._custom_stage_name_ids.discard(tier["id"])
                tier["name"] = default_name
            field.setText(tier["name"])
            self._rebuild_stage_tabs()

    def _add_stage(self):
        if len(self._map_tiers) >= MAX_MAP_TIERS:
            return
        self._save_current_preview_to_active_tier()
        tier = self._default_tier_from_settings({
            "map_path": "", "show_grid": self._show_grid,
            "grid_size": self._grid_size, "grid_offset_x": self._grid_offset_x,
            "grid_offset_y": self._grid_offset_y,
        })
        tier.update(id=uuid4().hex, name=f"Stage {len(self._map_tiers) + 1}")
        self._map_tiers.append(tier)
        self._active_tier_id = tier["id"]
        self._stage_order_changed()
        self._load_active_tier_to_preview()

    def _remove_stage(self):
        if len(self._map_tiers) <= 1:
            return
        default_ids = self._default_stage_name_ids()
        index = self._map_tiers.index(self._get_active_tier_data())
        self._map_tiers.pop(index)
        self._active_tier_id = self._map_tiers[min(index, len(self._map_tiers) - 1)]["id"]
        self._stage_order_changed(default_ids)
        self._load_active_tier_to_preview()

    def _move_stage(self, delta):
        index = self._map_tiers.index(self._get_active_tier_data())
        new_index = index + delta
        if 0 <= new_index < len(self._map_tiers):
            default_ids = self._default_stage_name_ids()
            self._map_tiers.insert(new_index, self._map_tiers.pop(index))
            self._stage_order_changed(default_ids)

    def _default_stage_name_ids(self):
        return {
            tier["id"] for tier in self._map_tiers
            if tier["id"] not in self._custom_stage_name_ids
        }

    def _stage_order_changed(self, default_ids=()):
        for index, tier in enumerate(self._map_tiers, start=1):
            if tier["id"] in default_ids:
                tier["name"] = f"Stage {index}"
        self._rebuild_stage_tabs()
        self._rebuild_tier_rows()
        if self._stage_manager is not None:
            self._tier_rows_layout.activate()
            self._manager_scroll.ensureWidgetVisible(self._tier_row_widgets[self._active_tier_id])

    def _select_tier(self, tier_id):
        if tier_id != self._active_tier_id and any(tier["id"] == tier_id for tier in self._map_tiers):
            self._save_current_preview_to_active_tier()
            self._active_tier_id = tier_id
            self._load_active_tier_to_preview()

    def _set_tier_map_path(self, tier_id, path):
        if path:
            self._select_tier(tier_id)
            self._set_map_path_on_ui(path)

    def _browse_tier_map(self, tier_id):
        tier = next(tier for tier in self._map_tiers if tier["id"] == tier_id)
        current_dir = os.path.dirname(tier["map_path"])
        path, _ = QFileDialog.getOpenFileName(
            self._stage_manager or self, "Select Stage Map Image", current_dir,
            "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if path:
            self._set_tier_map_path(tier_id, path)

    def _normalize_token_size_squares(self, raw_size: Union[int, str, None]) -> int:
        try:
            return max(1, min(MAX_PROFILE_TOKEN_SIZE_SQUARES, int(raw_size)))
        except (TypeError, ValueError):
            return DEFAULT_PROFILE_TOKEN_SIZE_SQUARES

    def _get_profile_token_display(self, token_path: str) -> Dict[str, Union[int, str]]:
        if not token_path or not isinstance(self.token_profiles, dict):
            return {
                "footprint_w": DEFAULT_TOKEN_FOOTPRINT_WIDTH,
                "footprint_h": DEFAULT_TOKEN_FOOTPRINT_HEIGHT,
                "visual_fit_mode": DEFAULT_TOKEN_VISUAL_FIT_MODE,
            }
        profile = self.token_profiles.get(token_path)
        if not isinstance(profile, dict):
            return {
                "footprint_w": DEFAULT_TOKEN_FOOTPRINT_WIDTH,
                "footprint_h": DEFAULT_TOKEN_FOOTPRINT_HEIGHT,
                "visual_fit_mode": DEFAULT_TOKEN_VISUAL_FIT_MODE,
            }
        footprint_w, footprint_h = get_footprint_dimensions(profile)
        profile['footprint_w'] = footprint_w
        profile['footprint_h'] = footprint_h
        profile['visual_fit_mode'] = normalize_visual_fit_mode(
            profile.get('visual_fit_mode', DEFAULT_TOKEN_VISUAL_FIT_MODE)
        )
        return {
            "footprint_w": footprint_w,
            "footprint_h": footprint_h,
            "visual_fit_mode": profile['visual_fit_mode'],
        }

    def _find_token_asset_path(self, path: str) -> str:
        if path in self._available_token_paths or path in self.token_profiles:
            return path
        resolved = os.path.normcase(os.path.realpath(path))
        return next(
            (candidate for candidate in (*self._available_token_paths, *self.token_profiles)
             if candidate and os.path.normcase(os.path.realpath(candidate)) == resolved),
            "",
        )

    def _find_map_asset_path(self, path: str) -> str:
        candidates = []
        if self.asset_bin and hasattr(self.asset_bin, "get_image_asset_paths"):
            candidates.extend(self.asset_bin.get_image_asset_paths())
        candidates.extend(tier.get("map_path", "") for tier in self._map_tiers)
        if path in candidates:
            return path
        resolved = os.path.normcase(os.path.realpath(path))
        return next(
            (candidate for candidate in candidates
             if candidate and os.path.normcase(os.path.realpath(candidate)) == resolved),
            "",
        )

    def _refresh_placed_token_size_cache(self):
        refreshed: List[Dict[str, Union[str, int]]] = []
        for token in self._placed_tokens:
            if not isinstance(token, dict):
                continue
            token_copy: Dict[str, Union[str, int]] = dict(token)
            token_path = token_copy.get('path')
            if isinstance(token_path, str):
                display_info = self._get_profile_token_display(token_path)
            else:
                display_info = {
                    "footprint_w": DEFAULT_TOKEN_FOOTPRINT_WIDTH,
                    "footprint_h": DEFAULT_TOKEN_FOOTPRINT_HEIGHT,
                    "visual_fit_mode": DEFAULT_TOKEN_VISUAL_FIT_MODE,
                }
            token_copy['footprint_w'], token_copy['footprint_h'] = get_footprint_dimensions(display_info)
            token_copy['visual_fit_mode'] = normalize_visual_fit_mode(display_info.get('visual_fit_mode'))
            refreshed.append(token_copy)
        self._placed_tokens = refreshed

    def populate_token_list(self, token_paths: List[str]):
        self._token_asset_list.clear()
        for path in token_paths:
            if path and os.path.exists(path):
                icon = QIcon(path)
                if not icon.isNull():
                    profile = self.token_profiles.get(path) if isinstance(self.token_profiles, dict) else None
                    token_name = ensure_profile_name(profile, path) if isinstance(profile, dict) else derive_profile_name_from_path(path)
                    item = QListWidgetItem(icon, token_name)
                    item.setData(Qt.ItemDataRole.UserRole, path) 
                    item.setToolTip(path)
                    item.setSizeHint(self._token_asset_list.gridSize() - QSize(6, 5))
                    self._token_asset_list.addItem(item)

    def populate_map_asset_list(self):
        self._map_asset_list.clear()
        if not self.asset_bin or not hasattr(self.asset_bin, 'get_image_asset_paths'):
            return

        for path in self.asset_bin.get_image_asset_paths():
            if not path or not os.path.exists(path):
                continue
            if os.path.splitext(path)[1].lower() not in MAP_IMAGE_EXTENSIONS:
                continue
            icon = QIcon(path)
            if icon.isNull():
                continue
            item = QListWidgetItem(icon, os.path.basename(path))
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setToolTip(path)
            item.setSizeHint(self._map_asset_list.gridSize() - QSize(6, 5))
            self._map_asset_list.addItem(item)

    @pyqtSlot(QListWidgetItem)
    def _set_map_from_asset_item(self, item: QListWidgetItem):
        path = item.data(Qt.ItemDataRole.UserRole)
        if path and isinstance(path, str):
            self._set_map_path_on_ui(path)

    def _activate_token_item(self, item):
        self._preview_label.armTokenPlacement(item.data(Qt.ItemDataRole.UserRole))

    @pyqtSlot()
    def _browse_token_assets(self):
        filters = "Tokens (" + " ".join([f"*{ext}" for ext in TOKEN_EXTENSIONS]) + ");;Images (*.png *.gif *.webp);;All Files (*)"
        file_paths, _ = QFileDialog.getOpenFileNames(self, "Add Token Assets", "", filters)
        if not file_paths:
            return
        added_any = False
        for token_path in file_paths:
            if not token_path or not os.path.exists(token_path):
                continue
            added = False
            if self.asset_bin and hasattr(self.asset_bin, "add_token_asset"):
                added = bool(self.asset_bin.add_token_asset(token_path))
            if added or token_path not in self._available_token_paths:
                if token_path not in self._available_token_paths:
                    self._available_token_paths.append(token_path)
                added_any = True
        if added_any:
            if self.asset_bin and hasattr(self.asset_bin, "get_token_asset_paths"):
                self._available_token_paths = list(self.asset_bin.get_token_asset_paths())
            self.populate_token_list(self._available_token_paths)

    @pyqtSlot(str, int, int)
    def _handle_token_placed_on_preview(self, token_path: str, grid_x: int, grid_y: int):
        display_info = self._get_profile_token_display(token_path)
        footprint_w, footprint_h = get_footprint_dimensions(display_info)
        target_cells = {(grid_x + dx, grid_y + dy) for dx in range(footprint_w) for dy in range(footprint_h)}
        for t in self._placed_tokens:
            try:
                ax = int(t['grid_x']); ay = int(t['grid_y'])
            except (KeyError, TypeError, ValueError):
                continue
            other_w, other_h = get_footprint_dimensions(t)
            other_cells = {(ax + dx, ay + dy) for dx in range(other_w) for dy in range(other_h)}
            if target_cells.intersection(other_cells):
                return
        token_entry: Dict[str, Union[str, int]] = {
            'path': token_path,
            'grid_x': grid_x,
            'grid_y': grid_y,
            'footprint_w': footprint_w,
            'footprint_h': footprint_h,
            'visual_fit_mode': normalize_visual_fit_mode(display_info.get('visual_fit_mode')),
            'combat_participation': COMBAT_PARTICIPATION_ACTIVE,
        }
        self._placed_tokens.append(token_entry)
        self._preview_label.updatePlacedTokens(self._placed_tokens)

    @pyqtSlot(int, int)
    def _handle_token_removed_from_preview(self, grid_x: int, grid_y: int):
        original_count = len(self._placed_tokens)
        self._placed_tokens = [t for t in self._placed_tokens if not (t['grid_x'] == grid_x and t['grid_y'] == grid_y)]
        if len(self._placed_tokens) < original_count: self._preview_label.updatePlacedTokens(self._placed_tokens)

    @pyqtSlot()
    def _browse_map(self):
        current_dir = os.path.dirname(self._map_path) if self._map_path and os.path.exists(os.path.dirname(self._map_path)) else ""
        fileName, _ = QFileDialog.getOpenFileName(self, "Select Map Image", current_dir, "Images (*.png *.jpg *.jpeg *.webp *.bmp)")
        if fileName: self._set_map_path_on_ui(fileName)

    def _set_map_path_on_ui(self, path: str, save_to_tier: bool = True):
        if save_to_tier and path == self._map_path:
            self._highlight_map_asset()
            return
        self._map_path = path
        pixmap = QPixmap(path) if path and os.path.isfile(path) else QPixmap()
        if pixmap.isNull() and path:
            name = f"Unavailable: {os.path.basename(path)}"
        else:
            name = os.path.basename(path) or "No map selected"
        self._map_path_label.setText(name)
        self._map_path_label.setToolTip(path)
        self._preview_label.setPixmap(pixmap)
        self._highlight_map_asset()
        if save_to_tier:
            self._get_active_tier_data()["map_path"] = path
            drop = self._tier_row_widgets.get(self._active_tier_id)
            if drop:
                drop.setMapPath(path)
            self._rebuild_stage_tabs()

    def _highlight_map_asset(self):
        active_path = os.path.normpath(self._map_path)
        for index in range(self._map_asset_list.count()):
            item = self._map_asset_list.item(index)
            if os.path.normpath(item.data(Qt.ItemDataRole.UserRole)) == active_path:
                self._map_asset_list.setCurrentItem(item)
                return
        self._map_asset_list.setCurrentRow(-1)

    @pyqtSlot()
    def _select_battle_music(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Select Battle Music")
        dialog.resize(450, 320)
        layout = QVBoxLayout(dialog)
        card = ParchmentCard(title="Imported Audio")
        tracks = _ActivationList()
        tracks.setAccessibleName("Imported audio tracks")
        tracks.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        paths = self.asset_bin.get_audio_asset_paths() if hasattr(self.asset_bin, "get_audio_asset_paths") else []
        for path in paths:
            if not os.path.isfile(path) or os.path.splitext(path)[1].lower() not in AUDIO_EXTENSIONS:
                continue
            item = QListWidgetItem(os.path.basename(path))
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setToolTip(path)
            tracks.addItem(item)
            if path == self._battle_music_path:
                tracks.setCurrentItem(item)
        if not tracks.count():
            card.content_layout.addWidget(QLabel("No imported audio assets."))
        card.content_layout.addWidget(tracks)
        layout.addWidget(card, 1)
        selected_path = None

        def select():
            nonlocal selected_path
            item = tracks.currentItem()
            if item is not None:
                selected_path = item.data(Qt.ItemDataRole.UserRole)
                dialog.accept()

        def browse():
            nonlocal selected_path
            file_filter = "Audio (" + " ".join(f"*{ext}" for ext in AUDIO_EXTENSIONS) + ")"
            path, _ = QFileDialog.getOpenFileName(
                dialog, "Browse Battle Music", os.path.dirname(self._battle_music_path or ""), file_filter,
            )
            if path:
                selected_path = path
                dialog.accept()

        actions = QHBoxLayout()
        actions.addWidget(_button("Browse…", browse, icon_name="folder-open"))
        actions.addStretch()
        actions.addWidget(_button("Cancel", dialog.reject))
        use = _button("Select Track", select, variant="primary")
        use.setEnabled(tracks.currentItem() is not None)
        tracks.currentItemChanged.connect(lambda item, _previous: use.setEnabled(item is not None))
        tracks.itemActivated.connect(lambda _item: select())
        tracks.itemDoubleClicked.connect(lambda _item: select())
        actions.addWidget(use)
        layout.addLayout(actions)
        apply_v13_theme(dialog)
        if dialog.exec() and selected_path:
            self._battle_music_path = selected_path
            self._update_battle_music_label_ui()
        dialog.deleteLater()

    @pyqtSlot()
    def _remove_battle_music(self):
        self._battle_music_path = None
        self._update_battle_music_label_ui()
        self._select_music_button.setFocus()

    def _update_battle_music_label_ui(self):
        path = self._battle_music_path
        self._battle_music_label.setText(os.path.basename(path) if path else "No track selected")
        self._battle_music_label.setToolTip(path or "")
        for control in (self._remove_music_button, self._battle_music_volume_slider, self._battle_music_loop_checkbox):
            control.setEnabled(bool(path))

    @pyqtSlot(int)
    def _update_battle_music_volume_from_ui(self, percent):
        self._battle_music_volume = percent / 100
        self._volume_label.setText(f"{percent}%")

    @pyqtSlot()
    def _update_battle_music_loop_from_ui(self):
        self._battle_music_loop = self._battle_music_loop_checkbox.isChecked()

    @pyqtSlot()
    def _update_grid_settings_from_ui(self):
        self._show_grid = self._show_grid_checkbox.isChecked(); self._grid_size = self._grid_size_spinbox.value()
        self._grid_offset_x = self._grid_offset_x_spinbox.value(); self._grid_offset_y = self._grid_offset_y_spinbox.value()
        self._preview_label.setGridSettings(self._show_grid, self._grid_size, self._grid_offset_x, self._grid_offset_y)

    def _refresh_fog_color_button(self):
        color = QColor(self._fog_color)
        if not color.isValid():
            color = QColor(DEFAULT_FOG_COLOR)
            self._fog_color = color.name()
        self._fog_color_button.setText(color.name().upper())
        self._fog_color_button.setAccessibleName(f"Choose Fog Color, {color.name().upper()}")
        swatch = QPixmap(self._fog_color_swatch.size() * self.devicePixelRatioF())
        swatch.setDevicePixelRatio(self.devicePixelRatioF())
        swatch.fill(color)
        painter = QPainter(swatch)
        painter.setPen(QColor(theme_tokens.BRASS_BRIGHT))
        painter.drawRect(0, 0, self._fog_color_swatch.width() - 1, self._fog_color_swatch.height() - 1)
        painter.end()
        self._fog_color_swatch.setPixmap(swatch)

    def _update_fog_tool_from_ui(self):
        fog_enabled = self._add_fog_checkbox.isChecked()
        if fog_enabled and self._add_difficult_terrain_checkbox.isChecked():
            with QSignalBlocker(self._add_difficult_terrain_checkbox):
                self._add_difficult_terrain_checkbox.setChecked(False)
            self._preview_label.setDifficultTerrainToolEnabled(False)
        self._fog_mode = self._fog_mode_combo.currentData()
        self._preview_label.setFogToolSettings(fog_enabled, self._fog_mode, self._fog_color)

    def _update_difficult_terrain_tool_from_ui(self):
        enabled = self._add_difficult_terrain_checkbox.isChecked()
        if enabled and self._add_fog_checkbox.isChecked():
            with QSignalBlocker(self._add_fog_checkbox):
                self._add_fog_checkbox.setChecked(False)
            self._preview_label.setFogToolSettings(False, self._fog_mode, self._fog_color)
        self._preview_label.setDifficultTerrainToolEnabled(enabled)

    @pyqtSlot()
    def _choose_fog_color(self):
        initial_color = QColor(self._fog_color)
        if not initial_color.isValid():
            initial_color = QColor(DEFAULT_FOG_COLOR)
        chosen = QColorDialog.getColor(initial_color, self, "Choose Fog Color")
        if not chosen.isValid():
            return
        self._fog_color = chosen.name()
        self._refresh_fog_color_button()
        self._update_fog_tool_from_ui()

    def get_settings(self) -> Dict:
        self._save_current_preview_to_active_tier()
        primary_tier = self._map_tiers[0]
        return {
            "map_path": primary_tier.get("map_path", self._map_path),
            "battle_music_path": self._battle_music_path,
            "battle_music_volume": self._battle_music_volume,
            "battle_music_loop": self._battle_music_loop,
            "show_grid": primary_tier.get("show_grid", self._show_grid),
            "grid_size": primary_tier.get("grid_size", self._grid_size),
            "grid_offset_x": primary_tier.get("grid_offset_x", self._grid_offset_x),
            "grid_offset_y": primary_tier.get("grid_offset_y", self._grid_offset_y),
            "tokens": [dict(token) for token in primary_tier.get("tokens", [])],
            "fog_squares": list(primary_tier.get("fog_squares", [])),
            "difficult_terrain_squares": list(primary_tier.get("difficult_terrain_squares", [])),
            "active_tier_id": self._active_tier_id,
            "map_tiers": [
                {
                    "id": str(tier.get("id") or f"tier_{index + 1}"),
                    "name": str(tier.get("name") or f"Stage {index + 1}"),
                    **({"custom_name": True} if tier["id"] in self._custom_stage_name_ids else {}),
                    "map_path": str(tier.get("map_path", "")),
                    "show_grid": bool(tier.get("show_grid", True)),
                    "grid_size": int(tier.get("grid_size", 50)),
                    "grid_offset_x": int(tier.get("grid_offset_x", 0)),
                    "grid_offset_y": int(tier.get("grid_offset_y", 0)),
                    **self._stage_brush_settings(tier),
                    "tokens": [dict(token) for token in tier.get("tokens", [])],
                    "fog_squares": list(tier.get("fog_squares", [])),
                    "difficult_terrain_squares": list(tier.get("difficult_terrain_squares", [])),
                }
                for index, tier in enumerate(self._map_tiers)
            ],
        }

    @pyqtSlot(QPoint)
    def _show_token_list_context_menu(self, pos: QPoint):
        source = self._token_asset_list
        item = source.itemAt(pos)
        if item is not None:
            menu = StyledMenu(parent=self)
            menu.addAction("Edit Profile…", partial(self._edit_token_profile, item.data(Qt.ItemDataRole.UserRole)))
            menu.exec(source.viewport().mapToGlobal(pos))
            menu.deleteLater()

    def _edit_token_profile(self, token_path: str):
        if TokenProfileEditorDialog is None:
            self._show_profile_error("Token Profile Editor is unavailable.")
            return
        if not token_path:
            return
        try:
            editor = TokenProfileEditorDialog(self.token_profiles, token_path, parent=self)
            try:
                accepted = bool(editor.exec())
                hp_reset = bool(getattr(editor, "persistent_hp_reset_applied", False))
            finally:
                editor.deleteLater()
            if accepted or hp_reset:
                self.tokenProfileModified.emit()
                if accepted:
                    self.populate_token_list(self._available_token_paths)
                    self._refresh_placed_token_size_cache()
                    self._preview_label.updatePlacedTokens(self._placed_tokens)
        except Exception as error:
            traceback.print_exc()
            self._show_profile_error(f"Could not open Token Profile Editor:\n{error}")

    def _show_profile_error(self, message):
        build_themed_message_box(
            self, "Profile Editor", message, icon=QMessageBox.Icon.Critical,
            buttons=QMessageBox.StandardButton.Ok,
        ).exec()
