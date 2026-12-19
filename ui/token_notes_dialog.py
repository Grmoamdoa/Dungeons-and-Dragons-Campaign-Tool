from __future__ import annotations

from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout

from .theme import (
    EnamelButton,
    LeatherFrame,
    ParchmentCard,
    ParchmentNoteEdit,
    ScopeBadge,
    apply_v13_theme,
)
from .theme.tokens import CONTROL_GAP
from .window_geometry import install_dialog_geometry_persistence


class TokenNotesDialog(QDialog):
    def __init__(self, notes: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Token Notes")
        self.setModal(True)
        self.resize(460, 320)
        install_dialog_geometry_persistence(self, "token_notes")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        shell = LeatherFrame(self)
        layout.addWidget(shell)
        shell_layout = QVBoxLayout(shell)
        shell_layout.setSpacing(CONTROL_GAP)
        card = ParchmentCard(
            "Token Notes", shell, header_widget=ScopeBadge("This Encounter Only", kind="encounter"),
            ruled=True,
        )
        shell_layout.addWidget(card, 1)

        self._initial_notes = notes if isinstance(notes, str) else ""
        self._notes_edit = ParchmentNoteEdit()
        self._notes_edit.setAccessibleName("Token Notes")
        self._notes_edit.setPlaceholderText("Add encounter-only DM notes for this token...")
        self._notes_edit.setPlainText(self._initial_notes)
        self._initial_editor_text = self._notes_edit.toPlainText()

        button_box = QDialogButtonBox(shell)
        cancel_button = EnamelButton("Cancel", variant="secondary")
        save_button = EnamelButton("Save Notes", variant="primary", icon_name="save")
        button_box.addButton(cancel_button, QDialogButtonBox.ButtonRole.RejectRole)
        button_box.addButton(save_button, QDialogButtonBox.ButtonRole.AcceptRole)
        save_button.setDefault(True)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)

        card.content_layout.addWidget(self._notes_edit)
        shell_layout.addWidget(button_box)
        apply_v13_theme(self, "mixed")

    def get_notes(self) -> str:
        current = self._notes_edit.toPlainText()
        if current == self._initial_editor_text:
            return self._initial_notes
        return current
