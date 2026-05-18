from __future__ import annotations

import logging
import shutil
from pathlib import Path

from config import rife_executable
from ffmpeg_utils import run_command


class Interpolator:
    def __init__(self, logger: logging.Logger):
        self.logger = logger

    def interpolate_frames(
        self,
        input_dir: Path,
        output_dir: Path,
        source_fps: float,
        target_fps: float,
        use_rife: bool,
        cancel_check=None,
    ) -> Path:
        if not use_rife or target_fps <= source_fps + 0.01:
            return input_dir

        exe = rife_executable()
        if not exe:
            self.logger.warning("RIFE não encontrado. Mantendo FPS original.")
            return input_dir

        input_count = len(list(input_dir.glob("*.png")))
        target_count = max(input_count + 1, round(input_count * target_fps / max(source_fps, 1.0)))
        output_dir.mkdir(parents=True, exist_ok=True)
        try:
            command = [
                exe,
                "-i",
                input_dir,
                "-o",
                output_dir,
                "-m",
                "rife-v4.6",
                "-n",
                str(target_count),
                "-f",
                "%08d.png",
            ]
            run_command(command, self.logger, cancel_check=cancel_check, cwd=exe.parent)
            return output_dir
        except Exception as exc:
            self.logger.warning("RIFE falhou; mantendo frames sem interpolação: %s", exc)
            shutil.rmtree(output_dir, ignore_errors=True)
            return input_dir
