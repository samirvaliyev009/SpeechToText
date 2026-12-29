"""Last step of the installation: create the database and download a speech model.

python -m app.setup [--model az-turbo] [--yes]
"""

from __future__ import annotations

import argparse
import sys
import time

from . import config, hardware, models
from .download import DownloadCancelled, DownloadError


def _gb(size: float) -> str:
    return f"{size / 1024**3:.2f} GB".replace(".", ",") if size >= 1024**3 else f"{size / 1024**2:.0f} MB"


def choose(recommended: str) -> str | None:
    print("Hansı model yüklənsin?")
    for number, model in enumerate(models.CATALOG, 1):
        marks = [m for m, on in (("tövsiyə olunur", model.id == recommended), ("quraşdırılıb", models.is_installed(model.id))) if on]
        print(f"  {number}. {model.name}, {_gb(models.download_size(model))}{' – ' + ', '.join(marks) if marks else ''}")
        print(f"     {model.description} Səhv sözlər: {str(model.wer_az).replace('.', ',')}%.")
    print("  0. İndi yükləmə (sonra Parametrlər səhifəsindən yükləmək olar)")
    while True:
        try:
            answer = input("Nömrəni yazın və ya tövsiyə olunan model üçün Enter basın: ").strip()
        except EOFError:
            return recommended
        if not answer:
            return recommended
        if answer == "0":
            return None
        if answer.isdigit() and int(answer) <= len(models.CATALOG):
            return models.CATALOG[int(answer) - 1].id
        print("Belə nömrə yoxdur.")


def download(model_id: str) -> None:
    model = models.BY_ID[model_id]
    if models.is_installed(model_id) and models.is_installed(models.DETECTOR.id):
        print(f"{model.name} artıq quraşdırılıb.")
        return
    print(f"{model.name} yüklənir ({_gb(models.download_size(model))}). Yarımçıq qalsa, növbəti dəfə davam edəcək.")
    shown = [0.0, ""]

    def show(status: str, done: int, total: int) -> None:
        text = "  Quraşdırılır…" if status == "installing" else f"  {_gb(done)} / {_gb(total)}  ({done * 100 // total}%)"
        now = time.monotonic()
        if text != shown[1] and (now - shown[0] > (0.3 if sys.stdout.isatty() else 5) or status == "installing"):
            shown[:] = [now, text]
            print(f"\r{text:<50}" if sys.stdout.isatty() else text, end="" if sys.stdout.isatty() else "\n", flush=True)

    models.install(model, show, lambda: False)
    print(f"\n{model.name} hazırdır.")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=[*models.BY_ID, "none"])
    parser.add_argument("--yes", action="store_true")
    options = parser.parse_args()

    config.ensure_dirs()
    from .db import init_db

    try:
        init_db()
    except Exception as exc:
        print(f"Məlumat bazası açılmadı: {exc}\n.env faylındakı DATABASE_URL sətrini yoxlayın.")
        return 1

    hw = hardware.detect()
    recommended = models.recommended()
    print(f"Kompüter: {hw.cpu_name}, {hw.physical_cores} nüvə, {str(hw.ram_gb).replace('.', ',')} GB yaddaş, GPU: {hw.gpu_name or 'yoxdur'}")
    if hw.gpu_note:
        print(hw.gpu_note)
    if options.model:
        model_id = None if options.model == "none" else options.model
    elif options.yes or models.is_installed(recommended):
        model_id = recommended
    else:
        model_id = choose(recommended)
    if model_id is None:
        print("Model yüklənmədi.")
        return 0
    try:
        download(model_id)
    except DownloadError as exc:
        print(f"\n{exc}")
        return 1
    except (DownloadCancelled, KeyboardInterrupt):
        print("\nYükləmə dayandırıldı.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
