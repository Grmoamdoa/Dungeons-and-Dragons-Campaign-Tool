from __future__ import annotations

from typing import Any, Callable, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .theme import (
    EnamelButton,
    LeatherFrame,
    ParchmentCard,
    ScopeBadge,
    apply_v13_theme,
    build_themed_message_box,
)
from .theme import tokens as theme_tokens
from .token_footprint_utils import (
    DEFAULT_TOKEN_FOOTPRINT_HEIGHT,
    DEFAULT_TOKEN_FOOTPRINT_WIDTH,
    DEFAULT_TOKEN_VISUAL_FIT_MODE,
    MAX_TOKEN_FOOTPRINT_DIMENSION,
    get_footprint_dimensions,
    normalize_visual_fit_mode,
)
from .token_profile_utils import derive_profile_name_from_path, ensure_profile_name
from .token_skin_picker_dialog import TokenSkinPickerDialog

DEFAULT_TOKEN_SIZE_SQUARES = DEFAULT_TOKEN_FOOTPRINT_WIDTH
MAX_TOKEN_SIZE_SQUARES = MAX_TOKEN_FOOTPRINT_DIMENSION


class GeneratedTokenStatsDialog(QDialog):
    def __init__(
        self,
        token_data: dict[str, Any],
        token_asset_path_supplier: Optional[Callable[[], list[str]]] = None,
        token_profiles_ref: Optional[dict[str, Any]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Set Generated Token Values")
        self.setModal(True)
        self.setMinimumSize(620, 360)
        self.resize(680, 400)

        self._updates: dict[str, Any] = {}
        self._token_asset_path_supplier = token_asset_path_supplier
        self._token_profiles_ref = token_profiles_ref if isinstance(token_profiles_ref, dict) else {}
        self._base_token_path = token_data.get("path") if isinstance(token_data.get("path"), str) else None
        self._selected_skin_path = token_data.get("skin_path") if isinstance(token_data.get("skin_path"), str) else None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(0)

        shell = LeatherFrame(self)
        outer.addWidget(shell)

        layout = QVBoxLayout(shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        scope_badge = ScopeBadge("This Encounter Only", shell, kind="session")
        card = ParchmentCard(title="Set Generated Token Values", parent=shell, header_widget=scope_badge)

        self._name_input = QLineEdit(str(token_data.get("name", "New Combatant")), card)
        self._name_input.setAccessibleName("Token Name")

        self._max_hp_input = QSpinBox(card)
        self._max_hp_input.setRange(1, 9999)
        self._max_hp_input.setValue(self._to_int(token_data.get("max_hp"), 10, 1, 9999))
        self._max_hp_input.setFont(theme_tokens.ui_font(12, tabular=True))
        self._max_hp_input.setAccessibleName("Max HP")

        self._current_hp_input = QSpinBox(card)
        self._current_hp_input.setRange(0, self._max_hp_input.value())
        self._current_hp_input.setValue(
            self._to_int(token_data.get("hp"), self._max_hp_input.value(), 0, self._max_hp_input.value())
        )
        self._current_hp_input.setFont(theme_tokens.ui_font(12, tabular=True))
        self._current_hp_input.setAccessibleName("Current HP")

        self._ac_input = QSpinBox(card)
        self._ac_input.setRange(0, 50)
        self._ac_input.setValue(self._to_int(token_data.get("ac"), 10, 0, 50))
        self._ac_input.setFont(theme_tokens.ui_font(12, tabular=True))
        self._ac_input.setAccessibleName("Armor Class")

        self._speed_input = QSpinBox(card)
        self._speed_input.setRange(0, 300)
        self._speed_input.setSingleStep(5)
        self._speed_input.setSuffix(" ft")
        self._speed_input.setValue(self._to_int(token_data.get("speed"), 30, 0, 300))
        self._speed_input.setFont(theme_tokens.ui_font(12, tabular=True))
        self._speed_input.setAccessibleName("Speed")

        footprint_w, footprint_h = get_footprint_dimensions(token_data)
        self._size_width_input = QSpinBox(card)
        self._size_width_input.setRange(1, MAX_TOKEN_SIZE_SQUARES)
        self._size_width_input.setValue(footprint_w)
        self._size_width_input.setFont(theme_tokens.ui_font(12, tabular=True))
        self._size_width_input.setAccessibleName("Footprint Width")

        self._size_height_input = QSpinBox(card)
        self._size_height_input.setRange(1, MAX_TOKEN_SIZE_SQUARES)
        self._size_height_input.setValue(footprint_h)
        self._size_height_input.setFont(theme_tokens.ui_font(12, tabular=True))
        self._size_height_input.setAccessibleName("Footprint Height")

        size_widget = QWidget(card)
        size_widget.setStyleSheet("background: transparent;")
        size_layout = QHBoxLayout(size_widget)
        size_layout.setContentsMargins(0, 0, 0, 0)
        size_layout.setSpacing(6)
        size_layout.addWidget(self._size_width_input)
        size_layout.addWidget(QLabel("×", size_widget))
        size_layout.addWidget(self._size_height_input)
        size_layout.addWidget(QLabel("sq", size_widget))
        size_layout.addStretch(1)

        self._visual_fit_mode_input = QComboBox(card)
        self._visual_fit_mode_input.addItem("Stretch to Footprint", "stretch")
        self._visual_fit_mode_input.addItem("Contain in Footprint", "contain")
        self._visual_fit_mode_input.setAccessibleName("Visual Fit")
        fit_mode_index = self._visual_fit_mode_input.findData(
            normalize_visual_fit_mode(token_data.get("visual_fit_mode", DEFAULT_TOKEN_VISUAL_FIT_MODE))
        )
        self._visual_fit_mode_input.setCurrentIndex(fit_mode_index if fit_mode_index >= 0 else 0)

        self._initiative_input = QLineEdit(
            "" if token_data.get("initiative") is None else str(token_data.get("initiative")),
            card,
        )
        self._initiative_input.setPlaceholderText("Blank = not set")
        self._initiative_input.setFont(theme_tokens.ui_font(12, tabular=True))
        self._initiative_input.setAccessibleName("Initiative")

        self._dex_bonus_input = QSpinBox(card)
        self._dex_bonus_input.setRange(-10, 20)
        self._dex_bonus_input.setValue(self._to_int(token_data.get("dex_bonus"), 0, -10, 20))
        self._dex_bonus_input.setFont(theme_tokens.ui_font(12, tabular=True))
        self._dex_bonus_input.setAccessibleName("DEX Bonus")

        self._status_input = QComboBox(card)
        self._status_input.addItems(["alive", "unconscious", "stable", "dead"])
        self._status_input.setAccessibleName("Status")
        current_status = str(token_data.get("status", "alive")).strip().lower()
        status_index = self._status_input.findText(current_status)
        self._status_input.setCurrentIndex(status_index if status_index >= 0 else 0)

        columns = QHBoxLayout()
        columns.setSpacing(18)

        left_form = QFormLayout()
        left_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        left_form.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        left_form.setVerticalSpacing(7)
        left_form.addRow("Name:", self._name_input)
        left_form.addRow("Max HP:", self._max_hp_input)
        left_form.addRow("Current HP:", self._current_hp_input)
        left_form.addRow("Armor Class:", self._ac_input)
        left_form.addRow("Speed:", self._speed_input)

        right_form = QFormLayout()
        right_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        right_form.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        right_form.setVerticalSpacing(7)
        right_form.addRow("Size:", size_widget)
        right_form.addRow("Visual Fit:", self._visual_fit_mode_input)
        right_form.addRow("Initiative:", self._initiative_input)
        right_form.addRow("DEX Bonus:", self._dex_bonus_input)
        right_form.addRow("Status:", self._status_input)

        columns.addLayout(left_form, 1)
        columns.addLayout(right_form, 1)
        card.content_layout.addLayout(columns)

        # Token Skin bar
        skin_row = QHBoxLayout()
        skin_row.setSpacing(10)
        skin_title = QLabel("Token Skin:", card)
        skin_title.setStyleSheet(
            f"QLabel {{ color: {theme_tokens.INK_ON_PARCHMENT}; font-weight: 600; background: transparent; }}"
        )
        self._skin_label = QLabel(card)
        self._skin_label.setWordWrap(False)
        self._skin_label.setStyleSheet(
            f"QLabel {{ background-color: {theme_tokens.PARCHMENT_INPUT}; "
            f"color: {theme_tokens.INK_ON_PARCHMENT}; "
            f"border: 1px solid {theme_tokens.PARCHMENT_DIVIDER}; "
            "border-radius: 5px; padding: 5px 10px; }"
        )
        self._skin_button = EnamelButton("Choose Skin…", card, variant="secondary", compact=True)
        self._skin_button.setAutoDefault(False)
        self._skin_button.setDefault(False)
        self._skin_button.clicked.connect(self._choose_token_skin)
        skin_row.addWidget(skin_title)
        skin_row.addWidget(self._skin_label, 1)
        skin_row.addWidget(self._skin_button)
        card.content_layout.addLayout(skin_row)
        self._refresh_skin_label()

        layout.addWidget(card, 1)

        footer = QHBoxLayout()
        footer.setSpacing(10)
        cancel_note = QLabel("Cancel keeps the placed token with its default values.", shell)
        cancel_note.setStyleSheet(
            f"QLabel {{ color: {theme_tokens.INK_MUTED_DARK}; font-style: italic; background: transparent; }}"
        )
        self._cancel_button = EnamelButton("Cancel", shell, variant="secondary")
        self._save_button = EnamelButton("Save Values", shell, variant="primary", icon_name="check")
        self._cancel_button.setAutoDefault(False)
        self._cancel_button.setDefault(False)
        self._save_button.setAutoDefault(False)
        self._save_button.setDefault(False)
        self._cancel_button.clicked.connect(self.reject)
        self._save_button.clicked.connect(self.accept)
        footer.addWidget(cancel_note)
        footer.addStretch(1)
        footer.addWidget(self._cancel_button)
        footer.addWidget(self._save_button)
        layout.addLayout(footer)

        self._max_hp_input.valueChanged.connect(self._sync_current_hp_max)
        apply_v13_theme(self)

    def _to_int(self, raw: Any, default: int, min_value: int, max_value: int) -> int:
        try:
            parsed = int(raw)
        except (TypeError, ValueError):
            parsed = default
        return max(min_value, min(max_value, parsed))

    def _sync_current_hp_max(self) -> None:
        max_hp = self._max_hp_input.value()
        self._current_hp_input.setMaximum(max_hp)
        if self._current_hp_input.value() > max_hp:
            self._current_hp_input.setValue(max_hp)

    def get_updates(self) -> dict[str, Any]:
        return dict(self._updates)

    def _get_token_asset_paths(self) -> list[str]:
        if self._token_asset_path_supplier is None:
            return []
        try:
            asset_paths = self._token_asset_path_supplier()
        except Exception:
            return []
        if not isinstance(asset_paths, list):
            return []
        return [path for path in asset_paths if isinstance(path, str) and path]

    def _describe_skin_path(self, asset_path: Optional[str]) -> str:
        if not asset_path:
            return "Default art"
        profile = self._token_profiles_ref.get(asset_path)
        if isinstance(profile, dict):
            token_name = ensure_profile_name(profile, asset_path)
        else:
            token_name = derive_profile_name_from_path(asset_path)
        return token_name

    def _refresh_skin_label(self) -> None:
        self._skin_label.setText(self._describe_skin_path(self._selected_skin_path))

    def _choose_token_skin(self) -> None:
        dialog = TokenSkinPickerDialog(
            self._get_token_asset_paths(),
            self._token_profiles_ref,
            current_skin_path=self._selected_skin_path,
            parent=self,
        )
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            selected_skin_path = dialog.get_selected_skin_path()
        finally:
            dialog.deleteLater()
        if selected_skin_path == self._base_token_path:
            selected_skin_path = None
        self._selected_skin_path = selected_skin_path
        self._refresh_skin_label()

    def _show_validation_error(self, message: str) -> None:
        box = build_themed_message_box(
            self,
            "Validation Error",
            message,
            icon=QMessageBox.Icon.Warning,
            buttons=QMessageBox.StandardButton.Ok,
            default_button=QMessageBox.StandardButton.Ok,
        )
        try:
            box.exec()
        finally:
            box.deleteLater()

    def accept(self) -> None:
        token_name = self._name_input.text().strip()
        if not token_name:
            self._show_validation_error("Token name is required.")
            self._name_input.setFocus()
            return

        initiative_raw = self._initiative_input.text().strip()
        initiative_value = None
        if initiative_raw:
            try:
                initiative_value = int(initiative_raw)
            except ValueError:
                self._show_validation_error("Initiative must be an integer between -100 and 100.")
                self._initiative_input.setFocus()
                return
            if initiative_value < -100 or initiative_value > 100:
                self._show_validation_error("Initiative must be between -100 and 100.")
                self._initiative_input.setFocus()
                return
        self._updates = {
            "name": token_name,
            "max_hp": self._max_hp_input.value(),
            "hp": self._current_hp_input.value(),
            "ac": self._ac_input.value(),
            "speed": self._speed_input.value(),
            "footprint_w": self._size_width_input.value(),
            "footprint_h": self._size_height_input.value(),
            "visual_fit_mode": normalize_visual_fit_mode(self._visual_fit_mode_input.currentData()),
            "initiative": initiative_value,
            "dex_bonus": self._dex_bonus_input.value(),
            "skin_path": self._selected_skin_path,
            "status": str(self._status_input.currentText()),
        }
        super().accept()
