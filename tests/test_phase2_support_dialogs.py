"""Regression coverage for the five themed Phase 2 support dialogs."""

from datetime import datetime
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from PyQt6.QtCore import QCoreApplication, QEvent, QSettings, QSize, Qt
from PyQt6.QtGui import QAction, QKeySequence
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialog, QMainWindow, QScrollArea, QTextBrowser

from core.updater import InstallContext, PreparedUpdate, ReleaseAsset, UpdateInfo
from ui.dialog_theme import ReadablePopupThemeFilter
from ui.feedback_notes_dialog import FeedbackNotesDialog
from ui.hotkey_settings_dialog import HotkeySettingsDialog, shortcuts_conflict
from ui.main_window import MainWindow
from ui.theme import BrassCheckBox, EnamelButton, LeatherFrame, ScopeBadge, clear_render_caches
from ui.theme.tokens import mono_font
from ui.token_notes_dialog import TokenNotesDialog
from ui.update_dialog import (
    AUTO_UPDATE_CHECK_SETTINGS_KEY,
    UpdateDialog,
    _finalize_managed_thread,
)
from ui.user_manual_content import USER_MANUAL_MARKDOWN
from ui.user_manual_dialog import UserManualDialog


PORTABLE = QKeySequence.SequenceFormat.PortableText
NATIVE = QKeySequence.SequenceFormat.NativeText


def native(text):
    return QKeySequence.fromString(text, PORTABLE).toString(NATIVE)


def enamel(dialog, label):
    return next(button for button in dialog.findChildren(EnamelButton) if button.text() == label)


