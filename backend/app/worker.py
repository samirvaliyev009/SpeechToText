"""Recognition process.

Runs separately from the web server: a crash in the native libraries (for
example a broken CUDA installation) cannot take the website down, and
cancelling a job is simply ending this process.

The server writes one JSON job per line to stdin and reads one JSON event per
line from stdout. End of input means that the server is gone, so the worker exits.
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import traceback
from pathlib import Path

# The worker never needs the network. Make sure that no library tries to use it.
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"


def main() -> None:
    events = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
    os.dup2(2, 1)  # whatever libraries print goes to the log, not into the protocol

    def emit(kind: str, **data) -> None:
        events.write(json.dumps({"type": kind, **data}, ensure_ascii=False) + "\n")

    jobs: queue.Queue[dict] = queue.Queue()

    def read_jobs() -> None:
        for line in open(0, encoding="utf-8", closefd=False):
            jobs.put(json.loads(line))
        os._exit(0)

    threading.Thread(target=read_jobs, daemon=True).start()

    from .hardware import enable_cuda_libraries
    from .media import MediaError, extract_for_whisper

    engine = None
    while True:
        job = jobs.get()
        work = Path(job["work"])
        try:
            if engine is None:
                emit("stage", stage="loading")
                enable_cuda_libraries()
                from .engine import Engine

                # CTranslate2 cannot open paths with letters such as "ə" on Windows.
                # A relative path from inside the models folder always works.
                os.chdir(job["model_dir"])
                engine = Engine(job["model"], job["detector"], job["device"], job["compute_type"], job["threads"])
            emit("stage", stage="extracting")
            if not work.exists():
                part = work.with_suffix(".part")
                extract_for_whisper(Path(job["source"]), part, job["audio_mode"])
                os.replace(part, work)
            emit("stage", stage="transcribing")
            engine.run(
                work,
                language=job["language"],
                vocabulary=job["vocabulary"],
                boost=job["audio_mode"] != "off",
                start_at=job["start_at"],
                emit=emit,
            )
            work.unlink(missing_ok=True)
            emit("done")
        except MediaError as exc:
            emit("error", code="media", message=str(exc))
        except MemoryError:
            emit("error", code="memory", message="MemoryError")
        except Exception as exc:
            traceback.print_exc()
            text = str(exc)
            code = "memory" if "out of memory" in text.lower() or "bad allocation" in text.lower() else "engine"
            emit("error", code=code, message=text[:500])


if __name__ == "__main__":
    main()
