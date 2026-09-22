"""Capture current D&D Campaign Presenter UI states for visual research.

This harness runs the existing widgets offscreen with temporary Qt settings.
It intentionally does not load or save a campaign package.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QSettings, QSize
from PyQt6.QtWidgets import QApplication
import pygame

from ui.dialog_theme import install_readable_popup_theme
from ui.main_window import MainWindow
from ui.encounter_setup_dialog import EncounterSetupDialog
from ui.dm_control_panel import DMControlPanelDialog
from ui.initiative_manager_dialog import InitiativeManagerDialog
from ui.profile_manager_dialog import ProfileManagerDialog
from ui.token_profile_editor_dialog import TokenProfileEditorDialog
from ui.manual_controls_dialog import ManualControlsDialog
from ui.hotkey_settings_dialog import HotkeySettingsDialog
from ui.action_resolution_dialog import ActionResolutionDialog
from ui.token_notes_dialog import TokenNotesDialog
from ui.user_manual_dialog import UserManualDialog


OUT = ROOT / "docs" / "ui-redesign" / "current-ui"
TOKEN_IMAGE = ROOT / "resources" / "all_fog_texture.png"


def pump(app: QApplication) -> None:
    # The offscreen plugin can loop while draining map/timeline posted events.
    # Widget show/layout is synchronous enough for these captures.
    return None


def capture(widget, name: str, app: QApplication) -> None:
    widget.show()
    pump(app)
    # Dialogs with a minimum size can otherwise be captured before layout settles.
    if widget.width() < 720 or widget.height() < 500:
        widget.resize(max(widget.width(), 720), max(widget.height(), 500))
    pump(app)
    image = widget.grab()
    target = OUT / f"{name}.png"
    if not image.save(str(target)):
        raise RuntimeError(f"Could not save screenshot: {target}")
    widget.close()
    pump(app)


def capture_menu(menu, name: str) -> None:
    menu.ensurePolished()
    menu.resize(menu.sizeHint())
    menu.show()
    image = menu.grab()
    target = OUT / f"{name}.png"
    if not image.save(str(target)):
        raise RuntimeError(f"Could not save screenshot: {target}")
    menu.hide()


def synthetic_tokens(token_paths: list[str]) -> list[dict]:
    return [
        {
            "id": "goblin-1", "name": "Goblin Scout", "path": token_paths[0],
            "grid_x": 3, "grid_y": 2, "hp": 7, "max_hp": 7, "initiative": 16,
            "status": "alive", "combat_participation": "active", "player_visibility": "visible",
            "grid_location": "D3", "tier_id": "stage_1", "tier_name": "Courtyard",
        },
        {
            "id": "guard-1", "name": "Town Guard", "path": token_paths[1],
            "grid_x": 6, "grid_y": 4, "hp": 12, "max_hp": 18, "initiative": 12,
            "status": "alive", "combat_participation": "active", "player_visibility": "visible",
            "grid_location": "G5", "tier_id": "stage_1", "tier_name": "Courtyard",
        },
        {
            "id": "merchant-1", "name": "Mira the Merchant", "path": token_paths[2],
            "grid_x": 9, "grid_y": 3, "hp": 9, "max_hp": 9, "initiative": None,
            "status": "alive", "combat_participation": "reserve", "player_visibility": "hidden",
            "grid_location": "J4", "tier_id": "stage_1", "tier_name": "Courtyard",
        },
    ]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dnd-ui-capture-") as settings_dir:
        # Keep geometry and hotkey QSettings completely outside the user's profile.
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, settings_dir)
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        app = QApplication.instance() or QApplication(sys.argv)
        app.setApplicationName("D&D Campaign Presenter UI Capture")
        app.setOrganizationName("D&D Campaign Presenter UI Capture")
        install_readable_popup_theme(app)
        try:
            pygame.mixer.init()
        except pygame.error:
            # The dummy SDL driver should make this succeed; keep captures usable
            # if a host has no mixer device at all.
            pass

        token_paths = []
        for filename in ("goblin-scout.png", "town-guard.png", "mira-merchant.png"):
            target = Path(settings_dir) / filename
            shutil.copy2(TOKEN_IMAGE, target)
            token_paths.append(str(target))
        tokens = synthetic_tokens(token_paths)

        main_window = MainWindow(audio_startup_error=None)
        main_window.resize(1280, 860)

        # Presentation screen and menu bar (real MainWindow widgets).
        capture(main_window, "01-main-window", app)
        main_window.show()
        pump(app)
        if main_window.menuBar().actions():
            capture_menu(main_window.menuBar().actions()[0].menu(), "02-main-window-menu-visible")
        hotkey_entries = main_window._build_hotkey_dialog_entries()
        reserved_shortcuts = main_window._build_reserved_shortcut_map()
        main_window.close()
        pump(app)

        profiles = {
            token_paths[0]: {
                "name": "Goblin Scout", "max_hp": 7, "current_hp": 7,
                "ac": 15, "speed": 30, "initiative_bonus": 2, "dex_bonus": 2,
                "hit_dice": "2d6", "persistent_status": "alive",
            },
            token_paths[1]: {
                "name": "Town Guard", "max_hp": 18, "current_hp": 12,
                "ac": 16, "speed": 30, "initiative_bonus": 1, "dex_bonus": 1,
                "hit_dice": "2d8", "persistent_status": "alive",
            },
            token_paths[2]: {
                "name": "Mira the Merchant", "max_hp": 9, "current_hp": 9,
                "ac": 11, "speed": 25, "initiative_bonus": 0, "dex_bonus": 0,
                "hit_dice": "2d6", "persistent_status": "alive",
            },
        }
        encounter = EncounterSetupDialog(
            token_paths, token_profiles_ref=profiles,
            initial_settings={
                "name": "Courtyard Ambush", "map_path": str(TOKEN_IMAGE), "show_grid": True,
                "grid_size": 50, "tokens": tokens,
                "map_tiers": [{"id": "stage_1", "name": "Courtyard", "map_path": str(TOKEN_IMAGE),
                               "show_grid": True, "grid_size": 50, "tokens": tokens}],
            },
        )
        capture(encounter, "03-encounter-setup", app)

        dm = DMControlPanelDialog()
        dm.set_clip_snapshot([
            {"id": "intro", "label": "Arrival at the Courtyard", "start": 0.0, "duration": 42.0},
            {"id": "ambush", "label": "Goblin Ambush", "start": 42.0, "duration": 78.0},
            {"id": "aftermath", "label": "Aftermath", "start": 120.0, "duration": 35.0},
        ])
        dm.set_selected_clip_id("ambush")
        dm.set_runtime_state({"clip_overrides": {}, "skip_ranges": [{"start": 3.0, "end": 8.0}], "meta": {}})
        dm.set_session_controls_state(True, True)
        dm.set_manual_controls_state(False, {"initiative": True, "movement_rules": True})
        dm.set_battle_token_state(tokens, "guard-1")
        capture(dm, "04-dm-control-panel", app)

        # Initiative reads the actual BattleMapWidget snapshot after loading synthetic state.
        from ui.battle_map_widget import BattleMapWidget
        battle = BattleMapWidget(token_profiles_ref=profiles)
        battle.load_encounter({"name": "Courtyard Ambush", "map_tiers": [{
            "id": "stage_1", "name": "Courtyard", "map_path": str(TOKEN_IMAGE), "show_grid": True,
            "grid_size": 50, "tokens": tokens,
        }]})
        pump(app)
        initiative = InitiativeManagerDialog(battle)
        capture(initiative, "05-initiative-manager", app)

        profile_manager = ProfileManagerDialog(profiles)
        capture(profile_manager, "06-profile-manager", app)
        profile_editor = TokenProfileEditorDialog(profiles, token_paths[0])
        capture(profile_editor, "07-token-profile-editor", app)

        manual = ManualControlsDialog(
            {"initiative": True, "turn_enforcement": False, "movement_rules": True,
             "action_restrictions": False, "combat_automations": True},
            False, lambda _feature, _enabled: None,
        )
        capture(manual, "08-manual-controls", app)

        hotkeys = HotkeySettingsDialog(hotkey_entries, reserved_shortcuts)
        capture(hotkeys, "09-hotkey-settings", app)

        action = ActionResolutionDialog(
            "Goblin Scout", "Town Guard", "Single Target Attack",
            mode="default", sequence_context_text="Round 2 • Goblin Scout's turn",
        )
        capture(action, "10-action-resolution", app)
        notes = TokenNotesDialog("The merchant knows a second group is approaching from the east.")
        capture(notes, "11-token-notes", app)
        manual_doc = UserManualDialog()
        capture(manual_doc, "12-user-manual", app)

        app.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
