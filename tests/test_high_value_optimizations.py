import math
import os
import struct
import tempfile
import unittest
import wave
import zipfile
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QAction, QColor, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication

import core.audio_waveform as audio_waveform
from core.audio_waveform import (
    _accumulate_chunk_stdlib,
    _pcm_peaks,
    clear_waveform_cache,
    load_waveform_sync,
)
from core.project_io import (
    LATEST_PROJECT_VERSION,
    PACKAGE_FORMAT,
    PACKAGE_MANIFEST_NAME,
    load_project_file,
    save_project_package,
)
from ui.battle_map_widget import (
    BattleMapWidget,
    FOG_MODE_ALL,
    FOG_MODE_HIDE_TOKEN,
    PLAYER_VISIBILITY_HIDDEN,
    PLAYER_VISIBILITY_VISIBLE,
)
from ui.dm_control_panel import DMControlPanelDialog, LiveBattleWorkspace
from ui.timeline_editor import TimelineEditorWidget


_APP = None


def _ensure_app() -> QApplication:
    global _APP
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    _APP = app
    return app


def _write_wav(path: str, samples: list[int], *, rate: int = 16000, channels: int = 1) -> None:
    with wave.open(path, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(struct.pack("<" + "h" * len(samples), *samples))


def _write_png(path: str, width: int, height: int, color: str = "#335577") -> None:
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(QColor(color))
    assert image.save(path, "PNG")


class TestAudioTransportCorrectness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _ensure_app()
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        cls._owned_mixer = False
        if not pygame.mixer.get_init():
            pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
            cls._owned_mixer = True

    @classmethod
    def tearDownClass(cls):
        if cls._owned_mixer and pygame.mixer.get_init():
            pygame.mixer.quit()

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.wav_a = os.path.join(self.tmpdir.name, "track_a.wav")
        self.wav_b = os.path.join(self.tmpdir.name, "track_b.wav")
        self.img_path = os.path.join(self.tmpdir.name, "scene.png")
        # 4 seconds of gentle tone at 16 kHz mono so mixer stays busy well past clip durations.
        tone_a = [int(6000 * math.sin(2 * math.pi * 220 * i / 16000)) for i in range(16000 * 4)]
        tone_b = [int(6000 * math.sin(2 * math.pi * 330 * i / 16000)) for i in range(16000 * 4)]
        _write_wav(self.wav_a, tone_a, rate=16000)
        _write_wav(self.wav_b, tone_b, rate=16000)
        _write_png(self.img_path, 64, 64)

        self.timeline = TimelineEditorWidget()
        self.timeline.resize(900, 320)

    def tearDown(self):
        self.timeline.stop_playback(reset_time=True)
        if pygame.mixer.get_init():
            pygame.mixer.music.stop()
            pygame.mixer.music.unload()
        self.timeline.close()
        self.timeline.deleteLater()
        self.tmpdir.cleanup()

    def test_paused_audio_resumes_even_when_mixer_get_busy_is_false(self):
        self.timeline.add_clip_from_data({
            "id": "img_1",
            "track": "Image",
            "path": self.img_path,
            "name": "Scene",
            "start_time": 0.0,
            "duration": 10.0,
        })
        self.timeline.add_clip_from_data({
            "id": "aud_1",
            "track": "Audio",
            "path": self.wav_a,
            "name": "Track A",
            "start_time": 0.0,
            "duration": 4.0,
            "volume": 0.75,
        })

        self.timeline.start_playback()
        self.assertTrue(pygame.mixer.music.get_busy())
        self.assertEqual(self.timeline._active_audio_clip_uid, "aud_1")

        self.timeline.pause_playback()
        self.assertTrue(self.timeline._audio_paused_by_timeline)
        self.assertFalse(pygame.mixer.music.get_busy())

        self.timeline.resume_playback()
        self.assertTrue(self.timeline.is_playing)
        self.assertFalse(self.timeline._audio_paused_by_timeline)
        self.assertTrue(pygame.mixer.music.get_busy())
        self.assertEqual(self.timeline._active_audio_clip_uid, "aud_1")

    def test_paused_seek_and_stop_clear_paused_audio_and_emit_ended(self):
        self.timeline.add_clip_from_data({
            "id": "aud_1",
            "track": "Audio",
            "path": self.wav_a,
            "name": "Track A",
            "start_time": 0.0,
            "duration": 4.0,
        })
        ended_events = []
        self.timeline.audioClipEnded.connect(lambda: ended_events.append("ended"))

        self.timeline.start_playback()
        self.timeline.pause_playback()
        self.assertFalse(pygame.mixer.music.get_busy())

        with patch("pygame.mixer.music.stop", wraps=pygame.mixer.music.stop) as spy_stop:
            self.timeline._reset_playback_seek_state()
            spy_stop.assert_called_once()
        self.assertEqual(len(ended_events), 1)
        self.assertFalse(self.timeline._audio_paused_by_timeline)
        self.assertIsNone(self.timeline._active_audio_clip_uid)

        # Stopping while paused should also call stop and emit audioClipEnded.
        self.timeline.start_playback()
        self.timeline.pause_playback()
        with patch("pygame.mixer.music.stop", wraps=pygame.mixer.music.stop) as spy_stop:
            self.timeline.stop_playback(reset_time=True)
            spy_stop.assert_called_once()
        self.assertEqual(len(ended_events), 2)

    def test_audio_stops_at_effective_end_under_longer_image_and_on_override(self):
        self.timeline.add_clip_from_data({
            "id": "img_long",
            "track": "Image",
            "path": self.img_path,
            "name": "Long Scene",
            "start_time": 0.0,
            "duration": 10.0,
        })
        self.timeline.add_clip_from_data({
            "id": "aud_short",
            "track": "Audio",
            "path": self.wav_a,
            "name": "Short Cue",
            "start_time": 0.0,
            "duration": 1.0,
        })
        ended_events = []
        self.timeline.audioClipEnded.connect(lambda: ended_events.append("ended"))

        self.timeline.start_playback()
        self.assertTrue(pygame.mixer.music.get_busy())

        # Advance past 1.0s while the 10.0s image clip is still active.
        self.timeline.current_time_seconds = 1.15
        self.timeline.last_playback_update_time = 0.0
        with patch("ui.timeline_editor.time.monotonic", return_value=0.05):
            self.timeline.update_playback()

        self.assertTrue(self.timeline.is_playing)
        self.assertFalse(pygame.mixer.music.get_busy())
        self.assertIsNone(self.timeline._active_audio_clip_uid)
        self.assertEqual(len(ended_events), 1)

        # Now restart at 0.0s and shorten via DM runtime override while playing.
        self.timeline.stop_playback(reset_time=True)
        ended_events.clear()
        self.timeline.start_playback()
        self.timeline.current_time_seconds = 0.6
        self.assertTrue(pygame.mixer.music.get_busy())
        self.timeline.set_dm_runtime_state({
            "clip_overrides": {"aud_short": {"duration": 0.5}},
            "skip_ranges": [],
            "meta": {},
        })
        self.assertFalse(pygame.mixer.music.get_busy())
        self.assertIsNone(self.timeline._active_audio_clip_uid)
        self.assertEqual(len(ended_events), 1)

    def test_adjacent_audio_clips_switch_without_blocking_wait(self):
        self.timeline.add_clip_from_data({
            "id": "img_bg",
            "track": "Image",
            "path": self.img_path,
            "name": "Backdrop",
            "start_time": 0.0,
            "duration": 6.0,
        })
        self.timeline.add_clip_from_data({
            "id": "aud_a",
            "track": "Audio",
            "path": self.wav_a,
            "name": "Cue A",
            "start_time": 0.0,
            "duration": 1.0,
        })
        self.timeline.add_clip_from_data({
            "id": "aud_b",
            "track": "Audio",
            "path": self.wav_b,
            "name": "Cue B",
            "start_time": 1.0,
            "duration": 2.0,
        })
        selected_paths = []
        self.timeline.audioClipSelected.connect(selected_paths.append)

        with patch("pygame.time.wait") as mock_wait:
            self.timeline.start_playback()
            self.assertEqual(self.timeline._active_audio_clip_uid, "aud_a")
            self.assertTrue(pygame.mixer.music.get_busy())

            self.timeline.current_time_seconds = 1.05
            self.timeline.last_playback_update_time = 0.0
            with patch("ui.timeline_editor.time.monotonic", return_value=0.05):
                self.timeline.update_playback()

            mock_wait.assert_not_called()

        self.assertEqual(self.timeline._active_audio_clip_uid, "aud_b")
        self.assertTrue(pygame.mixer.music.get_busy())
        self.assertEqual(selected_paths, [self.wav_a, self.wav_b])

    def test_hiding_clip_stops_owned_audio_without_disturbing_battle_music(self):
        self.timeline.add_clip_from_data({
            "id": "aud_1",
            "track": "Audio",
            "path": self.wav_a,
            "name": "Cue A",
            "start_time": 0.0,
            "duration": 4.0,
        })
        ended_events = []
        self.timeline.audioClipEnded.connect(lambda: ended_events.append("ended"))

        self.timeline.start_playback()
        self.assertTrue(pygame.mixer.music.get_busy())
        self.timeline.set_dm_runtime_state({
            "clip_overrides": {"aud_1": {"hidden": True}},
            "skip_ranges": [],
            "meta": {},
        })
        self.assertFalse(pygame.mixer.music.get_busy())
        self.assertIsNone(self.timeline._active_audio_clip_uid)
        self.assertEqual(len(ended_events), 1)

        # Simulate battle encounter music playing while timeline does NOT own audio.
        self.timeline.stop_playback(reset_time=False)
        ended_events.clear()
        pygame.mixer.music.load(self.wav_b)
        pygame.mixer.music.play()
        self.assertTrue(pygame.mixer.music.get_busy())
        self.assertIsNone(self.timeline._active_audio_clip_uid)

        self.timeline.set_dm_runtime_state({
            "clip_overrides": {"aud_1": {"hidden": False}},
            "skip_ranges": [],
            "meta": {},
        })
        self.timeline._reset_playback_seek_state()
        self.assertTrue(pygame.mixer.music.get_busy())
        self.assertEqual(ended_events, [])

    def test_skip_range_within_audio_clip_restarts_at_post_skip_offset(self):
        self.timeline.add_clip_from_data({
            "id": "aud_long",
            "track": "Audio",
            "path": self.wav_a,
            "name": "Long Cue",
            "start_time": 0.0,
            "duration": 4.0,
        })
        self.timeline.set_dm_runtime_state({
            "clip_overrides": {},
            "skip_ranges": [{"id": "s1", "start": 0.5, "end": 1.5, "enabled": True}],
            "meta": {},
        })
        self.timeline.start_playback()
        self.assertEqual(self.timeline._active_audio_clip_uid, "aud_long")

        with patch("pygame.mixer.music.play", wraps=pygame.mixer.music.play) as spy_play:
            self.timeline.current_time_seconds = 0.45
            self.timeline.last_playback_update_time = 0.0
            with patch("ui.timeline_editor.time.monotonic", return_value=0.10):
                self.timeline.update_playback()
            self.assertGreaterEqual(self.timeline.current_time_seconds, 1.5)
            spy_play.assert_called_once()
            self.assertAlmostEqual(spy_play.call_args.kwargs.get("start", 0.0), 1.5, places=2)

    def test_moving_or_hiding_active_cue_reenables_playback_at_new_start(self):
        self.timeline.add_clip_from_data({
            "id": "img_1",
            "track": "Image",
            "path": self.img_path,
            "name": "Scene 1",
            "start_time": 0.0,
            "duration": 4.0,
        })
        self.timeline.add_clip_from_data({
            "id": "aud_1",
            "track": "Audio",
            "path": self.wav_a,
            "name": "Cue A",
            "start_time": 0.0,
            "duration": 4.0,
        })
        selected_audio = []
        selected_images = []
        self.timeline.audioClipSelected.connect(selected_audio.append)
        self.timeline.imageClipSelected.connect(selected_images.append)

        self.timeline.start_playback()
        self.assertEqual(self.timeline._active_audio_clip_uid, "aud_1")
        self.assertTrue(pygame.mixer.music.get_busy())
        self.assertIn("aud_1", self.timeline.activated_during_play)
        self.assertIn("img_1", self.timeline.activated_during_play)

        # Move both active cues later (0s -> 3s) while playing at 0.5s.
        self.timeline.current_time_seconds = 0.5
        self.timeline.set_dm_runtime_state({
            "clip_overrides": {
                "aud_1": {"start_time": 3.0},
                "img_1": {"start_time": 3.0},
            },
            "skip_ranges": [],
            "meta": {},
        })
        self.assertFalse(pygame.mixer.music.get_busy())
        self.assertIsNone(self.timeline._active_audio_clip_uid)
        self.assertNotIn("aud_1", self.timeline.activated_during_play)
        self.assertNotIn("img_1", self.timeline.activated_during_play)

        # Advance to the new 3.0s start: both cues must fire again.
        selected_audio.clear()
        selected_images.clear()
        self.timeline.current_time_seconds = 3.0
        self.timeline.last_playback_update_time = 0.0
        with patch("ui.timeline_editor.time.monotonic", return_value=0.05):
            self.timeline.update_playback()
        self.assertEqual(self.timeline._active_audio_clip_uid, "aud_1")
        self.assertTrue(pygame.mixer.music.get_busy())
        self.assertEqual(selected_audio, [self.wav_a])
        self.assertEqual(selected_images, [self.img_path])

        # Hide aud_1 at 3.2s, then unhide at 3.5s: it should resume playing on next tick.
        self.timeline.current_time_seconds = 3.2
        self.timeline.set_dm_runtime_state({
            "clip_overrides": {
                "aud_1": {"start_time": 3.0, "hidden": True},
                "img_1": {"start_time": 3.0},
            },
            "skip_ranges": [],
            "meta": {},
        })
        self.assertFalse(pygame.mixer.music.get_busy())
        self.assertNotIn("aud_1", self.timeline.activated_during_play)

        self.timeline.current_time_seconds = 3.5
        self.timeline.set_dm_runtime_state({
            "clip_overrides": {
                "aud_1": {"start_time": 3.0, "hidden": False},
                "img_1": {"start_time": 3.0},
            },
            "skip_ranges": [],
            "meta": {},
        })
        self.timeline.last_playback_update_time = 0.0
        with patch("ui.timeline_editor.time.monotonic", return_value=0.05):
            self.timeline.update_playback()
        self.assertEqual(self.timeline._active_audio_clip_uid, "aud_1")
        self.assertTrue(pygame.mixer.music.get_busy())

    def test_update_playback_computes_effective_entries_once_per_tick(self):
        self.timeline.add_clip_from_data({
            "id": "img_1",
            "track": "Image",
            "path": self.img_path,
            "name": "Scene",
            "start_time": 0.0,
            "duration": 10.0,
        })
        self.timeline.start_playback()
        with patch.object(
            self.timeline,
            "_effective_clip_entries",
            wraps=self.timeline._effective_clip_entries,
        ) as spy_entries:
            self.timeline.last_playback_update_time = 0.0
            with patch("ui.timeline_editor.time.monotonic", return_value=0.05):
                self.timeline.update_playback()
            self.assertEqual(spy_entries.call_count, 1)


class TestMovementPathfindingAndFogCulling(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _ensure_app()

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.map_path = os.path.join(self.tmpdir.name, "map.png")
        self.token_path = os.path.join(self.tmpdir.name, "token.png")
        _write_png(self.map_path, 500, 500, "#405040")
        _write_png(self.token_path, 48, 48, "#cc8833")
        self.battle = BattleMapWidget(token_profiles_ref={})
        self.battle.resize(600, 600)

    def tearDown(self):
        self.battle.close()
        self.battle.deleteLater()
        self.tmpdir.cleanup()

    def _load_grid_map(self, cols: int, rows: int, grid_size: int = 50, offset_x: int = 0, offset_y: int = 0, tokens=None, fog=None, terrain=None):
        map_file = os.path.join(self.tmpdir.name, f"map_{cols}x{rows}_{offset_x}_{offset_y}.png")
        _write_png(map_file, cols * grid_size + max(0, offset_x), rows * grid_size + max(0, offset_y), "#405040")
        self.battle.load_encounter({
            "name": "Test",
            "map_path": map_file,
            "grid_size": grid_size,
            "grid_offset_x": offset_x,
            "grid_offset_y": offset_y,
            "show_grid": True,
            "tokens": tokens or [],
            "fog_squares": fog or [],
            "difficult_terrain_squares": terrain or [],
        })

    def test_difficult_terrain_pathfinding_finds_optimal_20ft_route(self):
        self._load_grid_map(
            5,
            5,
            tokens=[{
                "id": "mover",
                "name": "Scout",
                "path": self.token_path,
                "grid_x": 0,
                "grid_y": 2,
                "speed": 20,
                "hp": 10,
                "max_hp": 10,
            }],
            terrain=[
                {"grid_x": 2, "grid_y": 1},
                {"grid_x": 2, "grid_y": 2},
                {"grid_x": 2, "grid_y": 3},
            ],
        )
        self.battle.move_origin_token_index = 0
        reachable = self.battle._calculate_reachable_squares((0, 2), 20, moving_token_index=0)
        self.assertIn((4, 2), reachable)

        path = self.battle._find_path((0, 2), (4, 2), reachable)
        self.assertTrue(path)
        self.assertEqual(path[0], (0, 2))
        self.assertEqual(path[-1], (4, 2))
        self.assertEqual(self.battle._calculate_movement_path_cost_ft(path), 20)

        # On an unobstructed corridor, tie-breaking should still prefer the direct straight line.
        self._load_grid_map(
            6,
            5,
            tokens=[{
                "id": "mover",
                "name": "Scout",
                "path": self.token_path,
                "grid_x": 1,
                "grid_y": 2,
                "speed": 20,
                "hp": 10,
                "max_hp": 10,
            }],
        )
        self.battle.move_origin_token_index = 0
        open_reachable = self.battle._calculate_reachable_squares((1, 2), 20, moving_token_index=0)
        self.assertEqual(
            self.battle._find_path((1, 2), (4, 2), open_reachable),
            [(1, 2), (2, 2), (3, 2), (4, 2)],
        )

    def test_movement_reachability_matches_reference_validator(self):
        def reference_all_valid(moving_idx: int, ignore_hidden: bool) -> set[tuple[int, int]]:
            w, h = self.battle._get_token_footprint(self.battle.tokens_on_map[moving_idx])
            max_x = int(self.battle._map_pixmap.width() // self.battle.grid_size_px) + 1
            max_y = int(self.battle._map_pixmap.height() // self.battle.grid_size_px) + 1
            result = set()
            for gx in range(-1, max_x + 1):
                for gy in range(-1, max_y + 1):
                    ok, _ = self.battle._validate_token_anchor_position(
                        (gx, gy),
                        w,
                        h,
                        ignore_token_index=moving_idx,
                        ignore_player_hidden_tokens=ignore_hidden,
                    )
                    if ok:
                        result.add((gx, gy))
            return result

        def reference_reachable(start: tuple[int, int], speed: int, moving_idx: int, ignore_hidden: bool) -> set[tuple[int, int]]:
            from collections import deque
            w, h = self.battle._get_token_footprint(self.battle.tokens_on_map[moving_idx])
            max_sq = speed // 5
            reachable = {start}
            visited = {start: 0}
            queue = deque([(start[0], start[1], 0)])
            while queue:
                cx, cy, cdist = queue.popleft()
                if cdist >= max_sq:
                    continue
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        if dx == 0 and dy == 0:
                            continue
                        npos = (cx + dx, cy + dy)
                        ndist = cdist + self.battle._movement_step_cost_squares(npos, w, h)
                        if ndist <= max_sq:
                            ok, _ = self.battle._validate_token_anchor_position(
                                npos, w, h,
                                ignore_token_index=moving_idx,
                                ignore_player_hidden_tokens=ignore_hidden,
                            )
                            if ok and (npos not in visited or ndist < visited[npos]):
                                visited[npos] = ndist
                                reachable.add(npos)
                                queue.append((npos[0], npos[1], ndist))
            return reachable

        for footprint_w, footprint_h in ((1, 1), (2, 1), (2, 2), (1, 3)):
            self._load_grid_map(
                10,
                10,
                grid_size=40,
                offset_x=12,
                offset_y=8,
                tokens=[
                    {
                        "id": "mover",
                        "name": "Mover",
                        "path": self.token_path,
                        "grid_x": 1,
                        "grid_y": 1,
                        "footprint_w": footprint_w,
                        "footprint_h": footprint_h,
                        "speed": 30,
                        "hp": 20,
                        "max_hp": 20,
                        "player_visibility": PLAYER_VISIBILITY_VISIBLE,
                    },
                    {
                        "id": "visible_blocker",
                        "name": "Guard",
                        "path": self.token_path,
                        "grid_x": 4,
                        "grid_y": 2,
                        "footprint_w": 2,
                        "footprint_h": 1,
                        "player_visibility": PLAYER_VISIBILITY_VISIBLE,
                    },
                    {
                        "id": "hidden_blocker",
                        "name": "Assassin",
                        "path": self.token_path,
                        "grid_x": 3,
                        "grid_y": 3,
                        "footprint_w": 1,
                        "footprint_h": 1,
                        "player_visibility": PLAYER_VISIBILITY_HIDDEN,
                    },
                    {
                        "id": "fogged_blocker",
                        "name": "Lurker",
                        "path": self.token_path,
                        "grid_x": 2,
                        "grid_y": 5,
                        "footprint_w": 1,
                        "footprint_h": 2,
                        "player_visibility": PLAYER_VISIBILITY_VISIBLE,
                    },
                ],
                fog=[
                    {"grid_x": 2, "grid_y": 5, "mode": FOG_MODE_HIDE_TOKEN, "color": "#202020"},
                    {"grid_x": 6, "grid_y": 4, "mode": FOG_MODE_ALL, "color": "#101010"},
                ],
                terrain=[
                    {"grid_x": 2, "grid_y": 2},
                    {"grid_x": 3, "grid_y": 2},
                    {"grid_x": 4, "grid_y": 4},
                ],
            )
            for ignore_hidden in (False, True):
                self.assertEqual(
                    self.battle._calculate_reachable_squares((1, 1), 30, moving_token_index=0, ignore_player_hidden_tokens=ignore_hidden),
                    reference_reachable((1, 1), 30, 0, ignore_hidden),
                )
                self.assertEqual(
                    self.battle._calculate_all_valid_move_anchors(0, ignore_player_hidden_tokens=ignore_hidden),
                    reference_all_valid(0, ignore_hidden),
                )

    def test_culled_fog_and_terrain_matches_unculled_pixels_and_skips_offscreen(self):
        fog_entries = []
        terrain_entries = []
        for gx in range(20):
            for gy in range(20):
                if (gx + gy) % 2 == 0:
                    fog_entries.append({
                        "grid_x": gx,
                        "grid_y": gy,
                        "mode": FOG_MODE_ALL if (gx % 3 == 0) else FOG_MODE_HIDE_TOKEN,
                        "color": "#1f2429",
                    })
                if (gx * 3 + gy) % 5 == 0:
                    terrain_entries.append({"grid_x": gx, "grid_y": gy})

        self._load_grid_map(
            20,
            20,
            grid_size=40,
            offset_x=11,
            offset_y=7,
            tokens=[{
                "id": "hero",
                "name": "Hero",
                "path": self.token_path,
                "grid_x": 5,
                "grid_y": 5,
                "footprint_w": 2,
                "footprint_h": 1,
                "player_visibility": PLAYER_VISIBILITY_VISIBLE,
            }],
            fog=fog_entries,
            terrain=terrain_entries,
        )

        cropped_rect = QRectF(135.0, 145.0, 210.0, 180.0)
        target_size = QSize(420, 360)

        with patch.object(
            self.battle,
            "_draw_fog_texture_in_rect",
            wraps=self.battle._draw_fog_texture_in_rect,
        ) as culled_fog_spy, patch.object(
            self.battle,
            "_draw_difficult_terrain_texture",
            wraps=self.battle._draw_difficult_terrain_texture,
        ) as culled_terrain_spy:
            culled_frame = self.battle._render_player_battle_frame(target_size, cropped_rect, preserve_aspect=False)
            culled_fog_calls = culled_fog_spy.call_count
            culled_terrain_calls = culled_terrain_spy.call_count

        with patch.object(self.battle, "_visible_grid_bounds", return_value=None), patch.object(
            self.battle,
            "_draw_fog_texture_in_rect",
            wraps=self.battle._draw_fog_texture_in_rect,
        ) as unculled_fog_spy, patch.object(
            self.battle,
            "_draw_difficult_terrain_texture",
            wraps=self.battle._draw_difficult_terrain_texture,
        ) as unculled_terrain_spy:
            unculled_frame = self.battle._render_player_battle_frame(target_size, cropped_rect, preserve_aspect=False)
            unculled_fog_calls = unculled_fog_spy.call_count
            unculled_terrain_calls = unculled_terrain_spy.call_count

        self.assertLess(culled_fog_calls, unculled_fog_calls // 3)
        self.assertLess(culled_terrain_calls, unculled_terrain_calls // 3)
        self.assertEqual(culled_frame.toImage(), unculled_frame.toImage())

        # Verify DM zoomed paintEvent also matches pixel-for-pixel.
        self.battle._zoom_level = 2.4
        self.battle.view_offset = QPointF(150.0, 160.0)
        culled_dm = self.battle.grab().toImage()
        with patch.object(self.battle, "_visible_grid_bounds", return_value=None):
            unculled_dm = self.battle.grab().toImage()
        self.assertEqual(culled_dm, unculled_dm)


class TestProjectIoCompression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _ensure_app()

    def test_mixed_compression_round_trip_and_atomic_failure_preservation(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            png_path = os.path.join(tmpdir, "map.png")
            webp_path = os.path.join(tmpdir, "art.webp")
            mp3_path = os.path.join(tmpdir, "theme.mp3")
            wav_path = os.path.join(tmpdir, "fx.wav")
            _write_png(png_path, 64, 64, "#224466")
            img = QImage(32, 32, QImage.Format.Format_ARGB32)
            img.fill(QColor("#884422"))
            assert img.save(webp_path, "WEBP")
            with open(mp3_path, "wb") as handle:
                handle.write(b"ID3" + bytes(range(256)) * 8)
            _write_wav(wav_path, [0] * 4000, rate=16000)

            dcp_path = os.path.join(tmpdir, "campaign.dcp")
            project = {
                "version": LATEST_PROJECT_VERSION,
                "assets": {
                    "images": [png_path, webp_path],
                    "audio": [mp3_path, wav_path],
                    "tokens": [],
                },
                "timeline": [
                    {"id": "c1", "track": "Image", "path": png_path, "start_time": 0.0, "duration": 5.0},
                    {"id": "c2", "track": "Audio", "path": mp3_path, "start_time": 0.0, "duration": 5.0},
                ],
                "token_profiles": {},
                "encounter_runtime": {},
            }
            save_project_package(dcp_path, project)

            with zipfile.ZipFile(dcp_path, "r") as zf:
                infos = {info.filename: info for info in zf.infolist()}
                self.assertEqual(infos[PACKAGE_MANIFEST_NAME].compress_type, zipfile.ZIP_DEFLATED)
                manifest = zf.read(PACKAGE_MANIFEST_NAME).decode("utf-8")
                self.assertIn(PACKAGE_FORMAT, manifest)
                for filename, info in infos.items():
                    if filename == PACKAGE_MANIFEST_NAME:
                        continue
                    ext = os.path.splitext(filename)[1].lower()
                    if ext in {".png", ".webp", ".mp3"}:
                        self.assertEqual(info.compress_type, zipfile.ZIP_STORED, filename)
                    elif ext == ".wav":
                        self.assertEqual(info.compress_type, zipfile.ZIP_DEFLATED, filename)

            loaded = load_project_file(dcp_path)
            try:
                self.assertEqual(loaded.project_data["version"], LATEST_PROJECT_VERSION)
                loaded_images = loaded.project_data["assets"]["images"]
                loaded_audio = loaded.project_data["assets"]["audio"]
                self.assertEqual(len(loaded_images), 2)
                self.assertEqual(len(loaded_audio), 2)
                with open(mp3_path, "rb") as orig, open(loaded_audio[0], "rb") as restored:
                    self.assertEqual(orig.read(), restored.read())
                with open(wav_path, "rb") as orig, open(loaded_audio[1], "rb") as restored:
                    self.assertEqual(orig.read(), restored.read())
            finally:
                if loaded.extracted_dir and os.path.isdir(loaded.extracted_dir):
                    import shutil
                    shutil.rmtree(loaded.extracted_dir, ignore_errors=True)

            # Atomic failure preservation: a failed write must leave the existing .dcp intact.
            with open(dcp_path, "rb") as handle:
                original_bytes = handle.read()
            with patch("zipfile.ZipFile.write", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    save_project_package(dcp_path, project)
            with open(dcp_path, "rb") as handle:
                self.assertEqual(handle.read(), original_bytes)


class TestWaveformBoundaryAndFastPath(unittest.TestCase):
    def test_chunk_boundary_spike_at_65535_of_131071_preserved(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            wav_path = os.path.join(tmpdir, "boundary_spike.wav")
            samples = [0] * 131_071
            samples[65_535] = 30_000
            _write_wav(wav_path, samples, rate=16000, channels=1)

            backends = [False]
            if audio_waveform.np is not None:
                backends.append(True)
            for use_numpy in backends:
                clear_waveform_cache()
                with patch.object(audio_waveform, "np", audio_waveform.np if use_numpy else None):
                    wf = load_waveform_sync(wav_path)
                    self.assertTrue(wf.is_real)
                    self.assertGreater(max(wf.peaks), 0.9)

    def test_int16_fast_path_matches_generic_fallback_and_handles_neg_full_scale(self):
        total_frames = 131_071
        channels = 2
        samples = [0] * (total_frames * channels)
        # Exercise full-scale negative (-32768), positive (+32767), stereo R-only, and chunk boundary.
        samples[0] = -32768
        samples[131_070] = 32767  # frame 65,535 left channel
        samples[131_071] = -12345  # frame 65,535 right channel
        samples[200_001] = -32768  # right channel negative full scale
        samples[-1] = 20000        # last frame right channel

        raw_le = struct.pack("<" + "h" * len(samples), *samples)
        raw_be = struct.pack(">" + "h" * len(samples), *samples)

        with patch.object(audio_waveform, "np", None):
            wf_fast = _pcm_peaks(raw_le, 16000, channels, 2, "i", "<")
            wf_generic = _pcm_peaks(raw_be, 16000, channels, 2, "i", ">")

        self.assertIsNotNone(wf_fast)
        self.assertIsNotNone(wf_generic)
        self.assertEqual(wf_fast.peaks, wf_generic.peaks)
        self.assertEqual(wf_fast.peaks[0], 1.0)
        self.assertGreater(wf_fast.peaks[256], 0.99)
        self.assertGreater(wf_fast.peaks[-1], 0.5)

        if audio_waveform.np is not None:
            wf_np = _pcm_peaks(raw_le, 16000, channels, 2, "i", "<")
            self.assertEqual(wf_fast.peaks, wf_np.peaks)

        # Also verify odd bin counts directly across chunk splits.
        peaks_fast = [0.0] * 511
        peaks_ref = [0.0] * 511
        chunk_bytes = 65_536 * channels * 2
        _accumulate_chunk_stdlib(raw_le[:chunk_bytes], 0, total_frames, 511, peaks_fast, channels, 2, "i", "<")
        _accumulate_chunk_stdlib(raw_le[chunk_bytes:], 65_536, total_frames, 511, peaks_fast, channels, 2, "i", "<")
        _accumulate_chunk_stdlib(raw_be[:chunk_bytes], 0, total_frames, 511, peaks_ref, channels, 2, "i", ">")
        _accumulate_chunk_stdlib(raw_be[chunk_bytes:], 65_536, total_frames, 511, peaks_ref, channels, 2, "i", ">")
        self.assertEqual(peaks_fast, peaks_ref)


class TestPlayheadOnlyMiniTimelineUpdates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _ensure_app()

    def test_playhead_updates_skip_waveform_requests_and_full_session_refresh(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            wav_path = os.path.join(tmpdir, "cue.wav")
            _write_wav(wav_path, [1000, -1000] * 4000, rate=16000)

            panel = DMControlPanelDialog()
            battle = BattleMapWidget(token_profiles_ref={})
            grid_action = QAction("Coords", battle)
            grid_action.setCheckable(True)
            workspace = LiveBattleWorkspace(battle, grid_action, {}, open_panel=lambda: None)
            self.addCleanup(panel.close)
            self.addCleanup(workspace.close)
            self.addCleanup(battle.close)

            workspace.bind_panel(panel)
            panel.set_clip_snapshot([{
                "id": "aud_1",
                "name": "Cue",
                "track": "Audio",
                "path": wav_path,
                "start_time": 0.0,
                "duration": 10.0,
                "effective_start_time": 0.0,
                "effective_duration": 10.0,
                "effective_visible": True,
                "volume": 1.0,
                "effective_volume": 1.0,
                "enabled": True,
            }])

            with patch("ui.dm_control_panel.request_waveform") as mock_waveform, patch.object(
                workspace,
                "refresh_session",
                wraps=workspace.refresh_session,
            ) as spy_refresh:
                panel.set_playhead_time(4.25)
                panel.set_playhead_time(4.25)
                panel.set_playhead_time(7.50)

                mock_waveform.assert_not_called()
                spy_refresh.assert_not_called()

            self.assertAlmostEqual(panel.mini_timeline._playhead_time, 7.50, places=4)
            self.assertAlmostEqual(workspace.mini_timeline._playhead_time, 7.50, places=4)


if __name__ == "__main__":
    unittest.main()
