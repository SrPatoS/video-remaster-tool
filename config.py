from __future__ import annotations

import logging
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


APP_NAME = "AI Video Remaster"
PROJECT_DIR = Path(__file__).resolve().parent
MODELS_DIR = PROJECT_DIR / "models"
TEMP_DIR = PROJECT_DIR / "temp"
OUTPUT_DIR = PROJECT_DIR / "output"
PREVIEW_DIR = TEMP_DIR / "previews"
TOOLS_DIR = MODELS_DIR / "tools"

SUPPORTED_VIDEO_EXTENSIONS = {
    ".mp4",
    ".mkv",
    ".mov",
    ".avi",
    ".webm",
    ".m4v",
}


@dataclass(slots=True)
class EnvironmentInfo:
    ffmpeg: str | None
    ffprobe: str | None
    cuda_available: bool
    nvidia_gpu: str | None
    torch_cuda: bool


def ensure_directories() -> None:
    for path in (MODELS_DIR, TEMP_DIR, OUTPUT_DIR, PREVIEW_DIR, TOOLS_DIR):
        path.mkdir(parents=True, exist_ok=True)


def setup_logging(log_file: Path | None = None) -> logging.Logger:
    ensure_directories()
    logger = logging.getLogger(APP_NAME)
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    console.setFormatter(fmt)
    logger.addHandler(console)

    file_handler = logging.FileHandler(log_file or (TEMP_DIR / "app.log"), encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    return logger


def _run_quiet(command: list[str]) -> tuple[int, str]:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
        return completed.returncode, (completed.stdout or completed.stderr or "").strip()
    except Exception as exc:
        return 1, str(exc)


def detect_cuda() -> tuple[bool, bool, str | None]:
    torch_cuda = False
    try:
        import torch  # type: ignore

        torch_cuda = bool(torch.cuda.is_available())
    except Exception:
        torch_cuda = False

    nvidia_gpu = None
    code, output = _run_quiet(
        [
            "nvidia-smi",
            "--query-gpu=name",
            "--format=csv,noheader",
        ]
    )
    if code == 0 and output:
        nvidia_gpu = output.splitlines()[0].strip()

    return bool(torch_cuda or nvidia_gpu), torch_cuda, nvidia_gpu


def detect_environment() -> EnvironmentInfo:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    cuda_available, torch_cuda, nvidia_gpu = detect_cuda()
    return EnvironmentInfo(
        ffmpeg=ffmpeg,
        ffprobe=ffprobe,
        cuda_available=cuda_available,
        nvidia_gpu=nvidia_gpu,
        torch_cuda=torch_cuda,
    )


def real_esrgan_executable() -> Path | None:
    candidates = [
        TOOLS_DIR / "realesrgan-ncnn-vulkan" / "realesrgan-ncnn-vulkan.exe",
        TOOLS_DIR / "realesrgan-ncnn-vulkan.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    found = shutil.which("realesrgan-ncnn-vulkan")
    return Path(found) if found else None


def rife_executable() -> Path | None:
    candidates = [
        TOOLS_DIR / "rife-ncnn-vulkan" / "rife-ncnn-vulkan.exe",
        TOOLS_DIR / "rife-ncnn-vulkan.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    found = shutil.which("rife-ncnn-vulkan")
    return Path(found) if found else None

