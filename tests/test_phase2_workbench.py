"""Regression coverage for the production M3 Campaign Workbench."""

import json
import os
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRectF, QSettings, Qt
from PyQt6 import sip
from PyQt6.QtGui import QColor, QDragEnterEvent, QDropEvent, QImage, QMouseEvent, QPainter, QTextLayout
from PyQt6.QtTest import QSignalSpy, QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

from ui.asset_bin import (
    ASSET_PATH_MIME_TYPE, FILTER_STR_ALL_SUPPORTED, FILTER_STR_TOKEN, _utf16_index_to_python,
)
from ui.main_window import BATTLE_MAP_VIEW_INDEX, MainWindow
from ui.theme import FramedBrassPanel, LeatherFrame, RivetedBrassHeaderBar, StyledMenu
from ui.theme.tokens import INK_ON_DARK, TIMELINE_CLIP_FILLS, contrast_ratio
from ui.timeline_editor import BATTLE_CLIP_WIDTH, TRACK_LABEL_WIDTH, _paint_timeline_clip


class CampaignWorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = TemporaryDirectory(prefix="dnd-workbench-test-")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.settings = QSettings(str(self.folder / "settings.ini"), QSettings.Format.IniFormat)
        for module in ("ui.main_window.QSettings", "ui.window_geometry._settings"):
            patcher = patch(module, return_value=self.settings)
            patcher.start()
            self.addCleanup(patcher.stop)
        for target in (
            "ui.main_window.MainWindow._maybe_start_background_update_check",
            "ui.main_window.MainWindow._show_audio_unavailable_warning_once",
            "ui.main_window.cleanup_stale_update_dirs",
        ):
            patcher = patch(target)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.image = self._image("Forest Camp.png")
        self.token = self._image("Scout (token).png")
        self.audio = str(self.folder / "Ambience.wav")
        with wave.open(self.audio, "wb") as audio_file:
            audio_file.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
            audio_file.writeframes(b"\0" * 16000)

        self.window = MainWindow()
        self.addCleanup(self._close_window)
        self.window.resize(1200, 850)
        self.window.show()
        QTest.qWait(25)
        self.timeline = self.window.timeline_editor
        self.assets = self.window.asset_bin

    def test_asset_layout_is_a_view_preference_not_a_campaign_edit(self):
        layout_menu = next(action.menu() for action in self.window.view_menu.actions()
                           if action.text() == "Asset Bin Layout")
        audio = next(action.menu() for action in layout_menu.actions() if action.text() == "Audio")
        next(action for action in audio.actions() if action.text() == "Large Cards").trigger()
        self.assertFalse(self.window.project_modified)
        self.settings.sync()
        saved = QSettings(self.settings.fileName(), QSettings.Format.IniFormat)
        self.assertEqual(saved.value("asset_bin/layout/audio"), "large")
        self.assertFalse(saved.contains("asset_bin/layout/images"))

    def _image(self, name, color="#39654b"):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        image = QImage(200, 100, QImage.Format.Format_RGB32)
        image.fill(QColor(color))
        self.assertTrue(image.save(str(path)))
        return str(path)

    def _close_window(self):
        if self.window.isVisible():
            if self.window.timeline_editor is not None:
                self.window.timeline_editor.reset_dm_runtime_state()
            self.window.mark_project_as_modified(False)
            self.window.close()
        if self.window.player_view_window is not None:
            self.window.player_view_window.deleteLater()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def _import_assets(self, *paths):
        with patch("ui.asset_bin.QFileDialog.getOpenFileNames",
                   return_value=(list(paths), FILTER_STR_ALL_SUPPORTED)) as picker:
            self.assets.import_button.click()
        self.assertIn(FILTER_STR_TOKEN, picker.call_args.args[3])

    def _add_clip(self, track, time, **data):
        clip = self.timeline.add_clip_from_data({"track": track, "start_time": time, **data})
        self.assertIsNotNone(clip)
        return clip

    def _drop(self, track, mime, x):
        frame = self.timeline.track_content_frames[track]
        enter = QDragEnterEvent(QPoint(x, 12), Qt.DropAction.CopyAction, mime,
                                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(frame, enter)
        drop = QDropEvent(QPointF(x, 12), Qt.DropAction.CopyAction, mime,
                          Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(frame, drop)
        QApplication.processEvents()
        return enter.isAccepted() and drop.isAccepted()

    def _edit_field(self, field, text):
        field.setFocus()
        field.selectAll()
        QTest.keyClicks(field, text)
        QTest.keyClick(field, Qt.Key.Key_Return)

    def test_themed_three_column_layout_and_battle_page(self):
        window = self.window
        self.assertTrue(window.property("_v13_themed"))
        self.assertIsInstance(window.stacked_widget.widget(0), LeatherFrame)
        battle_page = window.stacked_widget.widget(BATTLE_MAP_VIEW_INDEX)
        self.assertIs(battle_page, window.live_workspace)
        self.assertTrue(battle_page.isAncestorOf(window.battle_map_widget))
        self.assertEqual(window.workbench_splitter.count(), 3)
        self.assertIs(window.workbench_splitter.widget(0), window.asset_bin)
        scene_preview = window.workbench_splitter.widget(1)
        self.assertTrue(scene_preview.isAncestorOf(window.preview_label))
        self.assertIs(window.workbench_splitter.widget(2), window.clip_inspector)
        header_tops = set()
        for panel, title, material in (
            (window.asset_bin, "ASSET BIN", "felt"),
            (scene_preview, "SCENE PREVIEW", "felt"),
            (window.clip_inspector, "CLIP INSPECTOR", "parchment"),
        ):
            self.assertIsInstance(panel, FramedBrassPanel)
            self.assertEqual(panel._body_surface, material)
            self.assertIsInstance(panel.header_bar, RivetedBrassHeaderBar)
            self.assertEqual(panel.header_bar.text(), title)
            header_tops.add(panel.header_bar.mapTo(window.presentation_widget, QPoint()).y())
        self.assertEqual(len(header_tops), 1)
        timeline_origin = self.timeline.mapTo(window.presentation_widget, QPoint())
        splitter_origin = window.workbench_splitter.mapTo(window.presentation_widget, QPoint())
        self.assertGreater(timeline_origin.y(), splitter_origin.y() + window.workbench_splitter.height())
        self.assertGreater(self.timeline.width(), window.workbench_splitter.width() - 24)
        self.assertEqual(window.inspector_clip_kind.text(), "No Clip Selected")
        self.assertTrue(window.clip_inspector.isAncestorOf(window.dm_panel_button))
        self.assertTrue(window.clip_duration_input_mw.isVisible())
        self.assertFalse(window.clip_duration_input_mw.isEnabled())
        for view in (
            window.asset_bin.image_list_widget,
            window.asset_bin.audio_list_widget,
            window.asset_bin.token_list_widget,
        ):
            self.assertTrue(view.dragEnabled(), f"{view.asset_category} list must keep dragEnabled=True")

        window.presentation_button.setFocus()
        QApplication.processEvents()
        unfocused_timeline = self.timeline.grab().toImage()
        self.timeline.setFocus()
        QApplication.processEvents()
        focused_timeline = self.timeline.grab().toImage()
        self.assertNotEqual(unfocused_timeline, focused_timeline)

        for width, height in ((1440, 900), (1200, 850), (1024, 850)):
            window.resize(width, height)
            QApplication.processEvents()
            sizes = window.workbench_splitter.sizes()
            if width >= 1200:
                self.assertEqual(window.width(), width)
            for size, proportion in zip(sizes, (.26, .48, .26)):
                self.assertAlmostEqual(size / sum(sizes), proportion, delta=.045)
            for button in (window.play_button, window.stop_button, window.next_scene_button,
                           window.insert_encounter_button, window.delete_selected_clip_button):
                self.assertGreaterEqual(button.width(), button.sizeHint().width())

    def test_workbench_title_includes_project_name_and_modified_marker(self):
        title = self.window.workbench_title
        self.assertEqual(title.text(), "Untitled Campaign")
        project = self.folder / "Woodland.dcp"
        self.window.current_project_path = str(project)
        self.window.setWindowTitle("D&D Campaign Presenter - Woodland.dcp")
        self.assertEqual(title.text(), "Woodland")
        self.window.mark_project_as_modified()
        self.assertEqual(title.text(), "Woodland *")
        self.window.mark_project_as_modified(False)

    def test_banner_fits_long_literal_filename_and_retains_full_tooltip(self):
        window = self.window
        filename = "Éowyn & <Dragon> " * 12 + "IV.dcp"
        window.current_project_path = filename
        window._update_workbench_title()
        width = window.width()
        QApplication.processEvents()
        self.assertEqual(window.workbench_title.toolTip(), filename)
        self.assertEqual(window.workbench_title.text(), filename[:-4])
        self.assertFalse(window.workbench_title.grab().isNull())
        self.assertEqual(window.width(), width)
        self.assertLess(window.workbench_title.geometry().right(), window.presentation_button.x())

    def test_ruler_and_status_feedback_are_independent(self):
        window = self.window
        self.assertTrue(window._status_bar.isHidden())
        self.assertIs(window.hover_time_label.parent(), self.timeline.ruler_frame)
        window._update_hover_time("1:22.45")
        self.assertEqual(window.hover_time_label.text(), "1:22.45")
        self.assertNotEqual(window.transport_timecode.text(), "1:22.45")
        window._status_bar.showMessage("Placement in progress")
        self.assertTrue(window._status_bar.isVisible())
        window._status_bar.clearMessage()
        self.assertTrue(window._status_bar.isHidden())

    def test_workbench_exports_load_with_native_renderers(self):
        from ui.theme.textures import workbench_surface
        from ui.theme.widgets import _button_skin
        from PyQt6.QtGui import QFontDatabase
        self.assertIn("Wyrmcrest", QFontDatabase.families())
        self.assertTrue(self.window.workbench_title.dice.isValid())
        self.assertTrue(self.window.workbench_title.keeper.isValid())
        for name in ("felt", "paper", "leather", "walnut"):
            self.assertFalse(workbench_surface(name).isNull(), name)
        for role in ("secondary", "accent", "primary", "destructive"):
            for pressed in (True, False):
                skin = _button_skin(role, pressed)
                self.assertEqual((skin.width(), skin.height()), (800, 224))

    def test_timeline_clip_bevel_preserves_text_contrast(self):
        for track in TIMELINE_CLIP_FILLS:
            for hidden in (False, True):
                with self.subTest(track=track, hidden=hidden):
                    image = QImage(140, 32, QImage.Format.Format_RGB32)
                    painter = QPainter(image)
                    _paint_timeline_clip(painter, QRectF(0, 0, 139, 31), track, hidden, False)
                    painter.end()
                    colors = {image.pixelColor(x, y).name()
                              for x in range(8, 132) for y in range(2, 29)}
                    self.assertGreater(len(colors), 1)
                    self.assertGreaterEqual(min(contrast_ratio(INK_ON_DARK, fill) for fill in colors), 6)

    def test_scene_clip_uses_cached_art_only_for_visible_decorated_clips(self):
        from ui.theme import set_reduced_decoration
        self._import_assets(self.image)
        widget = self._add_clip("Image", 0, path=self.image, duration=9)["widget"]
        QApplication.processEvents()
        self.assertFalse(widget._scene.isNull())
        with patch.object(self.assets, "scene_thumbnail", side_effect=AssertionError("paint fetched art")):
            decorated = widget.grab().toImage()
            set_reduced_decoration(True, widget)
            self.assertNotEqual(decorated, widget.grab().toImage())
        widget.set_runtime_hidden(True)
        hidden = widget.grab().toImage()
        set_reduced_decoration(False, widget)
        self.assertEqual(hidden, widget.grab().toImage())

    def test_asset_import_drag_payload_and_duplicate_filename_identity(self):
        duplicate = self._image("another/Forest Camp.png")
        modified = QSignalSpy(self.assets.assetsModified)
        self._import_assets(self.image, duplicate, self.audio, self.token)
        self.assertEqual(len(modified), 1)
        self.assertEqual([self.assets.tab_widget.tabText(i) for i in range(3)],
                         ["Images", "Audio", "Tokens"])
        self.assertEqual(self.assets.get_image_asset_paths(), [self.image, duplicate])
        self.assertEqual(self.assets.get_audio_asset_paths(), [self.audio])
        self.assertEqual(self.assets.get_token_asset_paths(), [self.token])
        view = self.assets.image_list_widget
        QApplication.processEvents()
        self.assertEqual(view.visualItemRect(view.item(0)).top(), view.visualItemRect(view.item(1)).top())
        self.assertEqual(view.item(0).text(), view.item(1).text())
        self.assertEqual(view.item(1).data(Qt.ItemDataRole.UserRole), duplicate)
        self.assertEqual(bytes(view.mimeData([view.item(1)]).data(ASSET_PATH_MIME_TYPE)),
                         os.fsencode(duplicate))
        self.assertFalse(self.assets.audio_list_widget.item(0).icon().isNull())

    def test_asset_menu_and_delete_key_walk_reparented_tab(self):
        self._import_assets(self.token)
        view = self.assets.token_list_widget
        self.assets.tab_widget.setCurrentWidget(view)
        view.setCurrentRow(0)
        self.assertIsNot(view.parentWidget(), self.assets)
        header, actions = [], []

        def inspect_menu(menu, _position):
            header.append(menu.actions()[0].defaultWidget().text())
            actions.extend(menu.actions()[1:])

        with patch.object(StyledMenu, "exec", inspect_menu):
            view.customContextMenuRequested.emit(view.visualItemRect(view.currentItem()).center())
        self.assertEqual(header, ["Scout (token).png"])
        self.assertEqual(actions[0].text(), "Delete Asset")
        self.assertFalse(actions[0].icon().isNull())

        deleted = QSignalSpy(self.assets.assetPathsDeleted)
        modified = QSignalSpy(self.assets.assetsModified)
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Yes) as prompt:
            QTest.keyClick(view, Qt.Key.Key_Delete)
        prompt.assert_called_once()
        self.assertEqual(list(deleted[0]), ["tokens", [self.token]])
        self.assertEqual(len(modified), 1)
        self.assertEqual(view.count(), 0)
        self.assertTrue(Path(self.token).exists())

    def test_real_drop_events_map_lanes_and_scrolled_coordinates(self):
        self._import_assets(self.image, self.audio)
        image_list = self.assets.image_list_widget
        audio_list = self.assets.audio_list_widget
        pps = self.timeline.effective_pixels_per_second()
        observed = QSignalSpy(self.timeline.image_content_frame.assetDropped)
        self.assertTrue(self._drop("Image", image_list.mimeData([image_list.item(0)]), 125))
        self.assertEqual(observed[0][0], self.image)
        self.assertAlmostEqual(self.timeline.timeline_clips[-1]["start_time"], 125 / pps)
        self._add_clip("Battle", 150, name="Distant encounter")
        self.timeline.h_scrollbar.setValue(360)
        self.assertEqual(self.timeline.h_scrollbar.value(), 360)
        self.assertTrue(self._drop("Audio", audio_list.mimeData([audio_list.item(0)]), 150))
        clip = self.timeline.timeline_clips[-1]
        self.assertEqual((clip["track"], clip["path"]), ("Audio", self.audio))
        self.assertAlmostEqual(clip["start_time"], (360 + 150) / pps)
        self.timeline.handle_clip_label_selected(clip["widget"])
        self.assertEqual(self.window.inspector_clip_kind.text(), "Audio Clip")
        self.assertTrue(self.window.inspector_art.renderer().isValid())
        self.assertTrue(self.window.clip_start_time_input_mw.isEnabled())
        self.assertTrue(self.window.clip_duration_input_mw.isEnabled())

    def test_image_selection_preview_and_atomic_time_validation(self):
        clip = self._add_clip("Image", 4.25, path=self.image, duration=5.0)
        QTest.mouseClick(clip["widget"], Qt.MouseButton.LeftButton, pos=QPoint(12, 12))
        self.assertIs(self.timeline.get_selected_clip_data(), clip)
        pixmap = self.window.preview_label.pixmap()
        self.assertFalse(pixmap.isNull())
        self.assertAlmostEqual(pixmap.width() / pixmap.height(), 2.0, delta=0.02)
        self.assertEqual(self.window.preview_label.toolTip(), "Forest Camp.png")
        self.assertEqual(self.window.transport_timecode.text(), "0:04.25")
        self.assertIn("0:04.25", self.window.hover_time_label.text())
        start = self.window.clip_start_time_input_mw
        duration = self.window.clip_duration_input_mw
        self.assertEqual((start.text(), duration.text()), ("0:04.25", "0:05.00"))

        self._edit_field(start, "1:04.75")
        self._edit_field(duration, "8.25")
        self.assertEqual((clip["start_time"], clip["duration"]), (64.75, 8.25))
        self._edit_field(duration, "0:62.50")
        self.assertEqual(duration.text(), "0:08.25")
        self.assertFalse(self.timeline.update_selected_clip_times_from_external("9.00", "invalid"))
        self.assertEqual((clip["start_time"], clip["duration"]), (64.75, 8.25))

        self.timeline.handle_clip_label_selected(None)
        self.assertTrue(duration.isVisible())
        self.assertFalse(duration.isEnabled())
        self.assertEqual(duration.text(), "")

    def _drag(self, widget, start, delta):
        end_global = widget.mapToGlobal(start + delta)
        QTest.mousePress(widget, Qt.MouseButton.LeftButton, pos=start)
        movement = QMouseEvent(
            QEvent.Type.MouseMove, QPointF(start + delta), QPointF(end_global),
            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(widget, movement)
        QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, pos=widget.mapFromGlobal(end_global))

    def test_drag_resizing_snapping_and_cursor_anchored_ruler_zoom(self):
        image = self._add_clip("Image", 4, path=self.image, duration=5)
        neighbor = self._add_clip("Image", 12, path=self.image, duration=8)
        marker = self._add_clip("Battle", 180, name="Distant encounter")
        clip = image["widget"]
        self._drag(clip, QPoint(12, 12), QPoint(86, 0))
        self.assertEqual(clip.geometry().right() + 1, neighbor["widget"].x())
        self.assertAlmostEqual(image["start_time"], 7.0)
        self._drag(clip, QPoint(clip.width() - 2, 12), QPoint(60, 0))
        self.assertAlmostEqual(image["duration"], 7.0)

        scrollbar = self.timeline.h_scrollbar
        scrollbar.setValue(100)
        anchor_x = 190
        old_pps = self.timeline.effective_pixels_per_second()
        anchor_time = (anchor_x + scrollbar.value()) / old_pps
        self._drag(self.timeline.ruler_frame, QPoint(TRACK_LABEL_WIDTH + anchor_x, 15), QPoint(50, 0))
        new_pps = self.timeline.effective_pixels_per_second()
        self.assertGreater(new_pps, old_pps)
        self.assertAlmostEqual((anchor_x + scrollbar.value()) / new_pps, anchor_time, delta=1 / new_pps)
        self.assertEqual(marker["widget"].width(), BATTLE_CLIP_WIDTH)

    def test_battle_marker_width_double_click_and_trigger(self):
        battle = self._add_clip("Battle", 3, name="Courtyard Ambush")
        marker = battle["widget"]
        marker.battleClipDoubleClicked.disconnect(self.timeline._edit_battle_clip_settings)
        edit = QSignalSpy(marker.battleClipDoubleClicked)
        QTest.mouseDClick(marker, Qt.MouseButton.LeftButton, pos=QPoint(12, 12))
        self.assertEqual(len(edit), 1)
        self.assertEqual(edit[0][0]["id"], battle["id"])
        self.assertEqual(self.window.inspector_clip_kind.text(), "Battle Encounter")
        self.assertEqual(self.window.clip_duration_input_mw.text(), "N/A")
        self.assertFalse(self.window.clip_duration_input_mw.isEnabled())
        self.timeline._zoom_level = 2.0
        self.timeline._update_timeline_visuals()
        self.assertEqual(marker.width(), BATTLE_CLIP_WIDTH)
        self.timeline.battleEncounterTriggered.disconnect()
        triggered = QSignalSpy(self.timeline.battleEncounterTriggered)
        self.timeline.start_playback()
        self.timeline.stop_playback()
        self.assertEqual(triggered[0][0]["id"], battle["id"])

    def test_runtime_hidden_marker_and_skip_keep_authored_data(self):
        clip = self._add_clip("Image", 2, path=self.image, duration=18)
        self.timeline.handle_clip_label_selected(clip["widget"])
        runtime_changed = QSignalSpy(self.timeline.dmRuntimeChanged)
        self.timeline.set_dm_runtime_state({
            "clip_overrides": {clip["id"]: {"hidden": True}},
            "skip_ranges": [{"id": "intermission", "start": 1, "end": 5}],
        })
        self.assertIn("Hidden", clip["widget"].toolTip())
        self.assertEqual(clip["widget"].accessibleDescription(), "Hidden")
        self.assertTrue(clip["widget"].isVisible())
        self.timeline.start_playback()
        self.assertAlmostEqual(self.timeline.current_time_seconds, 5.0)
        self.timeline.stop_playback()
        self.assertEqual(clip["start_time"], 2)
        self.assertTrue(clip["enabled"])
        self.timeline.reset_dm_runtime_state()
        self.assertEqual(clip["widget"].accessibleDescription(), "")
        self.assertEqual(len(runtime_changed), 2)

    def test_transport_and_presentation_action_lock(self):
        clip = self._add_clip("Image", 3, path=self.image)
        self.timeline.handle_clip_label_selected(clip["widget"])
        window = self.window
        window.play_button.click()
        self.assertEqual(window.play_button.text(), "Pause")
        window.play_button.click()
        self.assertTrue(self.timeline.is_paused)
        self.assertEqual(window.play_button.text(), "Play")
        self.assertTrue(window.stop_button.isEnabled())
        window.stop_button.click()
        self.assertFalse(self.timeline.is_paused)

        action_signal = QSignalSpy(window.toggle_presentation_action.triggered)
        self.assertTrue(window.presentation_button.shortcut().isEmpty())
        window.presentation_button.click()
        QApplication.processEvents()
        self.assertEqual(len(action_signal), 1)
        self.assertEqual(window.presentation_button.text(), "End Presentation")
        self.assertEqual(window.presentation_button.variant, "destructive")
        self.assertTrue(window.player_view_window.property("_audience_view"))
        self.assertFalse(window.player_view_window.property("_v13_themed"))
        self.assertFalse(window.clip_start_time_input_mw.isEnabled())
        self.assertFalse(window.delete_selected_clip_button.isEnabled())
        self.assertFalse(window.asset_bin.isEnabled())
        self.assertFalse(self.timeline.update_selected_clip_times_from_external("9.00", "2.00"))
        self.timeline.delete_selected_clip()
        self.assertIn(clip, self.timeline.timeline_clips)
        window.presentation_button.click()
        self.assertEqual(len(action_signal), 2)
        self.assertEqual(window.presentation_button.text(), "Start Presentation")
        self.assertEqual(window.presentation_button.variant, "primary")
        self.assertTrue(window.clip_start_time_input_mw.isEnabled())

    def test_delete_clears_selection_before_deferred_deletion_and_blocks_playback(self):
        clip = self._add_clip("Image", 3, path=self.image)
        widget = clip["widget"]
        delete = self.window.delete_selected_clip_button
        self.timeline.handle_clip_label_selected(widget)
        self.assertTrue(delete.isEnabled())
        self.timeline.start_playback()
        self.assertFalse(delete.isEnabled())
        self.assertFalse(self.window.delete_clip_action.isEnabled())
        delete.click()
        self.timeline.delete_selected_clip()
        self.timeline.clip_selection_changed.emit(widget)
        self.assertFalse(delete.isEnabled())
        self.assertIs(self.timeline.get_selected_clip_data(), clip)
        self.timeline.stop_playback(reset_time=False)
        self.assertTrue(delete.isEnabled())

        delete_later = widget.deleteLater

        def before_widget_deletion():
            self.assertIsNone(self.timeline.selected_clip_widget)
            self.assertNotIn("widget", clip)
            self.assertEqual(self.window.inspector_clip_name.text(), "No clip selected")
            delete_later()

        with patch.object(widget, "deleteLater", side_effect=before_widget_deletion) as deferred:
            delete.click()
            deferred.assert_called_once()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertTrue(sip.isdeleted(widget))
        self.timeline.handle_clip_label_selected(None)
        self.assertNotIn(clip, self.timeline.timeline_clips)

    def _assert_scene_on_both_displays(self, path):
        if path:
            self.assertEqual(self.window.preview_label.toolTip(), Path(path).name)
            self.assertFalse(self.window.preview_label.pixmap().isNull())
            self.assertIsNotNone(self.window.player_view_window._current_pixmap)
            expected = QImage(path).pixelColor(0, 0)
            self.assertEqual(self.window.preview_label.pixmap().toImage().pixelColor(0, 0), expected)
            self.assertEqual(self.window.player_view_window._current_pixmap.toImage().pixelColor(0, 0), expected)
        else:
            self.assertTrue(self.window.preview_label.pixmap().isNull())
            self.assertIsNone(self.window.player_view_window._current_pixmap)

    def test_hide_unhide_scenes_while_stopped_and_playing(self):
        fallback = self._add_clip("Image", 1, path=self._image("Fallback.png", "#4b3965"), duration=10)
        current = self._add_clip("Image", 3, path=self.image)
        self.timeline.handle_clip_label_selected(current["widget"])
        self.window._enter_presentation_session()
        for playing in (False, True):
            with self.subTest(playing=playing):
                if playing:
                    self.timeline.start_playback()
                self._assert_scene_on_both_displays(current["path"])
                self.timeline.set_dm_runtime_state({"clip_overrides": {current["id"]: {"hidden": True}}})
                self._assert_scene_on_both_displays(fallback["path"])
                self.timeline.set_dm_runtime_state({"clip_overrides": {
                    current["id"]: {"hidden": True}, fallback["id"]: {"hidden": True},
                }})
                self._assert_scene_on_both_displays(None)
                self.timeline.reset_dm_runtime_state()
                self._assert_scene_on_both_displays(current["path"])

    def test_delete_current_image_refreshes_audience_and_preview(self):
        fallback = self._add_clip("Image", 1, path=self._image("Fallback.png", "#4b3965"), duration=10)
        current = self._add_clip("Image", 3, path=self.image)
        self.timeline.handle_clip_label_selected(current["widget"])
        self.window._enter_presentation_session()
        self._assert_scene_on_both_displays(current["path"])
        # Exercise deletion with a live audience window. The UI normally locks
        # authored edits for the duration of a presentation session.
        self.timeline.set_authored_editing_enabled(True)
        self.timeline.delete_selected_clip()
        self._assert_scene_on_both_displays(fallback["path"])
        self.timeline.handle_clip_label_selected(fallback["widget"])
        self.timeline.delete_selected_clip()
        self._assert_scene_on_both_displays(None)

    def test_accepted_close_stops_playback_sync_and_closes_auxiliary_windows(self):
        self._add_clip("Image", 0, path=self.image, duration=30)
        window = self.window
        window._enter_presentation_session()
        window._open_dm_control_panel()
        self.timeline.start_playback()
        window.player_battle_sync_timer.start()
        window.player_battle_refresh_debounce_timer.start()
        window.timeline_resume_timer.start()
        timers = (self.timeline.playback_timer, window.player_battle_sync_timer,
                  window.player_battle_refresh_debounce_timer, window.timeline_resume_timer)
        self.assertTrue(all(timer.isActive() for timer in timers))
        self.assertTrue(window.player_view_window.isVisible())
        self.assertTrue(window.dm_control_panel.isVisible())
        window.mark_project_as_modified(False)
        self.assertTrue(window.close())
        self.assertFalse(any(timer.isActive() for timer in timers))
        self.assertFalse(self.timeline.is_playing)
        self.assertFalse(window.player_view_window.isVisible())
        self.assertFalse(window.dm_control_panel.isVisible())

    def test_hit_testing_tracks_visual_stack_order(self):
        bottom = self._add_clip("Image", 2, path=self.image, duration=8)
        top = self._add_clip("Image", 3, path=self.image, duration=8)
        lane = self.timeline.image_content_frame
        point = QPoint(108, 12)
        QTest.mouseClick(lane, Qt.MouseButton.LeftButton, pos=point)
        self.assertIs(self.timeline.get_selected_clip_data(), top)
        bottom["widget"].raise_()
        QTest.mouseClick(lane, Qt.MouseButton.LeftButton, pos=point)
        self.assertIs(self.timeline.get_selected_clip_data(), bottom)

    def test_selecting_overlapping_image_clip_previews_selected_clip(self):
        other_image = self._image("Second Camp.png", "#4b3965")
        first = self._add_clip("Image", 4, path=self.image, duration=10)
        second = self._add_clip("Image", 4, path=other_image, duration=5)
        lane = self.timeline.image_content_frame
        exposed_tail = QPoint(first["widget"].x() + first["widget"].width() - 12, 12)
        QTest.mouseClick(lane, Qt.MouseButton.LeftButton, pos=exposed_tail)
        self.assertIs(self.timeline.get_selected_clip_data(), first)
        self.assertEqual(self.window.preview_label.toolTip(), Path(self.image).name)
        self.assertEqual(
            self.window.preview_label.pixmap().toImage().pixelColor(0, 0),
            QImage(self.image).pixelColor(0, 0),
        )
        second_point = QPoint(second["widget"].x() + 12, 12)
        QTest.mouseClick(lane, Qt.MouseButton.LeftButton, pos=second_point)
        self.assertIs(self.timeline.get_selected_clip_data(), second)
        self.assertEqual(self.window.preview_label.toolTip(), Path(other_image).name)
        self.assertEqual(
            self.window.preview_label.pixmap().toImage().pixelColor(0, 0),
            QImage(other_image).pixelColor(0, 0),
        )

    def test_drag_of_partially_scrolled_clip_uses_timeline_coordinates(self):
        clip = self._add_clip("Image", 3, path=self.image, duration=5)
        self._add_clip("Battle", 180)
        scrollbar = self.timeline.h_scrollbar
        scrollbar.setValue(120)
        widget = clip["widget"]
        self.assertEqual(widget.x(), -30)
        pointer = QPoint(42, 12)
        self._drag(widget, pointer, QPoint(24, 0))
        self.assertAlmostEqual(clip["start_time"], 3.8)
        self.assertEqual(clip["duration"], 5)

        start_global = widget.mapToGlobal(pointer)
        QTest.mousePress(widget, Qt.MouseButton.LeftButton, pos=pointer)
        scrollbar.setValue(135)
        end_global = start_global + QPoint(24, 0)
        movement = QMouseEvent(
            QEvent.Type.MouseMove, QPointF(widget.mapFromGlobal(end_global)), QPointF(end_global),
            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(widget, movement)
        QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, pos=widget.mapFromGlobal(end_global))
        self.assertAlmostEqual(clip["start_time"], 5.1)

    def test_dragging_partially_visible_right_clip_and_scroll_before_release(self):
        clip = self._add_clip("Image", 30, path=self.image, duration=15)
        self._add_clip("Battle", 180)
        scrollbar = self.timeline.h_scrollbar
        scrollbar.setValue(0)
        widget = clip["widget"]
        # Ensure clip extends past the right edge of the viewport before dragging right.
        self.assertGreater(widget.x() + widget.width(), widget.parentWidget().width())
        pointer = QPoint(12, 12)
        self._drag(widget, pointer, QPoint(24, 0))
        self.assertAlmostEqual(clip["start_time"], 30.8, places=2)

        # Scrolling between the final mouseMove and mouseRelease must preserve the pending drag.
        start_global = widget.mapToGlobal(pointer)
        QTest.mousePress(widget, Qt.MouseButton.LeftButton, pos=pointer)
        end_global = start_global + QPoint(24, 0)
        movement = QMouseEvent(
            QEvent.Type.MouseMove, QPointF(widget.mapFromGlobal(end_global)), QPointF(end_global),
            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(widget, movement)
        scrollbar.setValue(60)
        QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, pos=widget.mapFromGlobal(end_global))
        self.assertAlmostEqual(clip["start_time"], 31.6, places=2)

    def test_precise_inspector_edits_and_no_op_dirty_state(self):
        clip = self._add_clip("Image", 4, path=self.image)
        self.timeline.handle_clip_label_selected(clip["widget"])
        self.window.mark_project_as_modified(False)
        start = self.window.clip_start_time_input_mw
        self._edit_field(start, "4.00")
        self.assertFalse(self.window.project_modified)
        self._edit_field(start, "4.10")
        self.assertEqual(clip["start_time"], 4.10)
        self.assertTrue(self.window.project_modified)

        audio = self._add_clip("Audio", 12, path=self.audio)
        self.timeline.handle_clip_label_selected(audio["widget"])
        duration = self.window.clip_duration_input_mw
        self.assertTrue(duration.isEnabled())
        self._edit_field(duration, "7.13")
        self.assertEqual(audio["duration"], 7.13)

    def test_delayed_tick_crosses_battle_markers_outside_skip_ranges(self):
        skipped = self._add_clip("Battle", 3, name="Skipped")
        next_battle = self._add_clip("Battle", 3.07, name="Approaching")
        self.timeline.battleEncounterTriggered.disconnect()
        triggered = QSignalSpy(self.timeline.battleEncounterTriggered)
        for ranges, expected in (([], skipped), ([{"start": 3, "end": 3.05}], next_battle)):
            with self.subTest(skip_ranges=ranges):
                self.timeline.set_dm_runtime_state({"skip_ranges": ranges})
                self.timeline.current_time_seconds = 2.99
                with patch("ui.timeline_editor.time.monotonic", side_effect=[10.0, 10.11]):
                    self.timeline.start_playback()
                    count = len(triggered)
                    self.timeline.update_playback()
                self.assertEqual(len(triggered), count + 1)
                self.assertEqual(triggered[count][0]["id"], expected["id"])
                self.assertEqual(self.timeline.current_time_seconds, expected["start_time"])
                self.timeline.stop_playback()

    def test_colocated_battle_markers_resume_without_retrigger_loop(self):
        first = self._add_clip("Battle", 3, name="First")
        second = self._add_clip("Battle", 3, name="Second")
        self._add_clip("Image", 5, path=self.image, duration=5)
        self.timeline.battleEncounterTriggered.disconnect()
        triggered = QSignalSpy(self.timeline.battleEncounterTriggered)

        self.timeline.current_time_seconds = 3.0
        self.timeline.start_playback()
        self.assertEqual(len(triggered), 1)
        first_uid = triggered[0][0]["id"]
        self.assertIn(first_uid, {first["id"], second["id"]})

        # First battle finishes and timeline resumes at 3.0s -> second battle fires.
        self.timeline.just_finished_battle_clip_uid = first_uid
        self.timeline.stop_playback(reset_time=False)
        self.timeline.start_playback()
        self.assertEqual(len(triggered), 2)
        second_uid = triggered[1][0]["id"]
        self.assertEqual({first_uid, second_uid}, {first["id"], second["id"]})

        # Second battle finishes and timeline resumes at 3.0s -> neither fires again.
        self.timeline.just_finished_battle_clip_uid = second_uid
        self.timeline.stop_playback(reset_time=False)
        self.timeline.start_playback()
        self.assertEqual(len(triggered), 2)
        self.assertTrue(self.timeline.is_playing)

        # Pause, seek via keyboard arrow to a marker, and resume -> marker fires fresh.
        self.timeline.pause_playback()
        self.timeline.setFocus(Qt.FocusReason.TabFocusReason)
        QTest.keyClick(self.timeline, Qt.Key.Key_Right)
        self.timeline.resume_playback()
        self.assertEqual(len(triggered), 3)
        self.timeline.stop_playback()

        # Clicking a marker during the battle auto-resume window clears just_finished_battle_clip_uid.
        self.timeline.just_finished_battle_clip_uid = first["id"]
        lane = self.timeline.battle_content_frame
        QTest.mouseClick(lane, Qt.MouseButton.LeftButton, pos=QPoint(first["widget"].x() + 10, 12))
        self.assertIsNone(self.timeline.just_finished_battle_clip_uid)
        self.timeline.start_playback()
        self.assertEqual(len(triggered), 4)
        self.timeline.stop_playback()

    def test_keyboard_seek_while_paused_restores_playback_image_on_resume(self):
        other_image = self._image("Second Camp.png", "#4b3965")
        first = self._add_clip("Image", 4, path=self.image, duration=10)
        second = self._add_clip("Image", 4, path=other_image, duration=5)
        self.window._enter_presentation_session()
        self.timeline.current_time_seconds = 4.0
        self.timeline.start_playback()
        self._assert_scene_on_both_displays(second["path"])

        self.timeline.pause_playback()
        self.timeline.setFocus(Qt.FocusReason.TabFocusReason)
        QTest.keyClick(self.timeline, Qt.Key.Key_Right)
        self.assertIs(self.timeline.get_selected_clip_data(), first)
        self._assert_scene_on_both_displays(first["path"])

        self.timeline.resume_playback()
        self._assert_scene_on_both_displays(second["path"])
        self.timeline.stop_playback()

    def test_skip_range_end_boundary_triggers_battle_on_start_and_resume(self):
        battle = self._add_clip("Battle", 4, name="Gate Ambush")
        self._add_clip("Image", 5, path=self.image, duration=5)
        self.timeline.battleEncounterTriggered.disconnect()
        triggered = QSignalSpy(self.timeline.battleEncounterTriggered)
        self.timeline.set_dm_runtime_state({"skip_ranges": [{"id": "s1", "start": 3.0, "end": 4.0}]})

        # Start playback inside [3.0, 4.0) -> lands at 4.0 and triggers battle.
        self.timeline.current_time_seconds = 3.0
        self.timeline.start_playback()
        self.assertEqual(len(triggered), 1)
        self.assertEqual(triggered[0][0]["id"], battle["id"])
        self.assertAlmostEqual(self.timeline.current_time_seconds, 4.0)
        self.timeline.stop_playback()

        # Pause at 3.0, apply skip range [3.0, 4.0), then resume -> lands at 4.0 and triggers battle.
        self.timeline.set_dm_runtime_state({"skip_ranges": []})
        self.timeline.current_time_seconds = 3.0
        self.timeline.start_playback()
        self.timeline.pause_playback()
        self.timeline.set_dm_runtime_state({"skip_ranges": [{"id": "s1", "start": 3.0, "end": 4.0}]})
        self.timeline.resume_playback()
        self.assertEqual(len(triggered), 2)
        self.assertEqual(triggered[1][0]["id"], battle["id"])
        self.assertAlmostEqual(self.timeline.current_time_seconds, 4.0)
        self.timeline.stop_playback()

    def test_disabled_clip_remains_reachable_outside_playback_range(self):
        self._add_clip("Image", 1, path=self.image, duration=2)
        distant = self._add_clip("Battle", 180, enabled=False)
        self.assertEqual(self.timeline.get_timeline_end_time(), 3)
        scrollbar = self.timeline.h_scrollbar
        scrollbar.setValue(scrollbar.maximum())
        widget = distant["widget"]
        self.assertTrue(scrollbar.isVisible())
        self.assertGreaterEqual(widget.x(), 0)
        self.assertLessEqual(widget.geometry().right(), widget.parentWidget().rect().right())

    def test_keyboard_selection_and_encounter_edit_from_timeline_and_inspector(self):
        battle = self._add_clip("Battle", 3, name="Ambush")
        image = self._add_clip("Image", 3, path=self.image)
        marker = battle["widget"]
        marker.battleClipDoubleClicked.disconnect(self.timeline._edit_battle_clip_settings)
        edit = QSignalSpy(marker.battleClipDoubleClicked)
        self.timeline.setFocus(Qt.FocusReason.TabFocusReason)
        self.assertIs(QApplication.focusWidget(), self.timeline)
        QTest.keyClick(self.timeline, Qt.Key.Key_Right)
        self.assertIs(self.timeline.get_selected_clip_data(), image)
        QTest.keyClick(self.timeline, Qt.Key.Key_Right)
        self.assertIs(self.timeline.get_selected_clip_data(), battle)
        QTest.keyClick(self.timeline, Qt.Key.Key_Return)
        button = self.window.edit_encounter_button
        self.assertTrue(button.isVisible())
        button.setFocus(Qt.FocusReason.TabFocusReason)
        self.assertIs(QApplication.focusWidget(), button)
        QTest.keyClick(button, Qt.Key.Key_Space)
        self.assertEqual([item[0]["id"] for item in edit], [battle["id"], battle["id"]])
        QTest.keyClick(self.timeline, Qt.Key.Key_Delete)
        self.assertIsNone(self.timeline.get_selected_clip_data())
        self.assertFalse(button.isVisible())

    def test_thumbnail_caption_wraps_emoji_on_qt_character_boundary(self):
        filename = "Camp 🏕 Scout.png"
        font = self.assets.image_list_widget.font()
        layout = QTextLayout(filename, font)
        layout.beginLayout()
        first = layout.createLine()
        first.setNumColumns(8)
        layout.endLayout()
        self.assertEqual(first.textLength(), 8)
        split = _utf16_index_to_python(filename, first.textLength())
        self.assertEqual(filename[:split], "Camp 🏕 ")
        self.assertEqual(filename[split:], "Scout.png")
        self._import_assets(self._image(filename))
        self.assertFalse(self.assets.image_list_widget.grab().isNull())

    def test_legacy_campaign_copy_saves_and_reopens_through_file_actions(self):
        seed = self.folder / "legacy.dcp"
        seed.write_text(json.dumps({
            "version": "1.2",
            "assets": {"images": [self.image], "audio": [self.audio], "tokens": [self.token]},
            "timeline": [{"track": "Image", "path": self.image, "start_time": 4.25, "duration": 5.5}],
            "token_profiles": {},
        }), encoding="utf-8")
        campaign = self.folder / "copy.dcp"
        copyfile(seed, campaign)
        with patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(str(campaign), "")):
            self.window.load_project()
        self.timeline.handle_clip_label_selected(self.timeline.timeline_clips[0]["widget"])
        self._edit_field(self.window.clip_duration_input_mw, "7.25")
        self.assertTrue(self.window.project_modified)
        self.assertTrue(self.window.save_project())
        self.assertFalse(self.window.project_modified)
        self.assertEqual(self.window.workbench_title.text(), campaign.stem)

        self.window.new_project()
        with patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(str(campaign), "")):
            self.window.load_project()
        self.assertEqual(self.timeline.timeline_clips[0]["duration"], 7.25)
        self.assertEqual(Path(self.assets.get_image_asset_paths()[0]).name, "Forest Camp.png")
        self.assertEqual(Path(self.assets.get_token_asset_paths()[0]).name, "Scout (token).png")
        self.assertFalse(self.window.project_modified)
        self.assertEqual(json.loads(seed.read_text())["timeline"][0]["duration"], 5.5)

    def test_reduced_decoration_menu_action_persists_and_hides_inspector_art(self):
        from ui.main_window import REDUCED_DECORATION_SETTINGS_KEY
        from ui.theme import set_reduced_decoration
        from ui.theme.textures import reduced_decoration

        self.addCleanup(set_reduced_decoration, False)
        clip = self.timeline.add_clip_from_data(
            {"track": "Image", "path": self.image, "start_time": 1.0, "duration": 4.0}
        )
        self.timeline.handle_clip_label_selected(clip["widget"])
        self.assertFalse(self.window.reduced_decoration_action.isChecked())
        self.assertTrue(self.window.inspector_art.isVisible())

        self.window.reduced_decoration_action.setChecked(True)
        self.assertTrue(reduced_decoration(self.window))
        self.assertTrue(self.settings.value(REDUCED_DECORATION_SETTINGS_KEY, False, type=bool))
        self.assertFalse(self.window.inspector_art.isVisible())

        # Reopening MainWindow restores the persisted Reduced Decoration preference.
        set_reduced_decoration(False)
        reopened = MainWindow()
        self.addCleanup(reopened.close)
        self.assertTrue(reopened.reduced_decoration_action.isChecked())
        self.assertTrue(reduced_decoration(reopened))

        reopened.reduced_decoration_action.setChecked(False)
        self.assertFalse(reduced_decoration(reopened))
        self.assertFalse(self.settings.value(REDUCED_DECORATION_SETTINGS_KEY, True, type=bool))
