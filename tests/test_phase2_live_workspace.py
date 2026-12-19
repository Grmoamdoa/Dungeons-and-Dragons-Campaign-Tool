from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from PyQt6.QtCore import QCoreApplication, QEvent, QMimeData, QPoint, QPointF, QSettings, QSize, Qt
from PyQt6.QtGui import QAction, QColor, QContextMenuEvent, QDropEvent, QImage, QMouseEvent, QPixmap
from PyQt6.QtTest import QSignalSpy, QTest
from PyQt6.QtWidgets import QApplication, QDialog, QLabel, QMessageBox

from ui.asset_bin import ASSET_PATH_MIME_TYPE
from ui.battle_map_widget import BattleMapWidget, FOG_MODE_ALL, FOG_MODE_HIDE_TOKEN
from ui.main_window import BATTLE_MAP_VIEW_INDEX, PRESENTATION_VIEW_INDEX, MainWindow, MoveTokenToStageDialog
from ui.player_view_window import PlayerViewWindow
from ui.theme import StyledMenu, WalnutFrame
from ui.theme.widgets import ForestBaizeTray, ManualLever


def _solid(path: Path, color: str, size: QSize = QSize(360, 300)) -> str:
    image = QImage(size, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    if not image.save(str(path)):
        raise OSError(path)
    return str(path)


class TestLiveBattleWorkspace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.folder = tempfile.TemporaryDirectory(prefix="dnd-live-workspace-")
        cls.addClassCleanup(cls.folder.cleanup)

        def isolated_settings(*args):
            return QSettings(str(Path(cls.folder.name) / "settings.ini"), QSettings.Format.IniFormat)

        for module in ("ui.main_window", "ui.window_geometry"):
            patcher = patch(f"{module}.QSettings", side_effect=isolated_settings)
            patcher.start()
            cls.addClassCleanup(patcher.stop)

    def setUp(self):
        root = Path(self.folder.name)
        self.map_path = _solid(root / "green.png", "#244a37")
        second_map = _solid(root / "blue.png", "#263e64")
        scout = _solid(root / "Scout.png", "#da3a23", QSize(64, 64))
        guard = _solid(root / "Guard.png", "#72ae36", QSize(64, 64))
        self.encounter = {
            "id": "enc-1", "track": "Battle", "start_time": 12.0, "name": "Courtyard",
            "map_tiers": [
                {"id": "courtyard", "name": "Courtyard", "map_path": self.map_path, "show_grid": True,
                 "grid_size": 45, "grid_offset_x": -8, "grid_offset_y": 6, "tokens": [
                     {"id": "scout", "name": "Scout", "path": scout, "grid_x": 2, "grid_y": 2,
                      "initiative": 18, "hp": 24, "max_hp": 30},
                     {"id": "guard", "name": "Guard", "path": guard, "grid_x": 3, "grid_y": 2,
                      "initiative": 10},
                 ]},
                {"id": "hall", "name": "Great Hall", "map_path": second_map, "show_grid": False,
                 "grid_size": 30, "tokens": []},
            ],
        }
        with (
            patch.object(MainWindow, "_is_mixer_ready", return_value=True),
            patch("ui.main_window.QTimer.singleShot", lambda *args, **kwargs: None),
        ):
            self.window = MainWindow(audio_startup_error=None)
        self.addCleanup(self.cleanup_window)
        self.window.resize(1200, 800)
        self.window.show()
        self.window.activateWindow()
        self.window.timeline_editor.add_clip_from_data(self.encounter)
        self.window.start_encounter(self.encounter)
        self.battle = self.window.battle_map_widget
        self.workspace = self.window.live_workspace
        self.panel = self.window.dm_control_panel
        self.app.processEvents()
        self.battle.fit_view_to_map()

    def cleanup_window(self):
        self.window.player_battle_sync_timer.stop()
        self.window.player_battle_refresh_debounce_timer.stop()
        if self.window.player_view_window:
            self.window.player_view_window.close()
            self.window.player_view_window.deleteLater()
        if self.window.initiative_manager_dialog:
            self.window.initiative_manager_dialog.hide()
        self.panel.hide()
        self.window.hide()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()

    def project(self):
        audience = PlayerViewWindow()
        self.window.player_view_window = audience
        audience.resize(240, 135)
        audience.show()
        self.window.is_presentation_session_active = True
        self.app.processEvents()
        self.window._sync_player_battle_snapshot()
        return audience

    def assert_projection_matches(self, audience, *, active=True):
        miniature = self.workspace.miniature
        if active:
            self.assertIsNotNone(audience._current_pixmap)
            self.assertEqual(audience._current_pixmap.toImage(), miniature.frame.toImage())
            self.assertEqual(miniature.frame.size(), audience.get_render_size())
        else:
            self.assertIsNone(audience._current_pixmap)
            self.assertTrue(miniature.frame.isNull())
            self.assertEqual(miniature.grab().toImage().pixelColor(2, 2), QColor("black"))

    def test_dm_grid_override_never_changes_authored_or_projected_grid(self):
        size = QSize(360, 300)
        audience = self.battle.render_player_view_pixmap(size).toImage()
        legacy = self.battle.grab_player_view_snapshot().toImage()
        dm = self.battle.grab().toImage()
        self.workspace.grid_checkbox.click()
        self.assertFalse(self.battle.dm_grid_visible)
        self.assertTrue(self.battle.show_grid)
        self.assertTrue(self.battle.export_runtime_state()["show_grid"])
        self.assertTrue(self.encounter["map_tiers"][0]["show_grid"])
        self.assertEqual(audience, self.battle.render_player_view_pixmap(size).toImage())
        self.assertEqual(legacy, self.battle.grab_player_view_snapshot().toImage())
        self.assertNotEqual(dm, self.battle.grab().toImage())
        self.battle.switch_to_tier("hall")
        self.workspace.grid_checkbox.click()
        self.assertTrue(self.battle.dm_grid_visible)
        self.assertFalse(self.battle.show_grid)

    def test_rulers_share_grid_geometry_and_clip_pointer_coordinates(self):
        battle = self.battle
        size = QSize(360, 300)
        before = battle.render_player_view_pixmap(size).toImage()
        for offset in (-14, 11):
            battle.grid_offset_x, battle.grid_offset_y = offset, -offset
            battle._zoom_level = 1.75
            battle.view_offset = QPointF(30, 18)
            for checked in (True, False):
                self.window.show_grid_coords_action.setChecked(checked)
                self.assertEqual(self.workspace.coords_checkbox.isChecked(), checked)
                self.assertEqual(battle.show_grid_coords, checked)
                position = battle._map_to_widget_pos(battle._grid_to_map_pos((2, 2)))
                self.assertEqual(battle._widget_to_grid_pos(position), (2, 2))
                self.assertEqual(battle._widget_to_map_pos(position), battle._grid_to_map_pos((2, 2)))
                if checked:
                    self.assertIsNone(battle._widget_to_grid_pos(QPointF(12, 12)))
                viewport = battle._map_viewport()
                for horizontal in (True, False):
                    left = viewport.left() if horizontal else viewport.top()
                    right = viewport.right() if horizontal else viewport.bottom()
                    is_expected = False
                    for first, last, label in battle._ruler_spans(viewport, horizontal=horizontal):
                        self.assertGreaterEqual(first, left)
                        self.assertLessEqual(last, right)
                        ruler_point = QPointF((first + last) / 2, position.y()) if horizontal else QPointF(position.x(), (first + last) / 2)
                        col, row = battle._widget_to_grid_pos(ruler_point)
                        self.assertEqual(label, battle._grid_column_label(col) if horizontal else str(row + 1))
                        is_expected |= label == ("C" if horizontal else "3")
                    self.assertTrue(is_expected)
        battle.grid_offset_x, battle.grid_offset_y = -8, 6
        self.workspace.coords_checkbox.click()
        self.assertTrue(self.window.show_grid_coords_action.isChecked())
        self.assertEqual(before, battle.render_player_view_pixmap(size).toImage())
        legacy = battle.grab_player_view_snapshot().toImage()
        battle.show_grid_coords = False
        self.assertEqual(legacy, battle.grab_player_view_snapshot().toImage())
        self.assertFalse(self.window.show_grid_coords_action.isChecked())
        battle.fit_view_to_map()
        center = battle._map_to_widget_pos(QPointF(180, 150))
        self.assertEqual(center, battle._map_viewport().center())

    def test_ruler_gutter_rejects_drop_and_canvas_drop_lands_in_target_cell(self):
        battle = self.battle
        path = _solid(Path(self.folder.name) / "Reinforcement.png", "#a2ab58", QSize(36, 36))
        mime = QMimeData()
        mime.setData(ASSET_PATH_MIME_TYPE, path.encode("utf-8"))

        def drop(position):
            event = QDropEvent(position, Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                               Qt.KeyboardModifier.NoModifier)
            battle.dropEvent(event)
            return event.isAccepted()

        self.assertFalse(drop(QPointF(8, 8)))
        for ruler_enabled, target in ((True, (1, 1)), (False, (4, 3))):
            battle.show_grid_coords = ruler_enabled
            position = battle._map_to_widget_pos(battle._grid_to_map_pos(target))
            self.assertTrue(drop(position))
            QTest.mouseClick(battle, Qt.MouseButton.LeftButton, pos=position.toPoint())
            token = battle.tokens_on_map[battle._selected_token_index]
            self.assertEqual((token["grid_x"], token["grid_y"]), target)
            self.assertEqual(self.workspace.token_list.currentItem().data(Qt.ItemDataRole.UserRole), token["id"])

    def test_narrow_workspace_keeps_controls_in_view(self):
        self.assertEqual(self.window.size(), QSize(1200, 800))
        workspace = self.workspace
        sidebar = workspace.splitter.widget(1)
        self.assertEqual(sidebar.verticalScrollBar().maximum(), 0)
        for control in (workspace.fog_color_button, workspace.edit_profile_button,
                        workspace.linkage_checkboxes["Preserve Aspect"], workspace.apply_button):
            origin = control.mapTo(workspace, QPoint())
            self.assertTrue(workspace.rect().contains(origin))
            self.assertTrue(workspace.rect().contains(origin + control.rect().bottomRight()))

    def test_safe_projection_same_stage_visibility_fog_null_and_close(self):
        audience = self.project()
        self.assert_projection_matches(audience)
        visible_image = audience._current_pixmap.toImage()
        self.battle.set_token_player_visibility("scout", "hidden")
        self.assert_projection_matches(audience)
        self.assertNotEqual(audience._current_pixmap.toImage(), visible_image)
        for mutate in (
            lambda: self.battle.set_token_player_visibility("guard", "hidden"),
            lambda: self._paint_fog((1, 1)),
        ):
            with patch.object(self.battle, "render_player_follow_camera_frame", return_value=QPixmap()) as render:
                mutate()
                self.assertEqual(render.call_count, 1)
                self.assert_projection_matches(audience, active=False)
            self.window._sync_player_battle_snapshot()
            self.assert_projection_matches(audience)
        audience.close()
        self.assert_projection_matches(audience, active=False)
        self.assertEqual(self.workspace.miniature.status, "Presentation inactive")

    def _paint_fog(self, cell):
        self.battle.set_fog_tool_settings(False, FOG_MODE_ALL)
        self.assertTrue(self.battle._paint_fog_rect(cell, cell))
        self.battle._emit_fog_changed()

    def test_linkage_actions_and_locked_stage_precedence(self):
        audience = self.project()
        for label, action, default in (
            ("Follow Camera", self.window.player_battle_follow_dm_camera_action, True),
            ("Follow Zoom", self.window.player_battle_follow_dm_zoom_action, False),
            ("Preserve Aspect", self.window.player_battle_preserve_aspect_action, True),
            ("Follow Stage", self.window.player_battle_follow_dm_stage_action, True),
        ):
            checkbox = self.workspace.linkage_checkboxes[label]
            self.assertEqual(checkbox.isChecked(), default)
            checkbox.click()
            self.assertEqual(action.isChecked(), not default)
            action.setChecked(default)
            self.assertEqual(checkbox.isChecked(), default)
        self.workspace.linkage_checkboxes["Follow Stage"].click()
        self.battle.switch_to_tier("hall")
        with (
            patch.object(self.battle, "render_player_follow_camera_frame", side_effect=AssertionError),
            patch.object(self.battle, "render_player_stage_frame", wraps=self.battle.render_player_stage_frame) as locked,
        ):
            self.window._sync_player_battle_snapshot()
        locked.assert_called_once_with("courtyard", audience.get_render_size(), preserve_aspect=True)
        self.assert_projection_matches(audience)
        self.window.player_battle_locked_stage_id = "missing"
        self.window._sync_player_battle_snapshot()
        self.assert_projection_matches(audience, active=False)

    def test_hud_and_stage_switching(self):
        workspace, battle = self.workspace, self.battle
        self.assertEqual(self.window.stacked_widget.widget(BATTLE_MAP_VIEW_INDEX), workspace)
        self.assertTrue(battle._stage_selector.isHidden())
        workspace.stage_combo.setCurrentIndex(1)
        self.assertEqual(battle.get_current_tier_id(), "hall")
        self.assertEqual(workspace.stage_combo.currentText(), "Stage 2 • Great Hall")
        battle.switch_to_tier("courtyard")
        self.assertEqual(workspace.stage_combo.currentIndex(), 0)
        self.assertEqual(workspace.combat_status.text(), "Combat Idle")
        self.assertTrue(workspace.start_combat_button.isVisible())
        workspace.start_combat_button.click()
        self.assertTrue(workspace.next_turn_button.isVisible())
        self.assertTrue(workspace.end_combat_button.isVisible())
        self.assertIn("Round 1 • Active: Scout", workspace.combat_status.text())
        workspace.next_turn_button.click()
        self.assertIn("Active: Guard", workspace.combat_status.text())
        workspace.end_combat_button.click()
        self.assertEqual(workspace.combat_status.text(), "Combat Idle")
        workspace.end_encounter_button.click()
        self.assertEqual(self.window.stacked_widget.currentIndex(), PRESENTATION_VIEW_INDEX)
        standalone = BattleMapWidget()
        self.addCleanup(standalone.deleteLater)
        standalone.load_encounter(self.encounter)
        self.assertFalse(standalone._stage_selector.isHidden())

    def test_log_collapse_resize_empty_and_reset(self):
        battle = BattleMapWidget()
        self.addCleanup(battle.deleteLater)
        battle.resize(900, 650)
        battle.show()
        self.app.processEvents()
        self.assertTrue(battle._log_panel.isHidden())
        battle.logMessageGenerated.emit("A new round starts.")
        self.assertFalse(battle._log_panel.isHidden())
        battle._handle_log_resize_drag(battle._log_panel.size(), QPoint(24, -30))
        expanded = battle._log_panel.size()
        battle._log_collapse_button.click()
        self.assertLess(battle._log_panel.height(), expanded.height())
        self.assertTrue(battle._log_resize_handle.isHidden())
        battle._handle_log_resize_drag(battle._log_panel.size(), QPoint(24, -30))
        battle._log_collapse_button.click()
        self.assertEqual(battle._log_panel.size(), expanded)
        self.assertFalse(battle._log_resize_handle.isHidden())
        battle._log_collapse_button.click()
        battle.load_encounter(self.encounter)
        self.assertTrue(battle._log_panel.isHidden())
        self.assertFalse(battle._log_collapsed)

    def test_themed_context_menu_actions_idle_active_and_off_turn(self):
        battle = self.battle
        menus = []

        def inspect(menu, _pos):
            menus.append((type(menu), [action.text() for action in menu.actions()],
                          [label.text() for label in menu.findChildren(QLabel)],
                          {action.text(): action.isEnabled() for action in menu.actions()}))
            self.assertTrue(all(isinstance(action.menu(), StyledMenu) for action in menu.actions() if action.menu()))

        def open_menu(index):
            local = battle._map_to_widget_pos(battle.tokens_on_map[index]["rect_on_map"].center()).toPoint()
            battle.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, local, battle.mapToGlobal(local)))

        with patch.object(StyledMenu, "exec", new=inspect):
            open_menu(0)
            self.workspace.start_combat_button.click()
            open_menu(0)
            open_menu(1)
        self.assertEqual(len(menus), 3)
        for cls, texts, labels, enabled in menus:
            self.assertIs(cls, StyledMenu)
            self.assertTrue(any("Alive" in label for label in labels))
            self.assertFalse(any("<b>" in text for text in texts + labels))
            self.assertTrue(enabled["Player Visibility"])
            self.assertTrue(enabled["Combat Participation"])
            self.assertTrue(enabled["Notes..."])
        self.assertTrue(menus[0][3]["Move Token..."])
        self.assertTrue(menus[1][3]["Move Token..."])
        self.assertFalse(menus[2][3]["Move Token..."])

    def test_sidebar_multi_selection_actions_and_edit_primary(self):
        tokens = self.workspace.token_list
        tokens.tokenSelectionCommitted.emit("guard", ["scout", "guard"])
        self.assertEqual(self.panel._selected_battle_token_id, "guard")
        self.assertEqual(len(self.panel.battle_token_list.selectedItems()), 2)
        self.battle.tokenDataModified.emit()
        self.assertEqual(tokens.currentItem().data(Qt.ItemDataRole.UserRole), "guard")
        self.assertEqual(len(tokens.selectedItems()), 2)
        self.workspace.visibility_button.click()
        self.assertTrue(all(token["player_visibility"] == "hidden" for token in self.battle.tokens_on_map))
        self.assertEqual(self.workspace.visibility_button.text(), "Set Visible")
        self.panel.toggle_participation_button.click()
        self.assertTrue(all(token["combat_participation"] == "reserve" for token in self.battle.tokens_on_map))
        self.assertEqual(self.workspace.participation_button.text(), "Set Active")
        with patch.object(self.battle, "_handle_edit_profile") as edit:
            self.workspace.edit_profile_button.click()
        edit.assert_called_once_with(1)

        def choose_second_stage(dialog):
            dialog.stage_buttons.button(1).click()
            return QDialog.DialogCode.Accepted

        with patch.object(MoveTokenToStageDialog, "exec", new=choose_second_stage):
            self.workspace.move_stage_button.click()
        result = self.battle.get_dm_token_snapshot()["tokens"]
        self.assertEqual({(entry["id"], entry["tier_id"]) for entry in result},
                         {("scout", "hall"), ("guard", "hall")})
        self.assertEqual(len(tokens.selectedItems()), 2)
        self.panel.battle_token_list.tokenSelectionCommitted.emit("scout", ["scout"])
        self.assertEqual(len(tokens.selectedItems()), 1)
        self.assertEqual(tokens.currentItem().data(Qt.ItemDataRole.UserRole), "scout")

    def test_paint_tools_reflect_without_double_toggling(self):
        states = QSignalSpy(self.battle.paintToolsChanged)
        self.workspace.fog_checkbox.click()
        self.assertTrue(self.panel.add_fog_checkbox.isChecked())
        self.panel.add_difficult_terrain_checkbox.click()
        self.assertFalse(self.workspace.fog_checkbox.isChecked())
        self.assertTrue(self.workspace.terrain_checkbox.isChecked())
        self.workspace.fog_mode_combo.setCurrentIndex(1)
        self.assertEqual(self.panel.fog_mode_combo.currentData(), FOG_MODE_ALL)
        with patch("ui.dm_control_panel.QColorDialog.getColor", return_value=QColor("#654321")):
            self.workspace.fog_color_button.click()
        self.assertEqual(self.battle.get_paint_tool_state(), (False, True, FOG_MODE_ALL, "#654321"))
        self.assertEqual(self.panel.fog_color_button.text(), "#654321")
        self.workspace.terrain_checkbox.click()
        self.assertEqual(self.battle.get_paint_tool_state()[:2], (False, False))
        self.assertEqual(len(states), 5)

    def test_manual_master_restores_values_across_all_surfaces(self):
        self.window._handle_dm_initiative_manager_requested()
        manager = self.window.initiative_manager_dialog
        manager._show_manual_controls()
        dialog = manager._manual_controls_dialog
        controls = self.workspace.manual_checkboxes
        controls["movement_rules"].click()
        transitions = QSignalSpy(self.battle.fullManualModeChanged)
        self.workspace.full_manual_switch.click()
        self.assertTrue(self.window.full_manual_action.isChecked())
        self.assertTrue(self.panel.full_manual_checkbox.isChecked())
        self.assertTrue(manager._full_manual_button.isChecked())
        self.assertTrue(all(self.battle.is_manual_control_enabled(key) for key in controls))
        self.assertTrue(all(not checkbox.isEnabled() for checkbox in controls.values()))
        self.assertTrue(all(not checkbox.isEnabled() for checkbox in dialog._feature_checkboxes.values()))
        self.window.full_manual_action.setChecked(False)
        self.assertEqual(len(transitions), 2)
        self.assertFalse(self.workspace.full_manual_switch.isChecked())
        self.assertTrue(controls["movement_rules"].isChecked())
        self.assertFalse(controls["action_restrictions"].isChecked())
        self.assertTrue(all(checkbox.isEnabled() for checkbox in controls.values()))

    def test_compact_timeline_transport_and_session_controls(self):
        timeline = self.window.timeline_editor
        timeline.add_clip_from_data({"id": "audio", "track": "Audio", "path": self.map_path,
                                     "start_time": 0.0, "duration": 25.0})
        workspace = self.workspace
        workspace.mini_timeline.clipSelected.emit("audio")
        self.assertEqual(self.panel.get_selected_clip_id(), "audio")
        self.assertTrue(workspace.volume_slider.isEnabled())
        workspace.volume_slider.setValue(72)
        override = timeline.get_dm_runtime_state()["clip_overrides"]["audio"]
        self.assertAlmostEqual(override["volume"], 0.72)
        self.assertFalse(workspace.play_button.isEnabled())
        with patch.object(timeline, "start_playback") as play:
            self.panel.playPauseRequested.emit()
        play.assert_not_called()
        workspace.hide_clip_button.click()
        self.assertTrue(timeline.get_dm_runtime_state()["clip_overrides"]["audio"]["hidden"])
        workspace.reset_button.click()
        self.assertEqual(timeline.get_dm_runtime_state()["clip_overrides"], {})
        workspace.hide_clip_button.click()
        with (
            patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes),
            patch.object(QMessageBox, "information"),
        ):
            workspace.apply_button.click()
        self.assertFalse(next(clip for clip in timeline.timeline_clips if clip["id"] == "audio")["enabled"])
        workspace.open_dm_panel_button.click()
        self.assertTrue(self.panel.isVisible())

    def test_concealed_active_actor_does_not_reveal_arrow_or_movement_preview(self):
        battle = self.battle
        self.workspace.start_combat_button.click()
        size = QSize(360, 300)

        def frame():
            return battle.render_player_view_pixmap(size).toImage()

        scout = battle.tokens_on_map[0]
        origin = battle._get_token_anchor_grid(scout)
        for mode in (FOG_MODE_ALL, FOG_MODE_HIDE_TOKEN, "visibility"):
            with self.subTest(concealment=mode):
                if mode == "visibility":
                    battle.set_token_player_visibility("scout", "hidden")
                else:
                    battle.set_fog_tool_settings(False, mode)
                    battle._paint_fog_rect(origin, origin)
                battle._stop_active_turn_indicator()
                baseline = frame()
                battle._start_active_turn_indicator("scout")
                self.assertEqual(frame(), baseline)

                battle._handle_initiate_move(0)
                self.assertTrue(battle.is_selecting_move_target)
                target = (2, 3)
                battle.hovered_grid_square = target
                battle.current_highlighted_path = battle._find_path(origin, target, battle.highlighted_movement_squares)
                self.assertTrue(battle.current_highlighted_path)
                self.assertEqual(frame(), baseline)
                battle._cancel_move_selection()
                battle.set_token_player_visibility("scout", "visible")
                battle._remove_fog_at_grid(origin)

        visible_turn = frame()
        battle._stop_active_turn_indicator()
        self.assertNotEqual(frame(), visible_turn)

    def test_hidden_blocker_cannot_change_audience_route_into_fog(self):
        battle = self.battle
        origin, target = (2, 2), (5, 2)
        battle.set_fog_tool_settings(False, FOG_MODE_HIDE_TOKEN)
        battle._paint_fog_rect(target, target)
        battle.set_token_player_visibility("guard", "hidden")
        blocker = battle.tokens_on_map[1]
        size = QSize(360, 300)

        for manual in (False, True):
            with self.subTest(manual_movement=manual):
                battle.set_manual_control_enabled("movement_rules", manual)
                baseline = battle.render_player_view_pixmap(size).toImage()
                frames, dm_paths = [], []
                for blocker_cell in ((4, 2), (6, 4)):
                    blocker["grid_x"], blocker["grid_y"] = blocker_cell
                    battle._rebuild_token_rect_from_grid(blocker)
                    battle._handle_initiate_move(0)
                    self.assertTrue(battle.is_selecting_move_target)
                    battle.hovered_grid_square = target
                    battle.current_highlighted_path = battle._find_path(
                        origin, target, battle.highlighted_movement_squares,
                    )
                    dm_paths.append(list(battle.current_highlighted_path))
                    frames.append(battle.render_player_view_pixmap(size).toImage())
                    battle.hovered_grid_square = None
                    self.assertEqual(battle.render_player_view_pixmap(size).toImage(), frames[-1])
                    battle._cancel_move_selection()
                self.assertTrue(all(dm_paths))
                self.assertNotEqual(*dm_paths)
                self.assertNotEqual(frames[0], baseline)
                self.assertEqual(*frames)

    def test_cross_stage_sidebar_click_profile_and_transfer_during_animation(self):
        battle = self.battle
        self.assertTrue(battle.move_token_to_tier("guard", "hall"))
        battle.switch_to_tier("courtyard")
        rows = self.workspace.token_list
        guard_row = next(rows.item(i) for i in range(rows.count()) if rows.item(i).data(Qt.ItemDataRole.UserRole) == "guard")
        guard, _ = battle._find_token_by_id_any_tier("guard")
        guard_start = battle._get_token_anchor_grid(guard)
        battle._start_move_animation(0, [(2, 2), (2, 3), (3, 3)])
        clicked = QSignalSpy(self.panel.battleTokenSelectionChanged)
        QTest.mouseClick(rows.viewport(), Qt.MouseButton.LeftButton, pos=rows.visualItemRect(guard_row).center())
        self.assertEqual(list(clicked), [["guard"]])
        self.assertEqual(battle.get_current_tier_id(), "courtyard")
        with patch.object(battle, "_handle_edit_profile") as edit:
            self.assertFalse(battle.edit_token_profile_by_id("guard"))
            edit.assert_not_called()
        self.assertFalse(battle.move_token_to_tier("scout", "hall"))
        battle._animate_move_step()
        self.assertEqual(battle._get_token_anchor_grid(battle.tokens_on_map[0]), (2, 3))
        battle._animate_move_step()
        battle._animate_move_step()
        self.assertFalse(battle.is_animating_move)
        self.assertEqual(battle.get_current_tier_id(), "courtyard")
        guard, stage = battle._find_token_by_id_any_tier("guard")
        self.assertEqual(stage, "hall")
        self.assertEqual(battle._get_token_anchor_grid(guard), guard_start)

    def test_animation_follows_id_when_token_indexes_change_and_aborts_on_stage_mismatch(self):
        battle = self.battle
        scout, guard = battle.tokens_on_map
        battle._start_move_animation(0, [(2, 2), (2, 3), (3, 3)])
        battle.tokens_on_map.reverse()
        battle._animate_move_step()
        self.assertEqual(battle._get_token_anchor_grid(scout), (2, 3))
        self.assertEqual(battle._get_token_anchor_grid(guard), (3, 2))
        with patch.object(battle, "_active_tier_id", "hall"):
            battle._animate_move_step()
        self.assertFalse(battle.is_animating_move)
        self.assertEqual(battle._get_token_anchor_grid(scout), (2, 3))
        self.assertEqual(battle._get_token_anchor_grid(guard), (3, 2))

    def test_last_compact_timeline_clip_drag_keeps_linear_scale(self):
        timeline = self.window.timeline_editor
        timeline.add_clip_from_data({"id": "last", "track": "Audio", "path": self.map_path,
                                     "start_time": 44.0, "duration": 10.0})
        strip = self.workspace.mini_timeline
        self.app.processEvents()
        strip.repaint()
        rect = next(rect for rect, clip_id in strip._clip_rects if clip_id == "last")
        origin = QPointF(rect.left() + 3, rect.center().y())
        extent = strip._timeline_end()
        seconds_per_pixel = extent / (strip.width() - 63)
        left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton

        def send(event_type, delta_x, button, buttons):
            point = origin + QPointF(delta_x, 0)
            event = QMouseEvent(event_type, point, QPointF(strip.mapToGlobal(point.toPoint())),
                                button, buttons, Qt.KeyboardModifier.NoModifier)
            QApplication.sendEvent(strip, event)

        send(QEvent.Type.MouseButtonPress, 0, left, left)
        for delta_x in (12, 24, 36, 36, 19):
            send(QEvent.Type.MouseMove, delta_x, none, left)
            start = timeline.get_dm_runtime_state()["clip_overrides"]["last"]["start_time"]
            self.assertAlmostEqual(start, 44.0 + delta_x * seconds_per_pixel)
            self.assertEqual(strip._timeline_end(), extent)
        send(QEvent.Type.MouseButtonRelease, 19, left, none)
        self.assertGreater(strip._timeline_end(), extent)
        strip.repaint()
        rect = next(rect for rect, clip_id in strip._clip_rects if clip_id == "last")
        origin = QPointF(rect.left() + 3, rect.center().y())
        send(QEvent.Type.MouseButtonPress, 0, left, left)
        QApplication.sendEvent(strip, QEvent(QEvent.Type.UngrabMouse))
        send(QEvent.Type.MouseMove, 20, none, left)
        self.assertEqual(timeline.get_dm_runtime_state()["clip_overrides"]["last"]["start_time"], start)
        self.assertIsNone(strip._drag_timeline_end)

    def test_player_view_shrinks_after_render_with_either_aspect_setting(self):
        audience = self.project()
        for preserve_aspect in (True, False):
            with self.subTest(preserve_aspect=preserve_aspect):
                self.window.player_battle_preserve_aspect_action.setChecked(preserve_aspect)
                for expected in (QSize(360, 300), QSize(180, 135)):
                    audience.resize(expected)
                    self.app.processEvents()
                    self.window._sync_player_battle_snapshot()
                    self.assertEqual(audience.size(), expected)
                    self.assertEqual(audience.get_render_size(), expected)
                    self.assertEqual(audience.display_label.pixmap().size(), expected)
                    self.assertTrue(audience.property("_audience_view"))
                    self.assert_projection_matches(audience)

    def test_pending_timeline_resume_is_cancelled_and_gated_by_next_encounter(self):
        window = self.window
        second = dict(self.encounter, id="enc-2")
        window.was_timeline_playing_before_battle = True
        window.end_encounter()
        self.assertTrue(window.timeline_resume_timer.isActive())
        with patch.object(window.timeline_editor, "start_playback") as play:
            window.start_encounter(second)
            self.assertFalse(window.timeline_resume_timer.isActive())
            window.timeline_resume_timer.timeout.emit()
            QTest.qWait(225)
            play.assert_not_called()
            self.assertFalse(window.timeline_editor.is_playing)
            self.assertEqual(window.stacked_widget.currentIndex(), BATTLE_MAP_VIEW_INDEX)
            window.was_timeline_playing_before_battle = True
            window.end_encounter()
            QTest.qWait(250)
            play.assert_called_once_with()

    def test_stage_lock_resets_for_new_encounter_but_same_encounter_missing_stage_is_black(self):
        audience = self.project()
        self.workspace.linkage_checkboxes["Follow Stage"].click()
        self.assertEqual(self.window.player_battle_locked_stage_id, "courtyard")
        self.window.end_encounter()
        next_encounter = {
            "id": "enc-2", "name": "Garden",
            "map_tiers": [dict(self.encounter["map_tiers"][1], id="garden", name="Garden")],
        }
        self.window.start_encounter(next_encounter)
        self.assertEqual(self.window.player_battle_locked_stage_id, "garden")
        self.assert_projection_matches(audience)

        self.window.player_battle_locked_stage_id = "missing"
        self.window.end_encounter()
        self.window.start_encounter(next_encounter)
        self.assertEqual(self.window.player_battle_locked_stage_id, "missing")
        self.assert_projection_matches(audience, active=False)

        # Loading a second campaign that reuses the same battle clip ID resets the prior campaign's lock.
        import json
        self.window.end_encounter()
        self.window.start_encounter(self.encounter)
        self.assertEqual(self.window.player_battle_locked_stage_id, "courtyard")
        self.window.end_encounter()
        reused_clip_encounter = {
            "id": "enc-1",
            "name": "Second Campaign Garden",
            "map_tiers": [dict(self.encounter["map_tiers"][1], id="garden", name="Garden")],
        }
        second_project_path = Path(self.folder.name) / "second_campaign.dcp"
        second_project_path.write_text(
            json.dumps(
                {
                    "version": "1.2",
                    "assets": {},
                    "token_profiles": {},
                    "timeline": [
                        {
                            "id": "enc-1",
                            "type": "Battle",
                            "name": "Second Campaign Garden",
                            "start_time": 0.0,
                            "duration": 5.0,
                            "enabled": True,
                            "encounter_data": reused_clip_encounter,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        self.window.mark_project_as_modified(False)
        # Failed loads (missing or corrupt) during a live encounter must preserve encounter ID & cached runtime.
        self.window.start_encounter(self.encounter)
        self.window.encounter_runtime_by_clip_id["enc-1"] = {"setup_revision": 0, "sentinel": True}
        self.assert_projection_matches(audience)
        corrupt_path = Path(self.folder.name) / "corrupt.dcp"
        corrupt_path.write_text("{not valid json", encoding="utf-8")
        bad_timeline_path = Path(self.folder.name) / "bad_timeline.dcp"
        bad_timeline_path.write_text(json.dumps({"version": "1.2", "timeline": [None]}), encoding="utf-8")
        bad_track_path = Path(self.folder.name) / "bad_track.dcp"
        bad_track_path.write_text(json.dumps({"version": "1.2", "timeline": [{"track": []}]}), encoding="utf-8")
        null_start_path = Path(self.folder.name) / "null_start.dcp"
        null_start_path.write_text(
            json.dumps({"version": "1.2", "timeline": [{"track": "Battle", "start_time": None}]}),
            encoding="utf-8",
        )
        null_field_paths = []
        for field_name in ("track", "id", "name", "path_or_name"):
            clip_payload = {"track": "Battle", "start_time": 0.0}
            clip_payload[field_name] = None
            bad_field_path = Path(self.folder.name) / f"null_{field_name}.dcp"
            bad_field_path.write_text(
                json.dumps({"version": "1.2", "timeline": [clip_payload]}),
                encoding="utf-8",
            )
            null_field_paths.append(bad_field_path)
        null_image_path = Path(self.folder.name) / "null_image_path.dcp"
        null_image_path.write_text(
            json.dumps({"version": "1.2", "timeline": [{"track": "Image", "start_time": 0.0, "path": None}]}),
            encoding="utf-8",
        )
        null_field_paths.append(null_image_path)
        missing_path = Path(self.folder.name) / "does_not_exist.dcp"
        for bad_path in (
            missing_path,
            corrupt_path,
            bad_timeline_path,
            bad_track_path,
            null_start_path,
            *null_field_paths,
        ):
            with (
                patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(str(bad_path), "")),
                patch("ui.main_window.QMessageBox.critical") as critical_mock,
            ):
                self.window.load_project()
            critical_mock.assert_called_once()
            self.assertEqual(self.window.active_encounter_clip_id, "enc-1")
            self.assertIn("enc-1", self.window.encounter_runtime_by_clip_id)
            self.assertEqual(self.window.stacked_widget.currentIndex(), BATTLE_MAP_VIEW_INDEX)
            self.assert_projection_matches(audience)

        # Relocated token profiles must still be repaired before profile migration on load.
        relocated_token = _solid(Path(self.folder.name) / "relocated_hero (token).png", "#aa4444", QSize(48, 48))
        stale_token_path = "/nonexistent/old_folder/relocated_hero (token).png"
        second_project_path.write_text(
            json.dumps(
                {
                    "version": "1.2",
                    "assets": {"images": [], "audio": [], "tokens": [relocated_token]},
                    "token_profiles": {
                        stale_token_path: {
                            "name": "Relocated Hero",
                            "max_hp": 47,
                            "current_hp": 47,
                            "ac": 16,
                            "speed": 30,
                        }
                    },
                    "timeline": [
                        {
                            "id": "enc-1",
                            "track": "Battle",
                            "name": "Second Campaign Garden",
                            "start_time": 0.0,
                            "duration": 0.0,
                            "enabled": True,
                            "map_tiers": reused_clip_encounter["map_tiers"],
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        # Invoking Load Project directly while a live encounter is displayed must clear the player display.
        with patch(
            "ui.main_window.QFileDialog.getOpenFileName",
            return_value=(str(second_project_path), ""),
        ):
            self.window.load_project()
        self.assertIn(relocated_token, self.window.token_profiles)
        self.assertEqual(self.window.token_profiles[relocated_token]["max_hp"], 47)
        self.assertEqual(self.window.stacked_widget.currentIndex(), PRESENTATION_VIEW_INDEX)
        self.assertTrue(audience.display_label.pixmap().isNull())
        self.assertFalse(self.window.player_battle_sync_timer.isActive())
        self.assertFalse(self.window.player_battle_follow_dm_stage)
        self.window.start_encounter(reused_clip_encounter)
        self.assertEqual(self.window.player_battle_locked_stage_id, "garden")
        self.assert_projection_matches(audience)

        # App-saved packaged ZIP .dcp files write path=None on Battle clips and must reload cleanly.
        packaged_path = Path(self.folder.name) / "packaged_campaign.dcp"
        self.assertTrue(self.window._perform_save(str(packaged_path)))
        with (
            patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(str(packaged_path), "")),
            patch("ui.main_window.QMessageBox.critical") as critical_mock,
        ):
            self.window.load_project()
        critical_mock.assert_not_called()
        self.assertEqual(self.window.stacked_widget.currentIndex(), PRESENTATION_VIEW_INDEX)
        self.assertTrue(audience.display_label.pixmap().isNull())
        self.assertEqual(len(self.window.timeline_editor.timeline_clips), 1)
        self.window.start_encounter(reused_clip_encounter)
        self.assertEqual(self.window.player_battle_locked_stage_id, "garden")
        self.assert_projection_matches(audience)

        # Invoking New Project directly while a live encounter is displayed must also clear the player display.
        self.window.mark_project_as_modified(False)
        self.window.new_project()
        self.assertEqual(self.window.stacked_widget.currentIndex(), PRESENTATION_VIEW_INDEX)
        self.assertTrue(audience.display_label.pixmap().isNull())
        self.assertFalse(self.window.player_battle_sync_timer.isActive())

    def test_turn_and_movement_update_both_token_lists_and_preserve_multiple_selection(self):
        battle = self.battle
        role = Qt.ItemDataRole.UserRole
        lists = (self.workspace.token_list, self.panel.battle_token_list)
        self.workspace.start_combat_button.click()
        self.workspace.token_list.tokenSelectionCommitted.emit("scout", ["scout"])
        self.workspace.next_turn_button.click()
        for widget in lists:
            self.assertEqual([item.data(role) for item in widget.selectedItems()], ["guard"])
            self.assertIn("D3", widget.currentItem().toolTip())
        battle.set_manual_control_enabled("combat_automations", True)
        battle._start_move_animation(1, [(3, 2), (4, 2), (5, 2)])
        for location in ("E3", "F3", "F3"):
            battle._animate_move_step()
            for widget in lists:
                self.assertEqual(widget.currentItem().data(role), "guard")
                self.assertTrue(widget.currentItem().toolTip().endswith(location))
        self.assertFalse(battle.is_animating_move)

        self.workspace.token_list.tokenSelectionCommitted.emit("guard", ["scout", "guard"])
        self.workspace.next_turn_button.click()
        self.assertEqual(battle.get_combat_status()[2], "Scout")
        for widget in lists:
            self.assertEqual({item.data(role) for item in widget.selectedItems()}, {"scout", "guard"})

        # Initiating Move Token on Guard while Scout is selected updates both token lists to Guard and D4.
        battle.set_full_manual_mode(True)
        self.workspace.token_list.tokenSelectionCommitted.emit("scout", ["scout"])
        guard_index = battle._get_map_index_for_token_id("guard")
        self.assertIsNotNone(guard_index)
        battle._handle_initiate_move(guard_index)
        for widget in lists:
            self.assertEqual([item.data(role) for item in widget.selectedItems()], ["guard"])
        battle._start_move_animation(guard_index, [(5, 2), (3, 3)])
        while battle.is_animating_move:
            battle._animate_move_step()
        for widget in lists:
            self.assertEqual([item.data(role) for item in widget.selectedItems()], ["guard"])
            self.assertTrue(widget.currentItem().toolTip().endswith("D4"))

    def test_combat_and_hud_survive_hiding_and_restoring_window(self):
        self.workspace.start_combat_button.click()
        self.workspace.next_turn_button.click()
        expected = self.battle.get_combat_status()
        self.window.hide()
        self.app.processEvents()
        self.window.show()
        self.app.processEvents()
        self.assertEqual(self.battle.get_combat_status(), expected)
        self.assertEqual(self.workspace.combat_status.toolTip(), "Round 1 • Active: Guard")
        self.workspace.next_turn_button.click()
        self.assertEqual(self.battle.get_combat_status(), (True, 2, "Scout"))
        self.window.end_encounter()
        self.assertFalse(self.battle.get_combat_status()[0])
        self.assertEqual(self.workspace.combat_status.toolTip(), "Combat Idle")

    def test_log_expanded_size_survives_smaller_viewport_while_collapsed(self):
        battle = BattleMapWidget()
        self.addCleanup(battle.deleteLater)
        battle.resize(900, 650)
        battle.show()
        self.app.processEvents()
        battle.logMessageGenerated.emit("A new round starts.")
        start = battle._log_panel.size()
        battle._handle_log_resize_drag(start, QPoint(743 - start.width(), start.height() - 517))
        self.assertEqual(battle._log_panel.size(), QSize(743, 517))
        battle.set_log_collapsed(True)
        battle.resize(700, 415)
        self.app.processEvents()
        self.assertLess(battle._log_panel.width(), 743)
        battle.resize(900, 650)
        self.app.processEvents()
        battle.set_log_collapsed(False)
        self.assertEqual(battle._log_panel.size(), QSize(743, 517))

    def test_blank_map_margin_rejects_paint_and_allows_pan_with_or_without_coords(self):
        battle = self.battle
        left = Qt.MouseButton.LeftButton
        for coords in (False, True):
            for tool in ("fog", "terrain"):
                with self.subTest(coords=coords, tool=tool):
                    battle.show_grid_coords = coords
                    battle.fit_view_to_map()
                    battle.set_fog_tool_settings(tool == "fog", FOG_MODE_ALL)
                    battle.set_difficult_terrain_tool_enabled(tool == "terrain")
                    viewport = battle._map_viewport()
                    margin = max(
                        (QPointF(viewport.left() + 14, viewport.center().y()),
                         QPointF(viewport.right() - 14, viewport.center().y()),
                         QPointF(viewport.center().x(), viewport.top() + 14),
                         QPointF(viewport.center().x(), viewport.bottom() - 14)),
                        key=lambda point: (battle._widget_to_map_pos(point) - QPointF(180, 150)).manhattanLength(),
                    )
                    self.assertTrue(viewport.contains(margin))
                    self.assertIsNone(battle._widget_to_grid_pos(margin))
                    QTest.mouseClick(battle, left, pos=margin.toPoint())
                    self.assertFalse(battle.fog_squares)
                    self.assertFalse(battle.difficult_terrain_squares)
                    start = QPointF(battle.view_offset)
                    QTest.mousePress(battle, left, pos=margin.toPoint())
                    target = margin + QPointF(6, 6)
                    drag = QMouseEvent(QEvent.Type.MouseMove, target, QPointF(battle.mapToGlobal(target.toPoint())),
                                       Qt.MouseButton.NoButton, left, Qt.KeyboardModifier.NoModifier)
                    QApplication.sendEvent(battle, drag)
                    QTest.mouseRelease(battle, left, pos=target.toPoint())
                    self.assertNotEqual(battle.view_offset, start)
                    self.assertFalse(battle.fog_squares)
                    self.assertFalse(battle.difficult_terrain_squares)

    def test_condition_actions_are_destroyed_with_token_menu(self):
        battle = self.battle
        point = battle._map_to_widget_pos(battle.tokens_on_map[0]["rect_on_map"].center()).toPoint()
        initial_count = len(battle.findChildren(QAction))
        with patch.object(StyledMenu, "exec", return_value=None):
            for _ in range(3):
                battle.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, point, battle.mapToGlobal(point)))
                QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                self.assertEqual(len(battle.findChildren(QAction)), initial_count)

    def test_narrow_sidebar_insets_initiative_heading(self):
        labels = self.workspace.findChildren(QLabel)
        init = next(label for label in labels if label.text() == "Init")
        viewport = self.workspace.token_list.viewport()
        header_right = init.mapToGlobal(init.rect().topRight()).x()
        value_right = viewport.mapToGlobal(viewport.rect().topRight()).x() - 6
        self.assertLessEqual(abs(header_right - value_right), 3)
        self.assertEqual(self.workspace.splitter.widget(1).verticalScrollBar().maximum(), 0)

    def test_ledger_expansion_and_log_history(self):
        ui = self.workspace
        ui.ledger.setSizes([420, 580])
        before = ui.ledger.sizes()
        ui._expand_buttons[0].click()
        self.assertGreater(ui.ledger.sizes()[0], before[0])
        ui._expand_buttons[1].click()
        self.assertLess(ui.ledger.sizes()[0], before[0])
        ui._expand_buttons[1].click()
        self.assertEqual(ui.ledger.sizes(), before)
        log = self.battle._log_text_edit
        self.assertTrue(ui.ledger.isAncestorOf(log))
        for n in range(40):
            self.battle.logMessageGenerated.emit(f"Battle event {n}")
        self.assertTrue(self.battle._log_panel.isHidden())
        self.assertIn("Battle event 39", log.toPlainText())
        scroll = log.verticalScrollBar()
        scroll.setValue(0)
        self.battle.logMessageGenerated.emit("Another event")
        self.assertEqual(scroll.value(), 0)
        self.assertTrue(ui.latest.isVisible())
        ui._expand_buttons[0].click()
        self.app.processEvents()
        self.assertEqual(scroll.value(), 0)
        ui.latest.click()
        ui._expand_buttons[0].click()
        self.app.processEvents()
        self.assertEqual(scroll.value(), scroll.maximum())

    def test_explicit_selection_opens_map_actions_without_changing_turn(self):
        ui = self.workspace
        ui.start_combat_button.click()
        self.assertFalse(ui.token_actions.isVisible())
        ui.token_list.tokenSelectionCommitted.emit("guard", ["guard"])
        self.assertEqual(ui.token_list.property("turnId"), "scout")
        self.assertTrue(ui.token_actions.isVisible())
        self.assertTrue(self.battle.rect().contains(ui.token_actions.geometry()))
        QTest.keyClick(ui.token_list, Qt.Key.Key_Escape)
        self.assertFalse(ui.token_actions.isVisible())
        self.assertEqual(self.window.stacked_widget.currentIndex(), BATTLE_MAP_VIEW_INDEX)

    def test_sidebar_materials_and_audience_isolation(self):
        workspace = self.workspace
        manual = workspace.full_manual_switch.parentWidget()
        self.assertIsInstance(manual, WalnutFrame)
        self.assertIsInstance(workspace.full_manual_switch, ManualLever)
        self.assertEqual(len(workspace.manual_checkboxes), 5)
        for checkbox in workspace.manual_checkboxes.values():
            self.assertTrue(manual.isAncestorOf(checkbox))
            self.assertEqual(checkbox.property("surface"), "dark")

        player = workspace.miniature.parentWidget()
        self.assertIsInstance(player, ForestBaizeTray)
        self.assertEqual(len(workspace.linkage_checkboxes), 4)
        for checkbox in workspace.linkage_checkboxes.values():
            self.assertTrue(player.isAncestorOf(checkbox))
            self.assertEqual(checkbox.property("surface"), "dark")

        audience = self.project()
        self.assertTrue(audience.property("_audience_view"))
        self.assertFalse(audience.property("_v13_themed"))

    def test_shortcuts_while_a_workspace_control_has_focus(self):
        battle, workspace = self.battle, self.workspace
        workspace.start_combat_button.click()
        workspace.grid_checkbox.setFocus()
        QTest.keyClick(workspace.grid_checkbox, Qt.Key.Key_N)
        self.assertIn("Active: Guard", workspace.combat_status.text())
        QTest.keyClick(workspace.grid_checkbox, Qt.Key.Key_BracketRight)
        self.assertEqual(battle.get_current_tier_id(), "hall")
        QTest.keyClick(workspace.grid_checkbox, Qt.Key.Key_BracketLeft)
        self.assertEqual(battle.get_current_tier_id(), "courtyard")

        battle._generated_token_placement_request = {"name": "New token"}
        battle.is_selecting_action_target = battle.is_selecting_aoe_origin = battle.is_selecting_move_target = True
        placement = QSignalSpy(battle.generatedTokenPlacementCancelled)
        for flag in ("_generated_token_placement_request", "is_selecting_action_target",
                     "is_selecting_aoe_origin", "is_selecting_move_target"):
            QTest.keyClick(workspace.grid_checkbox, Qt.Key.Key_Escape)
            self.assertFalse(getattr(battle, flag))
            self.assertEqual(self.window.stacked_widget.currentIndex(), BATTLE_MAP_VIEW_INDEX)
        self.assertEqual(len(placement), 1)
        battle.is_animating_move = True
        QTest.keyClick(workspace.grid_checkbox, Qt.Key.Key_Escape)
        self.assertEqual(self.window.stacked_widget.currentIndex(), BATTLE_MAP_VIEW_INDEX)
        battle.is_animating_move = False
        QTest.keyClick(workspace.grid_checkbox, Qt.Key.Key_Escape)
        self.assertEqual(self.window.stacked_widget.currentIndex(), PRESENTATION_VIEW_INDEX)

    def test_hybrid_turn_and_selection_indicators_independent_and_isolated(self):
        battle = self.battle
        self.assertTrue(battle._docked)

        def widget_token_rect(widget, token_index):
            rect = widget.tokens_on_map[token_index]["rect_on_map"]
            tl = widget._map_to_widget_pos(rect.topLeft())
            br = widget._map_to_widget_pos(rect.bottomRight())
            return tl, br

        def has_color(image, x0, y0, x1, y1, predicate):
            w, h = image.width(), image.height()
            # Map coordinates are logical pixels, QImage.pixelColor uses physical pixels.
            scale = image.devicePixelRatio()
            for y in range(max(0, int(y0 * scale)), min(h, int((y1 + 1) * scale))):
                for x in range(max(0, int(x0 * scale)), min(w, int((x1 + 1) * scale))):
                    c = image.pixelColor(x, y)
                    if predicate(c.red(), c.green(), c.blue()):
                        return True
            return False

        is_gold = lambda r, g, b: r >= 205 and g >= 155 and b <= 155 and (r - b) >= 65
        is_cyan = lambda r, g, b: g >= 215 and b >= 205 and r <= 190 and (b - r) >= 40

        def has_gold_pointer_above(image, widget, idx):
            tl, br = widget_token_rect(widget, idx)
            return has_color(image, tl.x(), tl.y() - 36, br.x(), tl.y() - 2, is_gold)

        def has_cyan_corner(image, widget, idx, *, right=False):
            tl, br = widget_token_rect(widget, idx)
            if right:
                return has_color(image, br.x() - 6, tl.y() - 3, br.x() + 3, tl.y() + 6, is_cyan)
            return has_color(image, tl.x() - 3, tl.y() - 3, tl.x() + 6, tl.y() + 6, is_cyan)

        # Start combat: Scout is both active turn and initially selected.
        self.workspace.start_combat_button.click()
        self.app.processEvents()
        img_both = battle.grab().toImage()
        self.assertTrue(has_gold_pointer_above(img_both, battle, 0))
        self.assertTrue(has_cyan_corner(img_both, battle, 0))
        self.assertFalse(has_gold_pointer_above(img_both, battle, 1))
        self.assertFalse(has_cyan_corner(img_both, battle, 1, right=True))

        # Select Guard while Scout remains active turn: gold on Scout, cyan on Guard independently.
        size = QSize(360, 300)
        with patch("ui.battle_map_widget.time.monotonic", return_value=battle._active_turn_indicator_started_at):
            audience_before = battle.render_player_view_pixmap(size).toImage()
            legacy_before = battle.grab_player_view_snapshot().toImage()
            self.assertTrue(battle.select_token_by_id("guard"))
            self.app.processEvents()
            img_split = battle.grab().toImage()
            self.assertTrue(has_gold_pointer_above(img_split, battle, 0))
            self.assertFalse(has_cyan_corner(img_split, battle, 0))
            self.assertFalse(has_gold_pointer_above(img_split, battle, 1))
            self.assertTrue(has_cyan_corner(img_split, battle, 1, right=True))

            # Audience view must be completely unaffected by selection changes.
            self.assertEqual(audience_before, battle.render_player_view_pixmap(size).toImage())
            self.assertEqual(legacy_before, battle.grab_player_view_snapshot().toImage())
            self.assertFalse(has_color(audience_before, 0, 0, size.width() - 1, size.height() - 1, is_cyan))

        # End combat while Guard stays selected: gold turn clears, cyan selection remains.
        self.workspace.end_combat_button.click()
        battle.select_token_by_id("guard")
        self.app.processEvents()
        img_idle = battle.grab().toImage()
        self.assertFalse(has_gold_pointer_above(img_idle, battle, 0))
        self.assertTrue(has_cyan_corner(img_idle, battle, 1, right=True))

        # Standalone BattleMapWidget (not docked) remains isolated: no cyan brackets or gold hybrid pointer.
        standalone = BattleMapWidget()
        self.addCleanup(standalone.deleteLater)
        standalone.resize(600, 480)
        standalone.load_encounter(self.encounter)
        standalone.show()
        self.app.processEvents()
        standalone.fit_view_to_map()
        standalone._request_start_combat()
        standalone.select_token_by_id("guard")
        self.app.processEvents()
        standalone_img = standalone.grab().toImage()
        self.assertFalse(has_cyan_corner(standalone_img, standalone, 1, right=True))
        self.assertFalse(has_gold_pointer_above(standalone_img, standalone, 0))

    def test_hybrid_battle_log_parchment_events_text_scroll_and_standalone_isolation(self):
        battle = self.battle
        log = battle._log_text_edit
        events = [
            "ROUND 2 BEGINS! TURN: Scout.",
            "Scout hit Guard for 9 damage.",
            "Guard healed Scout +8 HP.",
            "Condition Added: Guard is now Poisoned.",
            "Scout <tests> & wins.",
            "AOE Attack:\nGuard -6 HP\nScout Saved",
        ]
        for msg in events:
            battle.logMessageGenerated.emit(msg)
        self.app.processEvents()

        plain = log.toPlainText()
        html_doc = log.toHtml()
        for expected in (
            "ROUND 2 BEGINS! TURN: Scout.",
            "Scout hit Guard for 9 damage.",
            "Guard healed Scout +8 HP.",
            "Condition Added: Guard is now Poisoned.",
            "Scout <tests> & wins.",
            "AOE Attack:",
            "Guard -6 HP",
            "Scout Saved",
        ):
            self.assertIn(expected, plain)

        # Docked log uses hybrid parchment semantic styling.
        for token_color in ("#7a2816", "#922119", "#155736", "#74391e", "#754b2c", "#986331"):
            self.assertIn(token_color, html_doc.lower())

        # History & runtime state round-trip preserve plain-text log messages and scroll behavior.
        exported = battle.export_runtime_state()
        self.assertTrue(any("Scout <tests> & wins." in line for line in exported["log_messages"]))
        for n in range(25):
            battle.logMessageGenerated.emit(f"Extra combat event {n}")
        self.app.processEvents()
        scroll = log.verticalScrollBar()
        self.assertGreater(scroll.maximum(), 0)
        scroll.setValue(0)
        battle.logMessageGenerated.emit("Pinned scroll check event")
        self.assertEqual(scroll.value(), 0)
        self.assertTrue(self.workspace.latest.isVisible())
        self.assertIn("Pinned scroll check event", log.toPlainText())

        # Standalone BattleMapWidget stays plain text without hybrid HTML table formatting.
        standalone = BattleMapWidget()
        self.addCleanup(standalone.deleteLater)
        standalone.resize(700, 500)
        standalone.show()
        self.app.processEvents()
        for msg in events:
            standalone.logMessageGenerated.emit(msg)
        self.app.processEvents()
        self.assertFalse(standalone._log_panel.isHidden())
        standalone_plain = standalone._log_text_edit.toPlainText()
        standalone_html = standalone._log_text_edit.toHtml().lower()
        self.assertIn("Scout hit Guard for 9 damage.", standalone_plain)
        self.assertIn("Scout <tests> & wins.", standalone_plain)
        self.assertNotIn("#7a2816", standalone_html)
        self.assertNotIn("#922119", standalone_html)

    def test_v13_polish_button_variants_and_brass_volume_slider(self):
        from PyQt6.QtWidgets import QSlider
        from ui.theme.tokens import BRASS_BRIGHT, BRASS_DARK, BRASS_MID

        self.assertEqual(self.workspace.start_combat_button.variant, "primary")
        self.assertEqual(self.workspace.next_turn_button.variant, "accent")
        self.assertEqual(self.workspace.apply_button.variant, "primary")
        self.assertEqual(self.panel.apply_to_campaign_button.variant, "primary")

        slider = self.workspace.volume_slider
        self.assertIsInstance(slider, QSlider)
        self.assertEqual(slider.orientation(), Qt.Orientation.Horizontal)
        self.assertEqual(slider.objectName(), "battleVolumeSlider")
        style = slider.styleSheet()
        for token in (
            "::groove:horizontal",
            "::sub-page:horizontal",
            "::handle:horizontal",
            BRASS_BRIGHT,
            BRASS_MID,
            BRASS_DARK,
        ):
            self.assertIn(token, style)


if __name__ == "__main__":
    unittest.main()
