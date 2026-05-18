from __future__ import annotations

import json
import logging
import shutil
import urllib.request
import zipfile
from pathlib import Path

from config import TOOLS_DIR, ensure_directories


GITHUB_RELEASES_API = "https://api.github.com/repos/{repo}/releases"


class DownloadError(RuntimeError):
    pass


def _download(url: str, destination: Path, logger: logging.Logger) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Baixando %s", url)
    with urllib.request.urlopen(url, timeout=60) as response:
        total = int(response.headers.get("Content-Length", 0))
        downloaded = 0
        with destination.open("wb") as file:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                file.write(chunk)
                downloaded += len(chunk)
                if total:
                    logger.info("Download %.1f%%", downloaded * 100 / total)
    return destination


def _latest_windows_zip(repo: str, contains: str) -> tuple[str, str]:
    with urllib.request.urlopen(GITHUB_RELEASES_API.format(repo=repo), timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))

    releases = payload if isinstance(payload, list) else [payload]
    for release in releases:
        for asset in release.get("assets", []):
            name = asset.get("name", "")
            lowered = name.lower()
            if lowered.endswith(".zip") and contains.lower() in lowered and "windows" in lowered:
                return name, asset["browser_download_url"]

    for release in releases:
        for asset in release.get("assets", []):
            name = asset.get("name", "")
            lowered = name.lower()
            if lowered.endswith(".zip") and contains.lower() in lowered:
                return name, asset["browser_download_url"]
    raise DownloadError(f"Não encontrei ZIP Windows em {repo}. Baixe manualmente pelo GitHub.")


def _extract_tool(zip_path: Path, target_dir: Path, logger: logging.Logger) -> None:
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Extraindo %s", zip_path.name)
    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(target_dir)

    nested = [p for p in target_dir.iterdir() if p.is_dir()]
    exe_files = list(target_dir.rglob("*.exe"))
    if len(nested) == 1 and exe_files and exe_files[0].parent != target_dir:
        inner = nested[0]
        for child in inner.iterdir():
            shutil.move(str(child), str(target_dir / child.name))
        shutil.rmtree(inner, ignore_errors=True)


def download_real_esrgan(logger: logging.Logger) -> Path:
    ensure_directories()
    target = TOOLS_DIR / "realesrgan-ncnn-vulkan"
    exe = target / "realesrgan-ncnn-vulkan.exe"
    if exe.exists():
        return exe
    name, url = _latest_windows_zip("xinntao/Real-ESRGAN", "realesrgan-ncnn-vulkan")
    zip_path = TOOLS_DIR / name
    _download(url, zip_path, logger)
    _extract_tool(zip_path, target, logger)
    if not exe.exists():
        found = next(target.rglob("realesrgan-ncnn-vulkan.exe"), None)
        if found:
            return found
        raise DownloadError("Real-ESRGAN foi baixado, mas o executável não foi encontrado.")
    return exe


def download_rife(logger: logging.Logger) -> Path:
    ensure_directories()
    target = TOOLS_DIR / "rife-ncnn-vulkan"
    exe = target / "rife-ncnn-vulkan.exe"
    if exe.exists():
        return exe
    name, url = _latest_windows_zip("nihui/rife-ncnn-vulkan", "windows")
    zip_path = TOOLS_DIR / name
    _download(url, zip_path, logger)
    _extract_tool(zip_path, target, logger)
    if not exe.exists():
        found = next(target.rglob("rife-ncnn-vulkan.exe"), None)
        if found:
            return found
        raise DownloadError("RIFE foi baixado, mas o executável não foi encontrado.")
    return exe


def ensure_ai_tools(logger: logging.Logger, need_esrgan: bool, need_rife: bool) -> None:
    if need_esrgan:
        try:
            path = download_real_esrgan(logger)
            logger.info("Real-ESRGAN pronto: %s", path)
        except Exception as exc:
            logger.warning("Download automático do Real-ESRGAN falhou: %s", exc)
    if need_rife:
        try:
            path = download_rife(logger)
            logger.info("RIFE pronto: %s", path)
        except Exception as exc:
            logger.warning("Download automático do RIFE falhou: %s", exc)
