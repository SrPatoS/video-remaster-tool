from __future__ import annotations

import logging
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from config import OUTPUT_DIR, PREVIEW_DIR, TEMP_DIR, ensure_directories
from downloader import ensure_ai_tools
from ffmpeg_utils import (
    cut_video,
    extract_audio,
    extract_frame_at,
    extract_frames,
    frames_to_video,
    get_duration,
    get_video_fps,
    mux_audio,
    parse_time,
    require_ffmpeg,
)
from interpolate import Interpolator
from upscale import Upscaler


@dataclass(slots=True)
class ProcessOptions:
    input_video: Path
    output_dir: Path
    start_time: float
    end_time: float
    upscale: int
    target_fps: float | None
    use_realesrgan: bool
    use_rife: bool
    denoise: bool
    sharpen: bool
    keep_temp: bool = False


@dataclass(slots=True)
class PreviewOptions:
    input_video: Path
    current_time: float
    upscale: int
    target_fps: float | None
    use_realesrgan: bool
    use_rife: bool
    denoise: bool
    sharpen: bool


ProgressCallback = Callable[[int, str, dict], None]


class CancelToken:
    def __init__(self) -> None:
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    def raise_if_cancelled(self) -> None:
        if self._cancelled:
            raise RuntimeError("Processamento cancelado pelo usuário.")


def validate_options(options: ProcessOptions) -> None:
    require_ffmpeg()
    if not options.input_video.exists():
        raise ValueError("Selecione um vídeo válido.")
    if options.end_time <= options.start_time:
        raise ValueError("O tempo final precisa ser maior que o tempo inicial.")
    duration = get_duration(options.input_video)
    if options.start_time < 0 or options.end_time > duration + 0.25:
        raise ValueError("O trecho selecionado está fora da duração do vídeo.")
    if options.upscale not in (1, 2, 4):
        raise ValueError("Upscale inválido.")
    if options.target_fps is not None and options.target_fps not in (30.0, 60.0):
        raise ValueError("FPS alvo inválido.")


def _estimate(
    start_ts: float,
    progress_percent: int,
    processed_frames: int | None = None,
) -> dict:
    elapsed = max(0.001, time.time() - start_ts)
    fps = (processed_frames / elapsed) if processed_frames else 0.0
    remaining = None
    if progress_percent > 0:
        total_estimated = elapsed / (progress_percent / 100)
        remaining = max(0.0, total_estimated - elapsed)
    return {
        "elapsed": elapsed,
        "remaining": remaining,
        "processing_fps": fps,
    }


def _safe_name(path: Path) -> str:
    return "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in path.stem)[:80]


