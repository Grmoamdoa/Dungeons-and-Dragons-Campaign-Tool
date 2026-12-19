from __future__ import annotations

import json
import os
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QSettings, QTimer, Qt
from PyQt6.QtGui import QColor, QDragEnterEvent, QDropEvent, QImage
from PyQt6.QtTest import QSignalSpy, QTest
from PyQt6.QtWidgets import QApplication, QComboBox, QFileDialog, QLabel, QMessageBox

from ui.asset_bin import FILTER_STR_ALL_SUPPORTED
from ui.battle_map_widget import FOG_MODE_ALL
from ui.encounter_setup_dialog import EncounterSetupDialog
from ui.main_window import (
    BATTLE_MAP_VIEW_INDEX,
    MOVEMENT_COUNT_SETTINGS_KEY,
    PRESENTATION_VIEW_INDEX,
    EndSessionOverridesDialog,
    MainWindow,
    MoveTokenToStageDialog,
)


YES = QMessageBox.StandardButton.Yes
NO = QMessageBox.StandardButton.No
SKIP = {"id": "break", "start": 13.0, "end": 18.0, "enabled": True}


class Phase2SessionOverridesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="dnd-m8-test-")
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.settings = QSettings(str(self.directory / "isolated.ini"), QSettings.Format.IniFormat)
        self.patch("ui.main_window.QSettings", return_value=self.settings)
        self.patch("ui.window_geometry._settings", return_value=self.settings)
        self.patch("ui.main_window.MainWindow._maybe_start_background_update_check")
        self.patch("ui.main_window.MainWindow._show_audio_unavailable_warning_once")
        self.patch("ui.main_window.cleanup_stale_update_dirs")
        self.window = MainWindow()
        self.addCleanup(self.dispose_window)
        self.window.resize(1200, 850)
        self.window.show()
        self.timeline = self.window.timeline_editor
        self.panel = self.window._ensure_dm_control_panel()
        self.image = self.make_image("Dojo.png", "#445535")
        self.forest = self.make_image("Forest Camp.png", "#334854")
        self.token = self.make_image("Scout (token).png", "#b97646", 32, 32)
        self.audio = str(self.directory / "Ambience.wav")
        with wave.open(self.audio, "wb") as track:
            track.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
            track.writeframes(b"\0" * 16000)
        self.path = str(self.directory / "Disposable.dcp")
        QTest.qWait(20)

    def patch(self, *args, **kwargs):
        patcher = patch(*args, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def dispose_window(self):
        self.window.timeline_resume_timer.stop()
        self.timeline.stop_playback()
        self.timeline.reset_dm_runtime_state()
        self.window.mark_project_as_modified(False)
        self.window.close()
        if self.window.player_view_window is not None:
            self.window.player_view_window.deleteLater()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def make_image(self, name, color, width=600, height=400):
        path = self.directory / name
        image = QImage(width, height, QImage.Format.Format_RGB32)
        image.fill(QColor(color))
        self.assertTrue(image.save(str(path)))
        return str(path)

    def modal(self, trigger, dialog_type, action):
        errors = []
        visited = []

        def interact():
            popup = self.app.activeModalWidget()
            try:
                self.assertIsInstance(popup, dialog_type)
                visited.append(popup)
                action(popup)
            except BaseException as error:
                errors.append(error)
            finally:
                if popup is not None and popup.isVisible():
                    popup.reject()

        QTimer.singleShot(40, interact)
        result = trigger()
        if errors:
            raise errors[0]
        self.assertEqual(len(visited), 1)
        return result

    def add_clips(self):
        image = self.timeline.add_clip_from_data(
            {"id": "image", "track": "Image", "path": self.image, "start_time": 2.0, "duration": 20.0}
        )
        audio = self.timeline.add_clip_from_data(
            {"id": "audio", "track": "Audio", "path": self.audio, "start_time": 1.0, "duration": 15.0}
        )
        battle = self.timeline.add_clip_from_data({
            "id": "battle", "track": "Battle", "name": "Courtyard Ambush", "start_time": 9.0,
            "battle_music_path": self.audio,
        })
        self.window._sync_dm_panel_from_timeline()
        return image, audio, battle

    def runtime(self, overrides=None, skips=()):
        self.timeline.set_dm_runtime_state({
            "clip_overrides": overrides or {}, "skip_ranges": list(skips),
        })
        return self.timeline.get_dm_runtime_state()

    def assert_empty_runtime(self):
        self.assertEqual(self.timeline.get_dm_runtime_state(), {
            "clip_overrides": {}, "skip_ranges": [], "meta": {},
        })
        self.assertEqual(self.panel.skip_range_list.count(), 0)

    def choose_exit(self, button):
        return self.modal(self.window._exit_presentation_session, EndSessionOverridesDialog,
                          lambda dialog: getattr(dialog, button).click())

    def load_campaign(self):
        with patch.object(QFileDialog, "getOpenFileName", return_value=(self.path, "")):
            self.window.load_project()
        self.assertEqual(self.window.current_project_path, self.path)
        self.assertFalse(self.window.project_modified)

    def test_explicit_token_category_survives_reopen(self):
        from ui.asset_bin import FILTER_STR_TOKEN

        self.window.asset_bin._add_single_asset_to_bin(self.image, FILTER_STR_TOKEN)
        self.assertTrue(self.window._perform_save(self.path))
        self.load_campaign()
        tokens = self.window.asset_bin.get_token_asset_paths()
        self.assertEqual(len(tokens), 1)
        self.assertTrue(Path(tokens[0]).is_file())
        self.assertFalse(self.window.asset_bin.assets["images"])

    def test_bad_profile_preserves_open_campaign(self):
        self.add_clips()
        self.window.asset_bin._add_single_asset_to_bin(self.token)
        self.assertTrue(self.window._perform_save(self.path))
        self.load_campaign()
        self.window.mark_project_as_modified(True)
        media = self.window._loaded_project_temp_dir
        tokens = self.window.asset_bin.get_token_asset_paths()
        self.assertTrue(tokens)
        clips = list(self.timeline.timeline_clips)
        broken = self.directory / "broken.dcp"
        for key, value in (("initiative_bonus", "bad"), ("dex_bonus", None),
                           ("death_saves_fail", "bad")):
            profile = {"current_hp": 0, key: value}
            broken.write_text(json.dumps({"token_profiles": {"test.png": profile}}))
            with patch.object(self.window, "_confirm_discard_changes", return_value=True), \
                    patch.object(QFileDialog, "getOpenFileName", return_value=(str(broken), "")), \
                    patch.object(QMessageBox, "critical") as error:
                self.window.load_project()
                error.assert_called_once()
                self.assertIn("Invalid numeric", error.call_args.args[2])
            self.assertEqual(self.window.current_project_path, self.path)
            self.assertTrue(self.window.project_modified)
            self.assertEqual(self.window._loaded_project_temp_dir, media)
            self.assertTrue(Path(tokens[0]).is_file())
            self.assertEqual(self.window.asset_bin.get_token_asset_paths(), tokens)
            self.assertEqual(self.timeline.timeline_clips, clips)

    def test_clip_selector_scope_and_workspace_reflection(self):
        image, audio, battle = self.add_clips()
        self.timeline.handle_clip_label_selected(image["widget"])
        selector = self.panel.clip_selector
        self.assertIsInstance(selector, QComboBox)
        self.assertEqual(selector.count(), 3)
        self.assertEqual(selector.currentData(), image["id"])
        selector.setCurrentIndex(selector.findData(battle["id"]))
        self.assertEqual(selector.currentText(), "Courtyard Ambush (Battle)")
        self.assertEqual(self.panel.duration_input.text(), "N/A")
        self.assertFalse(self.panel.duration_input.isEnabled())
        self.assertTrue(self.panel.battle_music_loop_checkbox.isEnabled())
        self.panel.battle_music_loop_checkbox.click()
        self.assertEqual(self.timeline.get_dm_runtime_state()["clip_overrides"]["battle"],
                         {"battle_music_loop": False})

        selector.setCurrentIndex(selector.findData(audio["id"]))
        self.assertTrue(self.panel.duration_input.isEnabled())
        self.assertFalse(self.panel.battle_music_loop_checkbox.isEnabled())
        self.panel.duration_input.setText("0:12.25")
        self.panel.duration_input.editingFinished.emit()
        self.panel.volume_slider.setValue(65)
        workspace = self.window.live_workspace
        self.assertEqual(workspace.volume_slider.value(), 65)
        workspace.volume_slider.setValue(35)
        self.assertEqual(self.panel.volume_label.text(), "35%")
        self.assertEqual(self.timeline.get_dm_runtime_state()["clip_overrides"]["audio"],
                         {"duration": 12.25, "volume": 0.35})
        self.assertEqual(selector.currentData(), audio["id"])
        workspace.hide_clip_button.click()
        self.assertEqual(self.panel.hide_clip_button.text(), "Show Clip")
        self.assertEqual(workspace.hide_clip_button.text(), "Show Clip")

    def test_skip_controls_mode_and_persistent_footer(self):
        self.add_clips()
        self.window._skip_range_reminder_shown_once = True
        self.panel.resize(self.panel.minimumSize())
        self.panel.show()
        QTest.qWait(20)
        self.assertFalse(self.panel.battle_tools.isHidden())
        self.assertTrue(self.panel.move_clips_mode_button.isChecked())
        self.panel.draw_skip_mode_button.click()
        timeline = self.panel.mini_timeline
        self.assertEqual(timeline._interaction_mode, "draw_skip_range")
        QTest.mousePress(timeline, Qt.MouseButton.LeftButton, pos=QPoint(113, 50))
        QTest.mouseMove(timeline, QPoint(169, 50))
        QTest.mouseRelease(timeline, Qt.MouseButton.LeftButton, pos=QPoint(169, 50))
        self.assertTrue(self.panel.skip_start_input.text())
        self.assertTrue(self.panel.skip_end_input.text())
        self.panel.move_clips_mode_button.click()
        self.assertEqual(timeline._interaction_mode, "move_clips")

        self.panel.skip_start_input.setText("0:04.01")
        self.panel.skip_end_input.setText("7.25")
        self.panel.add_skip_range_button.click()
        self.panel.set_playhead_time(10)
        self.panel.add_skip_from_playhead_button.click()
        self.assertEqual([(r["start"], r["end"]) for r in self.timeline.get_dm_runtime_state()["skip_ranges"]],
                         [(4.01, 7.25), (10.0, 15.0)])
        self.assertIn("2 session skips", self.panel.pending_summary_label.text())
        self.panel.skip_range_list.setCurrentRow(0)
        self.panel.remove_skip_range_button.click()
        self.assertEqual(self.panel.skip_range_list.count(), 1)
        self.assertIn("1 session skip", self.panel.pending_summary_label.text())
        self.assertFalse(self.panel.battle_tools.isHidden())
        self.app.processEvents()
        viewport = self.panel.controls_scroll.viewport()
        content = self.panel.controls_scroll.widget()
        self.assertLessEqual(content.width(), viewport.width())
        for body_widget in (
            self.panel.clip_selector,
            self.panel.place_after_button,
            self.panel.volume_label,
            self.panel.skip_mode,
            self.panel.remove_skip_range_button,
            self.panel.movement_count_mode_combo,
        ):
            right_edge = body_widget.mapTo(content, body_widget.rect().bottomRight()).x()
            self.assertLessEqual(right_edge, viewport.width())
        scrollbar = self.panel.controls_scroll.verticalScrollBar()
        self.assertGreater(scrollbar.maximum(), 0)
        for position in (0, scrollbar.maximum()):
            scrollbar.setValue(position)
            for button in (self.panel.reset_overrides_button, self.panel.apply_to_campaign_button):
                self.assertTrue(button.isVisible())
                self.assertFalse(viewport.isAncestorOf(button))
                self.assertTrue(self.panel.rect().contains(button.mapTo(self.panel, button.rect().bottomRight())))
        self.panel.reset_overrides_button.click()
        self.assert_empty_runtime()

    def test_movement_rule_persists_outside_campaign(self):
        combo = self.panel.movement_count_mode_combo
        combo.setCurrentIndex(combo.findData("dmg_alternating"))
        self.assertEqual(self.settings.value(MOVEMENT_COUNT_SETTINGS_KEY), "dmg_alternating")
        self.assertEqual(self.window.battle_map_widget._movement_count_mode, "dmg_alternating")
        self.assertTrue(self.window._perform_save(self.path))
        self.load_campaign()
        self.assertEqual(combo.currentData(), "dmg_alternating")
        self.panel.close()
        self.assertTrue(self.settings.contains("window_geometry/dm_control_panel"))

    def stage_encounter(self):
        encounter = self.timeline.add_clip_from_data({
            "id": "staged", "track": "Battle", "name": "Ambush", "start_time": 5.0,
            "map_tiers": [
                {"id": "dojo", "name": "Stage 1", "map_path": self.image, "tokens": [
                    {"id": "scout", "name": "Scout", "path": self.token, "grid_x": 1, "grid_y": 1},
                    {"id": "guard", "name": "Guard", "path": self.token, "grid_x": 2, "grid_y": 2},
                ]},
                {"id": "forest", "name": "Stage 2", "map_path": self.forest, "tokens": []},
            ],
        })
        self.window.start_encounter(encounter)
        return self.window.battle_map_widget

    def test_stage_transfer_context_cancel_and_reserve_independence(self):
        battle = self.stage_encounter()

        def snapshot():
            return {token["id"]: token for token in battle.get_dm_token_snapshot()["tokens"]}

        before = snapshot()

        def single(dialog):
            self.assertEqual(dialog.windowTitle(), "Move Token to Stage")
            caption = next(label for label in dialog.findChildren(QLabel)
                           if "reactivated" in label.text())
            self.assertTrue(caption.wordWrap())
            self.assertGreaterEqual(caption.height(), caption.heightForWidth(caption.width()))
            self.assertEqual(dialog.context_label.text(), "Selected: Scout · Currently on Stage 1")
            self.assertEqual(dialog.stage_buttons.button(1).text(), "Stage 2 · Forest Camp")
            self.assertEqual(dialog.selected_stage_id(), "forest")
            self.assertFalse(dialog.reserve_checkbox.isChecked())
            dialog.cancel_button.click()

        self.modal(lambda: self.window._handle_dm_battle_token_move_stage_requested(["scout"]),
                   MoveTokenToStageDialog, single)
        self.assertEqual(snapshot(), before)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertFalse(self.window.findChildren(MoveTokenToStageDialog))

        with patch.object(self.window, "_request_player_battle_snapshot_refresh",
                          wraps=self.window._request_player_battle_snapshot_refresh) as refresh:
            self.modal(lambda: self.window._handle_dm_battle_token_move_stage_requested(["scout"]),
                       MoveTokenToStageDialog, lambda dialog: dialog.move_button.click())
            refresh.assert_called()
        self.assertEqual(snapshot()["scout"]["tier_id"], "forest")
        self.assertEqual(snapshot()["scout"]["combat_participation"], "active")

        def batch(dialog):
            self.assertEqual(dialog.windowTitle(), "Move Tokens to Stage")
            self.assertEqual(dialog.context_label.text(), "Selected: 2 tokens · Currently on Multiple stages")
            self.assertEqual(dialog.selected_stage_id(), "dojo")
            dialog.stage_buttons.button(1).click()
            self.assertEqual(dialog.selected_stage_id(), "forest")
            self.assertFalse(dialog.reserve_checkbox.isChecked())
            dialog.reserve_checkbox.click()
            dialog.move_button.click()

        self.modal(lambda: self.window._handle_dm_battle_token_move_stage_requested(["scout", "guard", "guard"]),
                   MoveTokenToStageDialog, batch)
        after = snapshot()
        self.assertEqual(after["guard"]["tier_id"], "forest")
        self.assertEqual(after["guard"]["combat_participation"], "reserve")
        panel_tokens = {token["id"]: token for token in self.panel._battle_tokens}
        self.assertEqual(panel_tokens["guard"]["tier_id"], "forest")
        self.assertEqual(self.window.live_workspace.token_list.count(), 2)

    def test_stage_transfer_single_stage_informs(self):
        battle = self.stage_encounter()
        with (patch.object(battle, "get_map_tier_options", return_value=[{"id": "dojo"}]),
              patch.object(QMessageBox, "information") as info,
              patch.object(battle, "move_tokens_to_tier") as move):
            self.window._handle_dm_battle_token_move_stage_requested(["scout"])
        self.assertIn("only has one stage", info.call_args.args[2])
        move.assert_not_called()

    def test_summary_counts_only_changed_eligible_fields(self):
        self.add_clips()
        self.runtime({
            "image": {"hidden": True, "start_time": 2.0, "volume": 0.5},
            "audio": {"volume": 0.6, "duration": 12, "battle_music_loop": False},
            "battle": {"duration": 99, "battle_music_volume": 0.5, "battle_music_loop": False},
            "unknown": {"start_time": 5},
        }, [SKIP, {**SKIP, "id": "second"}, {**SKIP, "id": "inactive", "enabled": False}])
        self.assertEqual(self.timeline.summarize_dm_runtime_overrides(), {
            "changed_clip_count": 3, "changed_field_count": 5,
            "skip_range_count": 2, "has_any_runtime_state": True,
        })

    def test_no_runtime_and_same_value_runtime_exit_silently(self):
        self.add_clips()
        no_op = {"audio": {"start_time": 1.0, "volume": 1.0}, "battle": {"duration": 4}}
        for overrides in ({}, no_op):
            with self.subTest(overrides=overrides):
                self.runtime(overrides)
                self.window._enter_presentation_session()
                with (patch.object(EndSessionOverridesDialog, "exec") as prompt,
                      patch.object(QMessageBox, "question") as confirm):
                    self.assertTrue(self.window._exit_presentation_session())
                prompt.assert_not_called()
                confirm.assert_not_called()
                self.assertFalse(self.window.is_presentation_session_active)
                self.assert_empty_runtime()

    def test_skip_only_keep_or_discard_without_overwrite(self):
        self.add_clips()
        before = self.runtime({"image": {"duration": 20}}, [SKIP])
        self.window._enter_presentation_session()

        def keep(dialog):
            self.assertIsNone(dialog.apply_button)
            self.assertIn("1 temporary skip range will be discarded automatically.",
                          [label.text() for label in dialog.findChildren(QLabel)])
            dialog.keep_open_button.click()

        with patch.object(QMessageBox, "question") as confirm:
            self.assertFalse(self.modal(self.window._exit_presentation_session, EndSessionOverridesDialog, keep))
            self.assertEqual(self.timeline.get_dm_runtime_state(), before)
            self.assertTrue(self.window.is_presentation_session_active)
            self.assertTrue(self.choose_exit("discard_button"))
        confirm.assert_not_called()
        self.assert_empty_runtime()

    def test_clip_only_and_mixed_keep_discard_or_decline_confirmation(self):
        image, audio, _ = self.add_clips()
        for skips in ([], [SKIP]):
            with self.subTest(skips=skips):
                before = self.runtime({"image": {"duration": 19}, "audio": {"start_time": 1, "volume": 0.85}}, skips)
                self.window._enter_presentation_session()

                def keep(dialog):
                    texts = [label.text() for label in dialog.findChildren(QLabel)]
                    self.assertIn("2 clip changes can be saved to the campaign.", texts)
                    self.assertEqual(any("temporary skip" in text for text in texts), bool(skips))
                    self.assertIsNotNone(dialog.apply_button)
                    dialog.keep_open_button.click()

                self.assertFalse(self.modal(self.window._exit_presentation_session, EndSessionOverridesDialog, keep))
                with patch.object(QMessageBox, "question", return_value=NO) as confirm:
                    self.assertFalse(self.choose_exit("apply_button"))
                self.assertEqual(confirm.call_args.args[1], "Confirm Overwrite")
                self.assertEqual(self.timeline.get_dm_runtime_state(), before)
                self.assertTrue(self.window.is_presentation_session_active)
                self.assertTrue(self.choose_exit("discard_button"))
                self.assertEqual((image["duration"], audio["volume"]), (20.0, 1.0))
                self.assert_empty_runtime()

    def test_cancelled_save_as_rolls_back_and_retries(self):
        image, _, _ = self.add_clips()
        self.window.mark_project_as_modified(False)
        self.timeline.handle_clip_label_selected(image["widget"])
        before = self.runtime({"image": {"duration": 17}}, [SKIP])
        self.window._enter_presentation_session()
        with (patch.object(QMessageBox, "question", return_value=YES),
              patch.object(QFileDialog, "getSaveFileName", return_value=("", "")) as picker):
            self.assertFalse(self.choose_exit("apply_button"))
        picker.assert_called_once()
        self.assertTrue(self.window.is_presentation_session_active)
        self.assertTrue(self.window.player_view_window.isVisible())
        self.assertIsNone(self.window.current_project_path)
        self.assertFalse(self.window.project_modified)
        self.assertEqual(image["duration"], 20.0)
        self.assertIs(self.timeline.get_selected_clip_data(), image)
        self.assertEqual(self.timeline.get_dm_runtime_state(), before)
        self.assertEqual(self.window.dm_runtime_state, before)
        self.assertEqual(self.panel.duration_input.text(), "0:17.00")
        self.assertEqual(self.panel.skip_range_list.count(), 1)

        with (patch.object(QMessageBox, "question", return_value=YES),
              patch.object(QFileDialog, "getSaveFileName", return_value=(self.path, ""))):
            self.assertTrue(self.choose_exit("apply_button"))
        self.assert_empty_runtime()
        self.load_campaign()
        self.assertEqual(self.timeline.get_clip_by_id("image")["duration"], 17.0)

    def test_mid_archive_write_failure_preserves_disk_and_retries(self):
        image, _, _ = self.add_clips()
        self.assertTrue(self.window._perform_save(self.path))
        previous_bytes = Path(self.path).read_bytes()
        self.window.mark_project_as_modified(True)
        before = self.runtime({"image": {"start_time": 3.75}}, [SKIP])
        self.window._enter_presentation_session()

        with (patch.object(QMessageBox, "question", return_value=YES),
              patch.object(QMessageBox, "critical") as error,
              patch("core.project_io.zipfile.ZipFile.write", side_effect=OSError("test write failure"))):
            self.assertFalse(self.choose_exit("apply_button"))
        error.assert_called_once()
        self.assertEqual(Path(self.path).read_bytes(), previous_bytes)
        self.assertEqual(list(self.directory.glob(".dcp-*")), [])
        self.assertTrue(self.window.is_presentation_session_active)
        self.assertTrue(self.window.project_modified)
        self.assertEqual(image["start_time"], 2.0)
        self.assertEqual(self.timeline.get_dm_runtime_state(), before)
        self.assertEqual(self.panel._runtime_state, before)

        with patch.object(QMessageBox, "question", return_value=YES):
            self.assertTrue(self.choose_exit("apply_button"))
        self.assert_empty_runtime()
        self.load_campaign()
        self.assertEqual(self.timeline.get_clip_by_id("image")["start_time"], 3.75)

    def test_in_session_apply_preserves_skips_and_reports_counts(self):
        image, audio, _ = self.add_clips()
        self.runtime({
            "image": {"hidden": True, "start_time": 2, "volume": 0.75},
            "audio": {"volume": 0.5, "duration": 10},
        }, [SKIP])
        with (patch.object(QMessageBox, "question", return_value=YES),
              patch.object(QMessageBox, "information") as info):
            self.panel.apply_to_campaign_button.click()
        self.assertIn("3 field change(s) across 2 clip(s)", info.call_args.args[2])
        self.assertFalse(image["enabled"])
        self.assertEqual((audio["volume"], audio["duration"]), (0.5, 10.0))
        self.assertEqual(self.timeline.get_dm_runtime_state()["clip_overrides"], {})
        self.assertEqual(self.timeline.get_dm_runtime_state()["skip_ranges"], [SKIP])
        self.assertEqual(self.panel.skip_range_list.count(), 1)

        self.panel.set_selected_clip_id("image")
        self.panel.hide_clip_button.click()
        snapshots = {clip["id"]: clip for clip in self.timeline.get_dm_clip_snapshot()}
        self.assertTrue(snapshots["image"]["effective_visible"])
        self.panel.reset_overrides_button.click()
        self.assert_empty_runtime()
        self.assertFalse(image["enabled"])

    def drop_asset(self, asset_list, track, x):
        frame = self.timeline.track_content_frames[track]
        mime = asset_list.mimeData([asset_list.item(0)])
        point = QPoint(x, 12)
        enter = QDragEnterEvent(point, Qt.DropAction.CopyAction, mime,
                                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        drop = QDropEvent(QPointF(point), Qt.DropAction.CopyAction, mime,
                          Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        self.app.sendEvent(frame, enter)
        self.app.sendEvent(frame, drop)
        self.app.processEvents()
        self.assertTrue(enter.isAccepted() and drop.isAccepted())

    def test_end_to_end_campaign_workbench_to_presentation_and_reopen(self):
        window, timeline = self.window, self.timeline
        paths = [self.image, self.forest, self.audio, self.token]
        with patch.object(QFileDialog, "getOpenFileNames", return_value=(paths, FILTER_STR_ALL_SUPPORTED)):
            window.asset_bin.import_button.click()
        self.assertEqual(window.asset_bin.get_token_asset_paths(), [self.token])
        self.drop_asset(window.asset_bin.image_list_widget, "Image", 0)
        self.drop_asset(window.asset_bin.audio_list_widget, "Audio", 80)
        image, audio = timeline.timeline_clips
        self.assertLess(image["start_time"], audio["start_time"])
        timeline.add_encounter_clip("Courtyard Ambush", 3.0)
        marker = next(clip for clip in timeline.timeline_clips if clip["track"] == "Battle")
        marker_id = marker["id"]
        image_id = image["id"]

        def author(setup):
            maps = {setup._map_asset_list.item(i).data(Qt.ItemDataRole.UserRole): setup._map_asset_list.item(i)
                    for i in range(setup._map_asset_list.count())}
            setup._map_asset_list.itemClicked.emit(maps[self.image])
            token = setup._token_asset_list.item(0)
            for cell in ((1, 1), (3, 3)):
                setup._token_asset_list.itemActivated.emit(token)
                rect = setup._preview_label._get_rect_for_grid_cell(*cell)
                QTest.mouseClick(setup._preview_label, Qt.MouseButton.LeftButton, pos=rect.center())
            setup._add_stage()
            setup._map_asset_list.itemClicked.emit(maps[self.forest])
            setup._stage_tabs.setCurrentIndex(0)
            setup._save_button.click()

        self.modal(lambda: marker["widget"].battleClipDoubleClicked.emit(marker), EncounterSetupDialog, author)
        self.assertEqual(len(marker["map_tiers"]), 2)
        self.assertEqual(len(marker["map_tiers"][0]["tokens"]), 2)
        self.assertTrue(window._perform_save(self.path))
        self.load_campaign()
        marker = timeline.get_clip_by_id(marker_id)
        stage_one, stage_two = marker["map_tiers"]
        self.assertTrue(Path(stage_two["map_path"]).is_file())
        self.assertEqual(len(window.asset_bin.get_audio_asset_paths()), 1)

        window._enter_presentation_session()
        timeline.current_time_seconds = marker["start_time"]
        window.play_button.click()
        self.assertEqual(window.stacked_widget.currentIndex(), BATTLE_MAP_VIEW_INDEX)
        battle = window.battle_map_widget
        self.assertFalse(timeline.is_playing)
        self.assertTrue(window.player_battle_sync_timer.isActive())
        self.assertIsNotNone(window.player_view_window._current_pixmap)
        tokens = battle.get_dm_token_snapshot()["tokens"]
        scout, guard = [token["id"] for token in tokens]
        window.live_workspace.manage_initiative_button.click()
        manager = window.initiative_manager_dialog
        manager._table.item(0, 3).setText("18")
        manager._table.item(1, 3).setText("10")
        self.assertTrue(manager._apply_changes(show_success_message=False))
        manager.close()
        self.assertTrue(battle.get_combat_status()[0])

        window.live_workspace.fog_checkbox.click()
        battle.set_fog_tool_settings(True, FOG_MODE_ALL)
        self.assertTrue(battle._paint_fog_rect((0, 0), (1, 1)))
        self.assertTrue(battle.export_runtime_state()["fog_squares"])
        battle.select_token_by_id(scout)
        window.live_workspace.visibility_button.click()
        battle.select_token_by_id(guard)
        window.live_workspace.participation_button.click()
        self.modal(window.live_workspace.move_stage_button.click, MoveTokenToStageDialog,
                   lambda dialog: dialog.move_button.click())
        runtime_tokens = {token["id"]: token for token in battle.get_dm_token_snapshot()["tokens"]}
        self.assertEqual(runtime_tokens[scout]["player_visibility"], "hidden")
        self.assertEqual(runtime_tokens[guard]["combat_participation"], "reserve")
        self.assertEqual(runtime_tokens[guard]["tier_id"], stage_two["id"])
        self.assertEqual(runtime_tokens[scout]["tier_id"], stage_one["id"])

        battle._request_end_combat()
        resumed = QSignalSpy(window.timeline_resume_timer.timeout)
        self.panel.end_encounter_button.click()
        self.assertEqual(window.stacked_widget.currentIndex(), PRESENTATION_VIEW_INDEX)
        self.assertTrue(len(resumed) or resumed.wait(3000), "Timeline resume timer did not fire")
        self.assertTrue(timeline.is_playing)
        window.play_button.click()
        self.assertFalse(timeline.is_playing)
        timeline.stop_playback(reset_time=False)
        timeline.current_time_seconds = marker["start_time"]
        timeline._check_and_trigger_clips_at_current_time()
        self.assertEqual(window.stacked_widget.currentIndex(), BATTLE_MAP_VIEW_INDEX)
        self.panel.end_encounter_button.click()
        self.assertEqual(window.stacked_widget.currentIndex(), PRESENTATION_VIEW_INDEX)
        self.assertFalse(window.timeline_resume_timer.isActive())
        self.assertFalse(timeline.is_playing)
        self.assertAlmostEqual(timeline.current_time_seconds, marker["start_time"] + 0.01)

        self.panel.clip_selector.setCurrentIndex(self.panel.clip_selector.findData(image_id))
        self.panel.duration_input.setText("0:20.50")
        self.panel.duration_input.editingFinished.emit()
        with patch.object(QMessageBox, "information"):
            self.panel.skip_start_input.setText("17")
            self.panel.skip_end_input.setText("19")
            self.panel.add_skip_range_button.click()
        self.assertEqual(timeline.summarize_dm_runtime_overrides()["skip_range_count"], 1)
        with patch.object(QMessageBox, "question", return_value=YES):
            self.assertTrue(self.choose_exit("apply_button"))
        self.assertFalse(window.player_view_window.isVisible())
        self.assert_empty_runtime()
        self.load_campaign()
        self.assertEqual(timeline.get_clip_by_id(image_id)["duration"], 20.5)
        self.assert_empty_runtime()
        self.assertIn(marker_id, window.encounter_runtime_by_clip_id)

    def test_window_close_routes_through_override_resolution_and_preserves_on_cancel(self):
        image, _, _ = self.add_clips()
        self.assertTrue(self.window._perform_save(self.path))
        self.assertFalse(self.window.project_modified)
        self.window._enter_presentation_session()
        before = self.runtime({"image": {"start_time": 4.5}}, [SKIP])

        # Closing while overrides exist must prompt; Keep Session Open cancels close.
        closed = self.modal(self.window.close, EndSessionOverridesDialog, lambda d: d.keep_open_button.click())
        self.assertFalse(closed)
        self.assertTrue(self.window.is_presentation_session_active)
        self.assertEqual(self.timeline.get_dm_runtime_state(), before)

        # If authored edits also exist, discarding DM overrides then canceling Unsaved Changes restores overrides.
        self.window.mark_project_as_modified(True)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel):
            closed = self.modal(self.window.close, EndSessionOverridesDialog, lambda d: d.discard_button.click())
        self.assertFalse(closed)
        self.assertTrue(self.window.project_modified)
        self.assertEqual(self.timeline.get_dm_runtime_state(), before)

        # Apply Clip Changes & End on close saves overrides and accepts close without a second save prompt.
        with patch.object(QMessageBox, "question", return_value=YES) as confirm:
            closed = self.modal(self.window.close, EndSessionOverridesDialog, lambda d: d.apply_button.click())
        self.assertTrue(closed)
        self.assertEqual(confirm.call_count, 1)
        self.assertEqual(confirm.call_args.args[1], "Confirm Overwrite")
        self.assert_empty_runtime()
        self.load_campaign()
        self.assertEqual(self.timeline.get_clip_by_id("image")["start_time"], 4.5)

    def test_stage_transfer_preserves_resident_positions_and_blocks_noop_or_animating(self):
        encounter = self.timeline.add_clip_from_data({
            "id": "mixed_stage", "track": "Battle", "name": "Mixed", "start_time": 5.0,
            "map_tiers": [
                {"id": "dojo", "name": "Stage 1", "map_path": self.image, "tokens": [
                    {"id": "scout", "name": "Scout", "path": self.token, "grid_x": 1, "grid_y": 1},
                ]},
                {"id": "forest", "name": "Stage 2", "map_path": self.forest, "tokens": [
                    {"id": "guard", "name": "Guard", "path": self.token, "grid_x": 4, "grid_y": 4},
                ]},
            ],
        })
        self.window.start_encounter(encounter)
        battle = self.window.battle_map_widget

        # Selecting current stage disables Move when Reserve is unchecked, and enables when Reserve is checked.
        def check_noop_guard(dialog):
            dialog.stage_buttons.button(0).click()
            self.assertFalse(dialog.move_button.isEnabled())
            dialog.reserve_checkbox.click()
            self.assertTrue(dialog.move_button.isEnabled())
            dialog.cancel_button.click()

        self.modal(lambda: self.window._handle_dm_battle_token_move_stage_requested(["scout"]),
                   MoveTokenToStageDialog, check_noop_guard)

        # Mixed-stage batch transfer keeps resident Guard at (4, 4) and moves Scout onto forest without colliding.
        def move_mixed(dialog):
            dialog.stage_buttons.button(1).click()
            self.assertTrue(dialog.move_button.isEnabled())
            dialog.move_button.click()

        self.modal(lambda: self.window._handle_dm_battle_token_move_stage_requested(["scout", "guard"]),
                   MoveTokenToStageDialog, move_mixed)
        tokens_by_id = {token["id"]: token for token in battle.get_dm_token_snapshot()["tokens"]}
        self.assertEqual((tokens_by_id["guard"]["grid_x"], tokens_by_id["guard"]["grid_y"]), (4, 4))
        self.assertEqual(tokens_by_id["scout"]["tier_id"], "forest")
        self.assertNotEqual((tokens_by_id["scout"]["grid_x"], tokens_by_id["scout"]["grid_y"]), (4, 4))

        # Direct no-op call on resident token returns False and leaves coordinates unchanged.
        self.assertFalse(battle.move_tokens_to_tier(["guard"], "forest", set_reserve=False))
        tokens_by_id = {token["id"]: token for token in battle.get_dm_token_snapshot()["tokens"]}
        self.assertEqual((tokens_by_id["guard"]["grid_x"], tokens_by_id["guard"]["grid_y"]), (4, 4))

        # Transfer attempted during movement animation informs the DM instead of failing silently.
        battle.is_animating_move = True
        with patch.object(QMessageBox, "information") as info:
            self.window._handle_dm_battle_token_move_stage_requested(["guard"])
        info.assert_called_once()
        self.assertIn("moving", info.call_args.args[2].lower())
        battle.is_animating_move = False

    def test_editing_duration_preserves_high_precision_start_and_rejects_huge_skip(self):
        image = self.timeline.add_clip_from_data({
            "id": "precise", "track": "Image", "path": self.image, "start_time": 2.34567, "duration": 20.0
        })
        self.window._sync_dm_panel_from_timeline()
        self.panel.set_selected_clip_id("precise")
        self.panel.duration_input.setText("0:15.00")
        self.panel.duration_input.editingFinished.emit()
        self.panel.duration_input.setText("0:20.00")
        self.panel.duration_input.editingFinished.emit()
        self.assert_empty_runtime()
        self.assertAlmostEqual(image["start_time"], 2.34567, places=5)

        # Extreme finite skip range must be rejected before mutating state or breaking paint.
        self.panel.resize(600, 320)
        self.panel.show()
        self.panel.skip_start_input.setText("0")
        self.panel.skip_end_input.setText("1e308")
        with patch.object(QMessageBox, "warning") as warn:
            self.panel.add_skip_range_button.click()
        warn.assert_called_once()
        self.assert_empty_runtime()
        self.assertFalse(self.panel.mini_timeline.grab().isNull())

    def test_thrown_save_exception_rolls_back_and_returns_false(self):
        image, _, _ = self.add_clips()
        self.window.mark_project_as_modified(False)
        before = self.runtime({"image": {"duration": 16}}, [SKIP])
        self.window._enter_presentation_session()
        with (patch.object(QMessageBox, "question", return_value=YES),
              patch.object(QMessageBox, "critical") as critical,
              patch.object(self.window, "save_project_as", side_effect=RuntimeError("disk exploded"))):
            self.assertFalse(self.choose_exit("apply_button"))
        critical.assert_called_once()
        self.assertTrue(self.window.is_presentation_session_active)
        self.assertFalse(self.window.project_modified)
        self.assertEqual(image["duration"], 20.0)
        self.assertEqual(self.timeline.get_dm_runtime_state(), before)

    def test_session_panel_v13_controls_and_per_clip_revert(self):
        from ui.theme.volume_dial import VolumeDial
        from ui.theme.widgets import ManualLever

        image, audio, battle = self.add_clips()
        self.assertIsInstance(self.panel.volume_slider, VolumeDial)
        self.assertIsInstance(self.panel.full_manual_checkbox, ManualLever)

        # Modify both audio and battle clips plus a skip range, then revert only audio.
        self.runtime({"audio": {"volume": 0.4}, "battle": {"battle_music_loop": False}}, [SKIP])
        self.panel.set_selected_clip_id(audio["id"])
        self.assertTrue(self.panel.revert_clip_button.isEnabled())
        self.assertEqual(self.panel.pending_summary_label.text(), "2 modified clips · 1 session skip")
        self.panel.revert_clip_button.click()
        state = self.timeline.get_dm_runtime_state()
        self.assertNotIn(audio["id"], state["clip_overrides"])
        self.assertIn(battle["id"], state["clip_overrides"])
        self.assertEqual(len(state["skip_ranges"]), 1)
        self.assertFalse(self.panel.revert_clip_button.isEnabled())
        self.assertEqual(self.panel.pending_summary_label.text(), "1 modified clip · 1 session skip")

    def test_session_panel_no_clipping_at_mid_widths_and_no_banner_overlap_at_620(self):
        from PyQt6.QtWidgets import QBoxLayout

        self.add_clips()
        self.panel.set_session_controls_state(False, True)
        self.panel.show()
        QTest.qWait(20)

        self.panel.resize(620, 720)
        self.app.processEvents()
        title_rect = self.panel.banner_title.geometry()
        status_rect = self.panel.session_context_label.geometry()
        self.assertFalse(title_rect.intersects(status_rect))
        self.assertLess(title_rect.right(), status_rect.left())

        viewport = self.panel.controls_scroll.viewport()
        content = self.panel.controls_scroll.widget()
        for width in (860, 920, 972):
            with self.subTest(width=width):
                self.panel.resize(width, 720)
                self.app.processEvents()
                self.assertLessEqual(content.width(), viewport.width())
                for widget in (
                    self.panel.volume_label,
                    self.panel.remove_skip_range_button,
                    self.panel.fog_color_button,
                    self.panel.manage_initiative_button,
                ):
                    right_edge = widget.mapTo(content, widget.rect().bottomRight()).x()
                    self.assertLessEqual(right_edge, viewport.width())

        self.panel.resize(1140, 720)
        self.app.processEvents()
        self.assertEqual(self.panel._columns_layout.direction(), QBoxLayout.Direction.LeftToRight)
        self.assertLessEqual(content.width(), viewport.width())

    def test_volume_dial_unmute_restores_original_clip_volume_after_clip_switch(self):
        _, audio, battle = self.add_clips()
        self.panel.set_selected_clip_id(audio["id"])
        self.panel.volume_slider.setValue(80)
        self.assertEqual(self.panel.volume_slider.value(), 80)

        # Mute clip A via Space key, switch to clip B at 40%, switch back to A, and unmute.
        QTest.keyClick(self.panel.volume_slider, Qt.Key.Key_Space)
        self.assertEqual(self.panel.volume_slider.value(), 0)
        self.assertEqual(self.timeline.get_dm_runtime_state()["clip_overrides"]["audio"]["volume"], 0.0)

        self.panel.set_selected_clip_id(battle["id"])
        self.panel.volume_slider.setValue(40)
        self.assertEqual(self.panel.volume_slider.value(), 40)

        self.panel.set_selected_clip_id(audio["id"])
        self.assertEqual(self.panel.volume_slider.value(), 0)
        QTest.keyClick(self.panel.volume_slider, Qt.Key.Key_Space)
        self.assertEqual(self.panel.volume_slider.value(), 80)
        self.assertAlmostEqual(
            self.timeline.get_dm_runtime_state()["clip_overrides"]["audio"]["volume"], 0.8
        )

    def test_full_manual_lever_animations_do_not_snap_in_session_or_live(self):
        from PyQt6.QtCore import QVariantAnimation

        battle = self.stage_encounter()
        self.panel.show()
        self.window.live_workspace.show()
        QTest.qWait(20)

        session_lever = self.panel.full_manual_checkbox
        live_lever = self.window.live_workspace.full_manual_switch
        self.assertFalse(session_lever.isChecked())
        self.assertFalse(live_lever.isChecked())

        # Toggling Full Manual in DM Session Controls must keep its animation running.
        session_lever.click()
        self.assertTrue(battle.is_full_manual_mode_enabled())
        self.assertEqual(session_lever._anim.state(), QVariantAnimation.State.Running)
        self.assertLess(session_lever._pos, 1.0)
        self.assertTrue(live_lever.isChecked())

        # Toggling Full Manual in Live Battle Workspace must also keep its animation running.
        live_lever.click()
        self.assertFalse(battle.is_full_manual_mode_enabled())
        self.assertEqual(live_lever._anim.state(), QVariantAnimation.State.Running)
        self.assertGreater(live_lever._pos, 0.0)
        self.assertFalse(session_lever.isChecked())

    def test_session_panel_v13_polish_visibility_variant_skip_access_and_token_status(self):
        self.panel.set_session_controls_state(False, True)
        self.panel.show()
        self.app.processEvents()

        # Manual skip entry controls remain visible in both Select / Move and Draw Skip modes.
        skip_widgets = (
            self.panel.skip_start_input,
            self.panel.skip_end_input,
            self.panel.add_skip_range_button,
            self.panel.remove_skip_range_button,
        )
        for mode_index in (0, 1, 0):
            self.panel.skip_mode.setCurrentIndex(mode_index)
            self.app.processEvents()
            for widget in skip_widgets:
                self.assertTrue(widget.isVisible())

        tokens = [
            {
                "id": "tok-1",
                "name": "Ember",
                "grid_location": "F4",
                "hp": 22,
                "max_hp": 28,
                "initiative": 15,
                "player_visibility": "visible",
                "combat_participation": "active",
            },
            {
                "id": "tok-2",
                "name": "Shade",
                "grid_location": "G7",
                "hp": 14,
                "max_hp": 14,
                "initiative": 11,
                "player_visibility": "hidden",
                "combat_participation": "active",
            },
        ]
        self.panel.set_battle_token_state(tokens, "tok-1")
        self.app.processEvents()

        # Visible selection keeps Set Hidden as secondary so Apply Clip Changes stays the sole primary green CTA.
        self.assertEqual(self.panel.apply_to_campaign_button.variant, "primary")
        self.assertEqual(self.panel.toggle_visibility_button.text(), "Set Hidden")
        self.assertEqual(self.panel.toggle_visibility_button.variant, "secondary")
        self.assertEqual(self.panel.selected_token_location_label.text(), "Ember · Visible")
        self.assertNotIn("Location:", self.panel.selected_token_location_label.text())

        # Hidden selection uses destructive Set Visible and shows Hidden status.
        self.panel._handle_battle_token_selection_committed("tok-2", ["tok-2"])
        self.assertEqual(self.panel.toggle_visibility_button.text(), "Set Visible")
        self.assertEqual(self.panel.toggle_visibility_button.variant, "destructive")
        self.assertEqual(self.panel.selected_token_location_label.text(), "Shade · Hidden")

        # Mixed multi-select uses accent Set Hidden (Mixed) and reports selection count without redundant Location prefix.
        self.panel._handle_battle_token_selection_committed("tok-2", ["tok-1", "tok-2"])
        self.assertEqual(self.panel.toggle_visibility_button.text(), "Set Hidden (Mixed)")
        self.assertEqual(self.panel.toggle_visibility_button.variant, "accent")
        self.assertEqual(self.panel.selected_token_location_label.text(), "2 tokens selected")

        # Clearing selection reverts to secondary Set Hidden and clean empty status.
        self.panel._handle_battle_token_selection_committed("", [])
        self.assertEqual(self.panel.toggle_visibility_button.text(), "Set Hidden")
        self.assertEqual(self.panel.toggle_visibility_button.variant, "secondary")
        self.assertEqual(self.panel.selected_token_location_label.text(), "No token selected")
