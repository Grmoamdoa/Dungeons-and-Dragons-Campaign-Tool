from __future__ import annotations

import os
from typing import Any, Optional

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

from .theme import (
    EnamelButton,
    ForestBaizeTray,
    LeatherFrame,
    ScopeBadge,
    apply_v13_theme,
)
from .theme import icons as theme_icons
from .theme import tokens as theme_tokens
from .token_profile_utils import derive_profile_name_from_path, ensure_profile_name
from .window_geometry import install_dialog_geometry_persistence


DEFAULT_SKIN_SENTINEL = ""


class TokenSkinPickerDialog(QDialog):
    def __init__(
        self,
        asset_paths: list[str],
        token_profiles_ref: dict[str, Any] | None = None,
        current_skin_path: str | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Assign Token Skin")
        self.setModal(True)
        self.setMinimumSize(500, 380)
        self.resize(620, 440)
        install_dialog_geometry_persistence(self, "token_skin_picker")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(0)

        shell = LeatherFrame(self)
        outer.addWidget(shell)

        layout = QVBoxLayout(shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        header = QHBoxLayout()
        heading = QLabel("Assign Token Skin", shell)
        heading.setFont(theme_tokens.heading_font())
        heading.setStyleSheet(f"color: {theme_tokens.INK_ON_DARK}; background: transparent;")
        header.addWidget(heading, 1)
        header.addWidget(ScopeBadge("Visual Only · This Token", shell, kind="encounter"))
        layout.addLayout(header)

        tray = ForestBaizeTray(shell)
        tray_layout = QVBoxLayout(tray)
        tray_layout.setContentsMargins(4, 4, 4, 4)

        info_label = QLabel(
            "Choose a portrait from the asset bin, or pick Default Art to restore this generated token's base artwork.",
            tray,
        )
        info_label.setWordWrap(True)
        info_label.setStyleSheet(f"color: {theme_tokens.INK_MUTED_DARK}; background: transparent;")
        tray_layout.addWidget(info_label)

        self._asset_list = QListWidget(tray)
        self._asset_list.setViewMode(QListWidget.ViewMode.IconMode)
        self._asset_list.setIconSize(QSize(84, 84))
        self._asset_list.setGridSize(QSize(124, 128))
        self._asset_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self._asset_list.setMovement(QListWidget.Movement.Static)
        self._asset_list.setWordWrap(True)
        self._asset_list.setSpacing(8)
        self._asset_list.setAccessibleName("Available token skins")
        self._asset_list.setMouseTracking(True)
        self._asset_list.setStyleSheet(
            f"QListWidget {{ background: transparent; border: none; color: {theme_tokens.INK_ON_DARK}; }}"
            f"QListWidget::item {{ color: {theme_tokens.INK_ON_DARK}; "
            f"background: {theme_tokens.GUNMETAL_WELL}; border: 2px solid {theme_tokens.BRASS_MID}; "
            "border-radius: 8px; padding: 5px; }"
            f"QListWidget::item:hover, QListWidget::item:focus {{ border-color: {theme_tokens.BRASS_BRIGHT}; }}"
            f"QListWidget::item:selected {{ border: 2px solid {theme_tokens.FOCUS_ON_DARK}; "
            f"background: {theme_tokens.ENAMEL_RAMPS['primary'].default[0]}; "
            f"color: {theme_tokens.INK_ON_DARK}; }}"
        )
        self._asset_list.viewport().setAutoFillBackground(False)
        self._asset_list.itemDoubleClicked.connect(lambda _item: self.accept())
        self._asset_list.itemActivated.connect(lambda _item: self.accept())

        token_profiles = token_profiles_ref if isinstance(token_profiles_ref, dict) else {}
        normalized_current_skin = (
            os.path.normpath(current_skin_path)
            if isinstance(current_skin_path, str) and current_skin_path
            else None
        )
        valid_paths = [path for path in asset_paths if isinstance(path, str) and path and os.path.exists(path)]

        matched_item: Optional[QListWidgetItem] = None
        for asset_path in valid_paths:
            pixmap = QPixmap(asset_path)
            if pixmap.isNull():
                continue
            profile = token_profiles.get(asset_path)
            token_name = (
                ensure_profile_name(profile, asset_path)
                if isinstance(profile, dict)
                else derive_profile_name_from_path(asset_path)
            )
            item = QListWidgetItem(
                QIcon(
                    pixmap.scaled(
                        self._asset_list.iconSize(),
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                ),
                token_name,
            )
            item.setData(Qt.ItemDataRole.UserRole, asset_path)
            item.setToolTip(asset_path)
            item.setTextAlignment(int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom))
            item.setSizeHint(QSize(116, 120))
            self._asset_list.addItem(item)
            if normalized_current_skin and os.path.normpath(asset_path) == normalized_current_skin:
                matched_item = item

        # Explicit Default Art card (always available to reset skin back to None)
        default_item = QListWidgetItem(
            theme_icons.svg_icon("default-token", size=64, color=theme_tokens.INK_ON_DARK),
            "Default Art",
        )
        default_item.setData(Qt.ItemDataRole.UserRole, DEFAULT_SKIN_SENTINEL)
        default_item.setToolTip("Use this generated token's original default artwork.")
        default_item.setTextAlignment(int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom))
        default_item.setSizeHint(QSize(116, 120))
        self._asset_list.addItem(default_item)
        self._default_art_item = default_item

        if matched_item is not None:
            self._asset_list.setCurrentItem(matched_item)
        else:
            self._asset_list.setCurrentItem(default_item)

        tray_layout.addWidget(self._asset_list, 1)
        layout.addWidget(tray, 1)

        footer = QHBoxLayout()
        footer.setSpacing(10)
        footer.addStretch(1)
        self._cancel_button = EnamelButton("Cancel", shell, variant="secondary")
        self._ok_button = EnamelButton("Assign Skin", shell, variant="primary", icon_name="check")
        self._cancel_button.setAutoDefault(False)
        self._cancel_button.setDefault(False)
        self._ok_button.setAutoDefault(False)
        self._ok_button.setDefault(False)
        self._cancel_button.clicked.connect(self.reject)
        self._ok_button.clicked.connect(self.accept)
        self._ok_button.setEnabled(self._asset_list.currentItem() is not None)
        self._asset_list.currentItemChanged.connect(
            lambda current, _prev: self._ok_button.setEnabled(current is not None)
        )
        footer.addWidget(self._cancel_button)
        footer.addWidget(self._ok_button)
        layout.addLayout(footer)

        apply_v13_theme(self)

    def get_selected_skin_path(self) -> str | None:
        current_item = self._asset_list.currentItem()
        if current_item is None:
            return None
        asset_path = current_item.data(Qt.ItemDataRole.UserRole)
        return asset_path if isinstance(asset_path, str) and asset_path else None
