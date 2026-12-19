# ui/token_profile_editor_dialog.py
"""Shared Token Profile Editor open-book form and standalone modal dialog."""

from __future__ import annotations

import copy
import os
from typing import Any, Optional

from PyQt6.QtCore import QRectF, QSize, Qt, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .theme import (
    D20ModifierSpinBox,
    EnamelButton,
    LeatherFrame,
    OpenBookSpread,
    RivetedBrassPlaque,
    ScopeBadge,
    apply_v13_theme,
    build_themed_message_box,
)
from .theme.campaign_title import CampaignTitle
from .theme import icons as theme_icons
from .theme import tokens as theme_tokens
from .token_footprint_utils import (
    DEFAULT_TOKEN_FOOTPRINT_HEIGHT,
    DEFAULT_TOKEN_FOOTPRINT_WIDTH,
    DEFAULT_TOKEN_VISUAL_FIT_MODE,
    MAX_TOKEN_FOOTPRINT_DIMENSION,
    get_footprint_dimensions,
    normalize_visual_fit_mode,
)
from .token_profile_utils import ensure_profile_name

DEFAULT_TOKEN_MAX_HP = 10
DEFAULT_TOKEN_SPEED_FT = 30
DEFAULT_AC = 10
DEFAULT_INIT_BONUS = 0
DEFAULT_DEX_BONUS = 0
DEFAULT_ABILITY_MOD = 0
DEFAULT_HIT_DICE = "1d8"
DEFAULT_TOKEN_SIZE_SQUARES = DEFAULT_TOKEN_FOOTPRINT_WIDTH

ABILITY_MOD_FIELDS: tuple[tuple[str, str], ...] = (
    ("str_mod", "STR"),
    ("dex_mod", "DEX"),
    ("con_mod", "CON"),
    ("int_mod", "INT"),
    ("wis_mod", "WIS"),
    ("cha_mod", "CHA"),
)


def _derive_status_from_profile(profile_dict: dict, fallback_hp: int) -> str:
    try:
        hp_val = int(profile_dict.get("current_hp", fallback_hp))
    except (TypeError, ValueError):
        hp_val = fallback_hp
    try:
        ds_success = int(profile_dict.get("death_saves_success", 0))
    except (TypeError, ValueError):
        ds_success = 0
    try:
        ds_fail = int(profile_dict.get("death_saves_fail", 0))
    except (TypeError, ValueError):
        ds_fail = 0

    if hp_val > 0:
        return "alive"
    if hp_val < 0 or ds_fail >= 3:
        return "dead"
    if ds_success >= 3:
        return "stable"
    return "unconscious"


def ensure_token_profile_defaults(token_profiles: dict, profile_path: str) -> dict:
    """Ensure a profile entry exists and has normalized fields in ``token_profiles``."""
    default_values = {
        "name": ensure_profile_name({}, profile_path),
        "max_hp": DEFAULT_TOKEN_MAX_HP,
        "speed": DEFAULT_TOKEN_SPEED_FT,
        "ac": DEFAULT_AC,
        "initiative_bonus": DEFAULT_INIT_BONUS,
        "starting_initiative": None,
        "persistent_status": "alive",
        "dex_bonus": DEFAULT_DEX_BONUS,
        "footprint_w": DEFAULT_TOKEN_FOOTPRINT_WIDTH,
        "footprint_h": DEFAULT_TOKEN_FOOTPRINT_HEIGHT,
        "visual_fit_mode": DEFAULT_TOKEN_VISUAL_FIT_MODE,
        "hit_dice": DEFAULT_HIT_DICE,
        "ability_mods": {key: DEFAULT_ABILITY_MOD for key, _ in ABILITY_MOD_FIELDS},
        "current_hp": DEFAULT_TOKEN_MAX_HP,
        "death_saves_success": 0,
        "death_saves_fail": 0,
    }

    if profile_path in token_profiles:
        profile = token_profiles[profile_path]
        if not isinstance(profile, dict):
            profile = {}
            token_profiles[profile_path] = profile

        profile.setdefault("max_hp", default_values["max_hp"])
        profile.setdefault("speed", default_values["speed"])
        profile.setdefault("ac", default_values["ac"])
        profile.setdefault("initiative_bonus", default_values["initiative_bonus"])
        profile.setdefault("starting_initiative", default_values["starting_initiative"])
        profile.setdefault("persistent_status", default_values["persistent_status"])
        profile.setdefault("dex_bonus", default_values["dex_bonus"])
        footprint_w, footprint_h = get_footprint_dimensions(profile)
        profile["footprint_w"] = footprint_w
        profile["footprint_h"] = footprint_h
        profile.setdefault("visual_fit_mode", default_values["visual_fit_mode"])
        profile.setdefault("hit_dice", default_values["hit_dice"])

        if "ability_mods" not in profile or not isinstance(profile.get("ability_mods"), dict):
            profile["ability_mods"] = default_values["ability_mods"].copy()
        else:
            mods = profile["ability_mods"]
            for key, default_val in default_values["ability_mods"].items():
                mods.setdefault(key, default_val)

        profile.setdefault("death_saves_success", default_values["death_saves_success"])
        profile.setdefault("death_saves_fail", default_values["death_saves_fail"])

        if "current_hp" not in profile:
            profile["current_hp"] = profile.get("max_hp", default_values["max_hp"])
        else:
            profile["current_hp"] = min(profile["current_hp"], profile.get("max_hp", default_values["max_hp"]))
        ensure_profile_name(profile, profile_path)

        profile["initiative_bonus"] = int(profile.get("initiative_bonus", default_values["initiative_bonus"]))
        profile["dex_bonus"] = int(profile.get("dex_bonus", default_values["dex_bonus"]))
        profile["footprint_w"], profile["footprint_h"] = get_footprint_dimensions(profile)
        profile["visual_fit_mode"] = normalize_visual_fit_mode(
            profile.get("visual_fit_mode", default_values["visual_fit_mode"])
        )
        normalized_status = str(profile.get("persistent_status", default_values["persistent_status"])).strip().lower()
        profile["persistent_status"] = normalized_status
        starting_initiative = profile.get("starting_initiative", default_values["starting_initiative"])
        if starting_initiative in (None, ""):
            profile["starting_initiative"] = None
        else:
            try:
                profile["starting_initiative"] = max(-100, min(100, int(starting_initiative)))
            except (TypeError, ValueError):
                profile["starting_initiative"] = None
        if profile.get("persistent_status") not in {"alive", "unconscious", "stable", "dead"}:
            profile["persistent_status"] = _derive_status_from_profile(profile, default_values["current_hp"])
        elif profile.get("current_hp", 0) > 0 and profile.get("persistent_status") != "alive":
            profile["persistent_status"] = "alive"
        elif profile.get("current_hp", 0) <= 0 and profile.get("persistent_status") == "alive":
            profile["persistent_status"] = _derive_status_from_profile(profile, default_values["current_hp"])
        return profile

    new_profile = copy.deepcopy(default_values)
    token_profiles[profile_path] = new_profile
    return new_profile


