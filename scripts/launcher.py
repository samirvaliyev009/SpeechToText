"""Starts and stops the application. Used by start.bat and stop.bat.

python scripts/launcher.py start|stop [--no-browser] [--quiet]
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app import APP_NAME, config  # noqa: E402

URL = f"http://127.0.0.1:{config.PORT}"
STARTUP_LOG = config.LOG_DIR / "startup.log"
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # a system proxy must not see local requests


def call(path: str, method: str = "GET", port: int = config.PORT) -> dict | None:
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method)
    try:
        with _opener.open(request, timeout=3) as response:
            return json.load(response)
    except (OSError, ValueError, urllib.error.URLError):
        return None


def is_ours(port: int = config.PORT) -> bool:
    answer = call("/api/health", port=port)
    return isinstance(answer, dict) and answer.get("app") == APP_NAME


def port_in_use() -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex((config.HOST, config.PORT)) == 0


def recorded() -> dict | None:
    try:
        return json.loads(config.PID_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def server_process(pid: int) -> psutil.Process | None:
    """The process with this number, if it really is this application (numbers are reused)."""
    try:
        process = psutil.Process(pid)
        command = process.cmdline()
        same = "app" in command and "-m" in command and Path(process.cwd()).resolve() == BACKEND.resolve()
    except (psutil.Error, OSError):
        return None
    return process if same else None


def start(open_browser: bool) -> int:
    if is_ours():
        print(f"Proqram artıq işləyir: {URL}")
        if open_browser:
            webbrowser.open(URL)
        return 0
    if port_in_use():
        print(
            f"{config.PORT} nömrəli port başqa proqram tərəfindən istifadə olunur.\n"
            "Həmin proqramı bağlayın və ya layihə qovluğundakı .env faylına başqa port yazın, məsələn: STT_PORT=8010"
        )
        return 1

    config.ensure_dirs()
    print("Proqram başladılır…", flush=True)
    with open(STARTUP_LOG, "wb") as log:
        server = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-m", "app"], cwd=BACKEND,
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            # Its own hidden console: closing this window does not stop the server.
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            start_new_session=os.name != "nt",
        )  # fmt: skip
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if is_ours():
            print(f"Proqram işləyir: {URL}\nDayandırmaq üçün stop.bat faylını işə salın.")
            if open_browser:
                webbrowser.open(URL)
            return 0
        if server.poll() is not None:
            break
        time.sleep(0.3)
    print("Proqram başlamadı. Son qeydlər:")
    for path in (STARTUP_LOG, config.LOG_DIR / "server.log"):
        if path.is_file():
            print("\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-12:]))
    print(f"Tam qeydlər: {config.LOG_DIR}")
    return 1


def stop(quiet: bool) -> int:
    info = recorded() or {}
    port = info.get("port", config.PORT)
    process = server_process(info["pid"]) if "pid" in info else None
    answered = is_ours(port) and call("/api/system/shutdown", "POST", port) is not None
    if process is None and not answered:
        config.PID_FILE.unlink(missing_ok=True)
        if not quiet:
            print("Proqram işləmir.")
        return 0

    print("Proqram dayandırılır…", flush=True)
    deadline = time.monotonic() + (25 if answered else 0)
    while time.monotonic() < deadline and (process.is_running() if process else is_ours(port)):
        time.sleep(0.2)
    if process and process.is_running():
        # It did not react: end it together with the recognition process.
        family = [*process.children(recursive=True), process]
        for member in family:
            try:
                member.terminate()
            except psutil.Error:
                pass
        _, alive = psutil.wait_procs(family, timeout=5)
        for member in alive:
            try:
                member.kill()
            except psutil.Error:
                pass
    config.PID_FILE.unlink(missing_ok=True)
    print("Proqram dayandırıldı.")
    return 0


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "start"
    if action not in ("start", "stop"):
        sys.exit(__doc__)
    sys.exit(stop("--quiet" in sys.argv) if action == "stop" else start("--no-browser" not in sys.argv))
