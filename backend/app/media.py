"""FFmpeg work: validation, playback copy, waveform and the 16 kHz input for Whisper."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import config

SAMPLE_RATE = 16000
_PEAK_RATE = 8000
_PEAK_WINDOW = 400  # 50 ms
_MAX_PEAKS = 3000

# "standard" removes rumble below the voice range. "denoise" also subtracts steady background noise.
AUDIO_FILTERS = {
    "off": None,
    "standard": "highpass=f=70",
    "denoise": "highpass=f=80,afftdn=nr=12:nf=-35:tn=1",
}

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class MediaError(Exception):
    """The file cannot be used. The message is shown to the user as it is."""


@lru_cache(maxsize=1)
def ffmpeg_path() -> str:
    override = os.environ.get("STT_FFMPEG")
    if override and Path(override).is_file():
        return override
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        found = shutil.which("ffmpeg")
        if found:
            return found
    raise MediaError("FFmpeg tapılmadı. install.bat faylını yenidən işə salın.")


@lru_cache(maxsize=1)
def ffmpeg_version() -> str | None:
    try:
        out = subprocess.run(
            [ffmpeg_path(), "-version"], capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW
        ).stdout
        return out.split()[2] if out else None
    except Exception:
        return None


@dataclass
class ProbeResult:
    duration: float
    codec: str


def probe(path: Path) -> ProbeResult:
    """Check that the file really contains audio that can be decoded."""
    import av

    try:
        with av.open(str(path)) as container:
            if not container.streams.audio:
                raise MediaError("Faylda səs axını tapılmadı.")
            stream = container.streams.audio[0]
            codec = stream.codec_context.name
            duration = 0.0
            if stream.duration and stream.time_base:
                duration = float(stream.duration * stream.time_base)
            elif container.duration:
                duration = container.duration / av.time_base
            decoded = 0
            for frame in container.decode(stream):
                decoded += frame.samples
                if decoded >= frame.sample_rate:  # one second is enough to know that it works
                    break
            if decoded == 0:
                raise MediaError("Faylda səs məlumatı yoxdur və ya fayl zədələnib.")
            return ProbeResult(max(duration, 0.0), codec)
    except MediaError:
        raise
    except Exception as exc:  # PyAV raises many different error types for broken files
        raise MediaError("Fayl zədələnib və ya səs faylı deyil.") from exc


def media_dir(recording_id: str) -> Path:
    return config.MEDIA_DIR / recording_id


def playback_path(recording_id: str) -> Path:
    return media_dir(recording_id) / "playback.mp3"


def peaks_path(recording_id: str) -> Path:
    return media_dir(recording_id) / "peaks.json"


@dataclass
class PrepareResult:
    duration: float
    warning: str | None


def prepare(recording_id: str, source: Path, bitrate_kbps: int) -> PrepareResult:
    """Decode the whole file once: playback copy, waveform and exact duration.

    The copy is a constant-bitrate MP3 because every browser plays it and can seek in it
    accurately, which is not true for all of the supported upload formats.
    """
    target = media_dir(recording_id)
    target.mkdir(parents=True, exist_ok=True)
    temporary = target / "playback.part.mp3"
    command = [
        ffmpeg_path(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
        "-i", str(source),
        "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "44100", "-c:a", "libmp3lame",
        "-b:a", f"{bitrate_kbps}k", str(temporary),
        "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(_PEAK_RATE), "-f", "s16le", "pipe:1",
    ]  # fmt: skip
    process = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW
    )
    errors: list[bytes] = []
    reader = threading.Thread(target=lambda: errors.append(process.stderr.read()), daemon=True)
    reader.start()

    peaks: list[np.ndarray] = []
    samples = 0
    rest = b""
    window_bytes = _PEAK_WINDOW * 2
    while chunk := process.stdout.read(window_bytes * 1000):
        chunk = rest + chunk
        usable = len(chunk) - len(chunk) % window_bytes
        rest = chunk[usable:]
        if usable:
            data = np.frombuffer(chunk[:usable], dtype=np.int16).astype(np.int32)
            peaks.append(np.abs(data.reshape(-1, _PEAK_WINDOW)).max(axis=1))
            samples += data.size
    samples += len(rest) // 2
    code = process.wait()
    reader.join(5)

    if samples < _PEAK_RATE // 10:
        temporary.unlink(missing_ok=True)
        raise MediaError("Səs faylını oxumaq mümkün olmadı: fayl boşdur və ya zədələnib.")

    os.replace(temporary, playback_path(recording_id))
    levels = np.concatenate(peaks) if peaks else np.zeros(1)
    peaks_path(recording_id).write_text(json.dumps(_reduce_peaks(levels)), encoding="utf-8")

    message = (errors[0] if errors else b"").strip()
    warning = None
    if code != 0 or message:
        warning = "Faylın bir hissəsi zədələnmiş ola bilər. Yalnız oxuna bilən hissə istifadə olunacaq."
    return PrepareResult(samples / _PEAK_RATE, warning)


def _reduce_peaks(levels: np.ndarray) -> list[int]:
    if len(levels) > _MAX_PEAKS:
        edges = np.linspace(0, len(levels), _MAX_PEAKS + 1).astype(int)
        levels = np.maximum.reduceat(levels, edges[:-1])
    top = max(float(np.percentile(levels, 99.5)), 1.0)
    return [int(v) for v in np.clip(levels / top * 100, 0, 100)]


def extract_for_whisper(source: Path, target: Path, audio_mode: str) -> None:
    """Write 16 kHz mono 16-bit raw PCM. Raw PCM can be memory-mapped, so long files need little RAM."""
    command = [
        ffmpeg_path(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
        "-i", str(source), "-map", "0:a:0", "-vn",
    ]  # fmt: skip
    audio_filter = AUDIO_FILTERS.get(audio_mode)
    if audio_filter:
        command += ["-af", audio_filter]
    command += ["-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", str(target)]
    result = subprocess.run(command, capture_output=True, creationflags=NO_WINDOW)
    if not target.exists() or target.stat().st_size < SAMPLE_RATE // 5:
        detail = result.stderr.decode("utf-8", "replace").strip()[-300:]
        raise MediaError(f"Səsin emala hazırlanması alınmadı. {detail}".strip())
