"""Database schema. Works unchanged on SQLite (default) and PostgreSQL."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    TypeDecorator,
    create_engine,
    event,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from . import config


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UtcDateTime(TypeDecorator):
    """SQLite drops the time zone; put it back so that both databases behave the same."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return value.astimezone(timezone.utc) if value is not None else None

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class Base(DeclarativeBase):
    pass


class Recording(Base):
    __tablename__ = "recordings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: uuid.uuid4().hex)
    filename: Mapped[str] = mapped_column(String(400))
    name_sort: Mapped[str] = mapped_column(String(500), index=True)
    name_search: Mapped[str] = mapped_column(String(400))
    stored_name: Mapped[str] = mapped_column(String(80))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    duration: Mapped[float] = mapped_column(Float, default=0.0)
    codec: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)

    # preparing -> ready -> queued -> processing -> done | failed | cancelled
    status: Mapped[str] = mapped_column(String(20), default="preparing", index=True)
    error: Mapped[str | None] = mapped_column(Text)
    warning: Mapped[str | None] = mapped_column(Text)
    media_ready: Mapped[bool] = mapped_column(Boolean, default=False)

    # Job whose text is shown. Stays on the last finished job while a new one runs.
    active_job_id: Mapped[int | None] = mapped_column(Integer)

    # Options and results of that job
    language: Mapped[str] = mapped_column(String(10), default="az")
    model: Mapped[str | None] = mapped_column(String(120))
    device: Mapped[str | None] = mapped_column(String(20))
    compute_type: Mapped[str | None] = mapped_column(String(30))
    detected_language: Mapped[str | None] = mapped_column(String(40))
    detected_probability: Mapped[float | None] = mapped_column(Float)
    processing_seconds: Mapped[float | None] = mapped_column(Float)
    transcribed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    word_count: Mapped[int] = mapped_column(Integer, default=0)
    text_search: Mapped[str] = mapped_column(Text, default="")
    edited: Mapped[bool] = mapped_column(Boolean, default=False)

    segments: Mapped[list["Segment"]] = relationship(
        back_populates="recording", cascade="all, delete-orphan", passive_deletes=True, order_by="Segment.position"
    )
    jobs: Mapped[list["Job"]] = relationship(
        back_populates="recording", cascade="all, delete-orphan", passive_deletes=True
    )


class Segment(Base):
    __tablename__ = "segments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recording_id: Mapped[str] = mapped_column(ForeignKey("recordings.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int] = mapped_column(Integer, index=True)
    position: Mapped[int] = mapped_column(Integer)
    start: Mapped[float] = mapped_column(Float)
    end: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)
    tail: Mapped[str] = mapped_column(Text, default=" ")  # white space before the next segment
    original_text: Mapped[str] = mapped_column(Text)
    guess: Mapped[str | None] = mapped_column(Text)  # what the model heard in speech marked as unclear
    # ok | uncertain (some doubt) | unclear (speech could not be recognised)
    confidence: Mapped[str] = mapped_column(String(12), default="ok")
    score: Mapped[float] = mapped_column(Float, default=0.0)  # mean word probability, 0..1
    language: Mapped[str | None] = mapped_column(String(10))
    words: Mapped[list | None] = mapped_column(JSON)  # [[word, start, end, probability], ...]
    edited: Mapped[bool] = mapped_column(Boolean, default=False)
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)

    recording: Mapped[Recording] = relationship(back_populates="segments")


class Job(Base):
    """One transcription attempt. Kept after a retry, so failures stay in the history."""

    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recording_id: Mapped[str] = mapped_column(ForeignKey("recordings.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    language: Mapped[str] = mapped_column(String(10))
    model: Mapped[str] = mapped_column(String(120))
    device: Mapped[str] = mapped_column(String(20))  # auto | cpu | cuda
    audio_mode: Mapped[str] = mapped_column(String(20))
    vocabulary: Mapped[str] = mapped_column(Text, default="")
    used_device: Mapped[str | None] = mapped_column(String(20))
    used_compute: Mapped[str | None] = mapped_column(String(30))
    audio_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    processed_until: Mapped[float] = mapped_column(Float, default=0.0)  # resume point after a restart
    processing_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    word_count: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)

    recording: Mapped[Recording] = relationship(back_populates="jobs")


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[object] = mapped_column(JSON)


def make_engine(url: str):
    if url.startswith("sqlite"):
        engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

        @event.listens_for(engine, "connect")
        def _pragmas(connection, _record):
            cursor = connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=FULL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine
    return create_engine(url, pool_pre_ping=True)


engine = make_engine(config.DATABASE_URL)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def init_db() -> None:
    Base.metadata.create_all(engine)


@contextmanager
def session_scope() -> Iterator[Session]:
    with SessionLocal() as session:
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
