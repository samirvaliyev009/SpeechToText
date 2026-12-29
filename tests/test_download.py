"""Model downloads against a small local server that misbehaves like a real one."""

import hashlib
import http.server
import threading

import pytest

from app import download, models
from app.model_catalog import ModelFile, ModelInfo

DATA = bytes(range(256)) * 4096  # 1 MB


class Hub(http.server.BaseHTTPRequestHandler):
    requests: list = []
    failures: list = []  # status codes to answer first
    cut_after: int | None = None

    def do_GET(self):
        begin = int((self.headers.get("Range") or "bytes=0-")[6:-1])
        type(self).requests.append((self.path, begin))
        if type(self).failures:
            self.send_response(type(self).failures.pop(0))
            self.send_header("Retry-After", "1")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = DATA[begin:]
        self.send_response(206 if begin else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        cut, type(self).cut_after = type(self).cut_after, None
        self.wfile.write(body[:cut])
        if cut:
            self.close_connection = True

    def log_message(self, *args):
        pass


@pytest.fixture
def hub(monkeypatch):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Hub.requests, Hub.failures, Hub.cut_after = [], [], None
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def fetch(hub, target, sha256=None, cancelled=lambda: False):
    seen = []
    download.download_file(f"{hub}/file", target, len(DATA), sha256, seen.append, cancelled)
    return seen


def test_download_waits_when_the_server_is_busy_and_resumes_after_a_cut(hub, tmp_path):
    Hub.failures, Hub.cut_after = [429], 600_000
    seen = fetch(hub, tmp_path / "f", hashlib.sha256(DATA).hexdigest())
    assert (tmp_path / "f").read_bytes() == DATA and seen[-1] == len(DATA)
    assert [begin for _, begin in Hub.requests] == [0, 0, 600_000]
    assert not (tmp_path / "f.part").exists()


def test_cancelled_download_continues_later(hub, tmp_path):
    with pytest.raises(download.DownloadCancelled):
        fetch(hub, tmp_path / "f", cancelled=lambda: bool((tmp_path / "f.part").exists() and Hub.requests))
    (tmp_path / "f.part").write_bytes(DATA[:1000])
    fetch(hub, tmp_path / "f")
    assert Hub.requests[-1][1] == 1000 and (tmp_path / "f").read_bytes() == DATA


def test_damaged_download_is_refused(hub, tmp_path):
    with pytest.raises(download.DownloadError, match="zədələnib"):
        fetch(hub, tmp_path / "f", "0" * 64)
    assert not list(tmp_path.iterdir())


def test_only_missing_parts_are_installed(hub, tmp_path, monkeypatch):
    def model(name):
        files = tuple(ModelFile(f, len(DATA)) for f in ("model.bin", "config.json", "tokenizer.json"))
        return ModelInfo(name, name, "", name, "main", files, 0.1, 1, 1, 1, 1, True, 1)

    detector, speech = model("detector"), model("speech")
    monkeypatch.setattr(models.config, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(models, "HUB", hub)
    monkeypatch.setattr(models, "DETECTOR", detector)
    monkeypatch.setattr(models, "_KNOWN", {"detector", "speech"})
    states = []
    models.install(speech, lambda *state: states.append(state), lambda: False)
    assert models.is_installed("speech") and models.is_installed("detector")
    assert states[-1] == ("installing", len(DATA) * 6, len(DATA) * 6)
    assert models.download_size(speech) == 0

    models.remove("detector")
    Hub.requests = []
    assert models.download_size(speech) == len(DATA) * 3
    models.install(speech, lambda *state: None, lambda: False)
    assert {path.split("/")[1] for path, _ in Hub.requests} == {"detector"}
