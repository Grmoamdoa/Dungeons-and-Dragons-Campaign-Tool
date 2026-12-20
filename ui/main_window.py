# ui/main_window.py
# (Moved numeric inputs to MainWindow, added Delete Clip action)
# (Integrated Battle Music Playback)
import sys
import os
import math
import re
import time
import inspect
import pygame # Keep for mixer
import traceback
import shutil
from typing import Any, Callable, Union # For type hinting

from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QApplication, QSizePolicy, QMessageBox,
    QPushButton, QFileDialog, QInputDialog,
    QStackedWidget, QDialog, QStatusBar, QLineEdit, QFormLayout, QSplitter,
    QButtonGroup, QRadioButton, QScrollArea, QFrame
)
from PyQt6.QtGui import (
    QAction,
    QPixmap,
    QKeySequence,
    QGuiApplication,
    QImage,
    QPainter,
    QLinearGradient,
    QColor,
    QPen,
    QFont,
)
from PyQt6.QtCore import Qt, pyqtSlot, QTimer, QStandardPaths, QSize, QEvent
from PyQt6.QtCore import QSettings

# Import other UI components
from .asset_bin import AssetBinWidget
from .timeline_editor import TimelineEditorWidget # DEFAULT_CLIP_DURATION_SECONDS no longer used here
from .battle_map_widget import BattleMapWidget
from .profile_manager_dialog import ProfileManagerDialog
from .player_view_window import PlayerViewWindow
from .dm_control_panel import DMControlPanelDialog, LiveBattleWorkspace
from .hotkey_settings_dialog import HotkeySettingsDialog, find_hotkey_conflict_message
from .user_manual_dialog import UserManualDialog
from .feedback_notes_dialog import FeedbackNotesDialog
from .update_dialog import (
    AUTO_UPDATE_CHECK_INTERVAL_SECONDS,
    AUTO_UPDATE_CHECK_SETTINGS_KEY,
    LAST_UPDATE_CHECK_SETTINGS_KEY,
    SKIPPED_VERSION_SETTINGS_KEY,
    UpdateCheckThread,
    UpdateDialog,
    detach_running_thread,
    start_managed_thread,
)
from core.updater import UpdateInfo, cleanup_stale_update_dirs
from core.version import APP_VERSION
from .initiative_manager_dialog import InitiativeManagerDialog
from .generated_token_stats_dialog import GeneratedTokenStatsDialog
from .window_geometry import restore_window_geometry, save_window_geometry
from .token_profile_utils import ensure_profile_name
from .token_footprint_utils import (
    DEFAULT_TOKEN_VISUAL_FIT_MODE,
    get_footprint_dimensions,
    normalize_visual_fit_mode,
)
from core.project_io import (
    LATEST_PROJECT_VERSION,
    PackageSizeLimitError,
    load_project_file,
    save_project_package,
)

from .theme.campaign_title import CampaignTitle, campaign_name
from .theme.textures import reduced_decoration
from .theme import (
    BrassCheckBox, BrassDivider, EnamelButton, FramedBrassPanel, LeatherFrame, ParchmentCard,
    ScopeBadge, WalnutFrame, apply_v13_theme, set_reduced_decoration,
)
from .theme.tokens import (
    resource_dir, BRASS_BRIGHT, BRASS_DARK, BRASS_MID, CONTROL_GAP, ENAMEL_RAMPS,
    INK_MUTED_PARCHMENT, INK_ON_DARK, INK_ON_PARCHMENT, LEATHER_BASE, LEATHER_DEEP,
    PARCHMENT_CONTROL_EDGE, PARCHMENT_DIVIDER, PARCHMENT_HEADER, PARCHMENT_INPUT,
    heading_font, ui_font,
)

# Constants
PROJECT_FILE_EXTENSION = "dcp"
PROJECT_FILE_FILTER = f"DCP Project Files (*.{PROJECT_FILE_EXTENSION});;All Files (*)"
PRESENTATION_VIEW_INDEX = 0
BATTLE_MAP_VIEW_INDEX = 1
CURRENT_PROJECT_VERSION = LATEST_PROJECT_VERSION
MOVEMENT_COUNT_SETTINGS_KEY = "encounter/movement_count_mode"
MOVEMENT_COUNT_MODE_DEFAULT = "5e_simple"
MOVEMENT_COUNT_MODES = {"5e_simple", "orthogonal", "dmg_alternating"}
PLAYER_VIEW_WINDOWED_SETTINGS_KEY = "presentation/player_view_windowed"
PLAYER_BATTLE_SHOW_COORDS_SETTINGS_KEY = "presentation/player_battle_show_coords"
REDUCED_DECORATION_SETTINGS_KEY = "appearance/reduced_decoration"

try:
    from .battle_map_widget import DEFAULT_MAP_PATH
except ImportError:
    DEFAULT_MAP_PATH = ""

PREVIEW_PROMPT = "Click an image clip on the timeline to preview"


