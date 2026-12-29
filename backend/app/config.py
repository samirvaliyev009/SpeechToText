"""Paths and start-up configuration.

Everything the user can change at run time lives in the database (see
``settings_store``). This module only holds what must be known before the
database is open: directories, port and the database URL. Values come from
environment variables or from the optional ``.env`` file in the project root.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


if os.environ.get("STT_IGNORE_ENV_FILE") != "1":
    _load_env_file(ROOT / ".env")

HOST = "127.0.0.1"  # Never exposed to the network: recordings stay on this computer.
PORT = int(os.environ.get("STT_PORT", "8000"))

DATA_DIR = Path(os.environ.get("STT_DATA_DIR") or ROOT / "data").resolve()
UPLOAD_DIR = DATA_DIR / "recordings"  # original files, never modified
MEDIA_DIR = DATA_DIR / "media"  # playback copies and waveforms
WORK_DIR = DATA_DIR / "work"  # temporary files of the running job
MODEL_DIR = Path(os.environ.get("STT_MODEL_DIR") or DATA_DIR / "models").resolve()
LOG_DIR = DATA_DIR / "logs"
PID_FILE = DATA_DIR / "server.json"
FRONTEND_DIST = ROOT / "frontend" / "dist"

DATABASE_URL = os.environ.get("DATABASE_URL") or f"sqlite:///{(DATA_DIR / 'app.db').as_posix()}"
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".mp4"}


def ensure_dirs() -> None:
    for directory in (DATA_DIR, UPLOAD_DIR, MEDIA_DIR, WORK_DIR, MODEL_DIR, LOG_DIR):
        directory.mkdir(parents=True, exist_ok=True)