class FootprintPreviewWidget(QWidget):
    """Dark stone miniature grid showing a token's artwork inside its W x H footprint."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._w = 1
        self._h = 1
        self._pixmap = QPixmap()
        self._fit_mode = DEFAULT_TOKEN_VISUAL_FIT_MODE
        self.setFixedSize(84, 84)
        self.setToolTip("Visual preview of the token's grid footprint and visual fit mode.")

    def set_footprint(self, width_sq: int, height_sq: int) -> None:
        self._w = max(1, min(MAX_TOKEN_FOOTPRINT_DIMENSION, int(width_sq)))
        self._h = max(1, min(MAX_TOKEN_FOOTPRINT_DIMENSION, int(height_sq)))
        self.update()

    def set_token_art(self, pixmap: Optional[QPixmap], fit_mode: str = DEFAULT_TOKEN_VISUAL_FIT_MODE) -> None:
        self._pixmap = pixmap if isinstance(pixmap, QPixmap) else QPixmap()
        self._fit_mode = normalize_visual_fit_mode(fit_mode)
        self.update()

    def footprint_caption(self) -> str:
        if self._w == self._h:
            return f"{self._w} × {self._h} ({self._w * 5} ft)"
        return f"{self._w} × {self._h} ({self._w * 5} × {self._h * 5} ft)"

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        grid_cells = max(
            3,
            self._w + (1 if self._w < MAX_TOKEN_FOOTPRINT_DIMENSION else 0),
            self._h + (1 if self._h < MAX_TOKEN_FOOTPRINT_DIMENSION else 0),
        )
        grid_cells = min(MAX_TOKEN_FOOTPRINT_DIMENSION, grid_cells)
        margin = 4.0
        side = min(self.width(), self.height()) - margin * 2
        board = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        cell = side / grid_cells

        # Recessed stone-slate board backdrop
        clip = QPainterPath()
        clip.addRoundedRect(board, 4.5, 4.5)
        painter.save()
        painter.setClipPath(clip)
        for row in range(grid_cells):
            for col in range(grid_cells):
                shade = "#4E4A43" if (row + col) % 2 == 0 else "#45413B"
                painter.fillRect(
                    QRectF(board.left() + col * cell, board.top() + row * cell, cell + 0.5, cell + 0.5),
                    QColor(shade),
                )

        # Gridlines
        painter.setPen(QPen(QColor(210, 198, 175, 58), 0.8))
        for i in range(1, grid_cells):
            x = board.left() + i * cell
            y = board.top() + i * cell
            painter.drawLine(int(round(x)), int(board.top()), int(round(x)), int(board.bottom()))
            painter.drawLine(int(board.left()), int(round(y)), int(board.right()), int(round(y)))

        start_col = (grid_cells - self._w) // 2
        start_row = (grid_cells - self._h) // 2
        foot = QRectF(
            board.left() + start_col * cell + 1.2,
            board.top() + start_row * cell + 1.2,
            self._w * cell - 2.4,
            self._h * cell - 2.4,
        )

        # Highlight footprint area and render token artwork inside
        painter.fillRect(foot, QColor(208, 173, 94, 42))
        if not self._pixmap.isNull():
            art_rect = foot.adjusted(1.5, 1.5, -1.5, -1.5)
            if self._fit_mode == "contain":
                pm_w = max(1.0, float(self._pixmap.width()))
                pm_h = max(1.0, float(self._pixmap.height()))
                scale = min(art_rect.width() / pm_w, art_rect.height() / pm_h)
                dw = pm_w * scale
                dh = pm_h * scale
                target = QRectF(
                    art_rect.center().x() - dw / 2.0,
                    art_rect.center().y() - dh / 2.0,
                    dw,
                    dh,
                )
            else:
                target = art_rect
            painter.drawPixmap(target, self._pixmap, QRectF(self._pixmap.rect()))
        else:
            painter.setBrush(QColor(theme_tokens.AMBER_LABEL_FILL))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(foot.adjusted(2, 2, -2, -2), 2.5, 2.5)

        # Golden brass footprint outline
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#D8B465"), 1.6))
        painter.drawRoundedRect(foot, 2.5, 2.5)
        painter.restore()

        # Crisp antique frame around stone board
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#785F39"), 1.4))
        painter.drawRoundedRect(board, 4.5, 4.5)


class _PersistentHpBar(QWidget):
    """Recessed parchment HP bar matching the v1.3 Token Profiles study."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ratio = 1.0
        self.setFixedHeight(10)

    def set_ratio(self, current: int, maximum: int) -> None:
        self._ratio = max(0.0, min(1.0, (current / maximum) if maximum > 0 else 0.0))
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        track = QRectF(self.rect()).adjusted(0.5, 1.0, -0.5, -1.0)
        painter.setBrush(QColor("#3c2b1d"))
        painter.setPen(QPen(QColor("#82623d"), 1.0))
        painter.drawRoundedRect(track, 4.0, 4.0)
        if self._ratio > 0.0:
            fill = QRectF(track.left() + 1.0, track.top() + 1.0, max(4.0, (track.width() - 2.0) * self._ratio), track.height() - 2.0)
            color = "#2d7b4f" if self._ratio > 0.5 else "#c78624" if self._ratio > 0.25 else "#a8322a"
            painter.setBrush(QColor(color))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(fill, 3.0, 3.0)


