"""Live controls for choosing which encounter rules use manual handling."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
)

from .theme import (
    BrassCheckBox,
    BrassToggleSwitch,
    EnamelButton,
    LeatherFrame,
    RivetedPlateCard,
    ScopeBadge,
    apply_v13_theme,
)
from .theme import tokens as theme_tokens
from .window_geometry import install_dialog_geometry_persistence


# Keep these identifiers independent from presentation text so the encounter
# model can persist a compact, stable settings mapping.
MANUAL_CONTROL_FEATURES: tuple[tuple[str, str, str], ...] = (
    (
        "initiative",
        "Initiative requirements",
        "Allow combat to begin without every eligible token having an initiative value.",
    ),
    (
        "turn_enforcement",
        "Turn enforcement",
        "Allow movement and actions outside the active token's turn.",
    ),
    (
        "movement_rules",
        "Movement rules",
        "Ignore speed limits and use unrestricted valid map destinations.",
    ),
    (
        "action_restrictions",
        "Action restrictions",
        "Ignore status, incapacitation, and reaction-availability restrictions.",
    ),
    (
        "combat_automations",
        "Combat automations",
        "Pause automated opportunity attacks, duration ticks, reaction resets, and combat-end handling.",
    ),
)


class ManualControlsDialog(QDialog):
    """A non-modal, immediately-applied editor for per-feature manual controls.

    ``on_feature_toggled`` is called as ``(feature_id, enabled)`` for every
    user change. The dialog owns no encounter state; callers can use
    :meth:`set_controls_state` whenever that state changes elsewhere.
    """

    def __init__(
        self,
        feature_states: Mapping[str, bool],
        full_manual_enabled: bool,
        on_feature_toggled: Callable[[str, bool], None],
        parent=None,
        *,
        on_full_manual_toggled: Optional[Callable[[bool], None]] = None,
    ) -> None:
        super().__init__(parent)
        self._on_feature_toggled = on_feature_toggled
        self._on_full_manual_toggled = on_full_manual_toggled
        self._feature_checkboxes: dict[str, BrassCheckBox] = {}
        self._full_manual_enabled = False
        self._updating_controls = False

        self.setWindowTitle("Manual Controls")
        self.setModal(False)
        self.setWindowFlag(Qt.WindowType.Tool, True)
        self.setMinimumSize(480, 340)
        self.resize(560, 390)
        install_dialog_geometry_persistence(self, "manual_controls")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(0)

        shell = LeatherFrame(self)
        outer.addWidget(shell)

        layout = QVBoxLayout(shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        header_row = QHBoxLayout()
        header_row.setSpacing(10)
        self._scope_badge = ScopeBadge("Immediate · This Encounter", shell, kind="encounter")
        header_row.addWidget(self._scope_badge)
        header_row.addStretch(1)

        self._full_manual_switch: Optional[BrassToggleSwitch] = None
        if self._on_full_manual_toggled is not None:
            self._full_manual_switch = BrassToggleSwitch("Full Manual", shell, checked=False, surface="dark")
            self._full_manual_switch.setToolTip(
                "Override all five manual rule groups at once while preserving individual preferences."
            )
            self._full_manual_switch.toggled.connect(self._handle_full_manual_toggled)
            header_row.addWidget(self._full_manual_switch)
        layout.addLayout(header_row)

        self._status_label = QLabel(shell)
        self._status_label.setWordWrap(True)
        self._status_label.setFont(theme_tokens.ui_font(12))
        layout.addWidget(self._status_label)

        card = RivetedPlateCard(title="Manual Rule Controls", parent=shell)
        card.content_layout.setContentsMargins(20, 16, 26, 24)
        intro = QLabel(
            "Choose which combat rules to handle manually during this encounter. "
            "Changes apply immediately and save with the encounter.",
            card,
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(f"QLabel {{ color: {theme_tokens.INK_MUTED_DARK}; background: transparent; }}")
        card.content_layout.addWidget(intro)

        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(8)
        for index, (feature_id, label, description) in enumerate(MANUAL_CONTROL_FEATURES):
            checkbox = BrassCheckBox(label, card, surface="dark")
            checkbox.setToolTip(description)
            checkbox.setAccessibleDescription(description)
            checkbox.toggled.connect(
                lambda checked, control_id=feature_id: self._handle_feature_toggled(control_id, checked)
            )
            row = index // 2
            col = index % 2
            grid.addWidget(checkbox, row, col)
            self._feature_checkboxes[feature_id] = checkbox
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        card.content_layout.addLayout(grid)
        card.content_layout.addStretch(1)
        layout.addWidget(card, 1)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        self._close_button = EnamelButton("Close", shell, variant="secondary")
        self._close_button.setAutoDefault(False)
        self._close_button.setDefault(False)
        self._close_button.clicked.connect(self.close)
        button_row.addWidget(self._close_button)
        layout.addLayout(button_row)

        apply_v13_theme(self)
        self.set_controls_state(feature_states, full_manual_enabled)

    def set_controls_state(
        self,
        feature_states: Mapping[str, bool],
        full_manual_enabled: bool,
    ) -> None:
        """Synchronize the dialog without reapplying callbacks."""
        self._updating_controls = True
        try:
            self._full_manual_enabled = bool(full_manual_enabled)
            if self._full_manual_switch is not None:
                self._full_manual_switch.blockSignals(True)
                self._full_manual_switch.setChecked(self._full_manual_enabled)
                self._full_manual_switch.blockSignals(False)
            for feature_id, checkbox in self._feature_checkboxes.items():
                checkbox.blockSignals(True)
                checkbox.setChecked(bool(feature_states.get(feature_id, False)))
                checkbox.blockSignals(False)
                checkbox.setEnabled(not self._full_manual_enabled)
        finally:
            self._updating_controls = False
        self._update_status_text()

    def set_full_manual_enabled(self, enabled: bool) -> None:
        """Update the master-mode presentation while preserving selections."""
        self.set_controls_state(self.feature_states(), enabled)

    def feature_states(self) -> dict[str, bool]:
        """Return the currently displayed choices, primarily for callers syncing UI."""
        return {
            feature_id: checkbox.isChecked()
            for feature_id, checkbox in self._feature_checkboxes.items()
        }

    def _handle_full_manual_toggled(self, enabled: bool) -> None:
        if self._updating_controls or self._on_full_manual_toggled is None:
            return
        self._on_full_manual_toggled(bool(enabled))
        self.set_full_manual_enabled(bool(enabled))

    def _handle_feature_toggled(self, feature_id: str, enabled: bool) -> None:
        if self._updating_controls:
            return
        self._on_feature_toggled(feature_id, bool(enabled))
        self._update_status_text()

    def _update_status_text(self) -> None:
        if self._full_manual_enabled:
            self._status_label.setText(
                "Full Manual is ON — all five rule groups are temporarily overridden. "
                "Turn Full Manual off to tailor individual rules; saved preferences are preserved."
            )
            self._status_label.setStyleSheet(
                f"QLabel {{ background-color: {theme_tokens.AMBER_OVERRIDE.default[0]}; "
                f"color: {theme_tokens.INK_ON_PARCHMENT}; "
                f"border: 1px solid {theme_tokens.BRASS_DARK}; "
                "border-radius: 6px; padding: 7px 10px; font-weight: 600; }"
            )
            return

        enabled_count = sum(1 for enabled in self.feature_states().values() if enabled)
        total_count = len(self._feature_checkboxes)
        if enabled_count:
            self._status_label.setText(
                f"Custom manual overrides active for {enabled_count} of {total_count} rule groups."
            )
        else:
            self._status_label.setText("All listed rule groups are currently handled automatically.")
        self._status_label.setStyleSheet(
            f"QLabel {{ background-color: {theme_tokens.LEATHER_RAISED}; "
            f"color: {theme_tokens.INK_ON_DARK}; "
            f"border: 1px solid {theme_tokens.BRASS_DARK}; "
            "border-radius: 6px; padding: 7px 10px; }"
        )
