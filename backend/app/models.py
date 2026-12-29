"""Catalogue of speech models: what exists, what is installed, downloading and choosing."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import config, hardware
from .download import DownloadCancelled, DownloadError, download_file
from .media import NO_WINDOW
from .model_catalog import CATALOG, DETECTOR, ModelInfo

HUB = os.environ.get("STT_MODEL_HUB", "https://huggingface.co").rstrip("/")


BY_ID = {m.id: m for m in CATALOG}
_KNOWN = {*BY_ID, DETECTOR.id}
_REQUIRED = ("model.bin", "config.json", "tokenizer.json")
_SAFE_ID = re.compile(r"^[\w.\-]{1,100}$")


def is_installed(model_id: str) -> bool:
    if not _SAFE_ID.match(model_id) or model_id.startswith("."):
        return False
    folder = config.MODEL_DIR / model_id
    if not all((folder / name).is_file() for name in _REQUIRED):
        return False
    return model_id not in _KNOWN or (folder / "installed.json").is_file()


def custom_models() -> list[str]:
    """Folders with a CTranslate2 Whisper model that the user copied into data/models."""
    if not config.MODEL_DIR.is_dir():
        return []
    return sorted(
        p.name for p in config.MODEL_DIR.iterdir() if p.is_dir() and p.name not in _KNOWN and is_installed(p.name)
    )


def installed_models() -> list[str]:
    known = sorted((m for m in CATALOG if is_installed(m.id)), key=lambda m: m.quality)
    return [m.id for m in known] + custom_models()


def display_name(model_id: str | None) -> str:
    if not model_id:
        return ""
    return BY_ID[model_id].name if model_id in BY_ID else model_id


def recommended() -> str:
    """Best model for Azerbaijani that this computer has enough memory for."""
    hw = hardware.detect()
    # The small model is hardly faster; what it saves is memory.
    return "az-turbo" if hw.gpu_usable or hw.ram_gb >= 5.5 else "az-small"


def resolve(model_id: str, language: str = "az") -> str | None:
    """Turn "auto" into an installed model. Returns None when nothing suitable is installed."""
    if model_id != "auto":
        return model_id if is_installed(model_id) else None
    installed = installed_models()
    if language not in ("az", "auto"):
        for candidate in installed:
            if candidate in BY_ID and BY_ID[candidate].multilingual:
                return candidate
    best = recommended()
    if best in installed:
        return best
    return installed[0] if installed else None


@dataclass
class DownloadState:
    model_id: str
    status: str = "downloading"  # downloading | installing | done | failed | cancelled
    done_bytes: int = 0
    total_bytes: int = 0
    error: str | None = None
    cancel: threading.Event = field(default_factory=threading.Event)

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "done_bytes": self.done_bytes,
            "total_bytes": self.total_bytes,
            "error": self.error,
        }


def download_size(model: ModelInfo) -> int:
    """Bytes that installing this model still has to fetch."""
    return sum(m.download_bytes for m in (DETECTOR, model) if not is_installed(m.id))


def install(model: ModelInfo, on_state: Callable[[str, int, int], None], cancelled: Callable[[], bool]) -> None:
    """Install a model together with the language detector. Raises DownloadError or DownloadCancelled."""
    total = download_size(model)
    before = 0
    if not is_installed(DETECTOR.id):
        _install_one(DETECTOR, lambda status, done: on_state("downloading", done, total), cancelled)
        before = DETECTOR.download_bytes
    if not is_installed(model.id):
        _install_one(model, lambda status, done: on_state(status, before + done, total), cancelled)


def _install_one(model: ModelInfo, on_state: Callable[[str, int], None], cancelled: Callable[[], bool]) -> None:
    config.MODEL_DIR.mkdir(parents=True, exist_ok=True)
    needed = model.download_bytes + (int(model.weights_gb * 1024**3) if model.convert else 0)
    if shutil.disk_usage(config.MODEL_DIR).free < needed + 200 * 1024**2:
        raise DownloadError(f"Diskdə boş yer azdır: bu model üçün ən azı {needed / 1024**3:.1f} GB lazımdır.")

    folder = config.MODEL_DIR / f".download-{model.id}"
    done = {f.name: 0 for f in model.files}

    def progress(name: str, value: int) -> None:
        done[name] = value
        on_state("downloading", sum(done.values()))

    for item in model.files:
        url = f"{HUB}/{model.repo}/resolve/{model.revision}/{item.name}"
        download_file(url, folder / item.name, item.size, item.sha256, lambda n, f=item.name: progress(f, n), cancelled)

    on_state("installing", model.download_bytes)
    ready = folder
    if model.convert:
        ready = config.MODEL_DIR / f".convert-{model.id}"
        shutil.rmtree(ready, ignore_errors=True)
        result = subprocess.run(
            [sys.executable, "-m", "app.convert", str(folder), str(ready)],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True,
            encoding="utf-8", errors="replace", creationflags=NO_WINDOW,
        )  # fmt: skip
        if result.returncode != 0:
            raise DownloadError(f"Modeli çevirmək alınmadı: {result.stderr.strip()[-300:]}")
    (ready / "installed.json").write_text(
        json.dumps({"repo": model.repo, "revision": model.revision}), encoding="utf-8"
    )
    if model.path.exists():
        shutil.rmtree(model.path)
    os.replace(ready, model.path)
    if model.convert:
        shutil.rmtree(folder, ignore_errors=True)


class DownloadManager:
    """Runs model downloads in the background, one thread per model."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.states: dict[str, DownloadState] = {}

    def start(self, model_id: str) -> DownloadState:
        model = BY_ID[model_id]
        with self._lock:
            state = self.states.get(model_id)
            if state and state.status in ("downloading", "installing"):
                return state
            state = DownloadState(model_id, total_bytes=download_size(model))
            self.states[model_id] = state
        threading.Thread(target=self._run, args=(model, state), daemon=True, name=f"download-{model_id}").start()
        return state

    def _run(self, model: ModelInfo, state: DownloadState) -> None:
        def update(status: str, done: int, total: int) -> None:
            state.status, state.done_bytes, state.total_bytes = status, done, total

        try:
            install(model, update, state.cancel.is_set)
            state.status = "done"
        except DownloadCancelled:
            state.status = "cancelled"
        except DownloadError as exc:
            state.status, state.error = "failed", str(exc)
        except Exception as exc:
            state.status, state.error = "failed", f"Gözlənilməz xəta: {exc}"

    def cancel(self, model_id: str) -> None:
        state = self.states.get(model_id)
        if state:
            state.cancel.set()

    def cancel_all(self) -> None:
        for state in self.states.values():
            state.cancel.set()


def remove(model_id: str) -> None:
    if not _SAFE_ID.match(model_id) or model_id.startswith("."):
        return
    for folder in (model_id, f".download-{model_id}", f".convert-{model_id}"):
        shutil.rmtree(config.MODEL_DIR / folder, ignore_errors=True)

