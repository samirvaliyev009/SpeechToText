"""Background work: preparing uploads and running the transcription queue."""

from __future__ import annotations

import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import config, estimate, hardware, media, models
from .db import Job, Recording, Segment, session_scope, utcnow
from .settings_store import load as load_settings
from .textutil import count_words, fold

log = logging.getLogger("stt.jobs")

IDLE_UNLOAD_SECONDS = 300  # give the model's memory back after five quiet minutes
MAX_ATTEMPTS = 3  # starts of one job, counting restarts after a crash

ERROR_TEXT = {
    "memory": "Yaddaş çatmadı. Başqa proqramları bağlayın və ya Parametrlər səhifəsində daha yüngül model seçin.",
    "crash": "Nitq tanıma prosesi gözlənilmədən dayandı. Çox güman ki, yaddaş çatmayıb. Daha yüngül model seçin.",
    "model": "Seçilmiş model quraşdırılmayıb. Parametrlər səhifəsində modeli yükləyin.",
    "source": "Orijinal səs faylı tapılmadı.",
}


class JobFailed(Exception):
    pass


class GpuFailed(Exception):
    pass


@dataclass
class Live:
    """State of the running job that is too short-lived for the database."""

    job_id: int
    recording_id: str
    stage: str = "loading"
    position: float = 0.0
    duration: float = 0.0
    started: float = field(default_factory=time.monotonic)
    transcribe_started: float | None = None
    start_position: float = 0.0
    device: str = "cpu"
    speed: float = 1.0  # estimated processing time / audio time

    def as_dict(self) -> dict:
        remaining = None
        left = max(self.duration - self.position, 0.0)
        if self.transcribe_started:
            elapsed = time.monotonic() - self.transcribe_started
            done = self.position - self.start_position
            factor = elapsed / done if done > 20 else self.speed
            remaining = left * factor
        return {
            "job_id": self.job_id,
            "recording_id": self.recording_id,
            "stage": self.stage,
            "position": self.position,
            "duration": self.duration,
            "progress": min(self.position / self.duration, 1.0) if self.duration else 0.0,
            "elapsed": time.monotonic() - self.started,
            "remaining": remaining,
            "device": self.device,
        }


class Worker:
    """Handle of the recognition process, which keeps one model loaded."""

    def __init__(self, model_id: str, device: str, compute_type: str):
        self.key = (model_id, device, compute_type)
        self.events: queue.Queue[dict | None] = queue.Queue()
        self._log = open(config.LOG_DIR / "worker.log", "ab")
        self.process = subprocess.Popen(
            [sys.executable, "-m", "app.worker"],
            cwd=Path(__file__).resolve().parents[1],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._log,
            # Lower priority on Windows: the computer stays usable while a long recording is processed.
            creationflags=media.NO_WINDOW | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0),
            env={**os.environ, "PYTHONUTF8": "1"},
        )  # fmt: skip
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.process.stdout:
            try:
                self.events.put(json.loads(line))
            except ValueError:
                log.warning("unexpected worker output: %r", line[:200])
        self.events.put(None)

    def send(self, job: dict) -> None:
        self.process.stdin.write((json.dumps(job, ensure_ascii=False) + "\n").encode())
        self.process.stdin.flush()

    @property
    def alive(self) -> bool:
        return self.process.poll() is None

    def stop(self) -> None:
        if self.alive:
            self.process.kill()
        self.process.wait(10)
        self.process.stdin.close()
        self._log.close()


