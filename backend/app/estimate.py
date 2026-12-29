"""Time and memory estimates shown before a job is started."""

from __future__ import annotations

import shutil
from statistics import median

import psutil
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config, hardware, models
from .db import Job

LARGE_JOB_SECONDS = 15 * 60


def pick_device(requested: str, gpu_broken: bool = False) -> str:
    if requested == "cpu":
        return "cpu"
    return "cuda" if hardware.detect().gpu_usable and not gpu_broken else "cpu"


def speed(session: Session, model_id: str, device: str) -> tuple[float, bool]:
    """Processing seconds per second of audio, and whether it was measured on this computer."""
    rows = session.scalars(
        select(Job)
        .where(
            Job.status == "done", Job.model == model_id, Job.used_device == device,
            Job.audio_seconds >= 20, Job.processing_seconds > 0,
        )
        .order_by(Job.id.desc())
        .limit(8)
    ).all()  # fmt: skip
    if rows:
        return median(j.processing_seconds / j.audio_seconds for j in rows), True
    info = models.BY_ID.get(model_id)
    if info is None:
        return (0.1 if device == "cuda" else 1.0), False
    if device == "cuda":
        return info.gpu_speed, False
    # Reference: 4 threads. More cores help, but not linearly.
    return info.cpu_speed * (4 / hardware.cpu_threads()) ** 0.8, False


def estimate(session: Session, durations: list[float], model_id: str, requested_device: str) -> dict:
    device = pick_device(requested_device)
    info = models.BY_ID.get(model_id)
    factor, measured = speed(session, model_id, device)
    total = sum(durations)
    seconds = total * factor + 8
    longest = max(durations, default=0.0)
    ram_needed = (info.ram_gb if info else 3.0) if device == "cpu" else 1.5
    ram_free = psutil.virtual_memory().available / 1024**3
    disk_needed = longest * 32000 / 1024**3
    disk_free = shutil.disk_usage(config.DATA_DIR).free / 1024**3
    warnings = []
    if ram_free < ram_needed:
        warnings.append(
            f"Boş operativ yaddaş azdır: təxminən {ram_needed:.1f} GB lazımdır, hazırda {ram_free:.1f} GB boşdur. "
            "Başqa proqramları bağlayın və ya daha yüngül model seçin."
        )
    if disk_free < disk_needed + 0.5:
        warnings.append(f"Diskdə boş yer azdır: {disk_needed + 0.5:.1f} GB lazımdır.")
    return {
        "audio_seconds": total,
        "processing_seconds": seconds,
        "measured": measured,
        "device": device,
        "ram_needed_gb": round(ram_needed, 1),
        "ram_free_gb": round(ram_free, 1),
        "disk_needed_gb": round(disk_needed, 2),
        "disk_free_gb": round(disk_free, 1),
        "large": seconds >= LARGE_JOB_SECONDS or bool(warnings),
        "warnings": warnings,
    }
