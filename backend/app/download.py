"""Resumable, checksum-verified file download (standard library only)."""

from __future__ import annotations

import hashlib
import http.client
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

_CHUNK = 1024 * 512
_HEADERS = {"User-Agent": "stt-model-downloader"}


class DownloadError(Exception):
    """The message is shown to the user as it is."""


class DownloadCancelled(Exception):
    pass


def download_file(
    url: str,
    target: Path,
    size: int,
    sha256: str | None,
    on_bytes: Callable[[int], None],
    cancelled: Callable[[], bool],
    max_attempts: int = 12,
) -> None:
    """Fetch ``url`` into ``target``. ``on_bytes`` receives the number of bytes of this file present so far."""
    if target.is_file() and target.stat().st_size == size:
        on_bytes(size)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    attempt = 0
    while True:
        have = partial.stat().st_size if partial.exists() else 0
        if have > size:
            partial.unlink()
            have = 0
        if have == size:
            break
        try:
            _fetch(url, partial, have, on_bytes, cancelled)
            if partial.stat().st_size >= size:
                break
            raise ConnectionError("connection closed early")
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403, 404, 410):
                raise DownloadError(f"Model faylı serverdə tapılmadı (HTTP {exc.code}).") from exc
            wait = _retry_after(exc)
        except (OSError, http.client.HTTPException) as exc:
            if getattr(exc, "errno", None) == 28:
                raise DownloadError("Diskdə kifayət qədər boş yer yoxdur.") from exc
            wait = None
        # Progress since the last attempt means the connection works: start counting again.
        attempt = 1 if partial.exists() and partial.stat().st_size > have else attempt + 1
        if attempt >= max_attempts:
            raise DownloadError(
                "Modeli yükləmək alınmadı. İnternet bağlantısını yoxlayın və yenidən cəhd edin – "
                "yükləmə qaldığı yerdən davam edəcək."
            )
        _sleep(wait if wait is not None else min(2 ** attempt, 30), cancelled)

    if sha256 and _sha256(partial, cancelled) != sha256:
        partial.unlink()
        raise DownloadError("Yüklənmiş fayl zədələnib (yoxlama cəmi uyğun gəlmir). Yenidən cəhd edin.")
    os.replace(partial, target)
    on_bytes(size)


def _fetch(url, partial: Path, have: int, on_bytes, cancelled) -> None:
    request = urllib.request.Request(url, headers=dict(_HEADERS))
    if have:
        request.add_header("Range", f"bytes={have}-")
    with urllib.request.urlopen(request, timeout=60) as response:
        resumed = have > 0 and response.status == 206
        if not resumed:
            have = 0
        with open(partial, "ab" if resumed else "wb") as out:
            while chunk := response.read(_CHUNK):
                if cancelled():
                    raise DownloadCancelled
                out.write(chunk)
                have += len(chunk)
                on_bytes(have)


def _retry_after(exc: urllib.error.HTTPError) -> float | None:
    try:
        return min(max(float(exc.headers.get("Retry-After", "")), 1.0), 45.0)
    except ValueError:
        return None


def _sleep(seconds: float, cancelled: Callable[[], bool]) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cancelled():
            raise DownloadCancelled
        time.sleep(0.25)


def _sha256(path: Path, cancelled: Callable[[], bool]) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        while chunk := source.read(1024 * 1024 * 4):
            if cancelled():
                raise DownloadCancelled
            digest.update(chunk)
    return digest.hexdigest()
