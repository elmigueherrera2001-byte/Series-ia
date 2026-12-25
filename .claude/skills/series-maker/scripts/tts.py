"""Narración de la serie con edge-tts + línea de tiempo de 6 escenas (48 s).

Serie: «Zonas Prohibidas» · supervivencia táctica en los lugares más peligrosos.
Voz fija del narrador: es-MX-JorgeNeural con rate="+5%" (firme, serio, directo).

Estructura obligatoria (48 s exactos, dentro de 45–50 s):
    Escena 1  0–5 s    Gancho + nivel de amenaza
    Escena 2  5–12 s   El kit de 3 objetos
    Escena 3 12–22 s   El peligro real
    Escena 4 22–32 s   La prueba crítica
    Escena 5 32–42 s   Regla militar de supervivencia
    Escena 6 42–48 s   Cierre + frase sello

Cada escena se coloca en su ventana exacta. Si la narración es más larga que
la ventana, se acelera un poco con atempo (sin cambiar el tono). Si es más
corta, se rellena con silencio hasta la siguiente escena.

Uso CLI (solo audio + timeline):
    python3 tts.py episode.json --workdir work/ep01
"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import edge_tts

from env import ffmpeg_bin

DEFAULT_VOICE = "es-MX-JorgeNeural"
DEFAULT_RATE = "+5%"
DEFAULT_PITCH = "+0Hz"
SAMPLE_RATE = 48000

SCENE_WINDOWS = [(0.0, 5.0), (5.0, 12.0), (12.0, 22.0), (22.0, 32.0), (32.0, 42.0), (42.0, 48.0)]
SCENE_LABELS = [
    "Gancho + nivel de amenaza",
    "El kit de 3 objetos",
    "El peligro real",
    "La prueba crítica",
    "Regla militar de supervivencia",
    "Cierre y frase sello",
]
TOTAL_DURATION = 48.0
LEAD = 0.10          # silencio al inicio de cada escena
TAIL = 0.15          # margen antes de que empiece la escena siguiente
MAX_TEMPO = 1.45     # aceleración máxima permitida por atempo


def _norm_rate(rate: Any) -> str:
    if rate is None:
        return DEFAULT_RATE
    if isinstance(rate, (int, float)):
        return f"{int(rate):+d}%"
    r = str(rate).strip()
    if not r.endswith("%"):
        r += "%"
    if r[0] not in "+-":
        r = "+" + r
    return r


def _norm_pitch(pitch: Any) -> str:
    if pitch is None:
        return DEFAULT_PITCH
    if isinstance(pitch, (int, float)):
        return f"{int(pitch):+d}Hz"
    p = str(pitch).strip()
    if not p.lower().endswith("hz"):
        p += "Hz"
    if p[0] not in "+-":
        p = "+" + p
    return p


def resolve_characters(story: dict) -> dict:
    """Narrador por defecto (es-MX-JorgeNeural, +5%). Permite personajes extra."""
    raw = dict(story.get("characters") or {})
    narrator = dict(raw.get("narrador") or raw.get("narrator") or {})
    narrator.setdefault("name", "Narrador")
    narrator.setdefault("voice", DEFAULT_VOICE)
    narrator.setdefault("rate", DEFAULT_RATE)
    narrator.setdefault("pitch", DEFAULT_PITCH)
    narrator.setdefault("color", "#ffd400")
    out = {"narrador": narrator}
    for key, cfg in raw.items():
        if key in ("narrador", "narrator"):
            continue
        c = dict(cfg or {})
        c.setdefault("name", key.replace("_", " ").capitalize())
        c.setdefault("voice", DEFAULT_VOICE)
        c.setdefault("rate", DEFAULT_RATE)
        c.setdefault("pitch", DEFAULT_PITCH)
        c.setdefault("color", "#ffd400")
        out[key] = c
    return out


def scene_windows(story: dict) -> tuple[list[tuple[float, float]], float]:
    """Ventanas de escena: por defecto las de la serie (48 s) o las de episode['windows'].

    Debe haber 6 ventanas continuas y la duración total debe quedar entre 45 y 50 s.
    """
    ws = story.get("windows")
    if ws is None:
        out = list(SCENE_WINDOWS)
    else:
        if not isinstance(ws, list) or len(ws) != 6:
            raise SystemExit("'windows' debe ser una lista de 6 pares [inicio, fin] en segundos")
        out = []
        for pair in ws:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise SystemExit("'windows' debe contener pares [inicio, fin]")
            a, b = float(pair[0]), float(pair[1])
            if b <= a:
                raise SystemExit(f"Ventana inválida en 'windows': {pair}")
            out.append((a, b))
        for i in range(1, 6):
            if abs(out[i][0] - out[i - 1][1]) > 0.01:
                raise SystemExit("'windows' debe ser continuo: el fin de una escena es el inicio de la siguiente")
    total = round(out[-1][1], 3)
    if out[0][0] != 0.0:
        raise SystemExit("La primera escena debe iniciar en 0 s")
    if not (45.0 <= total <= 50.0):
        raise SystemExit(f"La duración total debe estar entre 45 y 50 s; el guion suma {total:.1f} s")
    return out, total


def get_scenes(story: dict) -> list[dict]:
    """Acepta 'scenes' (formato de la serie) o 'segments'."""
    scenes = story.get("scenes") if story.get("scenes") is not None else story.get("segments")
    if not isinstance(scenes, list):
        raise SystemExit("episode.json necesita una lista 'scenes' con 6 escenas")
    return scenes


def validate_episode(story: dict) -> None:
    if not isinstance(story, dict):
        raise SystemExit("episode.json debe ser un objeto JSON")
    scenes = get_scenes(story)
    if len(scenes) != 6:
        raise SystemExit(f"La serie exige exactamente 6 escenas; hay {len(scenes)}")
    chars = resolve_characters(story)
    for i, sc in enumerate(scenes):
        if not (sc.get("text") or sc.get("narration") or "").strip():
            raise SystemExit(f"scenes[{i}] no tiene 'text' (narración)")
        spk = sc.get("speaker") or "narrador"
        if spk not in chars:
            raise SystemExit(f"scenes[{i}].speaker='{spk}' no existe en characters")
        if not (sc.get("image") or "").strip():
            raise SystemExit(f"scenes[{i}] no tiene 'image' (ruta de la ilustración)")


async def _synth(text: str, voice: str, rate: str, pitch: str, mp3_path: Path, attempts: int = 3) -> list[dict]:
    last: Exception | None = None
    for i in range(attempts):
        try:
            comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
            audio = bytearray()
            words: list[dict] = []
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    audio.extend(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    s = chunk["offset"] / 1e7
                    e = (chunk["offset"] + chunk["duration"]) / 1e7
                    words.append({"w": chunk["text"], "s": round(s, 3), "e": round(max(e, s), 3)})
            if not audio:
                raise RuntimeError("edge-tts no devolvió audio")
            mp3_path.write_bytes(bytes(audio))
            return words
        except Exception as exc:
            last = exc
            await asyncio.sleep(1.5 * (i + 1))
    raise RuntimeError(f"edge-tts falló para «{text[:40]}…»: {last}")


def _decode_to_wav(src: Path, dst: Path) -> None:
    subprocess.run([ffmpeg_bin(), "-y", "-v", "error", "-i", str(src), "-ac", "1", "-ar", str(SAMPLE_RATE),
                    "-c:a", "pcm_s16le", str(dst)], check=True)


def _atempo(src: Path, dst: Path, tempo: float) -> None:
    subprocess.run([ffmpeg_bin(), "-y", "-v", "error", "-i", str(src), "-filter:a", f"atempo={tempo:.5f}",
                    "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(dst)], check=True)


def _wav_frames(path: Path) -> tuple[bytes, float]:
    with wave.open(str(path), "rb") as w:
        if w.getframerate() != SAMPLE_RATE or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise RuntimeError(f"WAV inesperado: {path}")
        n = w.getnframes()
        return w.readframes(n), n / SAMPLE_RATE


def build_audio(story: dict, workdir: str | Path, log=print) -> dict:
    """Genera audio.wav (48 s) y timeline.json en workdir. Devuelve el timeline."""
    validate_episode(story)
    work = Path(workdir)
    work.mkdir(parents=True, exist_ok=True)
    chars = resolve_characters(story)
    scenes = get_scenes(story)

    windows, total_duration = scene_windows(story)
    pcm = bytearray(int(round(total_duration * SAMPLE_RATE)) * 2)
    timeline_segments: list[dict] = []

    for i, sc in enumerate(scenes):
        win_start, win_end = windows[i]
        spk = sc.get("speaker") or "narrador"
        cfg = chars[spk]
        text = (sc.get("text") or sc.get("narration") or "").strip()
        voice = sc.get("voice") or cfg["voice"]
        rate = _norm_rate(sc.get("rate") or cfg.get("rate"))
        pitch = _norm_pitch(sc.get("pitch") or cfg.get("pitch"))

        mp3 = work / f"escena_{i + 1}.mp3"
        wav = work / f"escena_{i + 1}.wav"
        log(f"[tts] escena {i + 1}/6 · {voice} · rate {rate}")
        words = asyncio.run(_synth(text, voice, rate, pitch, mp3))
        _decode_to_wav(mp3, wav)
        data, dur = _wav_frames(wav)

        place_at = win_start + LEAD
        max_dur = (win_end - win_start) - LEAD - TAIL
        tempo = 1.0
        if dur > max_dur:
            tempo = min(MAX_TEMPO, dur / max_dur)
            fast = work / f"escena_{i + 1}_fast.wav"
            _atempo(wav, fast, tempo)
            data, dur = _wav_frames(fast)
            words = [{"w": w["w"], "s": round(w["s"] / tempo, 3), "e": round(w["e"] / tempo, 3)} for w in words]
            log(f"[tts] escena {i + 1}: se ajustó con atempo x{tempo:.2f} para caber en la ventana")
        overflow = dur > max_dur + 0.01
        if overflow:
            log(f"[tts] AVISO escena {i + 1}: la narración ({dur:.2f}s) supera la ventana ({max_dur:.2f}s); "
                f"se recorta. Acorta el texto de esta escena.")
            data = data[: int(max_dur * SAMPLE_RATE) * 2]
            dur = len(data) / 2 / SAMPLE_RATE
            words = [w for w in words if w["s"] < dur]
            for w in words:
                w["e"] = min(w["e"], dur)

        off_bytes = int(round(place_at * SAMPLE_RATE)) * 2
        pcm[off_bytes: off_bytes + len(data)] = data
        audio_end = place_at + dur

        abs_words = []
        for w in words:
            s = round(place_at + min(w["s"], dur), 3)
            e = round(place_at + min(max(w["e"], w["s"]), dur), 3)
            abs_words.append({"w": w["w"], "s": s, "e": e})

        timeline_segments.append({
            "index": i,
            "scene": i + 1,
            "label": sc.get("label") or SCENE_LABELS[i],
            "speaker": spk,
            "speakerName": cfg.get("name", spk),
            "text": text,
            "image": str(Path(sc["image"])),
            "imagePrompt": (sc.get("image_prompt") or "").strip(),
            "start": win_start,
            "end": win_end,
            "audioStart": round(place_at, 3),
            "audioEnd": round(audio_end, 3),
            "tempo": round(tempo, 3),
            "overflow": bool(overflow),
            "words": abs_words,
        })
        log(f"[tts] escena {i + 1}: audio {dur:.2f}s en ventana {win_start:.0f}–{win_end:.0f}s")

    audio_path = work / "audio.wav"
    with wave.open(str(audio_path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE)
        out.writeframes(bytes(pcm))

    timeline = {
        "title": (story.get("title") or "Sin título").strip(),
        "series": (story.get("series") or "Zonas Prohibidas").strip(),
        "episode": story.get("episode", 1),
        "place": (story.get("place") or "").strip(),
        "threat": str(story.get("threat") or "").strip(),
        "handle": (story.get("handle") or "").strip(),
        "fps": int(story.get("fps", 30)),
        "width": 1080,
        "height": 1920,
        "duration": total_duration,
        "segments": timeline_segments,
        "characters": {k: {"name": v.get("name"), "voice": v.get("voice"), "rate": v.get("rate")}
                       for k, v in chars.items() if k in {s["speaker"] for s in timeline_segments}},
    }
    (work / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"[tts] audio listo: {audio_path} ({total_duration:.2f}s)")
    return timeline


def main() -> None:
    ap = argparse.ArgumentParser(description="Genera la narración de un episodio (6 escenas, 48 s)")
    ap.add_argument("episode", help="ruta de episode.json")
    ap.add_argument("--workdir", default="work/audio")
    args = ap.parse_args()
    story = json.loads(Path(args.episode).read_text(encoding="utf-8"))
    build_audio(story, args.workdir)
    print(f"OK → {Path(args.workdir) / 'timeline.json'}")


if __name__ == "__main__":
    main()
