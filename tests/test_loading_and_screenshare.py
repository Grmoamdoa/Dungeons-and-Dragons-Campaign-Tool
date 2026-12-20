from io import BytesIO
import json
import math
import os
import shutil
import stat
import struct
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from PyQt6.QtCore import QRectF, QSettings, QSize
from PyQt6.QtGui import QColor, QHideEvent, QImage, QImageReader
from PyQt6.QtWidgets import QApplication, QMessageBox, QWidget

from core import project_io as io
from ui.asset_bin import AssetBinWidget
from ui.battle_map_widget import BattleMapWidget
from ui.hotkey_settings_dialog import HotkeySettingsDialog
from ui.main_window import MainWindow


class PackageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "test.dcp"

    def test_roundtrip_only_display_files(self):
        paths = []
        for i, name in enumerate(("Map.png", "map.png", "MAP.png")):
            path = self.root / str(i) / name
            path.parent.mkdir()
            path.write_bytes(bytes([i]))
            paths.append(str(path))
        io.save_project_package(str(self.path), {"assets": {"images": paths}})
        loaded = io.load_project_file(str(self.path))
        self.addCleanup(shutil.rmtree, loaded.extracted_dir)
        files = list(map(Path, loaded.project_data["assets"]["images"]))
        self.assertEqual([p.name for p in files], ["Map.png", "map_2.png", "MAP_3.png"])
        self.assertEqual([p.read_bytes() for p in files], [bytes([i]) for i in range(3)])
        root = Path(loaded.extracted_dir)
        self.assertEqual(set(root.rglob("*")), {root / "assets_display", *files})

    def test_legacy_json(self):
        self.path.write_text('{"name":"legacy"}')
        self.assertEqual(io.load_project_file(str(self.path)), io.LoadedProject({"name": "legacy"}))

    def write_package(self, manifest):
        with zipfile.ZipFile(self.path, "w") as archive:
            if manifest is not None:
                archive.writestr("manifest.json", manifest)
            archive.writestr("a", b"123")
            archive.writestr("b", b"456")
            archive.writestr("folder/", b"")
            link = zipfile.ZipInfo("link")
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(link, "a")

    def assert_rejected(self):
        temp = self.root / "extract"
        temp.mkdir()
        with patch.object(io.tempfile, "mkdtemp", return_value=str(temp)), self.assertRaises(ValueError):
            io.load_project_file(str(self.path))
        self.assertFalse(temp.exists())

    def manifest(self, second):
        return json.dumps({"package_format": io.PACKAGE_FORMAT,
                           "asset_index": {"one": {"filename": "a"}, "two": second}})

    def test_validation_precedes_any_output(self):
        invalid = [None, "{", "[]", "{}", '{"package_format":"dcp_package_v1","asset_index":[]}',
                   self.manifest(None), self.manifest({})]
        invalid.extend(self.manifest({"filename": path}) for path in (
            "", 3, "/a", "C:a", "C:/a", "../a", "x/../a", r"x\..\a", "link", "folder/", "missing"))
        for raw in invalid:
            with self.subTest(raw=raw):
                self.write_package(raw)
                with patch("core.project_io.open", create=True, side_effect=AssertionError("unexpected disk output")):
                    self.assert_rejected()

    def test_stream_longer_than_header_is_bounded(self):
        self.write_package(self.manifest({"filename": "b"}))
        original = zipfile.ZipFile.open

        def open_stream(archive, member, *args, **kwargs):
            if member.filename == "b":
                return BytesIO(b"oversized")
            return original(archive, member, *args, **kwargs)

        with patch.object(zipfile.ZipFile, "open", open_stream), patch.object(io, "MAX_EXTRACTED_ASSET_BYTES", 3):
            self.assert_rejected()

    def test_stream_limits_cleanup(self):
        self.write_package(self.manifest({"filename": "b"}))
        for key, limit in (("MAX_MANIFEST_BYTES", 4), ("MAX_EXTRACTED_ASSET_BYTES", 2),
                           ("MAX_TOTAL_EXTRACTED_BYTES", 5)):
            with self.subTest(key=key), patch.object(io, key, limit):
                self.assert_rejected()

    def test_save_enforces_size_limits_without_clobbering_and_legacy_override_opens(self):
        small_a = self.root / "small_a.png"
        small_b = self.root / "small_b.png"
        small_a.write_bytes(b"1234")
        small_b.write_bytes(b"5678")
        io.save_project_package(str(self.path), {"version": "1.5", "assets": {"images": [str(small_a)]}})
        original_bytes = self.path.read_bytes()

        for key, limit in (
            ("MAX_MANIFEST_BYTES", 10),
            ("MAX_EXTRACTED_ASSET_BYTES", 3),
            ("MAX_TOTAL_EXTRACTED_BYTES", 6),
        ):
            with self.subTest(key=key), patch.object(io, key, limit):
                with self.assertRaises(io.PackageSizeLimitError):
                    io.save_project_package(
                        str(self.path),
                        {"version": "1.5", "assets": {"images": [str(small_a), str(small_b)]}},
                    )
                self.assertEqual(self.path.read_bytes(), original_bytes)

        # Oversized legacy package saved without limits is rejected by default,
        # but remains readable when explicitly opened with enforce_size_limits=False.
        oversized = self.root / "legacy_oversized.dcp"
        io.save_project_package(
            str(oversized),
            {"version": "1.5", "assets": {"images": [str(small_a), str(small_b)]}},
            enforce_size_limits=False,
        )
        with patch.object(io, "MAX_TOTAL_EXTRACTED_BYTES", 6):
            with self.assertRaises(io.PackageSizeLimitError):
                io.load_project_file(str(oversized))
            loaded = io.load_project_file(str(oversized), enforce_size_limits=False)
            self.addCleanup(shutil.rmtree, loaded.extracted_dir)
            self.assertEqual(len(loaded.project_data["assets"]["images"]), 2)

    def test_windows_illegal_and_reserved_display_names_sanitize_and_fallback(self):
        manifest = {
            "package_format": io.PACKAGE_FORMAT,
            "version": "1.5",
            "assets": {
                "images": ["asset://a0", "asset://a1", "asset://a2", "asset://a3", "asset://a4"],
            },
            "asset_index": {
                "a0": {"filename": "assets/a0000.png", "original_name": "Map?.png"},
                "a1": {"filename": "assets/a0001.png", "original_name": "CON.png"},
                "a2": {"filename": "assets/a0002.png", "original_name": "aux.tar.png"},
                "a3": {"filename": "assets/a0003.png", "original_name": 'Boss: <Phase> | 2*.png'},
                "a4": {"filename": "assets/a0004.png", "original_name": "Trailing . "},
            },
        }
        with zipfile.ZipFile(self.path, "w") as archive:
            archive.writestr(io.PACKAGE_MANIFEST_NAME, json.dumps(manifest))
            for i in range(5):
                archive.writestr(f"assets/a000{i}.png", f"img{i}".encode())

        loaded = io.load_project_file(str(self.path))
        self.addCleanup(shutil.rmtree, loaded.extracted_dir)
        names = [Path(p).name for p in loaded.project_data["assets"]["images"]]
        self.assertEqual(names, ["Map_.png", "_CON.png", "_aux.tar.png", "Boss_ _Phase_ _ 2_.png", "Trailing.png"])
        for name in names:
            self.assertFalse(any(ch in '<>:"/\\|?*' for ch in name))
            self.assertFalse(name.endswith((" ", ".")))
            self.assertNotIn(name.split(".", 1)[0].upper(), io._WINDOWS_RESERVED_DEVICE_NAMES)

        # If the OS still rejects opening the preferred display path, extraction falls back
        # to the archive member's generated filename.
        real_open = open

        def reject_preferred(path, mode="r", *args, **kwargs):
            if "x" in mode and Path(path).name == "Map_.png":
                raise OSError("simulated OS filename rejection")
            return real_open(path, mode, *args, **kwargs)

        with patch("core.project_io.open", side_effect=reject_preferred, create=True):
            fallback_loaded = io.load_project_file(str(self.path))
        self.addCleanup(shutil.rmtree, fallback_loaded.extracted_dir)
        self.assertEqual(Path(fallback_loaded.project_data["assets"]["images"][0]).name, "a0000.png")


class ScreenShareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def png(self, name, color, width, height):
        image = QImage(width, height, QImage.Format.Format_RGB32)
        image.fill(QColor(color))
        path = str(self.root / name)
        self.assertTrue(image.save(path))
        return path

    def test_scaled_thumbnail_and_invalid_image(self):
        widget = AssetBinWidget()
        self.addCleanup(widget.deleteLater)
        path = self.png("large.png", "green", 2048, 1024)
        reader = QImageReader(path)
        with patch("ui.asset_bin.QImageReader", return_value=reader):
            self.assertEqual(widget._add_single_asset_to_bin(path), "images")
        self.assertTrue(reader.autoTransform())
        self.assertEqual(reader.scaledSize(), QSize(512, 256))
        if reader.device() is not None:
            self.assertFalse(reader.device().isOpen())
        self.assertEqual(widget.scene_thumbnail(path).size(), QSize(512, 256))
        bad = self.root / "bad.png"
        bad.write_bytes(b"bad")
        self.assertIsNone(widget._add_single_asset_to_bin(str(bad)))

    def window(self):
        settings = QSettings(str(self.root / "prefs.ini"), QSettings.Format.IniFormat)
        with (patch("ui.main_window.QSettings", return_value=settings),
              patch.object(MainWindow, "_is_mixer_ready", return_value=True),
              patch("ui.main_window.QTimer.singleShot")):
            window = MainWindow(audio_startup_error=None)
        self.addCleanup(window.deleteLater)
        return window

    def test_live_switch_close_and_persistence(self):
        window = self.window()
        self.assertFalse(window.battle_map_widget.player_show_grid_coords)
        window._enter_presentation_session()
        player = window.player_view_window
        self.addCleanup(player.hide)
        self.assertTrue(player.isFullScreen())
        for enabled in (True, False, True):
            window.player_view_windowed_action.setChecked(enabled)
            self.assertEqual(player.isFullScreen(), not enabled)
            self.assertTrue(player.isVisible())
            if enabled:
                self.assertEqual(player.width() * 9, player.height() * 16)
                self.assertTrue(player.screen().availableGeometry().contains(player.geometry()))
        with patch.object(window, "_refresh_player_view_for_current_mode") as refresh:
            window.player_battle_show_coords_action.trigger()
            refresh.assert_called_once()
        self.assertTrue(window.battle_map_widget.player_show_grid_coords)
        with patch.object(window, "_resolve_dm_overrides_on_session_end", return_value=False):
            self.assertFalse(player.close())
            self.assertTrue(window.is_presentation_session_active)
        self.assertTrue(player.close())
        self.assertFalse(window.is_presentation_session_active)
        self.assertFalse(window.player_battle_sync_timer.isActive())
        restored = self.window()
        self.assertTrue(restored.battle_map_widget.player_show_grid_coords)
        restored._enter_presentation_session()
        self.assertFalse(restored.player_view_window.isFullScreen())
        restored.player_view_window.close()

    def test_cropped_ruler_positions_with_offsets_and_nonuniform_scale(self):
        battle = BattleMapWidget(token_profiles_ref={})
        self.addCleanup(battle.deleteLater)
        battle.grid_size_px = 50
        battle.grid_offset_x, battle.grid_offset_y = 10, 5
        battle.set_player_grid_coords_visible(True)
        area = battle._player_map_area(QSize(226, 172))
        painter = Mock()
        battle._draw_player_rulers(painter, area, QRectF(310, 305, 100, 100), area, 2, 1.5)
        labels = {call.args[2]: call.args[0].center() for call in painter.drawText.call_args_list}
        self.assertEqual(set(labels), {"G", "H", "7", "8"})
        self.assertEqual(labels["G"].x(), 76)
        self.assertEqual(labels["8"].y(), 134.5)

    def test_player_rulers_and_isolation(self):
        battle = BattleMapWidget(token_profiles_ref={})
        self.addCleanup(battle.deleteLater)
        path = self.png("map.png", "#224466", 800, 600)
        token = self.png("token.png", "red", 50, 50)
        battle.load_encounter({"name": "test", "map_tiers": [
            {"id": stage, "name": stage, "map_path": path, "grid_size": step, "show_grid": False,
             "tokens": [{"id": "hidden", "path": token, "grid_x": 1, "grid_y": 1,
                         "player_visibility": "hidden"}]}
            for stage, step in (("first", 100), ("second", 50))]})
        battle.resize(400, 300)
        battle._zoom_level = 1
        size = QSize(426, 322)
        plain = battle.render_player_cinematic_frame(size).toImage()
        battle.show_grid_coords = True
        self.assertEqual(plain, battle.render_player_cinematic_frame(size).toImage())
        overlay = QWidget(battle)
        overlay.setStyleSheet("background: red")
        overlay.setGeometry(battle.rect())
        overlay.show()
        battle.set_player_grid_coords_visible(True)
        locked = next(t["id"] for t in battle._map_tiers if t["id"] != battle._active_tier_id)
        for render in (battle.render_player_cinematic_frame, battle.render_player_follow_camera_frame,
                       battle.render_player_follow_zoom_frame,
                       lambda size: battle.render_player_stage_frame(locked, size, preserve_aspect=True)):
            with self.subTest(render=render):
                image = render(size).toImage()
                background = image.pixel(0, 0)
                self.assertTrue(any(image.pixel(x, y) != background for x in range(26, 426) for y in range(22)))
                self.assertTrue(any(image.pixel(x, y) != background for x in range(26) for y in range(22, 322)))
                inner = image.copy(26, 22, 400, 300)
                expected = QImage(inner.size(), inner.format())
                expected.fill(QColor("#224466"))
                self.assertEqual(inner, expected)

    def test_hotkey_dialog_after_reduced_decoration_and_multitrack_dcp_reload(self):
        window = self.window()
        window.reduced_decoration_action.setChecked(True)
        entries = window._build_hotkey_dialog_entries()
        dialog = HotkeySettingsDialog(entries, window._build_reserved_shortcut_map(), parent=window)
        self.addCleanup(dialog.close)
        dialog.show()
        QApplication.processEvents()
        dialog.close()
        window.reduced_decoration_action.setChecked(False)

        scene = self.png("Scene.png", "#226666", 320, 180)
        battle_map = self.png("Battle.png", "#665544", 320, 240)
        wav_a = str(self.root / "330.wav")
        wav_b = str(self.root / "660.wav")
        for path, freq in ((wav_a, 330), (wav_b, 660)):
            samples = [int(4000 * math.sin(2 * math.pi * freq * i / 16000)) for i in range(16000)]
            with wave.open(path, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(16000)
                wav.writeframes(struct.pack("<" + "h" * len(samples), *samples))

        archive_path = str(self.root / "flow.dcp")
        io.save_project_package(archive_path, {
            "version": io.LATEST_PROJECT_VERSION,
            "assets": {"images": [scene, battle_map], "audio": [wav_a, wav_b], "tokens": []},
            "timeline": [
                {"id": "img1", "track": "Image", "path": scene, "name": "Scene.png", "start_time": 0.0, "duration": 10.0},
                {"id": "aud1", "track": "Audio", "path": wav_a, "name": "330.wav", "start_time": 0.0, "duration": 2.0},
                {"id": "aud2", "track": "Audio", "path": wav_b, "name": "660.wav", "start_time": 2.0, "duration": 4.0},
                {"id": "bat1", "track": "Battle", "name": "Bridge", "start_time": 10.0, "map_path": battle_map, "battle_music_path": wav_b},
            ],
            "token_profiles": {},
            "encounter_runtime": {},
        })

        with patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(archive_path, "")):
            window.load_project()
            QApplication.processEvents()
            self.assertEqual(len(window.timeline_editor.timeline_clips), 4)
            # Reloading a second time exercises full widget teardown + recreation.
            window.load_project()
            QApplication.processEvents()
            self.assertEqual(len(window.timeline_editor.timeline_clips), 4)
        if window._loaded_project_temp_dir:
            self.addCleanup(shutil.rmtree, window._loaded_project_temp_dir, True)

    def test_minimizing_and_restoring_player_view_preserves_active_scene(self):
        window = self.window()
        scene = self.png("ActiveScene.png", "#336699", 320, 180)
        window.player_view_windowed_action.setChecked(True)
        window._enter_presentation_session()
        player = window.player_view_window
        self.addCleanup(player.hide)

        window.update_preview_image(scene)
        QApplication.processEvents()
        self.assertIsNotNone(player._current_pixmap)
        expected_color = QColor("#336699")
        self.assertEqual(player._current_pixmap.toImage().pixelColor(10, 10), expected_color)

        # Simulate minimizing / temporary hide during an active presentation.
        player.showMinimized()
        QApplication.sendEvent(player, QHideEvent())
        QApplication.processEvents()
        self.assertTrue(window.is_presentation_session_active)
        self.assertIsNotNone(player._current_pixmap)

        # Restoring should keep the active scene displayed without needing another refresh.
        player.showNormal()
        QApplication.processEvents()
        self.assertIsNotNone(player._current_pixmap)
        self.assertEqual(player._current_pixmap.toImage().pixelColor(10, 10), expected_color)
        self.assertFalse(player.display_label.pixmap().isNull())

        # Ending the session clears the display.
        self.assertTrue(window._exit_presentation_session())
        self.assertIsNone(player._current_pixmap)

    def test_oversized_legacy_package_prompts_before_bypassing_size_limits(self):
        window = self.window()
        scene = self.png("OversizedScene.png", "#447755", 160, 90)
        archive_path = str(self.root / "oversized_legacy.dcp")
        io.save_project_package(
            archive_path,
            {
                "version": io.LATEST_PROJECT_VERSION,
                "assets": {"images": [scene], "audio": [], "tokens": []},
                "timeline": [
                    {"id": "img1", "track": "Image", "path": scene, "name": "OversizedScene.png", "start_time": 0.0, "duration": 5.0},
                ],
                "token_profiles": {},
                "encounter_runtime": {},
            },
            enforce_size_limits=False,
        )

        with (
            patch.object(io, "MAX_TOTAL_EXTRACTED_BYTES", 8),
            patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(archive_path, "")),
            patch("ui.main_window.QMessageBox.warning", return_value=QMessageBox.StandardButton.No) as warn_no,
        ):
            window.load_project()
            warn_no.assert_called_once()
            self.assertEqual(len(window.timeline_editor.timeline_clips), 0)

        with (
            patch.object(io, "MAX_TOTAL_EXTRACTED_BYTES", 8),
            patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(archive_path, "")),
            patch("ui.main_window.QMessageBox.warning", return_value=QMessageBox.StandardButton.Yes) as warn_yes,
        ):
            window.load_project()
            warn_yes.assert_called_once()
            self.assertEqual(len(window.timeline_editor.timeline_clips), 1)
        if window._loaded_project_temp_dir:
            self.addCleanup(shutil.rmtree, window._loaded_project_temp_dir, True)
