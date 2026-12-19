# ui/profile_manager_dialog.py
"""Master-detail Token Profile Compendium with forest-baize card tray and open-book editor."""

from __future__ import annotations

import os
from typing import Optional

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QSplitter,
    QStyle,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .theme import (
    EnamelButton,
    ForestBaizeTray,
    LeatherFrame,
    RivetedBrassPlaque,
    apply_v13_theme,
    build_themed_message_box,
)
from .theme.campaign_title import CampaignTitle
from .theme import icons as theme_icons
from .theme import textures as theme_textures
from .theme import tokens as theme_tokens
from .token_profile_editor_dialog import TokenProfileEditorDialog, TokenProfileFormWidget
from .token_profile_utils import derive_profile_name_from_path, ensure_profile_name
from .window_geometry import install_dialog_geometry_persistence

CARD_META_ROLE = Qt.ItemDataRole.UserRole + 2


class _ProfileCardDelegate(QStyledItemDelegate):
    """Paints each Token Profile row as a parchment portrait card on the forest-baize tray."""

    def sizeHint(self, option, index) -> QSize:
        return QSize(max(220, option.rect.width()), 88)

    def paint(self, painter: QPainter, option, index) -> None:
        meta = index.data(CARD_META_ROLE)
        if not isinstance(meta, dict):
            super().paint(painter, option, index)
            return

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        card = QRectF(option.rect).adjusted(2.0, 4.0, -2.0, -4.0)

        # Soft drop shadow onto baize
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(5, 11, 8, 125))
        painter.drawRoundedRect(card.translated(0.0, 2.0), 5.0, 5.0)

        # Selected card uses warm parchment; unselected cards sit recessed on the dark forest felt.
        grad = QLinearGradient(card.topLeft(), card.bottomLeft())
        if selected:
            grad.setColorAt(0.0, QColor("#F3E8CE"))
            grad.setColorAt(0.55, QColor("#EBDAB5"))
            grad.setColorAt(1.0, QColor("#DFC99B"))
            border_color = "#D8B669"
            border_w = 1.8
        elif hovered:
            grad.setColorAt(0.0, QColor(28, 56, 42, 215))
            grad.setColorAt(1.0, QColor(18, 38, 29, 225))
            border_color = "#B79452"
            border_w = 1.35
        else:
            grad.setColorAt(0.0, QColor(18, 40, 30, 195))
            grad.setColorAt(1.0, QColor(12, 28, 21, 210))
            border_color = "#6E5A39"
            border_w = 1.1

        painter.setBrush(grad)
        painter.setPen(QPen(QColor(border_color), border_w))
        painter.drawRoundedRect(card, 5.0, 5.0)

        if selected and not theme_textures.reduced_decoration():
            card_clip = QPainterPath()
            card_clip.addRoundedRect(card.adjusted(1.0, 1.0, -1.0, -1.0), 4.2, 4.2)
            painter.save()
            painter.setClipPath(card_clip)
            painter.setOpacity(0.42)
            dpr = max(1.0, painter.device().devicePixelRatioF())
            painter.drawTiledPixmap(card.toRect(), theme_textures.parchment_grain_tile(dpr=dpr))
            painter.restore()
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(border_color), border_w))
            painter.drawRoundedRect(card, 5.0, 5.0)

        # Inner subtle hairline bevel
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 250, 236, 95 if selected else 32), 0.8))
        painter.drawRoundedRect(card.adjusted(1.5, 1.5, -1.5, -1.5), 4.0, 4.0)

        # Portrait frame on left
        thumb_size = 56.0
        thumb_rect = QRectF(
            card.left() + 9.0,
            card.center().y() - thumb_size / 2.0,
            thumb_size,
            thumb_size,
        )
        painter.setBrush(QColor(46, 38, 28, 35) if selected else QColor(8, 20, 14, 130))
        painter.setPen(QPen(QColor("#967A4D" if selected else "#6E5A39"), 1.0))
        painter.drawRoundedRect(thumb_rect, 4.0, 4.0)

        pixmap = meta.get("pixmap")
        is_missing = bool(meta.get("missing_art", False))
        if isinstance(pixmap, QPixmap) and not pixmap.isNull():
            art_box = thumb_rect.adjusted(3.0, 3.0, -3.0, -3.0)
            pm_w = max(1.0, float(pixmap.width()))
            pm_h = max(1.0, float(pixmap.height()))
            scale = min(art_box.width() / pm_w, art_box.height() / pm_h)
            dw, dh = pm_w * scale, pm_h * scale
            target = QRectF(art_box.center().x() - dw / 2.0, art_box.center().y() - dh / 2.0, dw, dh)
            clip = QPainterPath()
            clip.addRoundedRect(art_box, 3.0, 3.0)
            painter.save()
            painter.setClipPath(clip)
            painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
            painter.restore()
        else:
            icon_pm = theme_icons.svg_pixmap(
                "missing-asset" if is_missing else "default-token",
                size=28,
                color=theme_tokens.ERROR_FG if is_missing else (
                    theme_tokens.INK_MUTED_PARCHMENT if selected else theme_tokens.INK_MUTED_DARK
                ),
            )
            painter.drawPixmap(
                QPointF(
                    thumb_rect.center().x() - icon_pm.width() / (2.0 * icon_pm.devicePixelRatioF()),
                    thumb_rect.center().y() - icon_pm.height() / (2.0 * icon_pm.devicePixelRatioF()),
                ),
                icon_pm,
            )

        # Selected crimson diamond marker in top-right corner
        right_pad = 10.0
        if selected:
            cx = card.right() - 15.0
            cy = card.top() + 15.0
            r = 4.5
            diamond = QPainterPath()
            diamond.moveTo(cx, cy - r)
            diamond.lineTo(cx + r, cy)
            diamond.lineTo(cx, cy + r)
            diamond.lineTo(cx - r, cy)
            diamond.closeSubpath()
            painter.setBrush(QColor("#8d2c20"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPath(diamond)
            right_pad = 24.0

        text_left = thumb_rect.right() + 10.0
        text_width = max(40.0, card.right() - text_left - right_pad)

        # Bold serif profile name
        name_font = theme_tokens.heading_font(13, bold=True)
        painter.setFont(name_font)
        painter.setPen(QColor(theme_tokens.INK_ON_PARCHMENT if selected else theme_tokens.INK_ON_DARK))
        name_str = str(meta.get("name", "Token"))
        elided_name = painter.fontMetrics().elidedText(name_str, Qt.TextElideMode.ElideRight, int(text_width))
        painter.drawText(
            QRectF(text_left, card.top() + 10.0, text_width, 20.0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            elided_name,
        )

        # Stat lines: Max HP + AC · Speed
        stat_font = theme_tokens.ui_font(11, tabular=True)
        painter.setFont(stat_font)
        painter.setPen(QColor("#3E3122" if selected else theme_tokens.INK_MUTED_DARK))
        hp_line = f"Max HP  {meta.get('max_hp', 'N/A')}"
        painter.drawText(
            QRectF(text_left, card.top() + 33.0, text_width, 16.0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            hp_line,
        )
        ac_speed_line = f"AC {meta.get('ac', 'N/A')} · {meta.get('speed_str', 'N/A')}"
        painter.drawText(
            QRectF(text_left, card.top() + 50.0, text_width, 16.0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            ac_speed_line,
        )

        if is_missing:
            pill = QRectF(card.right() - 78.0, card.bottom() - 22.0, 70.0, 15.0)
            painter.setBrush(QColor("#F3D999"))
            painter.setPen(QPen(QColor("#9E6A22"), 0.9))
            painter.drawRoundedRect(pill, 3.0, 3.0)
            pill_font = theme_tokens.ui_font(9)
            pill_font.setBold(True)
            painter.setFont(pill_font)
            painter.setPen(QColor("#5C2D0C"))
            painter.drawText(pill, int(Qt.AlignmentFlag.AlignCenter), "Missing Art")

        painter.restore()


class ProfileManagerDialog(QDialog):
    """Master-detail compendium for viewing, editing, and deleting shared token profiles."""

    profileEdited = pyqtSignal(str)
    profileDeleted = pyqtSignal(str)

    def __init__(self, token_profiles, parent=None):
        super().__init__(parent)
        self.token_profiles = token_profiles
        self.profile_was_deleted = False
        self.profiles_modified_flag = False
        self._active_profile_path: Optional[str] = None
        self._editing_active_profile = False
        self._suppress_selection_guard = False

        self._setup_ui()
        install_dialog_geometry_persistence(self, "profile_manager")
        self._populate_table()
        self._connect_signals()

        if self.table_widget.rowCount() > 0:
            self.table_widget.selectRow(0)
        else:
            self._load_selected_profile_into_pane(None)
        self._update_button_states()

    def was_profile_deleted(self):
        return self.profile_was_deleted

    def _setup_ui(self):
        self.setWindowTitle("Token Profiles")
        self.setMinimumSize(1020, 800)
        self.resize(1180, 810)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        shell = LeatherFrame(self, green=True)
        outer.addWidget(shell)

        main_layout = QVBoxLayout(shell)
        main_layout.setContentsMargins(6, 5, 6, 6)
        main_layout.setSpacing(6)

        # Top green leather banner matching approved v1.3 Token Profiles folio
        banner = LeatherFrame(show_corners=False, green=True)
        banner.setContentsMargins(8, 4, 8, 4)
        banner_row = QHBoxLayout(banner)
        banner_row.setContentsMargins(0, 0, 0, 0)
        banner_row.setSpacing(8)
        title = CampaignTitle(show_dice=False)
        title.setText("Token Profiles")
        title.setMinimumWidth(220)
        title.setMaximumWidth(440)
        banner_row.addWidget(title, 2)
        banner_row.addStretch(1)
        self.header_status_label = QLabel("No profile selected")
        self.header_status_label.setFont(theme_tokens.ui_font(11))
        self.header_status_label.setStyleSheet(f"color: {theme_tokens.INK_ON_DARK}; background: transparent;")
        banner_row.addWidget(self.header_status_label)
        self.close_button = EnamelButton("Close", banner, variant="secondary", icon_name="close", compact=True)
        self.close_button.setAutoDefault(False)
        self.close_button.setDefault(False)
        banner_row.addWidget(self.close_button)
        main_layout.addWidget(banner)

        splitter = QSplitter(Qt.Orientation.Horizontal, shell)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(6)
        main_layout.addWidget(splitter, 1)

        # =====================================================================
        # LEFT PANE: Forest Felt Profile Index + Cards + Stacked Actions
        # =====================================================================
        left_tray = ForestBaizeTray(splitter, lined=True)
        left_tray.setMinimumWidth(240)
        left_layout = QVBoxLayout(left_tray)
        left_layout.setContentsMargins(8, 8, 8, 8)
        left_layout.setSpacing(8)

        index_heading = QLabel("Profile Index", left_tray)
        index_heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        index_heading.setFont(theme_tokens.display_font(14))
        index_heading.setStyleSheet(f"color: {theme_tokens.INK_ON_DARK}; background: transparent; border: none;")
        left_layout.addWidget(index_heading)

        self.table_widget = QTableWidget(left_tray)
        self.table_widget.setObjectName("profileCardTable")
        self.table_widget.setColumnCount(5)
        self.table_widget.setHorizontalHeaderLabels(["", "Name", "Max HP", "AC", "Speed"])
        self.table_widget.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_widget.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table_widget.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table_widget.verticalHeader().setVisible(False)
        self.table_widget.horizontalHeader().setVisible(False)
        self.table_widget.setShowGrid(False)
        self.table_widget.setFrameShape(QTableWidget.Shape.NoFrame)
        self.table_widget.setAlternatingRowColors(False)
        self.table_widget.setSortingEnabled(True)
        self.table_widget.setMouseTracking(True)
        self.table_widget.setIconSize(QSize(40, 40))
        self.table_widget.setAccessibleName("Token profiles list")
        self.table_widget.setStyleSheet(
            "#profileCardTable { background: transparent; border: none; outline: 0; }"
            "#profileCardTable::item { background: transparent; border: none; padding: 0; }"
            "#profileCardTable::item:selected { background: transparent; }"
        )
        self.table_widget.viewport().setStyleSheet("background: transparent;")

        header = self.table_widget.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for hidden_col in (0, 2, 3, 4):
            self.table_widget.setColumnHidden(hidden_col, True)

        self._card_delegate = _ProfileCardDelegate(self.table_widget)
        self.table_widget.setItemDelegateForColumn(1, self._card_delegate)
        left_layout.addWidget(self.table_widget, 1)

        left_actions = QVBoxLayout()
        left_actions.setSpacing(6)
        self.edit_button = EnamelButton("Edit Profile", left_tray, variant="secondary", icon_name="edit-pencil", compact=True)
        self.delete_button = EnamelButton("Delete Profile", left_tray, variant="destructive", icon_name="trash", compact=True)
        self.edit_button.setAutoDefault(False)
        self.edit_button.setDefault(False)
        self.delete_button.setAutoDefault(False)
        self.delete_button.setDefault(False)
        left_actions.addWidget(self.edit_button)
        left_actions.addWidget(self.delete_button)
        left_layout.addLayout(left_actions)

        splitter.addWidget(left_tray)

        # =====================================================================
        # RIGHT PANE: Open Two-Page Book Spread (TokenProfileFormWidget)
        # =====================================================================
        right_widget = QWidget(splitter)
        right_widget.setStyleSheet("background: transparent;")
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(2, 0, 0, 0)
        right_layout.setSpacing(0)

        self.editor_form = TokenProfileFormWidget(right_widget)
        self.editor_form.set_read_only(True)
        right_layout.addWidget(self.editor_form, 1)

        right_page = self.editor_form._book.right_page
        self.cancel_edit_button = EnamelButton("Cancel", right_page, variant="secondary", surface="light", compact=True)
        self.save_profile_button = EnamelButton(
            "Save Profile", right_page, variant="primary", icon_name="check", surface="light", compact=True
        )
        for btn in (self.cancel_edit_button, self.save_profile_button):
            btn.setAutoDefault(False)
            btn.setDefault(False)
        self.editor_form.footer_layout.addWidget(self.cancel_edit_button, 1)
        self.editor_form.footer_layout.addWidget(self.save_profile_button, 2)

        splitter.addWidget(right_widget)
        splitter.setStretchFactor(0, 24)
        splitter.setStretchFactor(1, 76)
        splitter.setSizes([270, 890])

        apply_v13_theme(self, "mixed")

    def _build_card_meta(self, path: str, profile_data: dict) -> tuple[str, dict]:
        pixmap = QPixmap(path) if os.path.exists(path) else QPixmap()
        is_missing = pixmap.isNull()
        try:
            name = ensure_profile_name(profile_data, path)
        except Exception:
            name = derive_profile_name_from_path(path)
        display_name = f"{name}  [Missing Art]" if is_missing else name
        speed = profile_data.get("speed", "N/A")
        speed_str = f"{speed} ft" if isinstance(speed, (int, float)) else str(speed)
        meta = {
            "path": path,
            "name": name,
            "max_hp": profile_data.get("max_hp", "N/A"),
            "ac": profile_data.get("ac", "N/A"),
            "speed_str": speed_str,
            "pixmap": pixmap,
            "missing_art": is_missing,
        }
        return display_name, meta

    def _populate_table(self):
        self.table_widget.setSortingEnabled(False)
        self.table_widget.setRowCount(0)

        for path, profile_data in self.token_profiles.items():
            row_position = self.table_widget.rowCount()
            self.table_widget.insertRow(row_position)

            if not isinstance(profile_data, dict):
                profile_data = {}

            display_name, meta = self._build_card_meta(path, profile_data)
            pixmap = meta["pixmap"]
            is_missing_art = meta["missing_art"]

            thumb_item = QTableWidgetItem()
            if is_missing_art:
                thumb_item.setIcon(theme_icons.svg_icon("missing-asset", size=28, color=theme_tokens.ERROR_FG))
                thumb_item.setToolTip(f"Missing art at:\n{path}")
            else:
                thumb_item.setIcon(
                    QIcon(
                        pixmap.scaled(
                            QSize(40, 40),
                            Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                    )
                )
                thumb_item.setToolTip(path)
            thumb_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_widget.setItem(row_position, 0, thumb_item)

            name_item = QTableWidgetItem(display_name)
            name_item.setData(Qt.ItemDataRole.UserRole, path)
            name_item.setData(CARD_META_ROLE, meta)
            name_item.setToolTip(path)
            self.table_widget.setItem(row_position, 1, name_item)

            def _num_item(value):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setFont(theme_tokens.ui_font(12, tabular=True))
                return item

            self.table_widget.setItem(row_position, 2, _num_item(meta["max_hp"]))
            self.table_widget.setItem(row_position, 3, _num_item(meta["ac"]))
            self.table_widget.setItem(row_position, 4, _num_item(meta["speed_str"]))
            self.table_widget.setRowHeight(row_position, 88)

        self.table_widget.setSortingEnabled(True)

    def _connect_signals(self):
        self.table_widget.itemSelectionChanged.connect(self._handle_selection_changed)
        self.table_widget.itemDoubleClicked.connect(self._handle_double_click)
        self.edit_button.clicked.connect(self._on_edit_profile)
        self.delete_button.clicked.connect(self._on_delete_profile)
        self.cancel_edit_button.clicked.connect(self._cancel_inline_edit)
        self.save_profile_button.clicked.connect(self._save_inline_edit)
        self.close_button.clicked.connect(self._request_close)
        self.editor_form.persistentHpReset.connect(self._handle_persistent_hp_reset)
        self.editor_form.dirtyChanged.connect(lambda _dirty: self._update_button_states())

    def _get_selected_profile_path(self) -> Optional[str]:
        selected_indexes = self.table_widget.selectedIndexes()
        if not selected_indexes:
            return None
        row = selected_indexes[0].row()
        name_item = self.table_widget.item(row, 1)
        if name_item:
            return name_item.data(Qt.ItemDataRole.UserRole)
        return None

    def _find_row_for_path(self, profile_path: str) -> int:
        for row in range(self.table_widget.rowCount()):
            item = self.table_widget.item(row, 1)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == profile_path:
                return row
        return -1

    def _select_row_by_path(self, profile_path: Optional[str]) -> None:
        self._suppress_selection_guard = True
        try:
            if not profile_path:
                self.table_widget.clearSelection()
                return
            row = self._find_row_for_path(profile_path)
            if row >= 0:
                self.table_widget.selectRow(row)
        finally:
            self._suppress_selection_guard = False

    def _refresh_row_by_path(self, profile_path: str) -> None:
        row_index = self._find_row_for_path(profile_path)
        if row_index < 0:
            return
        if profile_path not in self.token_profiles or not isinstance(self.token_profiles[profile_path], dict):
            self.table_widget.removeRow(row_index)
            return

        profile_data = self.token_profiles[profile_path]
        sorting = self.table_widget.isSortingEnabled()
        self.table_widget.setSortingEnabled(False)
        try:
            display_name, meta = self._build_card_meta(profile_path, profile_data)
            name_item = self.table_widget.item(row_index, 1)
            name_item.setText(display_name)
            name_item.setData(CARD_META_ROLE, meta)
            self.table_widget.item(row_index, 2).setText(str(meta["max_hp"]))
            self.table_widget.item(row_index, 3).setText(str(meta["ac"]))
            self.table_widget.item(row_index, 4).setText(str(meta["speed_str"]))
        finally:
            self.table_widget.setSortingEnabled(sorting)
        self.table_widget.viewport().update()

    def _confirm_leave_dirty_draft(self, *, reselect_on_save: bool = True) -> bool:
        """If the inline editor has unsaved edits, prompt Save / Discard / Cancel."""
        if not (self._editing_active_profile and self.editor_form.is_dirty()):
            return True
        box = build_themed_message_box(
            self,
            "Unsaved Profile Changes",
            "You have unsaved changes to this token profile. Save before continuing?",
            icon=QMessageBox.Icon.Question,
            buttons=(
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel
            ),
            default_button=QMessageBox.StandardButton.Cancel,
        )
        try:
            choice = box.exec()
        finally:
            box.deleteLater()
        if choice == QMessageBox.StandardButton.Save:
            return self._save_inline_edit(reselect=reselect_on_save)
        if choice == QMessageBox.StandardButton.Discard:
            self._cancel_inline_edit()
            return True
        return False

    def _load_selected_profile_into_pane(self, profile_path: Optional[str]) -> None:
        self._active_profile_path = profile_path
        self._editing_active_profile = False
        self.editor_form.set_read_only(True)
        self.editor_form.load_profile(self.token_profiles, profile_path or "")
        self._update_button_states()

    def _handle_selection_changed(self) -> None:
        if self._suppress_selection_guard:
            return
        next_path = self._get_selected_profile_path()
        if next_path == self._active_profile_path:
            self._update_button_states()
            return
        if not self._confirm_leave_dirty_draft(reselect_on_save=False):
            self._select_row_by_path(self._active_profile_path)
            return
        self._select_row_by_path(next_path)
        self._load_selected_profile_into_pane(next_path)

    def _handle_double_click(self, _item) -> None:
        if self.edit_button.isEnabled():
            self._on_edit_profile()

    def _update_button_states(self) -> None:
        selected_path = self._get_selected_profile_path()
        is_selected = selected_path is not None
        self.edit_button.setEnabled(is_selected and not self._editing_active_profile)
        self.delete_button.setEnabled(is_selected)
        self.save_profile_button.setEnabled(self._editing_active_profile)
        self.cancel_edit_button.setEnabled(self._editing_active_profile)
        if not is_selected:
            self.header_status_label.setText("No profile selected")
        else:
            profile_data = self.token_profiles.get(selected_path, {})
            name = (
                ensure_profile_name(profile_data, selected_path)
                if isinstance(profile_data, dict)
                else os.path.basename(selected_path)
            )
            prefix = "Editing" if self._editing_active_profile else "Viewing"
            self.header_status_label.setText(f"{prefix} · {name}")

    def _on_edit_profile(self) -> None:
        profile_path = self._get_selected_profile_path()
        if not profile_path:
            return
        if profile_path != self._active_profile_path:
            self._load_selected_profile_into_pane(profile_path)
        self._editing_active_profile = True
        self.editor_form.set_read_only(False)
        self.editor_form.name_edit.setFocus()
        self.editor_form.name_edit.selectAll()
        self._update_button_states()

    def _save_inline_edit(self, *, reselect: bool = True) -> bool:
        if not self._active_profile_path:
            return False
        if not self.editor_form.save_to_profile():
            return False
        saved_path = self._active_profile_path
        self._editing_active_profile = False
        self.editor_form.set_read_only(True)
        self._refresh_row_by_path(saved_path)
        if reselect:
            self._select_row_by_path(saved_path)
        self.profiles_modified_flag = True
        self.profileEdited.emit(saved_path)
        self._update_button_states()
        return True

    def _cancel_inline_edit(self) -> None:
        path = self._active_profile_path
        self._editing_active_profile = False
        self.editor_form.set_read_only(True)
        self.editor_form.load_profile(self.token_profiles, path or "")
        self._update_button_states()

    def _handle_persistent_hp_reset(self, profile_path: str) -> None:
        self.profiles_modified_flag = True
        self._refresh_row_by_path(profile_path)
        self.profileEdited.emit(profile_path)

    def _on_delete_profile(self) -> None:
        profile_path = self._get_selected_profile_path()
        if not profile_path:
            return
        if not self._confirm_leave_dirty_draft():
            return

        row = self._find_row_for_path(profile_path)
        profile_data = self.token_profiles.get(profile_path, {})
        profile_name = (
            ensure_profile_name(profile_data, profile_path)
            if isinstance(profile_data, dict)
            else os.path.basename(profile_path)
        )
        box = build_themed_message_box(
            self,
            "Confirm Deletion",
            f"Permanently delete the profile for '{profile_name}' ({os.path.basename(profile_path)})?\n\n"
            "This removes its base stats and persistent state (Current HP, Death Saves) from the project.\n\n"
            "Warning: Any live encounter map instances using this token will be removed immediately. "
            "This action cannot be undone.",
            icon=QMessageBox.Icon.Warning,
            buttons=QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            default_button=QMessageBox.StandardButton.No,
        )
        try:
            reply = box.exec()
        finally:
            box.deleteLater()

        if reply != QMessageBox.StandardButton.Yes:
            return

        if profile_path in self.token_profiles:
            del self.token_profiles[profile_path]
            self._suppress_selection_guard = True
            try:
                if row >= 0:
                    self.table_widget.removeRow(row)
                self._active_profile_path = None
                self._editing_active_profile = False
                if self.table_widget.rowCount() > 0:
                    next_row = min(max(0, row), self.table_widget.rowCount() - 1)
                    self.table_widget.selectRow(next_row)
                    next_path = self._get_selected_profile_path()
                else:
                    next_path = None
            finally:
                self._suppress_selection_guard = False
            self.profile_was_deleted = True
            self.profiles_modified_flag = True
            self.profileDeleted.emit(profile_path)
            self._load_selected_profile_into_pane(next_path)

    def _request_close(self) -> None:
        if not self._confirm_leave_dirty_draft():
            return
        self.accept()

    def reject(self) -> None:
        if not self._confirm_leave_dirty_draft():
            return
        super().reject()

    def closeEvent(self, event) -> None:
        if not self._confirm_leave_dirty_draft():
            event.ignore()
            return
        super().closeEvent(event)
