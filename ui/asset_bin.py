# ui/asset_bin.py
import os
import re
from typing import Union
from PyQt6.QtWidgets import (
    QButtonGroup, QComboBox, QHBoxLayout, QLabel, QLineEdit, QToolButton,
    QFrame, QListWidget, QListWidgetItem, QFileDialog, QTabWidget,
    QApplication, QMessageBox, QStyledItemDelegate, QStyle, QStyleOptionViewItem
)
from PyQt6.QtGui import QActionGroup, QColor, QIcon, QImageReader, QPainter, QPainterPath, QPen, QPixmap, QTextLayout, QTextOption
from PyQt6.QtCore import QRectF, QSize, Qt, QMimeData, QByteArray, QPoint, QPointF, QTimer, pyqtSignal, pyqtSlot

from .theme import EnamelButton, FramedBrassPanel, StyledMenu, build_themed_message_box
from .theme.icons import svg_icon
from .theme.tokens import (
    BRASS_BRIGHT, BRASS_DARK, BRASS_MID, DISABLED_DARK_FG, FOCUS_ON_DARK, INK_ON_DARK, ui_font,
)

# Define supported file types - ensure consistency with dialog filters
IMAGE_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif']
AUDIO_EXTENSIONS = ['.mp3', '.ogg', '.wav', '.flac']
TOKEN_EXTENSIONS = ['.png', '.gif', '.webp'] # Typically image files suitable for tokens

# Define filters exactly as they appear in the dialog for comparison
# These are used for *hinting* the type during import if the user selects a specific filter
FILTER_STR_IMAGE = "Images (" + " ".join([f"*{ext}" for ext in IMAGE_EXTENSIONS]) + ")"
FILTER_STR_AUDIO = "Audio (" + " ".join([f"*{ext}" for ext in AUDIO_EXTENSIONS]) + ")"
FILTER_STR_TOKEN = "Tokens (" + " ".join([f"*{ext}" for ext in TOKEN_EXTENSIONS]) + ")"
FILTER_STR_ALL_SUPPORTED = "All Supported Files (" + " ".join([f"*{ext}" for ext in IMAGE_EXTENSIONS + AUDIO_EXTENSIONS]) + ")"
FILTER_STR_ALL_FILES = "All Files (*)"

ASSET_PATH_MIME_TYPE = "application/x-dnd-asset-path" # For drag-and-drop
TOKEN_MARKER_HINTS = ("(token)", "(token", "token)")
ASSET_LAYOUTS = {"large": "Large Cards", "gallery": "Gallery", "compact": "Compact List"}
THUMBNAIL_GRID = QSize(140, 134)
THUMBNAIL_PIXMAP_SIZE = QSize(512, 384)


def _has_token_marker(file_stem: str) -> bool:
    """Return True when a filename stem appears to include a token marker."""
    normalized_stem = re.sub(r"[\s_-]+", "", file_stem.lower())
    return any(marker in normalized_stem for marker in TOKEN_MARKER_HINTS)

FAVORITE_ROLE = Qt.ItemDataRole.UserRole + 1


class _AssetItem(QListWidgetItem):
    """Sort the view independently of the paths serialized into the campaign."""

    def __init__(self, icon, name, path, sequence):
        super().__init__(icon, name)
        self.setData(Qt.ItemDataRole.UserRole, path)
        self.setToolTip(path)
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        self.keys = {"Added": sequence, "Recent": -sequence,
                     "Name": (name.casefold(), sequence), "Size": (-size, sequence)}

    def __lt__(self, other):
        if not isinstance(other, _AssetItem):
            return super().__lt__(other)
        mode = self.listWidget().sort_mode
        return self.keys[mode] < other.keys[mode]


def _star_rect(rect):
    return QRectF(rect.right() - 26, rect.top() + 5, 21, 21)


def _paint_star(painter, option, index):
    favorite = index.data(FAVORITE_ROLE)
    if not favorite and not option.state & QStyle.StateFlag.State_MouseOver:
        return
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    rect = _star_rect(option.rect)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(18, 19, 14, 218))
    painter.drawEllipse(rect)
    painter.setPen(QColor("#ffd27c" if favorite else "#fff2d4"))
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "★" if favorite else "☆")
    painter.restore()


