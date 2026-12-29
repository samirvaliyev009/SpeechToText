"""Installs everything the application needs. Started by install.bat.

    python scripts/install.py [--yes] [--model az-turbo|az-small|large-v3|large-v3-turbo|none] [--gpu|--no-gpu]

Creates .venv, installs the packages, checks them and downloads the speech model.
It is safe to run again: recordings, texts and models in the data folder are kept.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv"
WINDOWS = sys.platform == "win32"
VENV_PYTHON = VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")
VC_REDIST = "https://aka.ms/vs/17/release/vc_redist.x64.exe"


def say(text: str = "") -> None:
    print(text, flush=True)


def step(number: int, text: str) -> None:
    say()
    say(f"[{number}/4] {text}")


def stop(text: str) -> None:
    say()
    say(f"XƏTA: {text}")
    sys.exit(1)


def yes(question: str, default: bool) -> bool:
    try:
        answer = input(f"{question} [{'B/x' if default else 'b/X'}] (B – bəli, X – xeyr): ").strip().lower()
    except EOFError:
        return default
    return default if not answer else answer[0] in "by"


def run(*command: object) -> int:
    return subprocess.run([str(part) for part in command], cwd=ROOT).returncode


def works(python: Path) -> bool:
    try:
        return python.is_file() and subprocess.run([str(python), str(ROOT / "scripts" / "check_python.py")]).returncode == 0
    except OSError:
        return False


def create_environment() -> None:
    if works(VENV_PYTHON):
        subprocess.run([str(VENV_PYTHON), str(ROOT / "scripts" / "launcher.py"), "stop", "--quiet"])
        say("Python mühiti artıq var.")
        return
    if VENV.exists():
        say("Köhnə Python mühiti işləmir, yenisi yaradılır…")
        shutil.rmtree(VENV, ignore_errors=True)
    if run(sys.executable, "-m", "venv", VENV) != 0 or not works(VENV_PYTHON):
        stop("Python mühiti yaradılmadı. Qovluqda yazmaq icazəsi olduğunu yoxlayın.")


def install_packages(files: list[str]) -> bool:
    requirements = [part for name in files for part in ("-r", ROOT / name)]
    return run(
        VENV_PYTHON, "-m", "pip", "install", "--disable-pip-version-check", "--only-binary", ":all:", *requirements
    ) == 0  # fmt: skip


def nvidia_name() -> str | None:
    tool = shutil.which("nvidia-smi")
    if not tool:
        return None
    try:
        result = subprocess.run(
            [tool, "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True, timeout=20
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip().splitlines()[0].strip() if result.returncode == 0 and result.stdout.strip() else None


def packages_load() -> str | None:
    """Import the compiled packages. Returns the error message, or None when all is well."""
    code = "import ctranslate2, onnxruntime, av, tokenizers, psycopg, lxml.etree"
    result = subprocess.run([str(VENV_PYTHON), "-X", "utf8", "-c", code], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return None if result.returncode == 0 else (result.stderr.strip().splitlines() or ["?"])[-1]


def install_vc_runtime(assume_yes: bool) -> None:
    say("Microsoft Visual C++ Redistributable tapılmadı. Nitq tanıma kitabxanaları onsuz işləmir.")
    winget = shutil.which("winget")
    if winget and (assume_yes or yes("İndi quraşdırılsın? Windows icazə soruşacaq.", True)):
        run(
            winget, "install", "-e", "--id", "Microsoft.VCRedist.2015+.x64",
            "--accept-source-agreements", "--accept-package-agreements",
        )  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(description="Azərbaycan Speech-to-Text: quraşdırma")
    parser.add_argument("--yes", action="store_true", help="heç nə soruşma, tövsiyə olunan seçimləri götür")
    parser.add_argument("--model", help="yüklənəcək model və ya none")
    gpu = parser.add_mutually_exclusive_group()
    gpu.add_argument("--gpu", action="store_true", default=None, help="NVIDIA kitabxanalarını quraşdır")
    gpu.add_argument("--no-gpu", dest="gpu", action="store_false")
    options = parser.parse_args()

    if os.name == "nt" and len(str(ROOT)) > 120:
        stop(f"Qovluğun yolu çox uzundur ({len(str(ROOT))} simvol). Proqramı məsələn C:\\SpeechToText qovluğuna köçürün.")
    if not (ROOT / "frontend" / "dist" / "index.html").is_file():
        stop("frontend\\dist qovluğu yoxdur. ZIP faylını tam çıxarın və install.bat faylını yenidən işə salın.")

    say("Azərbaycan Speech-to-Text quraşdırılır")
    step(1, "Python mühiti hazırlanır")
    create_environment()

    step(2, "Proqram paketləri yüklənir (təxminən 150 MB)")
    if not install_packages(["requirements.txt"]):
        stop("Paketləri yükləmək alınmadı. İnternet bağlantısını yoxlayın və install.bat faylını yenidən işə salın.")

    name = nvidia_name()
    if name:
        say(f"NVIDIA GPU tapıldı: {name}")
        wanted = options.gpu if options.gpu is not None else (
            options.yes or yes("GPU ilə sürətli işləmək üçün əlavə 1,2 GB kitabxana yüklənsin?", True)
        )  # fmt: skip
        if wanted and not install_packages(["requirements.txt", "requirements-gpu.txt"]):
            say("GPU kitabxanaları quraşdırılmadı. Proqram prosessorda işləyəcək.")

    step(3, "Quraşdırılmış paketlər yoxlanılır")
    problem = packages_load()
    if problem and WINDOWS and ("DLL" in problem or "dll" in problem):
        install_vc_runtime(options.yes)
        problem = packages_load()
        if problem:
            stop(f"Paketlər açılmır: {problem}\nBu faylı quraşdırın və install.bat faylını yenidən işə salın: {VC_REDIST}")
    if problem:
        stop(f"Paketlər açılmır: {problem}")
    say("Hamısı işləyir.")

    step(4, "Nitq tanıma modeli")
    command: list[object] = [VENV_PYTHON, "-X", "utf8", "-m", "app.setup"]
    if options.model:
        command += ["--model", options.model]
    if options.yes:
        command.append("--yes")
    if subprocess.run([str(part) for part in command], cwd=ROOT / "backend").returncode != 0:
        stop("Model quraşdırılmadı. install.bat faylını yenidən işə salın və ya modeli proqramın Parametrlər səhifəsindən yükləyin.")

    say()
    say("Quraşdırma bitdi. Proqramı açmaq üçün start.bat faylını işə salın.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        stop("Quraşdırma dayandırıldı. install.bat faylını yenidən işə salsanız, davam edəcək.")
