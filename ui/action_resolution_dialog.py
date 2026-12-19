# ui/action_resolution_dialog.py
from __future__ import annotations

from typing import Dict, List, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .theme import (
    EnamelButton,
    LeatherFrame,
    ParchmentCard,
    ScopeBadge,
    SegmentedToggleGroup,
    apply_v13_theme,
)
from .theme import tokens as theme_tokens

PREDEFINED_CONDITIONS = [
    "Blinded", "Charmed", "Deafened", "Frightened", "Grappled",
    "Incapacitated", "Invisible", "Paralyzed", "Petrified", "Poisoned",
    "Prone", "Restrained", "Stunned", "Unconscious",
]


LEGACY_ACTION_CATEGORY_MAP = {
    "Melee Attack": "Single Target Attack",
    "Ranged Attack": "Single Target Attack",
    "Spell/Ability Effect": "Single Target Attack",
}


class ActionResolutionDialog(QDialog):
    def __init__(
        self,
        acting_token_name: str,
        target_token_name: Optional[str],
        action_category: str,
        predefined_conditions: List[str] = PREDEFINED_CONDITIONS,
        mode: str = "default",
        parent: Optional[QWidget] = None,
        default_resolution_mode: Optional[str] = None,
        sequence_context_text: Optional[str] = None,
    ):
        super().__init__(parent)

        self.acting_token_name = acting_token_name
        self.target_token_name = target_token_name
        self.original_action_category = str(action_category or "")
        self.action_category = self._normalize_action_category(self.original_action_category)
        self.mode = mode
        self.predefined_conditions = list(predefined_conditions)
        self.sequence_context_text = sequence_context_text
        self.default_resolution_mode = self._normalize_resolution_mode(
            default_resolution_mode or self._infer_default_resolution_mode(self.original_action_category)
        )
        self._condition_duration_controls: Dict[str, Dict[str, QWidget]] = {}
        self._condition_duration_drafts: Dict[str, Dict[str, object]] = {}

        self._setup_ui()
        self._configure_ui_for_mode_and_target()

    @staticmethod
    def _normalize_action_category(action_category: str) -> str:
        if action_category == "Log Custom Action":
            return "Log Custom Action"
        mapped = LEGACY_ACTION_CATEGORY_MAP.get(action_category)
        if mapped:
            return mapped
        if action_category in {"Single Target Attack", "AOE Attack"}:
            return action_category
        return action_category or "Single Target Attack"

    @staticmethod
    def _infer_default_resolution_mode(action_category: str) -> str:
        if action_category in {"Melee Attack", "Ranged Attack"}:
            return "attack"
        if action_category == "Spell/Ability Effect":
            return "effect"
        return "attack"

    @staticmethod
    def _normalize_resolution_mode(value: Optional[str]) -> str:
        if str(value).strip().lower() == "effect":
            return "effect"
        return "attack"

    def _setup_ui(self):
        self.setWindowTitle("Resolve Action")
        self.setMinimumSize(640, 520 if self.mode != "log_only" else 310)
        self.resize(740, 620 if self.mode != "log_only" else 340)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(0)

        shell = LeatherFrame(self)
        outer.addWidget(shell)

        main_layout = QVBoxLayout(shell)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(10)

        self._card = ParchmentCard(title="Resolve Action", parent=shell)
        card_layout = self._card.content_layout
        card_layout.setSpacing(6)

        context_row = QHBoxLayout()
        context_row.setSpacing(8)
        self.context_label = QLabel(self._card)
        self.context_label.setWordWrap(True)
        self.context_label.setFont(theme_tokens.ui_font(12))
        self.context_label.setStyleSheet(
            f"QLabel {{ background-color: {theme_tokens.PARCHMENT_HEADER}; "
            f"color: {theme_tokens.INK_ON_PARCHMENT}; "
            f"border: 1px solid {theme_tokens.PARCHMENT_DIVIDER}; "
            "border-radius: 5px; padding: 6px 10px; font-weight: 600; }"
        )
        context_row.addWidget(self.context_label, 1)

        self.sequence_context_label = ScopeBadge("", self._card, kind="session")
        self.sequence_context_label.setVisible(False)
        context_row.addWidget(self.sequence_context_label)
        card_layout.addLayout(context_row)

        name_row = QHBoxLayout()
        name_row.setContentsMargins(0, 0, 0, 0)
        name_row.setSpacing(10)
        name_label = QLabel("Specific Action Name:", self._card)
        self.specific_action_name_edit = QLineEdit(self._card)
        self.specific_action_name_edit.setPlaceholderText("e.g., Longsword, Fireball (optional)")
        self.specific_action_name_edit.setAccessibleName("Specific Action Name")
        name_row.addWidget(name_label)
        name_row.addWidget(self.specific_action_name_edit, 1)
        card_layout.addLayout(name_row)

        # Resolution Mode (Attack / Effect)
        self.resolution_mode_group_box = QWidget(self._card)
        mode_row = QHBoxLayout(self.resolution_mode_group_box)
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_row.setSpacing(10)
        mode_label = QLabel("Mode:", self.resolution_mode_group_box)
        mode_label.setMinimumWidth(68)
        self.resolution_mode_segments = SegmentedToggleGroup(["Attack", "Effect"], self.resolution_mode_group_box, surface="light")
        self.resolution_mode_segments.setAccessibleName("Resolution Mode")
        self.resolution_mode_attack_radio = self.resolution_mode_segments.buttons[0]
        self.resolution_mode_effect_radio = self.resolution_mode_segments.buttons[1]
        mode_row.addWidget(mode_label)
        mode_row.addWidget(self.resolution_mode_segments, 1)
        card_layout.addWidget(self.resolution_mode_group_box)

        # Outcome segments (mode-dependent)
        self.outcome_group_box = QWidget(self._card)
        outcome_row = QHBoxLayout(self.outcome_group_box)
        outcome_row.setContentsMargins(0, 0, 0, 0)
        outcome_row.setSpacing(10)
        outcome_label = QLabel("Outcome:", self.outcome_group_box)
        outcome_label.setMinimumWidth(68)
        self.attack_outcome_segments = SegmentedToggleGroup(
            ["Miss", "Hit", "Critical Hit"], self.outcome_group_box, surface="light", current=1
        )
        self.attack_outcome_segments.setAccessibleName("Attack Outcome")
        self.outcome_miss_radio = self.attack_outcome_segments.buttons[0]
        self.outcome_hit_radio = self.attack_outcome_segments.buttons[1]
        self.outcome_crit_radio = self.attack_outcome_segments.buttons[2]

        self.effect_outcome_segments = SegmentedToggleGroup(
            ["No Effect / Target Saved", "Effect Applied"], self.outcome_group_box, surface="light", current=1
        )
        self.effect_outcome_segments.setAccessibleName("Effect Outcome")
        self.outcome_no_effect_radio = self.effect_outcome_segments.buttons[0]
        self.outcome_effect_applied_radio = self.effect_outcome_segments.buttons[1]

        outcome_row.addWidget(outcome_label)
        outcome_row.addWidget(self.attack_outcome_segments, 1)
        outcome_row.addWidget(self.effect_outcome_segments, 1)
        card_layout.addWidget(self.outcome_group_box)

        # Paired Damage & Healing row
        self.damage_healing_group_box = QWidget(self._card)
        numbers_row = QHBoxLayout(self.damage_healing_group_box)
        numbers_row.setContentsMargins(0, 0, 0, 0)
        numbers_row.setSpacing(16)

        damage_label = QLabel("Damage Dealt:", self.damage_healing_group_box)
        self.damage_spinbox = QSpinBox(self.damage_healing_group_box)
        self.damage_spinbox.setRange(0, 999)
        self.damage_spinbox.setValue(0)
        self.damage_spinbox.setFont(theme_tokens.ui_font(12, tabular=True))
        self.damage_spinbox.setAccessibleName("Damage Dealt")

        healing_label = QLabel("Healing Done:", self.damage_healing_group_box)
        self.healing_spinbox = QSpinBox(self.damage_healing_group_box)
        self.healing_spinbox.setRange(0, 999)
        self.healing_spinbox.setValue(0)
        self.healing_spinbox.setFont(theme_tokens.ui_font(12, tabular=True))
        self.healing_spinbox.setAccessibleName("Healing Done")

        numbers_row.addWidget(damage_label)
        numbers_row.addWidget(self.damage_spinbox, 1)
        numbers_row.addWidget(healing_label)
        numbers_row.addWidget(self.healing_spinbox, 1)
        card_layout.addWidget(self.damage_healing_group_box)

        # Side-by-side Conditions & Condition Durations
        self.conditions_group_box = QWidget(self._card)
        conditions_split = QHBoxLayout(self.conditions_group_box)
        conditions_split.setContentsMargins(0, 0, 0, 0)
        conditions_split.setSpacing(12)

        left_col = QVBoxLayout()
        left_col.setContentsMargins(0, 0, 0, 0)
        left_col.setSpacing(4)
        cond_header = QLabel("Conditions", self.conditions_group_box)
        cond_header.setStyleSheet(
            f"QLabel {{ color: {theme_tokens.INK_ON_PARCHMENT}; font-weight: 600; background: transparent; }}"
        )
        left_col.addWidget(cond_header)

        self.conditions_list_widget = QListWidget(self.conditions_group_box)
        self.conditions_list_widget.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.conditions_list_widget.setAccessibleName("Apply Conditions")
        for condition_name in self.predefined_conditions:
            item = QListWidgetItem(condition_name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.conditions_list_widget.addItem(item)
        self.conditions_list_widget.setStyleSheet(
            f"QListWidget {{ background: {theme_tokens.PARCHMENT_INPUT}; "
            f"border: 1px solid {theme_tokens.PARCHMENT_DIVIDER}; border-radius: 5px; padding: 2px; }}"
        )
        self.conditions_list_widget.setMinimumHeight(48)
        left_col.addWidget(self.conditions_list_widget, 1)
        conditions_split.addLayout(left_col, 2)

        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(4)
        dur_header = QLabel("Condition Durations", self.conditions_group_box)
        dur_header.setStyleSheet(
            f"QLabel {{ color: {theme_tokens.INK_ON_PARCHMENT}; font-weight: 600; background: transparent; }}"
        )
        right_col.addWidget(dur_header)

        self.condition_durations_group_box = QFrame(self.conditions_group_box)
        self.condition_durations_group_box.setProperty("surface", "light")
        self.condition_durations_group_box.setStyleSheet(
            f"QFrame {{ background-color: {theme_tokens.PARCHMENT_INPUT}; "
            f"border: 1px solid {theme_tokens.PARCHMENT_DIVIDER}; border-radius: 5px; }}"
        )
        dur_outer = QVBoxLayout(self.condition_durations_group_box)
        dur_outer.setContentsMargins(4, 4, 4, 4)
        dur_outer.setSpacing(0)

        self._durations_scroll = QScrollArea(self.condition_durations_group_box)
        self._durations_scroll.setWidgetResizable(True)
        self._durations_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._durations_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._durations_scroll.setMinimumHeight(40)
        self._durations_scroll.viewport().setAutoFillBackground(False)
        self._durations_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        self._durations_container = QWidget(self._durations_scroll)
        self._durations_container.setProperty("surface", "light")
        self._durations_container.setStyleSheet("background: transparent;")
        self.condition_durations_layout = QVBoxLayout(self._durations_container)
        self.condition_durations_layout.setContentsMargins(4, 4, 4, 4)
        self.condition_durations_layout.setSpacing(6)
        self.condition_durations_placeholder = QLabel(
            "Select one or more conditions to configure durations (0 rounds = Indefinite).",
            self._durations_container,
        )
        self.condition_durations_placeholder.setWordWrap(True)
        self.condition_durations_placeholder.setStyleSheet(
            f"QLabel {{ color: {theme_tokens.INK_MUTED_PARCHMENT}; background: transparent; border: none; }}"
        )
        self.condition_durations_layout.addWidget(self.condition_durations_placeholder)
        self.condition_durations_layout.addStretch(1)
        self._durations_scroll.setWidget(self._durations_container)
        dur_outer.addWidget(self._durations_scroll)

        right_col.addWidget(self.condition_durations_group_box, 1)
        conditions_split.addLayout(right_col, 3)
        card_layout.addWidget(self.conditions_group_box, 1)

        # DM Notes
        self.notes_group_box = QWidget(self._card)
        notes_layout = QVBoxLayout(self.notes_group_box)
        notes_layout.setContentsMargins(0, 0, 0, 0)
        notes_layout.setSpacing(4)
        notes_label = QLabel("DM Notes (for log):", self.notes_group_box)
        notes_label.setStyleSheet(
            f"QLabel {{ color: {theme_tokens.INK_ON_PARCHMENT}; font-weight: 600; background: transparent; }}"
        )
        self.notes_edit = QTextEdit(self.notes_group_box)
        self.notes_edit.setPlaceholderText("Any additional details for the event log...")
        self.notes_edit.setTabChangesFocus(True)
        self.notes_edit.setMinimumHeight(40)
        self.notes_edit.setMaximumHeight(76)
        self.notes_edit.setAccessibleName("DM Notes")
        notes_layout.addWidget(notes_label)
        notes_layout.addWidget(self.notes_edit)
        card_layout.addWidget(self.notes_group_box)

        main_layout.addWidget(self._card, 1)

        footer = QHBoxLayout()
        footer.setSpacing(10)
        footer.addStretch(1)
        self.cancel_button = EnamelButton("Cancel", shell, variant="secondary")
        self.apply_button = EnamelButton(
            "Log Action" if self.mode == "log_only" else "Apply Result",
            shell,
            variant="primary",
            icon_name="check",
        )
        self.cancel_button.setAutoDefault(False)
        self.cancel_button.setDefault(False)
        self.apply_button.setAutoDefault(False)
        self.apply_button.setDefault(False)
        self.cancel_button.clicked.connect(self.reject)
        self.apply_button.clicked.connect(self.accept)
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.apply_button)
        main_layout.addLayout(footer)

        self.resolution_mode_attack_radio.toggled.connect(self._update_outcome_ui_for_resolution_mode)
        self.resolution_mode_effect_radio.toggled.connect(self._update_outcome_ui_for_resolution_mode)
        self.outcome_miss_radio.toggled.connect(self._update_damage_healing_enable_state)
        self.outcome_hit_radio.toggled.connect(self._update_damage_healing_enable_state)
        self.outcome_crit_radio.toggled.connect(self._update_damage_healing_enable_state)
        self.outcome_no_effect_radio.toggled.connect(self._update_damage_healing_enable_state)
        self.outcome_effect_applied_radio.toggled.connect(self._update_damage_healing_enable_state)
        self.conditions_list_widget.itemChanged.connect(self._rebuild_condition_duration_controls)

        apply_v13_theme(self)

    def _configure_ui_for_mode_and_target(self):
        if self.target_token_name:
            self.context_label.setText(
                f"{self.acting_token_name} → {self.target_token_name}  ·  {self.action_category}"
            )
        else:
            self.context_label.setText(f"{self.acting_token_name}  ·  {self.action_category}")

        if self.sequence_context_text:
            self.sequence_context_label.setText(self.sequence_context_text)
            self.sequence_context_label.setVisible(True)

        if self.mode == "log_only":
            if self.original_action_category == "Ready Action":
                self.setWindowTitle("Ready Action")
                self._card.title_label.setText("Ready Action")
                self.context_label.setText(f"Log ready action for {self.acting_token_name}")
                self.specific_action_name_edit.setPlaceholderText("Describe the readied action...")
            else:
                self.setWindowTitle("Log Custom Action")
                self._card.title_label.setText("Log Custom Action")
                self.context_label.setText(f"Log custom action for {self.acting_token_name}")
                self.specific_action_name_edit.setPlaceholderText("Describe the custom action...")
            self.sequence_context_label.setVisible(False)
            self.resolution_mode_group_box.setVisible(False)
            self.outcome_group_box.setVisible(False)
            self.damage_healing_group_box.setVisible(False)
            self.conditions_group_box.setVisible(False)
            return

        if self.default_resolution_mode == "effect":
            self.resolution_mode_segments.setCurrentIndex(1)
        else:
            self.resolution_mode_segments.setCurrentIndex(0)

        self._update_outcome_ui_for_resolution_mode()
        self._update_damage_healing_enable_state()
        self._rebuild_condition_duration_controls()

    def _selected_condition_names(self) -> List[str]:
        selected: List[str] = []
        for i in range(self.conditions_list_widget.count()):
            item = self.conditions_list_widget.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                selected.append(item.text())
        return selected

    def _capture_condition_duration_values(self) -> Dict[str, Dict[str, object]]:
        values: Dict[str, Dict[str, object]] = {}
        for condition_name, controls in self._condition_duration_controls.items():
            rounds_widget = controls.get("rounds")
            anchor_widget = controls.get("anchor")
            phase_widget = controls.get("phase")
            if not isinstance(rounds_widget, QSpinBox):
                continue
            anchor_value = "target"
            if isinstance(anchor_widget, QComboBox):
                anchor_value = str(anchor_widget.currentData() or anchor_widget.currentText()).strip().lower() or "target"
            phase_value = "end"
            if isinstance(phase_widget, QComboBox):
                phase_value = str(phase_widget.currentData() or phase_widget.currentText()).strip().lower() or "end"
            config = {
                "duration_rounds": int(rounds_widget.value()),
                "tick_anchor": "actor" if anchor_value == "actor" else "target",
                "tick_phase": "start" if phase_value == "start" else "end",
            }
            values[condition_name] = config
            self._condition_duration_drafts[condition_name] = dict(config)
        return values

    def _rebuild_condition_duration_controls(self):
        selected_conditions = self._selected_condition_names()
        self._capture_condition_duration_values()

        while self.condition_durations_layout.count():
            item = self.condition_durations_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()

        self._condition_duration_controls = {}
        if not selected_conditions:
            placeholder = QLabel(
                "Select one or more conditions to configure durations (0 rounds = Indefinite).",
                self._durations_container,
            )
            placeholder.setWordWrap(True)
            placeholder.setStyleSheet(
                f"QLabel {{ color: {theme_tokens.INK_MUTED_PARCHMENT}; background: transparent; border: none; }}"
            )
            self.condition_durations_layout.addWidget(placeholder)
            self.condition_durations_layout.addStretch(1)
            self.condition_durations_group_box.setEnabled(False)
            return

        self.condition_durations_group_box.setEnabled(True)
        for condition_name in selected_conditions:
            row_widget = QWidget(self._durations_container)
            row_widget.setProperty("surface", "light")
            row_widget.setStyleSheet("background: transparent;")
            row_layout = QVBoxLayout(row_widget)
            row_layout.setContentsMargins(2, 2, 2, 4)
            row_layout.setSpacing(3)

            label = QLabel(condition_name, row_widget)
            label.setStyleSheet(
                f"QLabel {{ color: {theme_tokens.INK_ON_PARCHMENT}; font-weight: 600; background: transparent; border: none; }}"
            )
            row_layout.addWidget(label)

            controls_row = QHBoxLayout()
            controls_row.setContentsMargins(0, 0, 0, 0)
            controls_row.setSpacing(6)

            rounds = QSpinBox(row_widget)
            rounds.setRange(0, 100)
            rounds.setSpecialValueText("Indefinite")
            rounds.setSuffix(" rd")
            rounds.setFont(theme_tokens.ui_font(11, tabular=True))
            rounds.setAccessibleName(f"{condition_name} duration rounds")

            anchor = QComboBox(row_widget)
            anchor.addItem("Target Turn", "target")
            anchor.addItem("Actor Turn", "actor")
            anchor.setAccessibleName(f"{condition_name} tick turn")
            if self.target_token_name is None:
                anchor.setCurrentIndex(1)

            phase = QComboBox(row_widget)
            phase.addItem("End", "end")
            phase.addItem("Start", "start")
            phase.setAccessibleName(f"{condition_name} tick phase")

            prior = self._condition_duration_drafts.get(condition_name, {})
            try:
                rounds.setValue(max(0, int(prior.get("duration_rounds", 0))))
            except (TypeError, ValueError):
                rounds.setValue(0)
            if "tick_anchor" in prior:
                prior_anchor = str(prior["tick_anchor"]).strip().lower()
                anchor_index = anchor.findData("actor" if prior_anchor == "actor" else "target")
                if anchor_index >= 0:
                    anchor.setCurrentIndex(anchor_index)
            if "tick_phase" in prior:
                prior_phase = str(prior["tick_phase"]).strip().lower()
                phase_index = phase.findData("start" if prior_phase == "start" else "end")
                if phase_index >= 0:
                    phase.setCurrentIndex(phase_index)

            controls_row.addWidget(rounds)
            controls_row.addWidget(anchor, 1)
            controls_row.addWidget(phase)
            row_layout.addLayout(controls_row)

            self._condition_duration_controls[condition_name] = {
                "rounds": rounds,
                "anchor": anchor,
                "phase": phase,
            }
            self.condition_durations_layout.addWidget(row_widget)

        self.condition_durations_layout.addStretch(1)

    def _current_resolution_mode(self) -> str:
        if self.resolution_mode_effect_radio.isChecked():
            return "effect"
        return "attack"

    def _update_outcome_ui_for_resolution_mode(self):
        if self.mode == "log_only":
            return

        is_attack_mode = self._current_resolution_mode() == "attack"
        self.attack_outcome_segments.setVisible(is_attack_mode)
        self.effect_outcome_segments.setVisible(not is_attack_mode)

        if is_attack_mode:
            if not any(
                radio.isChecked()
                for radio in (self.outcome_miss_radio, self.outcome_hit_radio, self.outcome_crit_radio)
            ):
                self.attack_outcome_segments.setCurrentIndex(1)
        else:
            if not any(
                radio.isChecked()
                for radio in (self.outcome_no_effect_radio, self.outcome_effect_applied_radio)
            ):
                self.effect_outcome_segments.setCurrentIndex(1)

        self._update_damage_healing_enable_state()

    def _update_damage_healing_enable_state(self):
        if self.mode == "log_only":
            self.damage_spinbox.setEnabled(False)
            self.healing_spinbox.setEnabled(False)
            return

        resolution_mode = self._current_resolution_mode()
        has_target = self.target_token_name is not None

        can_deal_damage = False
        can_heal = False

        if resolution_mode == "attack":
            if has_target and (self.outcome_hit_radio.isChecked() or self.outcome_crit_radio.isChecked()):
                can_deal_damage = True
        else:
            if self.outcome_effect_applied_radio.isChecked():
                can_deal_damage = True
                can_heal = True

        self.damage_spinbox.setEnabled(can_deal_damage)
        if not can_deal_damage:
            self.damage_spinbox.setValue(0)

        self.healing_spinbox.setEnabled(can_heal)
        if not can_heal:
            self.healing_spinbox.setValue(0)

    def get_resolution_data(self) -> Dict:
        outcome = ""
        resolution_mode = "log_only"
        if self.mode != "log_only":
            resolution_mode = self._current_resolution_mode()
            if resolution_mode == "attack":
                if self.outcome_miss_radio.isChecked():
                    outcome = "miss"
                elif self.outcome_hit_radio.isChecked():
                    outcome = "hit"
                elif self.outcome_crit_radio.isChecked():
                    outcome = "crit"
            else:
                if self.outcome_no_effect_radio.isChecked():
                    outcome = "no_effect"
                elif self.outcome_effect_applied_radio.isChecked():
                    outcome = "effect_applied"

        selected_conditions = set()
        condition_duration_configs: Dict[str, Dict[str, object]] = {}
        if self.mode != "log_only":
            for i in range(self.conditions_list_widget.count()):
                item = self.conditions_list_widget.item(i)
                if item.checkState() == Qt.CheckState.Checked:
                    selected_conditions.add(item.text())
            raw_configs = self._capture_condition_duration_values()
            for cond_name in selected_conditions:
                if cond_name in raw_configs:
                    condition_duration_configs[cond_name] = raw_configs[cond_name]

        return {
            "specific_action_name": self.specific_action_name_edit.text().strip(),
            "action_category": self.action_category,
            "resolution_mode": resolution_mode,
            "outcome": outcome,
            "damage": self.damage_spinbox.value() if self.damage_spinbox.isEnabled() else 0,
            "healing": self.healing_spinbox.value() if self.healing_spinbox.isEnabled() else 0,
            "conditions_applied": selected_conditions,
            "condition_duration_configs": condition_duration_configs,
            "dm_notes": self.notes_edit.toPlainText().strip(),
        }


if __name__ == "__main__":
    import sys
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)

    dialog = ActionResolutionDialog(
        "Wizard",
        "Orc",
        "AOE Attack",
        default_resolution_mode="effect",
        sequence_context_text="AOE Target 1 of 3",
    )
    if dialog.exec() == QDialog.DialogCode.Accepted:
        print(dialog.get_resolution_data())
    sys.exit()
