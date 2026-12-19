from __future__ import annotations

from typing import Any, Optional

from PyQt6 import sip
from PyQt6.QtCore import QModelIndex, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QIntValidator, QPainter, QPalette, QPen, QStandardItemModel
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .manual_controls_dialog import ManualControlsDialog
from .theme import (
    BrassToggleSwitch,
    EnamelButton,
    LeatherFrame,
    ParchmentCard,
    apply_v13_theme,
    build_themed_input_dialog,
    build_themed_message_box,
)
from .theme import icons as theme_icons
from .theme import tokens as theme_tokens
from .window_geometry import restore_window_geometry, save_window_geometry


TEAM_PALETTE = [
    ("#60a5fa", "#1c2738"),
    ("#4ade80", "#172b22"),
    ("#f87171", "#311b1b"),
    ("#fb923c", "#312015"),
    ("#2dd4bf", "#152c29"),
    ("#fbbf24", "#312714"),
    ("#f472b6", "#301928"),
    ("#cbd5e1", "#252c36"),
]
UNASSIGNED_TEAM_KEY = 0
MAX_TEAM_COUNT = 8
MODEL_LIST_MIME_TYPE = "application/x-qabstractitemmodeldatalist"

ROLL_BG_HEX = "#F3D58D"
ROLL_BG_SELECTED_HEX = "#E7BE62"
ROLL_BORDER_HEX = "#8A621C"
ROLL_EDITOR_BG_HEX = "#FFF6D6"


def _extract_token_id_from_drop_event(event) -> Optional[str]:
    source = event.source()
    if isinstance(source, QListWidget):
        item = source.currentItem()
        if item is not None:
            token_id = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(token_id, str) and token_id:
                return token_id
    mime = event.mimeData()
    if mime is not None and mime.hasFormat(MODEL_LIST_MIME_TYPE):
        probe = QStandardItemModel()
        if probe.dropMimeData(mime, Qt.DropAction.CopyAction, 0, 0, QModelIndex()):
            item = probe.item(0, 0)
            if item is not None:
                token_id = item.data(Qt.ItemDataRole.UserRole)
                if isinstance(token_id, str) and token_id:
                    return token_id
    return None


class _InitiativeRollDelegate(QStyledItemDelegate):
    def paint(self, painter: QPainter, option, index) -> None:
        if index.column() != 3:
            super().paint(painter, option, index)
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = option.rect.adjusted(4, 3, -4, -3)
        selected = bool(option.state & option.state.State_Selected)
        fill = QColor(ROLL_BG_SELECTED_HEX if selected else ROLL_BG_HEX)
        border = QColor(theme_tokens.FOCUS_ON_LIGHT if selected else ROLL_BORDER_HEX)
        painter.setBrush(fill)
        painter.setPen(QPen(border, 1.5 if selected else 1.0))
        painter.drawRoundedRect(rect, 4, 4)

        raw = index.data(Qt.ItemDataRole.DisplayRole)
        text = str(raw).strip() if raw is not None else ""
        display_text = text if text else "—"
        font = theme_tokens.ui_font(12, tabular=True)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(theme_tokens.INK_ON_PARCHMENT))
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), display_text)
        painter.restore()

    def createEditor(self, parent, option, index):
        if index.column() != 3:
            return super().createEditor(parent, option, index)
        editor = QLineEdit(parent)
        editor.setAlignment(Qt.AlignmentFlag.AlignCenter)
        editor.setPlaceholderText("—")
        editor.setValidator(QIntValidator(-100, 100, editor))
        editor.setFont(theme_tokens.ui_font(12, tabular=True))
        palette = editor.palette()
        palette.setColor(QPalette.ColorRole.Text, QColor(theme_tokens.INK_ON_PARCHMENT))
        palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(theme_tokens.INK_MUTED_PARCHMENT))
        editor.setPalette(palette)
        editor.setStyleSheet(
            "QLineEdit {"
            f"background-color: {ROLL_EDITOR_BG_HEX};"
            f"color: {theme_tokens.INK_ON_PARCHMENT};"
            f"border: 2px solid {ROLL_BORDER_HEX};"
            "border-radius: 4px;"
            "padding: 2px 6px;"
            "font-weight: 700;"
            "}"
        )
        return editor

    def setEditorData(self, editor, index) -> None:
        if index.column() == 3 and isinstance(editor, QLineEdit):
            raw = index.data(Qt.ItemDataRole.EditRole)
            editor.setText("" if raw is None else str(raw).strip())
            editor.selectAll()
            return
        super().setEditorData(editor, index)


class _TeamBucketListWidget(QListWidget):
    bucketDropCompleted = pyqtSignal()
    bucketDragMoved = pyqtSignal()

    def dropEvent(self, event) -> None:
        event.setDropAction(Qt.DropAction.MoveAction)
        super().dropEvent(event)
        self.bucketDropCompleted.emit()

    def dragMoveEvent(self, event) -> None:
        super().dragMoveEvent(event)
        self.bucketDragMoved.emit()