class _CompactDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        content = QStyleOptionViewItem(option)
        content.rect = option.rect.adjusted(0, 0, -28, 0)
        super().paint(painter, content, index)
        _paint_star(painter, option, index)


# --- DraggableListWidget Subclass ---
class DraggableListWidget(QListWidget):
    """Custom ListWidget that supports dragging asset paths."""
    favoritesChanged = pyqtSignal()

    def __init__(self, asset_category: str, parent=None):
        super().__init__(parent)
        self.asset_category = asset_category
        self.setDragEnabled(True)
        self.setAcceptDrops(False) # This widget is a source, not a target for drops
        self.setDropIndicatorShown(False)
        self.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        self.default_layout = "compact" if asset_category == "audio" else "gallery"
        self._cards = AssetThumbnailDelegate(self, favorites=True)
        self._list = _CompactDelegate(self)
        self.sort_mode = "Added"
        self.sort_pending = False
        self.sequence = 0
        self.layout_mode = None

    def set_asset_layout(self, mode):
        if mode == self.layout_mode:
            return
        self.layout_mode = mode
        compact = mode == "compact"
        self.setViewMode(self.ViewMode.ListMode if compact else self.ViewMode.IconMode)
        self.setFlow(self.Flow.TopToBottom if compact else self.Flow.LeftToRight)
        self.setWrapping(not compact)
        self.setSpacing(2 if compact else 0)
        self.setItemDelegate(self._list if compact else self._cards)
        self.setIconSize(QSize(24, 24) if compact else THUMBNAIL_GRID)
        self.setResizeMode(self.ResizeMode.Adjust)
        self.setMovement(self.Movement.Static)
        # Static movement clears Qt's drag flag.
        self.setDragEnabled(True)
        self._update_grid()
        self.doItemsLayout()
        if self.currentItem() is not None:
            self.scrollToItem(self.currentItem())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_grid()

    def _update_grid(self):
        if self.layout_mode == "compact":
            self.setGridSize(QSize())
            return
        scrollbar = self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent, None, self)
        available = max(2, self.width() - 2 * self.frameWidth() - scrollbar - 2)
        if self.layout_mode == "large":
            size = QSize(available, max(110, round(available * 9 / 16) + 38))
        else:
            width = available // 2
            size = QSize(width, max(90, round(width * THUMBNAIL_GRID.height() / THUMBNAIL_GRID.width())))
        if self.gridSize() != size:
            self.setGridSize(size)

    def mimeTypes(self) -> list[str]: # Override method
        types = super().mimeTypes()
        if ASSET_PATH_MIME_TYPE not in types:
            types.append(ASSET_PATH_MIME_TYPE)
        return types

    def mimeData(self, items: list[QListWidgetItem]) -> QMimeData: # Override method
        if not items:
            return super().mimeData(items) # Should return empty QMimeData
        
        item = items[0] # Typically single selection for this use case
        asset_path = item.data(Qt.ItemDataRole.UserRole) # Retrieve path stored in UserRole
        
        if asset_path and isinstance(asset_path, str):
            mime_data = QMimeData() # Create new QMimeData for custom type
            mime_data.setData(ASSET_PATH_MIME_TYPE, QByteArray(asset_path.encode('utf-8')))
            return mime_data
        else:
            # Fallback to default if no valid path found, though this shouldn't happen
            return super().mimeData(items)

    def toggle_favorites(self, items):
        if not items:
            return
        value = not all(item.data(FAVORITE_ROLE) for item in items)
        for item in items:
            item.setData(FAVORITE_ROLE, value)
            item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, "Favorite" if value else "")
        self.favoritesChanged.emit()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            item = self.itemAt(event.pos())
            if item and _star_rect(self.visualItemRect(item)).contains(event.position()):
                self.toggle_favorites([item])
                event.accept()
                return
        if event.button() == Qt.MouseButton.RightButton:
            clicked_item = self.itemAt(event.pos())
            if clicked_item is not None:
                if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                    clicked_item.setSelected(not clicked_item.isSelected())
                    self.setCurrentItem(clicked_item)
                elif not clicked_item.isSelected():
                    self.clearSelection()
                    clicked_item.setSelected(True)
                    self.setCurrentItem(clicked_item)
            else:
                self.clearSelection()
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_F and not event.modifiers() and self.selectedItems():
            self.toggle_favorites(self.selectedItems())
            event.accept()
            return
        if event.key() == Qt.Key.Key_Delete:
            parent = self.parentWidget()
            while parent is not None:
                if isinstance(parent, AssetBinWidget):
                    parent._prompt_delete_selected_assets(self.asset_category)
                    event.accept()
                    return
                parent = parent.parentWidget()
        super().keyPressEvent(event)