def _section_heading(text: str, parent: QWidget) -> QWidget:
    """Book-page serif section heading with thin antique hairline underline."""
    wrap = QWidget(parent)
    wrap.setStyleSheet("background: transparent;")
    v = QVBoxLayout(wrap)
    v.setContentsMargins(0, 2, 0, 2)
    v.setSpacing(2)
    lbl = QLabel(text, wrap)
    lbl.setFont(theme_tokens.display_font(13))
    lbl.setStyleSheet("QLabel { color: #7a2a1e; background: transparent; border: none; }")
    line = QFrame(wrap)
    line.setFixedHeight(1)
    line.setStyleSheet("background-color: rgba(132, 102, 58, 130); border: none;")
    v.addWidget(lbl)
    v.addWidget(line)
    return wrap


class TokenProfileFormWidget(QWidget):
    """Open two-page compendium editor form for a shared token profile."""

    persistentHpReset = pyqtSignal(str)
    dirtyChanged = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.token_profiles: dict[str, Any] = {}
        self.profile_path: str = ""
        self.profile_data: dict[str, Any] = {}
        self.persistent_hp_reset_applied: bool = False
        self._read_only: bool = False
        self._loading: bool = False
        self._loaded_snapshot: dict[str, Any] = {}
        self._art_pixmap: QPixmap = QPixmap()

        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._book = OpenBookSpread(self)
        outer.addWidget(self._book, 1)

        # =====================================================================
        # LEFT BOOK PAGE: Hero Nameplate + Large Token Art + Persistent HP
        # =====================================================================
        left_page = self._book.left_page
        left_v = self._book.left_layout
        left_v.setSpacing(6)

        self._profile_heading = QLabel("Select a profile", left_page)
        self._profile_heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._profile_heading.setWordWrap(True)
        self._profile_heading.setFont(theme_tokens.display_font(22))
        self._profile_heading.setStyleSheet(
            "QLabel { color: #7a2a1e; background: transparent; border: none; }"
        )
        left_v.addWidget(self._profile_heading)

        plaque_row = QHBoxLayout()
        plaque_row.setContentsMargins(0, 0, 0, 0)
        plaque_row.setSpacing(6)
        plaque_row.addStretch(1)
        self._scope_plaque = ScopeBadge("BASE PROFILE", left_page, kind="success")
        self._scope_plaque.setToolTip("Shared Base Profile (All Encounters)")
        plaque_row.addWidget(self._scope_plaque)
        self._missing_art_badge = ScopeBadge("Missing Art", left_page, kind="warning")
        self._missing_art_badge.setToolTip(
            "Source artwork is missing on disk. Load-time asset repair remains available when reopening the campaign."
        )
        self._missing_art_badge.setVisible(False)
        plaque_row.addWidget(self._missing_art_badge)
        plaque_row.addStretch(1)
        left_v.addLayout(plaque_row)

        shared_sub = QLabel("Shared across encounters", left_page)
        shared_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        shared_sub.setFont(theme_tokens.ui_font(10))
        shared_sub.setStyleSheet(
            f"QLabel {{ color: {theme_tokens.INK_MUTED_PARCHMENT}; background: transparent; border: none; }}"
        )
        left_v.addWidget(shared_sub)

        # Large hero showcase for the token artwork
        self._portrait_label = QLabel(left_page)
        self._portrait_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._portrait_label.setMinimumSize(170, 175)
        self._portrait_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._portrait_label.setStyleSheet("QLabel { background: transparent; border: none; }")
        left_v.addWidget(self._portrait_label, 1)

        self._path_caption = QLabel("", left_page)
        self._path_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._path_caption.setFont(theme_tokens.ui_font(10))
        self._path_caption.setStyleSheet(
            f"QLabel {{ color: {theme_tokens.INK_MUTED_PARCHMENT}; background: transparent; border: none; }}"
        )
        left_v.addWidget(self._path_caption)

        # Subtle antique rule separating hero showcase from persistent HP footer
        hp_divider = QFrame(left_page)
        hp_divider.setFixedHeight(1)
        hp_divider.setStyleSheet("background-color: rgba(132, 102, 58, 120); border: none;")
        left_v.addWidget(hp_divider)

        hp_row = QHBoxLayout()
        hp_row.setContentsMargins(2, 2, 2, 0)
        hp_row.setSpacing(8)
        hp_key = QLabel("Persistent Current HP", left_page)
        hp_key.setFont(theme_tokens.display_font(12))
        hp_key.setStyleSheet(
            f"QLabel {{ color: {theme_tokens.INK_ON_PARCHMENT}; background: transparent; border: none; }}"
        )
        self.current_hp_label = QLabel("—", left_page)
        self.current_hp_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        hp_val_font = theme_tokens.heading_font(14, bold=True)
        self.current_hp_label.setFont(hp_val_font)
        self.current_hp_label.setStyleSheet(
            "QLabel { color: #7a2a1e; background: transparent; border: none; }"
        )
        hp_row.addWidget(hp_key)
        hp_row.addStretch(1)
        hp_row.addWidget(self.current_hp_label)
        left_v.addLayout(hp_row)

        self._hp_bar = _PersistentHpBar(left_page)
        left_v.addWidget(self._hp_bar)

        hp_ro = QLabel("Read-only", left_page)
        hp_ro.setAlignment(Qt.AlignmentFlag.AlignRight)
        hp_ro.setFont(theme_tokens.ui_font(10))
        hp_ro.setStyleSheet(
            f"QLabel {{ color: {theme_tokens.INK_MUTED_PARCHMENT}; background: transparent; border: none; }}"
        )
        left_v.addWidget(hp_ro)

        self.reset_hp_button = EnamelButton(
            "Reset Current HP to Max",
            left_page,
            variant="secondary",
            icon_name="refresh",
            surface="light",
        )
        self.reset_hp_button.setAutoDefault(False)
        self.reset_hp_button.setDefault(False)
        self.reset_hp_button.setToolTip(
            "Immediately resets this profile's persistent Current HP to Max HP and clears death saves."
        )
        self.reset_hp_button.clicked.connect(self._reset_current_hp)
        left_v.addWidget(self.reset_hp_button)

        hp_note = QLabel("HP reset takes effect immediately.", left_page)
        hp_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hp_note.setFont(theme_tokens.ui_font(10))
        hp_note.setStyleSheet(
            "QLabel { color: #7a2a1e; font-style: italic; background: transparent; border: none; }"
        )
        left_v.addWidget(hp_note)

        # =====================================================================
        # RIGHT BOOK PAGE: Combat Stats (2-column) + d20 Modifiers + Appearance
        # =====================================================================
        right_page = self._book.right_page
        right_v = self._book.right_layout
        right_v.setSpacing(5)

        right_v.addWidget(_section_heading("Combat Stats", right_page))

        def _prep_field(widget: QWidget) -> None:
            widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        name_lbl = QLabel("Name", right_page)
        name_lbl.setFont(theme_tokens.ui_font(11))
        name_lbl.setStyleSheet(f"color: {theme_tokens.INK_ON_PARCHMENT}; background: transparent; border: none;")
        self.name_edit = QLineEdit(right_page)
        _prep_field(self.name_edit)
        self.name_edit.setToolTip("Display name used for this token profile across encounters and battle.")
        self.name_edit.setAccessibleName("Profile Name")
        name_lbl.setBuddy(self.name_edit)
        name_row.addWidget(name_lbl)
        name_row.addWidget(self.name_edit, 1)
        right_v.addLayout(name_row)

        stats_grid = QGridLayout()
        stats_grid.setContentsMargins(0, 2, 0, 2)
        stats_grid.setHorizontalSpacing(12)
        stats_grid.setVerticalSpacing(4)

        def _stat_col(label_text: str, widget: QWidget) -> QVBoxLayout:
            col = QVBoxLayout()
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(1)
            lbl = QLabel(label_text, right_page)
            lbl.setFont(theme_tokens.ui_font(10))
            lbl.setStyleSheet(f"color: {theme_tokens.INK_ON_PARCHMENT}; background: transparent; border: none;")
            lbl.setBuddy(widget)
            col.addWidget(lbl)
            col.addWidget(widget)
            return col

        self.max_hp_spinbox = QSpinBox(right_page)
        _prep_field(self.max_hp_spinbox)
        self.max_hp_spinbox.setRange(1, 9999)
        self.max_hp_spinbox.setFont(theme_tokens.ui_font(12, tabular=True))
        self.max_hp_spinbox.setAccessibleName("Max HP")
        self.max_hp_spinbox.valueChanged.connect(self._update_current_hp_display)
        stats_grid.addLayout(_stat_col("Max HP", self.max_hp_spinbox), 0, 0)

        self.ac_spinbox = QSpinBox(right_page)
        _prep_field(self.ac_spinbox)
        self.ac_spinbox.setRange(0, 50)
        self.ac_spinbox.setFont(theme_tokens.ui_font(12, tabular=True))
        self.ac_spinbox.setAccessibleName("Armor Class")
        stats_grid.addLayout(_stat_col("Armor Class", self.ac_spinbox), 0, 1)

        self.speed_spinbox = QSpinBox(right_page)
        _prep_field(self.speed_spinbox)
        self.speed_spinbox.setRange(0, 300)
        self.speed_spinbox.setSingleStep(5)
        self.speed_spinbox.setSuffix(" ft")
        self.speed_spinbox.setFont(theme_tokens.ui_font(12, tabular=True))
        self.speed_spinbox.setAccessibleName("Speed")
        stats_grid.addLayout(_stat_col("Speed", self.speed_spinbox), 1, 0)

        def _update_prefix(spinbox: QSpinBox, value: int) -> None:
            spinbox.setPrefix("+" if value >= 0 else "")

        self.init_bonus_spinbox = QSpinBox(right_page)
        _prep_field(self.init_bonus_spinbox)
        self.init_bonus_spinbox.setRange(-10, 20)
        self.init_bonus_spinbox.setFont(theme_tokens.ui_font(12, tabular=True))
        self.init_bonus_spinbox.setAccessibleName("Initiative Bonus")
        self.init_bonus_spinbox.valueChanged.connect(lambda val: _update_prefix(self.init_bonus_spinbox, val))
        _update_prefix(self.init_bonus_spinbox, 0)
        stats_grid.addLayout(_stat_col("Initiative Bonus", self.init_bonus_spinbox), 1, 1)

        self.dex_bonus_spinbox = QSpinBox(right_page)
        _prep_field(self.dex_bonus_spinbox)
        self.dex_bonus_spinbox.setRange(-5, 10)
        self.dex_bonus_spinbox.setFont(theme_tokens.ui_font(12, tabular=True))
        self.dex_bonus_spinbox.setAccessibleName("DEX Tie-Break Bonus")
        self.dex_bonus_spinbox.valueChanged.connect(lambda val: _update_prefix(self.dex_bonus_spinbox, val))
        _update_prefix(self.dex_bonus_spinbox, 0)
        stats_grid.addLayout(_stat_col("DEX Tie-break", self.dex_bonus_spinbox), 2, 0)

        self.hit_dice_edit = QLineEdit(right_page)
        _prep_field(self.hit_dice_edit)
        self.hit_dice_edit.setPlaceholderText("e.g., 2d6")
        self.hit_dice_edit.setAccessibleName("Hit Dice")
        stats_grid.addLayout(_stat_col("Hit Dice", self.hit_dice_edit), 2, 1)

        right_v.addLayout(stats_grid)

        # Ability Modifiers — 2x3 Faceted d20 Dice Grid
        right_v.addWidget(_section_heading("Ability Modifiers", right_page))

        mods_grid = QGridLayout()
        mods_grid.setContentsMargins(2, 2, 2, 2)
        mods_grid.setHorizontalSpacing(10)
        mods_grid.setVerticalSpacing(6)
        self.mod_spinboxes: dict[str, QSpinBox] = {}
        for index, (key, short_label) in enumerate(ABILITY_MOD_FIELDS):
            cell = QWidget(right_page)
            cell.setFixedSize(98, 78)
            cell.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            cell.setStyleSheet("background: transparent;")
            cell_v = QVBoxLayout(cell)
            cell_v.setContentsMargins(0, 0, 0, 0)
            cell_v.setSpacing(1)
            lbl = QLabel(short_label, cell)
            lbl.setFixedSize(64, 16)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setFont(theme_tokens.heading_font(11, bold=True))
            lbl.setStyleSheet(
                f"QLabel {{ color: {theme_tokens.INK_ON_PARCHMENT}; background: transparent; border: none; }}"
            )
            spin = D20ModifierSpinBox(cell)
            spin.setRange(-5, 10)
            spin.setAccessibleName(f"{short_label} Modifier")
            cell_v.addWidget(lbl)
            cell_v.addWidget(spin, alignment=Qt.AlignmentFlag.AlignLeft)
            mods_grid.addWidget(cell, index // 3, index % 3, alignment=Qt.AlignmentFlag.AlignHCenter)
            self.mod_spinboxes[key] = spin
        right_v.addLayout(mods_grid)

        # Token Appearance — Live Artwork-in-Grid Footprint Preview
        right_v.addWidget(_section_heading("Token Appearance", right_page))

        foot_row = QHBoxLayout()
        foot_row.setSpacing(12)
        preview_col = QVBoxLayout()
        preview_col.setContentsMargins(0, 0, 0, 0)
        preview_col.setSpacing(2)
        self.footprint_preview = FootprintPreviewWidget(right_page)
        self._footprint_caption = QLabel("1 × 1 (5 ft)", right_page)
        self._footprint_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._footprint_caption.setFont(theme_tokens.ui_font(10, tabular=True))
        self._footprint_caption.setStyleSheet(
            f"QLabel {{ color: {theme_tokens.INK_MUTED_PARCHMENT}; border: none; background: transparent; }}"
        )
        preview_col.addWidget(self.footprint_preview, alignment=Qt.AlignmentFlag.AlignHCenter)
        preview_col.addWidget(self._footprint_caption)
        foot_row.addLayout(preview_col)

        foot_form = QVBoxLayout()
        foot_form.setContentsMargins(0, 0, 0, 0)
        foot_form.setSpacing(5)

        dims_row = QHBoxLayout()
        dims_row.setSpacing(10)

        self.size_width_spinbox = QSpinBox(right_page)
        _prep_field(self.size_width_spinbox)
        self.size_width_spinbox.setRange(1, MAX_TOKEN_FOOTPRINT_DIMENSION)
        self.size_width_spinbox.setFont(theme_tokens.ui_font(12, tabular=True))
        self.size_width_spinbox.setAccessibleName("Footprint Width")

        self.size_height_spinbox = QSpinBox(right_page)
        _prep_field(self.size_height_spinbox)
        self.size_height_spinbox.setRange(1, MAX_TOKEN_FOOTPRINT_DIMENSION)
        self.size_height_spinbox.setFont(theme_tokens.ui_font(12, tabular=True))
        self.size_height_spinbox.setAccessibleName("Footprint Height")

        dims_row.addLayout(_stat_col("Width", self.size_width_spinbox), 1)
        dims_row.addLayout(_stat_col("Height", self.size_height_spinbox), 1)
        foot_form.addLayout(dims_row)

        fit_row = QHBoxLayout()
        fit_row.setSpacing(8)
        fit_lbl = QLabel("Visual Fit", right_page)
        fit_lbl.setFont(theme_tokens.ui_font(10))
        fit_lbl.setStyleSheet(f"color: {theme_tokens.INK_ON_PARCHMENT}; background: transparent; border: none;")
        self.visual_fit_mode_combo = QComboBox(right_page)
        _prep_field(self.visual_fit_mode_combo)
        self.visual_fit_mode_combo.addItem("Stretch", "stretch")
        self.visual_fit_mode_combo.addItem("Contain", "contain")
        self.visual_fit_mode_combo.setAccessibleName("Visual Fit")
        fit_lbl.setBuddy(self.visual_fit_mode_combo)
        fit_row.addWidget(fit_lbl)
        fit_row.addWidget(self.visual_fit_mode_combo, 1)
        foot_form.addLayout(fit_row)

        self._fit_hint_label = QLabel("Fill footprint cells", right_page)
        self._fit_hint_label.setFont(theme_tokens.ui_font(10))
        self._fit_hint_label.setStyleSheet(
            f"QLabel {{ color: {theme_tokens.INK_MUTED_PARCHMENT}; font-style: italic; border: none; background: transparent; }}"
        )
        foot_form.addWidget(self._fit_hint_label)
        foot_row.addLayout(foot_form, 1)
        right_v.addLayout(foot_row)

        self.size_width_spinbox.valueChanged.connect(self._update_footprint_preview)
        self.size_height_spinbox.valueChanged.connect(self._update_footprint_preview)
        self.visual_fit_mode_combo.currentIndexChanged.connect(self._update_footprint_preview)

        right_v.addStretch(1)

        self.footer_layout = QHBoxLayout()
        self.footer_layout.setContentsMargins(0, 4, 0, 0)
        self.footer_layout.setSpacing(8)
        right_v.addLayout(self.footer_layout)

        # Wire dirty notifications
        for edit in (self.name_edit, self.hit_dice_edit):
            edit.textChanged.connect(self._emit_dirty_changed)
        for spin in (
            self.max_hp_spinbox,
            self.ac_spinbox,
            self.speed_spinbox,
            self.size_width_spinbox,
            self.size_height_spinbox,
            self.init_bonus_spinbox,
            self.dex_bonus_spinbox,
            *self.mod_spinboxes.values(),
        ):
            spin.valueChanged.connect(self._emit_dirty_changed)
        self.visual_fit_mode_combo.currentIndexChanged.connect(self._emit_dirty_changed)

    def _editable_widgets(self) -> tuple[QWidget, ...]:
        return (
            self.name_edit,
            self.max_hp_spinbox,
            self.ac_spinbox,
            self.speed_spinbox,
            self.size_width_spinbox,
            self.size_height_spinbox,
            self.visual_fit_mode_combo,
            self.init_bonus_spinbox,
            self.dex_bonus_spinbox,
            self.hit_dice_edit,
            *self.mod_spinboxes.values(),
        )

    def set_read_only(self, read_only: bool) -> None:
        self._read_only = bool(read_only)
        has_profile = bool(self.profile_path)
        for widget in self._editable_widgets():
            widget.setEnabled(has_profile and not self._read_only)
        self.reset_hp_button.setEnabled(has_profile)

    def _refresh_hero_artwork(self) -> None:
        if self._art_pixmap.isNull():
            if self.profile_path:
                self._portrait_label.setPixmap(
                    theme_icons.svg_pixmap("missing-asset", size=72, color=theme_tokens.ERROR_FG)
                )
            else:
                self._portrait_label.setPixmap(
                    theme_icons.svg_pixmap("default-token", size=72, color=theme_tokens.INK_MUTED_PARCHMENT)
                )
            return
        avail_w = max(180, min(260, self._portrait_label.width() - 12))
        avail_h = max(190, min(280, self._portrait_label.height() - 12))
        dpr = max(1.0, self.devicePixelRatioF())
        scaled = self._art_pixmap.scaled(
            QSize(int(round(avail_w * dpr)), int(round(avail_h * dpr))),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        scaled.setDevicePixelRatio(dpr)
        self._portrait_label.setPixmap(scaled)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if not self._art_pixmap.isNull():
            self._refresh_hero_artwork()

    def load_profile(self, token_profiles: dict, profile_path: str) -> None:
        self._loading = True
        try:
            self.token_profiles = token_profiles if isinstance(token_profiles, dict) else {}
            self.profile_path = str(profile_path or "")
            self.persistent_hp_reset_applied = False

            if not self.profile_path:
                self.profile_data = {}
                self._loaded_snapshot = {}
                self._art_pixmap = QPixmap()
                self._profile_heading.setText("No profile selected")
                self._path_caption.setText("Select a token profile from the binder.")
                self._refresh_hero_artwork()
                self.footprint_preview.set_token_art(None)
                self._missing_art_badge.setVisible(False)
                self.name_edit.setText("")
                self.current_hp_label.setText("—")
                self._hp_bar.set_ratio(0, 1)
                self.set_read_only(True)
                return

            self.profile_data = ensure_token_profile_defaults(self.token_profiles, self.profile_path)
            profile_name = ensure_profile_name(self.profile_data, self.profile_path)
            max_hp = int(self.profile_data.get("max_hp", DEFAULT_TOKEN_MAX_HP))
            current_hp_actual = min(int(self.profile_data.get("current_hp", max_hp)), max_hp)
            ac = int(self.profile_data.get("ac", DEFAULT_AC))
            speed = int(self.profile_data.get("speed", DEFAULT_TOKEN_SPEED_FT))
            init_bonus = int(self.profile_data.get("initiative_bonus", DEFAULT_INIT_BONUS))
            dex_bonus = int(self.profile_data.get("dex_bonus", DEFAULT_DEX_BONUS))
            footprint_w, footprint_h = get_footprint_dimensions(self.profile_data)
            visual_fit_mode = normalize_visual_fit_mode(
                self.profile_data.get("visual_fit_mode", DEFAULT_TOKEN_VISUAL_FIT_MODE)
            )
            hit_dice = str(self.profile_data.get("hit_dice", DEFAULT_HIT_DICE))

            self._profile_heading.setText(profile_name)
            self._path_caption.setText(os.path.basename(self.profile_path))
            self._path_caption.setToolTip(self.profile_path)

            pixmap = QPixmap(self.profile_path) if os.path.exists(self.profile_path) else QPixmap()
            self._art_pixmap = pixmap
            self._missing_art_badge.setVisible(pixmap.isNull())
            self._refresh_hero_artwork()

            self.name_edit.setText(profile_name)
            self.max_hp_spinbox.setValue(max_hp)
            self.current_hp_label.setText(f"{current_hp_actual} / {max_hp}")
            self._hp_bar.set_ratio(current_hp_actual, max_hp)
            self.ac_spinbox.setValue(ac)
            self.speed_spinbox.setValue(speed)
            self.size_width_spinbox.setValue(footprint_w)
            self.size_height_spinbox.setValue(footprint_h)
            fit_mode_index = self.visual_fit_mode_combo.findData(visual_fit_mode)
            self.visual_fit_mode_combo.setCurrentIndex(fit_mode_index if fit_mode_index >= 0 else 0)
            self.init_bonus_spinbox.setValue(init_bonus)
            self.init_bonus_spinbox.setPrefix("+" if init_bonus >= 0 else "")
            self.dex_bonus_spinbox.setValue(dex_bonus)
            self.dex_bonus_spinbox.setPrefix("+" if dex_bonus >= 0 else "")
            self.hit_dice_edit.setText(hit_dice)

            mods = self.profile_data.get("ability_mods", {})
            for key, spinbox in self.mod_spinboxes.items():
                val = int(mods.get(key, DEFAULT_ABILITY_MOD))
                spinbox.setValue(val)

            self._update_footprint_preview()
            self._loaded_snapshot = self._current_form_snapshot()
            self.set_read_only(self._read_only)
        finally:
            self._loading = False
        self.dirtyChanged.emit(False)

    def _current_form_snapshot(self) -> dict[str, Any]:
        return {
            "name": self.name_edit.text().strip(),
            "max_hp": self.max_hp_spinbox.value(),
            "ac": self.ac_spinbox.value(),
            "speed": self.speed_spinbox.value(),
            "footprint_w": self.size_width_spinbox.value(),
            "footprint_h": self.size_height_spinbox.value(),
            "visual_fit_mode": normalize_visual_fit_mode(self.visual_fit_mode_combo.currentData()),
            "initiative_bonus": self.init_bonus_spinbox.value(),
            "dex_bonus": self.dex_bonus_spinbox.value(),
            "hit_dice": self.hit_dice_edit.text().strip(),
            "ability_mods": {key: sb.value() for key, sb in self.mod_spinboxes.items()},
        }

    def is_dirty(self) -> bool:
        if not self.profile_path or self._read_only:
            return False
        return self._current_form_snapshot() != self._loaded_snapshot

    def _emit_dirty_changed(self, *_args) -> None:
        if self._loading:
            return
        self.dirtyChanged.emit(self.is_dirty())

    def _update_footprint_preview(self) -> None:
        fit_mode = normalize_visual_fit_mode(self.visual_fit_mode_combo.currentData())
        self.footprint_preview.set_footprint(self.size_width_spinbox.value(), self.size_height_spinbox.value())
        self.footprint_preview.set_token_art(self._art_pixmap, fit_mode)
        self._footprint_caption.setText(self.footprint_preview.footprint_caption())
        self._fit_hint_label.setText("Preserve proportions" if fit_mode == "contain" else "Fill footprint cells")

    def _update_current_hp_display(self) -> None:
        if not self.profile_path:
            return
        editor_max_hp = self.max_hp_spinbox.value()
        current_hp_in_profile = self.profile_data.get("current_hp", editor_max_hp)
        display_hp = min(current_hp_in_profile, editor_max_hp)
        self.current_hp_label.setText(f"{display_hp} / {editor_max_hp}")
        self._hp_bar.set_ratio(display_hp, editor_max_hp)

    @pyqtSlot()
    def _reset_current_hp(self) -> None:
        if not self.profile_path:
            return
        new_max_hp = self.max_hp_spinbox.value()
        box = build_themed_message_box(
            self,
            "Confirm Reset Current HP",
            f"Reset the persistent Current HP for '{os.path.basename(self.profile_path)}' "
            f"to its Max HP ({new_max_hp})?\n\n"
            "This applies immediately, clears death saves, and affects the HP this token starts with next time.",
            icon=QMessageBox.Icon.Question,
            buttons=QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            default_button=QMessageBox.StandardButton.Cancel,
        )
        try:
            reply = box.exec()
        finally:
            box.deleteLater()
        if reply == QMessageBox.StandardButton.Yes:
            self.profile_data["current_hp"] = new_max_hp
            if new_max_hp > 0:
                self.profile_data["death_saves_success"] = 0
                self.profile_data["death_saves_fail"] = 0
                self.profile_data["persistent_status"] = "alive"
            self.persistent_hp_reset_applied = True
            self.current_hp_label.setText(f"{new_max_hp} / {new_max_hp}")
            self._hp_bar.set_ratio(new_max_hp, new_max_hp)
            self.persistentHpReset.emit(self.profile_path)

    def _show_validation_warning(self, message: str) -> None:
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

    def save_to_profile(self) -> bool:
        if not self.profile_path:
            return False
        new_name = self.name_edit.text().strip()
        if not new_name:
            self._show_validation_warning("Name field cannot be empty.")
            self.name_edit.setFocus()
            return False

        new_hit_dice = self.hit_dice_edit.text().strip()
        if not new_hit_dice:
            self._show_validation_warning("Hit Dice field cannot be empty.")
            self.hit_dice_edit.setFocus()
            return False

        new_max_hp = self.max_hp_spinbox.value()
        self.profile_data["name"] = new_name
        self.profile_data["max_hp"] = new_max_hp
        self.profile_data["ac"] = self.ac_spinbox.value()
        self.profile_data["speed"] = self.speed_spinbox.value()
        self.profile_data["footprint_w"] = self.size_width_spinbox.value()
        self.profile_data["footprint_h"] = self.size_height_spinbox.value()
        self.profile_data["visual_fit_mode"] = normalize_visual_fit_mode(self.visual_fit_mode_combo.currentData())
        self.profile_data["initiative_bonus"] = self.init_bonus_spinbox.value()
        self.profile_data["dex_bonus"] = self.dex_bonus_spinbox.value()
        self.profile_data["hit_dice"] = new_hit_dice

        mods = self.profile_data.setdefault("ability_mods", {})
        for key, spinbox in self.mod_spinboxes.items():
            mods[key] = spinbox.value()

        current_hp_in_profile = self.profile_data.get("current_hp", new_max_hp)
        self.profile_data["current_hp"] = min(current_hp_in_profile, new_max_hp)
        if self.profile_data["current_hp"] > 0:
            self.profile_data["persistent_status"] = "alive"
        elif self.profile_data.get("persistent_status") not in {"unconscious", "stable", "dead"}:
            self.profile_data["persistent_status"] = "unconscious"

        self._profile_heading.setText(new_name)
        self._update_current_hp_display()
        self._loaded_snapshot = self._current_form_snapshot()
        self.dirtyChanged.emit(False)
        return True


class TokenProfileEditorDialog(QDialog):
    """Standalone modal wrapper around the open-book ``TokenProfileFormWidget``."""

    def __init__(self, token_profiles: dict, profile_path: str, parent=None):
        super().__init__(parent)
        if not profile_path or not isinstance(token_profiles, dict):
            QTimer.singleShot(0, self.reject)
            self.profile_path = ""
            self.token_profiles = {}
            self.profile_data = {}
            self.persistent_hp_reset_applied = False
            return

        self.token_profiles = token_profiles
        self.profile_path = profile_path
        self.profile_data = self._get_or_create_profile()
        self.persistent_hp_reset_applied = False

        token_name = ensure_profile_name(self.profile_data, self.profile_path)
        self.setWindowTitle(f"Edit Profile — {token_name}")
        try:
            self.setWindowIcon(QIcon(self.profile_path))
        except Exception:
            pass
        self.setModal(True)
        self.setMinimumSize(840, 800)
        self.resize(940, 810)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        shell = LeatherFrame(self, green=True)
        outer.addWidget(shell)

        layout = QVBoxLayout(shell)
        layout.setContentsMargins(6, 5, 6, 6)
        layout.setSpacing(6)

        banner = LeatherFrame(show_corners=False, green=True)
        banner.setContentsMargins(8, 4, 8, 4)
        banner_row = QHBoxLayout(banner)
        banner_row.setContentsMargins(0, 0, 0, 0)
        banner_row.setSpacing(8)
        title = CampaignTitle(show_dice=False)
        title.setText("Token Profile")
        title.setMinimumWidth(220)
        title.setMaximumWidth(400)
        banner_row.addWidget(title, 2)
        banner_row.addStretch(1)
        editing_lbl = QLabel(f"Editing · {token_name}")
        editing_lbl.setFont(theme_tokens.ui_font(11))
        editing_lbl.setStyleSheet(f"color: {theme_tokens.INK_ON_DARK}; background: transparent;")
        banner_row.addWidget(editing_lbl)
        layout.addWidget(banner)

        self.form = TokenProfileFormWidget(shell)
        self.form.load_profile(self.token_profiles, self.profile_path)
        self.form.set_read_only(False)
        self.form.persistentHpReset.connect(self._on_persistent_hp_reset)
        layout.addWidget(self.form, 1)

        # Compatibility aliases for existing direct callers & tests
        self.name_edit = self.form.name_edit
        self.max_hp_spinbox = self.form.max_hp_spinbox
        self.current_hp_label = self.form.current_hp_label
        self.ac_spinbox = self.form.ac_spinbox
        self.speed_spinbox = self.form.speed_spinbox
        self.size_width_spinbox = self.form.size_width_spinbox
        self.size_height_spinbox = self.form.size_height_spinbox
        self.visual_fit_mode_combo = self.form.visual_fit_mode_combo
        self.init_bonus_spinbox = self.form.init_bonus_spinbox
        self.dex_bonus_spinbox = self.form.dex_bonus_spinbox
        self.hit_dice_edit = self.form.hit_dice_edit
        self.mod_spinboxes = self.form.mod_spinboxes
        self.reset_hp_button = self.form.reset_hp_button

        self.cancel_button = EnamelButton("Cancel", self.form._book.right_page, variant="secondary", surface="light")
        self.save_button = EnamelButton(
            "Save Profile",
            self.form._book.right_page,
            variant="primary",
            icon_name="check",
            surface="light",
        )
        self.cancel_button.setAutoDefault(False)
        self.cancel_button.setDefault(False)
        self.save_button.setAutoDefault(False)
        self.save_button.setDefault(False)
        self.cancel_button.clicked.connect(self.reject)
        self.save_button.clicked.connect(self.accept)
        self.form.footer_layout.addWidget(self.cancel_button, 1)
        self.form.footer_layout.addWidget(self.save_button, 1)

        apply_v13_theme(self, "mixed")

    def _get_or_create_profile(self) -> dict:
        return ensure_token_profile_defaults(self.token_profiles, self.profile_path)

    def _on_persistent_hp_reset(self, _path: str) -> None:
        self.persistent_hp_reset_applied = True

    def _reset_current_hp(self) -> None:
        self.form._reset_current_hp()

    @pyqtSlot()
    def accept(self) -> None:
        if not self.form.save_to_profile():
            return
        print(f"Profile base stats updated via editor for {os.path.basename(self.profile_path)}")
        super().accept()
