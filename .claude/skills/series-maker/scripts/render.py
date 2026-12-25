"""Ensambla el episodio con FFmpeg: Ken Burns por imagen + audio + subtítulos ASS.

- Cada una de las 6 escenas usa su ilustración 2D (1080x1920 recomendado; se
  escala y recorta a 9:16). Movimiento dinámico suave tipo Ken Burns: zoom
  in/out alternado + paneo leve.
- Cortes exactos en las ventanas de escena (0-5-12-22-32-42-48 s).
- Mezcla la narración (audio.wav) y quema los subtítulos (subs.ass) con libass.
- Salida: MP4 H.264 + AAC, 1080x1920, 30 fps, 48 s.

Uso CLI:
    python3 render.py --workdir work/ep01 --out out/ep01.mp4
    python3 render.py --workdir work/ep01 --preview 6.5 --preview-out out/preview.png
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from env import ensure_runtime_env, ffmpeg_bin

ensure_runtime_env()

ZOOM = 0.12          # amplitud del zoom Ken Burns (12 %)
SOURCE_W, SOURCE_H = 2160, 3840   # se amplía antes de zoompan para evitar saltos


def _build_filters(segments: list[dict], fps: int, total: float, has_subs: bool) -> tuple[list[str], str]:
    total_frames = int(round(total * fps))
    bounds = [int(round(float(s["start"]) * fps)) for s in segments] + [total_frames]
    filters: list[str] = []
    for i, _seg in enumerate(segments):
        n = max(1, bounds[i + 1] - bounds[i])
        if i % 2 == 0:
            z = f"1+{ZOOM}*on/{n}"          # zoom in suave
        else:
            z = f"1+{ZOOM}-{ZOOM}*on/{n}"   # zoom out suave
        if i % 3 == 0:
            x = "iw/2-(iw/zoom/2)"
            y = f"ih/2-(ih/zoom/2)-((on/{n})-0.5)*ih*0.02"
        elif i % 3 == 1:
            x = f"iw/2-(iw/zoom/2)+((on/{n})-0.5)*iw*0.03"
            y = "ih/2-(ih/zoom/2)"
        else:
            x = f"iw/2-(iw/zoom/2)-((on/{n})-0.5)*iw*0.03"
            y = "ih/2-(ih/zoom/2)"
        filters.append(
            f"[{i}:v]scale={SOURCE_W}:{SOURCE_H}:force_original_aspect_ratio=increase,"
            f"crop={SOURCE_W}:{SOURCE_H},setsar=1,"
            f"zoompan=z='{z}':x='{x}':y='{y}':d={n}:s=1080x1920:fps={fps},format=yuv420p[v{i}]"
        )
    n_sc = len(segments)
    concat_in = "".join(f"[v{i}]" for i in range(n_sc))
    filters.append(f"{concat_in}concat=n={n_sc}:v=1:a=0[cv]")
    tail = f"fade=t=in:st=0:d=0.3,fade=t=out:st={max(0.0, total - 0.6):.3f}:d=0.6"
    if has_subs:
        tail += ",subtitles=filename=subs.ass"
    filters.append(f"[cv]{tail}[vout]")
    return filters, "[vout]"


def compose_episode(timeline: dict, workdir: str | Path, out_mp4: str | Path, sub_file: str | Path | None = None,
                    fps: int = 30, crf: int = 19, preset: str = "veryfast", log=print) -> Path:
    work = Path(workdir).resolve()
    out = Path(out_mp4).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    audio = work / "audio.wav"
    if not audio.exists():
        raise SystemExit(f"No existe el audio: {audio}")
    segments = timeline.get("segments") or []
    if len(segments) != 6:
        raise SystemExit(f"Se esperaban 6 escenas; hay {len(segments)}")
    total = float(timeline.get("duration", 48.0))

    inputs: list[str] = []
    for i, seg in enumerate(segments):
        img = Path(seg["image"])
        if not img.is_absolute():
            img = (Path.cwd() / img).resolve()
        if not img.exists():
            raise SystemExit(
                f"No existe la ilustración de la escena {i + 1}: {img}\n"
                f"Genera las 6 imágenes con los prompts de `image_prompts.py {timeline.get('title', '')}`."
            )
        inputs += ["-i", str(img)]

    has_subs = False
    if sub_file:
        subs_src = Path(sub_file)
        if not subs_src.is_absolute():
            subs_src = subs_src.resolve()
        if not subs_src.exists():
            raise SystemExit(f"No existe el archivo de subtítulos: {subs_src}")
        dst = work / "subs.ass"
        if subs_src.resolve() != dst.resolve():
            shutil.copyfile(subs_src, dst)
        has_subs = True

    inputs += ["-i", str(audio)]
    filters, vout = _build_filters(segments, fps, total, has_subs)
    cmd = [
        ffmpeg_bin(), "-y", "-v", "error", *inputs,
        "-filter_complex", ";".join(filters),
        "-map", vout, "-map", f"{len(segments)}:a:0",
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p", "-r", str(fps),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-t", f"{total:.3f}", "-movflags", "+faststart", str(out),
    ]
    log(f"[ffmpeg] Ken Burns + audio + subtítulos → {out.name} ({total:.0f}s, {fps} fps, 1080x1920)…")
    res = subprocess.run(cmd, cwd=str(work), capture_output=True, text=True)
    if res.returncode != 0 or not out.exists():
        raise RuntimeError(f"FFmpeg falló (código {res.returncode}): {res.stderr.strip()[-1500:]}")
    log(f"[ffmpeg] video listo: {out} ({out.stat().st_size / (1024 * 1024):.2f} MB)")
    return out


def extract_preview(video: str | Path, t: float, out_png: str | Path) -> Path:
    out_png = Path(out_png).resolve()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg_bin(), "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", str(out_png)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg falló al extraer el cuadro: {res.stderr.strip()}")
    return out_png


def main() -> None:
    ap = argparse.ArgumentParser(description="Ensambla el episodio con Ken Burns + audio + subtítulos")
    ap.add_argument("--workdir", required=True, help="carpeta con timeline.json, audio.wav y subs.ass")
    ap.add_argument("--out", default="out/episodio.mp4")
    ap.add_argument("--subs", default="", help="ruta alternativa del .ass (por defecto <workdir>/subs.ass)")
    ap.add_argument("--fps", type=int, default=0)
    ap.add_argument("--crf", type=int, default=19)
    ap.add_argument("--preset", default="veryfast")
    ap.add_argument("--no-subs", action="store_true", help="no quemar subtítulos")
    ap.add_argument("--preview", type=float, metavar="T", help="extrae un PNG del video en el segundo T")
    ap.add_argument("--preview-out", default="out/preview.png")
    args = ap.parse_args()

    work = Path(args.workdir)
    timeline = json.loads((work / "timeline.json").read_text(encoding="utf-8"))
    if args.preview is not None:
        p = extract_preview(args.out, args.preview, args.preview_out)
        print(f"PNG → {p}")
        return
    fps = args.fps or int(timeline.get("fps", 30))
    subs = None if args.no_subs else (args.subs or (work / "subs.ass"))
    compose_episode(timeline, work, args.out, sub_file=subs, fps=fps, crf=args.crf, preset=args.preset)
    print(f"OK → {Path(args.out).resolve()}")


if __name__ == "__main__":
    sys.exit(main())