class _ElidedLabel(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._full_text = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def set_full_text(self, text):
        self._full_text = text
        self.setToolTip(text)
        self._update_text()

    def _update_text(self):
        self.setText(self.fontMetrics().elidedText(
            self._full_text, Qt.TextElideMode.ElideRight, self.contentsRect().width()
        ))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_text()


class _ScenePreview(QLabel):
    def __init__(self):
        super().__init__(PREVIEW_PROMPT)
        self._source = QPixmap()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setMargin(2)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

    def show_scene(self, pixmap):
        self._source = pixmap
        self._scale_scene()

    def show_message(self, text):
        self._source = QPixmap()
        self.setText(text)

    def _scale_scene(self):
        if not self._source.isNull():
            area = self.contentsRect().size()
            if area.width() > 4 and area.height() > 4:
                dpr = self.devicePixelRatioF()
                padding = 2 * self.margin()
                scaled = self._source.scaled(
                    (area - QSize(padding, padding)) * dpr, Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                scaled.setDevicePixelRatio(dpr)
                self.setPixmap(scaled)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._source.isNull() or reduced_decoration(self):
            return
        # Recess only the DM preview. Keep the original scene and player output clean.
        with QPainter(self) as painter:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                x = self.width() if dx < 0 else 0
                y = self.height() if dy < 0 else 0
                shade = QLinearGradient(x, y, x + 18 * dx, y + 18 * dy)
                shade.setColorAt(0, QColor(0, 0, 0, 217))
                shade.setColorAt(.35, QColor(0, 0, 0, 66))
                shade.setColorAt(1, Qt.GlobalColor.transparent)
                painter.fillRect(self.rect(), shade)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._scale_scene()


def _session_prompt_layout(dialog, title):
    dialog.setWindowTitle(title)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(0, 0, 0, 0)
    shell = LeatherFrame(dialog)
    shell_layout = QVBoxLayout(shell)
    shell_layout.setContentsMargins(14, 14, 14, 14)
    card = ParchmentCard(title, shell)
    shell_layout.addWidget(card)
    layout.addWidget(shell)
    return card.content_layout


def _session_prompt_summary(text, *, muted=False):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setObjectName("sessionPromptSummary")
    fill, edge, ink = (
        (PARCHMENT_HEADER, PARCHMENT_DIVIDER, INK_MUTED_PARCHMENT) if muted
        else (PARCHMENT_INPUT, PARCHMENT_CONTROL_EDGE, INK_ON_PARCHMENT)
    )
    label.setStyleSheet(
        f"#sessionPromptSummary {{ background: {fill}; border: 1px solid {edge};"
        f" border-radius: 5px; color: {ink}; padding: 7px 10px; }}"
    )
    if muted:
        font = ui_font()
        font.setItalic(True)
        label.setFont(font)
    return label


class MoveTokenToStageDialog(QDialog):
    def __init__(self, tiers, tokens, parent=None):
        super().__init__(parent)
        subject = "Token" if len(tokens) == 1 else "Tokens"
        layout = _session_prompt_layout(self, f"Move {subject} to Stage")
        current_ids = {token.get("tier_id") for token in tokens}
        current_id = next(iter(current_ids)) if len(current_ids) == 1 else None
        if current_id:
            current_stage = tokens[0].get("tier_name") or "Unknown stage"
        else:
            current_stage = "Multiple stages" if current_ids else "Unknown stage"
        selection = tokens[0].get("name", "Token") if len(tokens) == 1 else f"{len(tokens)} tokens"
        self.context_label = _session_prompt_summary(f"Selected: {selection} · Currently on {current_stage}")
        layout.addWidget(self.context_label)

        stage_scroll = QScrollArea()
        stage_scroll.setWidgetResizable(True)
        stage_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        stage_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        stage_scroll.setStyleSheet("QScrollArea, QWidget#stageRows { background: transparent; }")
        rows = QWidget()
        rows.setObjectName("stageRows")
        rows_layout = QVBoxLayout(rows)
        rows_layout.setContentsMargins(1, 1, 1, 1)
        rows_layout.setSpacing(5)
        self._tokens = list(tokens)
        self.stage_buttons = QButtonGroup(self)
        normal = ENAMEL_RAMPS["secondary"]
        selected = ENAMEL_RAMPS["primary"]
        for index, tier in enumerate(tiers):
            stage_number = f"Stage {index + 1}"
            name = tier.get("name", stage_number)
            if name == stage_number:
                name = tier.get("map_name") or name
            text = stage_number if name == stage_number else f"{stage_number} · {name}"
            row = QRadioButton(text)
            row.setObjectName("destinationStage")
            row.setProperty("stageId", tier["id"])
            row.setProperty("surface", "dark")
            row.setToolTip(text)
            row.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            row.setStyleSheet(
                f"#destinationStage {{ background: {normal.default[0]}; color: {INK_ON_DARK};"
                f" border: 1px solid {BRASS_MID}; border-radius: 6px; padding: 6px 10px; spacing: 8px; }}"
                f"#destinationStage:hover {{ background: {normal.hover[0]}; }}"
                f"#destinationStage:checked {{ background: {selected.default[0]}; border-color: {BRASS_BRIGHT}; }}"
                f"#destinationStage:focus {{ border: 2px solid {BRASS_BRIGHT}; padding: 5px 9px; }}"
                f"#destinationStage::indicator:unchecked {{ width: 14px; height: 14px; border-radius: 8px;"
                f" border: 2px solid #D6C3A5; background: rgba(18, 13, 9, 170); }}"
                f"#destinationStage::indicator:checked {{ width: 8px; height: 8px; border-radius: 9px;"
                f" border: 5px solid {BRASS_BRIGHT}; background: #21180F; }}"
                f"#destinationStage::indicator:unchecked:hover {{ border-color: {BRASS_BRIGHT}; }}"
            )
            self.stage_buttons.addButton(row, index)
            rows_layout.addWidget(row)
        if tiers:
            first_destination = next((i for i, tier in enumerate(tiers) if tier["id"] != current_id), 0)
            self.stage_buttons.button(first_destination).setChecked(True)
        stage_scroll.setWidget(rows)
        stage_scroll.setMaximumHeight(min(rows.sizeHint().height(), 245) + 2)
        self.stage_buttons.buttonToggled.connect(
            lambda button, checked: stage_scroll.ensureWidgetVisible(button) if checked else None
        )
        layout.addWidget(stage_scroll, 1)

        self.reserve_checkbox = BrassCheckBox("Set to Reserve after moving")
        layout.addWidget(self.reserve_checkbox)
        caption = QLabel("Keeps all moved tokens out of initiative until reactivated.")
        caption.setWordWrap(True)
        caption.setProperty("themeMuted", True)
        font = ui_font(10)
        font.setItalic(True)
        caption.setFont(font)
        caption.setContentsMargins(26, 0, 0, 4)
        layout.addWidget(caption)

        footer = QHBoxLayout()
        self.cancel_button = EnamelButton("Cancel")
        self.move_button = EnamelButton(f"Move {subject}", variant="primary")
        self.cancel_button.clicked.connect(self.reject)
        self.move_button.clicked.connect(self.accept)
        footer.addWidget(self.cancel_button, 1)
        footer.addWidget(self.move_button, 1)
        layout.addLayout(footer)
        self.stage_buttons.buttonToggled.connect(lambda *_: self._update_move_enabled())
        self.reserve_checkbox.toggled.connect(lambda *_: self._update_move_enabled())
        self._update_move_enabled()
        apply_v13_theme(self, "mixed")
        self.setMinimumWidth(440)

    def _update_move_enabled(self):
        target_id = self.selected_stage_id()
        if not target_id or not self._tokens:
            self.move_button.setEnabled(False)
            return
        set_reserve = self.reserve_checkbox.isChecked()
        will_change = any(
            token.get("tier_id") != target_id
            or (set_reserve and str(token.get("combat_participation", "active")).strip().lower() != "reserve")
            for token in self._tokens
        )
        self.move_button.setEnabled(will_change)

    def selected_stage_id(self):
        button = self.stage_buttons.checkedButton()
        return button.property("stageId") if button else None


class EndSessionOverridesDialog(QDialog):
    DISCARD = 1
    APPLY = 2

    def __init__(self, summary, parent=None):
        super().__init__(parent)
        layout = _session_prompt_layout(self, "End Presentation Session")
        clip_count = summary["changed_clip_count"]
        skip_count = summary["skip_range_count"]
        if clip_count:
            noun = "clip change" if clip_count == 1 else "clip changes"
            summary_label = _session_prompt_summary(
                f"{clip_count} {noun} can be saved to the campaign."
            )
            summary_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(summary_label)
        if skip_count:
            noun = "range" if skip_count == 1 else "ranges"
            skip_label = _session_prompt_summary(
                f"{skip_count} temporary skip {noun} will be discarded automatically.", muted=bool(clip_count)
            )
            skip_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(skip_label)

        self.keep_open_button = EnamelButton("Keep Session Open")
        self.keep_open_button.clicked.connect(self.reject)
        self.keep_open_button.setDefault(True)
        layout.addWidget(self.keep_open_button)

        self.discard_button = EnamelButton("Discard Overrides", variant="destructive")
        self.discard_button.clicked.connect(lambda: self.done(self.DISCARD))
        layout.addWidget(self.discard_button)

        self.apply_button = None
        if clip_count:
            self.apply_button = EnamelButton("Apply Clip Changes && End", variant="primary")
            self.apply_button.clicked.connect(lambda: self.done(self.APPLY))
            layout.addWidget(self.apply_button)
        apply_v13_theme(self, "mixed")
        self.setMinimumWidth(440)


class MainWindow(QMainWindow):
    def __init__(self, parent=None, audio_startup_error: Union[str, None] = None):
        super().__init__(parent)
        self.current_project_path = None
        self.project_modified = False
        self.token_profiles = {}
        self.import_assets_action: Union[QAction, None] = None
        self.manage_profiles_action: Union[QAction, None] = None
        self.hotkey_settings_action: Union[QAction, None] = None
        self.toggle_presentation_action: Union[QAction, None] = None
        self.open_dm_panel_action: Union[QAction, None] = None
        self.manage_initiative_action: Union[QAction, None] = None
        self.full_manual_action: Union[QAction, None] = None
        self.player_battle_follow_dm_stage_action: Union[QAction, None] = None
        self.player_battle_follow_dm_camera_action: Union[QAction, None] = None
        self.player_battle_follow_dm_zoom_action: Union[QAction, None] = None
        self.player_battle_preserve_aspect_action: Union[QAction, None] = None
        self.user_manual_action: Union[QAction, None] = None
        self.feedback_notes_action: Union[QAction, None] = None
        self.check_updates_action: Union[QAction, None] = None
        self.hover_time_label: Union[QLabel, None] = None
        self._status_bar: Union[QStatusBar, None] = None
        
        # Widgets for clip properties, now in MainWindow
        self.clip_properties_container_mw: Union[QWidget, None] = None
        self.clip_time_fields_container_mw: Union[QWidget, None] = None
        self.clip_start_time_input_mw: Union[QLineEdit, None] = None
        self.clip_duration_input_mw: Union[QLineEdit, None] = None
        self.insert_encounter_action: Union[QAction, None] = None
        self.delete_clip_action: Union[QAction, None] = None

        # References to child widgets
        self.timeline_editor: Union[TimelineEditorWidget, None] = None
        self.asset_bin: Union[AssetBinWidget, None] = None
        self.battle_map_widget: Union[BattleMapWidget, None] = None
        self.stacked_widget: Union[QStackedWidget, None] = None
        self.preview_label: Union[QLabel, None] = None
        self.play_button: Union[QPushButton, None] = None
        self.stop_button: Union[QPushButton, None] = None
        self.next_scene_button: Union[QPushButton, None] = None
        self.delete_selected_clip_button: Union[QPushButton, None] = None
        self.insert_encounter_button: Union[QPushButton, None] = None
        self.dm_panel_button: Union[QPushButton, None] = None
        self.player_view_window: Union[PlayerViewWindow, None] = None
        self.dm_control_panel: Union[DMControlPanelDialog, None] = None
        self.user_manual_dialog: Union[UserManualDialog, None] = None
        self.feedback_notes_dialog: Union[FeedbackNotesDialog, None] = None
        self.update_dialog: Union[UpdateDialog, None] = None
        self._startup_update_check_thread: Union[UpdateCheckThread, None] = None
        self._closing_for_update = False
        self.initiative_manager_dialog: Union[InitiativeManagerDialog, None] = None
        self._generated_token_batch_state: Union[dict[str, Any], None] = None

        # Attributes for battle music
        self.battle_music_is_playing = False
        self._active_battle_music_path: Union[str, None] = None
        self._active_battle_music_loop = True
        self.was_timeline_playing_before_battle = False
        self.is_presentation_session_active = False
        self.player_battle_sync_timer = QTimer(self)
        self.player_battle_sync_timer.setInterval(120)
        self._connect_safe(
            self.player_battle_sync_timer.timeout,
            self._sync_player_battle_snapshot,
            "_sync_player_battle_snapshot",
        )
        self.player_battle_refresh_debounce_timer = QTimer(self)
        self.player_battle_refresh_debounce_timer.setSingleShot(True)
        self.player_battle_refresh_debounce_timer.setInterval(33)
        self._connect_safe(
            self.player_battle_refresh_debounce_timer.timeout,
            self._sync_player_battle_snapshot,
            "_sync_player_battle_snapshot_debounced",
        )
        self.timeline_resume_timer = QTimer(self)
        self.timeline_resume_timer.setSingleShot(True)
        self.timeline_resume_timer.setInterval(200)
        self.encounter_runtime_by_clip_id: dict[str, dict[str, Any]] = {}
        self.active_encounter_clip_id: Union[str, None] = None
        self._loaded_project_temp_dir: Union[str, None] = None
        self._audio_startup_error: Union[str, None] = audio_startup_error
        self._audio_warning_shown_once = False
        self._skip_range_reminder_shown_once = False
        self._slot_exception_dialog_active = False
        self._dm_authored_selection_id = None
        self.dm_runtime_state: dict[str, Any] = {"clip_overrides": {}, "skip_ranges": [], "meta": {}}
        self.player_battle_follow_dm_camera = True
        self.player_battle_follow_dm_zoom = False
        self.player_battle_follow_dm_stage = True
        self._project_load_generation = 0
        self.player_battle_locked_stage_id: Union[str, None] = None
        self._player_battle_locked_encounter_id: Union[tuple[int, str], None] = None
        self.player_battle_preserve_aspect = True
        self._hotkey_settings = QSettings("D&D Campaign Presenter", "D&D Campaign Presenter")
        self._movement_count_mode = self._normalize_movement_count_mode(
            self._hotkey_settings.value(
                MOVEMENT_COUNT_SETTINGS_KEY,
                MOVEMENT_COUNT_MODE_DEFAULT,
                type=str,
            )
        )
        if self._hotkey_settings.contains(REDUCED_DECORATION_SETTINGS_KEY):
            set_reduced_decoration(
                self._hotkey_settings.value(REDUCED_DECORATION_SETTINGS_KEY, False, type=bool)
            )
        self._hotkey_actions: dict[str, dict[str, Any]] = {}
        self._hotkey_action_order: list[str] = []
        self._custom_hotkeys: dict[str, str] = {}


        self._set_initial_window_title()
        self.setGeometry(100, 100, 1200, 850) 
        restore_window_geometry(self, "main_window")

        self._create_menu_bar()
        self._create_central_widget() 
        self._create_status_bar()
        apply_v13_theme(self, "mixed")
        self._update_editing_controls_for_mode()
        if self._audio_startup_error or not self._is_mixer_ready():
            QTimer.singleShot(0, lambda: self._show_audio_unavailable_warning_once("startup"))
        QTimer.singleShot(2500, self._maybe_start_background_update_check)
        QTimer.singleShot(5000, cleanup_stale_update_dirs)


    def _set_initial_window_title(self):
        self.setWindowTitle("D&D Campaign Presenter - New Project")

    def mark_project_as_modified(self, modified=True):
        if self.project_modified == modified: return
        self.project_modified = modified
        title = self.windowTitle()
        if modified and not title.endswith("*"): self.setWindowTitle(title + "*")
        elif not modified and title.endswith("*"): self.setWindowTitle(title[:-1])

    def _is_mixer_ready(self) -> bool:
        try:
            return bool(pygame.mixer.get_init())
        except Exception:
            return False

    def _show_audio_unavailable_warning_once(self, context: str):
        if self._audio_warning_shown_once:
            return
        self._audio_warning_shown_once = True
        detail_text = f"\n\nAudio system error: {self._audio_startup_error}" if self._audio_startup_error else ""
        QMessageBox.warning(
            self,
            "Audio Unavailable",
            f"Audio playback is unavailable during {context}. The app will continue without audio.{detail_text}"
        )

    def _call_slot_with_compatible_args(self, slot: Callable[..., Any], signal_args: tuple[Any, ...]) -> Any:
        try:
            signature = inspect.signature(slot)
        except (TypeError, ValueError):
            return slot()
        parameters = tuple(signature.parameters.values())
        accepts_varargs = any(
            parameter.kind == inspect.Parameter.VAR_POSITIONAL for parameter in parameters
        )
        if accepts_varargs:
            return slot(*signal_args)

        positional_param_count = sum(
            1
            for parameter in parameters
            if parameter.kind in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )
        )
        return slot(*signal_args[:positional_param_count])

    def _handle_unexpected_slot_exception(self, slot_name: str, error: Exception):
        print(f"ERROR: Unhandled exception in UI slot '{slot_name}': {error}")
        traceback.print_exc()
        if self._slot_exception_dialog_active:
            return
        self._slot_exception_dialog_active = True
        try:
            error_text = str(error) if str(error) else repr(error)
            QMessageBox.critical(
                self,
                "Unexpected Error",
                (
                    f"An unexpected error occurred in '{slot_name}'.\n\n"
                    f"{error_text}\n\n"
                    "The app recovered without closing."
                ),
            )
        finally:
            self._slot_exception_dialog_active = False

    def _connect_safe(self, signal: Any, slot: Callable[..., Any], slot_name: str):
        def guarded_slot(*args: Any):
            try:
                return self._call_slot_with_compatible_args(slot, args)
            except Exception as e:
                self._handle_unexpected_slot_exception(slot_name, e)
                return None

        signal.connect(guarded_slot)

    @staticmethod
    def _shortcut_to_text(
        sequence: QKeySequence | str,
        text_format: QKeySequence.SequenceFormat = QKeySequence.SequenceFormat.PortableText,
    ) -> str:
        if isinstance(sequence, str):
            sequence = QKeySequence.fromString(sequence.strip(), QKeySequence.SequenceFormat.PortableText)
        if not isinstance(sequence, QKeySequence):
            return ""
        return sequence.toString(text_format)

    @staticmethod
    def _action_display_text(action: QAction) -> str:
        return action.text().replace("&", "").strip()

    def _register_hotkey_action(self, action_id: str, menu_name: str, action: QAction) -> None:
        if not action_id or action is None:
            return
        if action_id not in self._hotkey_action_order:
            self._hotkey_action_order.append(action_id)
        action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        if action not in self.actions():
            self.addAction(action)
        self._hotkey_actions[action_id] = {
            "menu": menu_name,
            "action": action,
            "base_shortcuts": list(action.shortcuts()),
        }

    def _load_custom_hotkeys(self) -> None:
        self._custom_hotkeys = {}
        for action_id in self._hotkey_action_order:
            saved_value = self._hotkey_settings.value(f"hotkeys/{action_id}", "", type=str)
            shortcut_text = self._shortcut_to_text(saved_value or "")
            self._custom_hotkeys[action_id] = shortcut_text
            self._apply_registered_action_shortcuts(action_id)

    def _apply_registered_action_shortcuts(self, action_id: str) -> None:
        entry = self._hotkey_actions.get(action_id)
        if not entry:
            return
        action = entry.get("action")
        if not isinstance(action, QAction):
            return
        shortcuts = list(entry.get("base_shortcuts", []))
        existing_texts = {self._shortcut_to_text(sequence) for sequence in shortcuts}
        custom_text = self._custom_hotkeys.get(action_id, "")
        if custom_text:
            custom_sequence = QKeySequence.fromString(
                custom_text, QKeySequence.SequenceFormat.PortableText
            )
            normalized_custom_text = self._shortcut_to_text(custom_sequence)
            if normalized_custom_text and normalized_custom_text not in existing_texts:
                shortcuts.append(custom_sequence)
        action.setShortcuts(shortcuts)
        action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)

    def _build_reserved_shortcut_map(self) -> dict[str, str]:
        reserved: dict[str, str] = {}
        for action_id in self._hotkey_action_order:
            entry = self._hotkey_actions.get(action_id, {})
            action = entry.get("action")
            if not isinstance(action, QAction):
                continue
            owner = f"{entry.get('menu', '')} -> {self._action_display_text(action)}"
            for sequence in entry.get("base_shortcuts", []):
                shortcut_text = self._shortcut_to_text(sequence)
                if shortcut_text:
                    reserved[shortcut_text] = owner
        return reserved

    def _build_hotkey_dialog_entries(self) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for action_id in self._hotkey_action_order:
            entry = self._hotkey_actions.get(action_id)
            if not entry:
                continue
            action = entry.get("action")
            if not isinstance(action, QAction):
                continue
            entries.append(
                {
                    "id": action_id,
                    "menu": str(entry.get("menu", "")),
                    "command": self._action_display_text(action),
                    "builtin_shortcuts": list(entry.get("base_shortcuts", [])),
                    "custom_shortcut": self._custom_hotkeys.get(action_id, ""),
                }
            )
        return entries

    def _find_hotkey_conflict_message(self, custom_hotkeys: dict[str, str]) -> str:
        reserved_shortcuts = self._build_reserved_shortcut_map()
        action_names: dict[str, str] = {}
        for action_id in self._hotkey_action_order:
            entry = self._hotkey_actions.get(action_id, {})
            action = entry.get("action")
            command_name = self._action_display_text(action) if isinstance(action, QAction) else action_id
            action_names[action_id] = f"{entry.get('menu', '')} -> {command_name}"
        return find_hotkey_conflict_message(
            custom_hotkeys,
            reserved_shortcuts,
            action_names,
            self._hotkey_action_order,
        )

    def _save_custom_hotkeys(self, custom_hotkeys: dict[str, str]) -> bool:
        conflict_message = self._find_hotkey_conflict_message(custom_hotkeys)
        if conflict_message:
            QMessageBox.warning(self, "Hotkey Conflict", conflict_message)
            return False

        normalized_hotkeys: dict[str, str] = {}
        for action_id in self._hotkey_action_order:
            normalized_text = self._shortcut_to_text(str(custom_hotkeys.get(action_id, "") or ""))
            normalized_hotkeys[action_id] = normalized_text
            if normalized_text:
                self._hotkey_settings.setValue(f"hotkeys/{action_id}", normalized_text)
            else:
                self._hotkey_settings.remove(f"hotkeys/{action_id}")
        self._hotkey_settings.sync()
        self._custom_hotkeys = normalized_hotkeys
        for action_id in self._hotkey_action_order:
            self._apply_registered_action_shortcuts(action_id)
        return True

    @pyqtSlot()
    def _show_hotkey_settings(self) -> None:
        dialog = HotkeySettingsDialog(
            self._build_hotkey_dialog_entries(),
            self._build_reserved_shortcut_map(),
            self,
        )
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            shortcuts = dialog.get_shortcuts()
        finally:
            dialog.deleteLater()
        if self._save_custom_hotkeys(shortcuts) and self._status_bar:
            self._status_bar.showMessage("Hotkey settings saved.", 4000)

    def _create_menu_bar(self):
        menu_bar = self.menuBar()
        menu_bar.setNativeMenuBar(True)
        # File Menu
        file_menu = menu_bar.addMenu("&File")
        new_action = QAction("&New Project", self)
        new_action.setShortcuts(QKeySequence.StandardKey.New)
        self._connect_safe(new_action.triggered, self.new_project, "new_project")
        self._register_hotkey_action("file.new_project", "File", new_action)
        load_action = QAction("&Load Project...", self)
        load_action.setShortcuts(QKeySequence.StandardKey.Open)
        self._connect_safe(load_action.triggered, self.load_project, "load_project")
        self._register_hotkey_action("file.load_project", "File", load_action)
        save_action = QAction("&Save Project", self)
        save_action.setShortcuts(QKeySequence.StandardKey.Save)
        self._connect_safe(save_action.triggered, self.save_project, "save_project")
        self._register_hotkey_action("file.save_project", "File", save_action)
        save_as_action = QAction("Save Project &As...", self)
        save_as_action.setShortcuts(QKeySequence.StandardKey.SaveAs)
        self._connect_safe(save_as_action.triggered, self.save_project_as, "save_project_as")
        self._register_hotkey_action("file.save_project_as", "File", save_as_action)
        self.import_assets_action = QAction("&Import Assets...", self)
        self._register_hotkey_action("file.import_assets", "File", self.import_assets_action)
        exit_action = QAction("E&xit", self)
        exit_action.setShortcuts(QKeySequence.StandardKey.Quit)
        exit_action.triggered.connect(self.close)
        self._register_hotkey_action("file.exit", "File", exit_action)
        file_menu.addActions([new_action, load_action, save_action, save_as_action])
        file_menu.addSeparator()
        file_menu.addAction(self.import_assets_action)
        file_menu.addSeparator()
        file_menu.addAction(exit_action)
        
        # Edit Menu
        edit_menu = menu_bar.addMenu("&Edit")
        self.manage_profiles_action = QAction("Manage Token &Profiles...", self)
        self._connect_safe(
            self.manage_profiles_action.triggered,
            self._show_profile_manager,
            "_show_profile_manager",
        )
        edit_menu.addAction(self.manage_profiles_action)
        self._register_hotkey_action("edit.manage_token_profiles", "Edit", self.manage_profiles_action)

        self.insert_encounter_action = QAction("&Insert Encounter...", self)
        self._connect_safe(
            self.insert_encounter_action.triggered,
            self.prompt_and_insert_encounter,
            "prompt_and_insert_encounter",
        )
        edit_menu.addAction(self.insert_encounter_action)
        self._register_hotkey_action("edit.insert_encounter", "Edit", self.insert_encounter_action)
        
        self.delete_clip_action = QAction("&Delete Selected Clip", self, shortcut=QKeySequence(Qt.Key.Key_Backspace)) 
        self._connect_safe(
            self.delete_clip_action.triggered,
            self._handle_delete_selected_clip,
            "_handle_delete_selected_clip",
        )
        self.delete_clip_action.setEnabled(False) 
        edit_menu.addAction(self.delete_clip_action)
        self._register_hotkey_action("edit.delete_selected_clip", "Edit", self.delete_clip_action)

        edit_menu.addSeparator()
        self.hotkey_settings_action = QAction("&Hotkey Settings...", self)
        self._connect_safe(
            self.hotkey_settings_action.triggered,
            self._show_hotkey_settings,
            "_show_hotkey_settings",
        )
        edit_menu.addAction(self.hotkey_settings_action)
        self._register_hotkey_action("edit.hotkey_settings", "Edit", self.hotkey_settings_action)

        # View Menu
        self.view_menu = view_menu = menu_bar.addMenu("&View")
        self.toggle_presentation_action = QAction("Start Presentation Session", self)
        self._connect_safe(
            self.toggle_presentation_action.triggered,
            self._toggle_presentation_session,
            "_toggle_presentation_session",
        )
        view_menu.addAction(self.toggle_presentation_action)
        self._register_hotkey_action("view.toggle_presentation_session", "View", self.toggle_presentation_action)
        self.open_dm_panel_action = QAction("Open DM Control Panel", self)
        self._connect_safe(
            self.open_dm_panel_action.triggered,
            self._open_dm_control_panel,
            "_open_dm_control_panel",
        )
        view_menu.addAction(self.open_dm_panel_action)
        self._register_hotkey_action("view.open_dm_control_panel", "View", self.open_dm_panel_action)
        self.manage_initiative_action = QAction("Manage &Initiative...", self)
        self._connect_safe(
            self.manage_initiative_action.triggered,
            self._handle_dm_initiative_manager_requested,
            "_handle_dm_initiative_manager_requested",
        )
        view_menu.addAction(self.manage_initiative_action)
        self._register_hotkey_action("view.manage_initiative", "View", self.manage_initiative_action)
        self.full_manual_action = QAction("Full Manual", self)
        self.full_manual_action.setCheckable(True)
        self.full_manual_action.setToolTip(
            "Enable every manual combat control for the active encounter. Configure a hotkey in Edit → Hotkey Settings."
        )
        self._connect_safe(
            self.full_manual_action.toggled,
            self._handle_full_manual_action_toggled,
            "_handle_full_manual_action_toggled",
        )
        view_menu.addAction(self.full_manual_action)
        self._register_hotkey_action("view.full_manual", "View", self.full_manual_action)
        self.show_grid_coords_action = QAction("Show Grid Coordinates", self)
        self.show_grid_coords_action.setCheckable(True)
        self.show_grid_coords_action.setChecked(True)
        self.show_grid_coords_action.setEnabled(False)
        view_menu.addAction(self.show_grid_coords_action)
        self._register_hotkey_action("view.show_grid_coords", "View", self.show_grid_coords_action)
        self.reduced_decoration_action = QAction("Reduced Decoration", self)
        self.reduced_decoration_action.setCheckable(True)
        self.reduced_decoration_action.setChecked(reduced_decoration(self))
        self.reduced_decoration_action.setToolTip(
            "Use simpler flat surfaces and disable decorative textures and animations."
        )
        self._connect_safe(
            self.reduced_decoration_action.toggled,
            self._handle_reduced_decoration_toggled,
            "_handle_reduced_decoration_toggled",
        )
        view_menu.addAction(self.reduced_decoration_action)
        self._register_hotkey_action("view.reduced_decoration", "View", self.reduced_decoration_action)
        view_menu.addSeparator()
        self.player_view_windowed_action = QAction("Player View: Windowed Mode (Screen Share)", self)
        self.player_battle_show_coords_action = QAction("Player Battle: Show Grid Coordinates", self)
        for action, key, action_id, handler in (
            (self.player_view_windowed_action, PLAYER_VIEW_WINDOWED_SETTINGS_KEY,
             "view.player_view_windowed", self._set_player_windowed),
            (self.player_battle_show_coords_action, PLAYER_BATTLE_SHOW_COORDS_SETTINGS_KEY,
             "view.player_battle_show_coords", self._set_player_coordinates),
        ):
            action.setCheckable(True)
            action.setChecked(self._hotkey_settings.value(key, False, type=bool))
            self._connect_safe(action.toggled, handler, handler.__name__)
            view_menu.addAction(action)
            self._register_hotkey_action(action_id, "View", action)

        self.player_battle_follow_dm_stage_action = QAction("Player Battle: Follow DM Stage", self)
        self.player_battle_follow_dm_stage_action.setCheckable(True)
        self.player_battle_follow_dm_stage_action.setChecked(self.player_battle_follow_dm_stage)
        self._connect_safe(
            self.player_battle_follow_dm_stage_action.toggled,
            self._handle_player_battle_follow_dm_stage_toggled,
            "_handle_player_battle_follow_dm_stage_toggled",
        )
        view_menu.addAction(self.player_battle_follow_dm_stage_action)
        self._register_hotkey_action(
            "view.player_battle_follow_dm_stage",
            "View",
            self.player_battle_follow_dm_stage_action,
        )
        self.player_battle_follow_dm_camera_action = QAction("Player Battle: Follow DM Camera", self)
        self.player_battle_follow_dm_camera_action.setCheckable(True)
        self.player_battle_follow_dm_camera_action.setChecked(self.player_battle_follow_dm_camera)
        self._connect_safe(
            self.player_battle_follow_dm_camera_action.toggled,
            self._handle_player_battle_follow_dm_camera_toggled,
            "_handle_player_battle_follow_dm_camera_toggled",
        )
        view_menu.addAction(self.player_battle_follow_dm_camera_action)
        self._register_hotkey_action(
            "view.player_battle_follow_dm_camera",
            "View",
            self.player_battle_follow_dm_camera_action,
        )
        self.player_battle_follow_dm_zoom_action = QAction("Player Battle: Follow DM Zoom", self)
        self.player_battle_follow_dm_zoom_action.setCheckable(True)
        self.player_battle_follow_dm_zoom_action.setChecked(self.player_battle_follow_dm_zoom)
        self._connect_safe(
            self.player_battle_follow_dm_zoom_action.toggled,
            self._handle_player_battle_follow_dm_zoom_toggled,
            "_handle_player_battle_follow_dm_zoom_toggled",
        )
        view_menu.addAction(self.player_battle_follow_dm_zoom_action)
        self._register_hotkey_action(
            "view.player_battle_follow_dm_zoom",
            "View",
            self.player_battle_follow_dm_zoom_action,
        )
        self.player_battle_preserve_aspect_action = QAction("Player Battle: Preserve Aspect Ratio", self)
        self.player_battle_preserve_aspect_action.setCheckable(True)
        self.player_battle_preserve_aspect_action.setChecked(self.player_battle_preserve_aspect)
        self._connect_safe(
            self.player_battle_preserve_aspect_action.toggled,
            self._handle_player_battle_preserve_aspect_toggled,
            "_handle_player_battle_preserve_aspect_toggled",
        )
        view_menu.addAction(self.player_battle_preserve_aspect_action)
        self._register_hotkey_action(
            "view.player_battle_preserve_aspect",
            "View",
            self.player_battle_preserve_aspect_action,
        )

        help_menu = menu_bar.addMenu("&Help")
        self.user_manual_action = QAction("&User Manual", self)
        self._connect_safe(self.user_manual_action.triggered, self._show_user_manual, "_show_user_manual")
        help_menu.addAction(self.user_manual_action)
        self._register_hotkey_action("help.user_manual", "Help", self.user_manual_action)
        help_menu.addSeparator()
        self.feedback_notes_action = QAction("&Feedback Notes...", self)
        self._connect_safe(
            self.feedback_notes_action.triggered,
            self._show_feedback_notes,
            "_show_feedback_notes",
        )
        help_menu.addAction(self.feedback_notes_action)
        self._register_hotkey_action("help.feedback_notes", "Help", self.feedback_notes_action)
        help_menu.addSeparator()
        self.check_updates_action = QAction("Check for &Updates...", self)
        self._connect_safe(
            self.check_updates_action.triggered,
            self._show_update_dialog,
            "_show_update_dialog",
        )
        help_menu.addAction(self.check_updates_action)
        self._register_hotkey_action("help.check_updates", "Help", self.check_updates_action)
        self._load_custom_hotkeys()


    def _create_central_widget(self):
        self.stacked_widget = QStackedWidget()
        self.setCentralWidget(self.stacked_widget)
        
        self.presentation_widget = LeatherFrame()
        workbench = QVBoxLayout(self.presentation_widget)
        workbench.setContentsMargins(0, 0, 0, 0)
        workbench.setSpacing(CONTROL_GAP)
        workbench.addWidget(self._create_workbench_header())

        self.workbench_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.workbench_splitter.setChildrenCollapsible(False)
        self.asset_bin = AssetBinWidget()
        self.view_menu.addSeparator()
        self.asset_bin.install_layout_menu(self.view_menu, self._hotkey_settings)
        self.workbench_splitter.addWidget(self.asset_bin)
        self.workbench_splitter.addWidget(self._create_scene_preview())
        self.workbench_splitter.addWidget(self._create_clip_inspector())
        self.workbench_splitter.setHandleWidth(8)
        for index in (0, 1, 2):
            self.workbench_splitter.setStretchFactor(index, 1)
        self.workbench_splitter.setSizes([260, 480, 260])
        workbench.addWidget(self.workbench_splitter, 7)

        timeline_well = QFrame()
        timeline_well.setObjectName("timelineWell")
        timeline_well.setStyleSheet(
            "QFrame#timelineWell { background: #1c2020; border: 1px solid #947549; border-radius: 7px; }"
        )
        timeline_well.setContentsMargins(8, 8, 8, 8)
        timeline_layout = QVBoxLayout(timeline_well)
        timeline_layout.setContentsMargins(0, 0, 0, 0)
        self.timeline_editor = TimelineEditorWidget(
            asset_bin_ref=self.asset_bin, token_profiles_ref=self.token_profiles
        )
        timeline_layout.addWidget(self.timeline_editor)
        workbench.addWidget(timeline_well, 3)

        self.stacked_widget.addWidget(self.presentation_widget)

        # --- Battle Map View ---
        self.battle_map_widget = BattleMapWidget(
            token_profiles_ref=self.token_profiles,
            token_asset_path_supplier=(self.asset_bin.get_token_asset_paths if self.asset_bin else None),
        )
        self.battle_map_widget.set_player_grid_coords_visible(self.player_battle_show_coords_action.isChecked())
        self.battle_map_widget.set_movement_count_mode(self._movement_count_mode)
        self.show_grid_coords_action.toggled.connect(self.battle_map_widget._set_grid_coordinate_labels_visible)
        self.live_workspace = LiveBattleWorkspace(
            self.battle_map_widget,
            self.show_grid_coords_action,
            {
                "Follow Stage": self.player_battle_follow_dm_stage_action,
                "Follow Camera": self.player_battle_follow_dm_camera_action,
                "Follow Zoom": self.player_battle_follow_dm_zoom_action,
                "Preserve Aspect": self.player_battle_preserve_aspect_action,
            },
            self._open_dm_control_panel,
        )
        self.stacked_widget.addWidget(self.live_workspace)

        self.stacked_widget.setCurrentIndex(PRESENTATION_VIEW_INDEX)
        self.stacked_widget.currentChanged.connect(self._handle_workspace_mode_changed)
        self._connect_signals()

    def _handle_workspace_mode_changed(self, index):
        in_battle = index == BATTLE_MAP_VIEW_INDEX
        self.show_grid_coords_action.setEnabled(in_battle)
        self._update_workbench_mode()
        if in_battle:
            self._update_hover_time("")
            self._ensure_dm_control_panel()
            self._sync_dm_panel_from_timeline()
            self.live_workspace.refresh_combat()
            self.live_workspace.refresh_manual()
        else:
            self.battle_map_widget.clear_live_encounter()
            self.live_workspace.refresh_combat()
            self.live_workspace.miniature.show_frame(None, "Presentation inactive")

    def _create_workbench_header(self):
        header = LeatherFrame(show_corners=True, green=True)
        header.setContentsMargins(14, 6, 14, 6)
        row = QHBoxLayout(header)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(CONTROL_GAP)
        self.workbench_title = CampaignTitle()
        self.windowTitleChanged.connect(self._update_workbench_title)
        self._update_workbench_title()
        row.addWidget(self.workbench_title, 1)
        self.presentation_button = EnamelButton("Start Presentation", variant="primary", icon_name="play")
        self.presentation_button.setMinimumSize(230, 44)
        self.presentation_button.clicked.connect(self.toggle_presentation_action.trigger)
        row.addWidget(self.presentation_button)
        return header

    def _update_workbench_title(self):
        filename = os.path.basename(self.current_project_path) if self.current_project_path else ""
        title = campaign_name(filename)
        self.workbench_title.setText(title + (" *" if self.project_modified else ""))
        self.workbench_title.setToolTip(filename or title)

    def _create_scene_preview(self):
        panel = FramedBrassPanel("SCENE PREVIEW", body_surface="felt", bare_header=True)
        column = panel.content_layout
        column.setSpacing(10)
        frame = WalnutFrame(oiled=True)
        frame.setContentsMargins(14, 14, 14, 14)
        inset = QVBoxLayout(frame)
        inset.setContentsMargins(0, 0, 0, 0)
        self.preview_label = _ScenePreview()
        self.preview_label.setStyleSheet(
            "background: #17110D; border: 1.5px solid #8D6E3E; border-radius: 5px;"
        )
        self.preview_label.setMinimumHeight(120)
        self.preview_label.setToolTip("No scene selected")
        inset.addWidget(self.preview_label)
        column.addWidget(frame, 1)

        transport = QHBoxLayout()
        transport.setSpacing(CONTROL_GAP)
        self.play_button = EnamelButton("Play", variant="primary", icon_name="play")
        self.play_button.setMinimumWidth(self.play_button.fontMetrics().horizontalAdvance("Pause") + 46)
        self.stop_button = EnamelButton("Stop", variant="secondary", icon_name="stop")
        self.next_scene_button = EnamelButton("Next Scene", variant="secondary", icon_name="next-scene")
        self.transport_timecode = QLabel("0:00.00")
        self.transport_timecode.setFont(ui_font(12, tabular=True))
        self.transport_timecode.setMinimumSize(88, 34)
        self.transport_timecode.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.transport_timecode.setStyleSheet(
            f"background: #1F1611; border: 1px solid {BRASS_MID}; border-radius: 5px; padding: 4px 8px;"
        )
        for button in (self.play_button, self.stop_button, self.next_scene_button):
            button.setMinimumHeight(34)
            button.setMinimumWidth(max(button.minimumWidth(), button.sizeHint().width()))
            transport.addWidget(button, 1)
        transport.addWidget(self.transport_timecode)
        column.addLayout(transport)
        return panel

    def _create_clip_inspector(self):
        self.clip_inspector = FramedBrassPanel("CLIP INSPECTOR", body_surface="parchment", bare_header=True)
        self.clip_properties_container_mw = self.clip_inspector.body
        layout = self.clip_inspector.content_layout
        layout.addWidget(BrassDivider())
        self.inspector_clip_name = _ElidedLabel()
        self.inspector_clip_name.setFont(heading_font(15, bold=True))
        self.inspector_clip_name.set_full_text("No clip selected")
        layout.addWidget(self.inspector_clip_name)
        self.inspector_clip_kind = ScopeBadge("No Clip Selected")
        layout.addWidget(self.inspector_clip_kind, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addSpacing(8)

        self.clip_time_fields_container_mw = QWidget()
        form = QFormLayout(self.clip_time_fields_container_mw)
        form.setContentsMargins(0, 0, 0, 0)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.clip_start_time_input_mw = QLineEdit()
        self.clip_duration_input_mw = QLineEdit()
        for label, field, placeholder in (
            ("Start", self.clip_start_time_input_mw, "M:SS.hh"),
            ("Duration", self.clip_duration_input_mw, "S.hh"),
        ):
            field.setPlaceholderText(placeholder)
            field.setFont(ui_font(12, tabular=True))
            field.setMinimumWidth(76)
            field_label = QLabel(label)
            field_label.setFont(heading_font(12))
            field_label.setBuddy(field)
            form.addRow(field_label, field)
        layout.addWidget(self.clip_time_fields_container_mw)
        layout.addSpacing(6)
        self.insert_encounter_button = EnamelButton(
            "Insert Encounter...", variant="secondary", surface="light", icon_name="crossed-swords"
        )
        self.insert_encounter_button.setToolTip("Insert battle encounter marker")
        self.edit_encounter_button = EnamelButton("Edit Encounter", surface="light", icon_name="crossed-swords")
        self.edit_encounter_button.hide()
        layout.addWidget(self.edit_encounter_button)
        self.delete_selected_clip_button = EnamelButton(
            "Delete Clip", variant="destructive", surface="light", icon_name="trash"
        )
        self.dm_panel_button = EnamelButton("DM Panel", surface="light", icon_name="panel-dock")
        self.dm_panel_button.clicked.connect(self.open_dm_panel_action.trigger)
        for button in (self.delete_selected_clip_button, self.dm_panel_button, self.insert_encounter_button):
            button.setMinimumHeight(38)
            layout.addWidget(button)
        self.inspector_art = QSvgWidget()
        self.inspector_art.renderer().setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.inspector_art.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.inspector_art.setMaximumHeight(86)
        layout.addWidget(self.inspector_art, 1)
        return self.clip_inspector

    def _handle_reduced_decoration_toggled(self, enabled: bool) -> None:
        flag = bool(enabled)
        self._hotkey_settings.setValue(REDUCED_DECORATION_SETTINGS_KEY, flag)
        set_reduced_decoration(flag)
        if hasattr(self, "inspector_art") and self.inspector_art is not None:
            has_clip = bool(
                self.timeline_editor and getattr(self.timeline_editor, "selected_clip_data", None)
            )
            self.inspector_art.setVisible(has_clip and not flag)

    @staticmethod
    def _normalize_movement_count_mode(mode: Any) -> str:
        return mode if isinstance(mode, str) and mode in MOVEMENT_COUNT_MODES else MOVEMENT_COUNT_MODE_DEFAULT

    def _create_status_bar(self):
        self._status_bar = QStatusBar(self)
        self.setStatusBar(self._status_bar)
        self._status_bar.setStyleSheet(
            "QStatusBar { background: qlineargradient(x1:0, y1:0, x2:0, y2:1,"
            f" stop:0 {LEATHER_BASE}, stop:1 {LEATHER_DEEP}); color: {INK_ON_DARK};"
            f" border-top: 1px solid {BRASS_DARK}; }}"
            "QStatusBar::item { border: none; }"
        )
        self._status_bar.setContentsMargins(14, 0, 14, 0)
        # Give idle status-bar space back to the timeline. Timed notices and
        # persistent battle placement progress still use QStatusBar.showMessage.
        self._status_bar.hide()
        self._status_bar.messageChanged.connect(lambda text: self._status_bar.setVisible(bool(text)))
        ruler = self.timeline_editor.ruler_frame
        self.hover_time_label = QLabel(ruler)
        self.hover_time_label.setGeometry(0, 0, ruler.label_offset - 6, ruler.height())
        self.hover_time_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hover_time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hover_time_label.setFont(ui_font(11, tabular=True))
        self.hover_time_label.setStyleSheet(f"color: {BRASS_BRIGHT}; background: transparent;")

    def _preferred_player_screen(self):
        screens = QGuiApplication.screens()
        if len(screens) >= 2:
            return screens[1]
        if screens:
            return screens[0]
        return None

    def _is_window_visible_on_any_screen(self, window: QWidget) -> bool:
        frame_rect = window.frameGeometry()
        if frame_rect.isNull() or frame_rect.width() <= 0 or frame_rect.height() <= 0:
            return False
        for screen in QGuiApplication.screens():
            if screen.availableGeometry().intersects(frame_rect):
                return True
        return False

    def _move_window_to_active_screen_center(self, window: QWidget):
        target_screen = None
        window_handle = self.windowHandle()
        if window_handle and window_handle.screen():
            target_screen = window_handle.screen()
        if target_screen is None:
            target_screen = QGuiApplication.primaryScreen()
        if target_screen is None:
            return

        available = target_screen.availableGeometry()
        target_x = available.x() + max(0, (available.width() - window.width()) // 2)
        target_y = available.y() + max(0, (available.height() - window.height()) // 2)
        window.move(target_x, target_y)

    def _restore_and_focus_window(self, window: QWidget):
        if window.windowState() & Qt.WindowState.WindowMinimized:
            window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
            window.showNormal()
        else:
            window.show()

        if not self._is_window_visible_on_any_screen(window):
            self._move_window_to_active_screen_center(window)
            window.show()

        window.raise_()
        window.activateWindow()

    @pyqtSlot()
    def _toggle_presentation_session(self):
        if self.is_presentation_session_active:
            self._exit_presentation_session()
        else:
            self._enter_presentation_session()

    @pyqtSlot(bool)
    def _handle_full_manual_action_toggled(self, enabled: bool) -> None:
        if not self.battle_map_widget or not self.stacked_widget or self.stacked_widget.currentIndex() != BATTLE_MAP_VIEW_INDEX:
            self._sync_full_manual_action(False)
            if self._status_bar:
                self._status_bar.showMessage("Full Manual is available while an encounter is open.", 4000)
            return
        self.battle_map_widget.set_full_manual_mode(bool(enabled))

    @pyqtSlot(bool)
    def _handle_full_manual_mode_changed(self, enabled: bool) -> None:
        self._sync_full_manual_action(bool(enabled))
        self.mark_project_as_modified(True)
        self._sync_dm_panel_from_timeline()
        self._request_player_battle_snapshot_refresh()
        if self._status_bar:
            self._status_bar.showMessage(
                "Full Manual enabled." if enabled else "Full Manual disabled; individual controls remain in effect.",
                3500,
            )

    @pyqtSlot()
    def _handle_manual_controls_changed(self) -> None:
        self.mark_project_as_modified(True)
        self._sync_dm_panel_from_timeline()
        self._request_player_battle_snapshot_refresh()

    @pyqtSlot(bool)
    def _handle_dm_full_manual_mode_toggled(self, enabled: bool) -> None:
        if not self.battle_map_widget or not self.stacked_widget:
            return
        if self.stacked_widget.currentIndex() != BATTLE_MAP_VIEW_INDEX:
            return
        self.battle_map_widget.set_full_manual_mode(bool(enabled))

    @pyqtSlot(str, bool)
    def _handle_dm_manual_control_toggled(self, control_id: str, enabled: bool) -> None:
        if not self.battle_map_widget or not self.stacked_widget:
            return
        if self.stacked_widget.currentIndex() != BATTLE_MAP_VIEW_INDEX:
            return
        self.battle_map_widget.set_manual_control_enabled(control_id, bool(enabled))

    def _sync_full_manual_action(self, enabled: bool) -> None:
        if self.full_manual_action is None:
            return
        self.full_manual_action.blockSignals(True)
        self.full_manual_action.setChecked(bool(enabled))
        self.full_manual_action.blockSignals(False)

    def _set_player_coordinates(self, enabled: bool):
        self._hotkey_settings.setValue(PLAYER_BATTLE_SHOW_COORDS_SETTINGS_KEY, enabled)
        self.battle_map_widget.set_player_grid_coords_visible(enabled)
        self._refresh_player_view_for_current_mode()

    def _set_player_windowed(self, enabled: bool):
        self._hotkey_settings.setValue(PLAYER_VIEW_WINDOWED_SETTINGS_KEY, enabled)
        if self.is_presentation_session_active:
            self._show_player_window()
            self._refresh_player_view_for_current_mode()

    def _show_player_window(self):
        window = self.player_view_window
        screen = self._preferred_player_screen()
        if screen:
            window.setScreen(screen)
        if self.player_view_windowed_action.isChecked():
            window.show_windowed(screen)
        else:
            if screen:
                window.setGeometry(screen.geometry())
            window.showFullScreen()

    def _enter_presentation_session(self):
        if self.player_view_window is None:
            self.player_view_window = PlayerViewWindow()
        self.player_view_window.installEventFilter(self)
        self._show_player_window()

        self.is_presentation_session_active = True
        if self.toggle_presentation_action:
            self.toggle_presentation_action.setText("End Presentation Session")
        self._update_editing_controls_for_mode()

        if self.stacked_widget and self.stacked_widget.currentIndex() == BATTLE_MAP_VIEW_INDEX:
            self.player_battle_sync_timer.start()
        else:
            self.player_battle_sync_timer.stop()
        self._refresh_player_view_for_current_mode()

    def _exit_presentation_session(self) -> bool:
        if not self._resolve_dm_overrides_on_session_end():
            return False
        self.player_battle_sync_timer.stop()
        self.player_battle_refresh_debounce_timer.stop()
        self.is_presentation_session_active = False
        self.live_workspace.miniature.show_frame(None, "Presentation inactive")
        if self.toggle_presentation_action:
            self.toggle_presentation_action.setText("Start Presentation Session")
        if self.player_view_window:
            self.player_view_window.clear_display()
            self.player_view_window.hide()
        self._update_editing_controls_for_mode()
        return True

    def _ensure_dm_control_panel(self) -> Union[DMControlPanelDialog, None]:
        if self.dm_control_panel is None:
            self.dm_control_panel = DMControlPanelDialog(self)
            self._connect_safe(
                self.dm_control_panel.runtimeStateChanged,
                self._handle_dm_runtime_state_changed,
                "_handle_dm_runtime_state_changed",
            )
            self._connect_safe(
                self.dm_control_panel.applyClipChangesRequested,
                self._handle_dm_apply_clip_changes_requested,
                "_handle_dm_apply_clip_changes_requested",
            )
            self._connect_safe(
                self.dm_control_panel.skipRangeCreated,
                self._handle_dm_skip_range_created,
                "_handle_dm_skip_range_created",
            )
            self._connect_safe(
                self.dm_control_panel.playPauseRequested,
                self._handle_dm_play_pause_requested,
                "_handle_dm_play_pause_requested",
            )
            self._connect_safe(
                self.dm_control_panel.endEncounterRequested,
                self._handle_dm_end_encounter_requested,
                "_handle_dm_end_encounter_requested",
            )
            self._connect_safe(
                self.dm_control_panel.openTokenProfileManagerRequested,
                self._handle_dm_open_token_profile_manager_requested,
                "_handle_dm_open_token_profile_manager_requested",
            )
            self._connect_safe(
                self.dm_control_panel.battleTokenSelectionChanged,
                self._handle_dm_battle_token_selection_changed,
                "_handle_dm_battle_token_selection_changed",
            )
            self._connect_safe(
                self.dm_control_panel.battleTokenParticipationChanged,
                self._handle_dm_battle_token_participation_changed,
                "_handle_dm_battle_token_participation_changed",
            )
            self._connect_safe(
                self.dm_control_panel.battleTokenVisibilityChanged,
                self._handle_dm_battle_token_visibility_changed,
                "_handle_dm_battle_token_visibility_changed",
            )
            self._connect_safe(
                self.dm_control_panel.battleTokenMoveStageRequested,
                self._handle_dm_battle_token_move_stage_requested,
                "_handle_dm_battle_token_move_stage_requested",
            )
            self._connect_safe(
                self.dm_control_panel.initiativeManagerRequested,
                self._handle_dm_initiative_manager_requested,
                "_handle_dm_initiative_manager_requested",
            )
            self._connect_safe(
                self.dm_control_panel.movementCountModeChanged,
                self._handle_dm_movement_count_mode_changed,
                "_handle_dm_movement_count_mode_changed",
            )
            self._connect_safe(
                self.dm_control_panel.fogToolSettingsChanged,
                self._handle_dm_fog_tool_settings_changed,
                "_handle_dm_fog_tool_settings_changed",
            )
            self._connect_safe(
                self.dm_control_panel.difficultTerrainToolToggled,
                self._handle_dm_difficult_terrain_tool_toggled,
                "_handle_dm_difficult_terrain_tool_toggled",
            )
            self._connect_safe(
                self.dm_control_panel.fullManualModeToggled,
                self._handle_dm_full_manual_mode_toggled,
                "_handle_dm_full_manual_mode_toggled",
            )
            self._connect_safe(
                self.dm_control_panel.manualControlToggled,
                self._handle_dm_manual_control_toggled,
                "_handle_dm_manual_control_toggled",
            )
            self.dm_control_panel.set_movement_count_mode(self._movement_count_mode)
            self.live_workspace.bind_panel(self.dm_control_panel)
            self.battle_map_widget.paintToolsChanged.connect(self._sync_dm_panel_paint_tools)
            self._sync_dm_panel_paint_tools()
        return self.dm_control_panel

    def _sync_dm_panel_paint_tools(self):
        self.dm_control_panel.set_paint_tool_state(*self.battle_map_widget.get_paint_tool_state())

    @pyqtSlot()
    def _open_dm_control_panel(self):
        panel = self._ensure_dm_control_panel()
        if panel is None:
            return
        try:
            self._sync_dm_panel_from_timeline()
        except Exception as e:
            print(f"Warning: Failed to sync DM panel from timeline before opening: {e}")
            traceback.print_exc()
        self._restore_and_focus_window(panel)

    def _sync_dm_panel_from_timeline(self):
        if not self.timeline_editor or not self.dm_control_panel:
            return
        self.dm_runtime_state = self.timeline_editor.get_dm_runtime_state()
        clip_snapshots = self.timeline_editor.get_dm_clip_snapshot()
        clip_ids = {
            str(entry.get("id"))
            for entry in clip_snapshots
            if isinstance(entry, dict) and isinstance(entry.get("id"), str)
        }
        in_battle_mode = self.stacked_widget.currentIndex() == BATTLE_MAP_VIEW_INDEX
        selected_clip = self.timeline_editor.get_selected_clip_data()
        authored_id = selected_clip.get("id") if isinstance(selected_clip, dict) else None
        panel_id = self.dm_control_panel.get_selected_clip_id()
        candidates = (panel_id, self.active_encounter_clip_id, authored_id) if in_battle_mode else (panel_id, authored_id)
        selected_clip_id = next((clip_id for clip_id in candidates if clip_id in clip_ids), None)
        self.dm_control_panel.set_runtime_state(self.dm_runtime_state)
        self.dm_control_panel.set_clip_snapshot(clip_snapshots)
        self.dm_control_panel.set_playhead_time(self.timeline_editor.current_time_seconds)
        self.dm_control_panel.set_selected_clip_id(selected_clip_id if isinstance(selected_clip_id, str) else None)
        self.dm_control_panel.set_session_controls_state(
            is_timeline_playing=bool(self.timeline_editor.is_playing),
            in_battle_mode=in_battle_mode,
        )
        battle_tokens: list[dict[str, Any]] = []
        selected_battle_token_id: Union[str, None] = None
        if in_battle_mode and self.battle_map_widget:
            battle_snapshot = self.battle_map_widget.get_dm_token_snapshot()
            if isinstance(battle_snapshot, dict):
                snapshot_tokens = battle_snapshot.get("tokens", [])
                if isinstance(snapshot_tokens, list):
                    battle_tokens = [entry for entry in snapshot_tokens if isinstance(entry, dict)]
                raw_selected_token_id = battle_snapshot.get("selected_token_id")
                if isinstance(raw_selected_token_id, str) and raw_selected_token_id:
                    selected_battle_token_id = raw_selected_token_id
        self.dm_control_panel.set_battle_token_state(battle_tokens, selected_battle_token_id)
        if self.battle_map_widget:
            self.dm_control_panel.set_manual_controls_state(
                self.battle_map_widget.is_full_manual_mode_enabled(),
                self.battle_map_widget.get_manual_control_overrides(),
            )
        self.dm_control_panel.set_movement_count_mode(self._movement_count_mode)
        self._sync_dm_panel_paint_tools()
        if self.initiative_manager_dialog and self.initiative_manager_dialog.isVisible() and self.battle_map_widget:
            if not self.initiative_manager_dialog.has_pending_changes():
                self.initiative_manager_dialog.refresh_from_source()

    def _apply_live_battle_music_volume_override(self):
        if not self.battle_music_is_playing or not self._is_mixer_ready():
            return
        if not self.timeline_editor or not self.active_encounter_clip_id:
            return
        try:
            battle_volume = self.timeline_editor.get_effective_battle_music_volume_for_clip(self.active_encounter_clip_id)
            pygame.mixer.music.set_volume(battle_volume)
        except Exception as e:
            print(f"Warning: Failed to apply live battle music volume override: {e}")

    def _get_effective_battle_music_loop_for_clip(self, battle_clip_uid: str) -> bool:
        if not self.timeline_editor or not isinstance(battle_clip_uid, str) or not battle_clip_uid:
            return True
        clip = None
        for clip_entry in self.timeline_editor.timeline_clips:
            if isinstance(clip_entry, dict) and str(clip_entry.get("id")) == battle_clip_uid:
                clip = clip_entry
                break
        if not isinstance(clip, dict):
            return True
        override = self.timeline_editor.get_dm_runtime_state().get("clip_overrides", {}).get(battle_clip_uid, {})
        if isinstance(override, dict) and "battle_music_loop" in override:
            return bool(override["battle_music_loop"])
        return bool(clip.get("battle_music_loop", True))

    def _apply_live_battle_music_loop_override(self):
        if not self.battle_music_is_playing or not self._is_mixer_ready():
            return
        if not self.timeline_editor or not self.active_encounter_clip_id or not self._active_battle_music_path:
            return
        loop_enabled = self._get_effective_battle_music_loop_for_clip(self.active_encounter_clip_id)
        if loop_enabled == self._active_battle_music_loop:
            return
        try:
            from core.audio_waveform import audio_mixer_lock
            current_pos_seconds = max(0.0, pygame.mixer.music.get_pos() / 1000.0)
            pygame.mixer.music.stop()
            with audio_mixer_lock():
                pygame.mixer.music.load(self._active_battle_music_path)
            pygame.mixer.music.set_volume(self.timeline_editor.get_effective_battle_music_volume_for_clip(self.active_encounter_clip_id))
            try:
                pygame.mixer.music.play(loops=-1 if loop_enabled else 0, start=current_pos_seconds)
            except pygame.error:
                pygame.mixer.music.play(loops=-1 if loop_enabled else 0)
            self._active_battle_music_loop = loop_enabled
        except Exception as e:
            print(f"Warning: Failed to apply live battle music loop override: {e}")

    @pyqtSlot()
    def _handle_timeline_dm_runtime_changed(self):
        if not self.timeline_editor:
            return
        self.dm_runtime_state = self.timeline_editor.get_dm_runtime_state()
        self._apply_live_battle_music_volume_override()
        self._apply_live_battle_music_loop_override()
        self._sync_dm_panel_from_timeline()

    @pyqtSlot(dict)
    def _handle_dm_runtime_state_changed(self, runtime_state: dict):
        if not self.timeline_editor:
            return
        self.dm_runtime_state = runtime_state if isinstance(runtime_state, dict) else {"clip_overrides": {}, "skip_ranges": [], "meta": {}}
        self.timeline_editor.set_dm_runtime_state(self.dm_runtime_state)
        self.dm_runtime_state = self.timeline_editor.get_dm_runtime_state()
        self._apply_live_battle_music_volume_override()
        self._apply_live_battle_music_loop_override()

    @pyqtSlot()
    def _handle_dm_apply_clip_changes_requested(self):
        if not self.timeline_editor:
            return
        confirm = QMessageBox.question(
            self,
            "Apply Clip Changes",
            "Apply current DM clip overrides into the campaign timeline now?\n\nSkip ranges will remain session-only.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        apply_result = self.timeline_editor.apply_dm_runtime_to_timeline()
        fields_updated = int(apply_result.get("fields_updated", 0))
        if fields_updated > 0:
            self.mark_project_as_modified(True)
        self.dm_runtime_state = self.timeline_editor.get_dm_runtime_state()
        self._sync_dm_panel_from_timeline()
        QMessageBox.information(
            self,
            "Clip Overrides Applied",
            f"Applied {fields_updated} field change(s) across {apply_result['clips_updated']} clip(s).",
        )

    @pyqtSlot()
    def _handle_dm_skip_range_created(self):
        if self._status_bar:
            self._status_bar.showMessage(
                "DM skip ranges are session-only. Note the hidden section so you can update your authored timeline later.",
                7000,
            )
        if self._skip_range_reminder_shown_once:
            return
        self._skip_range_reminder_shown_once = True
        QMessageBox.information(
            self,
            "Skip Range Reminder",
            "Skip ranges are temporary for this presentation session. Note what you skipped so you can adjust the main campaign timeline if needed.",
        )
        if self.timeline_editor:
            updated_runtime_state = self.timeline_editor.get_dm_runtime_state()
            runtime_meta = updated_runtime_state.setdefault("meta", {})
            runtime_meta["skip_reminder_shown"] = True
            self.timeline_editor.set_dm_runtime_state(updated_runtime_state)

    @pyqtSlot()
    def _handle_dm_play_pause_requested(self):
        if not self.timeline_editor:
            return
        in_battle_mode = bool(self.stacked_widget and self.stacked_widget.currentIndex() == BATTLE_MAP_VIEW_INDEX)
        if in_battle_mode:
            self._sync_dm_panel_from_timeline()
            return
        if self.timeline_editor.is_playing:
            self.timeline_editor.pause_playback()
        elif bool(getattr(self.timeline_editor, "is_paused", False)):
            self.timeline_editor.resume_playback()
        else:
            self.timeline_editor.start_playback()
        self._sync_dm_panel_from_timeline()

    @pyqtSlot()
    def _handle_dm_end_encounter_requested(self):
        if not self.stacked_widget:
            return
        if self.stacked_widget.currentIndex() == BATTLE_MAP_VIEW_INDEX:
            self.end_encounter()
            return
        self._sync_dm_panel_from_timeline()

    @pyqtSlot()
    def _handle_dm_open_token_profile_manager_requested(self):
        self._show_profile_manager()
        self._sync_dm_panel_from_timeline()

    @pyqtSlot()
    def _handle_dm_initiative_manager_requested(self):
        if not self.battle_map_widget or not self.stacked_widget:
            return
        if self.stacked_widget.currentIndex() != BATTLE_MAP_VIEW_INDEX:
            QMessageBox.information(
                self,
                "Initiative Manager",
                "Initiative Manager is available only during an active encounter.",
            )
            return
        if self.initiative_manager_dialog is None:
            dialog_parent = self.dm_control_panel if self.dm_control_panel else self
            self.initiative_manager_dialog = InitiativeManagerDialog(self.battle_map_widget, dialog_parent)
            self._connect_safe(
                self.initiative_manager_dialog.generateTokenRequested,
                self._handle_generate_token_requested,
                "_handle_generate_token_requested",
            )
        self.initiative_manager_dialog.refresh_from_source()
        self._restore_and_focus_window(self.initiative_manager_dialog)

    @pyqtSlot()
    def _handle_battle_initiative_setup_shortcut_requested(self):
        if not self.stacked_widget or self.stacked_widget.currentIndex() != BATTLE_MAP_VIEW_INDEX:
            return
        self._open_dm_control_panel()
        self._handle_dm_initiative_manager_requested()

    def _clear_generated_token_batch_state(self) -> None:
        self._generated_token_batch_state = None

    def _get_generated_token_batch_state(self) -> Union[dict[str, Any], None]:
        state = self._generated_token_batch_state
        if not isinstance(state, dict):
            return None
        if not bool(state.get("active", False)):
            return None
        return state

    def _show_generated_token_batch_progress(self) -> None:
        if not self._status_bar:
            return
        state = self._get_generated_token_batch_state()
        if not state:
            return
        requested_count = int(state.get("requested_count", 0) or 0)
        placed_ids = state.get("placed_token_ids", [])
        placed_count = len(placed_ids) if isinstance(placed_ids, list) else 0
        remaining_count = max(0, requested_count - placed_count)
        self._status_bar.showMessage(
            f"Place generated tokens: {placed_count}/{requested_count} placed ({remaining_count} remaining).",
            6000,
        )

    def _start_next_generated_token_batch_placement(self) -> bool:
        state = self._get_generated_token_batch_state()
        if not state or not self.battle_map_widget:
            return False
        pending_requests = state.get("pending_requests")
        if not isinstance(pending_requests, list):
            return False
        if not pending_requests:
            return True

        next_request = pending_requests[0]
        if not isinstance(next_request, dict):
            pending_requests.pop(0)
            return self._start_next_generated_token_batch_placement()

        started = self.battle_map_widget.begin_generated_token_placement(next_request)
        if not started:
            return False

        pending_requests.pop(0)
        self._show_generated_token_batch_progress()
        return True

    def _find_generated_token_snapshot_data(self, token_id: str) -> dict[str, Any]:
        if not self.battle_map_widget or not isinstance(token_id, str) or not token_id:
            return {}
        snapshot = self.battle_map_widget.get_initiative_snapshot()
        if not isinstance(snapshot, dict):
            return {}
        tokens = snapshot.get("tokens", [])
        if not isinstance(tokens, list):
            return {}
        for token in tokens:
            if isinstance(token, dict) and token.get("id") == token_id:
                return token
        return {}

    def _refresh_initiative_manager_after_generated_token_update(self) -> None:
        if self.initiative_manager_dialog and self.initiative_manager_dialog.isVisible():
            if not self.initiative_manager_dialog.has_pending_changes():
                self.initiative_manager_dialog.refresh_from_source()

    def _open_generated_token_stats_dialogs_in_order(self, token_ids: list[str]) -> None:
        if not self.battle_map_widget:
            return

        for token_id in token_ids:
            if not isinstance(token_id, str) or not token_id:
                continue
            token_data = self._find_generated_token_snapshot_data(token_id)
            if not token_data:
                continue

            stats_dialog = GeneratedTokenStatsDialog(
                token_data,
                token_asset_path_supplier=(self.asset_bin.get_token_asset_paths if self.asset_bin else None),
                token_profiles_ref=self.token_profiles,
                parent=self,
            )
            try:
                if stats_dialog.exec() == QDialog.DialogCode.Accepted:
                    updates = stats_dialog.get_updates()
                    self.battle_map_widget.update_token_runtime_by_id(token_id, updates)
            finally:
                stats_dialog.deleteLater()

            self._sync_dm_panel_from_timeline()
            self._refresh_initiative_manager_after_generated_token_update()

    @pyqtSlot(str, int)
    def _handle_generate_token_requested(self, token_name: str, count: int):
        if not self.battle_map_widget:
            return
        if self._get_generated_token_batch_state():
            QMessageBox.warning(
                self,
                "Placement In Progress",
                "Finish the current generated-token placement sequence before starting another one.",
            )
            return

        clean_name = token_name.strip()
        if not clean_name:
            QMessageBox.warning(self, "Missing Name", "Enter a token name first.")
            return

        try:
            requested_count = max(1, min(50, int(count)))
        except (TypeError, ValueError):
            requested_count = 1

        token_requests: list[dict[str, str]] = []
        asset_bin_failures: list[str] = []

        try:
            for index in range(requested_count):
                generated_name = clean_name if requested_count == 1 else f"{clean_name} {index + 1}"
                token_path = self._generate_placeholder_token_asset(generated_name)
                profile = self.token_profiles.get(token_path)
                if not isinstance(profile, dict):
                    profile = {}
                    self.token_profiles[token_path] = profile
                profile["name"] = generated_name
                ensure_profile_name(profile, token_path)
                token_requests.append({"path": token_path, "name": generated_name})
                if not self.asset_bin or not self.asset_bin.add_token_asset(token_path):
                    asset_bin_failures.append(generated_name)
        except Exception as e:
            self._clear_generated_token_batch_state()
            QMessageBox.critical(self, "Token Generation Error", f"Failed to generate token image:\n{e}")
            return

        if asset_bin_failures:
            failure_count = len(asset_bin_failures)
            names_preview = "\n- ".join(asset_bin_failures[:5])
            extra_line = ""
            if failure_count > 5:
                extra_line = f"\n- ...and {failure_count - 5} more"
            QMessageBox.warning(
                self,
                "Asset Bin Error",
                "Some generated token images could not be added to the Token Assets tab."
                f"\n\nFailed to add ({failure_count}):\n- {names_preview}{extra_line}",
            )

        self._generated_token_batch_state = {
            "active": True,
            "pending_requests": token_requests,
            "placed_token_ids": [],
            "requested_count": requested_count,
            "cancelled": False,
        }

        started = self._start_next_generated_token_batch_placement()
        if not started:
            self._clear_generated_token_batch_state()
            QMessageBox.warning(
                self,
                "Placement Not Started",
                "Could not start generated-token placement. Make sure an encounter map is active.",
            )
            return

    @pyqtSlot()
    def _handle_generated_token_placement_cancelled(self):
        state = self._get_generated_token_batch_state()
        if not state:
            return

        state["cancelled"] = True
        placed_ids = state.get("placed_token_ids", [])
        placed_token_ids = [token_id for token_id in placed_ids if isinstance(token_id, str) and token_id] if isinstance(placed_ids, list) else []
        requested_count = int(state.get("requested_count", 0) or 0)

        self._clear_generated_token_batch_state()

        if self._status_bar:
            if placed_token_ids:
                self._status_bar.showMessage(
                    f"Generated token placement cancelled after {len(placed_token_ids)}/{requested_count} placements.",
                    6000,
                )
            else:
                self._status_bar.showMessage("Generated token placement cancelled.", 4000)

        if placed_token_ids:
            self._open_generated_token_stats_dialogs_in_order(placed_token_ids)

    def _generate_placeholder_token_asset(self, token_name: str) -> str:
        clean_name = token_name.strip() or "New Combatant"
        app_data_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        if not app_data_dir:
            raise RuntimeError("App data directory is unavailable.")

        output_dir = os.path.join(app_data_dir, "generated_tokens")
        os.makedirs(output_dir, exist_ok=True)

        slug = re.sub(r"[^a-z0-9]+", "_", clean_name.lower()).strip("_") or "combatant"
        timestamp_ms = int(time.time() * 1000)
        output_path = os.path.join(output_dir, f"{slug}_{timestamp_ms}_(token).png")

        image_size = 256
        image = QImage(image_size, image_size, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)

        hue = abs(hash(clean_name)) % 360
        fill_color = QColor.fromHsv(hue, 145, 220)
        stroke_color = QColor.fromHsv(hue, 170, 140)

        initials = "".join(part[0] for part in clean_name.split() if part)[:2].upper()
        if not initials:
            initials = clean_name[:2].upper()

        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(stroke_color, 10))
        painter.setBrush(fill_color)
        painter.drawEllipse(12, 12, image_size - 24, image_size - 24)
        painter.setPen(QColor("#f8f8f8"))
        font = QFont("Helvetica", 82, QFont.Weight.Bold)
        painter.setFont(font)
        painter.drawText(image.rect(), Qt.AlignmentFlag.AlignCenter, initials)
        painter.end()

        if not image.save(output_path, "PNG"):
            raise RuntimeError("Image save failed.")
        return output_path

    @pyqtSlot(str)
    def _handle_generated_token_placed(self, token_id: str):
        if not isinstance(token_id, str) or not token_id:
            return

        state = self._get_generated_token_batch_state()
        if not state:
            self._open_generated_token_stats_dialogs_in_order([token_id])
            return

        placed_ids = state.setdefault("placed_token_ids", [])
        if isinstance(placed_ids, list):
            placed_ids.append(token_id)

        pending_requests = state.get("pending_requests", [])
        if isinstance(pending_requests, list) and pending_requests:
            started = self._start_next_generated_token_batch_placement()
            if started:
                return

            placed_token_ids = [tid for tid in placed_ids if isinstance(tid, str) and tid] if isinstance(placed_ids, list) else []
            self._clear_generated_token_batch_state()
            QMessageBox.warning(
                self,
                "Placement Interrupted",
                "Could not continue generated-token placement. Values can still be set for tokens already placed.",
            )
            if placed_token_ids:
                self._open_generated_token_stats_dialogs_in_order(placed_token_ids)
            return

        placed_token_ids = [tid for tid in placed_ids if isinstance(tid, str) and tid] if isinstance(placed_ids, list) else []
        requested_count = int(state.get("requested_count", 0) or 0)
        self._clear_generated_token_batch_state()

        if self._status_bar and requested_count > 1:
            self._status_bar.showMessage(
                f"Opening generated token value dialogs for {len(placed_token_ids)} token(s)...",
                5000,
            )

        if placed_token_ids:
            self._open_generated_token_stats_dialogs_in_order(placed_token_ids)

    @pyqtSlot(str)
    def _handle_dm_battle_token_selection_changed(self, token_id: str):
        if not self.battle_map_widget or not isinstance(token_id, str) or not token_id:
            return
        self.battle_map_widget.select_token_by_id(token_id)

    @pyqtSlot(list, str)
    def _handle_dm_battle_token_participation_changed(self, token_ids: list, participation: str):
        if not self.battle_map_widget:
            return
        normalized_token_ids = [
            token_id
            for token_id in token_ids
            if isinstance(token_id, str) and token_id
        ]
        if not normalized_token_ids:
            return
        changed = False
        for token_id in normalized_token_ids:
            changed = self.battle_map_widget.set_token_combat_participation(token_id, participation) or changed
        if changed:
            self._sync_dm_panel_from_timeline()
            self._request_player_battle_snapshot_refresh()

    @pyqtSlot(list, str)
    def _handle_dm_battle_token_visibility_changed(self, token_ids: list, visibility: str):
        if not self.battle_map_widget:
            return
        normalized_token_ids = [
            token_id
            for token_id in token_ids
            if isinstance(token_id, str) and token_id
        ]
        if not normalized_token_ids:
            return
        changed = False
        for token_id in normalized_token_ids:
            changed = self.battle_map_widget.set_token_player_visibility(token_id, visibility) or changed
        if changed:
            self._sync_dm_panel_from_timeline()
            self._request_player_battle_snapshot_refresh()

    @pyqtSlot(list)
    def _handle_dm_battle_token_move_stage_requested(self, token_ids: list):
        if not self.battle_map_widget:
            return
        requested_ids = dict.fromkeys(token_id for token_id in token_ids if isinstance(token_id, str) and token_id)
        if not requested_ids:
            return
        tiers = self.battle_map_widget.get_map_tier_options()
        if len(tiers) <= 1:
            QMessageBox.information(self, "Move to Stage", "This encounter only has one stage.")
            return
        tokens_by_id = {token["id"]: token for token in self.battle_map_widget.get_dm_token_snapshot()["tokens"]}
        tokens = [tokens_by_id[token_id] for token_id in requested_ids if token_id in tokens_by_id]
        if not tokens:
            return
        if self.battle_map_widget.is_animating_move:
            QMessageBox.information(
                self,
                "Move to Stage",
                "A token is currently moving. Wait for the animation to finish, then try again.",
            )
            return
        dialog = MoveTokenToStageDialog(tiers, tokens, self)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            target_tier_id = dialog.selected_stage_id()
            set_reserve = dialog.reserve_checkbox.isChecked()
        finally:
            dialog.deleteLater()

        if not target_tier_id:
            return
        if self.battle_map_widget.is_animating_move:
            QMessageBox.information(
                self,
                "Move to Stage",
                "A token is currently moving. Wait for the animation to finish, then try again.",
            )
            return
        if self.battle_map_widget.move_tokens_to_tier(
            [token["id"] for token in tokens], target_tier_id, set_reserve
        ):
            self._sync_dm_panel_from_timeline()
            self._request_player_battle_snapshot_refresh()

    @pyqtSlot(str)
    def _handle_dm_movement_count_mode_changed(self, mode: str):
        normalized_mode = self._normalize_movement_count_mode(mode)
        if normalized_mode == self._movement_count_mode:
            return
        self._movement_count_mode = normalized_mode
        self._hotkey_settings.setValue(MOVEMENT_COUNT_SETTINGS_KEY, normalized_mode)
        self._hotkey_settings.sync()
        if self.battle_map_widget:
            self.battle_map_widget.set_movement_count_mode(normalized_mode)
        if self.dm_control_panel:
            self.dm_control_panel.set_movement_count_mode(normalized_mode)

    @pyqtSlot(bool, str, str)
    def _handle_dm_fog_tool_settings_changed(self, enabled: bool, mode: str, color: str):
        if self.battle_map_widget:
            self.battle_map_widget.set_fog_tool_settings(enabled, mode, color)

    @pyqtSlot(bool)
    def _handle_dm_difficult_terrain_tool_toggled(self, enabled: bool):
        if self.battle_map_widget:
            self.battle_map_widget.set_difficult_terrain_tool_enabled(enabled)

    def _resolve_dm_overrides_on_session_end(self) -> bool:
        timeline = self.timeline_editor
        if not timeline:
            return True
        summary = timeline.summarize_dm_runtime_overrides()
        if not summary["has_any_runtime_state"]:
            return True

        if summary["changed_clip_count"] or summary["skip_range_count"]:
            dialog = EndSessionOverridesDialog(summary, self)
            try:
                choice = dialog.exec()
            finally:
                dialog.deleteLater()
            if choice == EndSessionOverridesDialog.APPLY:
                confirm = QMessageBox.question(
                    self,
                    "Confirm Overwrite",
                    "This writes clip-level DM changes into the campaign data and saves the project. Continue?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if confirm != QMessageBox.StandardButton.Yes:
                    return False

                snapshot = timeline.snapshot_authored_and_runtime_state()
                was_modified = self.project_modified
                save_ok = False
                try:
                    timeline.apply_dm_runtime_to_timeline()
                    self.mark_project_as_modified(True)
                    save_ok = bool(
                        self._perform_save(self.current_project_path)
                        if self.current_project_path else self.save_project_as()
                    )
                except Exception as exc:
                    save_ok = False
                    traceback.print_exc()
                    QMessageBox.critical(
                        self,
                        "Save Error",
                        f"Could not save campaign changes.\nError: {exc}",
                    )
                finally:
                    if not save_ok:
                        timeline.restore_authored_and_runtime_state(snapshot)
                        self.mark_project_as_modified(was_modified)
                        self.dm_runtime_state = timeline.get_dm_runtime_state()
                        self._sync_dm_panel_from_timeline()
                if not save_ok:
                    return False
            elif choice != EndSessionOverridesDialog.DISCARD:
                return False

        timeline.reset_dm_runtime_state()
        self.dm_runtime_state = timeline.get_dm_runtime_state()
        self._sync_dm_panel_from_timeline()
        return True

    def _update_editing_controls_for_mode(self):
        editing_enabled = not self.is_presentation_session_active
        if self.import_assets_action:
            self.import_assets_action.setEnabled(editing_enabled)
        if self.manage_profiles_action:
            self.manage_profiles_action.setEnabled(True)
        if self.asset_bin:
            self.asset_bin.setEnabled(editing_enabled)
        if self.timeline_editor:
            self.timeline_editor.set_authored_editing_enabled(editing_enabled)
        self._update_clip_inspector_controls()
        self.presentation_button.setText("Start Presentation" if editing_enabled else "End Presentation")
        self.presentation_button.set_variant("primary" if editing_enabled else "destructive")
        self.presentation_button.icon_name = "play" if editing_enabled else "stop"
        self._update_workbench_mode()

    def _update_workbench_mode(self):
        self.presentation_widget.setAccessibleName(
            "Presentation Session" if self.is_presentation_session_active else "Campaign Editing"
        )
        self._update_presentation_button_states()

    def _update_clip_inspector_controls(self):
        clip = self.timeline_editor.get_selected_clip_data() if self.timeline_editor else None
        editable = (clip is not None and self.timeline_editor.authored_editing_enabled
                    and not self.timeline_editor.is_playing)
        is_battle = clip is not None and clip["track"] == "Battle"
        self.clip_start_time_input_mw.setEnabled(editable)
        self.clip_duration_input_mw.setEnabled(editable and not is_battle)
        self.edit_encounter_button.setVisible(is_battle)
        self.edit_encounter_button.setEnabled(editable)
        self.delete_clip_action.setEnabled(editable)
        self.delete_selected_clip_button.setEnabled(editable)

    def _refresh_player_view_for_current_mode(self):
        if not self.is_presentation_session_active or not self.player_view_window:
            return
        if self.stacked_widget and self.stacked_widget.currentIndex() == BATTLE_MAP_VIEW_INDEX:
            self._sync_player_battle_snapshot()
            return

        if not self.preview_label:
            self.player_view_window.clear_display("Waiting for scene...")
            return

        current_preview_pixmap = self.preview_label.pixmap()
        if current_preview_pixmap and not current_preview_pixmap.isNull():
            self.player_view_window.show_pixmap(current_preview_pixmap)
        else:
            self.player_view_window.clear_display("Waiting for scene...")

    def _request_player_battle_snapshot_refresh(self):
        if not self.is_presentation_session_active or not self.player_view_window or not self.stacked_widget:
            return
        if self.stacked_widget.currentIndex() != BATTLE_MAP_VIEW_INDEX:
            return
        if not self.player_battle_refresh_debounce_timer.isActive():
            self.player_battle_refresh_debounce_timer.start()

    def eventFilter(self, watched, event):
        if watched is self.player_view_window:
            event_type = event.type()
            if event_type == QEvent.Type.Close:
                if (self.is_presentation_session_active
                        and self.player_view_windowed_action.isChecked()
                        and not self._closing_for_update):
                    if not self._exit_presentation_session():
                        event.ignore()
                        return True
                else:
                    self.live_workspace.miniature.show_frame(None, "Presentation inactive")
                    self.player_view_window.clear_display()
            elif event_type == QEvent.Type.Hide and not self.is_presentation_session_active:
                self.live_workspace.miniature.show_frame(None, "Presentation inactive")
                self.player_view_window.clear_display()
            elif (event_type == QEvent.Type.Show
                  and self.is_presentation_session_active
                  and self.stacked_widget
                  and self.stacked_widget.currentIndex() == BATTLE_MAP_VIEW_INDEX):
                self._request_player_battle_snapshot_refresh()
        return super().eventFilter(watched, event)

    def _sync_player_battle_snapshot(self):
        if (
            not self.is_presentation_session_active
            or not self.player_view_window
            or not self.player_view_window.isVisible()
            or self.stacked_widget.currentIndex() != BATTLE_MAP_VIEW_INDEX
        ):
            self.live_workspace.miniature.show_frame(None, "Presentation inactive")
            return

        self.player_view_window.installEventFilter(self)
        target_size = self.player_view_window.get_render_size()
        if not self.player_battle_follow_dm_stage:
            if self.player_battle_locked_stage_id and hasattr(self.battle_map_widget, "render_player_stage_frame"):
                snapshot = self.battle_map_widget.render_player_stage_frame(
                    self.player_battle_locked_stage_id,
                    target_size,
                    preserve_aspect=bool(self.player_battle_preserve_aspect),
                )
            else:
                snapshot = QPixmap()
        elif self.player_battle_follow_dm_camera:
            snapshot = self.battle_map_widget.render_player_follow_camera_frame(
                target_size,
                fallback_preserve_aspect=bool(self.player_battle_preserve_aspect),
            )
        elif self.player_battle_follow_dm_zoom:
            snapshot = self.battle_map_widget.render_player_follow_zoom_frame(
                target_size,
                fallback_preserve_aspect=bool(self.player_battle_preserve_aspect),
            )
        else:
            snapshot = self.battle_map_widget.render_player_cinematic_frame(
                target_size,
                preserve_aspect=bool(self.player_battle_preserve_aspect),
            )

        if snapshot and not snapshot.isNull():
            self.player_view_window.show_pixmap(snapshot, "Encounter in progress...")
            self.live_workspace.miniature.show_frame(snapshot)
        else:
            self.player_view_window.clear_display("Encounter in progress...")
            self.live_workspace.miniature.show_frame(None, "Awaiting player frame")

    @pyqtSlot(bool)
    def _handle_player_battle_follow_dm_camera_toggled(self, checked: bool):
        self.player_battle_follow_dm_camera = bool(checked)
        self._refresh_player_view_for_current_mode()

    @pyqtSlot(bool)
    def _handle_player_battle_follow_dm_zoom_toggled(self, checked: bool):
        self.player_battle_follow_dm_zoom = bool(checked)
        self._refresh_player_view_for_current_mode()

    def _current_encounter_lock_key(self) -> Union[tuple[int, str], None]:
        if not self.active_encounter_clip_id:
            return None
        return (self._project_load_generation, self.active_encounter_clip_id)

    @pyqtSlot(bool)
    def _handle_player_battle_follow_dm_stage_toggled(self, checked: bool):
        self.player_battle_follow_dm_stage = bool(checked)
        self.player_battle_locked_stage_id = None
        self._player_battle_locked_encounter_id = None
        if not checked and self.stacked_widget.currentIndex() == BATTLE_MAP_VIEW_INDEX:
            self.player_battle_locked_stage_id = self.battle_map_widget.get_current_tier_id()
            self._player_battle_locked_encounter_id = self._current_encounter_lock_key()
        self._refresh_player_view_for_current_mode()

    @pyqtSlot(bool)
    def _handle_player_battle_preserve_aspect_toggled(self, checked: bool):
        self.player_battle_preserve_aspect = bool(checked)
        self._refresh_player_view_for_current_mode()

    def _cleanup_loaded_project_temp_dir(self):
        self._cleanup_temp_dir(self._loaded_project_temp_dir)
        self._loaded_project_temp_dir = None

    def _cleanup_temp_dir(self, temp_dir: Union[str, None]):
        if temp_dir and os.path.exists(temp_dir):
            try:
                shutil.rmtree(temp_dir)
            except Exception as e:
                print(f"Warning: Failed to clean extracted project temp dir '{temp_dir}': {e}")

    def _ensure_token_profiles_for_assets(self) -> int:
        if not self.asset_bin:
            return 0
        token_paths = self.asset_bin.get_token_asset_paths()
        if not isinstance(token_paths, list):
            return 0

        allowed_statuses = {"alive", "unconscious", "stable", "dead"}
        changes_applied = 0
        for token_path in token_paths:
            if not isinstance(token_path, str) or not token_path:
                continue

            profile = self.token_profiles.get(token_path)
            if not isinstance(profile, dict):
                profile = {}
                self.token_profiles[token_path] = profile
                changes_applied += 1
            existing_name = profile.get("name")
            normalized_name = ensure_profile_name(profile, token_path)
            if existing_name != normalized_name:
                changes_applied += 1

            max_hp_value = profile.get("max_hp", 10)
            try:
                max_hp = max(1, int(max_hp_value))
            except (TypeError, ValueError):
                max_hp = 10
            if profile.get("max_hp") != max_hp:
                profile["max_hp"] = max_hp
                changes_applied += 1

            current_hp_value = profile.get("current_hp", max_hp)
            try:
                current_hp = int(current_hp_value)
            except (TypeError, ValueError):
                current_hp = max_hp
            current_hp = max(0, min(current_hp, max_hp))
            if profile.get("current_hp") != current_hp:
                profile["current_hp"] = current_hp
                changes_applied += 1

            simple_defaults = {
                "ac": 10,
                "speed": 30,
                "initiative_bonus": 0,
                "starting_initiative": None,
                "persistent_status": "alive",
                "dex_bonus": 0,
                "hit_dice": "1d8",
                "death_saves_success": 0,
                "death_saves_fail": 0,
            }
            for key, default_value in simple_defaults.items():
                if key not in profile:
                    profile[key] = default_value
                    changes_applied += 1

            status_value = str(profile.get("persistent_status", "alive")).strip().lower()
            normalized_status = status_value if status_value in allowed_statuses else "alive"
            if profile.get("persistent_status") != normalized_status:
                profile["persistent_status"] = normalized_status
                changes_applied += 1

            if not isinstance(profile.get("ability_mods"), dict):
                profile["ability_mods"] = {}
                changes_applied += 1
            ability_mods = profile["ability_mods"]
            for mod_key in ("str_mod", "dex_mod", "con_mod", "int_mod", "wis_mod", "cha_mod"):
                if mod_key not in ability_mods:
                    ability_mods[mod_key] = 0
                    changes_applied += 1

        return changes_applied

    def _repair_loaded_project_asset_references(self, project_data: dict[str, Any]) -> int:
        if not self.asset_bin or not isinstance(project_data, dict):
            return 0

        assets_by_category = self.asset_bin.get_assets_data_for_save()
        if not isinstance(assets_by_category, dict):
            return 0

        basename_indexes: dict[str, dict[str, str | None]] = {}
        for category, paths in assets_by_category.items():
            if not isinstance(category, str) or not isinstance(paths, list):
                continue
            category_index: dict[str, str | None] = {}
            for asset_path in paths:
                if not isinstance(asset_path, str) or not asset_path:
                    continue
                basename_key = os.path.basename(asset_path).casefold()
                if not basename_key:
                    continue
                if basename_key in category_index and category_index[basename_key] != asset_path:
                    category_index[basename_key] = None
                else:
                    category_index[basename_key] = asset_path
            basename_indexes[category] = category_index

        def repaired_path(raw_path: Any, category: str) -> Any:
            if not isinstance(raw_path, str) or not raw_path:
                return raw_path
            if os.path.exists(raw_path):
                return raw_path
            replacement = basename_indexes.get(category, {}).get(os.path.basename(raw_path).casefold())
            return replacement if replacement else raw_path

        repaired_count = 0

        def repair_field(container: dict[str, Any], field_name: str, category: str) -> None:
            nonlocal repaired_count
            old_path = container.get(field_name)
            new_path = repaired_path(old_path, category)
            if new_path != old_path:
                container[field_name] = new_path
                repaired_count += 1

        def repair_tokens(tokens: Any) -> None:
            if not isinstance(tokens, list):
                return
            for token in tokens:
                if not isinstance(token, dict):
                    continue
                repair_field(token, "path", "tokens")
                repair_field(token, "skin_path", "tokens")

        def repair_encounter_container(container: Any) -> None:
            if not isinstance(container, dict):
                return
            repair_field(container, "map_path", "images")
            repair_field(container, "battle_music_path", "audio")
            repair_tokens(container.get("tokens"))
            map_tiers = container.get("map_tiers")
            if isinstance(map_tiers, list):
                for tier in map_tiers:
                    if not isinstance(tier, dict):
                        continue
                    repair_field(tier, "map_path", "images")
                    repair_tokens(tier.get("tokens"))

        timeline_data = project_data.get("timeline", [])
        if isinstance(timeline_data, list):
            for clip_data in timeline_data:
                if not isinstance(clip_data, dict):
                    continue
                track = clip_data.get("track")
                if track == "Battle":
                    repair_encounter_container(clip_data)
                elif track == "Image":
                    repair_field(clip_data, "path", "images")
                elif track == "Audio":
                    repair_field(clip_data, "path", "audio")

        encounter_runtime = project_data.get("encounter_runtime", {})
        if isinstance(encounter_runtime, dict):
            for runtime_state in encounter_runtime.values():
                repair_encounter_container(runtime_state)

        token_profiles = project_data.get("token_profiles", {})
        if isinstance(token_profiles, dict):
            repaired_profiles: dict[str, Any] = {}
            for profile_path, profile_data in token_profiles.items():
                new_profile_path = repaired_path(profile_path, "tokens")
                if new_profile_path != profile_path:
                    repaired_count += 1
                if new_profile_path in repaired_profiles and isinstance(profile_data, dict):
                    existing_profile = repaired_profiles.get(new_profile_path)
                    if isinstance(existing_profile, dict):
                        existing_profile.update(profile_data)
                    else:
                        repaired_profiles[new_profile_path] = profile_data
                else:
                    repaired_profiles[new_profile_path] = profile_data
            project_data["token_profiles"] = repaired_profiles

        return repaired_count

    @pyqtSlot()
    def _handle_assets_modified(self):
        profile_updates = self._ensure_token_profiles_for_assets()
        self.mark_project_as_modified(True)
        if profile_updates > 0 and self.battle_map_widget:
            self.battle_map_widget.sync_tokens_from_profiles()
        self._sync_dm_panel_from_timeline()

    @pyqtSlot(str, list)
    def _handle_asset_paths_deleted(self, category: str, asset_paths: list):
        if not isinstance(category, str) or not isinstance(asset_paths, list) or not asset_paths:
            return

        if category == "tokens":
            live_runtime_changed = False
            for asset_path in asset_paths:
                if not isinstance(asset_path, str) or not asset_path:
                    continue
                if self.battle_map_widget and self.battle_map_widget.clear_token_skin_references(asset_path) > 0:
                    live_runtime_changed = True
                if asset_path in self.token_profiles:
                    del self.token_profiles[asset_path]
                if self.battle_map_widget and self.battle_map_widget.remove_tokens_by_profile_path(asset_path) > 0:
                    live_runtime_changed = True
            if live_runtime_changed:
                self._snapshot_active_encounter_runtime()

        self.mark_project_as_modified(True)
        self._sync_dm_panel_from_timeline()

    def _connect_signals(self):
        if self.import_assets_action:
            self._connect_safe(
                self.import_assets_action.triggered,
                self.asset_bin.import_assets,
                "asset_bin.import_assets",
            )
        if self.asset_bin:
            self._connect_safe(
                self.asset_bin.assetPathsDeleted,
                self._handle_asset_paths_deleted,
                "_handle_asset_paths_deleted",
            )
        
        # Timeline Signals
        if self.timeline_editor:
            self.timeline_resume_timer.timeout.connect(self._resume_timeline_after_encounter)
            self.edit_encounter_button.clicked.connect(self.timeline_editor.edit_selected_encounter)
            self._connect_safe(self.timeline_editor.imageClipSelected, self.update_preview_image, "update_preview_image")
            self._connect_safe(
                self.timeline_editor.audioClipSelected,
                self.handle_audio_clip_activated_on_timeline,
                "handle_audio_clip_activated_on_timeline",
            )
            self._connect_safe(self.timeline_editor.imageClipEnded, self.clear_image_preview, "clear_image_preview")
            self._connect_safe(
                self.timeline_editor.audioClipEnded,
                self.stop_audio_playback,
                "stop_audio_playback",
            ) # General stop for timeline audio
            self._connect_safe(
                self.timeline_editor.playbackStarted,
                self._update_presentation_button_states,
                "_update_presentation_button_states",
            )
            self._connect_safe(
                self.timeline_editor.playbackStopped,
                self._update_presentation_button_states,
                "_update_presentation_button_states",
            )
            self._connect_safe(
                self.timeline_editor.dmRuntimeChanged,
                self._handle_timeline_dm_runtime_changed,
                "_handle_timeline_dm_runtime_changed",
            )
            # MODIFIED: Connect battleEncounterTriggered to the new handler
            self._connect_safe(
                self.timeline_editor.battleEncounterTriggered,
                self.handle_battle_encounter_triggered,
                "handle_battle_encounter_triggered",
            )
            self._connect_safe(
                self.timeline_editor.timelineModified,
                lambda: self.mark_project_as_modified(True),
                "mark_project_as_modified",
            )
            self._connect_safe(
                self.timeline_editor.tokenProfileModified,
                lambda: self.mark_project_as_modified(True),
                "mark_project_as_modified",
            )
            self._connect_safe(
                self.timeline_editor.timelineModified,
                self._sync_dm_panel_from_timeline,
                "_sync_dm_panel_from_timeline",
            )
            self._connect_safe(self.timeline_editor.timeHovered, self._update_hover_time, "_update_hover_time")
            self._connect_safe(
                self.timeline_editor.clip_selection_changed,
                self._handle_clip_selected_on_timeline_mw,
                "_handle_clip_selected_on_timeline_mw",
            )

        # Asset Bin Signals
        if self.asset_bin:
            self._connect_safe(self.asset_bin.assetsModified, self._handle_assets_modified, "_handle_assets_modified")

        # Presentation Controls
        if self.play_button and self.timeline_editor:
            self._connect_safe(
                self.play_button.clicked,
                self._toggle_timeline_playback,
                "_toggle_timeline_playback",
            )
        if self.stop_button and self.timeline_editor:
            self._connect_safe(
                self.stop_button.clicked,
                self.timeline_editor.handle_manual_stop,
                "timeline_editor.handle_manual_stop",
            )
        if self.next_scene_button:
            self._connect_safe(self.next_scene_button.clicked, self._handle_next_scene_click, "_handle_next_scene_click")
        if self.delete_selected_clip_button:
            self._connect_safe(
                self.delete_selected_clip_button.clicked,
                self._handle_delete_selected_clip,
                "_handle_delete_selected_clip",
            )
        if self.insert_encounter_button:
            self._connect_safe(
                self.insert_encounter_button.clicked,
                self.prompt_and_insert_encounter,
                "prompt_and_insert_encounter",
            )

        # MainWindow's Numeric Input Signals
        if self.clip_start_time_input_mw:
            self._connect_safe(
                self.clip_start_time_input_mw.editingFinished,
                self._handle_clip_time_property_edited_mw,
                "_handle_clip_time_property_edited_mw",
            )
        if self.clip_duration_input_mw:
            self._connect_safe(
                self.clip_duration_input_mw.editingFinished,
                self._handle_clip_time_property_edited_mw,
                "_handle_clip_time_property_edited_mw",
            )


        # Battle Map Signals
        if self.battle_map_widget:
            self._connect_safe(self.battle_map_widget.encounterEnded, self.end_encounter, "end_encounter")
            self._connect_safe(
                self.battle_map_widget.tokenDataModified,
                lambda: self.mark_project_as_modified(True),
                "mark_project_as_modified",
            )
            self._connect_safe(
                self.battle_map_widget.tokenDataModified,
                self._sync_dm_panel_from_timeline,
                "_sync_dm_panel_from_timeline",
            )
            self._connect_safe(
                self.battle_map_widget.tokenDataModified,
                self._sync_player_battle_snapshot,
                "_sync_player_battle_snapshot_from_token_data",
            )
            self.battle_map_widget.logMessageGenerated.connect(self._request_player_battle_snapshot_refresh)
            self._connect_safe(
                self.battle_map_widget.cameraStateChanged,
                self._request_player_battle_snapshot_refresh,
                "_request_player_battle_snapshot_refresh_from_camera",
            )
            self._connect_safe(
                self.battle_map_widget.generatedTokenPlaced,
                self._handle_generated_token_placed,
                "_handle_generated_token_placed",
            )
            self._connect_safe(
                self.battle_map_widget.generatedTokenPlacementCancelled,
                self._handle_generated_token_placement_cancelled,
                "_handle_generated_token_placement_cancelled",
            )
            self._connect_safe(
                self.battle_map_widget.initiativeSetupShortcutRequested,
                self._handle_battle_initiative_setup_shortcut_requested,
                "_handle_battle_initiative_setup_shortcut_requested",
            )
            self._connect_safe(
                self.battle_map_widget.fullManualModeChanged,
                self._handle_full_manual_mode_changed,
                "_handle_full_manual_mode_changed",
            )
            self._connect_safe(
                self.battle_map_widget.manualControlsChanged,
                self._handle_manual_controls_changed,
                "_handle_manual_controls_changed",
            )

    @pyqtSlot(str)
    def _update_hover_time(self, time_str: str):
        current = self._update_workbench_timecode()
        if self.hover_time_label:
            self.hover_time_label.setText(time_str or current)
        if self.dm_control_panel and self.timeline_editor:
            self.dm_control_panel.set_playhead_time(self.timeline_editor.current_time_seconds)

    def _update_workbench_timecode(self):
        current = self.timeline_editor.format_time_precise(self.timeline_editor.current_time_seconds)
        self.transport_timecode.setText(current)
        return current

    @pyqtSlot(object) 
    def _handle_clip_selected_on_timeline_mw(self, selected_clip_widget: Union[QWidget, None]):
        clip = selected_clip_widget.clip_data if selected_clip_widget else None
        if clip:
            track = clip["track"]
            name = clip.get("name") or track
            kind = {"Image": "Image Clip", "Audio": "Audio Clip", "Battle": "Battle Encounter"}[track]
            start = TimelineEditorWidget.format_time_to_mmss_hund(clip["start_time"])
            duration = ("N/A" if track == "Battle" else
                        TimelineEditorWidget.format_time_to_mmss_hund(clip["duration"]))
        else:
            name, kind, start, duration = "No clip selected", "No Clip Selected", "", ""
        self.inspector_clip_name.set_full_text(name)
        self.inspector_clip_kind.setText(kind)
        self.inspector_clip_kind.set_kind("encounter" if clip else "authored")
        if clip:
            self.inspector_clip_kind.setStyleSheet(
                f"color: {INK_ON_DARK}; background: #705C49; border: 1px solid #5F4A37;"
                " border-radius: 8px; padding: 2px 10px;"
            )
        self.inspector_art.setVisible(bool(clip) and not reduced_decoration(self))
        if clip:
            illustration = "ink-lute.svg" if track == "Audio" else "ink-castle.svg"
            self.inspector_art.load(str(resource_dir() / "theme" / illustration))
            self.inspector_art.renderer().setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.clip_start_time_input_mw.setText(start)
        self.clip_duration_input_mw.setText(duration)
        self._update_clip_inspector_controls()
        authored_id = clip.get("id") if clip else None
        if authored_id != self._dm_authored_selection_id:
            self._dm_authored_selection_id = authored_id
            if authored_id and self.dm_control_panel and self.stacked_widget.currentIndex() == PRESENTATION_VIEW_INDEX:
                self.dm_control_panel.set_selected_clip_id(authored_id)
        self._sync_dm_panel_from_timeline()

    @pyqtSlot()
    def _handle_clip_time_property_edited_mw(self):
        if self.is_presentation_session_active or not self.timeline_editor:
            return
        start = self.clip_start_time_input_mw
        duration = self.clip_duration_input_mw
        if not (start.isModified() or duration.isModified()):
            return
        self.timeline_editor.update_selected_clip_times_from_external(
            start.text() if start.isModified() else None,
            duration.text() if duration.isEnabled() and duration.isModified() else None,
        )
        self._handle_clip_selected_on_timeline_mw(self.timeline_editor.selected_clip_widget)

    @pyqtSlot()
    def _handle_delete_selected_clip(self):
        if self.timeline_editor and hasattr(self.timeline_editor, 'delete_selected_clip'):
            self.timeline_editor.delete_selected_clip()
        else:
            QMessageBox.warning(self, "Error", "Delete functionality not available in timeline.")

    @pyqtSlot()
    def _show_profile_manager(self):
        if not hasattr(self, 'token_profiles'):
            QMessageBox.warning(self, "Error", "Token profiles data structure not initialized.")
            return False
        try:
            profile_updates = self._ensure_token_profiles_for_assets()
            if profile_updates > 0:
                self.mark_project_as_modified(True)
            if ProfileManagerDialog is None: 
                QMessageBox.critical(self, "Error", "Profile Manager component could not be loaded.")
                return False
            dialog = ProfileManagerDialog(self.token_profiles, self)
            try:
                if hasattr(dialog, "profileEdited"):
                    dialog.profileEdited.connect(self._handle_profile_edited)
                if hasattr(dialog, "profileDeleted"):
                    dialog.profileDeleted.connect(self._handle_profile_deleted)
                dialog.exec()
                modified = bool(getattr(dialog, "profiles_modified_flag", False))
            finally:
                dialog.deleteLater()
            if modified:
                self.mark_project_as_modified(True)
                if self.battle_map_widget:
                    self.battle_map_widget.sync_tokens_from_profiles()
                self._sync_dm_panel_from_timeline()
                return True
            return False
        except Exception as e:
            error_msg = f"Could not open Profile Manager:\n{e}"
            print(f"Error opening Profile Manager: {e}")
            traceback.print_exc()
            QMessageBox.critical(self, "Error", error_msg)
            return False

    @pyqtSlot(str)
    def _handle_profile_deleted(self, profile_path: str):
        if not self.battle_map_widget or not isinstance(profile_path, str) or not profile_path:
            return
        removed_count = self.battle_map_widget.remove_tokens_by_profile_path(profile_path)
        if removed_count > 0:
            self._snapshot_active_encounter_runtime()

    @pyqtSlot()
    def _show_user_manual(self):
        try:
            if self.user_manual_dialog is None:
                self.user_manual_dialog = UserManualDialog(self)
            if self.user_manual_dialog.isVisible():
                self.user_manual_dialog.raise_()
                self.user_manual_dialog.activateWindow()
                return
            self.user_manual_dialog.exec()
        except Exception as e:
            error_msg = f"Could not open User Manual.\nError: {e}"
            print(f"Error opening User Manual: {e}")
            traceback.print_exc()
            QMessageBox.critical(self, "Error", error_msg)

    @pyqtSlot()
    def _show_feedback_notes(self):
        try:
            if self.feedback_notes_dialog is None:
                self.feedback_notes_dialog = FeedbackNotesDialog(self)
            if self.feedback_notes_dialog.isVisible():
                self.feedback_notes_dialog.raise_()
                self.feedback_notes_dialog.activateWindow()
                return
            self.feedback_notes_dialog.exec()
        except Exception as e:
            error_msg = f"Could not open Feedback Notes.\nError: {e}"
            print(f"Error opening Feedback Notes: {e}")
            traceback.print_exc()
            QMessageBox.critical(self, "Error", error_msg)

    def _maybe_start_background_update_check(self) -> None:
        if os.environ.get("DND_DISABLE_AUTO_UPDATE", "").strip().lower() in ("1", "true", "yes"):
            return
        auto_enabled = self._hotkey_settings.value(AUTO_UPDATE_CHECK_SETTINGS_KEY, True, type=bool)
        if not auto_enabled:
            return

        last_checked = int(self._hotkey_settings.value(LAST_UPDATE_CHECK_SETTINGS_KEY, 0, type=int) or 0)
        if last_checked > 0 and (time.time() - last_checked) < AUTO_UPDATE_CHECK_INTERVAL_SECONDS:
            return

        if self._startup_update_check_thread is not None and self._startup_update_check_thread.isRunning():
            return

        thread = UpdateCheckThread(self, current_version=APP_VERSION)
        thread.checkSucceeded.connect(self._on_startup_update_check_succeeded)
        thread.finished.connect(self._on_startup_update_check_finished)
        self._startup_update_check_thread = thread
        start_managed_thread(thread)

    @pyqtSlot(object)
    def _on_startup_update_check_succeeded(self, info: UpdateInfo) -> None:
        self._hotkey_settings.setValue(LAST_UPDATE_CHECK_SETTINGS_KEY, int(time.time()))
        self._hotkey_settings.sync()

        if not info.is_update_available:
            return
        skipped = str(self._hotkey_settings.value(SKIPPED_VERSION_SETTINGS_KEY, "", type=str) or "").strip()
        if skipped and skipped == info.latest_version:
            return
        if self.is_presentation_session_active:
            return
        if self.update_dialog is not None and self.update_dialog.isVisible():
            return
        self._show_update_dialog(preloaded_update=info)

    @pyqtSlot()
    def _on_startup_update_check_finished(self) -> None:
        self._startup_update_check_thread = None

    @pyqtSlot()
    def _show_update_dialog(self, preloaded_update: Union[UpdateInfo, None] = None) -> None:
        try:
            if self.update_dialog is not None and self.update_dialog.isVisible():
                self.update_dialog.raise_()
                self.update_dialog.activateWindow()
                return
            dialog = UpdateDialog(
                self,
                settings=self._hotkey_settings,
                preloaded_update=preloaded_update,
                on_prepare_app_exit=self._prepare_app_exit_for_update,
                on_trigger_app_exit=self._trigger_app_exit_for_update,
            )
            self.update_dialog = dialog
            try:
                dialog.exec()
            finally:
                if self.update_dialog is dialog:
                    self.update_dialog = None
                dialog.deleteLater()
        except Exception as e:
            error_msg = f"Could not open Software Update dialog.\nError: {e}"
            print(f"Error opening Software Update dialog: {e}")
            traceback.print_exc()
            QMessageBox.critical(self, "Error", error_msg)

    def _prepare_app_exit_for_update(self) -> bool:
        if self.is_presentation_session_active:
            reply = QMessageBox.question(
                self,
                "Active Presentation Session",
                (
                    "A presentation session is currently running.\n"
                    "End the session and restart to install the update?"
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return False
            if not self._exit_presentation_session():
                return False
        elif self.timeline_editor and self.timeline_editor.has_dm_runtime_overrides():
            if not self._resolve_dm_overrides_on_session_end():
                return False

        if self._snapshot_active_encounter_runtime():
            self.mark_project_as_modified(True)

        if self.project_modified:
            reply = QMessageBox.question(
                self,
                "Unsaved Changes",
                "You have unsaved changes. Do you want to save before restarting to update?",
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save,
            )
            if reply == QMessageBox.StandardButton.Save:
                if not self.save_project():
                    return False
            elif reply == QMessageBox.StandardButton.Cancel:
                return False
        return True

    def _trigger_app_exit_for_update(self) -> None:
        self._closing_for_update = True
        if self.player_view_window and self.player_view_window.isVisible():
            self.player_view_window.close()
        if self.dm_control_panel and self.dm_control_panel.isVisible():
            self.dm_control_panel.close()
        self.close()
        app = QApplication.instance()
        if app is not None:
            QTimer.singleShot(0, app.quit)

    def _is_player_view_showing_scenes(self):
        return (self.is_presentation_session_active and self.player_view_window is not None
                and self.stacked_widget.currentIndex() != BATTLE_MAP_VIEW_INDEX)

    @pyqtSlot(str)
    def update_preview_image(self, image_path: str):
        if not self.preview_label: return
        if not image_path or not os.path.exists(image_path):
            name = os.path.basename(image_path) if image_path else ""
            self.preview_label.setToolTip(name or "No scene selected")
            self.preview_label.show_message(f"Error: Image not found\n{name}")
            if self._is_player_view_showing_scenes():
                self.player_view_window.clear_display("No active scene")
            return
        pixmap = QPixmap(image_path)
        if pixmap.isNull():
            self.preview_label.setToolTip(os.path.basename(image_path))
            self.preview_label.show_message(f"Error: Could not load image\n{os.path.basename(image_path)}")
            print(f"Error loading image for preview: {image_path}")
            if self._is_player_view_showing_scenes():
                self.player_view_window.clear_display("Unable to load scene")
            return
        self.preview_label.setToolTip(os.path.basename(image_path))
        self.preview_label.show_scene(pixmap)
        if self._is_player_view_showing_scenes():
            self.player_view_window.show_image_path(image_path)

    @pyqtSlot(str)
    def play_audio_clip(self, audio_path: str):
        # This method was previously used by MainWindow to play audio.
        # TimelineEditorWidget now handles its own audio for timeline events.
        # This method might still be useful if MainWindow needs to play one-shot sounds
        # independent of the timeline, but for timeline audio, handle_audio_clip_activated_on_timeline is key.
        if not self._is_mixer_ready():
            self._show_audio_unavailable_warning_once("audio playback")
            print("Error: Mixer not initialized, cannot play audio (play_audio_clip).")
            return
        if not audio_path or not os.path.exists(audio_path):
            error_msg = f"Audio file not found (play_audio_clip):\n{os.path.basename(audio_path)}"
            QMessageBox.warning(self, "Audio Error", error_msg)
            print(error_msg)
            return
        try:
            # If this is for generic sounds, consider using pygame.mixer.Sound instead of pygame.mixer.music
            # For now, assuming it might still use the music channel if called explicitly.
            if pygame.mixer.music.get_busy():
                print("Warning (play_audio_clip): Music channel busy. Stopping current music to play new clip.")
                pygame.mixer.music.stop()
                pygame.mixer.music.unload()
            from core.audio_waveform import audio_mixer_lock
            with audio_mixer_lock():
                pygame.mixer.music.load(audio_path)
            print(f"Playing audio via play_audio_clip: {os.path.basename(audio_path)}")
            pygame.mixer.music.play()
        except Exception as e:
            error_msg = f"Error playing audio (play_audio_clip):\n{os.path.basename(audio_path)}\n\nError: {e}"
            print(error_msg)
            traceback.print_exc()
            QMessageBox.critical(self, "Audio Playback Error", error_msg)


    @pyqtSlot()
    def stop_audio_playback(self):
        # This is a general stop for the music channel. Called by timeline or explicitly.
        try:
            if self._is_mixer_ready() and pygame.mixer.music.get_busy():
                print("MainWindow.stop_audio_playback: Stopping active music on music channel.")
                pygame.mixer.music.stop()
                # pygame.mixer.music.unload() # Unloading here can be problematic if another part expects it loaded
            # else:
            #     print("MainWindow.stop_audio_playback: No active music or mixer not init.")
        except Exception as e:
            print(f"Warning: Error stopping pygame music in stop_audio_playback: {e}")

    @pyqtSlot()
    def clear_image_preview(self):
        if self.preview_label:
            print("Clearing image preview.")
            self.preview_label.setToolTip("No scene selected")
            self.preview_label.show_message(PREVIEW_PROMPT)
            if self._is_player_view_showing_scenes():
                self.player_view_window.clear_display("Waiting for scene...")

    @pyqtSlot()
    def _handle_next_scene_click(self):
        if self.timeline_editor:
            print("Next Scene clicked: Stopping audio (if any was playing via music channel)...")
            # Stop general music channel. Timeline's go_to_next_scene will handle its own logic.
            if not self.battle_music_is_playing: # Don't stop battle music with next scene
                 self.stop_audio_playback() 
            print("Next Scene clicked: Advancing timeline...")
            self.timeline_editor.go_to_next_scene()

    @pyqtSlot()
    def _toggle_timeline_playback(self):
        if self.timeline_editor.is_playing:
            self.timeline_editor.pause_playback()
        else:
            self.timeline_editor.start_playback()

    @pyqtSlot()
    def _update_presentation_button_states(self):
        if not self.timeline_editor or not self.play_button or \
           not self.next_scene_button or not self.insert_encounter_button or not self.stop_button:
            return
        self._update_clip_inspector_controls()
        is_playing_timeline = self.timeline_editor.is_playing
        can_play_or_step = not is_playing_timeline
        
        self.play_button.setText("Pause" if is_playing_timeline else "Play")
        # The shared pool has a play glyph. The Pause label conveys the active action.
        self.play_button.icon_name = None if is_playing_timeline else "play"
        self._update_workbench_timecode()
        self.next_scene_button.setEnabled(can_play_or_step)
        self.insert_encounter_button.setEnabled(can_play_or_step and not self.is_presentation_session_active) 
        if self.insert_encounter_action:
            self.insert_encounter_action.setEnabled(can_play_or_step and not self.is_presentation_session_active)
        self.stop_button.setEnabled(is_playing_timeline or self.timeline_editor.is_paused)
        if self.dm_panel_button:
            self.dm_panel_button.setEnabled(True)
        if self.open_dm_panel_action:
            self.open_dm_panel_action.setEnabled(True)
        if self.dm_control_panel:
            self._sync_dm_panel_from_timeline()

    def _collect_battle_clip_ids(self, timeline_data: list[dict[str, Any]]) -> set[str]:
        battle_clip_ids: set[str] = set()
        for clip in timeline_data:
            if not isinstance(clip, dict):
                continue
            if clip.get("track") != "Battle":
                continue
            clip_id = clip.get("id")
            if isinstance(clip_id, str) and clip_id:
                battle_clip_ids.add(clip_id)
        return battle_clip_ids

    def _load_encounter_runtime_map(self, raw_runtime: Any) -> dict[str, dict[str, Any]]:
        if not isinstance(raw_runtime, dict):
            return {}
        normalized: dict[str, dict[str, Any]] = {}
        for clip_id, runtime_state in raw_runtime.items():
            if isinstance(clip_id, str) and clip_id and isinstance(runtime_state, dict):
                normalized[clip_id] = runtime_state
        return normalized

    def _prune_runtime_for_existing_clips(
        self,
        runtime_map: dict[str, dict[str, Any]],
        battle_clip_ids: set[str]
    ) -> dict[str, dict[str, Any]]:
        return {
            clip_id: runtime_state
            for clip_id, runtime_state in runtime_map.items()
            if clip_id in battle_clip_ids and isinstance(runtime_state, dict)
        }

    def _get_battle_clip_setup_revision(self, clip_id: str) -> int:
        if not clip_id or not self.timeline_editor:
            return 0
        clip_data = self.timeline_editor.get_clip_by_id(clip_id)
        if not isinstance(clip_data, dict):
            return 0
        try:
            return max(0, int(clip_data.get("battle_setup_revision", 0)))
        except (TypeError, ValueError):
            return 0

    def _sync_saved_encounter_data_from_profile(self, profile_path: str) -> bool:
        if not isinstance(profile_path, str) or not profile_path:
            return False

        profile = self.token_profiles.get(profile_path)
        if not isinstance(profile, dict):
            return False

        footprint_w, footprint_h = get_footprint_dimensions(profile)
        visual_fit_mode = normalize_visual_fit_mode(
            profile.get("visual_fit_mode", DEFAULT_TOKEN_VISUAL_FIT_MODE)
        )
        profile_name = ensure_profile_name(profile, profile_path)
        changed = False

        def sync_authored_tokens(raw_tokens: Any, include_name: bool = False) -> None:
            nonlocal changed
            if not isinstance(raw_tokens, list):
                return
            for raw_token in raw_tokens:
                if not isinstance(raw_token, dict) or raw_token.get("path") != profile_path:
                    continue
                if include_name and raw_token.get("name") != profile_name:
                    raw_token["name"] = profile_name
                    changed = True
                if raw_token.get("footprint_w") != footprint_w:
                    raw_token["footprint_w"] = footprint_w
                    changed = True
                if raw_token.get("footprint_h") != footprint_h:
                    raw_token["footprint_h"] = footprint_h
                    changed = True
                normalized_token_fit_mode = normalize_visual_fit_mode(
                    raw_token.get("visual_fit_mode", DEFAULT_TOKEN_VISUAL_FIT_MODE)
                )
                if normalized_token_fit_mode != visual_fit_mode:
                    raw_token["visual_fit_mode"] = visual_fit_mode
                    changed = True

        if self.timeline_editor:
            for clip_data in self.timeline_editor.timeline_clips:
                if not isinstance(clip_data, dict) or clip_data.get("track") != "Battle":
                    continue
                sync_authored_tokens(clip_data.get("tokens"))
                map_tiers = clip_data.get("map_tiers")
                if isinstance(map_tiers, list):
                    for tier in map_tiers:
                        if not isinstance(tier, dict):
                            continue
                        sync_authored_tokens(tier.get("tokens"))

        for runtime_state in self.encounter_runtime_by_clip_id.values():
            if not isinstance(runtime_state, dict):
                continue
            sync_authored_tokens(runtime_state.get("tokens"), include_name=True)
            map_tiers = runtime_state.get("map_tiers")
            if isinstance(map_tiers, list):
                for tier in map_tiers:
                    if not isinstance(tier, dict):
                        continue
                    sync_authored_tokens(tier.get("tokens"), include_name=True)

        return changed

    @pyqtSlot(str)
    def _handle_profile_edited(self, profile_path: str) -> None:
        if self.battle_map_widget:
            self.battle_map_widget.sync_tokens_from_profiles(token_path_filter=profile_path)
        if self._sync_saved_encounter_data_from_profile(profile_path):
            self.mark_project_as_modified(True)
        self._sync_dm_panel_from_timeline()

    def _snapshot_active_encounter_runtime(self) -> bool:
        if not self.battle_map_widget:
            return False
        if not self.active_encounter_clip_id:
            return False
        if not self.stacked_widget or self.stacked_widget.currentIndex() != BATTLE_MAP_VIEW_INDEX:
            return False

        try:
            runtime_state = self.battle_map_widget.export_runtime_state()
        except Exception as e:
            print(f"Warning: Failed to export encounter runtime state: {e}")
            traceback.print_exc()
            return False

        if not isinstance(runtime_state, dict):
            return False

        clip_id = self.active_encounter_clip_id
        runtime_state["_battle_setup_revision"] = self._get_battle_clip_setup_revision(clip_id)
        previous_runtime = self.encounter_runtime_by_clip_id.get(clip_id)
        self.encounter_runtime_by_clip_id[clip_id] = runtime_state
        return previous_runtime != runtime_state

    def _confirm_discard_changes(self):
        if not self.project_modified: return True
        reply = QMessageBox.question(self, 'Unsaved Changes',
                                     'You have unsaved changes. Do you want to save them before proceeding?',
                                     QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                                     QMessageBox.StandardButton.Save)
        if reply == QMessageBox.StandardButton.Save: return self.save_project()
        elif reply == QMessageBox.StandardButton.Cancel: return False
        return True

    def _reset_live_battle_for_project_change(self) -> None:
        self.timeline_resume_timer.stop()
        self.player_battle_sync_timer.stop()
        self.player_battle_refresh_debounce_timer.stop()
        if self.initiative_manager_dialog and self.initiative_manager_dialog.isVisible():
            self.initiative_manager_dialog.close()
        self._sync_full_manual_action(False)
        if self.battle_map_widget:
            self.battle_map_widget.clear_live_encounter()
        self._project_load_generation += 1
        self.active_encounter_clip_id = None
        self.player_battle_locked_stage_id = None
        self._player_battle_locked_encounter_id = None
        if self.stacked_widget and self.stacked_widget.currentIndex() != PRESENTATION_VIEW_INDEX:
            self.stacked_widget.setCurrentIndex(PRESENTATION_VIEW_INDEX)
        self.clear_image_preview()
        if self.live_workspace is not None:
            self.live_workspace.miniature.show_frame(None, "Presentation inactive")
        if self.player_view_window is not None:
            self.player_view_window.clear_display("Waiting for scene...")

    @pyqtSlot()
    def new_project(self):
        if not self._confirm_discard_changes(): return
        print("Creating new project...")
        if self.battle_music_is_playing: # Stop battle music if a new project is created
            if self._is_mixer_ready():
                pygame.mixer.music.stop()
            else:
                self._show_audio_unavailable_warning_once("starting a new project")
            self.battle_music_is_playing = False
        self.stop_audio_playback() # Stop any other timeline audio
        self._cleanup_loaded_project_temp_dir()
        if self.asset_bin: self.asset_bin.clear_assets()
        if self.timeline_editor: self.timeline_editor.clear_timeline()
        self.dm_runtime_state = {"clip_overrides": {}, "skip_ranges": [], "meta": {}}
        self.token_profiles.clear()
        self.encounter_runtime_by_clip_id.clear()
        self.current_project_path = None
        self.mark_project_as_modified(False)
        self._set_initial_window_title()
        self._reset_live_battle_for_project_change()
        self._update_presentation_button_states()
        
        if self.delete_clip_action: self.delete_clip_action.setEnabled(False)
        if self.delete_selected_clip_button: self.delete_selected_clip_button.setEnabled(False)
        self._sync_dm_panel_from_timeline()
        
        print("New project created.")

    @pyqtSlot()
    def save_project(self):
        if self.current_project_path and os.path.exists(os.path.dirname(self.current_project_path)):
            return self._perform_save(self.current_project_path)
        return self.save_project_as()

    @pyqtSlot()
    def save_project_as(self):
        suggested_name = "my_campaign"
        start_dir = os.path.dirname(self.current_project_path) if self.current_project_path else ""
        
        fileName, _ = QFileDialog.getSaveFileName(self, "Save Project As...",
                                                  os.path.join(start_dir, f"{suggested_name}.{PROJECT_FILE_EXTENSION}"),
                                                  PROJECT_FILE_FILTER)
        if fileName:
            if not fileName.lower().endswith(f".{PROJECT_FILE_EXTENSION}"):
                fileName += f".{PROJECT_FILE_EXTENSION}"
            return self._perform_save(fileName)
        return False

    def _perform_save(self, filePath: str):
        print(f"Saving project to: {filePath}")
        # Stop battle music before saving if it's playing to avoid file lock issues on some OS, though unlikely with Pygame mixer.
        # Timeline audio is implicitly stopped by timeline_editor if needed, or explicitly.
        # For consistency, if battle music is playing, we might want to stop it.
        # However, saving shouldn't interrupt an ongoing battle. Let's assume it's fine for now.
        # self.stop_audio_playback() # This would stop timeline audio.
        if not self.asset_bin or not self.timeline_editor:
            QMessageBox.critical(self, "Save Error", "Core components not initialized.")
            return False
        try:
            self._snapshot_active_encounter_runtime()
            assets_data = self.asset_bin.get_assets_data_for_save()
            timeline_data = self.timeline_editor.get_timeline_data_for_save()
            battle_clip_ids = self._collect_battle_clip_ids(timeline_data)
            encounter_runtime = self._prune_runtime_for_existing_clips(
                self.encounter_runtime_by_clip_id,
                battle_clip_ids
            )
            self.encounter_runtime_by_clip_id = dict(encounter_runtime)
            project_data = {
                "version": CURRENT_PROJECT_VERSION,
                "assets": assets_data,
                "timeline": timeline_data,
                "token_profiles": self.token_profiles,
                "encounter_runtime": encounter_runtime,
            }
            save_project_package(filePath, project_data)
            
            self.current_project_path = filePath
            self.mark_project_as_modified(False)
            self.setWindowTitle(f"D&D Campaign Presenter - {os.path.basename(filePath)}")
            print("Project saved successfully.")
            return True
        except Exception as e:
            error_msg = f"Could not save project file.\nError: {e}"
            print(f"Error saving project: {e}")
            traceback.print_exc()
            QMessageBox.critical(self, "Save Error", error_msg)
            return False

    @staticmethod
    def _is_valid_loaded_timeline_clip(item: Any) -> bool:
        if not isinstance(item, dict):
            return False
        track = item.get("track")
        if not isinstance(track, str) or not track.strip():
            return False
        if "start_time" in item:
            start_time = item["start_time"]
            if (
                isinstance(start_time, bool)
                or not isinstance(start_time, (int, float))
                or not math.isfinite(float(start_time))
            ):
                return False
        if "duration" in item and item["duration"] is not None:
            duration = item["duration"]
            if (
                isinstance(duration, bool)
                or not isinstance(duration, (int, float))
                or not math.isfinite(float(duration))
            ):
                return False
        for str_key in ("id", "name", "path_or_name"):
            if str_key in item and not isinstance(item[str_key], str):
                return False
        if "path" in item:
            path_value = item["path"]
            if track in ("Image", "Audio"):
                if not isinstance(path_value, str):
                    return False
            elif path_value is not None and not isinstance(path_value, str):
                return False
        return True

    @pyqtSlot()
    def load_project(self):
        if not self._confirm_discard_changes(): return
        
        start_dir = os.path.dirname(self.current_project_path) if self.current_project_path else ""
        fileName, _ = QFileDialog.getOpenFileName(self, "Load Project", start_dir, PROJECT_FILE_FILTER)
        
        if fileName:
            if not self.asset_bin or not self.timeline_editor:
                QMessageBox.critical(self, "Load Error", "Core components not initialized.")
                return

            print(f"Loading project from: {fileName}")
            previous_loaded_temp_dir = self._loaded_project_temp_dir
            new_loaded_temp_dir = None
            load_committed = False
            try:
                try:
                    loaded_project = load_project_file(fileName)
                except PackageSizeLimitError as exc:
                    confirm = QMessageBox.warning(
                        self,
                        "Large Campaign Package",
                        f"{exc}\n\n"
                        "If this is a trusted campaign saved with an earlier version or "
                        "containing unusually large media files, do you want to open it anyway?",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No,
                    )
                    if confirm != QMessageBox.StandardButton.Yes:
                        return
                    loaded_project = load_project_file(fileName, enforce_size_limits=False)
                project_data = loaded_project.project_data
                new_loaded_temp_dir = loaded_project.extracted_dir
                if not isinstance(project_data, dict):
                    raise ValueError("Project payload must be a JSON object.")

                assets_data = project_data.get("assets", {})
                if not isinstance(assets_data, dict):
                    raise ValueError("Project assets field must be an object.")
                loaded_profiles = project_data.get("token_profiles", {})
                if not isinstance(loaded_profiles, dict):
                    raise ValueError("Project token_profiles field must be an object.")
                # Reject invalid profile values before disturbing the open campaign.
                try:
                    project_data["token_profiles"] = self._migrate_token_profiles(loaded_profiles)
                except (ValueError, TypeError, OverflowError) as exc:
                    raise ValueError("Invalid numeric value in token profiles.") from exc
                timeline_data = project_data.get("timeline", [])
                if not isinstance(timeline_data, list) or not all(
                    self._is_valid_loaded_timeline_clip(item) for item in timeline_data
                ):
                    raise ValueError("Project timeline field contains an invalid clip entry.")
                loaded_runtime_raw = project_data.get("encounter_runtime", {})
                if not isinstance(loaded_runtime_raw, dict):
                    raise ValueError("Project encounter_runtime field must be an object.")

                loaded_runtime = self._load_encounter_runtime_map(loaded_runtime_raw)
                battle_clip_ids = self._collect_battle_clip_ids(timeline_data)
                pruned_runtime = self._prune_runtime_for_existing_clips(
                    loaded_runtime,
                    battle_clip_ids,
                )

                loaded_version = project_data.get("version", "0.0")
                print(f"Loading project version: {loaded_version}")

                if self.battle_music_is_playing: # Stop any battle music from current project
                    if self._is_mixer_ready():
                        pygame.mixer.music.stop()
                    else:
                        self._show_audio_unavailable_warning_once("loading a project")
                    self.battle_music_is_playing = False
                self.stop_audio_playback() # Stop any timeline audio
                self.encounter_runtime_by_clip_id.clear()
                self.active_encounter_clip_id = None

                print("Clearing current state...")
                self.asset_bin.clear_assets()
                self.timeline_editor.clear_timeline()
                self.token_profiles.clear()
                
                print("Loading assets...")
                self.asset_bin.load_assets_from_data(assets_data)
                repaired_refs = self._repair_loaded_project_asset_references(project_data)
                if repaired_refs > 0:
                    print(f"Repaired {repaired_refs} loaded project asset reference(s).")

                repaired_profiles = project_data.get("token_profiles", {})
                self.token_profiles.update(repaired_profiles)
                print(f"Loaded {len(self.token_profiles)} token profiles.")

                self._ensure_token_profiles_for_assets()
                print("Assets loaded.")
                
                print("Loading timeline clips...")
                self.timeline_editor.load_timeline_from_data(timeline_data)
                print("Timeline clips loaded.")
                self.dm_runtime_state = self.timeline_editor.get_dm_runtime_state()

                self.encounter_runtime_by_clip_id = pruned_runtime
                self.current_project_path = fileName
                self.mark_project_as_modified(False)
                self.setWindowTitle(f"D&D Campaign Presenter - {os.path.basename(fileName)}")
                self._reset_live_battle_for_project_change()
                self._update_presentation_button_states()

                if self.delete_clip_action: self.delete_clip_action.setEnabled(False)
                if self.delete_selected_clip_button: self.delete_selected_clip_button.setEnabled(False)
                self._sync_dm_panel_from_timeline()

                self._loaded_project_temp_dir = new_loaded_temp_dir
                if previous_loaded_temp_dir and previous_loaded_temp_dir != new_loaded_temp_dir:
                    self._cleanup_temp_dir(previous_loaded_temp_dir)
                load_committed = True
                print("Project loaded successfully.")
            except FileNotFoundError: 
                error_msg = f"Project file not found:\n{fileName}"
                QMessageBox.critical(self, "Load Error", error_msg)
            except ValueError as e:
                error_msg = f"Could not read project file (invalid or unsupported format).\nFile: {fileName}\nError: {e}"
                QMessageBox.critical(self, "Load Error", error_msg)
            except Exception as e:
                error_msg = f"An unexpected error occurred while loading '{os.path.basename(fileName)}'.\nError: {e}"
                traceback.print_exc()
                QMessageBox.critical(self, "Load Error", error_msg)
            finally:
                if not load_committed and new_loaded_temp_dir and new_loaded_temp_dir != previous_loaded_temp_dir:
                    self._cleanup_temp_dir(new_loaded_temp_dir)

    def _migrate_token_profiles(self, loaded_profiles):
        migrated_profiles = {}
        # ADD 'dex_bonus' to default_stats
        default_stats = {
            'name': None,
            'max_hp': 10, 'ac': 10, 'speed': 30, 
            'current_hp': 10, 'death_saves_success': 0, 'death_saves_fail': 0,
            'initiative_bonus': 0, 
            'starting_initiative': None,
            'persistent_status': 'alive',
            'dex_bonus': 0, # <<<<<<<<<<<<<<<< ADDED THIS LINE
            'ability_mods': {}, # ability_mods will be handled by TokenProfileEditorDialog._get_or_create_profile
            'hit_dice': "1d8"   # hit_dice will also be handled by TokenProfileEditorDialog._get_or_create_profile
        }
        for path, profile_data in loaded_profiles.items():
            if not isinstance(profile_data, dict):
                print(f"Warning: Invalid profile data for '{path}', skipping.")
                continue
            
            # Start with a copy of the most basic defaults needed for migration
            migrated_profile = {
                'name': default_stats.get('name'),
                'max_hp': default_stats['max_hp'],
                'current_hp': default_stats['current_hp'],
                'ac': default_stats['ac'],
                'speed': default_stats['speed'],
                'initiative_bonus': default_stats.get('initiative_bonus', 0), # Ensure it exists from older versions
                'starting_initiative': default_stats.get('starting_initiative', None),
                'persistent_status': default_stats.get('persistent_status', 'alive'),
                'dex_bonus': default_stats.get('dex_bonus', 0) # <<<<<<<<<<<<<<<< ADDED THIS LINE for migration
            }
            # Update with loaded data, which might not have all new fields
            migrated_profile.update(profile_data) 
            
            # Ensure essential numeric fields are integers
            max_hp_val = migrated_profile.get('max_hp', default_stats['max_hp'])
            current_hp_val = migrated_profile.get('current_hp', default_stats['current_hp'])
            
            try: max_hp_val = int(max_hp_val) if max_hp_val is not None else default_stats['max_hp']
            except ValueError: max_hp_val = default_stats['max_hp']
            try: current_hp_val = int(current_hp_val) if current_hp_val is not None else default_stats['current_hp']
            except ValueError: current_hp_val = default_stats['current_hp']

            migrated_profile['max_hp'] = max_hp_val
            migrated_profile['current_hp'] = min(current_hp_val, max_hp_val)
            migrated_profile['initiative_bonus'] = int(migrated_profile.get('initiative_bonus', 0))
            starting_initiative_val = migrated_profile.get('starting_initiative', None)
            if starting_initiative_val in (None, ""):
                migrated_profile['starting_initiative'] = None
            else:
                try:
                    migrated_profile['starting_initiative'] = max(-100, min(100, int(starting_initiative_val)))
                except (TypeError, ValueError):
                    migrated_profile['starting_initiative'] = None
            persistent_status_val = str(migrated_profile.get('persistent_status', 'alive')).strip().lower()
            if persistent_status_val not in {"alive", "unconscious", "stable", "dead"}:
                persistent_status_val = 'alive'
            if migrated_profile['current_hp'] > 0:
                persistent_status_val = 'alive'
            elif persistent_status_val == 'alive':
                if migrated_profile['current_hp'] < 0:
                    persistent_status_val = 'dead'
                elif int(migrated_profile.get('death_saves_fail', 0)) >= 3:
                    persistent_status_val = 'dead'
                elif int(migrated_profile.get('death_saves_success', 0)) >= 3:
                    persistent_status_val = 'stable'
                else:
                    persistent_status_val = 'unconscious'
            migrated_profile['persistent_status'] = persistent_status_val
            migrated_profile['dex_bonus'] = int(migrated_profile.get('dex_bonus', 0)) # <<<<<<<<<<<<<< Ensure int
            migrated_profile['name'] = ensure_profile_name(migrated_profile, path)

            # More complex fields like 'ability_mods' and 'hit_dice' will be fully populated
            # with defaults by TokenProfileEditorDialog._get_or_create_profile if missing
            # or when a profile is edited for the first time after migration.
            # This keeps migration simpler.
            
            migrated_profiles[path] = migrated_profile
        return migrated_profiles


    @pyqtSlot()
    def prompt_and_insert_encounter(self):
        if not self.timeline_editor: return
        if self.timeline_editor.is_playing:
            QMessageBox.warning(self, "Action Denied", "Cannot insert encounters during playback.")
            return
        
        text, ok = QInputDialog.getText(self, 'New Encounter', 'Enter a name for this encounter:')
        if ok and text:
            encounter_name = text.strip()
            if encounter_name:
                insert_time = self.timeline_editor.current_time_seconds \
                    if not self.timeline_editor.is_playing and self.timeline_editor.current_time_seconds > 0.001 \
                    else self.timeline_editor.get_timeline_end_time()
                self.timeline_editor.add_encounter_clip(encounter_name, insert_time)
            else:
                QMessageBox.warning(self, "Invalid Name", "Encounter name cannot be empty.")

    # NEW METHOD to handle pre-encounter logic
    @pyqtSlot(dict)
    def handle_battle_encounter_triggered(self, clip_data: dict):
        if not self.timeline_editor:
            print("Error: MainWindow.handle_battle_encounter_triggered - TimelineEditor missing.")
            return

        battle_clip_uid = clip_data.get('id')
        print(f"MainWindow: Battle encounter triggered by clip UID: {battle_clip_uid}. Data: {clip_data.get('name', 'Unnamed')}")

        self.was_timeline_playing_before_battle = self.timeline_editor.is_playing

        # Store the UID of the battle clip on the timeline_editor for its resume logic
        self.timeline_editor.just_finished_battle_clip_uid = battle_clip_uid
        print(f"MainWindow: Storing just_finished_battle_clip_uid on timeline_editor = {self.timeline_editor.just_finished_battle_clip_uid}")

        if self.was_timeline_playing_before_battle:
            print("MainWindow: Timeline was playing, stopping playback before starting encounter.")
            # stop_playback(reset_time=False) ensures current_time_seconds is at the battle clip's start
            self.timeline_editor.stop_playback(reset_time=False)
        else:
            # Even if not playing, ensure any stray timeline audio is stopped.
            # TimelineEditorWidget.stop_playback handles this.
            # This will also stop and unload music from pygame.mixer.music if it was busy.
            self.timeline_editor.stop_playback(reset_time=False, clear_activated_clips=False) 
            print("MainWindow: Timeline was not playing, ensured timeline audio is stopped.")


        # Proceed to start the encounter (which will load the map and handle battle music)
        self.start_encounter(clip_data)


    # MODIFIED METHOD start_encounter
    @pyqtSlot(dict) # This slot is now called by handle_battle_encounter_triggered
    def start_encounter(self, clip_data: dict):
        if not self.battle_map_widget or not self.stacked_widget:
            print("Error: MainWindow.start_encounter - Core components missing.")
            return
        
        self.timeline_resume_timer.stop()
        encounter_name = clip_data.get('name', 'Unnamed Encounter')
        battle_clip_uid = clip_data.get('id') # For logging or future use if needed here
        print(f"MainWindow.start_encounter: Switching to Encounter View: '{encounter_name}' (UID: {battle_clip_uid})")
        self.active_encounter_clip_id = battle_clip_uid if isinstance(battle_clip_uid, str) and battle_clip_uid else None
        
        # Logic to stop timeline playback and set just_finished_battle_clip_uid
        # has been moved to handle_battle_encounter_triggered.
            
        self.battle_map_widget.load_encounter(clip_data) # BattleMapWidget uses its internal token_profiles_ref
        if self.active_encounter_clip_id:
            runtime_state = self.encounter_runtime_by_clip_id.get(self.active_encounter_clip_id)
            if isinstance(runtime_state, dict):
                try:
                    current_setup_revision = self._get_battle_clip_setup_revision(self.active_encounter_clip_id)
                    runtime_revision_raw = runtime_state.get("_battle_setup_revision", None)
                    runtime_setup_revision: Union[int, None]
                    try:
                        runtime_setup_revision = int(runtime_revision_raw) if runtime_revision_raw is not None else None
                    except (TypeError, ValueError):
                        runtime_setup_revision = None

                    runtime_mismatch = False
                    if runtime_setup_revision is not None:
                        runtime_mismatch = runtime_setup_revision != current_setup_revision
                    elif current_setup_revision > 0:
                        # Runtime snapshot predates revision tracking and authored encounter was edited since then.
                        runtime_mismatch = True

                    if runtime_mismatch:
                        print(
                            "MainWindow.start_encounter: Skipping stale runtime state for clip "
                            f"'{self.active_encounter_clip_id}' "
                            f"(runtime rev={runtime_setup_revision}, clip rev={current_setup_revision})."
                        )
                        self.encounter_runtime_by_clip_id.pop(self.active_encounter_clip_id, None)
                    else:
                        self.battle_map_widget.apply_runtime_state(runtime_state)
                        print(f"MainWindow.start_encounter: Restored runtime state for clip '{self.active_encounter_clip_id}'.")
                except Exception as e:
                    print(f"Warning: Failed to restore runtime state for clip '{self.active_encounter_clip_id}': {e}")
                    traceback.print_exc()
        lock_key = self._current_encounter_lock_key()
        if not self.player_battle_follow_dm_stage and (
            lock_key is None
            or self._player_battle_locked_encounter_id != lock_key
            or self.player_battle_locked_stage_id is None
        ):
            self.player_battle_locked_stage_id = self.battle_map_widget.get_current_tier_id()
            self._player_battle_locked_encounter_id = lock_key

        self.stacked_widget.setCurrentIndex(BATTLE_MAP_VIEW_INDEX)
        self._sync_full_manual_action(self.battle_map_widget.is_full_manual_mode_enabled())
        self.live_workspace.refresh_manual()
        QTimer.singleShot(0, self.battle_map_widget.fit_view_to_map)
        QTimer.singleShot(60, self.battle_map_widget.fit_view_to_map)
        self.battle_map_widget.setFocus()
        self._sync_dm_panel_from_timeline()
        if self.is_presentation_session_active:
            self.player_battle_sync_timer.start()
            self._request_player_battle_snapshot_refresh()
            self._sync_player_battle_snapshot()

        # --- New Battle Music Logic ---
        battle_music_path = clip_data.get("battle_music_path")
        battle_music_volume = 1.0
        if self.timeline_editor and isinstance(battle_clip_uid, str) and battle_clip_uid:
            battle_music_volume = self.timeline_editor.get_effective_battle_music_volume_for_clip(battle_clip_uid)
        else:
            try:
                battle_music_volume = max(0.0, min(1.0, float(clip_data.get("battle_music_volume", 1.0))))
            except (TypeError, ValueError):
                battle_music_volume = 1.0
        battle_music_loop = bool(clip_data.get("battle_music_loop", True))
        if self.timeline_editor and isinstance(battle_clip_uid, str) and battle_clip_uid:
            battle_music_loop = self._get_effective_battle_music_loop_for_clip(battle_clip_uid)

        if self.battle_music_is_playing: 
            print("MainWindow.start_encounter: Warning - Battle music was already playing; stopping it before starting new track.")
            if self._is_mixer_ready():
                pygame.mixer.music.stop()
            else:
                self._show_audio_unavailable_warning_once("starting an encounter")
            self.battle_music_is_playing = False
            self._active_battle_music_path = None

        if battle_music_path and os.path.exists(battle_music_path):
            if not self._is_mixer_ready():
                self._show_audio_unavailable_warning_once("playing battle music")
                self.battle_music_is_playing = False
                self._active_battle_music_path = None
            else:
                try:
                    from core.audio_waveform import audio_mixer_lock
                    print(f"MainWindow.start_encounter: Attempting to play battle music: {battle_music_path}")
                    with audio_mixer_lock():
                        pygame.mixer.music.load(battle_music_path)
                    pygame.mixer.music.set_volume(battle_music_volume)
                    pygame.mixer.music.play(loops=-1 if battle_music_loop else 0, fade_ms=1000)
                    self.battle_music_is_playing = True
                    self._active_battle_music_path = battle_music_path
                    self._active_battle_music_loop = battle_music_loop
                    print(f"MainWindow.start_encounter: Battle music '{os.path.basename(battle_music_path)}' started.")
                except pygame.error as e:
                    print(f"MainWindow.start_encounter: Pygame error playing battle music {battle_music_path}: {e}")
                    QMessageBox.warning(self, "Audio Error",
                                        f"Could not play battle music:\n{os.path.basename(battle_music_path)}\n\nError: {e}")
                    self.battle_music_is_playing = False
                    self._active_battle_music_path = None
        elif battle_music_path: 
            print(f"MainWindow.start_encounter: Battle music path specified but not found: {battle_music_path}")
            QMessageBox.warning(self, "File Not Found",
                                f"Battle music file not found:\n{os.path.basename(battle_music_path)}")
            self.battle_music_is_playing = False
            self._active_battle_music_path = None
        else:
            print("MainWindow.start_encounter: No battle music specified for this encounter.")
            self.battle_music_is_playing = False
            self._active_battle_music_path = None
        # --- End of New Battle Music Logic ---
        
        # self.update_window_title() # Consider if title needs update for encounter mode

    def _resume_timeline_after_encounter(self):
        if (
            self.stacked_widget.currentIndex() != BATTLE_MAP_VIEW_INDEX
            and self.active_encounter_clip_id is None
            and not self.battle_map_widget.get_combat_status()[0]
        ):
            self.timeline_editor.start_playback()

    # MODIFIED METHOD end_encounter
    @pyqtSlot()
    def end_encounter(self): 
        if not self.stacked_widget or not self.timeline_editor: 
            print("Error: MainWindow.end_encounter - Core components missing.")
            return

        print("MainWindow.end_encounter: Ending Encounter...")
        if self.initiative_manager_dialog and self.initiative_manager_dialog.isVisible():
            self.initiative_manager_dialog.close()
        self._sync_full_manual_action(False)
        runtime_state_changed = self._snapshot_active_encounter_runtime()
        if runtime_state_changed:
            self.mark_project_as_modified(True)

        # --- New Battle Music Logic: Stop battle music ---
        if self.battle_music_is_playing:
            if self._is_mixer_ready():
                try:
                    print("MainWindow.end_encounter: Fading out battle music...")
                    pygame.mixer.music.fadeout(1000)  # 1s fade-out
                    print("MainWindow.end_encounter: Battle music fadeout initiated.")
                except pygame.error as e:
                    print(f"MainWindow.end_encounter: Pygame error fading out battle music: {e}")
                    pygame.mixer.music.stop() # Fallback to immediate stop
            else:
                self._show_audio_unavailable_warning_once("ending encounter audio")
            self.battle_music_is_playing = False # Music channel will be free after fadeout/stop
            self._active_battle_music_path = None
        # --- End of New Battle Music Logic ---

        if self.stacked_widget.currentIndex() == BATTLE_MAP_VIEW_INDEX:
            print("MainWindow.end_encounter: Switching back to Presentation View")
            self.stacked_widget.setCurrentIndex(PRESENTATION_VIEW_INDEX)
            self.player_battle_sync_timer.stop()
            self.player_battle_refresh_debounce_timer.stop()
            self._refresh_player_view_for_current_mode()
            self._sync_dm_panel_from_timeline()
            
            timeline = self.timeline_editor

            # Use the flag set in handle_battle_encounter_triggered
            if self.was_timeline_playing_before_battle:
                print("MainWindow.end_encounter: Continuous play mode was active. Attempting to resume timeline playback...")
                # timeline.just_finished_battle_clip_uid should have been set by handle_battle_encounter_triggered
                
                # Ensure playhead is visible, then start playback.
                # TimelineEditorWidget's start_playback will use its just_finished_battle_clip_uid.
                if timeline.current_time_seconds is not None: # Check if current_time_seconds is valid
                    timeline._ensure_time_visible(timeline.current_time_seconds)
                    timeline.set_playhead_position(timeline.current_time_seconds)

                # Increased delay for smoother transition and fadeout
                self.timeline_resume_timer.start()
                self.was_timeline_playing_before_battle = False # Reset flag
            else:
                print("MainWindow.end_encounter: Manual play mode was active. Playback remains paused.")
                original_time = timeline.current_time_seconds
                if original_time is not None: # Check if current_time_seconds is valid
                    timeline.current_time_seconds += 0.01 
                    timeline.set_playhead_position(timeline.current_time_seconds)
                    timeline._ensure_time_visible(timeline.current_time_seconds)
                    print(f"MainWindow.end_encounter: Playhead advanced slightly past battle clip from {original_time:.2f}s to {timeline.current_time_seconds:.2f}s in manual mode.")
                self._update_presentation_button_states() # Update buttons as playback is paused
            
            timeline.setFocus()
        else:
            print("MainWindow.end_encounter: Warning - end_encounter called but not in Battle Map view.")
            self._sync_dm_panel_from_timeline()
        self.active_encounter_clip_id = None

    def closeEvent(self, event):
        if not self._closing_for_update:
            pre_close_snapshot = (
                self.timeline_editor.snapshot_authored_and_runtime_state()
                if self.timeline_editor is not None
                else None
            )
            pre_close_modified = self.project_modified
            if not self._resolve_dm_overrides_on_session_end():
                event.ignore()
                return
            if self.project_modified:
                reply = QMessageBox.question(
                    self,
                    'Unsaved Changes',
                    'You have unsaved changes. Do you want to save before exiting?',
                    QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Cancel,
                )
                if reply == QMessageBox.StandardButton.Save:
                    if self.save_project():
                        event.accept()
                    else:
                        if pre_close_snapshot is not None and self.timeline_editor is not None:
                            self.timeline_editor.restore_authored_and_runtime_state(pre_close_snapshot)
                            self.mark_project_as_modified(pre_close_modified)
                            self.dm_runtime_state = self.timeline_editor.get_dm_runtime_state()
                            self._sync_dm_panel_from_timeline()
                        event.ignore()
                elif reply == QMessageBox.StandardButton.Cancel:
                    if pre_close_snapshot is not None and self.timeline_editor is not None:
                        self.timeline_editor.restore_authored_and_runtime_state(pre_close_snapshot)
                        self.mark_project_as_modified(pre_close_modified)
                        self.dm_runtime_state = self.timeline_editor.get_dm_runtime_state()
                        self._sync_dm_panel_from_timeline()
                    event.ignore()
                else:
                    event.accept()
            else:
                event.accept()
        else:
            event.accept()

        if event.isAccepted():
            self.timeline_resume_timer.stop()
            self.player_battle_sync_timer.stop()
            self.player_battle_refresh_debounce_timer.stop()
            self.timeline_editor.handle_manual_stop()
            self.stop_audio_playback()
            self.battle_music_is_playing = False
            self.is_presentation_session_active = False
            if self.player_view_window is not None:
                self.player_view_window.close()
            if (
                self._startup_update_check_thread is not None
                and self._startup_update_check_thread.isRunning()
            ):
                thread = self._startup_update_check_thread
                self._startup_update_check_thread = None
                try:
                    thread.checkSucceeded.disconnect()
                except TypeError:
                    pass
                detach_running_thread(thread)
            save_window_geometry(self, "main_window")
            if self.dm_control_panel:
                self.dm_control_panel.close()
            from core.audio_waveform import shutdown_waveform_loader
            shutdown_waveform_loader()
            self._cleanup_loaded_project_temp_dir()
            print("Application closing. Quitting Pygame mixer.")
            if self._is_mixer_ready(): pygame.mixer.quit()


    @pyqtSlot(str)
    def handle_audio_clip_activated_on_timeline(self, audio_path: str):
        # This method is a notification. TimelineEditorWidget handles actual playback.
        # Do NOT call pygame.mixer.music here for timeline audio.
        if not self.battle_music_is_playing: # Only log if not in a battle with battle music
            print(f"MainWindow Notified: Timeline audio '{os.path.basename(audio_path)}' now active (handled by TimelineEditor).")
        else:
            print(f"MainWindow Notified: Timeline audio '{os.path.basename(audio_path)}' would be active, but battle music is playing.")
        pass
