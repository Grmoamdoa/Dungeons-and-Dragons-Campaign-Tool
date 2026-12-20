"""Decode and cache display peaks independently of timeline audio playback."""

from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from hashlib import blake2b
import logging
from math import isfinite, pi, sin
import os
import stat
from struct import Struct, error as StructError
import sys
from threading import Condition, Event, Lock, Thread
import wave

from PyQt6 import sip
from PyQt6.QtCore import QCoreApplication, QObject, QThread, Qt, pyqtSignal, pyqtSlot

try:
    import numpy as np
except ImportError:
    np = None


@dataclass(frozen=True)
class AudioWaveform:
    peaks: tuple[float, ...]
    duration_seconds: float
    is_real: bool


_PEAK_BINS = 512
_CHUNK_FRAMES = 65536
_CACHE_SIZE = 256
_MAX_COMPRESSED_BYTES = 25 * 1024 * 1024  # 25 MiB cap prevents huge compressed RAM spikes
_MIXER_UNREADY = object()

_FileKey = tuple[str, int, int]
_CACHE: OrderedDict[_FileKey, AudioWaveform | None] = OrderedDict()
_PENDING: dict[_FileKey, set[Callable[[], None]]] = {}
_CONDITION = Condition()
_DECODE_LOCK = Lock()
_MIXER_LOCK = Lock()
_STOPPING = Event()
_GENERATION = 0
_WORKER: Thread | None = None
_LOGGER = logging.getLogger(__name__)


def audio_mixer_lock() -> Lock:
    """Shared lock serializing SDL_mixer audio loading across playback and waveform decoding."""
    return _MIXER_LOCK


class _CompletionDispatcher(QObject):
    completed = pyqtSignal(object, object)

    def __init__(self, app: QCoreApplication):
        super().__init__(app)
        self.completed.connect(self._deliver, Qt.ConnectionType.QueuedConnection)
        app.aboutToQuit.connect(shutdown_waveform_loader, Qt.ConnectionType.DirectConnection)
        app.destroyed.connect(shutdown_waveform_loader, Qt.ConnectionType.DirectConnection)

    @pyqtSlot(object, object)
    def _deliver(self, generation, callbacks):
        for callback in callbacks:
            with _CONDITION:
                if generation != _GENERATION or _STOPPING.is_set():
                    return
            try:
                callback()
            except Exception:
                _LOGGER.exception("Audio waveform callback failed")


_DISPATCHER: _CompletionDispatcher | None = None


def _bind_dispatcher():
    global _DISPATCHER
    app = QCoreApplication.instance()
    if app is None or app.thread() != QThread.currentThread():
        return
    if _DISPATCHER is not None and not sip.isdeleted(_DISPATCHER):
        return
    if _DISPATCHER is not None:
        shutdown_waveform_loader()
    # Always clear stopping state when binding to a fresh QApplication instance.
    _STOPPING.clear()
    _DISPATCHER = _CompletionDispatcher(app)


@lru_cache(maxsize=64)
def fallback_waveform(seed_text: str, bins: int = 160) -> AudioWaveform:
    """Make a repeatable phrase-shaped placeholder for a clip."""
    seed = blake2b(seed_text.encode("utf-8", errors="surrogatepass"), digest_size=3).digest()
    phase_a, phase_b, phase_c = (part * (2 * pi / 256) for part in seed)
    peaks = []
    for i in range(bins):
        x = (i + 0.5) / bins
        phrase = 0.25 + 0.68 * (0.5 + 0.5 * sin(2 * pi * x * 2.3 + phase_a)) ** 2
        pulse = 0.45 + 0.55 * abs(sin(2 * pi * x * 8.5 + phase_b))
        texture = 0.67 + 0.33 * abs(sin(2 * pi * x * 33 + phase_c))
        peaks.append(0.08 + phrase * pulse * texture)
    return AudioWaveform(tuple(peaks), 0.0, False)


def _file_key(path: str | None) -> _FileKey | None:
    if not path:
        return None
    try:
        normalized = os.path.normpath(path)
        info = os.stat(normalized)
    except (OSError, TypeError, ValueError):
        return None
    if stat.S_ISREG(info.st_mode):
        return normalized, info.st_mtime_ns, info.st_size
    return None


