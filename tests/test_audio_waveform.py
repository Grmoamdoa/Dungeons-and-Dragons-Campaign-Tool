import math
import os
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import patch
import wave

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QRectF, QThread
from PyQt6.QtGui import QFontMetrics, QImage, QPainter
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from core import audio_waveform
from core.audio_waveform import (
    clear_waveform_cache, load_waveform_sync, request_waveform, slice_waveform,
)
from ui.dm_control_panel import MiniTimelinePreview
from ui.theme.tokens import INK_ON_DARK, contrast_ratio
from ui.timeline_editor import ClipLabel, TimelineEditorWidget, _paint_timeline_clip, paint_audio_waveform


def write_test_wav(path, *, loud=22000, width=2, channels=1, frames=8000):
    with wave.open(str(path), "wb") as output:
        output.setparams((channels, width, 8000, 0, "NONE", "not compressed"))
        pcm = bytearray()
        for i in range(frames):
            amplitude = 1200 if i < frames // 2 else loud
            amplitude = amplitude * (2 ** (8 * (width - 2)))
            sample = round(amplitude * math.sin(2 * math.pi * 440 * i / 8000))
            if width == 1:
                pcm.extend(bytes((sample + 128,)) * channels)
            else:
                pcm.extend(sample.to_bytes(width, "little", signed=True) * channels)
        output.writeframes(pcm)


class AudioWaveformTests(unittest.TestCase):
    def setUp(self):
        clear_waveform_cache()
        self.addCleanup(clear_waveform_cache)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = str(Path(directory.name) / "Intro.wav")

    def test_decodes_quiet_then_loud_pcm(self):
        for width in (1, 2, 3, 4):
            for channels in (1, 2):
                with self.subTest(width=width, channels=channels):
                    write_test_wav(self.path, width=width, channels=channels)
                    decoded = load_waveform_sync(self.path)
                    self.assertTrue(decoded.is_real)
                    self.assertAlmostEqual(decoded.duration_seconds, 1.0)
                    self.assertEqual(len(decoded.peaks), 512)
                    self.assertTrue(all(0.0 <= value <= 1.0 for value in decoded.peaks))
                    self.assertGreater(min(decoded.peaks[256:]), 4 * max(decoded.peaks[:256]))

    def test_decodes_pcm_without_optional_numpy(self):
        write_test_wav(self.path, width=3, channels=2)
        expected = load_waveform_sync(self.path)
        clear_waveform_cache()
        with patch.object(audio_waveform, "np", None):
            self.assertEqual(load_waveform_sync(self.path), expected)

    def test_caches_by_normalized_path_and_file_metadata(self):
        write_test_wav(self.path)
        first = load_waveform_sync(self.path)
        alias = str(Path(self.path).parent) + os.sep + "." + os.sep + Path(self.path).name
        self.assertIs(first, load_waveform_sync(alias))
        self.assertIs(first, request_waveform(self.path))

        before = os.stat(self.path)
        write_test_wav(self.path, loud=9000)
        os.utime(self.path, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000_000))
        after_mtime = load_waveform_sync(self.path)
        self.assertNotEqual(after_mtime.peaks, first.peaks)

        before = os.stat(self.path)
        write_test_wav(self.path, frames=4000)
        os.utime(self.path, ns=(before.st_atime_ns, before.st_mtime_ns))
        after_size = load_waveform_sync(self.path)
        self.assertAlmostEqual(after_size.duration_seconds, 0.5)

        clear_waveform_cache()
        reloaded = load_waveform_sync(self.path)
        self.assertEqual(after_size, reloaded)
        self.assertIsNot(after_size, reloaded)

    def test_slice_uses_only_the_played_prefix(self):
        write_test_wav(self.path)
        waveform = load_waveform_sync(self.path)
        intro = slice_waveform(waveform, 0.42, 24)
        full = slice_waveform(waveform, 1.0, 24)
        self.assertEqual(len(intro), len(full))
        self.assertLess(max(intro) * 4, max(full))
        extended = slice_waveform(waveform, 2.0, 24)
        self.assertEqual(len(extended), 24)
        self.assertGreater(max(extended[:12]), 0.9)
        self.assertEqual(extended[12:], [0.0] * 12)
        self.assertEqual(full, slice_waveform(waveform, None, 24))
        self.assertEqual([], slice_waveform(waveform, 0.4, 0))
        self.assertEqual(len(slice_waveform(waveform, 0.001, 1024)), 1024)

    def test_missing_file_has_deterministic_fallback(self):
        first = load_waveform_sync(self.path, fallback_key="Last Stand")
        clear_waveform_cache()
        second = request_waveform(self.path, fallback_key="Last Stand")
        self.assertFalse(first.is_real)
        self.assertEqual(first, second)
        self.assertGreater(len(set(first.peaks)), 1)
        self.assertNotEqual(first, request_waveform(self.path, fallback_key="Forest Ambience"))


class AudioWaveformPaintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        clear_waveform_cache()
        self.addCleanup(clear_waveform_cache)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = str(Path(directory.name) / "Intro.wav")
        write_test_wav(self.path)

    def test_worker_deduplicates_and_delivers_once_on_main_thread(self):
        callback_threads = []
        started = Event()
        release = Event()
        decode = audio_waveform._decode

        def hold_decode(key):
            started.set()
            release.wait(2.0)
            return decode(key)

        def on_ready():
            callback_threads.append(QThread.currentThread())

        with patch.object(audio_waveform, "_decode", side_effect=hold_decode) as mocked:
            try:
                self.assertFalse(request_waveform(self.path, on_ready=on_ready).is_real)
                self.assertTrue(started.wait(2.0))
                self.assertFalse(request_waveform(self.path, on_ready=on_ready).is_real)
            finally:
                release.set()
            for _ in range(100):
                if callback_threads:
                    break
                QTest.qWait(10)
            self.assertEqual(callback_threads, [self.app.thread()])
            mocked.assert_called_once()
            self.assertTrue(request_waveform(self.path).is_real)

    def test_audio_clip_waveform_and_title_contrast(self):
        waveform = load_waveform_sync(self.path)
        timeline = TimelineEditorWidget()
        self.addCleanup(timeline.close)
        clip = ClipLabel({"path": self.path, "name": "Last Stand", "duration": 1.0},
                         "Audio", timeline_ref=timeline)
        self.addCleanup(clip.close)
        clip.resize(320, 36)
        clip.setProperty("reduced_decoration", False)
        rendered = clip.grab().toImage()
        clip.setProperty("reduced_decoration", True)
        plain = clip.grab().toImage()
        dpr = rendered.devicePixelRatio()
        open_x = round(220 * dpr)
        self.assertNotEqual(rendered.copy(open_x, 0, rendered.width() - open_x, rendered.height()),
                            plain.copy(open_x, 0, plain.width() - open_x, plain.height()))

        title_end = 29 + QFontMetrics(clip.font(), clip).horizontalAdvance(clip.text())
        bounds = QRectF(clip.rect()).adjusted(1, 1, -1, -1)
        for selected in (False, True):
            with self.subTest(selected=selected):
                background = QImage(rendered.size(), QImage.Format.Format_RGB32)
                background.setDevicePixelRatio(dpr)
                background.fill(0)
                painter = QPainter(background)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                _paint_timeline_clip(painter, bounds, "Audio", False, selected)
                paint_audio_waveform(painter, bounds, waveform, clip_duration=0.01,
                                     text_end_x=title_end, selected=selected)
                painter.end()
                colors = {
                    background.pixelColor(x, y).name()
                    for x in range(round(29 * dpr), round(title_end * dpr))
                    for y in range(round(5 * dpr), round((clip.height() - 5) * dpr))
                }
                self.assertGreaterEqual(min(contrast_ratio(INK_ON_DARK, color) for color in colors), 5.5)

    def test_mini_timelines_render_visible_audio_only(self):
        load_waveform_sync(self.path)
        for compact in (True, False):
            with self.subTest(compact=compact):
                preview = MiniTimelinePreview(compact=compact)
                self.addCleanup(preview.close)
                preview.resize(510, preview.height())
                clip = {"id": "audio", "path": self.path, "name": "Last Stand", "track": "Audio",
                        "start_time": 2.0, "duration": 18.0}
                for visible in (True, False):
                    preview.set_data([dict(clip, effective_visible=visible)], [], 0.0, None)
                    preview.setProperty("reduced_decoration", False)
                    rendered = preview.grab().toImage()
                    preview.setProperty("reduced_decoration", True)
                    plain = preview.grab().toImage()
                    if visible:
                        self.assertNotEqual(rendered, plain)
                    else:
                        self.assertEqual(rendered, plain)

    def test_paint_never_retriggers_decode_on_cache_eviction(self):
        clear_waveform_cache()
        preview = MiniTimelinePreview(compact=False)
        self.addCleanup(preview.close)
        preview.resize(520, preview.height())
        # Paint reads cache only; repeated grabs with an uncached file never schedule decodes.
        with patch.object(audio_waveform, "_decode") as mocked:
            preview._clip_snapshots = [
                {"id": "a1", "path": self.path, "name": "Track", "track": "Audio",
                 "start_time": 0.0, "duration": 10.0, "effective_visible": True}
            ]
            for _ in range(5):
                preview.grab()
            mocked.assert_not_called()

    def test_single_frame_spike_is_preserved_and_post_eof_is_silent(self):
        import struct, wave
        spike_path = os.path.join(os.path.dirname(self.path), "spike.wav")
        samples = [0] * 16000
        samples[513] = 30000  # Single-frame impulse between coarse stride positions
        with wave.open(spike_path, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(struct.pack("<" + "h" * len(samples), *samples))

        for use_numpy in (True, False):
            clear_waveform_cache()
            ctx = patch.object(audio_waveform, "np", None) if not use_numpy else patch.object(audio_waveform, "np", audio_waveform.np)
            with ctx:
                wf = load_waveform_sync(spike_path)
                self.assertTrue(wf.is_real)
                self.assertGreater(max(wf.peaks), 0.9)

        # Clip twice as long as the 1s source pads silence in the second half; 0/neg/NaN -> silence.
        bars = slice_waveform(wf, clip_duration=2.0, bar_count=40)
        self.assertEqual(len(bars), 40)
        self.assertGreater(max(bars[:20]), 0.9)
        self.assertEqual(max(bars[20:]), 0.0)
        for bad_duration in (0.0, -5.0, float("nan"), float("inf")):
            self.assertEqual(slice_waveform(wf, clip_duration=bad_duration, bar_count=12), [0.0] * 12)

    def test_mixer_unready_not_cached_and_rebind_clears_stopping_and_oversized_capped(self):
        # Transient mixer-unready must not poison the cache with None.
        fake_mp3 = os.path.join(os.path.dirname(self.path), "track.mp3")
        with open(fake_mp3, "wb") as handle:
            handle.write(b"ID3" + b"\x00" * 64)
        clear_waveform_cache()
        with patch("pygame.mixer.get_init", return_value=None):
            res = audio_waveform._decode_cached(audio_waveform._file_key(fake_mp3), audio_waveform._GENERATION)
            self.assertIsNone(res)
            self.assertNotIn(audio_waveform._file_key(fake_mp3), audio_waveform._CACHE)

        # Oversized compressed files skip pygame.mixer.Sound cleanly.
        with patch.object(audio_waveform, "_MAX_COMPRESSED_BYTES", 16), \
             patch("pygame.mixer.Sound") as mocked_sound:
            res = audio_waveform._decode(audio_waveform._file_key(fake_mp3))
            self.assertIsNone(res)
            mocked_sound.assert_not_called()

        # Stopping with _DISPATCHER=None still clears _STOPPING when binding to a fresh app.
        audio_waveform.shutdown_waveform_loader()
        audio_waveform._DISPATCHER = None
        self.assertTrue(audio_waveform._STOPPING.is_set())
        wf = load_waveform_sync(self.path)
        self.assertFalse(audio_waveform._STOPPING.is_set())
        self.assertTrue(wf.is_real)


if __name__ == "__main__":
    unittest.main()
