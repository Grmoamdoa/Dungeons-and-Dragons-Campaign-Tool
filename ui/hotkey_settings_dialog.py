from __future__ import annotations

from html import escape
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QKeySequenceEdit,
)

from .theme import EnamelButton, LeatherFrame, ParchmentCard, apply_v13_theme
from .theme.icons import svg_pixmap
from .theme.tokens import CONTROL_GAP, ERROR_FG
from .window_geometry import install_dialog_geometry_persistence


_PORTABLE = QKeySequence.SequenceFormat.PortableText
_NATIVE = QKeySequence.SequenceFormat.NativeText


def _portable_sequence(text: str) -> QKeySequence:
    return QKeySequence.fromString(text.strip(), _PORTABLE)


def shortcuts_conflict(seq_a: str, seq_b: str) -> bool:
    """Return True if two portable shortcuts are identical or one shadows the other as a prefix."""
    first = _portable_sequence(seq_a)
    second = _portable_sequence(seq_b)
    if first.isEmpty() or second.isEmpty():
        return False
    return (
        first.matches(second) != QKeySequence.SequenceMatch.NoMatch
        or second.matches(first) != QKeySequence.SequenceMatch.NoMatch
    )


def find_hotkey_conflict_message(
    pending_shortcuts: dict[str, str],
    reserved_shortcuts: dict[str, str],
    action_names: dict[str, str],
    action_order: list[str] | tuple[str, ...] | None = None,
) -> str:
    """Shared conflict validator checking exact duplicates and chord-prefix shadowing."""
    custom_owners: list[tuple[str, str]] = []
    ordered_ids = list(action_order) if action_order is not None else list(pending_shortcuts.keys())
    for action_id in ordered_ids:
        raw_shortcut = str(pending_shortcuts.get(action_id, "") or "")
        seq = _portable_sequence(raw_shortcut)
        shortcut_text = seq.toString(_PORTABLE)
        if not shortcut_text:
            continue
        native_text = seq.toString(_NATIVE)
        owner = action_names.get(action_id, action_id)
        for reserved_text, reserved_owner in reserved_shortcuts.items():
            if shortcuts_conflict(shortcut_text, reserved_text):
                reserved_native = _portable_sequence(reserved_text).toString(_NATIVE)
                if shortcut_text == reserved_text:
                    return f"{native_text} is already reserved by {reserved_owner}."
                return f"{native_text} conflicts with {reserved_native} ({reserved_owner})."
        for prev_text, prev_owner in custom_owners:
            if shortcuts_conflict(shortcut_text, prev_text):
                prev_native = _portable_sequence(prev_text).toString(_NATIVE)
                if shortcut_text == prev_text:
                    return f"{native_text} is assigned to both {prev_owner} and {owner}."
                return f"{native_text} ({owner}) conflicts with {prev_native} ({prev_owner})."
        custom_owners.append((shortcut_text, owner))
    return ""


