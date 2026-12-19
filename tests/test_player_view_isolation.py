from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from PyQt6.QtCore import QSettings, QSize
from PyQt6.QtGui import QColor, QImage, QPixmap
from PyQt6.QtWidgets import QApplication, QDialog, QMenu, QVBoxLayout, QWidget

from ui.battle_map_widget import BattleMapWidget, FOG_MODE_ALL
from ui.dialog_theme import apply_readable_dialog_theme, install_readable_popup_theme
from ui.main_window import BATTLE_MAP_VIEW_INDEX, MainWindow
from ui.player_view_window import PlayerViewWindow
from ui.theme import apply_v13_theme


def _get_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_solid_png(path: Path, color: str, size: tuple[int, int] = (200, 150)) -> str:
    img = QImage(size[0], size[1], QImage.Format.Format_ARGB32)
    img.fill(QColor(color))
    assert img.save(str(path))
    return str(path)


class TestPlayerViewIsolation(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._prev_default_format = QSettings.defaultFormat()
        probe = QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "__probe_org__", "__probe_app__")
        cls._prev_ini_user_path = str(Path(probe.fileName()).parent.parent)
        cls._settings_tmp = tempfile.TemporaryDirectory(prefix="dnd-isolation-settings-")
        QSettings.setPath(
            QSettings.Format.IniFormat,
            QSettings.Scope.UserScope,
            cls._settings_tmp.name,
        )
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        cls.app = _get_app()
        cls._had_popup_filter = cls.app.property("_readable_popup_theme_filter") is not None
        install_readable_popup_theme(cls.app)

    @classmethod
    def tearDownClass(cls) -> None:
        if not cls._had_popup_filter:
            filt = cls.app.property("_readable_popup_theme_filter")
            if filt is not None:
                cls.app.removeEventFilter(filt)
                cls.app.setProperty("_readable_popup_theme_filter", None)
        QSettings.setPath(
            QSettings.Format.IniFormat,
            QSettings.Scope.UserScope,
            cls._prev_ini_user_path,
        )
        QSettings.setDefaultFormat(cls._prev_default_format)
        cls._settings_tmp.cleanup()

    def _create_isolated_main_window(self) -> MainWindow:
        with (
            patch.object(MainWindow, "_is_mixer_ready", return_value=True),
            patch("ui.main_window.QTimer.singleShot", lambda *_args, **_kwargs: None),
        ):
            mw = MainWindow(audio_startup_error=None)

        def _cleanup() -> None:
            mw.is_presentation_session_active = False
            mw.player_battle_sync_timer.stop()
            mw.player_battle_refresh_debounce_timer.stop()
            if mw.player_view_window is not None:
                mw.player_view_window.close()
                mw.player_view_window.deleteLater()
            mw.hide()
            mw.deleteLater()
            QApplication.processEvents()

        self.addCleanup(_cleanup)
        return mw

    def test_grab_player_view_snapshot_never_leaks_dm_child_overlay(self) -> None:
        with tempfile.TemporaryDirectory(prefix="dnd-isolation-map-") as tmpdir:
            map_path = _make_solid_png(Path(tmpdir) / "map.png", "#1f3322")
            battle = BattleMapWidget()
            self.addCleanup(battle.close)
            battle.resize(400, 300)
            battle.load_encounter(
                {
                    "name": "Isolation Test",
                    "map_tiers": [
                        {
                            "id": "stage_1",
                            "name": "Stage 1",
                            "map_path": map_path,
                            "show_grid": False,
                            "grid_size": 50,
                            "tokens": [],
                        }
                    ],
                }
            )
            dm_overlay = QWidget(battle)
            dm_overlay.setGeometry(0, 0, 400, 300)
            dm_overlay.setStyleSheet("background-color: #9A7844;")
            dm_overlay.show()
            battle.show()

            snapshot = battle.grab_player_view_snapshot()
            self.assertFalse(snapshot.isNull())
            img = snapshot.toImage()
            center_pixel = img.pixelColor(img.width() // 2, img.height() // 2)
            self.assertNotEqual(center_pixel.name().lower(), "#9a7844")
            self.assertEqual(center_pixel.name().lower(), "#1f3322")

    def test_forced_null_render_clears_to_black_after_same_stage_hide_or_fog(self) -> None:
        with tempfile.TemporaryDirectory(prefix="dnd-isolation-mw-") as tmpdir:
            map_path = _make_solid_png(Path(tmpdir) / "map.png", "#224466", (200, 200))
            token_path = _make_solid_png(Path(tmpdir) / "tok.png", "#ff2222", (64, 64))
            mw = self._create_isolated_main_window()
            mw.player_view_window = PlayerViewWindow()
            mw.player_view_window.resize(200, 200)
            mw.is_presentation_session_active = True
            mw.active_encounter_clip_id = "enc-1"
            mw.stacked_widget.setCurrentIndex(BATTLE_MAP_VIEW_INDEX)
            mw.battle_map_widget.resize(200, 200)
            mw.battle_map_widget.load_encounter(
                {
                    "name": "Same Stage Hide Test",
                    "map_tiers": [
                        {
                            "id": "stage_1",
                            "name": "Stage 1",
                            "map_path": map_path,
                            "show_grid": False,
                            "grid_size": 50,
                            "tokens": [
                                {
                                    "id": "tok-1",
                                    "name": "Scout",
                                    "path": token_path,
                                    "grid_x": 1,
                                    "grid_y": 1,
                                    "player_visibility": "visible",
                                }
                            ],
                        }
                    ],
                }
            )
            dm_overlay = QWidget(mw.battle_map_widget)
            dm_overlay.setGeometry(0, 0, 200, 200)
            dm_overlay.setStyleSheet("background-color: #9A7844;")
            dm_overlay.show()
            mw.battle_map_widget.show()
            mw.player_view_window.show()

            # Render initial visible token frame.
            mw._sync_player_battle_snapshot()
            self.assertIsNotNone(mw.player_view_window._current_pixmap)

            # Hide token on same stage, then force next render to fail -> MUST clear to black.
            mw.battle_map_widget.tokens_on_map[0]["player_visibility"] = "hidden"
            with patch.object(
                mw.battle_map_widget,
                "render_player_follow_camera_frame",
                return_value=QPixmap(),
            ):
                mw._sync_player_battle_snapshot()
            self.assertIsNone(mw.player_view_window._current_pixmap)
            self.assertEqual(mw.player_view_window.display_label.text(), "Encounter in progress...")
            grabbed = mw.player_view_window.grab().toImage()
            self.assertEqual(grabbed.pixelColor(2, 2).name().lower(), "#000000")

            # Re-render valid frame, then paint opaque fog and force null render -> MUST clear to black.
            mw._sync_player_battle_snapshot()
            self.assertIsNotNone(mw.player_view_window._current_pixmap)
            mw.battle_map_widget.fog_squares = {(1, 1): {"mode": FOG_MODE_ALL, "color": "#101010"}}
            with patch.object(
                mw.battle_map_widget,
                "render_player_follow_camera_frame",
                return_value=QPixmap(),
            ):
                mw._sync_player_battle_snapshot()
            self.assertIsNone(mw.player_view_window._current_pixmap)
            self.assertEqual(mw.player_view_window.display_label.text(), "Encounter in progress...")

    def test_locked_stage_uses_its_own_grid_and_clears_on_missing_stage(self) -> None:
        with tempfile.TemporaryDirectory(prefix="dnd-isolation-stage-") as tmpdir:
            stage1_map = _make_solid_png(Path(tmpdir) / "stage1.png", "#226622", (200, 200))
            stage2_map = _make_solid_png(Path(tmpdir) / "stage2.png", "#662222", (200, 200))
            red_token = _make_solid_png(Path(tmpdir) / "red_token.png", "#ff1111", (50, 50))
            mw = self._create_isolated_main_window()
            mw.player_view_window = PlayerViewWindow()
            mw.player_view_window.resize(200, 200)
            mw.is_presentation_session_active = True
            mw.active_encounter_clip_id = "enc-2"
            mw.stacked_widget.setCurrentIndex(BATTLE_MAP_VIEW_INDEX)
            mw.battle_map_widget.resize(200, 200)
            mw.battle_map_widget.load_encounter(
                {
                    "name": "Locked Stage Grid Test",
                    "map_tiers": [
                        {
                            "id": "stage_1",
                            "name": "Stage 1",
                            "map_path": stage1_map,
                            "show_grid": False,
                            "grid_size": 50,
                            "grid_offset_x": 0,
                            "grid_offset_y": 0,
                            "fog_squares": [{"grid_x": 1, "grid_y": 1, "mode": FOG_MODE_ALL, "color": "#111111"}],
                            "tokens": [
                                {
                                    "id": "fogged-tok",
                                    "name": "Hidden Ambush",
                                    "path": red_token,
                                    "grid_x": 1,
                                    "grid_y": 1,
                                    "player_visibility": "visible",
                                }
                            ],
                        },
                        {
                            "id": "stage_2",
                            "name": "Stage 2",
                            "map_path": stage2_map,
                            "show_grid": False,
                            "grid_size": 20,
                            "grid_offset_x": 10,
                            "grid_offset_y": 10,
                            "fog_squares": [],
                            "tokens": [],
                        },
                    ],
                }
            )
            mw.battle_map_widget.show()
            mw.player_view_window.show()

            # Lock audience to Stage 1 (50px grid, fog + red token at cell (1,1) = pixels 50..100),
            # then switch DM view to Stage 2 (20px grid) with an active movement selection.
            mw.player_battle_follow_dm_stage = False
            mw.player_battle_locked_stage_id = "stage_1"
            mw.battle_map_widget.switch_to_tier("stage_2")
            mw.battle_map_widget.is_selecting_move_target = True
            mw.battle_map_widget.highlighted_movement_squares = {(0, 0)}
            mw._sync_player_battle_snapshot()

            pix = mw.player_view_window._current_pixmap
            self.assertIsNotNone(pix)
            img = pix.toImage()
            # (75, 75) is center of Stage 1's 50px cell (1,1): MUST be fogged (not green map or red token).
            self.assertNotEqual(img.pixelColor(75, 75).name().lower(), "#226622")
            self.assertNotEqual(img.pixelColor(75, 75).name().lower(), "#ff1111")
            # Red token MUST NOT leak anywhere outside its fog cell (e.g. Stage 2's 20px cell (1,1) around (40,40)).
            for px in range(0, img.width(), 5):
                for py in range(0, img.height(), 5):
                    color = img.pixelColor(px, py)
                    self.assertFalse(
                        color.red() > 200 and color.green() < 50 and color.blue() < 50,
                        f"Fogged red token leaked at ({px}, {py}): {color.name()}",
                    )
            # (25, 25) is inside Stage 1's unfogged cell (0,0) and MUST NOT show Stage 2's red map or move highlight.
            self.assertEqual(img.pixelColor(25, 25).name().lower(), "#226622")

            # Unresolvable locked stage ID MUST clear to black rather than exposing DM's Stage 2.
            mw.player_battle_locked_stage_id = "deleted_stage"
            mw._sync_player_battle_snapshot()
            self.assertIsNone(mw.player_view_window._current_pixmap)
            self.assertEqual(mw.player_view_window.display_label.text(), "Encounter in progress...")

    def test_popup_filters_respect_v13_legacy_and_audience_boundaries(self) -> None:
        root = QWidget()
        self.addCleanup(root.close)
        apply_v13_theme(root, "dark")

        # 1) Audience view descendant inside a v1.3 root stays untouched.
        audience_host = QWidget(root)
        audience_host.setLayout(QVBoxLayout())
        audience_view = PlayerViewWindow(audience_host)
        self.addCleanup(audience_view.close)
        audience_view.show()
        self.assertIsNot(audience_view.property("_v13_themed"), True)
        self.assertEqual(audience_view.styleSheet(), "background-color: black;")

        # 2) Explicitly legacy-themed dialog under a v1.3 root is NOT overwritten by _OwnedPopupTheme.
        legacy_child = QDialog(root)
        self.addCleanup(legacy_child.close)
        apply_readable_dialog_theme(legacy_child)
        legacy_child.show()
        self.assertIsNot(legacy_child.property("_v13_themed"), True)
        self.assertIn("#f3f3f3", legacy_child.styleSheet())

        # 3) Unstyled legacy dialog outside v1.3 still gets ReadablePopupThemeFilter.
        legacy_dialog = QDialog()
        self.addCleanup(legacy_dialog.close)
        legacy_dialog.show()
        self.assertIn("#f3f3f3", legacy_dialog.styleSheet())

        # 4) v1.3-marked dialog/menu is skipped by ReadablePopupThemeFilter.
        v13_dialog = QDialog()
        self.addCleanup(v13_dialog.close)
        v13_dialog.setProperty("_v13_themed", True)
        v13_dialog.show()
        self.assertEqual(v13_dialog.styleSheet().strip(), "")

        v13_menu = QMenu()
        self.addCleanup(v13_menu.close)
        v13_menu.setProperty("_v13_themed", True)
        v13_menu.show()
        self.assertEqual(v13_menu.styleSheet().strip(), "")


if __name__ == "__main__":
    unittest.main()
