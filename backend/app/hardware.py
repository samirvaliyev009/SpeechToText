"""Detect the CPU, memory and NVIDIA GPU, and choose how to run a model on them."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

import psutil

from .media import NO_WINDOW


def enable_cuda_libraries() -> None:
    """Let CTranslate2 find the CUDA libraries that pip installed (Windows)."""
    if sys.platform != "win32":
        return
    for base in map(Path, sys.path):
        nvidia = base / "nvidia"
        if nvidia.is_dir():
            for folder in nvidia.glob("*/bin"):
                os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ.get('PATH', '')}"
                os.add_dll_directory(str(folder))


@dataclass(frozen=True)
class Hardware:
    cpu_name: str
    physical_cores: int
    logical_cores: int
    ram_gb: float
    gpu_name: str | None
    vram_gb: float
    gpu_usable: bool
    gpu_note: str | None
    system: str

    def as_dict(self) -> dict:
        return asdict(self)


def _cpu_name() -> str:
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            ) as key:
                return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def _nvidia() -> tuple[str | None, float]:
    tool = shutil.which("nvidia-smi")
    if not tool:
        return None, 0.0
    try:
        out = subprocess.run(
            [tool, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=15, creationflags=NO_WINDOW,
        ).stdout.strip().splitlines()  # fmt: skip
        name, memory = out[0].rsplit(",", 1)
        return name.strip(), round(float(memory) / 1024, 1)
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None, 0.0


@lru_cache(maxsize=1)
def detect() -> Hardware:
    gpu_name, vram = _nvidia()
    usable, note = False, None
    if gpu_name:
        try:
            enable_cuda_libraries()
            import ctranslate2

            usable = ctranslate2.get_cuda_device_count() > 0
        except Exception:
            usable = False
        if usable and sys.platform == "win32" and not _has_cuda_libraries():
            usable = False
            note = "GPU var, amma CUDA kitabxanaları quraşdırılmayıb. install.bat faylını yenidən işə salın."
        elif not usable:
            note = "GPU var, amma CUDA işləmir. NVIDIA drayverini yeniləyin."
        elif vram and vram < 2.5:
            usable = False
            note = "GPU yaddaşı bu modellər üçün azdır (ən azı 3 GB lazımdır)."
    return Hardware(
        cpu_name=_cpu_name(),
        physical_cores=psutil.cpu_count(logical=False) or 1,
        logical_cores=psutil.cpu_count() or 1,
        ram_gb=round(psutil.virtual_memory().total / 1024**3, 1),
        gpu_name=gpu_name,
        vram_gb=vram,
        gpu_usable=usable,
        gpu_note=note,
        system=f"{platform.system()} {platform.release()}",
    )


def _has_cuda_libraries() -> bool:
    return bool(shutil.which("cublas64_12.dll") and shutil.which("cudnn64_9.dll"))


def cpu_threads() -> int:
    hw = detect()
    return max(1, min(hw.physical_cores, 16))


def compute_type_for(device: str, vram_gb: float, weights_gb: float) -> str:
    """Fastest numeric format that fits: weights_gb is the model size in 16-bit floats."""
    if device == "cpu":
        return "int8"
    return "float16" if vram_gb >= weights_gb * 1.5 + 2.0 else "int8_float16"
