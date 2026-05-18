from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

from config import real_esrgan_executable
from ffmpeg_utils import run_command


def _apply_cv_filters(image: np.ndarray, denoise: bool, sharpen: bool) -> np.ndarray:
    result = image
    if denoise:
        result = cv2.fastNlMeansDenoisingColored(result, None, 3, 3, 7, 21)
    if sharpen:
        blur = cv2.GaussianBlur(result, (0, 0), 1.0)
        result = cv2.addWeighted(result, 1.35, blur, -0.35, 0)
    return result


def process_image_cv(
    input_image: Path,
    output_image: Path,
    scale: int,
    denoise: bool,
    sharpen: bool,
) -> None:
    image = cv2.imread(str(input_image), cv2.IMREAD_COLOR)
    if image is None:
        raise RuntimeError(f"Não foi possível abrir imagem: {input_image}")
    image = _apply_cv_filters(image, denoise, sharpen)
    if scale > 1:
        interpolation = cv2.INTER_CUBIC if scale <= 2 else cv2.INTER_LANCZOS4
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=interpolation)
    output_image.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(output_image), image)


def process_frame_folder_cv(
    input_dir: Path,
    output_dir: Path,
    scale: int,
    denoise: bool,
    sharpen: bool,
    logger: logging.Logger,
    progress_cb=None,
    cancel_check=None,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    frames = sorted(input_dir.glob("*.png"))
    total = max(1, len(frames))
    for index, frame in enumerate(frames, start=1):
        if cancel_check and cancel_check():
            raise RuntimeError("Processamento cancelado pelo usuário.")
        process_image_cv(frame, output_dir / frame.name, scale, denoise, sharpen)
        if progress_cb:
            progress_cb(index / total, f"Processando frame {index}/{total}")
    logger.info("Frames processados com fallback OpenCV: %s", len(frames))


class Upscaler:
    def __init__(self, logger: logging.Logger):
        self.logger = logger

    def process_image(
        self,
        input_image: Path,
        output_image: Path,
        scale: int,
        use_realesrgan: bool,
        denoise: bool,
        sharpen: bool,
    ) -> None:
        output_image.parent.mkdir(parents=True, exist_ok=True)
        exe = real_esrgan_executable() if use_realesrgan and scale > 1 else None
        if exe:
            try:
                self.logger.info("Usando Real-ESRGAN no preview: scale=%sx | %s", scale, exe)
                command = [
                    exe,
                    "-i",
                    input_image,
                    "-o",
                    output_image,
                    "-n",
                    "realesrgan-x4plus",
                    "-s",
                    str(scale),
                    "-f",
                    "png",
                ]
                run_command(command, self.logger, cwd=exe.parent)
                if denoise or sharpen:
                    self.logger.info("Aplicando filtros OpenCV após Real-ESRGAN no preview.")
                    process_image_cv(output_image, output_image, 1, denoise, sharpen)
                return
            except Exception as exc:
                self.logger.warning("Real-ESRGAN falhou no preview; usando OpenCV: %s", exc)
        elif use_realesrgan and scale <= 1:
            self.logger.info("Real-ESRGAN ignorado no preview porque o upscale está em Original.")
        else:
            self.logger.info("Usando fallback OpenCV no preview.")
        process_image_cv(input_image, output_image, scale, denoise, sharpen)

    def process_frames(
        self,
        input_dir: Path,
        output_dir: Path,
        scale: int,
        use_realesrgan: bool,
        denoise: bool,
        sharpen: bool,
        progress_cb=None,
        cancel_check=None,
    ) -> None:
        output_dir.mkdir(parents=True, exist_ok=True)
        exe = real_esrgan_executable() if use_realesrgan and scale > 1 else None
        if exe:
            try:
                self.logger.info("Usando Real-ESRGAN nos frames: scale=%sx | %s", scale, exe)
                command = [
                    exe,
                    "-i",
                    input_dir,
                    "-o",
                    output_dir,
                    "-n",
                    "realesrgan-x4plus",
                    "-s",
                    str(scale),
                    "-f",
                    "png",
                    "-j",
                    "1:2:2",
                ]
                run_command(command, self.logger, cancel_check=cancel_check, cwd=exe.parent)
                if denoise or sharpen:
                    self.logger.info("Aplicando filtros OpenCV após Real-ESRGAN nos frames.")
                    temp = output_dir.with_name(output_dir.name + "_filtered")
                    if temp.exists():
                        shutil.rmtree(temp)
                    process_frame_folder_cv(
                        output_dir,
                        temp,
                        1,
                        denoise,
                        sharpen,
                        self.logger,
                        progress_cb,
                        cancel_check,
                    )
                    shutil.rmtree(output_dir, ignore_errors=True)
                    temp.rename(output_dir)
                return
            except Exception as exc:
                self.logger.warning("Real-ESRGAN falhou; usando fallback OpenCV: %s", exc)
        elif use_realesrgan and scale <= 1:
            self.logger.info("Real-ESRGAN ignorado porque o upscale está em Original.")
        else:
            self.logger.info("Usando fallback OpenCV nos frames.")
        process_frame_folder_cv(input_dir, output_dir, scale, denoise, sharpen, self.logger, progress_cb, cancel_check)
