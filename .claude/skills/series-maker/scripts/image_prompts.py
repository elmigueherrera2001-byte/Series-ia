"""Prompts de imagen fijos de la serie (estilo + protagonista + escena).

Este script NO genera imágenes: imprime el prompt exacto que se debe usar en
el generador de imágenes para cada una de las 6 escenas del episodio, con el
estilo y el protagonista fijos de la serie. También revisa si faltan archivos.

Uso:
    python3 image_prompts.py episode.json                # muestra los 6 prompts
    python3 image_prompts.py episode.json --index 3      # solo la escena 3
    python3 image_prompts.py episode.json --missing      # lista imágenes faltantes
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

STYLE_PROMPT = (
    "2D adventure graphic novel cartoon style, bold clean outlines, gritty dramatic lighting, "
    "high contrast, vertical 9:16 composition, no text on image"
)
HERO_PROMPT = (
    "A rugged male survivalist in his 30s with a short trimmed dark beard, wearing a classic navy blue "
    "New York Yankees baseball cap with white NY logo, an olive green tactical military jacket with patches, "
    "dark cargo pants, combat boots, and a heavy-duty black military survival backpack"
)


def build_prompt(scene_prompt: str) -> str:
    """Une estilo fijo + protagonista fijo + acción de la escena."""
    return f"{STYLE_PROMPT}. {HERO_PROMPT}. {scene_prompt.strip()}"


def build_prompts(episode: dict) -> list[dict]:
    scenes = episode.get("scenes") or episode.get("segments") or []
    out = []
    for i, sc in enumerate(scenes):
        scene_prompt = (sc.get("image_prompt") or sc.get("text") or "").strip()
        out.append({
            "scene": i + 1,
            "image": sc.get("image", ""),
            "prompt": build_prompt(scene_prompt),
        })
    return out


def missing_images(episode: dict, base_dir: str | Path) -> list[str]:
    scenes = episode.get("scenes") or episode.get("segments") or []
    missing = []
    for sc in scenes:
        img = sc.get("image") or ""
        p = Path(img)
        if not p.is_absolute():
            p = Path(base_dir) / p
        if not img or not p.exists():
            missing.append(str(p))
    return missing


def main() -> int:
    ap = argparse.ArgumentParser(description="Prompts fijos de las 6 ilustraciones de la serie")
    ap.add_argument("episode", help="ruta de episode.json")
    ap.add_argument("--index", type=int, default=0, help="mostrar solo la escena N (1-6)")
    ap.add_argument("--missing", action="store_true", help="solo listar imágenes faltantes")
    ap.add_argument("--write", default="", help="guardar los prompts en un archivo de texto")
    args = ap.parse_args()

    path = Path(args.episode)
    episode = json.loads(path.read_text(encoding="utf-8"))
    if args.missing:
        miss = missing_images(episode, path.parent)
        if miss:
            print("\n".join(miss))
            return 1
        print("Todas las imágenes existen.")
        return 0

    prompts = build_prompts(episode)
    if args.index:
        prompts = [p for p in prompts if p["scene"] == args.index]
    lines = []
    for p in prompts:
        block = f"ESCENA {p['scene']} → {p['image']}\n{p['prompt']}\n"
        lines.append(block)
        print(block)
    if args.write:
        Path(args.write).write_text("\n".join(lines), encoding="utf-8")
        print(f"Guardado en {args.write}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
