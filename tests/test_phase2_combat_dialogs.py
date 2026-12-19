from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PyQt6 import sip
from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QSettings, Qt, QTimer, pyqtSignal, QObject
from PyQt6.QtGui import QCursor, QDragMoveEvent, QDropEvent
from PyQt6.QtTest import QSignalSpy, QTest
from PyQt6.QtWidgets import QApplication, QDialog, QInputDialog, QMessageBox

from ui.action_resolution_dialog import ActionResolutionDialog
from ui.aoe_hit_selection_dialog import AoeHitSelectionDialog, TOKEN_ID_ROLE
from ui.battle_map_widget import BattleMapWidget
from ui.initiative_manager_dialog import (
    InitiativeManagerDialog,
    ROLL_BG_HEX,
    ROLL_BG_SELECTED_HEX,
    UNASSIGNED_TEAM_KEY,
)
from ui.manual_controls_dialog import MANUAL_CONTROL_FEATURES, ManualControlsDialog
from ui.theme import clear_render_caches
from ui.theme.tokens import INK_ON_PARCHMENT, contrast_ratio


class _FakeBattleMap(QObject):
    fullManualModeChanged = pyqtSignal(bool)
    manualControlsChanged = pyqtSignal()

    def __init__(self, tokens=None, team_count=2, full_manual=False):
        super().__init__()
        self.tokens = tokens if tokens is not None else [
            {"id": "t1", "name": "Mara", "status": "alive", "hp": 24, "max_hp": 38, "initiative": 18, "team_id": 1, "combat_participation": "active"},
            {"id": "t2", "name": "Rowan", "status": "alive", "hp": 31, "max_hp": 31, "initiative": 12, "team_id": 1, "combat_participation": "active"},
            {"id": "t3", "name": "Sentinel", "status": "alive", "hp": 40, "max_hp": 40, "initiative": 15, "team_id": 2, "combat_participation": "active"},
            {"id": "t4", "name": "Bandit", "status": "alive", "hp": 22, "max_hp": 22, "initiative": None, "team_id": 2, "combat_participation": "reserve"},
        ]
        self.team_count = team_count
        self.full_manual = full_manual
        self.overrides = {key: False for key, _, _ in MANUAL_CONTROL_FEATURES}
        self.full_manual_calls = []
        self.feature_calls = []
        self.team_participation_calls = []
        self.applied_teams = None
        self.applied_initiatives = None
        self.missing_alive_tokens = []

    def get_initiative_snapshot(self):
        return {
            "tokens": [dict(t) for t in self.tokens],
            "team_count": self.team_count,
            "full_manual_mode": self.full_manual,
        }

    def is_full_manual_mode_enabled(self):
        return self.full_manual

    def set_full_manual_mode(self, enabled):
        self.full_manual_calls.append(bool(enabled))
        if self.full_manual != bool(enabled):
            self.full_manual = bool(enabled)
            self.fullManualModeChanged.emit(self.full_manual)
            self.manualControlsChanged.emit()

    def get_manual_control_overrides(self):
        return dict(self.overrides)

    def is_manual_control_enabled(self, feature_id):
        return self.full_manual or bool(self.overrides.get(feature_id, False))

    def set_manual_control_enabled(self, feature_id, enabled):
        self.feature_calls.append((feature_id, bool(enabled)))
        self.overrides[feature_id] = bool(enabled)
        self.manualControlsChanged.emit()

    def set_team_combat_participation(self, team_id, target):
        self.team_participation_calls.append((team_id, target))
        for token in self.tokens:
            if token.get("team_id") == team_id:
                token["combat_participation"] = target

    def apply_team_assignments(self, team_count, assignments):
        self.team_count = team_count
        self.applied_teams = (team_count, dict(assignments))
        for token in self.tokens:
            token["team_id"] = assignments.get(token["id"])
        return {"changed": True}

    def apply_initiative_values(self, values_by_token_id, start_if_ready=True):
        self.applied_initiatives = dict(values_by_token_id)
        for token in self.tokens:
            if token["id"] in values_by_token_id:
                token["initiative"] = values_by_token_id[token["id"]]
        return {"changed": True, "missing_alive_tokens": list(self.missing_alive_tokens)}