class _TeamBucketHeaderFrame(QFrame):
    """Collapsible team bucket header that also accepts dragged tokens while collapsed."""

    tokenDropped = pyqtSignal(str, int)
    bucketDragMoved = pyqtSignal()

    def __init__(self, bucket_key: int, accent_color: str, bg_color: str, parent=None) -> None:
        super().__init__(parent)
        self.bucket_key = bucket_key
        self._accent_color = accent_color
        self._bg_color = bg_color
        self._drop_hover = False
        self.setAcceptDrops(True)
        self._apply_border_style()

    def _apply_border_style(self) -> None:
        border = theme_tokens.FOCUS_ON_DARK if self._drop_hover else self._accent_color
        width = 2 if self._drop_hover else 1
        self.setStyleSheet(
            f"QFrame {{ background-color: {self._bg_color}; "
            f"border: {width}px solid {border}; border-radius: 6px; }}"
        )

    def dragEnterEvent(self, event) -> None:
        mime = event.mimeData()
        if mime is not None and mime.hasFormat(MODEL_LIST_MIME_TYPE):
            self._drop_hover = True
            self._apply_border_style()
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        mime = event.mimeData()
        if mime is not None and mime.hasFormat(MODEL_LIST_MIME_TYPE):
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
            self.bucketDragMoved.emit()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._drop_hover = False
        self._apply_border_style()
        event.accept()

    def dropEvent(self, event) -> None:
        self._drop_hover = False
        self._apply_border_style()
        token_id = _extract_token_id_from_drop_event(event)
        if token_id:
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
            self.tokenDropped.emit(token_id, self.bucket_key)
        else:
            event.ignore()


