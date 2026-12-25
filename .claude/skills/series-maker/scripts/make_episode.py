#!/usr/bin/env python3
"""Pipeline completo de un episodio de la serie «Zonas Prohibidas» (48 s, 6 escenas).

Pasos:
  1. Validar episode.json (6 escenas, imágenes, textos) y la estructura de la serie.
  2. Narración edge-tts: es-MX-JorgeNeural, rate="+5%", escenas en ventanas exactas.
  3. Subtítulos: faster-whisper (timestamps por palabra) → ASS (bloques de 2–3).
  4. FFmpeg: Ken Burns por imagen + mezcla de audio + subtítulos quemados → MP4.
  5. Validación del audio final con faster-whisper.
  6. Subida a Gofile → enlace SIEMPRE en link.txt → git add/commit/push.

Uso:
    python3 make_episode.py examples/episode.json
    python3 make_episode.py mi_episodio.json --out-dir out --name cap02 --no-upload
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

from env import ensure_runtime_env

ensure_runtime_env()

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from tts import build_audio, get_scenes, validate_episode  # noqa: E402
from subtitles import build_subtitles  # noqa: E402
from render import compose_episode  # noqa: E402
from validate_audio import validate_audio, print_report, expected_text_from_timeline  # noqa: E402
from upload_gofile import upload_to_gofile, save_link, git_commit_push  # noqa: E402
from image_prompts import build_prompts, missing_images, reference_image_path, REFERENCE_RELPATH  # noqa: E402

CIERRE_FRASE = "un destino menos seguimos en ruta"


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return text[:48] or "episodio"


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ñ\s]", " ", text)).strip()


def check_series_rules(story: dict, log=print) -> list[str]:
    """Comprueba las reglas de la serie. Devuelve avisos (no bloquean)."""
    warns: list[str] = []
    scenes = get_scenes(story)
    last = _norm(scenes[-1].get("text") or scenes[-1].get("narration") or "")
    if CIERRE_FRASE not in last:
        warns.append("La escena 6 no contiene la frase sello «Un destino menos… seguimos en ruta.»")
    first = _norm(scenes[0].get("text") or scenes[0].get("narration") or "")
    if "nivel de amenaza" not in first:
        warns.append("La escena 1 no menciona «Nivel de amenaza».")
    if story.get("voice") and story["voice"] != "es-MX-JorgeNeural":
        warns.append(f"La voz de la serie es es-MX-JorgeNeural (se recibió {story['voice']}).")
    return warns


def main() -> int:
    ap = argparse.ArgumentParser(description="Crea un episodio vertical 1080x1920 a 30 fps (6 escenas, 48 s)")
    ap.add_argument("episode", help="ruta de episode.json")
    ap.add_argument("--out-dir", default="out", help="carpeta del MP4 final")
    ap.add_argument("--workdir", default="", help="carpeta de trabajo (por defecto work/<nombre>)")
    ap.add_argument("--name", default="", help="nombre del MP4 sin extensión")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--crf", type=int, default=19)
    ap.add_argument("--preset", default="veryfast")
    ap.add_argument("--subs-model", default="base", help="modelo faster-whisper para subtítulos (tiny/base/small)")
    ap.add_argument("--whisper-model", default="base", help="modelo faster-whisper para validar el audio")
    ap.add_argument("--threshold", type=float, default=0.65, help="similitud mínima de validación (0-1)")
    ap.add_argument("--allow-failed-validation", action="store_true")
    ap.add_argument("--skip-validation", action="store_true")
    ap.add_argument("--no-upload", action="store_true", help="no sube a Gofile")
    ap.add_argument("--no-push", action="store_true", help="guarda link.txt pero no hace git push")
    ap.add_argument("--no-git", action="store_true", help="no hacer commit ni push de link.txt")
    ap.add_argument("--link-file", default="link.txt")
    args = ap.parse_args()

    ep_path = Path(args.episode).resolve()
    if not ep_path.exists():
        raise SystemExit(f"No existe el episodio: {ep_path}")
    story = json.loads(ep_path.read_text(encoding="utf-8"))
    validate_episode(story)
    story["fps"] = args.fps

    # imagen de referencia visual fija del protagonista (obligatoria en todos los capítulos)
    ref = reference_image_path()
    if not ref.exists():
        print(f"[ERROR] Falta la imagen de referencia del protagonista: {ref}\n"
              f"Guarda ahí la referencia visual fija ({REFERENCE_RELPATH}) y vuelve a ejecutar.", file=sys.stderr)
        return 1

    name = args.name or slugify(story.get("title") or ep_path.stem)
    workdir = Path(args.workdir) if args.workdir else Path("work") / name
    workdir.mkdir(parents=True, exist_ok=True)

    # imágenes: resolver rutas relativas al episode.json y avisar si faltan
    miss = missing_images(story, ep_path.parent)
    if miss:
        print("[ERROR] Faltan ilustraciones:", file=sys.stderr)
        for m in miss:
            print(f"  - {m}", file=sys.stderr)
        print("\nGenera cada imagen (9:16, 1080x1920) con el prompt fijo de la serie:\n", file=sys.stderr)
        for p in build_prompts(story):
            print(f"ESCENA {p['scene']} → {p['image']}\nREFERENCIA: {REFERENCE_RELPATH}\n{p['prompt']}\n", file=sys.stderr)
        return 1
    for sc in get_scenes(story):
        p = Path(sc["image"])
        if not p.is_absolute():
            sc["image"] = str((ep_path.parent / p).resolve())

    for w in check_series_rules(story):
        print(f"[aviso] {w}")

    # 1) narración + timeline (48 s exactos)
    timeline = build_audio(story, workdir)
    (workdir / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=2), encoding="utf-8")
    for seg in timeline["segments"]:
        if seg.get("overflow"):
            print(f"[aviso] Escena {seg['scene']} recortada: acorta su texto para que quepa en {seg['end'] - seg['start']:.0f}s.",
                  file=sys.stderr)

    # 2) subtítulos con faster-whisper → ASS
    subs_info = build_subtitles(workdir / "audio.wav", timeline, workdir / "subs.ass", model_size=args.subs_model)
    (workdir / "subs.json").write_text(json.dumps(subs_info, ensure_ascii=False, indent=2), encoding="utf-8")

    # 3) FFmpeg: Ken Burns + audio + subtítulos
    out_mp4 = Path(args.out_dir) / f"{name}.mp4"
    compose_episode(timeline, workdir, out_mp4, sub_file=workdir / "subs.ass",
                    fps=args.fps, crf=args.crf, preset=args.preset)

    # 4) validación del audio final
    if not args.skip_validation:
        report = validate_audio(out_mp4, expected_text_from_timeline(timeline),
                                model_size=args.whisper_model, threshold=args.threshold)
        print_report(report)
        (workdir / "validation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        if not report["ok"] and not args.allow_failed_validation:
            print("[ERROR] La validación de audio falló. Revisa guion/voces o usa --allow-failed-validation.", file=sys.stderr)
            return 1

    # 5) Gofile + link.txt + git push
    link = ""
    if not args.no_upload:
        info = upload_to_gofile(out_mp4)
        link = info["url"]
        print(f"[gofile] enlace: {link}")
        changed = save_link(link, args.link_file)
        print(f"[link] {args.link_file}: {'actualizado' if changed else 'ya tenía este enlace'}")
        if not args.no_git:
            res = git_commit_push(args.link_file, title=f"{timeline.get('series', '')} · {timeline['title']}" if timeline.get("series") else timeline["title"],
                                  push=not args.no_push)
            if res.get("error"):
                print(f"[git] {res['error']}", file=sys.stderr)
            if res.get("pushed"):
                print("[git] link.txt confirmado y enviado (git push)")
            elif not args.no_push:
                print("[git] el enlace quedó guardado en link.txt, pero el push no se completó.", file=sys.stderr)
                return 2

    print("\n=== EPISODIO LISTO ===")
    print(f"Video    : {out_mp4.resolve()}")
    print(f"Audio    : {(workdir / 'audio.wav').resolve()}")
    print(f"Timeline : {(workdir / 'timeline.json').resolve()}")
    print(f"Subtítulos: {(workdir / 'subs.ass').resolve()}")
    if link:
        print(f"Enlace   : {link}")
        print(f"link.txt : {Path(args.link_file).resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