class Phase2CombatDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls._orig_default_format = QSettings.defaultFormat()
        cls._settings_dir = tempfile.TemporaryDirectory(prefix="dnd-m5-settings-")
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, cls._settings_dir.name)
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        cls.app = QApplication.instance() or QApplication([])

    @classmethod
    def tearDownClass(cls):
        clear_render_caches()
        QSettings.setDefaultFormat(cls._orig_default_format)
        cls._settings_dir.cleanup()

    def _dispose(self, widget):
        if widget is not None and not sip.isdeleted(widget):
            widget.close()
            widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()

    def test_initiative_rolls_boundaries_invalid_close_and_contrast(self):
        self.assertGreaterEqual(contrast_ratio(INK_ON_PARCHMENT, ROLL_BG_HEX), 4.5)
        self.assertGreaterEqual(contrast_ratio(INK_ON_PARCHMENT, ROLL_BG_SELECTED_HEX), 4.5)

        fake_map = _FakeBattleMap()
        dialog = InitiativeManagerDialog(fake_map)
        self.addCleanup(self._dispose, dialog)
        dialog.show()
        QApplication.processEvents()
        self.assertTrue(dialog.property("_v13_themed"))
        self.assertIn("Closing applies valid pending edits", dialog._close_hint.text())

        # Boundary values: -100, 0, 100, and blank ("")
        dialog._table.item(0, 3).setText("-100")
        dialog._table.item(1, 3).setText("0")
        dialog._table.item(2, 3).setText("100")
        dialog._table.item(3, 3).setText("")
        self.assertTrue(dialog.has_pending_changes())

        # Invalid roll blocks Close auto-apply and keeps dialog open
        dialog._table.item(0, 3).setText("105")
        with patch.object(dialog, "_show_message") as warn:
            dialog.close()
            warn.assert_called_once()
        self.assertTrue(dialog.isVisible())
        self.assertIsNone(fake_map.applied_initiatives)

        # Fix to valid boundary -100 -> Close auto-applies cleanly
        dialog._table.item(0, 3).setText("-100")
        with patch.object(dialog, "_show_message") as warn:
            dialog.close()
            warn.assert_not_called()
        self.assertFalse(dialog.isVisible())
        self.assertEqual(fake_map.applied_initiatives, {"t1": -100, "t2": 0, "t3": 100, "t4": None})

    def test_initiative_teams_zero_eight_collapse_and_drop_on_collapsed_header(self):
        fake_map = _FakeBattleMap(team_count=8)
        fake_map.tokens[2]["team_id"] = 8
        dialog = InitiativeManagerDialog(fake_map)
        self.addCleanup(self._dispose, dialog)
        dialog.show()
        QApplication.processEvents()
        self.assertEqual(len(dialog._team_bucket_lists), 9)  # Team 1..8 + Unassigned

        # Collapse Team 2 via keyboard click on header button
        header_btn = dialog._team_bucket_headers[2]
        header_btn.setFocus(Qt.FocusReason.TabFocusReason)
        QTest.keyClick(header_btn, Qt.Key.Key_Space)
        self.assertIn(2, dialog._collapsed_buckets)
        self.assertFalse(dialog._team_bucket_lists[2].isVisible())

        # Drop token t1 from Team 1 directly onto collapsed Team 2 header frame
        src_list = dialog._team_bucket_lists[1]
        src_list.setCurrentRow(0)
        mime = src_list.mimeData([src_list.item(0)])
        target_frame = dialog._team_bucket_frames[2]
        move_event = QDragMoveEvent(
            target_frame.rect().center(),
            Qt.DropAction.MoveAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        target_frame.dragMoveEvent(move_event)
        self.assertTrue(move_event.isAccepted())

        drop_event = QDropEvent(
            QPointF(target_frame.rect().center()),
            Qt.DropAction.MoveAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        target_frame.dropEvent(drop_event)
        self.assertTrue(drop_event.isAccepted())
        self.assertEqual(dialog._team_assignments_by_token_id["t1"], 2)
        self.assertTrue(dialog.has_pending_changes())

        # Autoscroll near bottom edge during drag moves scrollbar downward
        scrollbar = dialog._teams_scroll.verticalScrollBar()
        if scrollbar.maximum() > 0:
            scrollbar.setValue(0)
            bottom_global = dialog._teams_scroll.viewport().mapToGlobal(
                QPoint(10, dialog._teams_scroll.viewport().height() - 5)
            )
            with patch.object(QCursor, "pos", return_value=bottom_global):
                dialog._auto_scroll_teams_while_dragging()
            self.assertGreater(scrollbar.value(), 0)

        # Reducing teams to 2 moves Team 8 token to Unassigned; 0 hides buckets
        dialog._set_team_count(2)
        self.assertIsNone(dialog._team_assignments_by_token_id["t3"])
        dialog._set_team_count(0)
        self.assertFalse(dialog._teams_scroll.isVisible())
        self.assertTrue(all(v is None for v in dialog._team_assignments_by_token_id.values()))

    def test_initiative_team_participation_generate_and_manual_controls_sync(self):
        fake_map = _FakeBattleMap(team_count=2)
        dialog = InitiativeManagerDialog(fake_map)
        self.addCleanup(self._dispose, dialog)
        dialog.show()
        QApplication.processEvents()

        # Toggle Team 1 to Reserve
        dialog._team_participation_buttons[1].click()
        self.assertEqual(fake_map.team_participation_calls, [(1, "reserve")])

        # Generate New Token emits signal from themed input dialog
        spy = QSignalSpy(dialog.generateTokenRequested)
        def accept_three():
            popup = QApplication.activeModalWidget()
            if isinstance(popup, QInputDialog):
                popup.setIntValue(3)
                popup.accept()
        QTimer.singleShot(20, accept_three)
        dialog._generate_button.click()
        self.assertEqual(len(spy), 1)
        self.assertEqual(spy[0], ["New Combatant", 3])

        # Open Manual Controls and verify two-way Full Manual sync without double-toggling
        dialog._show_manual_controls()
        manual_dlg = dialog._manual_controls_dialog
        self.assertIsNotNone(manual_dlg)
        self.assertTrue(manual_dlg.property("_v13_themed"))
        manual_dlg._feature_checkboxes["movement_rules"].click()
        self.assertEqual(fake_map.feature_calls, [("movement_rules", True)])

        # Toggling Full Manual ON disables individual checkboxes while preserving movement_rules=True
        dialog._full_manual_button.click()
        self.assertEqual(fake_map.full_manual_calls, [True])
        self.assertTrue(manual_dlg._full_manual_switch.isChecked())
        self.assertFalse(manual_dlg._feature_checkboxes["movement_rules"].isEnabled())
        self.assertTrue(manual_dlg._feature_checkboxes["movement_rules"].isChecked())
        self.assertIn("Full Manual is ON", manual_dlg._status_label.text())

        # Turning Full Manual OFF from ManualControlsDialog restores individual editing without double toggle
        manual_dlg._full_manual_switch.click()
        self.assertEqual(fake_map.full_manual_calls, [True, False])
        self.assertFalse(dialog._full_manual_button.isChecked())
        self.assertTrue(manual_dlg._feature_checkboxes["movement_rules"].isEnabled())
        self.assertTrue(manual_dlg._feature_checkboxes["movement_rules"].isChecked())
        self.assertEqual(fake_map.feature_calls, [("movement_rules", True)])

    def test_manual_controls_signal_blocked_reflection(self):
        calls = []
        initial = {key: (key == "initiative") for key, _, _ in MANUAL_CONTROL_FEATURES}
        dialog = ManualControlsDialog(initial, False, lambda k, v: calls.append((k, v)))
        self.addCleanup(self._dispose, dialog)
        dialog.show()
        QApplication.processEvents()
        self.assertTrue(dialog.property("_v13_themed"))
        self.assertEqual(calls, [])

        updated = dict(initial, combat_automations=True)
        dialog.set_controls_state(updated, True)
        self.assertEqual(calls, [])
        self.assertFalse(dialog._feature_checkboxes["initiative"].isEnabled())
        self.assertTrue(dialog._feature_checkboxes["combat_automations"].isChecked())

        dialog.set_full_manual_enabled(False)
        self.assertEqual(calls, [])
        self.assertTrue(dialog._feature_checkboxes["combat_automations"].isEnabled())
        self.assertTrue(dialog._feature_checkboxes["combat_automations"].isChecked())

    def test_action_resolution_modes_bounds_duration_draft_retention_and_log_only(self):
        dialog = ActionResolutionDialog(
            "Mara",
            "Sentinel",
            "Single Target Attack",
            sequence_context_text="AOE Target 1 of 3",
        )
        self.addCleanup(self._dispose, dialog)
        dialog.show()
        QApplication.processEvents()
        self.assertTrue(dialog.property("_v13_themed"))
        self.assertTrue(dialog.sequence_context_label.isVisible())
        self.assertEqual(dialog.sequence_context_label.text(), "AOE Target 1 of 3")

        for size in (dialog.size(), dialog.minimumSize()):
            dialog.resize(size)
            QApplication.processEvents()
            group = dialog.conditions_group_box
            conditions = dialog.conditions_list_widget.geometry()
            durations = dialog.condition_durations_group_box.geometry()
            self.assertTrue(group.rect().contains(conditions))
            self.assertEqual(conditions.bottom(), durations.bottom())

        # Attack + Hit: Damage enabled, Healing disabled & zeroed
        self.assertTrue(dialog.damage_spinbox.isEnabled())
        self.assertFalse(dialog.healing_spinbox.isEnabled())
        dialog.damage_spinbox.setValue(1200)
        self.assertEqual(dialog.damage_spinbox.value(), 999)

        # Attack + Miss: zeroes and disables Damage
        dialog.outcome_miss_radio.click()
        self.assertFalse(dialog.damage_spinbox.isEnabled())
        self.assertEqual(dialog.damage_spinbox.value(), 0)

        # Switch to Effect + Effect Applied: both Damage and Healing enabled
        dialog.resolution_mode_effect_radio.click()
        self.assertTrue(dialog.damage_spinbox.isEnabled())
        self.assertTrue(dialog.healing_spinbox.isEnabled())
        dialog.damage_spinbox.setValue(12)
        dialog.healing_spinbox.setValue(7)

        # Condition duration draft survives uncheck -> recheck
        blinded_item = dialog.conditions_list_widget.item(0)
        self.assertEqual(blinded_item.text(), "Blinded")
        blinded_item.setCheckState(Qt.CheckState.Checked)
        controls = dialog._condition_duration_controls["Blinded"]
        controls["rounds"].setValue(3)
        controls["anchor"].setCurrentIndex(controls["anchor"].findData("actor"))
        controls["phase"].setCurrentIndex(controls["phase"].findData("start"))

        blinded_item.setCheckState(Qt.CheckState.Unchecked)
        self.assertNotIn("Blinded", dialog._condition_duration_controls)
        blinded_item.setCheckState(Qt.CheckState.Checked)
        restored = dialog._condition_duration_controls["Blinded"]
        self.assertEqual(restored["rounds"].value(), 3)
        self.assertEqual(restored["anchor"].currentData(), "actor")
        self.assertEqual(restored["phase"].currentData(), "start")

        dialog.specific_action_name_edit.setText("Radiant Burst")
        dialog.notes_edit.setPlainText("Line 1\nLine 2")
        data = dialog.get_resolution_data()
        self.assertEqual(data["resolution_mode"], "effect")
        self.assertEqual(data["outcome"], "effect_applied")
        self.assertEqual(data["damage"], 12)
        self.assertEqual(data["healing"], 7)
        self.assertEqual(data["conditions_applied"], {"Blinded"})
        self.assertEqual(
            data["condition_duration_configs"]["Blinded"],
            {"duration_rounds": 3, "tick_anchor": "actor", "tick_phase": "start"},
        )
        self.assertEqual(data["dm_notes"], "Line 1\nLine 2")

        # Separate Ready Action and Log Custom Action hide resolution widgets
        for category, title in (("Ready Action", "Ready Action"), ("Log Custom Action", "Log Custom Action")):
            with self.subTest(category=category):
                log_dialog = ActionResolutionDialog("Mara", None, category, mode="log_only")
                self.addCleanup(self._dispose, log_dialog)
                log_dialog.show()
                self.assertEqual(log_dialog.windowTitle(), title)
                self.assertFalse(log_dialog.resolution_mode_group_box.isVisible())
                self.assertFalse(log_dialog.outcome_group_box.isVisible())
                self.assertFalse(log_dialog.damage_healing_group_box.isVisible())
                self.assertFalse(log_dialog.conditions_group_box.isVisible())
                log_data = log_dialog.get_resolution_data()
                self.assertEqual(log_data["resolution_mode"], "log_only")
                self.assertEqual(log_data["damage"], 0)
                self.assertEqual(log_data["healing"], 0)

    def test_aoe_hit_selection_unchecked_defaults_space_reorder_and_mid_sequence_cancel(self):
        candidates = [
            {"token_id": "t1", "name": "Sentinel", "status": "alive", "ac": 16, "hp": 40, "max_hp": 40, "distance": 2.0},
            {"token_id": "t2", "name": "Bandit", "status": "alive", "ac": 12, "hp": 22, "max_hp": 22, "distance": 3.5},
            {"token_id": "t3", "name": "Mara", "status": "alive", "ac": 16, "hp": 24, "max_hp": 38, "distance": 0.0},
        ]
        dialog = AoeHitSelectionDialog("Mara", (4, 5), candidates)
        self.addCleanup(self._dispose, dialog)
        dialog.show()
        QApplication.processEvents()
        self.assertTrue(dialog.property("_v13_themed"))

        # Checks initially OFF, first row selected, Move Up disabled
        self.assertEqual(dialog.get_selected_token_ids(), [])
        self.assertEqual(dialog.table.currentRow(), 0)
        self.assertFalse(dialog.move_up_button.isEnabled())
        self.assertTrue(dialog.move_down_button.isEnabled())
        self.assertEqual(dialog._count_badge.text(), "0 targets selected")
        self.assertEqual(dialog.table.item(0, 5).text(), "2.00 sq")

        # Space toggles Hit? on row 0; check row 1 and move row 1 up to row 0
        QTest.keyClick(dialog.table, Qt.Key.Key_Space)
        self.assertEqual(dialog.get_selected_token_ids(), ["t1"])
        self.assertEqual(dialog._count_badge.text(), "1 target selected")
        dialog.table.selectRow(1)
        dialog.table.setCurrentCell(1, 1)
        QTest.keyClick(dialog.table, Qt.Key.Key_Space)
        self.assertEqual(dialog.get_selected_token_ids(), ["t1", "t2"])
        self.assertEqual(dialog._count_badge.text(), "2 targets selected")
        dialog.move_up_button.click()
        self.assertEqual(dialog.get_selected_token_ids(), ["t2", "t1"])
        self.assertEqual(dialog.table.item(0, 0).data(TOKEN_ID_ROLE), "t2")

        # BattleMapWidget AOE sequence: confirm 2 hits, accept first, cancel second -> cleans up both dialogs
        battle_map = BattleMapWidget()
        self.addCleanup(self._dispose, battle_map)
        battle_map.tokens_on_map = [
            {"id": "actor", "name": "Mara", "grid_x": 0, "grid_y": 0, "hp": 24, "max_hp": 24, "ac": 16, "status": "alive"},
            {"id": "t1", "name": "Sentinel", "grid_x": 2, "grid_y": 0, "hp": 40, "max_hp": 40, "ac": 16, "status": "alive"},
            {"id": "t2", "name": "Bandit", "grid_x": 3, "grid_y": 0, "hp": 22, "max_hp": 22, "ac": 12, "status": "alive"},
        ]

        def fake_aoe_exec(self_dialog):
            self_dialog.table.item(1, 0).setCheckState(Qt.CheckState.Checked)
            self_dialog.table.item(2, 0).setCheckState(Qt.CheckState.Checked)
            return QDialog.DialogCode.Accepted

        action_calls = []

        def fake_action_exec(self_dialog):
            action_calls.append(self_dialog.target_token_name)
            if len(action_calls) == 1:
                self_dialog.resolution_mode_effect_radio.click()
                self_dialog.damage_spinbox.setValue(5)
                return QDialog.DialogCode.Accepted
            return QDialog.DialogCode.Rejected

        with (
            patch.object(AoeHitSelectionDialog, "exec", fake_aoe_exec),
            patch.object(ActionResolutionDialog, "exec", fake_action_exec),
        ):
            battle_map._open_aoe_hit_selection_for_origin(0, (2, 0))

        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()
        # First cancel reopens once for the same target; second cancel stops the AOE sequence.
        self.assertEqual(action_calls, ["Sentinel", "Bandit", "Bandit"])
        self.assertEqual(battle_map.tokens_on_map[1]["hp"], 35)
        self.assertEqual(battle_map.tokens_on_map[2]["hp"], 22)
        self.assertEqual(battle_map.findChildren(AoeHitSelectionDialog), [])
        self.assertEqual(battle_map.findChildren(ActionResolutionDialog), [])


if __name__ == "__main__":
    unittest.main()
