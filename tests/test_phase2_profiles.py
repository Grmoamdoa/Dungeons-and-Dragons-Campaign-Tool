from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PyQt6 import sip
from PyQt6.QtCore import QCoreApplication, QEvent, QSettings, Qt, QTimer
from PyQt6.QtGui import QColor, QPixmap
from PyQt6.QtTest import QSignalSpy
from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox

from ui.battle_map_widget import BattleMapWidget
from ui.generated_token_stats_dialog import GeneratedTokenStatsDialog
from ui.profile_manager_dialog import ProfileManagerDialog
from ui.theme import clear_render_caches
from ui.token_profile_editor_dialog import (
    TokenProfileEditorDialog,
    ensure_token_profile_defaults,
)
from ui.token_skin_picker_dialog import TokenSkinPickerDialog


class Phase2ProfileDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls._orig_default_format = QSettings.defaultFormat()
        cls._settings_dir = tempfile.TemporaryDirectory(prefix="dnd-m6-settings-")
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, cls._settings_dir.name)
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        cls.app = QApplication.instance() or QApplication([])

    @classmethod
    def tearDownClass(cls):
        clear_render_caches()
        QSettings.setDefaultFormat(cls._orig_default_format)
        cls._settings_dir.cleanup()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="dnd-m6-assets-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.art_a = self._make_png(self.root / "dir_a" / "Scout (token).png", "#2e6b4a")
        self.art_b = self._make_png(self.root / "dir_b" / "Scout (token).png", "#7a2c2e")
        self.art_c = self._make_png(self.root / "Sentinel (token).png", "#3b5e8c")
        self.missing_art = str(self.root / "missing_guard_(token).png")

    def _make_png(self, path: Path, color: str) -> str:
        path.parent.mkdir(parents=True, exist_ok=True)
        pm = QPixmap(64, 64)
        pm.fill(QColor(color))
        self.assertTrue(pm.save(str(path)))
        return str(path)

    def _dispose(self, widget):
        if widget is not None and not sip.isdeleted(widget):
            widget.close()
            widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()

    def test_profile_binder_duplicate_names_missing_art_dirty_switch_and_delete(self):
        profiles = {
            self.art_a: {"name": "Scout North", "max_hp": 20, "current_hp": 12, "ac": 14, "speed": 30},
            self.art_b: {"name": "Scout South", "max_hp": 25, "current_hp": 25, "ac": 15, "speed": 35},
            self.missing_art: {"name": "Lost Guard", "max_hp": 10, "current_hp": 10, "ac": 12, "speed": 30},
        }
        dlg = ProfileManagerDialog(profiles)
        self.addCleanup(self._dispose, dlg)
        dlg.show()
        QApplication.processEvents()
        self.assertTrue(dlg.property("_v13_themed"))
        self.assertEqual(dlg.table_widget.rowCount(), 3)

        # Missing art row displays [Missing Art] and Missing Art badge in right pane
        missing_row = dlg._find_row_for_path(self.missing_art)
        self.assertGreaterEqual(missing_row, 0)
        self.assertIn("Missing Art", dlg.table_widget.item(missing_row, 1).text())
        dlg.table_widget.selectRow(missing_row)
        self.assertTrue(dlg.editor_form._missing_art_badge.isVisible())

        # Select art_a (distinct from art_b despite identical filename) and enter edit mode
        row_a = dlg._find_row_for_path(self.art_a)
        row_b = dlg._find_row_for_path(self.art_b)
        self.assertNotEqual(row_a, row_b)
        dlg.table_widget.selectRow(row_a)
        self.assertFalse(dlg.editor_form.name_edit.isEnabled())
        dlg.edit_button.click()
        self.assertTrue(dlg.editor_form.name_edit.isEnabled())

        # Make a dirty draft and switch row -> Cancel stays on art_a with draft intact
        dlg.editor_form.name_edit.setText("Scout Captain")
        self.assertTrue(dlg.editor_form.is_dirty())
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Cancel):
            dlg.table_widget.selectRow(row_b)
        self.assertEqual(dlg._active_profile_path, self.art_a)
        self.assertEqual(dlg.editor_form.name_edit.text(), "Scout Captain")

        # Switch row -> Save commits draft, emits profileEdited, and moves to art_b
        edited_spy = QSignalSpy(dlg.profileEdited)
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Save):
            dlg.table_widget.selectRow(row_b)
        self.assertEqual(profiles[self.art_a]["name"], "Scout Captain")
        self.assertEqual(len(edited_spy), 1)
        self.assertEqual(edited_spy[0][0], self.art_a)
        self.assertEqual(dlg._active_profile_path, self.art_b)
        self.assertTrue(dlg.profiles_modified_flag)

        # Switch row with dirty draft -> Discard reverts without saving
        dlg.edit_button.click()
        dlg.editor_form.name_edit.setText("Temporary Name")
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Discard):
            dlg.table_widget.selectRow(dlg._find_row_for_path(self.art_a))
        self.assertEqual(profiles[self.art_b]["name"], "Scout South")

        # Delete missing_art profile with confirmation
        deleted_spy = QSignalSpy(dlg.profileDeleted)
        dlg.table_widget.selectRow(dlg._find_row_for_path(self.missing_art))
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Yes):
            dlg.delete_button.click()
        self.assertNotIn(self.missing_art, profiles)
        self.assertTrue(dlg.was_profile_deleted())
        self.assertEqual(len(deleted_spy), 1)
        self.assertEqual(deleted_spy[0][0], self.missing_art)

    def test_immediate_hp_reset_persists_through_cancel_in_binder_and_standalone(self):
        profiles = {
            self.art_a: {
                "name": "Mara",
                "max_hp": 38,
                "current_hp": 0,
                "ac": 16,
                "speed": 30,
                "death_saves_success": 1,
                "death_saves_fail": 2,
                "persistent_status": "unconscious",
            }
        }
        # 1. Standalone TokenProfileEditorDialog: Reset HP then Cancel keeps reset & flags persistent_hp_reset_applied
        editor = TokenProfileEditorDialog(profiles, self.art_a)
        self.addCleanup(self._dispose, editor)
        editor.show()
        QApplication.processEvents()
        self.assertTrue(editor.property("_v13_themed"))
        editor.name_edit.setText("Should Discard")
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Yes):
            editor.reset_hp_button.click()
        editor.reject()
        self.assertTrue(editor.persistent_hp_reset_applied)
        self.assertEqual(profiles[self.art_a]["name"], "Mara")
        self.assertEqual(profiles[self.art_a]["current_hp"], 38)
        self.assertEqual(profiles[self.art_a]["death_saves_success"], 0)
        self.assertEqual(profiles[self.art_a]["death_saves_fail"], 0)
        self.assertEqual(profiles[self.art_a]["persistent_status"], "alive")

        # 2. Binder propagates immediate HP reset via profileEdited & profiles_modified_flag even when Cancel discards other edits
        profiles[self.art_a]["current_hp"] = 5
        binder = ProfileManagerDialog(profiles)
        self.addCleanup(self._dispose, binder)
        binder.show()
        QApplication.processEvents()
        edited_spy = QSignalSpy(binder.profileEdited)
        binder.edit_button.click()
        binder.editor_form.name_edit.setText("Canceled Name")
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Yes):
            binder.editor_form.reset_hp_button.click()
        binder.cancel_edit_button.click()
        self.assertTrue(binder.profiles_modified_flag)
        self.assertEqual(len(edited_spy), 1)
        self.assertEqual(profiles[self.art_a]["current_hp"], 38)
        self.assertEqual(profiles[self.art_a]["name"], "Mara")

    def test_standalone_profile_editor_validation_footprint_and_no_leaked_dialogs(self):
        profiles = {self.art_a: {"name": "Golem", "max_hp": 50, "current_hp": 50, "ac": 17, "speed": 20}}
        editor = TokenProfileEditorDialog(profiles, self.art_a)
        self.addCleanup(self._dispose, editor)
        editor.show()
        QApplication.processEvents()

        editor.size_width_spinbox.setValue(3)
        editor.size_height_spinbox.setValue(2)
        self.assertEqual(editor.form.footprint_preview.footprint_caption(), "3 × 2 (15 × 10 ft)")
        editor.visual_fit_mode_combo.setCurrentIndex(editor.visual_fit_mode_combo.findData("contain"))

        # D20 ability modifier spinboxes format signed values and step cleanly
        str_die = editor.mod_spinboxes["str_mod"]
        str_die.setValue(0)
        self.assertEqual(str_die.text(), "+0")
        str_die.stepUp()
        self.assertEqual(str_die.value(), 1)
        self.assertEqual(str_die.text(), "+1")
        str_die.setValue(-2)
        self.assertEqual(str_die.text(), "-2")
        self.assertFalse(str_die.grab().isNull())

        # Empty name blocks accept
        editor.name_edit.setText("   ")
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Ok) as warn:
            editor.accept()
            warn.assert_called_once()
        self.assertEqual(profiles[self.art_a]["name"], "Golem")

        # Valid save persists footprint, fit mode, and caps current_hp to new max_hp
        editor.name_edit.setText("Stone Golem")
        editor.max_hp_spinbox.setValue(30)
        editor.accept()
        self.assertEqual(profiles[self.art_a]["name"], "Stone Golem")
        self.assertEqual(profiles[self.art_a]["footprint_w"], 3)
        self.assertEqual(profiles[self.art_a]["footprint_h"], 2)
        self.assertEqual(profiles[self.art_a]["visual_fit_mode"], "contain")
        self.assertEqual(profiles[self.art_a]["current_hp"], 30)

        # BattleMapWidget._get_or_create_token_profile uses ensure_token_profile_defaults with zero leaked dialogs
        battle_map = BattleMapWidget(token_profiles_ref=profiles)
        self.addCleanup(self._dispose, battle_map)
        created = battle_map._get_or_create_token_profile(self.art_c)
        self.assertIn(self.art_c, profiles)
        self.assertEqual(created["max_hp"], 10)
        self.assertEqual(battle_map.findChildren(TokenProfileEditorDialog), [])

    def test_generated_token_stats_and_skin_picker_default_art_reset(self):
        profiles = {
            self.art_a: {"name": "Mara"},
            self.art_c: {"name": "Sentinel"},
        }
        token_data = {
            "id": "gen-1",
            "name": "Training Guard",
            "path": self.art_b,
            "skin_path": self.art_a,
            "max_hp": 18,
            "hp": 14,
            "ac": 13,
            "speed": 30,
            "footprint_w": 2,
            "footprint_h": 1,
            "visual_fit_mode": "stretch",
            "initiative": None,
            "dex_bonus": 1,
            "status": "alive",
        }
        dlg = GeneratedTokenStatsDialog(
            token_data,
            token_asset_path_supplier=lambda: [self.art_a, self.art_c],
            token_profiles_ref=profiles,
        )
        self.addCleanup(self._dispose, dlg)
        dlg.show()
        QApplication.processEvents()
        self.assertTrue(dlg.property("_v13_themed"))
        self.assertEqual(dlg._skin_label.text(), "Mara")

        # Reducing Max HP clamps Current HP
        dlg._max_hp_input.setValue(10)
        self.assertEqual(dlg._current_hp_input.value(), 10)

        # Invalid initiative blocks accept
        dlg._initiative_input.setText("250")
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Ok) as warn:
            dlg.accept()
            warn.assert_called_once()

        # Choose Skin -> select explicit Default Art resets skin_path to None
        def pick_default_art(self_picker):
            self_picker._asset_list.setCurrentItem(self_picker._default_art_item)
            return QDialog.DialogCode.Accepted

        with patch.object(TokenSkinPickerDialog, "exec", pick_default_art):
            dlg._skin_button.click()
        self.assertEqual(dlg._skin_label.text(), "Default art")

        dlg._initiative_input.setText("-5")
        dlg._size_width_input.setValue(2)
        dlg._size_height_input.setValue(3)
        dlg.accept()
        updates = dlg.get_updates()
        self.assertEqual(updates["initiative"], -5)
        self.assertEqual(updates["footprint_w"], 2)
        self.assertEqual(updates["footprint_h"], 3)
        self.assertIsNone(updates["skin_path"])

        # TokenSkinPickerDialog works even with zero asset paths (Default Art always selectable)
        empty_picker = TokenSkinPickerDialog([], profiles, current_skin_path=None)
        self.addCleanup(self._dispose, empty_picker)
        self.assertEqual(empty_picker._asset_list.count(), 1)
        self.assertTrue(empty_picker._ok_button.isEnabled())
        self.assertIsNone(empty_picker.get_selected_skin_path())

        # Live BattleMapWidget skin assignment & Default Art reset preserve token ID, base path, and stats
        battle_map = BattleMapWidget(token_profiles_ref=profiles)
        self.addCleanup(self._dispose, battle_map)
        battle_map.tokens_on_map = [
            {
                "id": "gen-live-1",
                "name": "Conjured Beast",
                "path": self.art_b,
                "skin_path": None,
                "is_generated": True,
                "max_hp": 22,
                "hp": 19,
                "ac": 14,
                "grid_x": 1,
                "grid_y": 1,
            }
        ]
        battle_map._get_available_token_asset_paths = lambda: [self.art_a, self.art_c]

        def pick_sentinel(self_picker):
            self_picker._asset_list.setCurrentRow(1)
            return QDialog.DialogCode.Accepted

        with patch.object(TokenSkinPickerDialog, "exec", pick_sentinel):
            battle_map._handle_assign_token_skin(0)
        self.assertEqual(battle_map.tokens_on_map[0]["skin_path"], self.art_c)
        self.assertEqual(battle_map.tokens_on_map[0]["id"], "gen-live-1")
        self.assertEqual(battle_map.tokens_on_map[0]["path"], self.art_b)
        self.assertEqual(battle_map.tokens_on_map[0]["hp"], 19)

        with patch.object(TokenSkinPickerDialog, "exec", pick_default_art):
            battle_map._handle_assign_token_skin(0)
        self.assertIsNone(battle_map.tokens_on_map[0]["skin_path"])
        self.assertEqual(battle_map.tokens_on_map[0]["path"], self.art_b)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()
        self.assertEqual(battle_map.findChildren(TokenSkinPickerDialog), [])

    def test_open_book_field_separation_d20_focus_and_cache_bounds(self):
        from PyQt6.QtCore import QPoint, QRect
        from PyQt6.QtGui import QColor
        from PyQt6.QtTest import QTest
        from ui.theme import tokens as theme_tokens
        from ui.theme.textures import _bake_open_book_spread

        self.assertEqual(_bake_open_book_spread.cache_info().maxsize, 2)

        profiles = {self.art_a: {"name": "Scout", "max_hp": 10, "current_hp": 10, "ac": 10, "speed": 30}}
        editor = TokenProfileEditorDialog(profiles, self.art_a)
        editor.resize(editor.minimumSize())
        editor.show()
        QApplication.processEvents()
        try:
            right_page = editor.form._book.right_page

            def page_rect(widget):
                top_left = widget.mapTo(right_page, QPoint(0, 0))
                return QRect(top_left, widget.size())

            combat_fields = [
                editor.name_edit,
                editor.max_hp_spinbox,
                editor.ac_spinbox,
                editor.speed_spinbox,
                editor.init_bonus_spinbox,
                editor.dex_bonus_spinbox,
                editor.hit_dice_edit,
            ]
            for i, first in enumerate(combat_fields):
                r1 = page_rect(first)
                for second in combat_fields[i + 1:]:
                    r2 = page_rect(second)
                    self.assertFalse(
                        r1.intersects(r2),
                        f"{first.accessibleName()} overlaps {second.accessibleName()} at minimum size",
                    )
            appearance_fields = [
                editor.size_width_spinbox,
                editor.size_height_spinbox,
                editor.visual_fit_mode_combo,
            ]
            for i, first in enumerate(appearance_fields):
                r1 = page_rect(first)
                for second in appearance_fields[i + 1:]:
                    r2 = page_rect(second)
                    self.assertFalse(
                        r1.intersects(r2),
                        f"{first.accessibleName()} overlaps {second.accessibleName()} at minimum size",
                    )

            # Clicking the lower part of Max HP's down arrow must step Max HP down, never Armor Class up.
            down_pos = QPoint(editor.max_hp_spinbox.width() - 8, editor.max_hp_spinbox.height() - 4)
            QTest.mouseClick(editor.max_hp_spinbox, Qt.MouseButton.LeftButton, pos=down_pos)
            QApplication.processEvents()
            self.assertEqual(editor.max_hp_spinbox.value(), 9)
            self.assertEqual(editor.ac_spinbox.value(), 10)

            # Enabled inputs on OpenBookSpread must keep their opaque parchment input fill.
            field_img = editor.name_edit.grab().toImage()
            sample = field_img.pixelColor(field_img.width() - 8, field_img.height() // 2)
            self.assertEqual(sample.name().upper(), QColor(theme_tokens.PARCHMENT_INPUT).name().upper())

            # D20ModifierSpinBox must hide its QLineEdit immediately once focus leaves the spinbox.
            str_spin = editor.mod_spinboxes["str_mod"]
            str_spin.setFocus()
            QApplication.processEvents()
            self.assertTrue(str_spin.lineEdit().isVisible())
            editor.name_edit.setFocus()
            QApplication.processEvents()
            str_spin.grab()
            self.assertFalse(str_spin.lineEdit().isVisible())
        finally:
            editor.close()
            editor.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            QApplication.processEvents()

    def test_profile_manager_escape_and_close_dirty_guard_no_double_prompt(self):
        from PyQt6.QtTest import QTest

        def _open_dirty(initial_name: str, draft_name: str):
            profiles = {
                self.art_a: {"name": initial_name, "max_hp": 20, "current_hp": 20, "ac": 14, "speed": 30},
            }
            dlg = ProfileManagerDialog(profiles)
            self.addCleanup(self._dispose, dlg)
            dlg.show()
            QApplication.processEvents()
            dlg.edit_button.click()
            dlg.editor_form.name_edit.setText(draft_name)
            self.assertTrue(dlg.editor_form.is_dirty())
            return dlg, profiles

        # 1. Escape -> Cancel keeps dialog open with dirty draft intact (single prompt)
        dlg, profiles = _open_dirty("Scout", "Scout Draft")
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Cancel) as prompt:
            QTest.keyClick(dlg.editor_form.name_edit, Qt.Key.Key_Escape)
            QApplication.processEvents()
        prompt.assert_called_once()
        self.assertTrue(dlg.isVisible())
        self.assertTrue(dlg._editing_active_profile)
        self.assertEqual(dlg.editor_form.name_edit.text(), "Scout Draft")
        self.assertEqual(profiles[self.art_a]["name"], "Scout")

        # 2. Escape -> Discard reverts draft and closes dialog (single prompt)
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Discard) as prompt:
            QTest.keyClick(dlg.editor_form.name_edit, Qt.Key.Key_Escape)
            QApplication.processEvents()
        prompt.assert_called_once()
        self.assertFalse(dlg.isVisible())
        self.assertEqual(profiles[self.art_a]["name"], "Scout")
        self.assertFalse(dlg.profiles_modified_flag)

        # 3. Escape -> Save commits draft, emits profileEdited, and closes dialog (single prompt)
        dlg, profiles = _open_dirty("Scout", "Scout Saved")
        edited_spy = QSignalSpy(dlg.profileEdited)
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Save) as prompt:
            QTest.keyClick(dlg.editor_form.name_edit, Qt.Key.Key_Escape)
            QApplication.processEvents()
        prompt.assert_called_once()
        self.assertFalse(dlg.isVisible())
        self.assertEqual(profiles[self.art_a]["name"], "Scout Saved")
        self.assertTrue(dlg.profiles_modified_flag)
        self.assertEqual(len(edited_spy), 1)

        # 4. Close button -> Cancel / Save prompts once (no double prompt)
        dlg, profiles = _open_dirty("Ranger", "Ranger Draft")
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Cancel) as prompt:
            dlg.close_button.click()
            QApplication.processEvents()
        prompt.assert_called_once()
        self.assertTrue(dlg.isVisible())

        with patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Save) as prompt:
            dlg.close_button.click()
            QApplication.processEvents()
        prompt.assert_called_once()
        self.assertFalse(dlg.isVisible())
        self.assertEqual(profiles[self.art_a]["name"], "Ranger Draft")

        # 5. Window close (closeEvent -> super().closeEvent -> reject) must never double-prompt
        for choice, expected_visible, expected_name in (
            (QMessageBox.StandardButton.Cancel, True, "Guard"),
            (QMessageBox.StandardButton.Discard, False, "Guard"),
            (QMessageBox.StandardButton.Save, False, "Guard Edited"),
        ):
            dlg, profiles = _open_dirty("Guard", "Guard Edited")
            with patch.object(QMessageBox, "exec", return_value=choice) as prompt:
                dlg.close()
                QApplication.processEvents()
            prompt.assert_called_once()
            self.assertEqual(dlg.isVisible(), expected_visible)
            self.assertEqual(profiles[self.art_a]["name"], expected_name)
            if expected_visible:
                # Cleanly exit edit mode before tearDown close()
                dlg._cancel_inline_edit()

        # 6. Escape when clean closes immediately without prompting
        profiles = {self.art_a: {"name": "Clean", "max_hp": 10, "current_hp": 10, "ac": 10, "speed": 30}}
        dlg = ProfileManagerDialog(profiles)
        self.addCleanup(self._dispose, dlg)
        dlg.show()
        QApplication.processEvents()
        with patch.object(QMessageBox, "exec") as prompt:
            QTest.keyClick(dlg, Qt.Key.Key_Escape)
            QApplication.processEvents()
        prompt.assert_not_called()
        self.assertFalse(dlg.isVisible())

    def test_ruby_d20_spinbox_padded_plus10_editable_reduced_and_minimum_sizes(self):
        from PyQt6.QtCore import QPoint, QRect
        from PyQt6.QtTest import QTest
        from ui.theme import D20ModifierSpinBox

        # Approved ruby glass asset loads cleanly
        ruby_img = D20ModifierSpinBox._ruby_die_image()
        self.assertFalse(ruby_img.isNull())
        self.assertEqual((ruby_img.width(), ruby_img.height()), (300, 300))

        # Every modifier from -5 to +10 keeps >= 2.0px clearance inside the front ruby facet,
        # with +10 condensed horizontally so it stays optically centered and unclipped.
        spin = D20ModifierSpinBox()
        self.addCleanup(self._dispose, spin)
        spin.show()
        QApplication.processEvents()

        die_rect = spin._die_rect()
        scale = die_rect.height() / 300.0
        apex, base, slope = 63.0 * scale, 193.0 * scale, 75.0 / 130.0
        for val in range(-5, 11):
            path, center, width_scale = spin._build_numeral_path(die_rect, spin.textFromValue(val))
            self.assertFalse(path.isEmpty())
            offset = center.y() - die_rect.top()
            gap = min(
                min(base - (offset + pt.y), ((offset + pt.y - apex) * slope - abs(pt.x)) / (1 + slope ** 2) ** 0.5)
                for pt in (path.elementAt(i) for i in range(path.elementCount()))
            )
            self.assertGreaterEqual(gap, 2.0, f"Value {val:+} too close to ruby facet edge ({gap:.2f}px)")
            if val == 10:
                self.assertLess(width_scale, 1.0)

        # Editable state: typing +10 and unicode minus parses cleanly; lineEdit uses light ink
        spin.setValue(10)
        self.assertEqual(spin.text(), "+10")
        self.assertEqual(spin.valueFromText("\u22123"), -3)
        self.assertIn("#FFF4D0", spin.lineEdit().styleSheet())
        QTest.mouseClick(spin, Qt.MouseButton.LeftButton, pos=spin._die_center().toPoint())
        QApplication.processEvents()
        self.assertTrue(spin.lineEdit().isVisible())
        self.assertFalse(spin.grab().isNull())

        # Reduced decoration switches to flat geometric ruby fallback
        spin.clearFocus()
        spin.lineEdit().clearFocus()
        QApplication.processEvents()
        normal_img = spin.grab().toImage()
        spin.setProperty("reduced_decoration", True)
        spin.update()
        QApplication.processEvents()
        reduced_img = spin.grab().toImage()
        self.assertNotEqual(normal_img, reduced_img)

        # Minimum size check: all 6 D20ModifierSpinBox controls fit inside their cells without clipping or overlap
        profiles = {self.art_a: {"name": "Ember", "max_hp": 31, "current_hp": 24, "ac": 14, "speed": 30}}
        for dlg in (TokenProfileEditorDialog(profiles, self.art_a), ProfileManagerDialog(profiles)):
            self.addCleanup(self._dispose, dlg)
            dlg.resize(dlg.minimumSize())
            dlg.show()
            QApplication.processEvents()
            form = dlg.form if hasattr(dlg, "form") else dlg.editor_form
            right_page = form._book.right_page
            rects = []
            for key, d20 in form.mod_spinboxes.items():
                d20.setValue(10 if key == "dex_mod" else -5)
                cell = d20.parentWidget()
                self.assertLessEqual(d20.geometry().right(), cell.width(), f"{key} clips right in cell")
                self.assertLessEqual(d20.geometry().bottom(), cell.height(), f"{key} clips bottom in cell")
                rects.append((key, QRect(d20.mapTo(right_page, QPoint(0, 0)), d20.size())))
            for i, (k1, r1) in enumerate(rects):
                for k2, r2 in rects[i + 1:]:
                    self.assertFalse(r1.intersects(r2), f"{k1} overlaps {k2} at minimum size")


if __name__ == "__main__":
    unittest.main()