class JobManager:
    def __init__(self) -> None:
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._cancel: set[int] = set()
        self._worker: Worker | None = None
        self._thread: threading.Thread | None = None
        self._prepare_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="prepare")
        self.live: Live | None = None
        self.gpu_error: str | None = None

    # -- life cycle -----------------------------------------------------------------------------

    def start(self) -> None:
        with session_scope() as session:
            # Jobs that were running when the application stopped continue where they were.
            session.execute(update(Job).where(Job.status == "running").values(status="queued"))
            session.execute(update(Recording).where(Recording.status == "processing").values(status="queued"))
            pending = session.scalars(
                select(Recording.id).where(Recording.media_ready.is_(False), Recording.status != "failed")
            ).all()
        for recording_id in pending:
            self.prepare(recording_id)
        self._thread = threading.Thread(target=self._loop, daemon=True, name="jobs")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        worker = self._worker
        if worker:
            worker.stop()
        if self._thread:
            self._thread.join(15)
        self._prepare_pool.shutdown(wait=False, cancel_futures=True)

    def notify(self) -> None:
        self._wake.set()

    # -- preparing uploads ----------------------------------------------------------------------

    def prepare(self, recording_id: str) -> None:
        self._prepare_pool.submit(self._prepare, recording_id)

    def _prepare(self, recording_id: str) -> None:
        with session_scope() as session:
            recording = session.get(Recording, recording_id)
            if recording is None:
                return
            source = config.UPLOAD_DIR / recording.stored_name
            bitrate = load_settings(session).playback_bitrate
        error = None
        result = None
        try:
            result = media.prepare(recording_id, source, bitrate)
        except media.MediaError as exc:
            error = str(exc)
        except Exception as exc:
            log.exception("preparing %s failed", recording_id)
            error = f"Faylı hazırlamaq alınmadı: {exc}"
        if self._stop.is_set():
            return
        with session_scope() as session:
            recording = session.get(Recording, recording_id)
            if recording is None:  # deleted in the meantime
                return
            if error:
                recording.status, recording.error = "failed", error
                for job in session.scalars(
                    select(Job).where(Job.recording_id == recording_id, Job.status == "queued")
                ):
                    job.status, job.error, job.finished_at = "failed", error, utcnow()
            else:
                recording.duration = result.duration
                recording.warning = result.warning
                recording.media_ready = True
                if recording.status == "preparing":
                    recording.status = "ready"
                for job in session.scalars(
                    select(Job).where(Job.recording_id == recording_id, Job.status == "queued")
                ):
                    job.audio_seconds = result.duration
        self.notify()

    # -- queue ----------------------------------------------------------------------------------

    def cancel(self, job_id: int) -> None:
        self._cancel.add(job_id)
        self.notify()

    def _loop(self) -> None:
        idle_since = time.monotonic()
        while not self._stop.is_set():
            self._wake.clear()
            try:
                job_id = self._next_job()
                if job_id is not None:
                    self._run(job_id)
                    idle_since = time.monotonic()
                    continue
            except Exception:
                log.exception("queue error")
                self._stop.wait(2)
            if self._worker and time.monotonic() - idle_since > IDLE_UNLOAD_SECONDS:
                self._close_worker()
            self._wake.wait(5)

    def _next_job(self) -> int | None:
        with session_scope() as session:
            return session.scalar(
                select(Job.id)
                .join(Recording)
                .where(Job.status == "queued", Recording.media_ready.is_(True))
                .order_by(Job.id)
                .limit(1)
            )

    def _run(self, job_id: int) -> None:
        try:
            while True:
                try:
                    self._attempt(job_id)
                    break
                except GpuFailed as exc:
                    log.warning("GPU failed, continuing on the CPU: %s", exc)
                    self.gpu_error = str(exc)
        except JobFailed as exc:
            self._finish(job_id, "failed", str(exc))
        except Exception as exc:
            log.exception("job %s failed", job_id)
            if not self._stop.is_set():
                self._finish(job_id, "failed", f"Gözlənilməz xəta: {exc}")
        finally:
            self.live = None
            self._cancel.discard(job_id)

    def _attempt(self, job_id: int) -> None:
        with session_scope() as session:
            job = session.get(Job, job_id)
            if job is None or job.status != "queued":
                return
            recording = job.recording
            model_id = models.resolve(job.model, job.language)
            if model_id is None:
                raise JobFailed(ERROR_TEXT["model"])
            source = config.UPLOAD_DIR / recording.stored_name
            if not source.is_file():
                raise JobFailed(ERROR_TEXT["source"])
            if job.attempts >= MAX_ATTEMPTS:
                raise JobFailed(ERROR_TEXT["crash"])

            device = estimate.pick_device(job.device, gpu_broken=self.gpu_error is not None)
            info = models.BY_ID.get(model_id)
            compute = hardware.compute_type_for(
                device, hardware.detect().vram_gb, info.weights_gb if info else 3.0
            )
            job.status, recording.status, recording.error = "running", "processing", None
            job.started_at = job.started_at or utcnow()
            job.attempts += 1
            job.model, job.used_device, job.used_compute = model_id, device, compute
            job.audio_seconds = recording.duration
            # Without an earlier finished text, show this job's text while it grows.
            if recording.active_job_id is None:
                recording.active_job_id = job.id
            session.execute(delete(Segment).where(Segment.job_id == job.id, Segment.start >= job.processed_until))
            position = session.scalar(
                select(Segment.position).where(Segment.job_id == job.id).order_by(Segment.position.desc()).limit(1)
            )
            next_position = 0 if position is None else position + 1
            live = Live(
                job.id, recording.id, duration=recording.duration, position=job.processed_until,
                start_position=job.processed_until, device=device,
                speed=estimate.speed(session, model_id, device)[0],
            )  # fmt: skip
            spent_before = job.processing_seconds
            request = {
                "job": job.id,
                "source": str(source),
                "work": str(config.WORK_DIR / f"{recording.id}-{job.id}.pcm"),
                "audio_mode": job.audio_mode,
                "language": job.language,
                "vocabulary": job.vocabulary,
                "start_at": job.processed_until,
                "model_dir": str(config.MODEL_DIR),
                "model": model_id,
                "detector": models.DETECTOR.id if models.is_installed(models.DETECTOR.id) else None,
                "device": device,
                "compute_type": compute,
                "threads": hardware.cpu_threads() if device == "cpu" else 0,
            }

        self.live = live
        worker = self._open_worker((model_id, device, compute))
        worker.send(request)

        while True:
            if self._stop.is_set():
                self._pause(job_id, spent_before + time.monotonic() - live.started)
                return
            if job_id in self._cancel:
                self._close_worker()
                self._finish(job_id, "cancelled", None)
                return
            try:
                event = worker.events.get(timeout=0.3)
            except queue.Empty:
                continue
            if event is None:  # the process ended
                self._close_worker()
                if self._stop.is_set():
                    self._pause(job_id, spent_before + time.monotonic() - live.started)
                    return
                self._save_time(job_id, spent_before + time.monotonic() - live.started, requeue=True)
                if device == "cuda":
                    raise GpuFailed("GPU prosesi dayandı")
                if self._attempts(job_id) >= MAX_ATTEMPTS:
                    raise JobFailed(ERROR_TEXT["crash"])
                return
            kind = event["type"]
            if kind == "stage":
                live.stage = event["stage"]
                if live.stage == "transcribing":
                    live.transcribe_started = time.monotonic()
            elif kind == "language":
                self._save_language(live.recording_id, event)
            elif kind == "progress":
                live.position = max(live.position, event["position"])
            elif kind == "segments":
                next_position = self._save_segments(live, event["items"], next_position)
            elif kind == "checkpoint":
                live.position = event["position"]
                self._save_checkpoint(job_id, event["position"], spent_before + time.monotonic() - live.started)
            elif kind == "error":
                if device == "cuda" and event["code"] != "media":
                    self._close_worker()
                    self._save_time(job_id, spent_before, requeue=True)
                    raise GpuFailed(event["message"])
                if event["code"] == "memory":
                    self._close_worker()
                    raise JobFailed(ERROR_TEXT["memory"])
                if event["code"] == "media":
                    raise JobFailed(event["message"])
                raise JobFailed(f"Nitq tanıma xətası: {event['message']}")
            elif kind == "done":
                self._save_time(job_id, spent_before + time.monotonic() - live.started)
                self._finish(job_id, "done", None)
                return

    # -- worker process -------------------------------------------------------------------------

    def _open_worker(self, key: tuple[str, str, str]) -> Worker:
        if self._worker and (self._worker.key != key or not self._worker.alive):
            self._close_worker()
        if self._worker is None:
            self._worker = Worker(*key)
        return self._worker

    def _close_worker(self) -> None:
        if self._worker:
            self._worker.stop()
            self._worker = None

    def release_model(self, model_id: str) -> bool:
        """Free the files of a model that is about to be deleted. False while a job uses it."""
        if self._worker and self._worker.key[0] == model_id:
            if self.live:
                return False
            self._close_worker()
        return True

    # -- saving results -------------------------------------------------------------------------

    def _attempts(self, job_id: int) -> int:
        with session_scope() as session:
            return session.scalar(select(Job.attempts).where(Job.id == job_id)) or MAX_ATTEMPTS

    def _save_time(self, job_id: int, seconds: float, requeue: bool = False) -> None:
        with session_scope() as session:
            job = session.get(Job, job_id)
            if job:
                job.processing_seconds = seconds
                if requeue:
                    job.status = "queued"

    def _pause(self, job_id: int, seconds: float) -> None:
        """The application is closing: the job continues at the next start, which is not a failed attempt."""
        with session_scope() as session:
            job = session.get(Job, job_id)
            if job:
                job.processing_seconds, job.status, job.recording.status = seconds, "queued", "queued"
                job.attempts = max(job.attempts - 1, 0)

    def _save_checkpoint(self, job_id: int, position: float, seconds: float) -> None:
        with session_scope() as session:
            job = session.get(Job, job_id)
            if job:
                job.processed_until, job.processing_seconds, job.attempts = position, seconds, 1

    def _save_language(self, recording_id: str, event: dict) -> None:
        with session_scope() as session:
            recording = session.get(Recording, recording_id)
            if recording:
                recording.detected_language = event["language"]
                recording.detected_probability = event["probability"]

    def _save_segments(self, live: Live, items: list[dict], position: int) -> int:
        with session_scope() as session:
            if session.get(Job, live.job_id) is None:
                return position
            for item in items:
                session.add(
                    Segment(
                        recording_id=live.recording_id, job_id=live.job_id, position=position,
                        start=item["start"], end=item["end"], text=item["text"], original_text=item["text"],
                        guess=item["guess"], confidence=item["confidence"], score=item["score"],
                        language=item["language"], words=item["words"],
                    )  # fmt: skip
                )
                position += 1
                live.position = max(live.position, item["end"])
        return position

    def _finish(self, job_id: int, status: str, error: str | None) -> None:
        with session_scope() as session:
            job = session.get(Job, job_id)
            if job is None:
                return
            recording = job.recording
            job.status, job.error, job.finished_at = status, error, utcnow()
            (config.WORK_DIR / f"{recording.id}-{job.id}.pcm").unlink(missing_ok=True)
            segments = session.scalars(
                select(Segment).where(Segment.job_id == job.id).order_by(Segment.position)
            ).all()
            if status == "done":
                recording.active_job_id = job.id
                session.execute(
                    delete(Segment).where(Segment.recording_id == recording.id, Segment.job_id != job.id)
                )
                set_paragraphs(segments)
                recording.status, recording.error, recording.edited = "done", None, False
                recording.language, recording.model = job.language, job.model
                recording.device, recording.compute_type = job.used_device, job.used_compute
                recording.processing_seconds = job.processing_seconds
                recording.transcribed_at = utcnow()
            else:
                if recording.active_job_id != job.id:  # another text, or none, is on display
                    session.execute(delete(Segment).where(Segment.job_id == job.id))
                    segments = []
                set_unfinished(session, recording, job, status, error)
                set_paragraphs(segments)
            if recording.active_job_id == job.id:
                refresh_text(recording, segments)
                job.word_count = recording.word_count