def _chunk_bin_range(frame_offset: int, chunk_end: int, total_frames: int, bins: int) -> tuple[int, int]:
    """Return inclusive bin indices whose frame partitions intersect [frame_offset, chunk_end)."""
    start_bin = max(0, ((frame_offset + 1) * bins - 1) // total_frames)
    end_bin = min(bins - 1, (chunk_end * bins - 1) // total_frames)
    return start_bin, end_bin


def _accumulate_chunk_numpy(chunk_bytes, frame_offset, total_frames, bins, peaks, channels, width, sample_format, byte_order):
    frame_size = channels * width
    chunk_frames = len(chunk_bytes) // frame_size
    if not chunk_frames:
        return
    pcm = memoryview(chunk_bytes)[:chunk_frames * frame_size]
    if width == 3:
        raw_u8 = np.frombuffer(pcm, dtype=np.uint8).reshape(chunk_frames, channels, 3).astype(np.int32)
        samples = raw_u8[..., 0] | (raw_u8[..., 1] << 8) | (raw_u8[..., 2] << 16)
        samples = (samples ^ 0x800000) - 0x800000
        frame_mag = np.abs(samples).max(axis=1)
    else:
        dtype = np.dtype(f"{byte_order}{sample_format}{width}")
        samples = np.frombuffer(pcm, dtype=dtype).reshape(chunk_frames, channels)
        if sample_format == "f":
            vals = np.abs(samples.astype(np.float32, copy=False))
            np.nan_to_num(vals, copy=False, nan=0.0, posinf=0.0, neginf=0.0)
            frame_mag = vals.max(axis=1)
        elif sample_format == "u":
            midpoint = 1 << (width * 8 - 1)
            frame_mag = np.abs(samples.astype(np.int64) - midpoint).max(axis=1)
        else:
            frame_mag = np.abs(samples.astype(np.int64)).max(axis=1)

    chunk_end = frame_offset + chunk_frames
    start_bin, end_bin = _chunk_bin_range(frame_offset, chunk_end, total_frames, bins)
    for b in range(start_bin, end_bin + 1):
        b_start = max(frame_offset, (b * total_frames) // bins) - frame_offset
        b_end = min(chunk_end, ((b + 1) * total_frames) // bins) - frame_offset
        if b_end > b_start:
            val = float(frame_mag[b_start:b_end].max())
            if val > peaks[b]:
                peaks[b] = val


def _accumulate_chunk_stdlib(chunk_bytes, frame_offset, total_frames, bins, peaks, channels, width, sample_format, byte_order):
    """Exact full-frame peak extraction without NumPy."""
    frame_size = width * channels
    chunk_frames = len(chunk_bytes) // frame_size
    if not chunk_frames:
        return
    chunk_end = frame_offset + chunk_frames
    start_bin, end_bin = _chunk_bin_range(frame_offset, chunk_end, total_frames, bins)

    is_native_int16 = (
        width == 2
        and sample_format == "i"
        and (
            byte_order in ("=", "@")
            or (byte_order == "<" and sys.byteorder == "little")
            or (byte_order == ">" and sys.byteorder == "big")
        )
    )
    if is_native_int16:
        pcm = memoryview(chunk_bytes)[:chunk_frames * frame_size].cast("h")
        for b in range(start_bin, end_bin + 1):
            b_start = max(frame_offset, (b * total_frames) // bins) - frame_offset
            b_end = min(chunk_end, ((b + 1) * total_frames) // bins) - frame_offset
            if b_end > b_start:
                bin_slice = pcm[b_start * channels:b_end * channels]
                hi = max(bin_slice)
                lo = min(bin_slice)
                mag = float(hi if hi >= -lo else -lo)
                if mag > peaks[b]:
                    peaks[b] = mag
        return

    midpoint = (1 << (width * 8 - 1)) if sample_format == "u" else 0
    type_codes = {1: "b", 2: "h", 4: "i"}
    if width == 3:
        def magnitude(offset):
            return max(abs(int.from_bytes(chunk_bytes[i:i + 3], "little", signed=True))
                       for i in range(offset, offset + frame_size, 3))
    elif sample_format == "f":
        unpack = Struct(byte_order + "f" * channels).unpack_from

        def magnitude(offset):
            return max((abs(sample) for sample in unpack(chunk_bytes, offset) if isfinite(sample)), default=0.0)
    else:
        code = type_codes[width]
        if sample_format == "u":
            code = code.upper()
        unpack = Struct(byte_order + code * channels).unpack_from

        def magnitude(offset):
            return max(abs(sample - midpoint) for sample in unpack(chunk_bytes, offset))

    for b in range(start_bin, end_bin + 1):
        b_start = max(frame_offset, (b * total_frames) // bins) - frame_offset
        b_end = min(chunk_end, ((b + 1) * total_frames) // bins) - frame_offset
        if b_end > b_start:
            best = peaks[b]
            for frame_idx in range(b_start, b_end):
                mag = magnitude(frame_idx * frame_size)
                if mag > best:
                    best = mag
            peaks[b] = float(best)


def _pcm_peaks(raw, rate, channels, width, sample_format, byte_order):
    frame_size = channels * width
    total_frames = len(raw) // frame_size
    if not total_frames:
        return None
    bins = min(_PEAK_BINS, total_frames)
    peaks = [0.0] * bins
    view = memoryview(raw)
    accum = _accumulate_chunk_numpy if np is not None else _accumulate_chunk_stdlib
    for offset in range(0, total_frames, _CHUNK_FRAMES):
        if _STOPPING.is_set():
            return None
        end = min(total_frames, offset + _CHUNK_FRAMES)
        accum(view[offset * frame_size:end * frame_size], offset, total_frames, bins, peaks,
              channels, width, sample_format, byte_order)

    maximum = max(peaks)
    normalized = tuple((peak / maximum) ** 0.85 if maximum else 0.0 for peak in peaks)
    return AudioWaveform(normalized, total_frames / rate, True)


def _decode_wav_streaming(path: str, file_size: int) -> AudioWaveform | None:
    with wave.open(path, "rb") as source:
        width = source.getsampwidth()
        channels = source.getnchannels()
        rate = source.getframerate()
        if width not in (1, 2, 3, 4) or channels <= 0 or rate <= 0:
            return None
        frame_size = width * channels
        total_frames = min(source.getnframes(), file_size // frame_size)
        if total_frames <= 0:
            return None
        bins = min(_PEAK_BINS, total_frames)
        peaks = [0.0] * bins
        sample_format = "u" if width == 1 else "i"
        accum = _accumulate_chunk_numpy if np is not None else _accumulate_chunk_stdlib
        frames_read = 0
        while frames_read < total_frames:
            if _STOPPING.is_set():
                return None
            to_read = min(_CHUNK_FRAMES, total_frames - frames_read)
            chunk = source.readframes(to_read)
            if not chunk:
                break
            actual_frames = len(chunk) // frame_size
            if actual_frames <= 0:
                break
            accum(chunk, frames_read, total_frames, bins, peaks, channels, width, sample_format, "<")
            frames_read += actual_frames
        if frames_read <= 0:
            return None
        maximum = max(peaks)
        normalized = tuple((peak / maximum) ** 0.85 if maximum else 0.0 for peak in peaks)
        return AudioWaveform(normalized, frames_read / rate, True)


def _decode(key: _FileKey) -> AudioWaveform | None | object:
    path, _, size = key
    extension = os.path.splitext(path)[1].lower()
    if extension == ".wav":
        try:
            result = _decode_wav_streaming(path, size)
            if result is not None:
                return result
        except (wave.Error, EOFError, OSError, ValueError, StructError, MemoryError, OverflowError):
            pass
    if extension not in {".wav", ".mp3", ".ogg", ".flac"} or _STOPPING.is_set():
        return None
    if size > _MAX_COMPRESSED_BYTES:
        return None
    try:
        import pygame
    except ImportError:
        return None

    # Serialize SDL_mixer loading with timeline/battle playback via _MIXER_LOCK.
    try:
        with _MIXER_LOCK:
            if _STOPPING.is_set():
                return None
            mixer_format = pygame.mixer.get_init()
            if not mixer_format:
                return _MIXER_UNREADY
            rate, sample_bits, channels = mixer_format
            sound = pygame.mixer.Sound(path)
            raw = sound.get_raw()
            del sound
        sample_format = "f" if sample_bits == -32 else ("u" if sample_bits > 0 else "i")
        return _pcm_peaks(raw, rate, channels, abs(sample_bits) // 8, sample_format, "=")
    except (pygame.error, OSError, ValueError, StructError, MemoryError, OverflowError):
        return None


def _decode_cached(key, generation, *, retry_failed=False):
    with _DECODE_LOCK:
        with _CONDITION:
            if generation != _GENERATION or _STOPPING.is_set():
                return None
            if key in _CACHE and (_CACHE[key] is not None or not retry_failed):
                _CACHE.move_to_end(key)
                return _CACHE[key]
        waveform = _decode(key)
        if waveform is _MIXER_UNREADY:
            return None
        with _CONDITION:
            if generation == _GENERATION and not _STOPPING.is_set():
                _CACHE[key] = waveform
                _CACHE.move_to_end(key)
                if len(_CACHE) > _CACHE_SIZE:
                    _CACHE.popitem(last=False)
        return waveform


def _worker_main():
    while True:
        with _CONDITION:
            _CONDITION.wait_for(lambda: _STOPPING.is_set() or _PENDING)
            if _STOPPING.is_set():
                return
            key = next(iter(_PENDING))
            generation = _GENERATION
        waveform = _decode_cached(key, generation)
        with _CONDITION:
            if generation != _GENERATION:
                continue
            callbacks = _PENDING.pop(key, ())
            if waveform is not None and callbacks and _DISPATCHER is not None:
                if not sip.isdeleted(_DISPATCHER):
                    _DISPATCHER.completed.emit(generation, tuple(callbacks))


def get_cached_waveform(path: str | None, *, fallback_key: str = "") -> AudioWaveform:
    """Pure read-only lookup for paint paths; never schedules background decoding."""
    key = _file_key(path)
    if key is not None:
        with _CONDITION:
            if key in _CACHE:
                _CACHE.move_to_end(key)
                waveform = _CACHE[key]
                if waveform is not None:
                    return waveform
    return fallback_waveform(fallback_key or path or "")


def load_waveform_sync(path: str | None, *, fallback_key: str = "") -> AudioWaveform:
    """Load real peaks immediately, retrying a previous failed background load."""
    _bind_dispatcher()
    key = _file_key(path)
    with _CONDITION:
        generation = _GENERATION
    waveform = _decode_cached(key, generation, retry_failed=True) if key is not None else None
    return waveform or fallback_waveform(fallback_key or path or "")


def request_waveform(
    path: str | None, *, fallback_key: str = "", on_ready: Callable[[], None] | None = None,
) -> AudioWaveform:
    """Read cached peaks or schedule one decode and return a placeholder."""
    global _WORKER
    _bind_dispatcher()
    key = _file_key(path)
    with _CONDITION:
        if key is not None and not _STOPPING.is_set():
            if key in _CACHE:
                _CACHE.move_to_end(key)
                waveform = _CACHE[key]
                if waveform is not None:
                    return waveform
            else:
                callbacks = _PENDING.setdefault(key, set())
                if on_ready is not None:
                    callbacks.add(on_ready)
                if _WORKER is None or not _WORKER.is_alive():
                    _WORKER = Thread(target=_worker_main, name="audio-waveform", daemon=True)
                    _WORKER.start()
                _CONDITION.notify()
    return fallback_waveform(fallback_key or path or "")


def _resample_peaks(peaks: tuple[float, ...], count: int, bar_count: int) -> list[float]:
    if bar_count <= 0:
        return []
    if count <= 0:
        return [0.0] * bar_count
    if bar_count <= count:
        return [max(peaks[i * count // bar_count:(i + 1) * count // bar_count])
                for i in range(bar_count)]
    if count == 1:
        return [peaks[0]] * bar_count
    bars = []
    for i in range(bar_count):
        left, remainder = divmod(i * (count - 1), bar_count - 1)
        fraction = remainder / (bar_count - 1)
        right = min(left + 1, count - 1)
        bars.append(peaks[left] + (peaks[right] - peaks[left]) * fraction)
    return bars


def slice_waveform(waveform: AudioWaveform, clip_duration: float | None, bar_count: int) -> list[float]:
    """Resample the played portion of a waveform, padding silence past source EOF."""
    if bar_count <= 0:
        return []
    if clip_duration is not None and (not isfinite(clip_duration) or clip_duration <= 0.0):
        return [0.0] * bar_count
    peaks = waveform.peaks
    count = len(peaks)
    if not count:
        return [0.0] * bar_count
    if waveform.is_real and waveform.duration_seconds > 0.0 and clip_duration is not None:
        if clip_duration > waveform.duration_seconds:
            played_bars = max(1, min(bar_count, round(bar_count * (waveform.duration_seconds / clip_duration))))
            bars = _resample_peaks(peaks, count, played_bars)
            if played_bars < bar_count:
                bars.extend([0.0] * (bar_count - played_bars))
            return bars
        fraction = min(1.0, clip_duration / waveform.duration_seconds)
        count = max(1, round(count * fraction))
    return _resample_peaks(peaks, count, bar_count)


def clear_waveform_cache():
    """Invalidate cached results, queued decodes, and queued repaint callbacks."""
    global _GENERATION
    with _CONDITION:
        _GENERATION += 1
        _CACHE.clear()
        _PENDING.clear()
        fallback_waveform.cache_clear()


def shutdown_waveform_loader():
    """Cancel pending decodes and drain the worker before quitting the mixer."""
    with _CONDITION:
        _STOPPING.set()
        clear_waveform_cache()
        worker = _WORKER
        _CONDITION.notify_all()
    with _DECODE_LOCK:
        pass
    if worker is not None:
        worker.join()
