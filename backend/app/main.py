"""HTTP API and web server."""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import time
import uuid
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path, PurePath
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, defer
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from . import APP_NAME, __version__, config, estimate, exporters, fulltext, hardware, media, models
from . import settings_store
from .db import Job, Recording, Segment, get_session, init_db, session_scope, utcnow
from .engine import WORD_UNCERTAIN
from .jobs import JobManager, refresh_text, set_unfinished
from .settings_store import AudioMode, Device, Language
from .textutil import escape_like, fold, sort_key

log = logging.getLogger("stt")
manager = JobManager()
downloads = models.DownloadManager()
DB = Annotated[Session, Depends(get_session)]
ACTIVE = ("queued", "processing")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    config.ensure_dirs()
    init_db()
    _retry_deletions()
    for leftover in config.UPLOAD_DIR.glob("*.uploading"):
        leftover.unlink(missing_ok=True)
    manager.start()
    asyncio.get_running_loop().run_in_executor(None, hardware.detect)
    yield
    downloads.cancel_all()
    await run_in_threadpool(manager.stop)


app = FastAPI(title=APP_NAME, version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def only_this_computer(request: Request, call_next):
    """Refuse requests that other websites open in the user's browser could make to this server."""
    host = request.headers.get("host", "")
    allowed = {f"127.0.0.1:{config.PORT}", f"localhost:{config.PORT}"}
    origin = request.headers.get("origin")
    if host not in allowed or (
        request.method not in ("GET", "HEAD") and origin and origin.removeprefix("http://") not in allowed
    ):
        return JSONResponse({"detail": "Sorğuya icazə verilmir."}, status_code=403)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "media-src 'self' blob:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    )
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith("/api/") and "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_input(_request: Request, exc: RequestValidationError):
    fields = ", ".join(str(e["loc"][-1]) for e in exc.errors())
    return JSONResponse({"detail": f"Göndərilən məlumat düzgün deyil: {fields}."}, status_code=422)


@app.exception_handler(Exception)
async def unexpected(_request: Request, exc: Exception):
    log.exception("unexpected error", exc_info=exc)
    return JSONResponse({"detail": "Daxili xəta baş verdi. Təfərrüatlar data/logs/server.log faylındadır."}, 500)


# -- system -------------------------------------------------------------------------------------


@app.get("/api/health")
def health() -> dict:
    return {"app": APP_NAME, "version": __version__}


@app.get("/api/system")
def system() -> dict:
    disk = shutil.disk_usage(config.DATA_DIR)
    return {
        "version": __version__,
        "hardware": hardware.detect().as_dict(),
        "gpu_error": manager.gpu_error,
        "database": "PostgreSQL" if config.DATABASE_URL.startswith("postgresql") else "SQLite",
        "ffmpeg": media.ffmpeg_version(),
        "data_dir": str(config.DATA_DIR),
        "disk_free_gb": round(disk.free / 1024**3, 1),
        "recommended_model": models.recommended(),
        "extensions": sorted(config.AUDIO_EXTENSIONS),
    }


@app.post("/api/system/shutdown")
def shutdown(request: Request) -> dict:
    server = getattr(request.app.state, "server", None)
    if server is None:
        raise HTTPException(409, "Server bu üsulla dayandırıla bilmir.")
    server.should_exit = True
    return {"ok": True}


# -- settings and models ------------------------------------------------------------------------


@app.get("/api/settings")
def read_settings(db: DB) -> dict:
    return settings_store.load(db).model_dump()


@app.put("/api/settings")
def write_settings(changes: dict, db: DB) -> dict:
    model = changes.get("model")
    if model not in (None, "auto") and model not in models.BY_ID and not models.is_installed(str(model)):
        raise HTTPException(422, "Belə model yoxdur.")
    try:
        return settings_store.save(db, changes).model_dump()
    except ValueError as exc:
        raise HTTPException(422, "Parametrin qiyməti düzgün deyil.") from exc


def _model_dict(info: models.ModelInfo) -> dict:
    state = downloads.states.get(info.id)
    return {
        "id": info.id,
        "name": info.name,
        "description": info.description,
        "download_bytes": models.download_size(info),
        "disk_gb": info.disk_gb,
        "ram_gb": info.ram_gb,
        "wer_az": info.wer_az,
        "cpu_speed": info.cpu_speed,
        "multilingual": info.multilingual,
        "source": info.repo,
        "license": info.license,
        "installed": models.is_installed(info.id),
        "custom": False,
        "download": state.as_dict() if state else None,
    }


@app.get("/api/models")
def list_models() -> dict:
    items = [_model_dict(m) for m in models.CATALOG]
    for name in models.custom_models():
        items.append(
            {
                "id": name, "name": name, "description": "Sizin əlavə etdiyiniz model (data/models qovluğundan).",
                "download_bytes": 0, "disk_gb": None, "ram_gb": None, "wer_az": None, "cpu_speed": None,
                "multilingual": None, "source": None, "license": None, "installed": True, "custom": True,
                "download": None,
            }  # fmt: skip
        )
    return {"models": items, "recommended": models.recommended(), "auto": models.resolve("auto")}


@app.post("/api/models/{model_id}/download")
def download_model(model_id: str) -> dict:
    if model_id not in models.BY_ID:
        raise HTTPException(404, "Belə model yoxdur.")
    if models.is_installed(model_id):
        raise HTTPException(409, "Bu model artıq quraşdırılıb.")
    downloads.start(model_id)
    return _model_dict(models.BY_ID[model_id])


@app.post("/api/models/{model_id}/cancel")
def cancel_download(model_id: str) -> dict:
    downloads.cancel(model_id)
    return {"ok": True}


@app.delete("/api/models/{model_id}")
def delete_model(model_id: str) -> dict:
    if model_id not in models.BY_ID:
        raise HTTPException(404, "Yalnız proqramın yüklədiyi modellər buradan silinə bilər.")
    state = downloads.states.get(model_id)
    if state and state.status in ("downloading", "installing"):
        raise HTTPException(409, "Model hazırda yüklənir.")
    if not manager.release_model(model_id):
        raise HTTPException(409, "Bu model hazırda istifadə olunur. Transkripsiyanın bitməsini gözləyin.")
    models.remove(model_id)
    downloads.states.pop(model_id, None)
    return {"ok": True}


# -- uploads ------------------------------------------------------------------------------------


@app.post("/api/uploads", status_code=201)
async def upload(request: Request, filename: Annotated[str, Query(min_length=1, max_length=400)]) -> dict:
    """The body is the file itself, written straight to disk, so the size is not limited by memory."""
    name = PurePath(filename.replace("\\", "/")).name.strip() or "audio"
    extension = Path(name).suffix.lower()
    if extension not in config.AUDIO_EXTENSIONS:
        raise HTTPException(415, "Bu format dəstəklənmir. Dəstəklənənlər: MP3, WAV, M4A, AAC, FLAC, OGG, MP4.")
    with session_scope() as db:
        limit_mb = settings_store.load(db).max_upload_mb
    limit = limit_mb * 1024**2
    declared = int(request.headers.get("content-length") or 0)
    too_large = HTTPException(413, f"Fayl çox böyükdür. Hazırkı limit {limit_mb} MB-dır (Parametrlərdə dəyişmək olar).")
    if declared > limit:
        raise too_large
    if shutil.disk_usage(config.UPLOAD_DIR).free < declared + 300 * 1024**2:
        raise HTTPException(507, "Diskdə boş yer çatmır.")

    recording = Recording(
        filename=name, name_sort=sort_key(name), name_search=fold(name), stored_name="", size_bytes=0
    )
    recording.id = uuid.uuid4().hex
    recording.stored_name = recording.id + extension
    target = config.UPLOAD_DIR / recording.stored_name
    partial = target.with_name(target.name + ".uploading")
    size = 0
    try:
        with open(partial, "wb") as out:
            buffer = bytearray()
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise too_large
                buffer += chunk
                if len(buffer) >= 4 * 1024**2:
                    data, buffer = bytes(buffer), bytearray()
                    await run_in_threadpool(out.write, data)
            await run_in_threadpool(out.write, bytes(buffer))
        if size == 0:
            raise HTTPException(422, "Fayl boşdur.")
        partial.rename(target)
        info = await run_in_threadpool(media.probe, target)
    except (Exception, asyncio.CancelledError) as exc:
        partial.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        if isinstance(exc, media.MediaError):
            raise HTTPException(422, str(exc)) from exc
        if isinstance(exc, ClientDisconnect):
            return Response(status_code=499)
        if isinstance(exc, OSError):
            raise HTTPException(507, "Faylı diskə yazmaq alınmadı. Boş yeri yoxlayın.") from exc
        raise

    recording.size_bytes, recording.duration, recording.codec = size, info.duration, info.codec
    with session_scope() as db:
        db.add(recording)
        db.flush()
        result = _recording_dict(recording)
    manager.prepare(recording.id)
    return result


# -- recordings ---------------------------------------------------------------------------------


def _recording_dict(r: Recording) -> dict:
    return {
        "id": r.id,
        "filename": r.filename,
        "size_bytes": r.size_bytes,
        "duration": r.duration,
        "codec": r.codec,
        "created_at": r.created_at,
        "status": r.status,
        "error": r.error,
        "warning": r.warning,
        "media_ready": r.media_ready,
        "language": r.language,
        "detected_language": r.detected_language,
        "detected_probability": r.detected_probability,
        "model": r.model,
        "model_name": models.display_name(r.model),
        "device": r.device,
        "processing_seconds": r.processing_seconds,
        "transcribed_at": r.transcribed_at,
        "word_count": r.word_count,
        "edited": r.edited,
        "has_text": r.active_job_id is not None,
    }


def _segment_dict(s: Segment) -> dict:
    return {
        "id": s.id, "start": s.start, "end": s.end, "text": s.text, "tail": s.tail,
        "original_text": s.original_text, "guess": s.guess, "confidence": s.confidence, "score": s.score,
        "language": s.language, "words": s.words, "edited": s.edited, "reviewed": s.reviewed,
    }  # fmt: skip


def _get(db: Session, recording_id: str) -> Recording:
    recording = db.get(Recording, recording_id)
    if recording is None:
        raise HTTPException(404, "Səs yazısı tapılmadı.")
    return recording


def _segments(db: Session, recording: Recording) -> list[Segment]:
    if recording.active_job_id is None:
        return []
    return list(
        db.scalars(select(Segment).where(Segment.job_id == recording.active_job_id).order_by(Segment.position))
    )


@app.get("/api/recordings")
def list_recordings(
    db: DB,
    search: str = "",
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    status: Literal["", "done", "active", "ready", "failed"] = "",
    sort: Literal["created", "name", "duration"] = "created",
    order: Literal["asc", "desc"] = "desc",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict:
    where = []
    if search.strip():
        pattern = f"%{escape_like(fold(search.strip()))}%"
        where.append(
            or_(Recording.name_search.like(pattern, escape="\\"), Recording.text_search.like(pattern, escape="\\"))
        )
    if date_from:
        where.append(Recording.created_at >= date_from)
    if date_to:
        where.append(Recording.created_at < date_to)
    if status == "active":
        where.append(Recording.status.in_((*ACTIVE, "preparing")))
    elif status == "ready":
        where.append(Recording.status.in_(("ready", "cancelled")))
    elif status:
        where.append(Recording.status == status)
    column = {"created": Recording.created_at, "name": Recording.name_sort, "duration": Recording.duration}[sort]
    ordering = column.asc() if order == "asc" else column.desc()
    total = db.scalar(select(func.count()).select_from(Recording).where(*where)) or 0
    rows = db.scalars(
        select(Recording)
        .options(defer(Recording.text_search))
        .where(*where)
        .order_by(ordering, Recording.id)
        .offset((page - 1) * size)
        .limit(size)
    )
    return {"items": [_recording_dict(r) for r in rows], "total": total, "page": page, "size": size}


@app.get("/api/recordings/{recording_id}")
def get_recording(recording_id: str, db: DB) -> dict:
    recording = _get(db, recording_id)
    live = manager.live
    job = db.scalar(select(Job).where(Job.recording_id == recording_id).order_by(Job.id.desc()).limit(1))
    return {
        **_recording_dict(recording),
        "segments": [_segment_dict(s) for s in _segments(db, recording)],
        "live": live.as_dict() if live and live.recording_id == recording_id else None,
        "word_threshold": WORD_UNCERTAIN,
        "last_job": job and {
            "status": job.status, "error": job.error, "model_name": models.display_name(job.model),
            "is_active": job.id == recording.active_job_id,
        },  # fmt: skip
    }


@app.delete("/api/recordings/{recording_id}")
def delete_recording(recording_id: str, db: DB) -> dict:
    recording = _get(db, recording_id)
    for job in list(recording.jobs):
        if job.status in ("queued", "running"):
            manager.cancel(job.id)
    deadline = time.monotonic() + 15
    while manager.live and manager.live.recording_id == recording_id and time.monotonic() < deadline:
        time.sleep(0.1)
    db.expire_all()
    recording = _get(db, recording_id)
    paths = [config.UPLOAD_DIR / recording.stored_name, media.media_dir(recording_id)]
    db.delete(recording)
    db.commit()
    _delete_files(paths)
    return {"ok": True}


_PENDING_DELETIONS = config.DATA_DIR / "delete-later.json"


def _delete_files(paths: list[Path]) -> None:
    """Windows refuses to delete a file that is being played. Such files are deleted at the next start."""
    left = []
    for path in paths:
        for attempt in range(5):
            try:
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink(missing_ok=True)
                break
            except OSError:
                time.sleep(0.3)
        else:
            left.append(str(path))
    if left:
        known = json.loads(_PENDING_DELETIONS.read_text("utf-8")) if _PENDING_DELETIONS.exists() else []
        _PENDING_DELETIONS.write_text(json.dumps(known + left), encoding="utf-8")


def _retry_deletions() -> None:
    if not _PENDING_DELETIONS.exists():
        return
    paths = [Path(p) for p in json.loads(_PENDING_DELETIONS.read_text("utf-8"))]
    _PENDING_DELETIONS.unlink()
    inside = (config.UPLOAD_DIR, config.MEDIA_DIR)
    _delete_files([p for p in paths if p.parent in inside])


@app.get("/api/recordings/{recording_id}/audio")
def playback(recording_id: str, db: DB) -> FileResponse:
    recording = _get(db, recording_id)
    if not recording.media_ready:
        raise HTTPException(409, "Səs hələ hazırlanır.")
    path = media.playback_path(recording_id)
    if not path.is_file():
        raise HTTPException(404, "Səs faylı tapılmadı.")
    return FileResponse(path, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=3600"})


@app.get("/api/recordings/{recording_id}/original")
def original(recording_id: str, db: DB) -> FileResponse:
    recording = _get(db, recording_id)
    path = config.UPLOAD_DIR / recording.stored_name
    if not path.is_file():
        raise HTTPException(404, "Orijinal səs faylı tapılmadı.")
    return FileResponse(path, headers={"Content-Disposition": exporters.attachment(recording.filename)})


@app.get("/api/recordings/{recording_id}/peaks")
def peaks(recording_id: str, db: DB) -> list[int]:
    if not _get(db, recording_id).media_ready:
        raise HTTPException(409, "Səs hələ hazırlanır.")
    path = media.peaks_path(recording_id)
    return json.loads(path.read_text("utf-8")) if path.is_file() else []


# -- editing ------------------------------------------------------------------------------------


class SegmentChange(BaseModel):
    id: int
    text: str | None = Field(None, max_length=20000)
    reviewed: bool | None = None


class SegmentChanges(BaseModel):
    changes: list[SegmentChange] = Field(max_length=10000)


class FullText(BaseModel):
    text: str = Field(max_length=10_000_000)


def _editable(db: Session, recording_id: str) -> tuple[Recording, list[Segment]]:
    recording = _get(db, recording_id)
    if recording.active_job_id is None:
        raise HTTPException(409, "Bu yazının mətni hələ yoxdur.")
    if manager.live and manager.live.job_id == recording.active_job_id:
        raise HTTPException(409, "Transkripsiya davam edir. Bitdikdən sonra redaktə edə bilərsiniz.")
    return recording, _segments(db, recording)


def _set_text(segment: Segment, text: str) -> None:
    segment.text = text
    segment.edited = text != segment.original_text


def _saved(db: Session, recording: Recording, segments: list[Segment]) -> dict:
    refresh_text(recording, segments)
    recording.edited = any(s.edited for s in segments)
    db.commit()
    return {"word_count": recording.word_count, "edited": recording.edited}


@app.patch("/api/recordings/{recording_id}/segments")
def edit_segments(recording_id: str, body: SegmentChanges, db: DB) -> dict:
    recording, segments = _editable(db, recording_id)
    by_id = {s.id: s for s in segments}
    for change in body.changes:
        segment = by_id.get(change.id)
        if segment is None:
            raise HTTPException(409, "Mətn başqa pəncərədə yenilənib. Səhifəni yeniləyin.")
        if change.text is not None:
            _set_text(segment, change.text)
        if change.reviewed is not None:
            segment.reviewed = change.reviewed
    return _saved(db, recording, segments)


@app.put("/api/recordings/{recording_id}/text")
def edit_text(recording_id: str, body: FullText, db: DB) -> dict:
    recording, segments = _editable(db, recording_id)
    text = body.text.replace("\r\n", "\n")
    if not segments and text.strip():  # nothing was recognised, the user types the text
        segments = [
            Segment(
                recording_id=recording.id, job_id=recording.active_job_id, position=0, start=0.0,
                end=recording.duration, text="", tail="", original_text="", confidence="ok", score=1.0,
            )  # fmt: skip
        ]
        db.add(segments[0])
    pieces = fulltext.split([(s.text, s.tail) for s in segments], text)
    for segment, (piece, tail) in zip(segments, pieces):
        if piece != segment.text:
            _set_text(segment, piece)
        segment.tail = tail
    result = _saved(db, recording, segments)
    return {**result, "segments": [_segment_dict(s) for s in segments]}


@app.post("/api/recordings/{recording_id}/reset")
def reset_text(recording_id: str, db: DB) -> dict:
    """Undo every correction and return to what was recognised."""
    from .jobs import set_paragraphs

    recording, segments = _editable(db, recording_id)
    for segment in segments:
        segment.text, segment.edited, segment.reviewed = segment.original_text, False, False
    set_paragraphs(segments)
    result = _saved(db, recording, segments)
    return {**result, "segments": [_segment_dict(s) for s in segments]}


@app.get("/api/recordings/{recording_id}/export")
def export(
    recording_id: str,
    db: DB,
    format: Literal["txt", "docx", "pdf", "srt", "vtt", "json"],
    timestamps: bool = False,
    mark_uncertain: bool = False,
) -> Response:
    recording = _get(db, recording_id)
    segments = _segments(db, recording)
    if not segments:
        raise HTTPException(409, "Yükləmək üçün mətn yoxdur.")
    render, mime = exporters.FORMATS[format]
    data = render(recording, segments, exporters.Options(timestamps, mark_uncertain))
    name = f"{Path(recording.filename).stem}.{format}"
    return Response(data, media_type=mime, headers={"Content-Disposition": exporters.attachment(name)})


# -- transcription ------------------------------------------------------------------------------


class Selection(BaseModel):
    recording_ids: list[str] = Field(min_length=1, max_length=500)
    language: Language = "az"
    model: str = Field("auto", max_length=120)
    device: Device = "auto"


class StartRequest(Selection):
    audio_mode: AudioMode = "standard"
    vocabulary: str = Field("", max_length=2000)


def _need_model(model: str, language: str) -> str:
    if language in ("auto", "az+ru") and not models.is_installed(models.DETECTOR.id):
        raise HTTPException(409, "Dil təyini üçün köməkçi model yoxdur. Parametrlər səhifəsində istənilən modeli yükləyin.")
    resolved = models.resolve(model, language)
    if resolved is None:
        raise HTTPException(409, "Nitq tanıma modeli quraşdırılmayıb. Əvvəlcə Parametrlər səhifəsində model yükləyin.")
    return resolved


@app.post("/api/estimate")
def get_estimate(body: Selection, db: DB) -> dict:
    model = _need_model(body.model, body.language)
    recordings = db.scalars(select(Recording).where(Recording.id.in_(body.recording_ids))).all()
    result = estimate.estimate(db, [r.duration for r in recordings], model, body.device)
    result["damaged"] = [r.filename for r in recordings if r.warning]
    info = models.BY_ID.get(model)
    return {**result, "model": model, "model_name": models.display_name(model), "multilingual": info and info.multilingual}


@app.post("/api/transcriptions", status_code=202)
def start(body: StartRequest, db: DB) -> dict:
    model = _need_model(body.model, body.language)
    started = 0
    for recording_id in dict.fromkeys(body.recording_ids):
        recording = _get(db, recording_id)
        if recording.status in ACTIVE:
            continue
        if recording.status == "failed" and not recording.media_ready:
            raise HTTPException(409, f"“{recording.filename}” oxuna bilmədiyi üçün emal edilə bilməz.")
        db.add(
            Job(
                recording_id=recording.id, language=body.language, model=model, device=body.device,
                audio_mode=body.audio_mode, vocabulary=" ".join(body.vocabulary.split()),
                audio_seconds=recording.duration,
            )  # fmt: skip
        )
        recording.status, recording.error = "queued", None
        started += 1
    db.commit()
    manager.notify()
    return {"started": started}


@app.post("/api/recordings/{recording_id}/cancel")
def cancel(recording_id: str, db: DB) -> dict:
    recording = _get(db, recording_id)
    for job in recording.jobs:
        if job.status == "queued":
            job.status, job.finished_at = "cancelled", utcnow()
            set_unfinished(db, recording, job, "cancelled", None)
        elif job.status == "running":
            manager.cancel(job.id)
    db.commit()
    return {"ok": True}


@app.get("/api/queue")
def queue_state(db: DB) -> dict:
    live = manager.live
    rows = db.execute(
        select(Job, Recording).join(Recording).where(Job.status.in_(("queued", "running"))).order_by(Job.id)
    ).all()
    preparing = db.scalars(select(Recording).where(Recording.status == "preparing")).all()
    items = []
    waiting = 0.0
    for job, recording in rows:
        current = live.as_dict() if live and live.job_id == job.id else None
        if current:
            waiting += current["remaining"] or 0.0
        else:
            device = estimate.pick_device(job.device, manager.gpu_error is not None)
            waiting += recording.duration * estimate.speed(db, job.model, device)[0]
        items.append(
            {
                "recording_id": recording.id, "filename": recording.filename, "duration": recording.duration,
                "status": "processing" if current else "queued", "model_name": models.display_name(job.model),
                "language": job.language, "live": current,
            }  # fmt: skip
        )
    return {
        "items": items,
        "preparing": [{"recording_id": r.id, "filename": r.filename} for r in preparing],
        "remaining_seconds": waiting,
    }


@app.get("/api/dashboard")
def dashboard(db: DB, days: Annotated[int, Query(ge=7, le=90)] = 30) -> dict:
    total, duration = db.execute(select(func.count(), func.coalesce(func.sum(Recording.duration), 0.0))).one()
    done, words = db.execute(
        select(func.count(), func.coalesce(func.sum(Recording.word_count), 0)).where(
            Recording.transcribed_at.is_not(None)
        )
    ).one()

    today = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    first = (today - timedelta(days=days - 1)).date()
    since = today - timedelta(days=days)
    per_day: dict[str, dict] = defaultdict(lambda: {"minutes": 0.0, "words": 0, "recordings": 0})
    for when, seconds, count in db.execute(
        select(Job.finished_at, Job.audio_seconds, Job.word_count).where(
            Job.status == "done", Job.finished_at >= since
        )
    ):
        day = per_day[when.astimezone().date().isoformat()]
        day["minutes"] += seconds / 60
        day["words"] += count
        day["recordings"] += 1
    series = []
    for offset in range(days):
        key = (first + timedelta(days=offset)).isoformat()
        series.append({"date": key, **per_day.get(key, {"minutes": 0.0, "words": 0, "recordings": 0})})

    recent = db.scalars(
        select(Recording)
        .options(defer(Recording.text_search))
        .where(Recording.transcribed_at.is_not(None))
        .order_by(Recording.transcribed_at.desc())
        .limit(6)
    )
    failed_jobs = db.execute(
        select(Job, Recording).join(Recording).where(Job.status == "failed").order_by(Job.finished_at.desc()).limit(20)
    ).all()
    failures = [
        {
            "key": f"job-{job.id}", "recording_id": r.id, "filename": r.filename, "error": job.error,
            "when": job.finished_at, "model_name": models.display_name(job.model), "status": r.status,
            "can_retry": r.media_ready and r.status not in ACTIVE,
        }  # fmt: skip
        for job, r in failed_jobs
    ]
    seen = {f["recording_id"] for f in failures}
    for r in db.scalars(
        select(Recording).where(Recording.status == "failed").order_by(Recording.created_at.desc()).limit(20)
    ):
        if r.id not in seen:
            failures.append(
                {
                    "key": f"rec-{r.id}", "recording_id": r.id, "filename": r.filename, "error": r.error,
                    "when": r.created_at, "model_name": "", "status": r.status, "can_retry": r.media_ready,
                }  # fmt: skip
            )
    failures.sort(key=lambda f: f["when"], reverse=True)
    return {
        "recordings": total,
        "transcribed": done,
        "audio_seconds": duration,
        "words": words,
        "series": series,
        "recent": [_recording_dict(r) for r in recent],
        "failures": failures[:20],
    }


# -- website ------------------------------------------------------------------------------------


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
def unknown_api(path: str):
    raise HTTPException(404, "Belə ünvan yoxdur.")


@app.get("/{path:path}", include_in_schema=False)
def website(path: str) -> FileResponse:
    root = config.FRONTEND_DIST.resolve()
    file = (root / path).resolve()
    if path and file.is_file() and file.is_relative_to(root):
        cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
        return FileResponse(file, headers={"Cache-Control": cache})
    index = root / "index.html"
    if not index.is_file():
        raise HTTPException(500, "Veb interfeys tapılmadı (frontend/dist). install.bat faylını yenidən işə salın.")
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