class HotkeySettingsDialog(QDialog):
    def __init__(
        self,
        entries: list[dict[str, Any]],
        reserved_shortcuts: dict[str, str],
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Hotkey Settings")
        self.resize(720, 520)
        install_dialog_geometry_persistence(self, "hotkey_settings")
        self._entries = list(entries)
        self._reserved_shortcuts = {
            _portable_sequence(text).toString(_PORTABLE): owner
            for text, owner in reserved_shortcuts.items()
        }
        self._pending_shortcuts: dict[str, str] = {
            str(entry.get("id", "")): _portable_sequence(
                str(entry.get("custom_shortcut", "") or "")
            ).toString(_PORTABLE)
            for entry in self._entries
        }
        self._is_loading_sequence = False

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        shell = LeatherFrame(self)
        outer_layout.addWidget(shell)
        shell_layout = QVBoxLayout(shell)
        shell_layout.setSpacing(CONTROL_GAP)
        card = ParchmentCard("Hotkey Settings", shell)
        shell_layout.addWidget(card, 1)
        layout = card.content_layout
        intro_label = QLabel(
            "Set optional hotkeys for menu commands. Standard shortcuts remain available."
        )
        intro_label.setWordWrap(True)
        intro_label.setProperty("themeMuted", True)
        layout.addWidget(intro_label)

        self._table = QTableWidget(len(self._entries), 4, self)
        self._table.setHorizontalHeaderLabels(["Menu", "Command", "Built-in", "Hotkey"])
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        self._table.verticalHeader().setVisible(False)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self._table, 1)

        editor_row = QHBoxLayout()
        editor_label = QLabel("Selected hotkey:")
        editor_row.addWidget(editor_label)
        self._shortcut_editor = QKeySequenceEdit(self)
        self._shortcut_editor.setClearButtonEnabled(True)
        editor_label.setBuddy(self._shortcut_editor)
        editor_row.addWidget(self._shortcut_editor, 1)
        self._clear_button = EnamelButton("Clear Selected", variant="secondary")
        editor_row.addWidget(self._clear_button)
        layout.addLayout(editor_row)

        self._validation_banner = QLabel()
        self._validation_banner.setProperty("themeError", True)
        self._validation_banner.setTextFormat(Qt.TextFormat.RichText)
        self._validation_banner.setResourceProvider(
            lambda url: svg_pixmap("warning-triangle", 16, ERROR_FG, self.devicePixelRatioF())
            if url.toString() == "warning" else None
        )
        self._validation_banner.setWordWrap(True)
        self._validation_banner.hide()
        layout.addWidget(self._validation_banner)

        self._button_box = QDialogButtonBox(shell)
        self._cancel_button = EnamelButton("Cancel", variant="secondary")
        self._save_button = EnamelButton("Save", variant="primary", icon_name="check")
        self._button_box.addButton(self._cancel_button, QDialogButtonBox.ButtonRole.RejectRole)
        self._button_box.addButton(self._save_button, QDialogButtonBox.ButtonRole.AcceptRole)
        self._save_button.setDefault(True)
        shell_layout.addWidget(self._button_box)
        apply_v13_theme(self, "mixed")

        self._populate_table()
        self._table.itemSelectionChanged.connect(self._handle_selection_changed)
        self._shortcut_editor.keySequenceChanged.connect(self._handle_shortcut_changed)
        self._clear_button.clicked.connect(self._clear_selected_shortcut)
        self._button_box.accepted.connect(self.accept)
        self._button_box.rejected.connect(self.reject)

        if self._entries:
            self._table.selectRow(0)
        self._refresh_validation()

    def get_shortcuts(self) -> dict[str, str]:
        return dict(self._pending_shortcuts)

    def _populate_table(self) -> None:
        for row, entry in enumerate(self._entries):
            action_id = str(entry.get("id", ""))
            self._set_readonly_item(row, 0, str(entry.get("menu", "")))
            self._set_readonly_item(row, 1, str(entry.get("command", "")))
            builtins = entry.get("builtin_shortcuts", ())
            if isinstance(builtins, str):
                builtins = QKeySequence.listFromString(builtins, _PORTABLE)
            builtin_text = "; ".join(sequence.toString(_NATIVE) for sequence in builtins
                                     if not sequence.isEmpty())
            custom_text = _portable_sequence(self._pending_shortcuts.get(action_id, "")).toString(_NATIVE)
            self._set_readonly_item(row, 2, builtin_text or "-")
            self._set_readonly_item(row, 3, custom_text or "-")

    def _set_readonly_item(self, row: int, column: int, text: str) -> None:
        item = QTableWidgetItem(text)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self._table.setItem(row, column, item)

    def _selected_entry(self) -> dict[str, Any] | None:
        selected_rows = self._table.selectionModel().selectedRows()
        if not selected_rows:
            return None
        row = selected_rows[0].row()
        if row < 0 or row >= len(self._entries):
            return None
        return self._entries[row]

    def _selected_row(self) -> int:
        selected_rows = self._table.selectionModel().selectedRows()
        if not selected_rows:
            return -1
        return selected_rows[0].row()

    def _handle_selection_changed(self) -> None:
        entry = self._selected_entry()
        if not entry:
            return
        action_id = str(entry.get("id", ""))
        shortcut_text = self._pending_shortcuts.get(action_id, "")
        self._is_loading_sequence = True
        self._shortcut_editor.setKeySequence(_portable_sequence(shortcut_text))
        self._is_loading_sequence = False

    def _handle_shortcut_changed(self, sequence: QKeySequence) -> None:
        if self._is_loading_sequence:
            return
        entry = self._selected_entry()
        if not entry:
            return
        action_id = str(entry.get("id", ""))
        shortcut_text = sequence.toString(_PORTABLE)
        self._pending_shortcuts[action_id] = shortcut_text
        row = self._selected_row()
        if row >= 0:
            self._set_readonly_item(row, 3, sequence.toString(_NATIVE) or "-")
        self._refresh_validation()

    def _clear_selected_shortcut(self) -> None:
        entry = self._selected_entry()
        if not entry:
            return
        action_id = str(entry.get("id", ""))
        self._pending_shortcuts[action_id] = ""
        row = self._selected_row()
        if row >= 0:
            self._set_readonly_item(row, 3, "-")
        self._is_loading_sequence = True
        self._shortcut_editor.clear()
        self._is_loading_sequence = False
        self._refresh_validation()

    def accept(self) -> None:
        if self._refresh_validation():
            return
        super().accept()

    def _refresh_validation(self) -> str:
        message = self._find_conflict_message()
        self._save_button.setEnabled(not message)
        self._validation_banner.setVisible(bool(message))
        self._validation_banner.setAccessibleName(message)
        self._validation_banner.setText(f'<img src="warning" width="16" height="16"> '
                                        f'{escape(message)}' if message else "")
        return message

    def _find_conflict_message(self) -> str:
        action_names = {
            str(entry.get("id", "")): f"{entry.get('menu', '')} -> {entry.get('command', '')}"
            for entry in self._entries
        }
        return find_hotkey_conflict_message(
            self._pending_shortcuts,
            self._reserved_shortcuts,
            action_names,
            [str(entry.get("id", "")) for entry in self._entries],
        )
