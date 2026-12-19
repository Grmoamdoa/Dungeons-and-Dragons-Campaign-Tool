from __future__ import annotations

from typing import Any, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .theme import (
    EnamelButton,
    LeatherFrame,
    ParchmentCard,
    ScopeBadge,
    apply_v13_theme,
)
from .theme import tokens as theme_tokens


TOKEN_ID_ROLE = Qt.ItemDataRole.UserRole + 1


class _AoeCandidatesTable(QTableWidget):
    """Table that lets Space toggle the Hit? checkbox regardless of focused column."""

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and self.currentRow() >= 0:
            check_item = self.item(self.currentRow(), 0)
            if check_item is not None and (check_item.flags() & Qt.ItemFlag.ItemIsUserCheckable):
                next_state = (
                    Qt.CheckState.Unchecked
                    if check_item.checkState() == Qt.CheckState.Checked
                    else Qt.CheckState.Checked
                )
                check_item.setCheckState(next_state)
                event.accept()
                return
        super().keyPressEvent(event)


class AoeHitSelectionDialog(QDialog):
    def __init__(
        self,
        acting_token_name: str,
        origin_grid: tuple[int, int],
        candidates: list[dict[str, Any]],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.acting_token_name = acting_token_name
        self.origin_grid = origin_grid
        self.candidates = candidates

        self._setup_ui()
        self._populate_table()
        self._refresh_selection_summary()
        self._update_reorder_buttons()

    def _setup_ui(self) -> None:
        self.setWindowTitle("Select AOE Hits")
        self.setMinimumSize(680, 420)
        self.resize(760, 460)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(0)

        shell = LeatherFrame(self)
        outer.addWidget(shell)

        layout = QVBoxLayout(shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        card = ParchmentCard(title="Select AOE Hits", parent=shell)

        context_row = QHBoxLayout()
        context_row.setSpacing(8)
        self.context_label = QLabel(card)
        self.context_label.setWordWrap(True)
        self.context_label.setFont(theme_tokens.ui_font(12, tabular=True))
        self.context_label.setStyleSheet(
            f"QLabel {{ background-color: {theme_tokens.PARCHMENT_HEADER}; "
            f"color: {theme_tokens.INK_ON_PARCHMENT}; "
            f"border: 1px solid {theme_tokens.PARCHMENT_DIVIDER}; "
            "border-radius: 5px; padding: 6px 10px; font-weight: 600; }"
        )
        context_row.addWidget(self.context_label, 1)
        self._count_badge = ScopeBadge("0 targets selected", card, kind="authored")
        context_row.addWidget(self._count_badge)
        card.content_layout.addLayout(context_row)

        hint_label = QLabel(
            "Check each hit target (Space toggles the focused row). Use Move Up / Move Down to set resolution order.",
            card,
        )
        hint_label.setWordWrap(True)
        hint_label.setStyleSheet(f"QLabel {{ color: {theme_tokens.INK_MUTED_PARCHMENT}; background: transparent; }}")
        card.content_layout.addWidget(hint_label)

        self.table = _AoeCandidatesTable(0, 6, card)
        self.table.setHorizontalHeaderLabels(["Hit?", "Token", "Status", "AC", "HP", "Dist"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setHighlightSections(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setAccessibleName("AOE candidate targets")
        self.table.itemChanged.connect(self._refresh_selection_summary)
        self.table.currentCellChanged.connect(lambda *_args: self._update_reorder_buttons())
        self.table.itemSelectionChanged.connect(self._update_reorder_buttons)
        card.content_layout.addWidget(self.table, 1)
        layout.addWidget(card, 1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.move_up_button = EnamelButton("Move Up", shell, variant="secondary", icon_name="move-up")
        self.move_down_button = EnamelButton("Move Down", shell, variant="secondary", icon_name="move-down")
        self.cancel_button = EnamelButton("Cancel", shell, variant="secondary")
        self.confirm_button = EnamelButton("Confirm Hits", shell, variant="primary", icon_name="check")
        for button in (self.move_up_button, self.move_down_button, self.cancel_button, self.confirm_button):
            button.setAutoDefault(False)
            button.setDefault(False)

        self.move_up_button.clicked.connect(lambda: self._move_selected_row(-1))
        self.move_down_button.clicked.connect(lambda: self._move_selected_row(1))
        self.cancel_button.clicked.connect(self.reject)
        self.confirm_button.clicked.connect(self.accept)

        footer.addWidget(self.move_up_button)
        footer.addWidget(self.move_down_button)
        footer.addStretch(1)
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.confirm_button)
        layout.addLayout(footer)

        apply_v13_theme(self)

    def _make_readonly_item(self, text: str, *, align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft, tabular: bool = False) -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        item.setTextAlignment(int(align | Qt.AlignmentFlag.AlignVCenter))
        if tabular:
            item.setFont(theme_tokens.ui_font(12, tabular=True))
        return item

    def _format_distance(self, candidate: dict[str, Any]) -> str:
        if isinstance(candidate.get("distance_ft"), (int, float)):
            feet = float(candidate["distance_ft"])
            return f"{int(feet)} ft" if feet.is_integer() else f"{feet:.1f} ft"
        distance_val = candidate.get("distance")
        if isinstance(distance_val, (int, float)):
            return f"{float(distance_val):.2f} sq"
        return "?"

    def _populate_table(self) -> None:
        self.table.blockSignals(True)
        try:
            self.table.setRowCount(0)
            for candidate in self.candidates:
                row = self.table.rowCount()
                self.table.insertRow(row)

                check_item = QTableWidgetItem("")
                check_item.setFlags(
                    Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                    | Qt.ItemFlag.ItemIsUserCheckable
                )
                check_item.setCheckState(Qt.CheckState.Unchecked)
                check_item.setData(TOKEN_ID_ROLE, candidate.get("token_id"))
                self.table.setItem(row, 0, check_item)

                name_item = self._make_readonly_item(str(candidate.get("name", "Token")))
                name_item.setData(TOKEN_ID_ROLE, candidate.get("token_id"))
                self.table.setItem(row, 1, name_item)

                status_text = str(candidate.get("status", "unknown")).capitalize()
                self.table.setItem(row, 2, self._make_readonly_item(status_text))

                self.table.setItem(
                    row,
                    3,
                    self._make_readonly_item(
                        str(candidate.get("ac", "?")),
                        align=Qt.AlignmentFlag.AlignRight,
                        tabular=True,
                    ),
                )
                hp_text = f"{candidate.get('hp', '?')}/{candidate.get('max_hp', '?')}"
                self.table.setItem(
                    row,
                    4,
                    self._make_readonly_item(
                        hp_text,
                        align=Qt.AlignmentFlag.AlignRight,
                        tabular=True,
                    ),
                )
                self.table.setItem(
                    row,
                    5,
                    self._make_readonly_item(
                        self._format_distance(candidate),
                        align=Qt.AlignmentFlag.AlignRight,
                        tabular=True,
                    ),
                )
        finally:
            self.table.blockSignals(False)

        if self.table.rowCount() > 0:
            self.table.selectRow(0)
            self.table.setCurrentCell(0, 0)
            self.table.setFocus(Qt.FocusReason.OtherFocusReason)
        self.table.resizeColumnsToContents()

    def _refresh_selection_summary(self, *_args) -> None:
        count = len(self.get_selected_token_ids())
        noun = "target" if count == 1 else "targets"
        origin_x, origin_y = self.origin_grid
        self.context_label.setText(f"Actor: {self.acting_token_name}  ·  Origin: ({origin_x}, {origin_y})")
        self._count_badge.setText(f"{count} {noun} selected")
        self._count_badge.set_kind("success" if count > 0 else "authored")

    def _update_reorder_buttons(self) -> None:
        row = self.table.currentRow()
        row_count = self.table.rowCount()
        self.move_up_button.setEnabled(row > 0)
        self.move_down_button.setEnabled(0 <= row < row_count - 1)

    def _move_selected_row(self, offset: int) -> None:
        current_row = self.table.currentRow()
        if current_row < 0:
            return
        new_row = current_row + offset
        if not (0 <= new_row < self.table.rowCount()):
            return

        current_col = max(0, self.table.currentColumn())
        self.table.blockSignals(True)
        try:
            source_items = [self.table.takeItem(current_row, col) for col in range(self.table.columnCount())]
            target_items = [self.table.takeItem(new_row, col) for col in range(self.table.columnCount())]
            for col, item in enumerate(source_items):
                self.table.setItem(new_row, col, item)
            for col, item in enumerate(target_items):
                self.table.setItem(current_row, col, item)
        finally:
            self.table.blockSignals(False)
        self.table.selectRow(new_row)
        self.table.setCurrentCell(new_row, current_col)
        self._update_reorder_buttons()

    def get_selected_token_ids(self) -> list[str]:
        selected_ids: list[str] = []
        for row in range(self.table.rowCount()):
            check_item = self.table.item(row, 0)
            if check_item is None:
                continue
            if check_item.checkState() != Qt.CheckState.Checked:
                continue
            token_id = check_item.data(TOKEN_ID_ROLE)
            if isinstance(token_id, str) and token_id:
                selected_ids.append(token_id)
        return selected_ids
