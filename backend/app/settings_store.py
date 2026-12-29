"""User settings, stored in the database and validated on every write."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .db import Setting

Language = Literal["az", "auto", "az+ru", "ru", "tr", "en"]
Device = Literal["auto", "cpu", "cuda"]
AudioMode = Literal["standard", "off", "denoise"]
ExportFormat = Literal["txt", "docx", "pdf", "srt", "vtt", "json"]


class Settings(BaseModel):
    model_config = ConfigDict(extra="ignore", protected_namespaces=())

    default_language: Language = "az"
    model: str = Field("auto", max_length=120)
    device: Device = "auto"
    audio_mode: AudioMode = "standard"
    playback_bitrate: Literal[64, 96, 128, 192] = 128
    export_format: ExportFormat = "docx"
    export_timestamps: bool = False
    autosave: bool = True
    max_upload_mb: int = Field(2048, ge=1, le=51200)
    vocabulary: str = Field("", max_length=2000)


def load(session: Session) -> Settings:
    stored = {row.key: row.value for row in session.query(Setting)}
    defaults = Settings()
    result = {}
    for key in Settings.model_fields:
        if key not in stored:
            continue
        try:  # one unusable stored value must not reset the others
            Settings(**{key: stored[key]})
            result[key] = stored[key]
        except ValueError:
            pass
    return defaults.model_copy(update=result)


def save(session: Session, changes: dict) -> Settings:
    settings = Settings(**{**load(session).model_dump(), **changes})
    for key, value in settings.model_dump().items():
        session.merge(Setting(key=key, value=value))
    session.commit()
    return settings
