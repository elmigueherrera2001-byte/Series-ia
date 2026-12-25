"""Entorno de ejecución para Chromium/Playwright y FFmpeg.

En máquinas sin root (sandboxes) Chromium necesita librerías del sistema y
fuentes. Si existe ~/.local/chromium-deps (creado con el procedimiento del
SKILL.md), este módulo apunta LD_LIBRARY_PATH y fontconfig a esa carpeta antes
de lanzar el navegador. Si el sistema ya tiene las librerías, no hace nada.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

DEPS_DIR = Path(os.path.expanduser("~/.local/chromium-deps"))


def ffmpeg_bin() -> str:
    """Devuelve la ruta de ffmpeg (o 'ffmpeg' si está en PATH)."""
    found = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
    if found:
        return found
    for cand in ("/opt/freebuff/ffmpeg/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/usr/bin/ffmpeg"):
        if Path(cand).exists():
            return cand
    return "ffmpeg"


def ffprobe_bin() -> str:
    found = os.environ.get("FFPROBE") or shutil.which("ffprobe")
    if found:
        return found
    for cand in ("/opt/freebuff/ffmpeg/bin/ffprobe", "/usr/local/bin/ffprobe", "/usr/bin/ffprobe"):
        if Path(cand).exists():
            return cand
    return "ffprobe"


def ensure_runtime_env() -> None:
    """Configura variables para que Chromium arranque en sandboxes sin root."""
    deps = DEPS_DIR
    if not deps.is_dir():
        return
    lib_dirs = [deps / "usr/lib/x86_64-linux-gnu", deps / "usr/lib", deps / "lib/x86_64-linux-gnu"]
    existing = [str(d) for d in lib_dirs if d.is_dir()]
    if existing:
        current = os.environ.get("LD_LIBRARY_PATH", "")
        parts = existing + ([current] if current else [])
        os.environ["LD_LIBRARY_PATH"] = ":".join(parts)
    fonts_conf = deps / "etc/fonts/fonts.conf"
    if fonts_conf.exists():
        os.environ["FONTCONFIG_FILE"] = str(fonts_conf)
        os.environ["FONTCONFIG_PATH"] = str(deps / "etc/fonts")
    (deps / "var/cache/fontconfig").mkdir(parents=True, exist_ok=True)
