"""The tests run the real application against a temporary data folder.

By default they use SQLite. Set TEST_DATABASE_URL to run them on PostgreSQL
(the tables of that database are dropped first).
"""

import os
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
import pytest

_DATA = tempfile.mkdtemp(prefix="stt-test-")
os.environ["STT_IGNORE_ENV_FILE"] = "1"
os.environ["STT_DATA_DIR"] = _DATA
os.environ["STT_MODEL_DIR"] = str(Path(_DATA) / "models")
if os.environ.get("TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
else:
    os.environ.pop("DATABASE_URL", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


@pytest.fixture(scope="session")
def tone(tmp_path_factory) -> bytes:
    """A valid WAV file, 12 seconds long."""
    path = tmp_path_factory.mktemp("audio") / "tone.wav"
    t = np.arange(16000 * 12) / 16000
    samples = (np.sin(2 * np.pi * 220 * t) * 8000).astype(np.int16)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(samples.tobytes())
    return path.read_bytes()


class FakeWorker:
    """Stands in for the recognition process and plays back a script of events."""

    script: list = []
    jobs: list = []

    def __init__(self, *key):
        import queue

        self.key = key
        self.events = queue.Queue()
        self.alive = True

    def send(self, job):
        type(self).jobs.append(job)
        for event in type(self).script:
            self.events.put(event)

    def stop(self):
        self.alive = False


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app import db, main, models

    if os.environ.get("TEST_DATABASE_URL"):
        db.Base.metadata.drop_all(db.engine)
    for model in ("az-turbo", "language-detector"):
        folder = models.config.MODEL_DIR / model
        folder.mkdir(parents=True)
        for name in ("model.bin", "config.json", "tokenizer.json", "installed.json"):
            (folder / name).write_text("{}")
    with TestClient(main.app, base_url="http://127.0.0.1:8000") as test_client:
        yield test_client


@pytest.fixture
def worker(monkeypatch):
    from app import jobs, main

    FakeWorker.jobs = []
    main.manager._close_worker()
    monkeypatch.setattr(jobs, "Worker", FakeWorker)
    yield FakeWorker
    main.manager._close_worker()