class Phase2SupportDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.settings = QSettings(str(Path(temp) / "test.ini"), QSettings.Format.IniFormat)
        self.enterContext(patch("ui.window_geometry._settings", return_value=self.settings))
        self.addCleanup(clear_render_caches)

    def show_dialog(self, dialog):
        self.addCleanup(self.dispose_widget, dialog)
        dialog.show()
        self.app.processEvents()
        return dialog

    def dispose_widget(self, widget):
        widget.hide()
        widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def make_update_dialog(self):
        return UpdateDialog(settings=self.settings, auto_start_check=False)

    def test_theme_ownership_for_all_dialogs(self):
        legacy_filter = ReadablePopupThemeFilter(self.app)
        self.app.installEventFilter(legacy_filter)
        self.addCleanup(legacy_filter.deleteLater)
        self.addCleanup(self.app.removeEventFilter, legacy_filter)
        factories = (
            lambda: HotkeySettingsDialog([], {}),
            lambda: TokenNotesDialog(""),
            FeedbackNotesDialog,
            UserManualDialog,
            self.make_update_dialog,
        )
        with patch("ui.dialog_theme.apply_readable_dialog_theme") as legacy_theme:
            for factory in factories:
                dialog = factory()
                with self.subTest(dialog=type(dialog).__name__):
                    stylesheet = dialog.styleSheet()
                    self.show_dialog(dialog)
                    self.assertIs(dialog.property("_v13_themed"), True)
                    self.assertFalse(dialog.property("_legacy_themed"))
                    self.assertEqual(dialog.styleSheet(), stylesheet)
                    self.assertIsNotNone(dialog.findChild(LeatherFrame))
                    dialog.hide()
            legacy_theme.assert_not_called()

    def make_hotkey_host(self):
        host = MainWindow.__new__(MainWindow)
        QMainWindow.__init__(host)
        self.addCleanup(self.dispose_widget, host)
        host._hotkey_settings = self.settings
        host._hotkey_action_order = []
        host._hotkey_actions = {}
        host._custom_hotkeys = {}
        for action_id in ("save", "initiative", "manual"):
            action = QAction(action_id.title(), host)
            if action_id == "save":
                action.setShortcuts([QKeySequence.fromString(text, PORTABLE)
                                     for text in ("Ctrl+S", "Ctrl+K, Ctrl+S", "F6")])
            host._register_hotkey_action(action_id, "File" if action_id == "save" else "View", action)
        return host

    def test_hotkeys_round_trip_through_real_settings_and_actions(self):
        host = self.make_hotkey_host()
        sequence = "Ctrl+K, Ctrl+I"
        self.settings.setValue("hotkeys/initiative", sequence)
        host._load_custom_hotkeys()
        dialog = self.show_dialog(HotkeySettingsDialog(
            host._build_hotkey_dialog_entries(), host._build_reserved_shortcut_map()
        ))
        self.assertEqual(dialog._table.item(0, 2).text(),
                         "; ".join(native(text) for text in ("Ctrl+S", "Ctrl+K, Ctrl+S", "F6")))
        self.assertEqual(dialog._table.item(1, 3).text(), native(sequence))
        dialog._table.selectRow(1)
        self.assertEqual(dialog._shortcut_editor.keySequence().count(), 2)
        # Capture a fresh chord via the Qt editor.
        editor = dialog._shortcut_editor
        editor.setFocus()
        QTest.keyClick(editor, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(editor, Qt.Key.Key_M, Qt.KeyboardModifier.ControlModifier)
        QTest.qWait(1100)
        edited = "Ctrl+K, Ctrl+M"
        self.assertEqual(dialog._table.item(1, 3).text(), native(edited))
        self.assertEqual(dialog.get_shortcuts()["initiative"], edited)
        enamel(dialog, "Save").click()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.assertTrue(host._save_custom_hotkeys(dialog.get_shortcuts()))
        self.assertEqual(self.settings.value("hotkeys/initiative"), edited)

        restarted = self.make_hotkey_host()
        restarted._load_custom_hotkeys()
        action = restarted._hotkey_actions["initiative"]["action"]
        self.assertEqual(action.shortcut().toString(PORTABLE), edited)
        self.assertEqual(len(restarted._hotkey_actions["save"]["action"].shortcuts()), 3)

    def test_hotkey_conflicts_clear_selected_and_cancel(self):
        host = self.make_hotkey_host()
        duplicate = "Ctrl+I"
        reserved = "Ctrl+K, Ctrl+S"
        self.settings.setValue("hotkeys/initiative", duplicate)
        host._load_custom_hotkeys()
        dialog = self.show_dialog(HotkeySettingsDialog(
            host._build_hotkey_dialog_entries(), host._build_reserved_shortcut_map()
        ))
        dialog._table.selectRow(2)
        for shortcut, phrase in ((duplicate, "assigned to both"), (reserved, "reserved by")):
            with self.subTest(shortcut=shortcut):
                dialog._shortcut_editor.setKeySequence(QKeySequence.fromString(shortcut, PORTABLE))
                banner = dialog._validation_banner
                self.assertTrue(banner.isVisible())
                self.assertIs(banner.property("themeError"), True)
                self.assertIn(native(shortcut), banner.accessibleName())
                self.assertIn(phrase, banner.accessibleName())
                self.assertFalse(enamel(dialog, "Save").isEnabled())
                # Direct accept() must also refuse conflicting shortcuts.
                dialog.accept()
                self.assertTrue(dialog.isVisible())
                self.assertEqual(dialog.result(), 0)
        # Prefix-shadowing chord vs shorter binding must conflict in both directions,
        # while two sibling chords with distinct second strokes remain allowed.
        self.assertTrue(shortcuts_conflict("Ctrl+K", "Ctrl+K, Ctrl+I"))
        self.assertTrue(shortcuts_conflict("Ctrl+K, Ctrl+I", "Ctrl+K"))
        self.assertFalse(shortcuts_conflict("Ctrl+K, Ctrl+I", "Ctrl+K, Ctrl+D"))
        dialog._shortcut_editor.setKeySequence(QKeySequence.fromString("Ctrl+K", PORTABLE))
        self.assertTrue(dialog._validation_banner.isVisible())
        self.assertFalse(enamel(dialog, "Save").isEnabled())
        dialog.accept()
        self.assertTrue(dialog.isVisible())
        self.assertTrue(bool(host._find_hotkey_conflict_message({"manual": "Ctrl+K"})))
        # Sibling chord Ctrl+K, Ctrl+D does not conflict with reserved Ctrl+K, Ctrl+S.
        dialog._shortcut_editor.setKeySequence(QKeySequence.fromString("Ctrl+K, Ctrl+D", PORTABLE))
        self.assertTrue(dialog._validation_banner.isHidden())
        self.assertTrue(enamel(dialog, "Save").isEnabled())
        enamel(dialog, "Clear Selected").click()
        self.assertEqual(dialog.get_shortcuts()["manual"], "")
        self.assertEqual(dialog._table.item(2, 3).text(), "-")
        self.assertTrue(dialog._shortcut_editor.keySequence().isEmpty())
        self.assertTrue(dialog._validation_banner.isHidden())
        self.assertTrue(enamel(dialog, "Save").isEnabled())
        enamel(dialog, "Cancel").click()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
        self.assertEqual(self.settings.value("hotkeys/initiative"), duplicate)

    def test_token_notes_scope_and_plain_text_save_or_cancel(self):
        notes = "Keep watch.\nDo not open the gate."
        dialog = self.show_dialog(TokenNotesDialog(""))
        badge = dialog.findChild(ScopeBadge)
        self.assertEqual((badge.text(), badge.kind), ("This Encounter Only", "encounter"))
        dialog._notes_edit.insertPlainText(notes)
        self.assertTrue(badge.isVisible())
        self.assertEqual(dialog.get_notes(), notes)
        enamel(dialog, "Save Notes").click()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)

        dialog = self.show_dialog(TokenNotesDialog(notes))
        dialog._notes_edit.clear()
        self.assertEqual(dialog.get_notes(), "")
        enamel(dialog, "Save Notes").click()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        dialog = self.show_dialog(TokenNotesDialog(notes))
        enamel(dialog, "Cancel").click()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
        self.assertTrue(self.settings.contains("window_geometry/token_notes"))

        # Untouched CRLF / NBSP text must be returned verbatim on Save without Qt normalization.
        tricky = "Guard\u00a0post\r\nEast\u00a0gate"
        dialog = self.show_dialog(TokenNotesDialog(tricky))
        enamel(dialog, "Save Notes").click()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(dialog.get_notes(), tricky)

    def test_feedback_form_live_preview_clipboard_and_file_at_minimum_size(self):
        fake_clipboard = MagicMock()
        with (
            patch("ui.feedback_notes_dialog.datetime", wraps=datetime) as clock,
            patch("ui.feedback_notes_dialog.QApplication.clipboard", return_value=fake_clipboard),
        ):
            clock.now.return_value = datetime(2026, 12, 5, 10, 0)
            dialog = FeedbackNotesDialog()
            dialog.resize(760, 620)
            self.show_dialog(dialog)
            self.assertEqual(dialog.size(), QSize(760, 620))
            form_scroll = dialog.findChild(QScrollArea)
            self.assertGreater(form_scroll.verticalScrollBar().maximum(), 0)
            self.assertEqual(form_scroll.horizontalScrollBar().maximum(), 0)
            for multiline in (dialog.steps_edit, dialog.expected_edit, dialog.actual_edit, dialog.error_text_edit):
                self.assertTrue(multiline.tabChangesFocus())
            fields = (
                (dialog.issue_type_combo.setCurrentText, "Usability Issue"),
                (dialog.severity_combo.setCurrentText, "High"),
                (dialog.summary_edit.setText, "Summary text"),
                (dialog.workflow_edit.setText, "Live battle"),
                (dialog.steps_edit.setPlainText, "First\nSecond"),
                (dialog.expected_edit.setPlainText, "Expected text"),
                (dialog.actual_edit.setPlainText, "Actual text"),
                (dialog.error_text_edit.setPlainText, "Log text"),
                (dialog.reported_by_edit.setText, "DM session"),
            )
            for setter, value in fields:
                setter(value)
                preview = dialog.preview_edit.toPlainText()
                self.assertIn(value, preview)
                self.assertEqual(preview, dialog._build_report_text())
            self.assertTrue(dialog.preview_edit.isReadOnly())
            self.assertEqual(dialog.preview_edit.font().family(), mono_font().family())
            # Advance clock after preview rendered: Copy and Save must still match the visible preview.
            clock.now.return_value = datetime(2026, 12, 5, 10, 5, 30)
            with patch("ui.feedback_notes_dialog.build_themed_message_box") as alert:
                dialog.copy_button.click()
                fake_clipboard.setText.assert_called_once_with(preview)
                alert.return_value.exec.assert_called_once()
                report = Path(self.settings.fileName()).with_name("feedback.txt")
                with patch("ui.feedback_notes_dialog.QFileDialog.getSaveFileName",
                           return_value=(str(report), "")):
                    dialog.save_button.click()
                self.assertEqual(report.read_text(encoding="utf-8"), preview)
                with patch("ui.feedback_notes_dialog.QFileDialog.getSaveFileName",
                           return_value=(str(report.parent), "")):
                    dialog.save_button.click()
                self.assertEqual(alert.call_args.args[1], "Save Error")

    def test_manual_content_and_jumps_in_markdown_and_plain_text(self):
        class PlainBrowser(QTextBrowser):
            setMarkdown = None

        expected_document = QTextBrowser()
        self.addCleanup(self.dispose_widget, expected_document)
        expected_document.setMarkdown(USER_MANUAL_MARKDOWN)
        for fallback in (False, True):
            with self.subTest(plain_text_fallback=fallback):
                with patch("ui.user_manual_dialog.QTextBrowser",
                           PlainBrowser if fallback else QTextBrowser):
                    dialog = self.show_dialog(UserManualDialog())
                browser = dialog.manual_browser
                self.assertFalse(browser.openExternalLinks())
                self.assertTrue(browser.isReadOnly())
                expected = USER_MANUAL_MARKDOWN if fallback else expected_document.toPlainText()
                self.assertEqual(browser.toPlainText(), expected)
                for label, heading in (
                    ("Quick Start", "2) Quick Start Workflow"),
                    ("Live Combat", "9) DM Session Controls (Presentation-Time Runtime Controls)"),
                    ("Shortcuts", "8) Hotkey Settings"),
                    ("Troubleshooting", "14) Common Troubleshooting"),
                ):
                    enamel(dialog, label).click()
                    self.assertEqual(browser.textCursor().block().text().lstrip("# "), heading)
                    self.assertGreater(browser.verticalScrollBar().value(), 0)
                    self.assertLessEqual(abs(browser.cursorRect().top()), 2)
                    self.assertTrue(browser.hasFocus())

    def test_manual_update_actions_share_one_row(self):
        info = UpdateInfo("1.3.0", "1.3.1", True, "Notes", "", "", "darwin-arm64", None)
        dialog = self.show_dialog(UpdateDialog(
            settings=self.settings, preloaded_update=info, auto_start_check=False,
        ))
        dialog.resize(540, 420)
        self.app.processEvents()
        self.assertTrue(dialog.primary_button.isHidden())
        self.assertTrue(dialog.skip_version_button.isVisible())
        self.assertEqual(dialog.skip_version_button.y(), dialog.cancel_or_close_button.y())

    def test_update_semantic_controls_across_ready_available_download_and_error(self):
        context = InstallContext(True, "darwin-arm64", True, False, None)
        dialog = self.show_dialog(UpdateDialog(
            settings=self.settings, install_context=context, auto_start_check=False,
        ))
        dialog.resize(540, 420)
        self.assertEqual(dialog.check_again_button.variant, "accent")
        self.assertTrue(dialog.check_again_button.isVisible())
        self.assertTrue(dialog.notes_edit.isHidden())
        self.assertIsInstance(dialog.auto_check_checkbox, BrassCheckBox)
        dialog.auto_check_checkbox.click()
        self.assertFalse(self.settings.value(AUTO_UPDATE_CHECK_SETTINGS_KEY, type=bool))
        info = UpdateInfo(
            "1.2.5", "1.3.0", True, "Stitched leather and enamel", "", "", "darwin-arm64",
            ReleaseAsset("", "a" * 64, "macos_app_zip", 50_016_051),
        )
        dialog._apply_update_info(info)
        self.app.processEvents()
        self.assertEqual(dialog.version_label.text(), "v1.2.5 → v1.3.0 · 47.7 MB")
        self.assertTrue(dialog.notes_edit.isVisible())
        self.assertEqual(dialog.notes_edit.toPlainText(), info.notes)
        self.assertIs(dialog.notice_label.property("themeOverride"), True)
        self.assertEqual(dialog.primary_button.icon_name, "download-update")
        self.assertEqual(dialog.cancel_or_close_button.text(), "Later")
        for button in (dialog.open_release_button, dialog.skip_version_button, dialog.primary_button):
            self.assertGreaterEqual(button.width(), button.sizeHint().width())

        with patch("ui.update_dialog.start_managed_thread") as start:
            dialog.primary_button.click()
            start.assert_called_once_with(dialog._download_thread)
        self.assertTrue(dialog.progress_bar.isVisible())
        self.assertEqual(dialog.cancel_or_close_button.variant, "destructive")
        self.app.processEvents()
        self.assertEqual(dialog.size(), QSize(540, 420))
        self.assertGreaterEqual(dialog.cancel_or_close_button.width(),
                                dialog.cancel_or_close_button.sizeHint().width())
        dialog._on_download_progress(dialog._active_download_id, 50, 100)
        self.assertEqual(dialog.progress_bar.value(), 50)
        dialog._on_download_failed(dialog._active_download_id, "Network unavailable")
        self.assertTrue(dialog.progress_bar.isHidden())
        self.assertTrue(dialog.primary_button.isEnabled())
        self.assertEqual(dialog.primary_button.text(), "Retry Download")
        self.assertEqual(dialog.cancel_or_close_button.variant, "secondary")
        self.assertIn("Network unavailable", dialog.status_label.text())
        dialog._on_check_failed("Server unreachable")
        self.assertTrue(dialog.check_again_button.isVisible())
        self.assertTrue(dialog.notes_edit.isHidden())
        self.assertEqual(dialog.headline_label.text(), "Update Check Failed")
        dialog.reject()

    def test_update_close_race_cleans_unclaimed_staging_and_finalizes_idempotently(self):
        context = InstallContext(True, "darwin-arm64", True, False, None)
        info = UpdateInfo(
            "1.2.5", "1.3.0", True, "Notes", "", "", "darwin-arm64",
            ReleaseAsset("https://example.invalid/app.zip", "a" * 64, "macos_app_zip", 1024),
        )
        dialog = self.show_dialog(UpdateDialog(
            settings=self.settings, install_context=context, preloaded_update=info, auto_start_check=False,
        ))
        staging_dir = Path(self.settings.fileName()).with_name("staged_pkg")
        staging_dir.mkdir(parents=True, exist_ok=True)
        payload = staging_dir / "DND Campaign Presenter.app"
        payload.write_text("mock", encoding="utf-8")

        ready_to_emit = threading.Event()
        allow_finish = threading.Event()

        def fake_download(_info, progress_callback=None, cancel_check=None):
            ready_to_emit.set()
            allow_finish.wait(timeout=3.0)
            return PreparedUpdate(
                version="1.3.0",
                kind="macos_app_zip",
                downloaded_path=payload,
                staging_dir=staging_dir,
                extracted_app_path=payload,
            )

        with patch("ui.update_dialog.download_and_verify_update", side_effect=fake_download):
            dialog.primary_button.click()
            worker = dialog._download_thread
            self.assertTrue(ready_to_emit.wait(timeout=3.0))
            allow_finish.set()
            # Close the dialog immediately as the worker finishes.
            dialog.reject()
            self.assertTrue(worker.wait(3000))
            QCoreApplication.sendPostedEvents(None, QEvent.Type.MetaCall)
            self.app.processEvents()
            # Calling finalizer again even after deferred delete must stay idempotent.
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            _finalize_managed_thread(worker)

        self.assertFalse(staging_dir.exists())


if __name__ == "__main__":
    unittest.main()
