"""The speech models that the application offers.

Files, sizes and checksums are pinned to one revision of each repository. Error rates
are the published results on the 921 clips of the FLEURS test set. CPU speeds were
measured with this application on 4 cores; GPU speeds are estimates. Both only serve
until the application has finished a few jobs and knows the speed of this computer.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import config


@dataclass(frozen=True)
class ModelFile:
    name: str
    size: int
    sha256: str | None = None


@dataclass(frozen=True)
class ModelInfo:
    id: str
    name: str
    description: str
    repo: str
    revision: str  # pinned: the files that were tested are the files that are installed
    files: tuple[ModelFile, ...]
    weights_gb: float  # size as 16-bit floats
    ram_gb: float  # working memory on the CPU (8-bit)
    cpu_speed: float  # processing time / audio time on the 4-core reference CPU
    gpu_speed: float
    wer_az: float  # word error rate on Azerbaijani speech, percent
    multilingual: bool
    quality: int  # order of preference for Azerbaijani
    convert: bool = False
    disk_gb: float = 0.0
    license: str = "MIT"

    @property
    def download_bytes(self) -> int:
        return sum(f.size for f in self.files)

    @property
    def path(self) -> Path:
        return config.MODEL_DIR / self.id


CATALOG: tuple[ModelInfo, ...] = (
    ModelInfo(
        id="az-turbo",
        name="Azərbaycan Turbo",
        description="Azərbaycan dili üçün xüsusi öyrədilmiş Whisper large-v3-turbo. Ən dəqiq seçim. "
        "Rus dilindəki hissələri də tanıyır.",
        repo="hasan0v/whisper-turbo-az-ct2",
        revision="e41a2b4e276d27f3416ae975dbf0d90ca352a6d2",
        files=(
            ModelFile("config.json", 2263),
            ModelFile("preprocessor_config.json", 303),
            ModelFile("tokenizer.json", 3930645),
            ModelFile("vocabulary.json", 1068114),
            ModelFile("model.bin", 1617884929, "129f0251402a9f02c937f127d14ed29f95281e434e0477d1e94dd049de14f10b"),
        ),
        weights_gb=1.5,
        ram_gb=2.2,
        cpu_speed=0.36,
        gpu_speed=0.05,
        wer_az=10.9,
        multilingual=True,
        quality=1,
        disk_gb=1.5,
        license="Apache 2.0",
    ),
    ModelInfo(
        id="az-small",
        name="Azərbaycan Yüngül",
        description="Azərbaycan dili üçün xüsusi öyrədilmiş Whisper small. Operativ yaddaşı az olan kompüterlər üçün.",
        repo="LocalDoc/azerbaijani-whisper-small",
        revision="88c9efdafe6e60e71be0c8c66840db676a255fe8",
        files=(
            ModelFile("config.json", 1301),
            ModelFile("generation_config.json", 3862),
            ModelFile("tokenizer.json", 3930494),
            ModelFile("model.safetensors", 966995080, "86eff226a7a67e002de78ba8f0076b755cbae4072309f8bde5a058d68a047bb2"),
        ),
        weights_gb=0.45,
        ram_gb=1.2,
        cpu_speed=0.32,
        gpu_speed=0.04,
        wer_az=20.5,
        multilingual=False,
        quality=2,
        convert=True,
        disk_gb=0.45,
        license="Apache 2.0",
    ),
    ModelInfo(
        id="large-v3",
        name="Whisper large-v3",
        description="OpenAI-nin çoxdilli böyük modeli. Bir neçə dilin qarışdığı yazılar üçün. "
        "Prosessorda çox yavaş işləyir, GPU tövsiyə olunur.",
        repo="Systran/faster-whisper-large-v3",
        revision="edaa852ec7e145841d8ffdb056a99866b5f0a478",
        files=(
            ModelFile("config.json", 2394),
            ModelFile("preprocessor_config.json", 340),
            ModelFile("tokenizer.json", 2480617),
            ModelFile("vocabulary.json", 1068114),
            ModelFile("model.bin", 3087284237, "69f74147e3334731bc3a76048724833325d2ec74642fb52620eda87352e3d4f1"),
        ),
        weights_gb=2.9,
        ram_gb=3.8,
        cpu_speed=1.2,
        gpu_speed=0.12,
        wer_az=21.0,
        multilingual=True,
        quality=3,
        disk_gb=2.9,
    ),
    ModelInfo(
        id="large-v3-turbo",
        name="Whisper large-v3-turbo",
        description="OpenAI-nin çoxdilli sürətli modeli. Əsasən başqa dillərdə olan yazılar üçün.",
        repo="deepdml/faster-whisper-large-v3-turbo-ct2",
        revision="4df90f75321148c3a29a9e2351b7ddf8f5b115a8",
        files=(
            ModelFile("config.json", 2263),
            ModelFile("preprocessor_config.json", 340),
            ModelFile("tokenizer.json", 2710337),
            ModelFile("vocabulary.json", 1068114),
            ModelFile("model.bin", 1617884929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
        ),
        weights_gb=1.5,
        ram_gb=2.2,
        cpu_speed=0.39,
        gpu_speed=0.05,
        wer_az=23.0,
        multilingual=True,
        quality=4,
        disk_gb=1.5,
    ),
)

# Helper that only decides which language is spoken. Installed together with every other model.
DETECTOR = ModelInfo(
    id="language-detector",
    name="Dil təyinedici",
    description="Yazının dilini müəyyən edən kiçik köməkçi model.",
    repo="Systran/faster-whisper-tiny",
    revision="d90ca5fe260221311c53c58e660288d3deb8d356",
    files=(
        ModelFile("config.json", 2249),
        ModelFile("tokenizer.json", 2203239),
        ModelFile("vocabulary.txt", 459861),
        ModelFile("model.bin", 75538270, "dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1"),
    ),
    weights_gb=0.07,
    ram_gb=0.2,
    cpu_speed=0.02,
    gpu_speed=0.02,
    wer_az=100.0,
    multilingual=True,
    quality=99,
    disk_gb=0.07,
)