class VideoProcessor:
    def __init__(
        self,
        logger: logging.Logger,
        progress_cb: ProgressCallback | None = None,
        cancel_token: CancelToken | None = None,
    ) -> None:
        self.logger = logger
        self.progress_cb = progress_cb
        self.cancel_token = cancel_token or CancelToken()
        self.upscaler = Upscaler(logger)
        self.interpolator = Interpolator(logger)

    def _progress(self, percent: int, message: str, meta: dict | None = None) -> None:
        self.logger.info(message)
        if self.progress_cb:
            self.progress_cb(max(0, min(100, percent)), message, meta or {})

    def _cancel_check(self) -> bool:
        return self.cancel_token.cancelled

    def process(self, options: ProcessOptions) -> Path:
        ensure_directories()
        validate_options(options)
        options.output_dir.mkdir(parents=True, exist_ok=True)

        ensure_ai_tools(self.logger, options.use_realesrgan and options.upscale > 1, options.use_rife)

        session_dir = TEMP_DIR / f"job_{uuid.uuid4().hex[:10]}"
        raw_frames = session_dir / "frames_raw"
        processed_frames = session_dir / "frames_processed"
        interpolated_frames = session_dir / "frames_interpolated"
        segment_video = session_dir / "segment.mp4"
        audio_file = session_dir / "audio.m4a"
        silent_video = session_dir / "video_no_audio.mp4"
        session_dir.mkdir(parents=True, exist_ok=True)

        started = time.time()
        processed_count = 0

        try:
            self._progress(2, "Validando ambiente e vídeo...", _estimate(started, 2))
            source_fps = get_video_fps(options.input_video) or 30.0
            final_fps = options.target_fps or source_fps

            self.cancel_token.raise_if_cancelled()
            self._progress(8, "Cortando trecho selecionado...", _estimate(started, 8))
            cut_video(options.input_video, segment_video, options.start_time, options.end_time, self.logger)

            self.cancel_token.raise_if_cancelled()
            self._progress(14, "Preservando áudio original do trecho...", _estimate(started, 14))
            audio_ok = extract_audio(segment_video, audio_file, self.logger)

            self.cancel_token.raise_if_cancelled()
            self._progress(22, "Extraindo frames...", _estimate(started, 22))
            extract_frames(segment_video, raw_frames, self.logger)
            total_frames = len(list(raw_frames.glob("*.png")))
            self.logger.info("Frames extraídos: %s", total_frames)

            def frame_progress(fraction: float, message: str) -> None:
                nonlocal processed_count
                processed_count = int(total_frames * fraction)
                percent = 22 + int(fraction * 46)
                self._progress(percent, message, _estimate(started, percent, processed_count))

            self.cancel_token.raise_if_cancelled()
            if options.use_realesrgan or options.upscale > 1 or options.denoise or options.sharpen:
                self._progress(25, "Melhorando frames...", _estimate(started, 25))
                self.upscaler.process_frames(
                    raw_frames,
                    processed_frames,
                    options.upscale,
                    options.use_realesrgan,
                    options.denoise,
                    options.sharpen,
                    frame_progress,
                    self._cancel_check,
                )
            else:
                shutil.copytree(raw_frames, processed_frames)

            self.cancel_token.raise_if_cancelled()
            render_frames = processed_frames
            fps_for_sequence = source_fps
            if options.use_rife and final_fps > source_fps + 0.01:
                self._progress(72, f"Interpolando FPS com RIFE para {final_fps:.0f} FPS...", _estimate(started, 72))
                render_frames = self.interpolator.interpolate_frames(
                    processed_frames,
                    interpolated_frames,
                    source_fps,
                    final_fps,
                    True,
                    self._cancel_check,
                )
                if render_frames == interpolated_frames:
                    fps_for_sequence = final_fps
                else:
                    fps_for_sequence = source_fps

            self.cancel_token.raise_if_cancelled()
            self._progress(84, "Recompondo vídeo H.264...", _estimate(started, 84, processed_count))
            frames_to_video(render_frames, fps_for_sequence, silent_video, self.logger)

            self.cancel_token.raise_if_cancelled()
            suffix = f"{options.upscale}x"
            fps_label = f"{int(final_fps)}fps" if options.target_fps else "fps_original"
            output = options.output_dir / f"{_safe_name(options.input_video)}_remaster_{suffix}_{fps_label}.mp4"
            self._progress(94, "Unindo vídeo processado com áudio original...", _estimate(started, 94, processed_count))
            mux_audio(silent_video, audio_file if audio_ok else None, output, self.logger)

            self._progress(100, f"Concluído: {output}", _estimate(started, 100, processed_count))
            return output
        except Exception:
            self.logger.exception("Falha no processamento")
            raise
        finally:
            if not options.keep_temp:
                shutil.rmtree(session_dir, ignore_errors=True)

    def generate_preview(self, options: PreviewOptions) -> tuple[Path, Path]:
        ensure_directories()
        require_ffmpeg()
        if not options.input_video.exists():
            raise ValueError("Selecione um vídeo válido.")
        duration = get_duration(options.input_video)
        if options.current_time < 0 or options.current_time > duration:
            raise ValueError("O frame atual está fora da duração do vídeo.")

        ensure_ai_tools(self.logger, options.use_realesrgan and options.upscale > 1, False)

        session = PREVIEW_DIR / uuid.uuid4().hex[:10]
        session.mkdir(parents=True, exist_ok=True)
        original = session / "original.png"
        processed = session / "processed.png"

        self._progress(0, "Extraindo frame atual para preview...")
        extract_frame_at(options.input_video, options.current_time, original, self.logger)
        self._progress(45, "Aplicando configuração selecionada no preview...")
        self.upscaler.process_image(
            original,
            processed,
            options.upscale,
            options.use_realesrgan,
            options.denoise,
            options.sharpen,
        )
        if options.use_rife and options.target_fps:
            self.logger.info("RIFE afeta movimento entre frames; preview de imagem usa o mesmo frame já restaurado.")
        self._progress(100, "Preview gerado.")
        return original, processed