class InitiativeManagerDialog(QDialog):
    generateTokenRequested = pyqtSignal(str, int)

    def __init__(self, battle_map_widget: Any, parent=None):
        super().__init__(parent)
        self._battle_map_widget = battle_map_widget
        self._is_refreshing = False
        self._is_dirty = False
        self._is_refreshing_teams_ui = False
        self._team_count = 0
        self._team_assignments_by_token_id: dict[str, Optional[int]] = {}
        self._team_bucket_lists: dict[int, _TeamBucketListWidget] = {}
        self._team_bucket_headers: dict[int, QPushButton] = {}
        self._team_bucket_frames: dict[int, _TeamBucketHeaderFrame] = {}
        self._team_participation_buttons: dict[int, EnamelButton] = {}
        self._collapsed_buckets: set[int] = set()
        self._team_bucket_order: list[int] = []
        self._team_token_meta_by_id: dict[str, dict[str, Any]] = {}
        self._manual_controls_dialog: Optional[ManualControlsDialog] = None

        self.setWindowTitle("Initiative Manager")
        self.setModal(False)
        self.setWindowFlag(Qt.WindowType.Tool, True)
        self.setMinimumSize(760, 560)
        self.resize(860, 660)
        restore_window_geometry(self, "initiative_manager")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(0)

        shell = LeatherFrame(self)
        outer.addWidget(shell)

        layout = QVBoxLayout(shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # Collapsible Team Assignments section
        self._teams_group = LeatherFrame(shell, show_corners=False)
        teams_layout = QVBoxLayout(self._teams_group)
        teams_layout.setContentsMargins(8, 6, 8, 8)
        teams_layout.setSpacing(6)

        teams_header_row = QHBoxLayout()
        teams_header_row.setContentsMargins(0, 0, 0, 0)
        teams_title = QLabel("Team Assignments", self._teams_group)
        teams_title.setFont(theme_tokens.heading_font(13, bold=True))
        teams_title.setStyleSheet(f"QLabel {{ color: {theme_tokens.INK_ON_DARK}; background: transparent; }}")
        teams_header_row.addWidget(teams_title)
        teams_header_row.addStretch(1)
        self._teams_status_label = QLabel("Teams disabled. Click 'Set Teams…' to create team buckets.", self._teams_group)
        self._teams_status_label.setStyleSheet(
            f"QLabel {{ color: {theme_tokens.INK_MUTED_DARK}; background: transparent; }}"
        )
        teams_header_row.addWidget(self._teams_status_label)
        teams_layout.addLayout(teams_header_row)

        self._teams_scroll = QScrollArea(self._teams_group)
        self._teams_scroll.setWidgetResizable(True)
        self._teams_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._teams_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._teams_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._teams_scroll.setMinimumHeight(130)
        self._teams_scroll.setMaximumHeight(210)
        self._teams_scroll.viewport().setAutoFillBackground(False)
        self._teams_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self._teams_scroll_container = QWidget(self._teams_scroll)
        self._teams_scroll_container.setStyleSheet("background: transparent;")
        self._teams_scroll_layout = QVBoxLayout(self._teams_scroll_container)
        self._teams_scroll_layout.setContentsMargins(2, 2, 4, 2)
        self._teams_scroll_layout.setSpacing(6)
        self._teams_scroll_layout.addStretch(1)
        self._teams_scroll.setWidget(self._teams_scroll_container)
        teams_layout.addWidget(self._teams_scroll)

        # Amber highlight hint strip
        self._focus_hint = QLabel(
            "Enter initiative rolls in the highlighted column. Blank means not set.",
            shell,
        )
        self._focus_hint.setWordWrap(True)
        self._focus_hint.setFont(theme_tokens.ui_font(12))
        self._focus_hint.setStyleSheet(
            "QLabel {"
            f"background-color: {ROLL_BG_HEX};"
            f"border: 1px solid {ROLL_BORDER_HEX};"
            "border-radius: 6px;"
            "padding: 6px 10px;"
            "font-weight: 600;"
            f"color: {theme_tokens.INK_ON_PARCHMENT};"
            "}"
        )

        # Deckled parchment initiative table card
        self._table_card = ParchmentCard(title="Initiative Order", parent=shell)
        self._table = QTableWidget(0, 4, self._table_card)
        self._table.setHorizontalHeaderLabels(["Token", "Status", "HP", "Initiative Roll"])
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QTableWidget.EditTrigger.AllEditTriggers)
        self._table.setAlternatingRowColors(True)
        self._table.setItemDelegateForColumn(3, _InitiativeRollDelegate(self._table))
        self._table.setAccessibleName("Initiative order table")
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(3, 156)
        header_item = self._table.horizontalHeaderItem(3)
        if header_item is not None:
            header_font = header_item.font()
            header_font.setBold(True)
            header_item.setFont(header_font)
            header_item.setToolTip("Editable column. Enter integer initiative rolls from -100 to 100.")
        self._table_card.content_layout.addWidget(self._table, 1)

        # Utility row
        self._generate_button = EnamelButton("Generate New Token…", shell, variant="accent", icon_name="plus")
        self._set_teams_button = EnamelButton("Set Teams…", shell, variant="secondary", icon_name="users-teams")
        self._full_manual_button = BrassToggleSwitch("Full Manual", shell, checked=False, surface="dark")
        self._full_manual_button.setToolTip(
            "Enable every manual rule control at once. Use Manual Controls to choose individual overrides."
        )
        self._manual_controls_button = EnamelButton(
            "Manual Controls…", shell, variant="secondary", icon_name="sliders-manual"
        )
        self._manual_controls_button.setToolTip("Choose which combat rules to handle manually during this encounter.")

        utility_row = QHBoxLayout()
        utility_row.setSpacing(8)
        utility_row.addWidget(self._generate_button)
        utility_row.addWidget(self._set_teams_button)
        utility_row.addStretch(1)
        utility_row.addWidget(self._full_manual_button)
        utility_row.addWidget(self._manual_controls_button)

        # Commit row
        self._close_hint = QLabel("Closing applies valid pending edits.", shell)
        self._close_hint.setStyleSheet(
            f"QLabel {{ color: {theme_tokens.INK_MUTED_DARK}; font-style: italic; background: transparent; }}"
        )
        self._refresh_button = EnamelButton("Refresh", shell, variant="secondary", icon_name="refresh")
        self._apply_button = EnamelButton("Apply", shell, variant="primary", icon_name="check")
        self._close_button = EnamelButton("Close", shell, variant="secondary")

        for button in (
            self._generate_button,
            self._set_teams_button,
            self._manual_controls_button,
            self._refresh_button,
            self._apply_button,
            self._close_button,
        ):
            button.setAutoDefault(False)
            button.setDefault(False)

        commit_row = QHBoxLayout()
        commit_row.setSpacing(8)
        commit_row.addWidget(self._close_hint)
        commit_row.addStretch(1)
        commit_row.addWidget(self._refresh_button)
        commit_row.addWidget(self._apply_button)
        commit_row.addWidget(self._close_button)

        layout.addWidget(self._teams_group)
        layout.addWidget(self._focus_hint)
        layout.addWidget(self._table_card, 1)
        layout.addLayout(utility_row)
        layout.addLayout(commit_row)

        self._table.cellChanged.connect(self._handle_cell_changed)
        self._apply_button.clicked.connect(self._apply_changes)
        self._refresh_button.clicked.connect(self.refresh_from_source)
        self._generate_button.clicked.connect(self._request_generate_token)
        self._set_teams_button.clicked.connect(self._prompt_set_teams)
        self._full_manual_button.toggled.connect(self._handle_full_manual_toggled)
        self._manual_controls_button.clicked.connect(self._show_manual_controls)
        self._close_button.clicked.connect(self.close)
        if hasattr(self._battle_map_widget, "fullManualModeChanged"):
            self._battle_map_widget.fullManualModeChanged.connect(self._handle_full_manual_mode_changed)
        if hasattr(self._battle_map_widget, "manualControlsChanged"):
            self._battle_map_widget.manualControlsChanged.connect(self._sync_manual_controls_dialog)

        apply_v13_theme(self)
        self.refresh_from_source()

    def has_pending_changes(self) -> bool:
        return bool(self._is_dirty)

    def refresh_from_source(self) -> None:
        snapshot = self._battle_map_widget.get_initiative_snapshot()
        tokens = snapshot.get("tokens", []) if isinstance(snapshot, dict) else []
        if not isinstance(tokens, list):
            tokens = []
        full_manual_mode = bool(snapshot.get("full_manual_mode", False)) if isinstance(snapshot, dict) else False

        raw_team_count = snapshot.get("team_count", 0) if isinstance(snapshot, dict) else 0
        try:
            self._team_count = max(0, min(MAX_TEAM_COUNT, int(raw_team_count)))
        except (TypeError, ValueError):
            self._team_count = 0

        self._collapsed_buckets = {
            key for key in self._collapsed_buckets if key == UNASSIGNED_TEAM_KEY or 1 <= key <= self._team_count
        }
        self._team_token_meta_by_id = {}
        self._team_assignments_by_token_id = {}

        self._is_refreshing = True
        self._is_refreshing_teams_ui = True
        try:
            self._table.setRowCount(0)
            for token in tokens:
                if not isinstance(token, dict):
                    continue
                token_id = token.get("id")
                if not isinstance(token_id, str) or not token_id:
                    continue

                row = self._table.rowCount()
                self._table.insertRow(row)

                token_name = str(token.get("name", "Token"))
                participation = str(token.get("combat_participation", "active")).strip().lower()
                participation_label = "Reserve" if participation == "reserve" else "Active"
                life_status = str(token.get("status", "alive")).capitalize()
                status_text = f"{participation_label} · {life_status}"
                hp = token.get("hp")
                max_hp = token.get("max_hp")
                hp_text = f"{hp}/{max_hp}"
                initiative = token.get("initiative")
                initiative_text = "" if initiative is None else str(initiative)

                name_item = QTableWidgetItem(token_name)
                name_item.setData(Qt.ItemDataRole.UserRole, token_id)
                name_item.setFlags(name_item.flags() & ~Qt.ItemFlag.ItemIsEditable)

                status_item = QTableWidgetItem(status_text)
                status_item.setFlags(status_item.flags() & ~Qt.ItemFlag.ItemIsEditable)

                hp_item = QTableWidgetItem(hp_text)
                hp_item.setFlags(hp_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                hp_item.setTextAlignment(int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
                hp_item.setFont(theme_tokens.ui_font(12, tabular=True))

                init_item = QTableWidgetItem(initiative_text)
                init_item.setToolTip("Enter initiative roll here. Leave blank for not set. Range: -100 to 100.")
                init_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                init_item.setFont(theme_tokens.ui_font(12, tabular=True))

                self._table.setItem(row, 0, name_item)
                self._table.setItem(row, 1, status_item)
                self._table.setItem(row, 2, hp_item)
                self._table.setItem(row, 3, init_item)
                self._table.setRowHeight(row, 32)

                self._team_token_meta_by_id[token_id] = {
                    "id": token_id,
                    "name": token_name,
                    "status": str(token.get("status", "alive")),
                    "hp": hp,
                    "max_hp": max_hp,
                    "combat_participation": participation,
                }

                raw_team_id = token.get("team_id")
                parsed_team_id: Optional[int] = None
                if self._team_count > 0 and raw_team_id not in (None, ""):
                    try:
                        candidate = int(raw_team_id)
                    except (TypeError, ValueError):
                        candidate = None
                    if candidate is not None and 1 <= candidate <= self._team_count:
                        parsed_team_id = candidate
                self._team_assignments_by_token_id[token_id] = parsed_team_id

            self._rebuild_team_buckets_ui()
            self._populate_team_buckets_from_assignments()
            self._sync_full_manual_button_state(full_manual_mode)
        finally:
            self._is_refreshing = False
            self._is_refreshing_teams_ui = False
            self._is_dirty = False

    def closeEvent(self, event) -> None:
        if self._is_dirty:
            applied = self._apply_changes(show_success_message=False)
            if not applied:
                event.ignore()
                return
        save_window_geometry(self, "initiative_manager")
        super().closeEvent(event)

    def _handle_cell_changed(self, _row: int, _column: int) -> None:
        if self._is_refreshing:
            return
        self._is_dirty = True

    def _sync_full_manual_button_state(self, enabled: bool) -> None:
        checked = bool(enabled)
        self._full_manual_button.blockSignals(True)
        self._full_manual_button.setChecked(checked)
        self._full_manual_button.blockSignals(False)
        if checked:
            self._focus_hint.setText(
                "Full Manual is ON. Every manual rule control is active until you turn it off."
            )
            self._focus_hint.setStyleSheet(
                "QLabel {"
                f"background-color: {theme_tokens.AMBER_OVERRIDE.default[0]};"
                f"border: 1px solid {theme_tokens.BRASS_DARK};"
                "border-radius: 6px;"
                "padding: 6px 10px;"
                "font-weight: 600;"
                f"color: {theme_tokens.INK_ON_PARCHMENT};"
                "}"
            )
        else:
            self._focus_hint.setText("Enter initiative rolls in the highlighted column. Blank means not set.")
            self._focus_hint.setStyleSheet(
                "QLabel {"
                f"background-color: {ROLL_BG_HEX};"
                f"border: 1px solid {ROLL_BORDER_HEX};"
                "border-radius: 6px;"
                "padding: 6px 10px;"
                "font-weight: 600;"
                f"color: {theme_tokens.INK_ON_PARCHMENT};"
                "}"
            )

    def _handle_full_manual_toggled(self, checked: bool) -> None:
        if hasattr(self._battle_map_widget, "set_full_manual_mode"):
            self._battle_map_widget.set_full_manual_mode(bool(checked))
        self._sync_full_manual_button_state(bool(checked))
        self._sync_manual_controls_dialog()

    def _handle_full_manual_mode_changed(self, enabled: bool) -> None:
        self._sync_full_manual_button_state(bool(enabled))
        self._sync_manual_controls_dialog()

    def _show_manual_controls(self) -> None:
        if not hasattr(self._battle_map_widget, "get_manual_control_overrides"):
            return
        if self._manual_controls_dialog is None or sip.isdeleted(self._manual_controls_dialog):
            self._manual_controls_dialog = ManualControlsDialog(
                self._battle_map_widget.get_manual_control_overrides(),
                bool(self._battle_map_widget.is_full_manual_mode_enabled()),
                self._handle_manual_control_toggled,
                self,
                on_full_manual_toggled=self._handle_full_manual_toggled,
            )
        self._sync_manual_controls_dialog()
        self._manual_controls_dialog.show()
        self._manual_controls_dialog.raise_()
        self._manual_controls_dialog.activateWindow()

    def _handle_manual_control_toggled(self, control_id: str, enabled: bool) -> None:
        if hasattr(self._battle_map_widget, "set_manual_control_enabled"):
            self._battle_map_widget.set_manual_control_enabled(control_id, enabled)

    def _sync_manual_controls_dialog(self) -> None:
        if (
            self._manual_controls_dialog is None
            or sip.isdeleted(self._manual_controls_dialog)
            or not hasattr(self._battle_map_widget, "get_manual_control_overrides")
        ):
            return
        self._manual_controls_dialog.set_controls_state(
            self._battle_map_widget.get_manual_control_overrides(),
            bool(self._battle_map_widget.is_full_manual_mode_enabled()),
        )

    def _prompt_set_teams(self) -> None:
        default_value = self._team_count if self._team_count > 0 else 2
        dialog = build_themed_input_dialog(
            self,
            "Set Teams",
            "Number of teams (0–8):",
            value=default_value,
            minimum=0,
            maximum=MAX_TEAM_COUNT,
            step=1,
        )
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            team_count = dialog.intValue()
        finally:
            dialog.deleteLater()
        self._set_team_count(team_count)

    def _set_team_count(self, team_count: int) -> None:
        normalized_team_count = max(0, min(MAX_TEAM_COUNT, int(team_count)))
        if normalized_team_count == self._team_count:
            return

        self._team_count = normalized_team_count
        self._collapsed_buckets = {
            key for key in self._collapsed_buckets if key == UNASSIGNED_TEAM_KEY or 1 <= key <= self._team_count
        }
        for token_id, team_id in list(self._team_assignments_by_token_id.items()):
            if team_id is None:
                continue
            if not (1 <= int(team_id) <= self._team_count):
                self._team_assignments_by_token_id[token_id] = None

        self._is_refreshing_teams_ui = True
        try:
            self._rebuild_team_buckets_ui()
            self._populate_team_buckets_from_assignments()
        finally:
            self._is_refreshing_teams_ui = False
        self._is_dirty = True

    def _clear_team_bucket_layout(self) -> None:
        while self._teams_scroll_layout.count():
            item = self._teams_scroll_layout.takeAt(0)
            widget = item.widget()
            child_layout = item.layout()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
            elif child_layout is not None:
                while child_layout.count():
                    child_item = child_layout.takeAt(0)
                    child_widget = child_item.widget()
                    if child_widget is not None:
                        child_widget.hide()
                        child_widget.deleteLater()

    def _toggle_bucket_collapsed(self, bucket_key: int) -> None:
        if bucket_key in self._collapsed_buckets:
            self._collapsed_buckets.remove(bucket_key)
        else:
            self._collapsed_buckets.add(bucket_key)
        self._sync_bucket_collapse_ui(bucket_key)

    def _sync_bucket_collapse_ui(self, bucket_key: int) -> None:
        collapsed = bucket_key in self._collapsed_buckets
        bucket_list = self._team_bucket_lists.get(bucket_key)
        header_btn = self._team_bucket_headers.get(bucket_key)
        if bucket_list is not None:
            bucket_list.setVisible(not collapsed)
        if header_btn is not None:
            icon_name = "chevron-right" if collapsed else "chevron-down"
            header_btn.setIcon(theme_icons.svg_icon(icon_name, size=14, color=theme_tokens.INK_ON_DARK))
            header_btn.setToolTip(
                "Expand team bucket (you can also drop tokens directly onto this collapsed header)."
                if collapsed
                else "Collapse team bucket."
            )

    def _rebuild_team_buckets_ui(self) -> None:
        self._clear_team_bucket_layout()
        self._team_bucket_lists.clear()
        self._team_bucket_headers.clear()
        self._team_bucket_frames.clear()
        self._team_participation_buttons.clear()
        self._team_bucket_order = []

        if self._team_count <= 0:
            self._teams_status_label.setText("Teams disabled. Click 'Set Teams…' to create team buckets.")
            self._teams_status_label.show()
            self._teams_scroll.hide()
            return

        self._teams_status_label.setText("Drag tokens into any bucket or collapsed header.")
        self._teams_status_label.show()
        self._teams_scroll.show()

        bucket_keys = list(range(1, self._team_count + 1)) + [UNASSIGNED_TEAM_KEY]
        for bucket_key in bucket_keys:
            border_color, bg_color = self._team_colors_for_bucket(bucket_key)
            row_widget = _TeamBucketHeaderFrame(bucket_key, border_color, bg_color, self._teams_scroll_container)
            row_widget.tokenDropped.connect(self._handle_header_token_drop)
            row_widget.bucketDragMoved.connect(self._auto_scroll_teams_while_dragging)

            row_layout = QVBoxLayout(row_widget)
            row_layout.setContentsMargins(8, 6, 8, 6)
            row_layout.setSpacing(4)

            header_row = QHBoxLayout()
            header_row.setContentsMargins(0, 0, 0, 0)
            header_row.setSpacing(6)

            header_btn = QPushButton(row_widget)
            header_btn.setAutoDefault(False)
            header_btn.setDefault(False)
            header_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            header_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            header_btn.setStyleSheet(
                "QPushButton {"
                f"color: {theme_tokens.INK_ON_DARK}; font-weight: 700; text-align: left; "
                "background: transparent; border: none; padding: 3px 4px; }"
                f"QPushButton:focus {{ border: 1px solid {theme_tokens.FOCUS_ON_DARK}; border-radius: 4px; }}"
            )
            header_btn.clicked.connect(lambda _checked=False, key=bucket_key: self._toggle_bucket_collapsed(key))
            header_row.addWidget(header_btn, 1)

            if isinstance(bucket_key, int) and bucket_key > 0:
                participation_button = EnamelButton("Set Reserve", row_widget, variant="secondary", compact=True)
                participation_button.setAutoDefault(False)
                participation_button.setDefault(False)
                participation_button.setToolTip("Toggle this team's tokens between Active and Reserve.")
                participation_button.clicked.connect(
                    lambda _checked=False, team_id=bucket_key: self._toggle_team_participation(team_id)
                )
                header_row.addWidget(participation_button)
                self._team_participation_buttons[bucket_key] = participation_button
            row_layout.addLayout(header_row)

            bucket_list = _TeamBucketListWidget(row_widget)
            bucket_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            bucket_list.setDragEnabled(True)
            bucket_list.setAcceptDrops(True)
            bucket_list.setDefaultDropAction(Qt.DropAction.MoveAction)
            bucket_list.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
            bucket_list.setDropIndicatorShown(True)
            bucket_list.setAlternatingRowColors(False)
            bucket_list.setMaximumHeight(86)
            bucket_list.setMinimumHeight(34)
            bucket_list.setStyleSheet(
                f"QListWidget {{ background: {theme_tokens.LEATHER_DEEP}; color: {theme_tokens.INK_ON_DARK}; "
                f"border: 1px solid {theme_tokens.LEATHER_STITCH}; border-radius: 4px; }}"
                f"QListWidget::item {{ color: {theme_tokens.INK_ON_DARK}; padding: 3px 6px; }}"
                f"QListWidget::item:selected {{ background: {theme_tokens.BRASS_MID}; color: {theme_tokens.INK_ON_PARCHMENT}; }}"
            )
            bucket_list.bucketDropCompleted.connect(self._handle_team_bucket_drop)
            bucket_list.bucketDragMoved.connect(self._auto_scroll_teams_while_dragging)
            row_layout.addWidget(bucket_list)

            self._teams_scroll_layout.addWidget(row_widget)
            self._team_bucket_lists[bucket_key] = bucket_list
            self._team_bucket_headers[bucket_key] = header_btn
            self._team_bucket_frames[bucket_key] = row_widget
            self._team_bucket_order.append(bucket_key)
            self._sync_bucket_collapse_ui(bucket_key)

        self._teams_scroll_layout.addStretch(1)
        for bucket_list in self._team_bucket_lists.values():
            rows = max(1, bucket_list.count())
            bucket_list.setFixedHeight(min(86, rows * 28 + 10))
        self._refresh_team_bucket_counts()

    def _populate_team_buckets_from_assignments(self) -> None:
        for bucket_list in self._team_bucket_lists.values():
            bucket_list.clearSelection()
            bucket_list.clear()

        if self._team_count <= 0:
            return

        for token_id, meta in self._team_token_meta_by_id.items():
            bucket_key = self._team_assignments_by_token_id.get(token_id)
            if not isinstance(bucket_key, int) or bucket_key < 1 or bucket_key > self._team_count:
                bucket_key = UNASSIGNED_TEAM_KEY
                self._team_assignments_by_token_id[token_id] = None
            bucket_list = self._team_bucket_lists.get(bucket_key)
            if bucket_list is None:
                continue
            item = QListWidgetItem(self._format_team_token_label(meta))
            item.setData(Qt.ItemDataRole.UserRole, token_id)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            bucket_list.addItem(item)

        for bucket_list in self._team_bucket_lists.values():
            rows = max(1, bucket_list.count())
            bucket_list.setFixedHeight(min(86, rows * 28 + 10))
        self._refresh_team_bucket_counts()

    def _format_team_token_label(self, token_meta: dict[str, Any]) -> str:
        token_name = str(token_meta.get("name", "Token"))
        hp = token_meta.get("hp")
        max_hp = token_meta.get("max_hp")
        participation = str(token_meta.get("combat_participation", "active")).strip().lower()
        participation_label = "Reserve" if participation == "reserve" else "Active"
        status = str(token_meta.get("status", "alive")).capitalize()
        return f"{token_name} · HP {hp}/{max_hp} · {participation_label} · {status}"

    def _team_colors_for_bucket(self, bucket_key: int) -> tuple[str, str]:
        if bucket_key == UNASSIGNED_TEAM_KEY:
            return (theme_tokens.BRASS_MID, theme_tokens.LEATHER_RAISED)
        return TEAM_PALETTE[(bucket_key - 1) % len(TEAM_PALETTE)]

    def _bucket_title(self, bucket_key: int, count: int, active_count: int = 0, reserve_count: int = 0) -> str:
        if bucket_key == UNASSIGNED_TEAM_KEY:
            return f"Unassigned · {count}"
        if count == 0:
            return f"Team {bucket_key} · 0"
        parts = []
        if active_count:
            parts.append(f"{active_count} active")
        if reserve_count:
            parts.append(f"{reserve_count} reserve")
        detail = " · ".join(parts) if parts else f"{count}"
        return f"Team {bucket_key} · {detail}"

    def _refresh_team_bucket_counts(self) -> None:
        for bucket_key in self._team_bucket_order:
            header = self._team_bucket_headers.get(bucket_key)
            bucket_list = self._team_bucket_lists.get(bucket_key)
            if header is None or bucket_list is None:
                continue
            active_count = 0
            reserve_count = 0
            for index in range(bucket_list.count()):
                item = bucket_list.item(index)
                token_id = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
                meta = self._team_token_meta_by_id.get(str(token_id), {})
                if str(meta.get("combat_participation", "active")).strip().lower() == "reserve":
                    reserve_count += 1
                else:
                    active_count += 1
            title = self._bucket_title(bucket_key, bucket_list.count(), active_count, reserve_count)
            header.setText(title)
            header.setAccessibleName(title)
        self._refresh_team_participation_buttons()

    def _refresh_team_participation_buttons(self) -> None:
        for team_id, button in self._team_participation_buttons.items():
            token_ids = [
                token_id
                for token_id, assigned_team_id in self._team_assignments_by_token_id.items()
                if assigned_team_id == team_id
            ]
            reserve_count = 0
            active_count = 0
            for token_id in token_ids:
                meta = self._team_token_meta_by_id.get(token_id, {})
                participation = str(meta.get("combat_participation", "active")).strip().lower()
                if participation == "reserve":
                    reserve_count += 1
                else:
                    active_count += 1
            button.setText("Set Active" if reserve_count > active_count else "Set Reserve")

    def _toggle_team_participation(self, team_id: int) -> None:
        button = self._team_participation_buttons.get(team_id)
        target = "active" if button and button.text() == "Set Active" else "reserve"
        if hasattr(self._battle_map_widget, "set_team_combat_participation"):
            self._battle_map_widget.set_team_combat_participation(team_id, target)
        self.refresh_from_source()

    def _handle_header_token_drop(self, token_id: str, bucket_key: int) -> None:
        if self._is_refreshing_teams_ui:
            return
        if token_id not in self._team_token_meta_by_id:
            return
        new_team: Optional[int] = None
        if bucket_key != UNASSIGNED_TEAM_KEY and 1 <= bucket_key <= self._team_count:
            new_team = bucket_key
        if self._team_assignments_by_token_id.get(token_id) == new_team:
            return
        self._team_assignments_by_token_id[token_id] = new_team
        self._is_refreshing_teams_ui = True
        try:
            self._populate_team_buckets_from_assignments()
        finally:
            self._is_refreshing_teams_ui = False
        self._is_dirty = True

    def _handle_team_bucket_drop(self) -> None:
        if self._is_refreshing_teams_ui:
            return
        sender_list = self.sender()
        destination_bucket_key = self._bucket_key_for_list(sender_list) if isinstance(sender_list, QListWidget) else None
        assignments, error_message = self._collect_team_assignments(destination_bucket_key=destination_bucket_key)
        if error_message:
            box = build_themed_message_box(
                self,
                "Team Assignment Error",
                error_message,
                icon=QMessageBox.Icon.Warning,
                buttons=QMessageBox.StandardButton.Ok,
                default_button=QMessageBox.StandardButton.Ok,
            )
            try:
                box.exec()
            finally:
                box.deleteLater()
            self._is_refreshing_teams_ui = True
            try:
                self._populate_team_buckets_from_assignments()
            finally:
                self._is_refreshing_teams_ui = False
            return
        if assignments is None:
            return
        self._team_assignments_by_token_id = assignments
        self._is_refreshing_teams_ui = True
        try:
            self._populate_team_buckets_from_assignments()
        finally:
            self._is_refreshing_teams_ui = False
        self._is_dirty = True

    def _auto_scroll_teams_while_dragging(self) -> None:
        viewport = self._teams_scroll.viewport()
        scrollbar = self._teams_scroll.verticalScrollBar()
        if viewport is None or scrollbar is None:
            return
        local_pos = viewport.mapFromGlobal(QCursor.pos())
        viewport_height = max(1, viewport.height())
        if viewport_height <= 0:
            return

        edge_threshold = 40
        scroll_step = 18
        if local_pos.y() <= edge_threshold:
            scrollbar.setValue(max(scrollbar.minimum(), scrollbar.value() - scroll_step))
        elif local_pos.y() >= viewport_height - edge_threshold:
            scrollbar.setValue(min(scrollbar.maximum(), scrollbar.value() + scroll_step))

    def _bucket_key_for_list(self, bucket_list_widget: QListWidget) -> Optional[int]:
        for bucket_key, candidate in self._team_bucket_lists.items():
            if candidate is bucket_list_widget:
                return bucket_key
        return None

    def _collect_team_assignments(
        self,
        destination_bucket_key: Optional[int] = None,
    ) -> tuple[Optional[dict[str, Optional[int]]], Optional[str]]:
        expected_token_ids: list[str] = []
        for row in range(self._table.rowCount()):
            name_item = self._table.item(row, 0)
            if name_item is None:
                continue
            token_id = name_item.data(Qt.ItemDataRole.UserRole)
            if isinstance(token_id, str) and token_id:
                expected_token_ids.append(token_id)

        assignments: dict[str, Optional[int]] = {token_id: None for token_id in expected_token_ids}
        seen_token_ids: set[str] = set()

        for bucket_key, bucket_list in self._team_bucket_lists.items():
            if self._team_count <= 0 and bucket_key != UNASSIGNED_TEAM_KEY:
                continue
            for index in range(bucket_list.count()):
                item = bucket_list.item(index)
                if item is None:
                    continue
                token_id = item.data(Qt.ItemDataRole.UserRole)
                if not isinstance(token_id, str) or not token_id:
                    return None, "One of the team entries is missing a token id. Refresh and try again."
                if token_id not in assignments:
                    return None, "Team entries do not match current token list. Click Refresh and try again."
                if token_id in seen_token_ids:
                    if destination_bucket_key is None:
                        return None, "A token appears in multiple team buckets. Refresh and try again."
                seen_token_ids.add(token_id)
                if bucket_key == UNASSIGNED_TEAM_KEY:
                    assignments[token_id] = None
                elif 1 <= bucket_key <= self._team_count:
                    assignments[token_id] = bucket_key
                else:
                    assignments[token_id] = None

        if destination_bucket_key is not None:
            destination_list = self._team_bucket_lists.get(destination_bucket_key)
            if destination_list is not None:
                for index in range(destination_list.count()):
                    item = destination_list.item(index)
                    if item is None:
                        continue
                    token_id = item.data(Qt.ItemDataRole.UserRole)
                    if not isinstance(token_id, str) or token_id not in assignments:
                        continue
                    if destination_bucket_key == UNASSIGNED_TEAM_KEY:
                        assignments[token_id] = None
                    elif 1 <= destination_bucket_key <= self._team_count:
                        assignments[token_id] = destination_bucket_key

        return assignments, None

    def _collect_initiative_values(self) -> tuple[Optional[dict[str, Optional[int]]], Optional[str]]:
        values_by_token_id: dict[str, Optional[int]] = {}
        for row in range(self._table.rowCount()):
            name_item = self._table.item(row, 0)
            init_item = self._table.item(row, 3)
            if name_item is None:
                continue
            token_id = name_item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(token_id, str) or not token_id:
                continue

            raw_text = ""
            if init_item is not None and init_item.text() is not None:
                raw_text = init_item.text().strip()
            if raw_text in ("", "—"):
                values_by_token_id[token_id] = None
                continue
            try:
                parsed = int(raw_text)
            except ValueError:
                token_name = name_item.text() if name_item.text() else "Token"
                return None, f"Invalid initiative for '{token_name}'. Use integers from -100 to 100."
            if parsed < -100 or parsed > 100:
                token_name = name_item.text() if name_item.text() else "Token"
                return None, f"Initiative for '{token_name}' must be between -100 and 100."
            values_by_token_id[token_id] = parsed
        return values_by_token_id, None

    def _show_message(self, title: str, text: str, icon: QMessageBox.Icon) -> None:
        box = build_themed_message_box(
            self,
            title,
            text,
            icon=icon,
            buttons=QMessageBox.StandardButton.Ok,
            default_button=QMessageBox.StandardButton.Ok,
        )
        try:
            box.exec()
        finally:
            box.deleteLater()

    def _apply_changes(self, show_success_message: bool = True) -> bool:
        team_assignments, team_error = self._collect_team_assignments()
        if team_error:
            self._show_message("Invalid Teams", team_error, QMessageBox.Icon.Warning)
            return False
        if team_assignments is None:
            return False

        values_by_token_id, error_message = self._collect_initiative_values()
        if error_message:
            self._show_message("Invalid Initiative", error_message, QMessageBox.Icon.Warning)
            return False
        if values_by_token_id is None:
            return False

        team_result = self._battle_map_widget.apply_team_assignments(self._team_count, team_assignments)
        result = self._battle_map_widget.apply_initiative_values(values_by_token_id, start_if_ready=True)
        manual_initiative_enabled = False
        if hasattr(self._battle_map_widget, "is_manual_control_enabled"):
            try:
                manual_initiative_enabled = bool(self._battle_map_widget.is_manual_control_enabled("initiative"))
            except Exception:
                manual_initiative_enabled = False
        missing_alive = result.get("missing_alive_tokens", []) if isinstance(result, dict) else []
        if (not manual_initiative_enabled) and isinstance(missing_alive, list) and missing_alive:
            missing_lines = "\n- ".join(str(name) for name in missing_alive)
            self._show_message(
                "Missing Initiative",
                f"Cannot start combat yet. Set initiative for:\n- {missing_lines}",
                QMessageBox.Icon.Warning,
            )
            self.refresh_from_source()
            return False

        self.refresh_from_source()
        if (
            show_success_message
            and isinstance(result, dict)
            and result.get("changed", False)
        ):
            self._show_message("Initiative Updated", "Initiative and turn order were updated.", QMessageBox.Icon.Information)
        elif (
            show_success_message
            and isinstance(team_result, dict)
            and team_result.get("changed", False)
        ):
            # Team-only changes apply silently by default; no modal to avoid extra noise.
            pass
        return True

    def _request_generate_token(self) -> None:
        dialog = build_themed_input_dialog(
            self,
            "Generate New Token",
            "How many tokens do you want to generate?",
            value=1,
            minimum=1,
            maximum=50,
            step=1,
        )
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            quantity = dialog.intValue()
        finally:
            dialog.deleteLater()
        self.generateTokenRequested.emit("New Combatant", quantity)
