from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path
from typing import Callable

from config import detect_environment


ProgressCallback = Callable[[float, str], None]


class FFmpegError(RuntimeError):
    pass


def require_ffmpeg() -> tuple[str, str]:
    env = detect_environment()
    if not env.ffmpeg or not env.ffprobe:
        raise FFmpegError(
            "FFmpeg/FFprobe não encontrados. Instale o FFmpeg e adicione a pasta bin ao PATH."
        )
    return env.ffmpeg, env.ffprobe


def run_command(
    command: list[str | Path],
    logger: logging.Logger,
    progress: ProgressCallback | None = None,
    cancel_check: Callable[[], bool] | None = None,
    cwd: Path | None = None,
) -> None:
    printable = " ".join(str(part) for part in command)
    logger.debug("Executando: %s", printable)

    process = subprocess.Popen(
        [str(part) for part in command],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(cwd) if cwd else None,
        creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
    )

    lines: list[str] = []
    assert process.stdout is not None
    for line in process.stdout:
        line = line.rstrip()
        lines.append(line)
        if line:
            logger.debug(line)
        if cancel_check and cancel_check():
            process.terminate()
            raise FFmpegError("Processamento cancelado pelo usuário.")
        if progress:
            progress(-1.0, line)

    return_code = process.wait()
    if return_code != 0:
        tail = "\n".join(lines[-25:])
        raise FFmpegError(f"Comando falhou com código {return_code}:\n{tail}")


def probe_video(video: Path) -> dict:
    _, ffprobe = require_ffmpeg()
    command = [
        ffprobe,
        "-v",
        "error",
        "-show_streams",
        "-show_format",
        "-of",
        "json",
        str(video),
    ]
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode != 0:
        raise FFmpegError(completed.stderr.strip() or "Não foi possível ler o vídeo.")
    return json.loads(completed.stdout)


def get_duration(video: Path) -> float:
    data = probe_video(video)
    duration = data.get("format", {}).get("duration")
    return float(duration or 0.0)


def get_video_fps(video: Path) -> float:
    data = probe_video(video)
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video":
            rate = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "0/1"
            numerator, denominator = rate.split("/")
            denominator_f = float(denominator)
            return float(numerator) / denominator_f if denominator_f else 0.0
    return 0.0


def format_time(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}"


def parse_time(value: str) -> float:
    value = value.strip().replace(",", ".")
    if not value:
        return 0.0
    parts = value.split(":")
    try:
        if len(parts) == 1:
            return float(parts[0])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except ValueError as exc:
        raise ValueError("Use segundos ou HH:MM:SS.mmm.") from exc
    raise ValueError("Use segundos ou HH:MM:SS.mmm.")


def cut_video(input_video: Path, output_video: Path, start: float, end: float, logger: logging.Logger) -> None:
    ffmpeg, _ = require_ffmpeg()
    duration = end - start
    output_video.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-y",
        "-ss",
        format_time(start),
        "-i",
        input_video,
        "-t",
        format_time(duration),
        "-map",
        "0:v:0",
        "-map",
        "0:a?",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-c:a",
        "copy",
        output_video,
    ]
    run_command(command, logger)


def extract_audio(input_video: Path, output_audio: Path, logger: logging.Logger) -> bool:
    ffmpeg, _ = require_ffmpeg()
    output_audio.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-y",
        "-i",
        input_video,
        "-vn",
        "-c:a",
        "copy",
        output_audio,
    ]
    try:
        run_command(command, logger)
        return output_audio.exists() and output_audio.stat().st_size > 0
    except Exception as exc:
        logger.warning("Áudio não extraído: %s", exc)
        return False


def extract_frames(video: Path, frames_dir: Path, logger: logging.Logger) -> None:
    ffmpeg, _ = require_ffmpeg()
    frames_dir.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-y",
        "-i",
        video,
        "-vsync",
        "0",
        frames_dir / "%08d.png",
    ]
    run_command(command, logger)


def extract_frame_at(video: Path, seconds: float, output_image: Path, logger: logging.Logger) -> None:
    ffmpeg, _ = require_ffmpeg()
    output_image.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-y",
        "-ss",
        format_time(seconds),
        "-i",
        video,
        "-frames:v",
        "1",
        "-q:v",
        "2",
        output_image,
    ]
    run_command(command, logger)


def frames_to_video(
    frames_dir: Path,
    fps: float,
    output_video: Path,
    logger: logging.Logger,
    crf: int = 18,
) -> None:
    ffmpeg, _ = require_ffmpeg()
    output_video.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-y",
        "-framerate",
        f"{fps:.6f}",
        "-i",
        frames_dir / "%08d.png",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        "slow",
        "-crf",
        str(crf),
        output_video,
    ]
    run_command(command, logger)


def mux_audio(video: Path, audio: Path | None, output_video: Path, logger: logging.Logger) -> None:
    ffmpeg, _ = require_ffmpeg()
    output_video.parent.mkdir(parents=True, exist_ok=True)
    if audio and audio.exists():
        command = [
            ffmpeg,
            "-y",
            "-i",
            video,
            "-i",
            audio,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            output_video,
        ]
    else:
        command = [ffmpeg, "-y", "-i", video, "-c:v", "copy", output_video]
    run_command(command, logger)

