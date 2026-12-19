"""Regression tests for the M4 Encounter Setup authoring workflow."""

from copy import deepcopy
import json
import os
from pathlib import Path
from shutil import rmtree
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from PyQt6.QtCore import (
    QByteArray, QCoreApplication, QEvent, QMimeData, QPoint, QPointF, QSettings, Qt, QTimer, QUrl,
)
from PyQt6.QtGui import QColor, QDragEnterEvent, QDragMoveEvent, QDropEvent, QImage, QPixmap, QWheelEvent
from PyQt6.QtTest import QSignalSpy, QTest
from PyQt6.QtWidgets import (
    QApplication, QDialog, QLabel, QLineEdit, QListWidget, QScrollArea, QStyle,
    QStyleOptionComboBox, QToolButton,
)

from core.project_io import load_project_file, save_project_package
from ui.asset_bin import AssetBinWidget, ASSET_PATH_MIME_TYPE
from ui.encounter_setup_dialog import EncounterSetupDialog, FOG_MODE_ALL, MapPreviewLabel
from ui.main_window import MainWindow
from ui.theme import EnamelButton, ForestBaizeTray, StyledMenu, WalnutFrame
from ui.theme.tokens import contrast_ratio
from ui.theme.volume_dial import VolumeDial
from ui.token_profile_editor_dialog import TokenProfileEditorDialog


class EncounterSetupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = TemporaryDirectory(prefix="dnd-encounter-test-")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.settings = QSettings(str(self.folder / "settings.ini"), QSettings.Format.IniFormat)
        for target in ("ui.window_geometry._settings", "ui.main_window.QSettings"):
            fixture = patch(target, return_value=self.settings)
            fixture.start()
            self.addCleanup(fixture.stop)
        self.dojo = self.image("Dojo.png")
        self.forest = self.image("Forest Camp with a long map filename for narrow controls.png")
        self.ruins = self.image("Hilltop Ruins.png")
        self.token = self.image("Scout (token).png")
        self.new_token = self.image("Guard (token).png")
        self.track = self.file("Last Stand with a deliberately long duplicated track display title.mp3")
        self.browsed_track = self.file("Battle.flac")
        self.assets = AssetBinWidget()
        self.addCleanup(self.dispose, self.assets)
        self.assets.load_assets_from_data({
            "images": [self.dojo, self.forest, self.ruins],
            "tokens": [self.token], "audio": [self.track],
        })
        self.profiles = {self.token: {"name": "Scout", "footprint_w": 2, "footprint_h": 2}}

    def file(self, name):
        path = self.folder / name
        path.touch()
        path.chmod(0o400)
        return str(path)

    def image(self, name, color="#43694c"):
        path = self.folder / name
        image = QImage(600, 400, QImage.Format.Format_RGB32)
        image.fill(QColor(color))
        self.assertTrue(image.save(str(path)))
        path.chmod(0o400)
        return str(path)

    def dispose(self, widget):
        widget.close()
        widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def dialog(self, settings=None):
        dialog = EncounterSetupDialog([self.token], self.assets, self.profiles, settings)
        self.addCleanup(self.dispose, dialog)
        dialog.resize(1200, 850)
        dialog.show()
        QTest.qWait(20)
        return dialog

    def stages(self, count):
        return [{"id": f"stable-{index}", "name": f"Stage {index + 1}", "map_path": self.forest}
                for index in range(count)]

    def mime(self, path, use_url=False):
        mime = QMimeData()
        if use_url:
            mime.setUrls([QUrl.fromLocalFile(path)])
        else:
            mime.setData(ASSET_PATH_MIME_TYPE, QByteArray(path.encode("utf-8")))
        return mime

    def drop(self, target, mime, position=None):
        position = position or target.rect().center()
        enter = QDragEnterEvent(position, Qt.DropAction.CopyAction, mime,
                                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        event = QDropEvent(QPointF(position), Qt.DropAction.CopyAction, mime,
                           Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(target, enter)
        QApplication.sendEvent(target, event)
        self.assertTrue(enter.isAccepted())
        self.assertTrue(event.isAccepted())

    def in_modal(self, trigger, action):
        errors = []

        def interact():
            popup = QApplication.activeModalWidget()
            try:
                self.assertIsInstance(popup, QDialog)
                action(popup)
            except BaseException as error:
                errors.append(error)
            finally:
                if popup is not None and popup.isVisible():
                    popup.reject()

        QTimer.singleShot(30, interact)
        trigger()
        if errors:
            raise errors[0]

    def test_stage_tabs_and_inspector_fit_one_three_and_twelve_stages(self):
        for count in (1, 3, 12):
            with self.subTest(count=count):
                stages = self.stages(count)
                dialog = self.dialog({"map_tiers": stages, "battle_music_path": self.track})
                self.assertEqual((dialog.width(), dialog.height()), (1200, 850))
                self.assertEqual(dialog._stage_tabs.count(), count)
                self.assertIs(dialog._map_drop_field.parentWidget(), dialog._browse_map_button.parentWidget())
                self.assertLess(dialog._map_drop_field.geometry().right(), dialog._browse_map_button.x())
                self.assertEqual(dialog._browse_map_button.x(), dialog._manage_stages_button.x())
                self.assertTrue(dialog.property("_v13_themed"))
                inspector = dialog._inspector_scroll.widget()
                self.assertEqual([label.text() for label in inspector.findChildren(QLabel, "encounterSectionTitle")],
                                 ["Map & Stages", "Grid Settings", "Fog & Terrain", "Battle Music"])
                self.assertIsInstance(dialog._preview_label.parentWidget(), WalnutFrame)
                self.assertTrue(dialog._token_asset_list.dragEnabled())
                self.assertTrue(dialog._map_asset_list.dragEnabled())
                tray = dialog._map_asset_list
                self.assertEqual(tray.verticalScrollBar().maximum(), 0)
                self.assertTrue(all(tray.viewport().rect().contains(tray.visualItemRect(tray.item(i)).center())
                                    for i in range(tray.count())))
                self.assertGreaterEqual(len(dialog.findChildren(ForestBaizeTray)), 2)
                for scroll in dialog.findChildren(QScrollArea) + [dialog._token_asset_list, dialog._map_asset_list]:
                    self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)
                self.assertEqual(dialog._inspector_scroll.verticalScrollBar().maximum(), 0)
                self.assertEqual(dialog._stage_overflow_button.text(), f"Stages ({count})")
                dialog._stage_switcher.setCurrentIndex(count - 1)
                self.assertEqual(dialog._stage_tabs.currentIndex(), count - 1)
                self.assertEqual(dialog.get_settings()["active_tier_id"], stages[-1]["id"])
                option = QStyleOptionComboBox()
                dialog._stage_switcher.initStyleOption(option)
                edit = dialog._stage_switcher.style().subControlRect(
                    QStyle.ComplexControl.CC_ComboBox, option, QStyle.SubControl.SC_ComboBoxEditField,
                    dialog._stage_switcher,
                )
                self.assertLessEqual(dialog._stage_switcher.fontMetrics().horizontalAdvance(option.currentText),
                                     edit.width())
                if count == 12:
                    self.assertTrue(any(button.isVisible() for button in dialog._stage_tabs.findChildren(QToolButton)))
                    self.assertTrue(dialog._stage_tabs.rect().contains(dialog._stage_tabs.tabRect(11).center()))
                if count > 1:
                    QTest.keyClick(dialog._stage_tabs, Qt.Key.Key_Left)
                    self.assertEqual(dialog.get_settings()["active_tier_id"], stages[-2]["id"])
                    QTest.keyClick(dialog._stage_tabs, Qt.Key.Key_Space)
                    QTest.keyClick(dialog._stage_tabs, Qt.Key.Key_Return)
                    self.assertTrue(dialog.isVisible())
                dialog.resize(dialog.minimumSize())
                QTest.qWait(10)
                self.assertEqual(dialog._inspector_scroll.horizontalScrollBar().maximum(), 0)
                self.assertTrue(dialog.rect().contains(dialog._save_button.mapTo(dialog, QPoint())))
                self.assertLess(dialog._stage_tabs.geometry().bottom(), dialog._preview_zoom_fit_button.y())
                for button in (dialog._preview_zoom_in_button, dialog._preview_zoom_out_button):
                    self.assertLessEqual(button.width(), button.sizeHint().width() + 2)
                self.assertGreaterEqual(dialog._preview_label.height(), 190)
                self.assertLess(dialog._save_button.mapTo(dialog, QPoint()).y(),
                                dialog._preview_label.mapTo(dialog, QPoint()).y())
                dialog.hide()

    def test_stage_manager_add_remove_reorder_by_id_and_edit_maps(self):
        dialog = self.dialog({"map_tiers": self.stages(1)})

        def manage(popup):
            self.assertTrue(popup.property("_v13_themed"))
            self.assertFalse(dialog._stage_remove_button.isEnabled())
            dialog._stage_add_button.click()
            added = dialog.get_settings()["active_tier_id"]
            self.assertNotEqual(added, "stable-0")
            field = dialog._tier_row_widgets[added]
            drops, selected = QSignalSpy(field.mapDropped), QSignalSpy(field.selected)
            self.drop(field, self.mime(self.dojo, use_url=True))
            QTest.keyClick(field, Qt.Key.Key_Return)
            self.assertEqual(list(drops), [[self.dojo]])
            self.assertEqual(len(selected), 1)
            dialog._stage_up_button.click()
            updated = dialog.get_settings()
            self.assertEqual(updated["map_tiers"][0]["id"], added)
            self.assertEqual(updated["map_path"], self.dojo)
            dialog._stage_remove_button.click()
            self.assertEqual(dialog.get_settings()["active_tier_id"], "stable-0")
            for _ in range(11):
                dialog._stage_add_button.click()
            self.assertFalse(dialog._stage_add_button.isEnabled())
            self.assertEqual(len(dialog._tier_row_widgets), 12)
            self.assertEqual(dialog._manager_scroll.horizontalScrollBar().maximum(), 0)
            restored_field = dialog._tier_row_widgets["stable-0"]
            self.drop(restored_field, self.mime(self.ruins))
            self.assertEqual(dialog.get_settings()["map_path"], self.ruins)
            popup.accept()

        self.in_modal(dialog._manage_stages_button.click, manage)
        self.assertEqual(dialog._stage_tabs.count(), 12)
        self.assertEqual(dialog.get_settings()["active_tier_id"], "stable-0")

    def test_legacy_hydration_owns_draft_and_restores_geometry(self):
        settings = {"name": "Ambush", "map_path": self.forest, "grid_size": 90,
                    "tokens": [{"path": self.token, "grid_x": 1, "grid_y": 2}]}
        original = deepcopy(settings)
        dialog = self.dialog(settings)
        updated = dialog.get_settings()
        self.assertEqual(dialog.windowTitle(), "Encounter Setup — Ambush")
        self.assertEqual(updated["active_tier_id"], updated["map_tiers"][0]["id"])
        self.assertEqual(updated["map_tiers"][0]["map_path"], self.forest)
        self.assertEqual(updated["map_tiers"][0]["grid_size"], 90)
        self.assertEqual(updated["map_tiers"][0]["tokens"][0]["grid_y"], 2)
        dialog.resize(1100, 820)
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        self.assertEqual(settings, original)
        self.assertEqual(self.settings.value("window_size/encounter_setup").width(), 1100)
        restored = EncounterSetupDialog([], initial_settings=settings)
        self.addCleanup(self.dispose, restored)
        self.assertEqual(restored.width(), 1100)

    def test_stage_manager_return_commits_name_without_opening_map_picker(self):
        dialog = self.dialog({"map_tiers": self.stages(12)})

        def rename(popup):
            fields = popup.findChildren(QLineEdit)
            field = next(field for field in fields if field.accessibleName() == "Stage 12 name")
            field.setFocus()
            field.selectAll()
            QTest.keyClicks(field, "Ambush Courtyard")
            QTest.keyClick(field, Qt.Key.Key_Return)
            self.assertTrue(popup.isVisible())
            self.assertEqual(dialog.get_settings()["map_tiers"][11]["name"], "Ambush Courtyard")
            numbers = [label for label in popup.findChildren(QLabel)
                       if label.text() in ("01", "12")]
            self.assertEqual(len(numbers), 2)
            self.assertEqual(numbers[0].width(), numbers[1].width())
            self.assertEqual(numbers[0].mapTo(popup, QPoint()).x(),
                             numbers[1].mapTo(popup, QPoint()).x())

        with patch("ui.encounter_setup_dialog.QFileDialog.getOpenFileName", return_value=("", "")) as browse:
            self.in_modal(dialog._manage_stages_button.click, rename)
        browse.assert_not_called()

    def test_custom_stage_names_survive_shared_map_and_appear_in_switcher(self):
        stages = self.stages(4)
        names = ("Ambush Courtyard", "Flooded Hall", "Vault Entrance")
        for stage, name in zip(stages, names):
            stage["name"] = name
        dialog = self.dialog({"map_tiers": stages})
        for index, name in enumerate(names):
            expected = f"Stage {index + 1} · {name}"
            dialog._stage_switcher.setCurrentIndex(index)
            self.assertEqual(dialog._stage_tabs.tabText(index), expected)
            self.assertEqual(dialog._stage_switcher.currentText(), expected)
            self.assertIn(Path(self.forest).name, dialog._stage_tabs.tabToolTip(index))
            self.assertIn(Path(self.forest).name, dialog._stage_switcher.toolTip())
        self.assertEqual(dialog._stage_switcher.itemText(3), f"Stage 4 · {Path(self.forest).stem}")
        dialog._stage_switcher.setCurrentIndex(3)
        dialog._move_stage(-1)
        self.assertEqual(dialog._stage_tabs.tabText(2), f"Stage 3 · {Path(self.forest).stem}")
        self.assertEqual(dialog._stage_tabs.tabText(3), "Stage 4 · Vault Entrance")

        # Renaming Stage 2 to "Stage 1" and moving it first & back preserves the custom name.
        reordered = self.dialog({"map_tiers": self.stages(2)})
        def rename_and_reorder(popup):
            fields = popup.findChildren(QLineEdit)
            field = next(f for f in fields if f.accessibleName() == "Stage 2 name")
            field.setFocus()
            field.selectAll()
            QTest.keyClicks(field, "Stage 1")
            QTest.keyClick(field, Qt.Key.Key_Return)
            reordered._select_tier("stable-1")
            reordered._move_stage(-1)
            self.assertEqual(reordered._stage_tabs.tabText(0), "Stage 1")
            self.assertEqual(reordered._stage_switcher.itemText(0), "Stage 1")
            reordered._move_stage(1)
            self.assertEqual(reordered.get_settings()["map_tiers"][1]["name"], "Stage 1")
            self.assertEqual(reordered._stage_tabs.tabText(1), "Stage 2 · Stage 1")
            reordered._move_stage(-1)
            popup.accept()

        self.in_modal(reordered._manage_stages_button.click, rename_and_reorder)
        saved_custom = reordered.get_settings()
        reopened_custom = self.dialog(saved_custom)
        self.assertEqual(reopened_custom._stage_tabs.tabText(0), "Stage 1")
        self.assertEqual(reopened_custom._stage_switcher.itemText(0), "Stage 1")
        reopened_custom._select_tier("stable-1")
        reopened_custom._move_stage(1)
        self.assertEqual(reopened_custom.get_settings()["map_tiers"][1]["name"], "Stage 1")
        self.assertEqual(reopened_custom._stage_tabs.tabText(1), "Stage 2 · Stage 1")

    def test_package_restores_browsed_stage_maps_and_nested_token_assets(self):
        images = {}
        for name, color in (("External courtyard.png", "#43694c"),
                            ("External cellar.png", "#4b3965"),
                            ("Cellar scout (token).png", "#9c623b"),
                            ("Cellar scout skin.png", "#365e9b")):
            images[self.image(name, color)] = QColor(color)
        courtyard, cellar, token, skin = images
        tiers = self.stages(2)
        tiers[1]["tokens"] = [{"path": token, "skin_path": skin, "grid_x": 1, "grid_y": 1}]
        dialog = self.dialog({"map_tiers": tiers})
        for index, path in enumerate((courtyard, cellar)):
            dialog._stage_switcher.setCurrentIndex(index)
            with patch("ui.encounter_setup_dialog.QFileDialog.getOpenFileName", return_value=(path, "")):
                dialog._browse_map_button.click()

        package = self.folder / "staged.dcp"
        setup = dialog.get_settings()
        runtime_stages = deepcopy(setup["map_tiers"])
        runtime_skin = self.image("Session skin.png", "#978450")
        images[runtime_skin] = QColor("#978450")
        runtime_stages[1]["tokens"][0]["skin_path"] = runtime_skin
        save_project_package(str(package), {
            "timeline": [{"id": "battle", "track": "Battle", **setup}],
            "encounter_runtime": {"battle": {"map_tiers": runtime_stages}},
        })
        for source in images:
            # Keep fixtures read-only through packaging. Windows requires write
            # permission to delete them for the independent restore check.
            Path(source).chmod(0o600)
            Path(source).unlink()

        loaded = load_project_file(str(package))
        self.assertIsNotNone(loaded.extracted_dir)
        self.addCleanup(rmtree, loaded.extracted_dir)
        clip = loaded.project_data["timeline"][0]
        first_stage, second_stage = clip["map_tiers"]
        cellar_token = second_stage["tokens"][0]
        restored_runtime = loaded.project_data["encounter_runtime"]["battle"]["map_tiers"]
        self.assertEqual(restored_runtime[1]["map_path"], second_stage["map_path"])
        self.assertEqual(clip["map_path"], first_stage["map_path"])
        for path, source in ((first_stage["map_path"], courtyard), (second_stage["map_path"], cellar),
                             (cellar_token["path"], token), (cellar_token["skin_path"], skin),
                             (restored_runtime[1]["tokens"][0]["skin_path"], runtime_skin)):
            with self.subTest(source=source):
                self.assertTrue(Path(path).is_relative_to(loaded.extracted_dir))
                self.assertTrue(Path(path).is_file())
                image = QImage(path)
                self.assertFalse(image.isNull())
                self.assertEqual(image.pixelColor(20, 20), images[source])

    def test_single_map_package_and_legacy_json_remain_readable(self):
        clip = {
            "track": "Battle", "map_path": self.dojo, "battle_music_path": self.track,
            "tokens": [{"path": self.token, "grid_x": 1, "grid_y": 2}],
        }
        project = {"version": "1.4", "timeline": [clip]}
        legacy = self.folder / "legacy.dcp"
        legacy.write_text(json.dumps(project), encoding="utf-8")
        loaded_legacy = load_project_file(str(legacy))
        self.assertIsNone(loaded_legacy.extracted_dir)
        self.assertEqual(loaded_legacy.project_data, project)

        package = self.folder / "single-stage.dcp"
        save_project_package(str(package), project)
        loaded_package = load_project_file(str(package))
        self.assertIsNotNone(loaded_package.extracted_dir)
        self.addCleanup(rmtree, loaded_package.extracted_dir)
        packaged_clip = loaded_package.project_data["timeline"][0]
        self.assertNotIn("map_tiers", packaged_clip)
        for path in (packaged_clip["map_path"], packaged_clip["battle_music_path"],
                     packaged_clip["tokens"][0]["path"]):
            self.assertTrue(Path(path).is_relative_to(loaded_package.extracted_dir))
            self.assertTrue(Path(path).is_file())
        self.assertEqual(QImage(packaged_clip["map_path"]).pixelColor(20, 20), QColor("#43694c"))

    def test_map_browse_tray_and_both_drop_formats_across_targets(self):
        dialog = self.dialog({"map_tiers": self.stages(3)})
        drop_field = dialog._map_drop_field
        drops = QSignalSpy(drop_field.mapDropped)
        self.drop(drop_field, self.mime(self.dojo))
        self.drop(drop_field, self.mime(self.ruins, use_url=True))
        self.assertEqual(list(drops), [[self.dojo], [self.ruins]])
        self.drop(dialog._preview_label, self.mime(self.dojo, use_url=True))
        self.drop(dialog._preview_label, self.mime(self.forest))
        self.drop(dialog._stage_tabs, self.mime(self.ruins), dialog._stage_tabs.tabRect(1).center())
        self.assertEqual(dialog.get_settings()["active_tier_id"], "stable-1")
        self.assertEqual(dialog.get_settings()["map_tiers"][1]["map_path"], self.ruins)
        with patch("ui.encounter_setup_dialog.QFileDialog.getOpenFileName", return_value=(self.dojo, "")):
            dialog._browse_map_button.click()
        tray = dialog._map_asset_list
        item = tray.item(1)
        self.assertEqual(tray.currentItem().data(Qt.ItemDataRole.UserRole), self.dojo)
        QTest.mouseClick(tray.viewport(), Qt.MouseButton.LeftButton, pos=tray.visualItemRect(item).center())
        self.assertEqual(dialog.get_settings()["map_tiers"][1]["map_path"], self.forest)
        self.assertEqual(tray.currentItem(), item)

    def test_grid_zoom_drops_and_footprint_removal(self):
        dialog = self.dialog({"map_path": self.forest})
        preview = dialog._preview_label
        grid = dialog._grid_size_spinbox
        grid.setValue(1)
        self.assertEqual(grid.value(), 10)
        grid.setValue(666)
        self.assertEqual(grid.value(), 500)
        for spin in (dialog._grid_offset_x_spinbox, dialog._grid_offset_y_spinbox):
            spin.setValue(-555)
            self.assertEqual(spin.value(), -500)
            spin.setValue(555)
            self.assertEqual(spin.value(), 500)
            spin.setValue(0)
        grid.setValue(50)
        zoom = QSignalSpy(preview.zoomChanged)
        dialog._preview_zoom_in_button.click()
        dialog._preview_zoom_in_button.click()
        dialog._preview_zoom_out_button.click()
        self.assertAlmostEqual(preview.getZoomLevel(), 1.15)
        dialog._preview_zoom_fit_button.click()
        self.assertEqual(list(zoom)[-1], [1.0])
        self.assertEqual(dialog._preview_zoom_label.text(), "100%")

        placed, removed = QSignalSpy(preview.tokenPlaced), QSignalSpy(preview.tokenRemoved)

        def token_drop(x, y):
            cell = preview._get_rect_for_grid_cell(x, y).center()
            mime = self.mime(self.token)
            event = QDropEvent(QPointF(cell), Qt.DropAction.CopyAction, mime,
                               Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            with patch.object(QDropEvent, "source", return_value=dialog._token_asset_list):
                preview.dropEvent(event)
            return event.isAccepted()

        self.assertTrue(token_drop(2, 2))
        self.assertFalse(token_drop(3, 3))
        self.assertFalse(token_drop(11, 7))
        self.assertEqual(list(placed), [[self.token, 2, 2]])
        QTest.mouseClick(preview, Qt.MouseButton.LeftButton, pos=preview._get_rect_for_grid_cell(3, 3).center())
        self.assertEqual(list(removed), [[2, 2]])
        self.assertEqual(dialog.get_settings()["tokens"], [])

    def test_armed_token_click_on_occupied_cell_preserves_existing_token(self):
        dialog = self.dialog({"map_path": self.forest})
        preview = dialog._preview_label
        self.drop(preview, self.mime(self.token), preview._get_rect_for_grid_cell(2, 2).center())
        original = dialog.get_settings()["tokens"]
        tray = dialog._token_asset_list
        tray_pos = tray.visualItemRect(tray.item(0)).center()
        QTest.mouseClick(tray.viewport(), Qt.MouseButton.LeftButton, pos=tray_pos)
        QTest.mouseDClick(tray.viewport(), Qt.MouseButton.LeftButton, pos=tray_pos)
        placed, removed = QSignalSpy(preview.tokenPlaced), QSignalSpy(preview.tokenRemoved)
        QTest.mouseClick(preview, Qt.MouseButton.LeftButton, pos=preview._get_rect_for_grid_cell(3, 3).center())
        self.assertEqual(dialog.get_settings()["tokens"], original)
        self.assertEqual(len(removed), 0)
        self.assertEqual(len(placed), 0)
        QTest.mouseClick(preview, Qt.MouseButton.LeftButton, pos=preview._get_rect_for_grid_cell(5, 2).center())
        self.assertEqual(list(placed), [[self.token, 5, 2]])

    def test_external_campaign_token_drops_place_tokens_without_replacing_map(self):
        available_token = self.image("Warden.png")
        profile_token = self.image("Ranger.png")
        self.profiles[profile_token] = {"name": "Ranger"}
        dialog = self.dialog({"map_path": self.forest})
        with patch("ui.encounter_setup_dialog.QFileDialog.getOpenFileNames", return_value=([available_token], "")):
            dialog._browse_token_button.click()
        preview = dialog._preview_label
        map_drops = QSignalSpy(preview.mapDropped)
        paths = (self.token, available_token, profile_token, self.new_token)
        for index, path in enumerate(paths):
            with self.subTest(path=path):
                cell = (index * 3, 2)
                self.drop(preview, self.mime(path, use_url=bool(index % 2)),
                          preview._get_rect_for_grid_cell(*cell).center())
                self.assertEqual(dialog.get_settings()["map_path"], self.forest)
        self.assertEqual(len(map_drops), 0)
        self.assertEqual([token["path"] for token in dialog.get_settings()["tokens"]], list(paths))

        # Unregistered external PNG without a token marker must NOT replace the stage map.
        unregistered = self.image("Goblin.png")
        for use_url in (False, True):
            with self.subTest(unregistered=unregistered, use_url=use_url):
                pos = preview._get_rect_for_grid_cell(1, 5).center()
                mime = self.mime(unregistered, use_url=use_url)
                enter = QDragEnterEvent(pos, Qt.DropAction.CopyAction, mime,
                                        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
                drop = QDropEvent(QPointF(pos), Qt.DropAction.CopyAction, mime,
                                  Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
                preview.dragEnterEvent(enter)
                preview.dropEvent(drop)
                self.assertFalse(enter.isAccepted())
                self.assertFalse(drop.isAccepted())
                self.assertEqual(dialog.get_settings()["map_path"], self.forest)
        self.assertEqual(len(map_drops), 0)

        # Dragging a PNG registered as BOTH a map and a token from Battle Map Assets replaces the map.
        self.profiles[self.dojo] = {"name": "Dojo Token"}
        map_mime = self.mime(self.dojo)
        event = QDropEvent(
            QPointF(preview._get_rect_for_grid_cell(1, 5).center()),
            Qt.DropAction.CopyAction,
            map_mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        with patch.object(QDropEvent, "source", return_value=dialog._map_asset_list):
            preview.dropEvent(event)
        self.assertTrue(event.isAccepted())
        self.assertEqual(dialog.get_settings()["map_path"], self.dojo)
        self.assertEqual(len(map_drops), 1)

    def test_preview_grids_tile_across_extreme_negative_and_positive_offsets(self):
        preview = MapPreviewLabel()
        self.addCleanup(self.dispose, preview)
        preview.resize(600, 400)
        pixmap = QPixmap(600, 400)
        pixmap.fill(QColor("white"))
        preview.setPixmap(pixmap)
        preview.setGridSettings(True, 50, 0, 0)
        reference = preview.grab().toImage()
        dpr = reference.devicePixelRatio()
        for x in range(50, 600, 50):
            self.assertNotEqual(reference.pixelColor(round(x * dpr), round(25 * dpr)), QColor("white"))
        for y in range(50, 400, 50):
            self.assertNotEqual(reference.pixelColor(round(25 * dpr), round(y * dpr)), QColor("white"))
        for offsets in ((-500, -500), (500, 500), (-500, 500)):
            with self.subTest(offsets=offsets):
                preview.setGridSettings(True, 50, *offsets)
                self.assertEqual(preview.grab().toImage(), reference)
        preview.setGridSettings(True, 50, -475, 475)
        shifted = preview.grab().toImage()
        preview.setGridSettings(True, 50, 25, 25)
        self.assertEqual(preview.grab().toImage(), shifted)
        self.assertNotEqual(shifted, reference)

        # Painted gridline pixel and hit-testing must agree on actual rendered pixels at fractional & zoomed scales.
        for size, zoom_level, offset, map_x in (
            ((465, 310), 1.0, -475, 25),
            ((600, 400), 1.73, -475, 225),
        ):
            with self.subTest(size=size, zoom_level=zoom_level, offset=offset):
                preview.resize(*size)
                preview.setGridSettings(True, 50, offset, offset)
                preview.setZoomLevel(zoom_level)
                draw_rect, scale = preview._get_map_draw_rect_and_scale()
                self.assertIsNotNone(draw_rect)
                rendered = preview.grab().toImage()
                dpr = rendered.devicePixelRatio()
                boundary_x = preview._grid_line_screen_pos(map_x, draw_rect.left(), scale, offset)
                probe_y = max(draw_rect.top() + 10, 10)
                sample_y = round(probe_y * dpr)
                left_cell = preview._get_grid_coords_from_pos(QPoint(boundary_x - 1, probe_y))
                on_line_cell = preview._get_grid_coords_from_pos(QPoint(boundary_x, probe_y))
                self.assertEqual(on_line_cell[0], left_cell[0] + 1)
                self.assertGreater(boundary_x - 1, max(0, draw_rect.left()))
                self.assertLess(boundary_x, min(draw_rect.right(), preview.width()))
                self.assertEqual(rendered.pixelColor(round((boundary_x - 1) * dpr), sample_y), QColor("white"))
                self.assertNotEqual(rendered.pixelColor(round(boundary_x * dpr), sample_y), QColor("white"))

    def test_token_drag_previews_have_high_contrast_and_distinct_geometry(self):
        preview = MapPreviewLabel()
        self.addCleanup(self.dispose, preview)
        preview.resize(600, 400)
        preview.setGridSettings(False, 50, 0, 0)
        transparent_token = self.folder / "transparent.png"
        icon = QPixmap(12, 12)
        icon.fill(Qt.GlobalColor.transparent)
        self.assertTrue(icon.save(str(transparent_token)))
        mime = self.mime(self.token)
        cell = (3, 3)

        def render():
            move = QDragMoveEvent(QPoint(175, 175), Qt.DropAction.CopyAction, mime,
                                  Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            preview.dragMoveEvent(move)
            self.assertTrue(move.isAccepted())
            return preview.grab().toImage()

        def peak_contrast(image, background, box):
            dpr = image.devicePixelRatio()
            left, top, right, bottom = (round(coordinate * dpr) for coordinate in box)
            return max(contrast_ratio(image.pixelColor(x, y).name(), background)
                       for x in range(left, right) for y in range(top, bottom))

        for background in ("#ffffff", "#000000", "#303030"):
            with self.subTest(background=background):
                pixmap = QPixmap(600, 400)
                pixmap.fill(QColor(background))
                preview.setPixmap(pixmap)
                preview.updatePlacedTokens([])
                valid = render()
                preview.updatePlacedTokens([{
                    "path": str(transparent_token), "grid_x": cell[0], "grid_y": cell[1],
                }])
                invalid = render()
                for image in (valid, invalid):
                    self.assertGreaterEqual(peak_contrast(image, background, (150, 150, 200, 200)), 4.5)
                center = (169, 169, 181, 181)
                self.assertLess(peak_contrast(valid, background, center), 4.5)
                self.assertGreaterEqual(peak_contrast(invalid, background, center), 4.5)

        # Edge-overhanging 4x4 invalid footprint (including 1px sliver at offset=49 and 200% zoom)
        # still keeps high-contrast cue inside the visible viewport on #303030 and #ffffff.
        preview.setTokenProfileLookup(lambda _path: {"footprint_w": 4, "footprint_h": 4})
        for background, offset, zoom_level, hover in (
            ("#303030", 0, 1.0, QPoint(575, 375)),
            ("#303030", 49, 1.0, QPoint(599, 399)),
            ("#ffffff", 49, 1.0, QPoint(599, 399)),
            ("#303030", 0, 2.0, QPoint(575, 375)),
        ):
            with self.subTest(bg=background, offset=offset, zoom=zoom_level):
                pixmap = QPixmap(600, 400)
                pixmap.fill(QColor(background))
                preview.setPixmap(pixmap)
                preview.setGridSettings(False, 50, offset, offset)
                preview.setZoomLevel(zoom_level)
                preview.updatePlacedTokens([])
                edge_move = QDragMoveEvent(hover, Qt.DropAction.CopyAction, mime,
                                           Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
                preview.dragMoveEvent(edge_move)
                edge_img = preview.grab().toImage()
                self.assertGreaterEqual(peak_contrast(edge_img, background, (550, 350, 600, 400)), 4.5)

    def test_fog_and_terrain_exclusive_and_persist_per_stage(self):
        dialog = self.dialog({"map_tiers": self.stages(3)})
        preview = dialog._preview_label
        QTest.keyClick(dialog._add_fog_checkbox, Qt.Key.Key_Return)
        self.assertTrue(dialog._add_fog_checkbox.isChecked())
        dialog._fog_mode_combo.setCurrentIndex(dialog._fog_mode_combo.findData(FOG_MODE_ALL))
        with patch("ui.encounter_setup_dialog.QColorDialog.getColor", return_value=QColor("#123456")):
            dialog._fog_color_button.click()
        QTest.mouseClick(preview, Qt.MouseButton.LeftButton, pos=preview._get_rect_for_grid_cell(1, 1).center())
        QTest.keyClick(dialog._add_difficult_terrain_checkbox, Qt.Key.Key_Space)
        self.assertFalse(dialog._add_fog_checkbox.isChecked())
        self.assertTrue(dialog._add_difficult_terrain_checkbox.isChecked())
        QTest.mouseClick(preview, Qt.MouseButton.LeftButton, pos=preview._get_rect_for_grid_cell(2, 2).center())
        dialog._add_fog_checkbox.click()
        self.assertFalse(dialog._add_difficult_terrain_checkbox.isChecked())
        dialog._stage_tabs.setCurrentIndex(1)
        self.assertNotEqual(dialog._fog_color_button.text(), "#123456")
        dialog._stage_tabs.setCurrentIndex(0)
        self.assertEqual(dialog._fog_color_button.text(), "#123456")
        settings = dialog.get_settings()
        self.assertEqual(settings["fog_squares"], [{"grid_x": 1, "grid_y": 1, "mode": FOG_MODE_ALL, "color": "#123456"}])
        self.assertEqual(len(settings["difficult_terrain_squares"]), 1)
        reopened = self.dialog(settings)
        self.assertEqual(reopened._fog_mode_combo.currentData(), FOG_MODE_ALL)
        self.assertEqual(reopened._fog_color_button.text(), "#123456")

    def test_token_context_menu_import_and_keyboard_placement(self):
        dialog = self.dialog({"map_path": self.forest})
        tray = dialog._token_asset_list
        tray.setCurrentRow(0)
        def choose_edit(menu, _position):
            menu.actions()[0].trigger()

        with (
            patch.object(StyledMenu, "exec", new=choose_edit),
            patch("ui.encounter_setup_dialog.TokenProfileEditorDialog") as editor,
        ):
            editor.return_value.exec.return_value = True
            QTest.keyClick(tray, Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
            editor.assert_called_once_with(self.profiles, self.token, parent=dialog)
        with patch("ui.encounter_setup_dialog.QFileDialog.getOpenFileNames", return_value=([self.new_token], "")):
            dialog._browse_token_button.click()
        self.assertIn(self.new_token, self.assets.get_token_asset_paths())
        self.assertEqual(tray.count(), 2)
        tray.setCurrentRow(0)
        tray.setFocus()
        QTest.keyClick(tray, Qt.Key.Key_Return)
        preview = dialog._preview_label
        QTest.keyClick(preview, Qt.Key.Key_Left)
        QTest.keyClick(preview, Qt.Key.Key_Space)
        self.assertEqual(len(dialog.get_settings()["tokens"]), 1)
        QTest.keyClick(preview, Qt.Key.Key_Delete)
        self.assertEqual(dialog.get_settings()["tokens"], [])
        dialog._cancel_button.click()
        self.assertIn(self.new_token, self.assets.get_token_asset_paths())

    def test_dial_click_turn_scroll_and_mute_do_not_accept_dialog(self):
        dialog = self.dialog({"battle_music_path": self.track, "battle_music_volume": .373})
        dial = dialog._battle_music_volume_slider
        self.assertIsInstance(dial, VolumeDial)
        self.assertEqual(dialog.get_settings()["battle_music_volume"], .373)
        QTest.mouseClick(dial, Qt.MouseButton.LeftButton)
        self.assertEqual(dial.value(), 0)
        QTest.keyClick(dial, Qt.Key.Key_Return)
        self.assertEqual(dial.value(), 37)
        self.assertTrue(dialog.isVisible())
        QTest.mousePress(dial, Qt.MouseButton.LeftButton, pos=QPoint(50, 9))
        self.assertEqual(dial.value(), 37)
        QTest.mouseMove(dial, QPoint(91, 50))
        QTest.mouseRelease(dial, Qt.MouseButton.LeftButton, pos=QPoint(91, 50))
        self.assertEqual(dial.value(), 70)
        QTest.mousePress(dial, Qt.MouseButton.LeftButton, pos=QPoint(55, 90))
        QTest.mouseMove(dial, QPoint(45, 90))
        QTest.mouseRelease(dial, Qt.MouseButton.LeftButton, pos=QPoint(45, 90))
        self.assertEqual(dial.value(), 75)
        for modifier, expected in ((Qt.KeyboardModifier.NoModifier, 77), (Qt.KeyboardModifier.ShiftModifier, 78)):
            event = QWheelEvent(QPointF(50, 50), QPointF(dial.mapToGlobal(QPoint(50, 50))),
                                QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton, modifier,
                                Qt.ScrollPhase.NoScrollPhase, False)
            QApplication.sendEvent(dial, event)
            self.assertEqual(dial.value(), expected)
        self.assertEqual(dialog.get_settings()["battle_music_volume"], .78)
        self.assertEqual(dialog._volume_label.text(), "78%")

    def test_dial_center_crossing_and_reduced_decoration(self):
        from ui.theme import set_reduced_decoration
        dialog = self.dialog({"battle_music_path": self.track, "battle_music_volume": .5})
        dial = dialog._battle_music_volume_slider
        QTest.mousePress(dial, Qt.MouseButton.LeftButton, pos=QPoint(10, 50))
        QTest.mouseMove(dial, QPoint(50, 50))
        QTest.mouseRelease(dial, Qt.MouseButton.LeftButton, pos=QPoint(90, 50))
        self.assertEqual(dial.value(), 50)
        art = dial.grab().toImage()
        dial.setValue(51)
        self.assertNotEqual(art, dial.grab().toImage())
        set_reduced_decoration(True, dial)
        QTest.keyClick(dial, Qt.Key.Key_Left)
        self.assertEqual(dial.value(), 50)
        self.assertNotEqual(art, dial.grab().toImage())

    def test_music_chooser_browse_remove_and_exact_volume(self):
        dialog = self.dialog({"battle_music_volume": 0.373, "battle_music_loop": False})
        self.assertEqual(dialog.get_settings()["battle_music_volume"], 0.373)

        def imported(popup):
            tracks = popup.findChild(QListWidget)
            tracks.setCurrentRow(0)
            tracks.itemActivated.emit(tracks.currentItem())

        self.in_modal(dialog._select_music_button.click, imported)
        self.assertEqual(dialog.get_settings()["battle_music_path"], self.track)
        volume = dialog._battle_music_volume_slider
        volume.setValue(0)
        self.assertEqual(dialog.get_settings()["battle_music_volume"], 0)
        QTest.keyClick(volume, Qt.Key.Key_Right)
        self.assertEqual(dialog._volume_label.text(), "1%")
        self.assertEqual(dialog.get_settings()["battle_music_volume"], 0.01)
        QTest.keyClick(volume, Qt.Key.Key_End)
        self.assertEqual(dialog.get_settings()["battle_music_volume"], 1)
        QTest.keyClick(dialog._battle_music_loop_checkbox, Qt.Key.Key_Space)
        self.assertTrue(dialog.get_settings()["battle_music_loop"])

        def browse(popup):
            button = next(button for button in popup.findChildren(EnamelButton) if button.text() == "Browse…")
            with patch("ui.encounter_setup_dialog.QFileDialog.getOpenFileName", return_value=(self.browsed_track, "")):
                button.click()

        self.in_modal(dialog._select_music_button.click, browse)
        self.assertEqual(dialog.get_settings()["battle_music_path"], self.browsed_track)
        reopened = self.dialog(dialog.get_settings())
        self.assertTrue(reopened._battle_music_loop_checkbox.isChecked())
        self.assertEqual(reopened._battle_music_volume_slider.value(), 100)
        dialog._remove_music_button.click()
        self.assertIsNone(dialog.get_settings()["battle_music_path"])

    def main_window(self):
        for target in (
            "ui.main_window.MainWindow._maybe_start_background_update_check",
            "ui.main_window.MainWindow._show_audio_unavailable_warning_once",
            "ui.main_window.cleanup_stale_update_dirs",
        ):
            fixture = patch(target)
            fixture.start()
            self.addCleanup(fixture.stop)
        window = MainWindow()
        self.addCleanup(self.dispose, window)
        self.addCleanup(window.mark_project_as_modified, False)
        window.show()
        QTest.qWait(20)
        return window

    def test_shared_profile_rename_marks_project_modified_before_setup_cancel(self):
        window = self.main_window()
        window.asset_bin.load_assets_from_data({"tokens": [self.token]})
        window.token_profiles.update(deepcopy(self.profiles))
        timeline = window.timeline_editor
        clip = timeline.add_clip_from_data({
            "name": "Ambush", "track": "Battle", "start_time": 0,
            "map_tiers": self.stages(2), "battle_setup_revision": 7,
        })
        before = deepcopy(timeline.get_timeline_data_for_save())
        window.mark_project_as_modified(False)

        def rename(editor):
            self.assertIsInstance(editor, TokenProfileEditorDialog)
            editor.name_edit.setText("Trailblazer")
            editor.accept()

        def edit(setup):
            setup._grid_size_spinbox.setValue(99)

            def choose_edit(menu, _position):
                menu.actions()[0].trigger()

            tray = setup._token_asset_list
            tray.setCurrentRow(0)
            with patch.object(StyledMenu, "exec", new=choose_edit):
                self.in_modal(lambda: QTest.keyClick(tray, Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier), rename)
            self.assertTrue(window.project_modified)
            setup._cancel_button.click()

        self.in_modal(lambda: timeline._edit_battle_clip_settings(clip), edit)
        self.assertEqual(window.token_profiles[self.token]["name"], "Trailblazer")
        self.assertEqual(timeline.get_timeline_data_for_save(), before)
        self.assertTrue(window.project_modified)

    def test_shared_token_import_marks_project_modified_before_setup_cancel(self):
        window = self.main_window()
        timeline = window.timeline_editor
        clip = timeline.add_clip_from_data({
            "name": "Ambush", "track": "Battle", "start_time": 0, "map_path": self.dojo,
        })
        before = deepcopy(timeline.get_timeline_data_for_save())
        window.mark_project_as_modified(False)

        def import_token(setup):
            with patch("ui.encounter_setup_dialog.QFileDialog.getOpenFileNames", return_value=([self.new_token], "")):
                setup._browse_token_button.click()
            self.assertTrue(window.project_modified)
            setup._cancel_button.click()

        self.in_modal(lambda: timeline._edit_battle_clip_settings(clip), import_token)
        self.assertIn(self.new_token, window.asset_bin.get_token_asset_paths())
        self.assertEqual(timeline.get_timeline_data_for_save(), before)
        self.assertTrue(window.project_modified)

    def test_timeline_releases_closed_encounter_setup_dialogs(self):
        window = self.main_window()
        timeline = window.timeline_editor
        clip = timeline.add_clip_from_data({
            "name": "Ambush", "track": "Battle", "start_time": 0, "map_path": self.dojo,
        })
        for _ in range(3):
            self.in_modal(lambda: timeline._edit_battle_clip_settings(clip), lambda setup: setup._cancel_button.click())
        self.in_modal(lambda: timeline._edit_battle_clip_settings(clip), lambda setup: setup._save_button.click())
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertEqual(timeline.findChildren(EncounterSetupDialog), [])

    def test_timeline_cancel_save_and_runtime_revision(self):
        window = self.main_window()
        timeline = window.timeline_editor
        clip = timeline.add_clip_from_data({
            "name": "Ambush", "track": "Battle", "start_time": 0, "map_path": self.dojo,
            "map_tiers": self.stages(3), "battle_setup_revision": 7,
        })
        before = deepcopy({key: value for key, value in clip.items() if key != "widget"})

        def edit(popup, accept):
            self.assertEqual(popup.windowTitle(), "Encounter Setup — Ambush")
            popup._stage_tabs.setCurrentIndex(1)
            popup._grid_size_spinbox.setValue(99)
            (popup._save_button if accept else popup._cancel_button).click()

        self.in_modal(lambda: timeline._edit_battle_clip_settings(clip), lambda popup: edit(popup, False))
        self.assertEqual({key: value for key, value in clip.items() if key != "widget"}, before)
        self.in_modal(lambda: timeline._edit_battle_clip_settings(clip), lambda popup: edit(popup, True))
        self.assertEqual(clip["active_tier_id"], "stable-1")
        self.assertEqual(clip["map_tiers"][1]["grid_size"], 99)
        self.assertEqual(clip["battle_setup_revision"], 8)
        window.encounter_runtime_by_clip_id[clip["id"]] = {"_battle_setup_revision": 7}
        with patch.object(window.battle_map_widget, "apply_runtime_state") as restore:
            window.start_encounter(clip)
        restore.assert_not_called()
        self.assertNotIn(clip["id"], window.encounter_runtime_by_clip_id)


if __name__ == "__main__":
    unittest.main()