def set_unfinished(session: Session, recording: Recording, job: Job, status: str, error: str | None) -> None:
    """Status of a recording whose latest job failed or was cancelled.

    If an earlier job's text is still on display, the recording goes back to the state that job left it in.
    """
    shown = session.get(Job, recording.active_job_id) if recording.active_job_id not in (None, job.id) else None
    recording.status, recording.error = (shown.status, shown.error) if shown else (status, error)
    if recording.active_job_id == job.id and not session.scalar(select(Segment.id).where(Segment.job_id == job.id).limit(1)):
        recording.active_job_id = None  # it ended before any text: there is nothing to show


PARAGRAPH_PAUSE = 2.0
PARAGRAPH_LENGTH = 700


def set_paragraphs(segments: list[Segment]) -> None:
    """Start a new paragraph after a long pause, or at a sentence end once a paragraph is long."""
    length = 0
    for current, following in zip(segments, segments[1:]):
        length += len(current.text)
        sentence_end = current.text.rstrip().endswith((".", "?", "!", "…"))
        pause = following.start - current.end
        if pause >= PARAGRAPH_PAUSE or (sentence_end and length > PARAGRAPH_LENGTH):
            current.tail = "\n\n"
            length = 0
        else:
            current.tail = " "


def refresh_text(recording: Recording, segments: list[Segment]) -> None:
    text = " ".join(s.text for s in segments if s.text)
    recording.word_count = count_words(text.replace("[anlaşılmır]", " "))
    recording.text_search = fold(text)