def _utf16_index_to_python(text: str, code_units: int) -> int:
    # QTextLine offsets count a supplementary character as two UTF-16 units.
    return len(text.encode("utf-16-le")[:code_units * 2].decode("utf-16-le"))


class AssetThumbnailDelegate(QStyledItemDelegate):
    def __init__(self, parent, *, favorites=False):
        super().__init__(parent)
        self.favorites = favorites

    def sizeHint(self, option, index):
        return self.parent().gridSize()

    def paint(self, painter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        state = option.state
        enabled = bool(state & QStyle.StateFlag.State_Enabled)
        selected = bool(state & QStyle.StateFlag.State_Selected)
        focused = bool(state & QStyle.StateFlag.State_HasFocus)
        emphasized = enabled and (selected or focused)
        card = QRectF(option.rect).adjusted(3.5, 3.5, -3.5, -3.5)
        filename = index.data(Qt.ItemDataRole.DisplayRole)
        text = os.path.splitext(filename)[0]
        line_height = option.fontMetrics.height()
        caption_height = line_height + 5
        if option.fontMetrics.horizontalAdvance(text) > card.width() - 10:
            caption_height += line_height
        caption = card.adjusted(0, card.height() - caption_height, 0, 0)
        artwork = card.adjusted(0, 0, 0, -caption_height)

        shape = QPainterPath()
        shape.addRoundedRect(card, 5, 5)
        painter.save()
        painter.setClipPath(shape)
        painter.fillRect(card, QColor("#1B130E"))

        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if isinstance(icon, QIcon) and self.parent().asset_category in ("tokens", "audio"):
            # Preserve the full token silhouette and the audio glyph on wide cards.
            icon.paint(painter, artwork.toRect().adjusted(3, 3, -3, -3),
                       Qt.AlignmentFlag.AlignCenter, QIcon.Mode.Normal if enabled else QIcon.Mode.Disabled)
        elif isinstance(icon, QIcon) and artwork.width() > 0 and artwork.height() > 0:
            pixmap = icon.pixmap(THUMBNAIL_PIXMAP_SIZE,
                                 QIcon.Mode.Normal if enabled else QIcon.Mode.Disabled)
            if not pixmap.isNull():
                scale = max(artwork.width() / pixmap.width(), artwork.height() / pixmap.height())
                source_width = artwork.width() / scale
                source_height = artwork.height() / scale
                source = QRectF((pixmap.width() - source_width) / 2,
                                (pixmap.height() - source_height) / 2,
                                source_width, source_height)
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                painter.drawPixmap(artwork, pixmap, source)

        painter.fillRect(caption, QColor("#18110C"))
        painter.setPen(QColor(BRASS_DARK))
        painter.drawLine(caption.topLeft(), caption.topRight())
        painter.restore()
        border_color = FOCUS_ON_DARK if (enabled and focused) else (BRASS_BRIGHT if (enabled and selected) else BRASS_MID)
        painter.setPen(QPen(QColor(border_color), 2 if emphasized else 1))
        painter.drawPath(shape)
        if enabled and focused:
            inner = QPainterPath()
            inner.addRoundedRect(card.adjusted(2.5, 2.5, -2.5, -2.5), 3.0, 3.0)
            painter.setPen(QPen(QColor(255, 246, 218, 210), 1.0, Qt.PenStyle.DashLine))
            painter.drawPath(inner)

        painter.setPen(QColor(INK_ON_DARK if enabled else DISABLED_DARK_FG))
        painter.setFont(option.font)
        text_area = caption.toAlignedRect().adjusted(5, 2, -5, -2)
        text_layout = QTextLayout(text, option.font)
        wrapping = QTextOption()
        wrapping.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        wrapping.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        text_layout.setTextOption(wrapping)
        text_layout.beginLayout()
        first_line = text_layout.createLine()
        if first_line.isValid():
            first_line.setLineWidth(text_area.width())
        text_layout.endLayout()
        if first_line.isValid():
            split = _utf16_index_to_python(text, first_line.textLength())
            rest = text[split:].lstrip()
            top = text_area.top() + (0 if rest else max(0, (text_area.height() - line_height) // 2))
            first_line.draw(painter, QPointF(text_area.x(), top))
            if rest:
                painter.drawText(text_area.x(), top + line_height, text_area.width(), line_height,
                                 Qt.AlignmentFlag.AlignCenter,
                                 option.fontMetrics.elidedText(rest, Qt.TextElideMode.ElideRight, text_area.width()))
        painter.restore()
        if self.favorites:
            _paint_star(painter, option, index)


class AssetBinWidget(FramedBrassPanel):
    assetsModified = pyqtSignal() # Emitted when assets are added or cleared significantly
    assetPathsDeleted = pyqtSignal(str, list)

    def __init__(self, parent=None):
        super().__init__("ASSET BIN", parent, body_surface="felt", bare_header=True)
        self.assets: dict[str, list[str]] = {'images': [], 'audio': [], 'tokens': []}

        self._scene_icons = {}
        self.layout = self.content_layout

        self.tab_widget = QTabWidget()
        self.tab_widget.tabBar().hide()
        self.tab_widget.setStyleSheet(
            "QTabWidget::pane, QStackedWidget, QListView { background: transparent; border: none; }"
        )
        tabs = QHBoxLayout()
        tabs.setSpacing(4)
        self.categories = QButtonGroup(self)
        self.categories.idClicked.connect(self.tab_widget.setCurrentIndex)
        self.layout.addLayout(tabs)
        self._create_filters()
        self.layout.addWidget(self.tab_widget, 1)
        self.empty_results = QLabel("No matching assets", self.tab_widget)
        self.empty_results.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_results.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.empty_results.setFont(ui_font(11))
        self.empty_results.hide()

        self.image_list_widget = DraggableListWidget('images', self)
        self.audio_list_widget = DraggableListWidget('audio', self)
        self.token_list_widget = DraggableListWidget('tokens', self)
        for title, view in (
            ("Images", self.image_list_widget),
            ("Audio", self.audio_list_widget),
            ("Tokens", self.token_list_widget),
        ):
            view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            view.setFrameShape(QFrame.Shape.NoFrame)
            view.setTextElideMode(Qt.TextElideMode.ElideMiddle)
            view.setFont(ui_font(11))
            view.viewport().setAutoFillBackground(False)
            view.setMouseTracking(True)
            view.setStyleSheet(
                f"QListView::item:selected {{ background: {BRASS_DARK}; color: {INK_ON_DARK}; }}"
                f"QListView::item:selected:focus {{ border-color: {FOCUS_ON_DARK}; }}"
            )
            view.set_asset_layout(view.default_layout)
            index = self.tab_widget.addTab(view, title)
            button = EnamelButton(title, compact=True)
            button.setCheckable(True)
            button.setMinimumHeight(34)
            button.setFont(ui_font(11))
            button.toggled.connect(lambda on, b=button: b.set_variant("accent" if on else "secondary"))
            self.categories.addButton(button, index)
            tabs.addWidget(button, 1)
            view.favoritesChanged.connect(self._filter_assets)
            self._bind_asset_list_widget(view)

        self.tab_widget.currentChanged.connect(self._switch_category)
        self._switch_category(0)
        self.import_button = EnamelButton("Import Assets...", variant="secondary", icon_name="upload-import")
        self.import_button.setMinimumHeight(34)
        self.import_button.clicked.connect(self.import_assets)
        self.layout.addWidget(self.import_button)
        self.audio_icon = svg_icon("music")

    def _create_filters(self):
        row = QHBoxLayout()
        row.setSpacing(6)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search assets")
        self.search.setAccessibleName("Search assets")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(58)
        self.sort_box = QComboBox()
        self.sort_box.addItems(["Added", "Recent", "Name", "Size"])
        self.sort_box.setAccessibleName("Sort assets")
        self.sort_box.setToolTip("Added or most recent first, name A–Z, or largest file first")
        self.sort_box.setFixedWidth(96)
        self.starred = QToolButton()
        self.starred.setText("★")
        self.starred.setCheckable(True)
        self.starred.setAccessibleName("Show favorites only")
        self.starred.setToolTip("Show favorites only. Click a card’s star or press F to favorite for this session.")
        self.starred.setFixedWidth(34)
        for widget in (self.search, self.sort_box, self.starred):
            widget.setFont(ui_font(11))
            widget.setFixedHeight(32)
            widget.setStyleSheet(
                "QLineEdit, QComboBox, QToolButton { background: #101b16; color: #f3dfb7;"
                " border: 1px solid #977848; border-radius: 4px; padding: 2px 5px; }"
                "QToolButton:checked { color: #261805; background: #dfb86b; }"
                "QLineEdit:focus, QComboBox:focus, QToolButton:focus, QToolButton:hover"
                " { border: 2px solid #ffda88; }"
            )
            row.addWidget(widget, int(widget is self.search))
        self.layout.addLayout(row)
        self.search.textChanged.connect(self._filter_assets)
        self.starred.toggled.connect(self._filter_assets)
        self.sort_box.currentTextChanged.connect(self._sort_assets)

    def _switch_category(self, index):
        self.categories.button(index).setChecked(True)
        self._sort_assets()

    def _sort_assets(self):
        view = self.tab_widget.currentWidget()
        mode = self.sort_box.currentText()
        if view.sort_mode != mode or view.sort_pending:
            view.sort_mode = mode
            view.sortItems()
            view.sort_pending = False
        self._filter_assets()
        if view.currentItem() and not view.currentItem().isHidden():
            view.scrollToItem(view.currentItem())

    def _filter_assets(self):
        view = self.tab_widget.currentWidget()
        query = self.search.text().strip().casefold()
        favorites = self.starred.isChecked()
        visible = 0
        for row in range(view.count()):
            item = view.item(row)
            show = query in item.text().casefold() and (not favorites or bool(item.data(FAVORITE_ROLE)))
            if not show and item.isSelected():
                item.setSelected(False)
            if item.isHidden() == show:
                item.setHidden(not show)
            visible += show
        self.empty_results.setGeometry(self.tab_widget.rect())
        self.empty_results.setVisible(not visible and bool(query or favorites))
        self.empty_results.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.empty_results.setGeometry(self.tab_widget.rect())

    def install_layout_menu(self, view_menu, settings):
        menu = view_menu.addMenu("Asset Bin Layout")
        for index in range(self.tab_widget.count()):
            view = self.tab_widget.widget(index)
            key = f"asset_bin/layout/{view.asset_category}"
            mode = settings.value(key, view.default_layout, type=str)
            view.set_asset_layout(mode if mode in ASSET_LAYOUTS else view.default_layout)
            submenu = menu.addMenu(self.tab_widget.tabText(index))
            group = QActionGroup(submenu)
            for value, label in ASSET_LAYOUTS.items():
                action = submenu.addAction(label)
                action.setData(value)
                action.setCheckable(True)
                group.addAction(action)
                action.setChecked(value == view.layout_mode)

            def change_layout(action, target=view, setting=key):
                target.set_asset_layout(action.data())
                settings.setValue(setting, action.data())

            group.triggered.connect(change_layout)

    def _bind_asset_list_widget(self, list_widget: DraggableListWidget):
        list_widget.customContextMenuRequested.connect(
            lambda pos, widget=list_widget: self._show_asset_context_menu(widget, pos)
        )

    def _show_asset_context_menu(self, list_widget: DraggableListWidget, pos: QPoint):
        selected_items = list_widget.selectedItems()
        if not selected_items:
            return

        menu = StyledMenu(parent=list_widget)
        menu.add_header(selected_items[0].text() if len(selected_items) == 1
                        else f"{len(selected_items)} assets selected")
        delete_label = "Delete Asset" if len(selected_items) == 1 else f"Delete {len(selected_items)} Assets"
        delete_action = menu.addAction(svg_icon("trash", dpr=menu.devicePixelRatioF()), delete_label)
        delete_action.triggered.connect(
            lambda checked=False, category=list_widget.asset_category: self._prompt_delete_selected_assets(category)
        )
        label = "Remove from Favorites" if all(i.data(FAVORITE_ROLE) for i in selected_items) else "Add to Favorites"
        favorite = menu.addAction(label)
        favorite.triggered.connect(lambda: list_widget.toggle_favorites(selected_items))
        try:
            menu.exec(list_widget.viewport().mapToGlobal(pos))
        finally:
            menu.deleteLater()

    def _get_list_widget_for_category(self, category: str) -> Union[DraggableListWidget, None]:
        widgets = {
            'images': self.image_list_widget,
            'audio': self.audio_list_widget,
            'tokens': self.token_list_widget,
        }
        return widgets.get(category)

    def _selected_asset_paths(self, category: str) -> list[str]:
        list_widget = self._get_list_widget_for_category(category)
        if list_widget is None:
            return []
        selected_paths: list[str] = []
        for item in list_widget.selectedItems():
            asset_path = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(asset_path, str) and asset_path:
                selected_paths.append(asset_path)
        return selected_paths

    def _prompt_delete_selected_assets(self, category: str):
        selected_paths = self._selected_asset_paths(category)
        if not selected_paths:
            return

        category_label = category.capitalize()
        asset_count = len(selected_paths)
        noun = "asset" if asset_count == 1 else "assets"
        dialog = build_themed_message_box(
            self,
            f"Delete {category_label} {noun.capitalize()}",
            f"Remove {asset_count} selected {category_label.lower()} {noun} from the asset bin?\n\n"
            "This removes them from the current project's asset bin. Existing timeline or encounter references are not rewritten automatically.",
            icon=QMessageBox.Icon.Warning,
        )
        try:
            if dialog.exec() == QMessageBox.StandardButton.Yes:
                self.delete_asset_paths(category, selected_paths)
        finally:
            dialog.deleteLater()

    def delete_asset_paths(self, category: str, asset_paths: list[str]) -> int:
        if category not in self.assets or not isinstance(asset_paths, list):
            return 0

        target_list_widget = self._get_list_widget_for_category(category)
        if target_list_widget is None:
            return 0

        target_paths = {
            os.path.normpath(path)
            for path in asset_paths
            if isinstance(path, str) and path
        }
        if not target_paths:
            return 0

        removed_paths: list[str] = []
        for row in reversed(range(target_list_widget.count())):
            item = target_list_widget.item(row)
            item_path = item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(item_path, str):
                continue
            normalized_item_path = os.path.normpath(item_path)
            if normalized_item_path in target_paths:
                removed_paths.append(normalized_item_path)
                target_list_widget.takeItem(row)

        if not removed_paths:
            return 0

        removed_path_set = set(removed_paths)
        if category == "images":
            for path in removed_paths:
                self._scene_icons.pop(path, None)
        self.assets[category] = [
            path for path in self.assets[category]
            if os.path.normpath(path) not in removed_path_set
        ]
        self.assetsModified.emit()
        self._filter_assets()
        self.assetPathsDeleted.emit(category, removed_paths)
        return len(removed_paths)

    @pyqtSlot()
    def import_assets(self):
        filters = f"{FILTER_STR_ALL_SUPPORTED};;{FILTER_STR_TOKEN};;{FILTER_STR_IMAGE};;{FILTER_STR_AUDIO};;{FILTER_STR_ALL_FILES}"
        # Consider storing and reusing last import directory
        # start_dir = getattr(self, "_last_import_dir", "") 

        try:
            file_paths, selected_filter_str = QFileDialog.getOpenFileNames(self, "Import Assets", "", filters)
        except Exception as e:
            QMessageBox.critical(self, "Dialog Error", f"Could not open file dialog: {e}")
            return

        if file_paths:
            # if file_paths: self._last_import_dir = os.path.dirname(file_paths[0]) # Store for next time
            added_count = {'images': 0, 'audio': 0, 'tokens': 0, 'skipped': 0}
            assets_actually_added = False
            for file_path in file_paths:
                asset_type = self._add_single_asset_to_bin(file_path, filter_hint=selected_filter_str, batch=True)
                if asset_type:
                    added_count[asset_type] += 1
                    assets_actually_added = True
                else:
                    added_count['skipped'] += 1
            
            summary_message = f"Import: Img={added_count['images']}, Aud={added_count['audio']}, Tok={added_count['tokens']}. Skip/Dup: {added_count['skipped']}"
            print(summary_message)
            #QMessageBox.information(self, "Import Complete", summary_message) # Optional feedback

            if assets_actually_added:
                self._sort_assets()
                self.assetsModified.emit()
        # else: print("Asset Import: No files selected or dialog cancelled.")


    def _add_single_asset_to_bin(self, file_path: str, filter_hint: str = "", *, batch=False) -> Union[str, None]:
        """Internal helper to add one asset. Returns type string or None if failed/skipped."""
        if not file_path or not isinstance(file_path, str) or not os.path.exists(file_path):
            print(f"AssetBin: Invalid path '{file_path}'.")
            return None

        file_path = os.path.normpath(file_path)
        file_name = os.path.basename(file_path)
        file_name_lower = file_name.lower()
        base_name_lower, file_extension_lower = os.path.splitext(file_name_lower)

        determined_type: Union[str, None] = None

        # 1. Token Naming Convention Check (Primary for Tokens)
        # Accept "(token)" and forgiving variants like "(token" or "token)".
        if file_extension_lower in TOKEN_EXTENSIONS and _has_token_marker(base_name_lower):
            determined_type = 'tokens'
        # 2. Explicit Filter Hint Check (If not determined by naming)
        elif filter_hint == FILTER_STR_TOKEN and file_extension_lower in TOKEN_EXTENSIONS:
            determined_type = 'tokens'
        elif filter_hint == FILTER_STR_IMAGE and file_extension_lower in IMAGE_EXTENSIONS:
            determined_type = 'images'
        elif filter_hint == FILTER_STR_AUDIO and file_extension_lower in AUDIO_EXTENSIONS:
            determined_type = 'audio'
        # 3. Fallback based on Extension
        elif determined_type is None:
            if file_extension_lower in AUDIO_EXTENSIONS: determined_type = 'audio'
            elif file_extension_lower in IMAGE_EXTENSIONS: determined_type = 'images'
        
        if determined_type is None:
            print(f"AssetBin: Skipping '{file_name}', unsupported or type undetermined.")
            return None

        # Check for duplicates in the target category
        if file_path in self.assets[determined_type]:
            print(f"AssetBin: Skipping duplicate {determined_type} asset '{file_name}'.")
            return None

        target_list_widget = self._get_list_widget_for_category(determined_type)
        if determined_type == "audio":
            item_icon = self.audio_icon
        else:
            reader = QImageReader(file_path)
            try:
                reader.setAutoTransform(True)
                bounds = THUMBNAIL_PIXMAP_SIZE
                source = reader.size()
                if source.isValid() and (source.width() > bounds.width() or source.height() > bounds.height()):
                    reader.setScaledSize(source.scaled(bounds, Qt.AspectRatioMode.KeepAspectRatio))
                image = reader.read()
            finally:
                device = reader.device()
                if device is not None and device.isOpen():
                    device.close()
            if image.isNull():
                print(f"AssetBin: Warning - Could not create a thumbnail for {determined_type} '{file_name}'. Skipping.")
                return None
            if image.width() > bounds.width() or image.height() > bounds.height():
                image = image.scaled(bounds, Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
            item_icon = QIcon(QPixmap.fromImage(image))

        list_item = _AssetItem(item_icon, file_name, file_path, target_list_widget.sequence)
        target_list_widget.sequence += 1
        if determined_type == "audio":
            list_item.setSizeHint(QSize(0, 30))

        if determined_type == "images":
            self._scene_icons[os.path.normpath(file_path)] = item_icon
        target_list_widget.addItem(list_item)
        target_list_widget.sort_pending = target_list_widget.sort_mode != "Added"
        if not batch and target_list_widget is self.tab_widget.currentWidget() and (
                target_list_widget.sort_pending or self.search.text() or self.starred.isChecked()):
            self._sort_assets()
        self.assets[determined_type].append(file_path)
        # print(f"AssetBin: Added '{file_name}' as {determined_type}.") # Can be verbose
        return determined_type


    def scene_thumbnail(self, path):
        icon = self._scene_icons.get(os.path.normpath(path)) if path else None
        return icon.pixmap(THUMBNAIL_PIXMAP_SIZE) if icon else QPixmap()

    def clear_assets(self):
        self._scene_icons.clear()
        assets_were_present = any(self.assets.values())
        self.search.clear()
        self.starred.setChecked(False)
        self.sort_box.setCurrentIndex(0)
        for view in (self.image_list_widget, self.audio_list_widget, self.token_list_widget):
            view.sort_mode = "Added"
            view.sequence = 0
            view.sort_pending = False
        self.image_list_widget.clear()
        self.audio_list_widget.clear()
        self.token_list_widget.clear()
        self.assets = {'images': [], 'audio': [], 'tokens': []}
        if assets_were_present:
            self.assetsModified.emit()

    def get_assets_data_for_save(self) -> dict:
        return self.assets.copy()

    def load_assets_from_data(self, assets_data: dict):
        self.clear_assets()
        if not isinstance(assets_data, dict):
            print("AssetBin Load: Invalid data format.")
            return

        for category, paths in assets_data.items():
            if category in self.assets and isinstance(paths, list):
                # Tokens imported via the filter may have no filename marker.
                hint = FILTER_STR_TOKEN if category == "tokens" else ""
                for file_path in paths:
                    if isinstance(file_path, str):
                        self._add_single_asset_to_bin(file_path, filter_hint=hint)

    def get_token_asset_paths(self) -> list[str]:
        return list(self.assets.get('tokens', []))

    def get_image_asset_paths(self) -> list[str]:
        return list(self.assets.get('images', []))

    def get_audio_asset_paths(self) -> list[str]:
        return list(self.assets.get('audio', []))

    def add_token_asset(self, file_path: str) -> bool:
        """Add a token asset programmatically and emit assetsModified when added."""
        added_type = self._add_single_asset_to_bin(file_path, filter_hint=FILTER_STR_TOKEN)
        if added_type == "tokens":
            self.assetsModified.emit()
            return True
        return False

# --- Example Usage Block ---
if __name__ == '__main__':
    app = QApplication(sys.argv)
    asset_bin_widget = AssetBinWidget()
    
    # Create some dummy files for testing
    test_dir = "asset_bin_test_files"
    os.makedirs(test_dir, exist_ok=True)
    dummy_files_info = {
        "img1.png": "images", "music.ogg": "audio", 
        "goblin_(token).png": "tokens", "map.jpg": "images",
        "sfx.wav": "audio", "player_(token).gif": "tokens",
        "unsupported.txt": None
    }
    for fname, ftype in dummy_files_info.items():
        try:
            with open(os.path.join(test_dir, fname), 'w') as f:
                f.write("dummy content")
        except IOError: pass # Ignore if cannot create

    def on_modified():
        print("SIGNAL: assetsModified emitted!")

    asset_bin_widget.assetsModified.connect(on_modified)
    asset_bin_widget.show()
    
    print("Simulating import via button click (requires manual file selection):")
    # asset_bin_widget.import_assets() # This would open a dialog

    print("\nSimulating direct load (e.g., from project file):")
    loaded_data = {
        'images': [os.path.abspath(os.path.join(test_dir, "img1.png")), os.path.abspath(os.path.join(test_dir, "map.jpg"))],
        'audio': [os.path.abspath(os.path.join(test_dir, "music.ogg"))],
        'tokens': [os.path.abspath(os.path.join(test_dir, "goblin_(token).png"))]
    }
    asset_bin_widget.load_assets_from_data(loaded_data)
    
    print(f"\nToken paths: {asset_bin_widget.get_token_asset_paths()}")
    print(f"Audio paths: {asset_bin_widget.get_audio_asset_paths()}")

    # To test import dialog, uncomment the import_assets call and run, then select files.
    QTimer.singleShot(1000, asset_bin_widget.import_assets) # Open dialog after 1s

    sys.exit(app.exec())
