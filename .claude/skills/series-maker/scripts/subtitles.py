"""Subtítulos dinámicos de la serie: faster-whisper (timestamps por palabra) + ASS.

- Transcribe el audio final con faster-whisper (word_timestamps=True).
- Agrupa las palabras en bloques cortos de 2 a 3 palabras.
- Genera un archivo ASS para FFmpeg con:
    * fuente gruesa blanca con borde negro, centrada en la zona segura
      (centro-inferior, por encima del 22 % inferior de 1920 px),
    * números y palabras de peligro resaltados en amarillo o rojo,
    * HUD superior: serie, capítulo, lugar y (primeros 5 s) nivel de amenaza.

Uso CLI:
    python3 subtitles.py --audio work/ep01/audio.wav --timeline work/ep01/timeline.json \
        --out work/ep01/subs.ass --model base
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import unicodedata
import wave
from pathlib import Path

from env import ffmpeg_bin

# ---------------------------------------------------------------- estilos
COLOR_WHITE = "&H00FFFFFF"
COLOR_YELLOW = "&H0000D4FF"   # #FFD400
COLOR_RED = "&H00303BFF"      # #FF3B30
SAFE_MARGIN_V = 520           # zona segura: por encima del 22 % inferior (y <= ~1400)

NUM_WORDS = {
    "cero", "uno", "una", "un", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez",
    "once", "doce", "trece", "catorce", "quince", "dieciseis", "diecisiete", "dieciocho", "diecinueve",
    "veinte", "veintiuno", "veintidos", "veintitres", "treinta", "cuarenta", "cincuenta", "sesenta",
    "setenta", "ochenta", "noventa", "cien", "ciento", "doscientos", "doscientas", "trescientos",
    "trescientas", "cuatrocientos", "cuatrocientas", "quinientos", "quinientas", "seiscientos",
    "seiscientas", "setecientos", "setecientas", "ochocientos", "ochocientas", "novecientos",
    "novecientas", "mil", "millon", "millones", "billon", "billones", "mitad", "doble", "triple",
}
DANGER_WORDS = {
    "peligro", "peligrosa", "peligroso", "mortal", "mortales", "muerte", "muere", "mueren", "mato",
    "matar", "mata", "matan", "asesino", "letal", "veneno", "venenoso", "venenosa", "toxico", "toxica",
    "gas", "gases", "dioxido", "carbono", "monoxido", "radioactivo", "radioactiva", "radiacion",
    "prohibido", "prohibida", "prohibidos", "trampa", "trampas", "ataque", "ataques", "tormenta",
    "amenaza", "explosion", "explosivo", "incendio", "fuego", "lava", "arde", "arden", "ahoga",
    "ahogarse", "derrumbe", "alud", "terremoto", "tsunami", "virus", "bacteria", "invisible",
    "emergencia", "crisis", "alarma", "letalidad", "peligrosisimo",
}
PHRASE_WORDS = {"destino", "menos", "seguimos", "ruta"}   # frase sello en amarillo


def _clean_token(word: str) -> str:
    w = word.lower()
    w = "".join(c for c in unicodedata.normalize("NFD", w) if unicodedata.category(c) != "Mn")
    return w.strip(".,;:¡!¿?…\"'()[]-")


def classify(word: str) -> str:
    """'num' (amarillo) | 'danger' (rojo) | 'normal'."""
    t = _clean_token(word)
    if not t:
        return "normal"
    if re.fullmatch(r"\d+([.,]\d+)?", t) or t in NUM_WORDS:
        return "num"
    if t in DANGER_WORDS:
        return "danger"
    if t in PHRASE_WORDS:
        return "num"
    return "normal"


# ---------------------------------------------------------------- transcripción
def transcribe_words(audio_path: str | Path, model_size: str = "base", language: str = "es", log=print) -> list[dict]:
    """Devuelve palabras con tiempos reales usando faster-whisper."""
    audio_path = Path(audio_path)
    if not audio_path.exists():
        raise SystemExit(f"No existe el audio: {audio_path}")
    import numpy as np
    from faster_whisper import WhisperModel

    with tempfile.TemporaryDirectory() as td:
        wav = Path(td) / "audio16k.wav"
        subprocess.run([ffmpeg_bin(), "-y", "-v", "error", "-i", str(audio_path), "-vn", "-ac", "1",
                        "-ar", "16000", "-c:a", "pcm_s16le", str(wav)], check=True)
        with wave.open(str(wav), "rb") as wf:
            audio_np = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0

    log(f"[subs] transcribiendo audio con faster-whisper '{model_size}' (timestamps por palabra)…")
    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments, _info = model.transcribe(audio_np, language=language, word_timestamps=True, beam_size=1,
                                       vad_filter=False, condition_on_previous_text=False)
    words: list[dict] = []
    for seg in segments:
        for w in (seg.words or []):
            txt = (w.word or "").strip()
            if not txt:
                continue
            words.append({"w": txt, "start": float(w.start), "end": float(max(w.end, w.start + 0.05))})
    if not words:
        raise RuntimeError("faster-whisper no devolvió palabras")
    # ordenar y eliminar solapamientos extraños
    words.sort(key=lambda x: x["start"])
    for i in range(1, len(words)):
        if words[i]["start"] < words[i - 1]["end"] - 0.25:
            words[i]["start"] = words[i - 1]["end"]
        if words[i]["end"] <= words[i]["start"]:
            words[i]["end"] = words[i]["start"] + 0.12
    return words


def chunk_words(words: list[dict], max_words: int = 3, min_words: int = 2, pause_split: float = 0.55) -> list[dict]:
    """Agrupa palabras en bloques de 2 a 3 (corta en pausas largas)."""
    chunks: list[dict] = []
    cur: list[dict] = []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        gap = (nxt["start"] - w["end"]) if nxt else 99.0
        end_now = (len(cur) >= max_words) or (nxt is None) or (gap > pause_split and len(cur) >= min_words)
        if end_now:
            chunks.append({"words": cur[:], "start": cur[0]["start"], "end": cur[-1]["end"]})
            cur = []
    if cur:
        chunks.append({"words": cur[:], "start": cur[0]["start"], "end": cur[-1]["end"]})

    # tiempos de pantalla cómodos sin pisar el siguiente bloque
    for i, c in enumerate(chunks):
        start = max(0.0, c["start"] - 0.04)
        end = c["end"] + 0.18
        if i + 1 < len(chunks):
            end = min(end, chunks[i + 1]["start"] - 0.03)
        if end - start < 0.50:
            end = start + 0.50
            if i + 1 < len(chunks):
                end = min(end, max(chunks[i + 1]["start"] - 0.01, start + 0.30))
        c["show"] = round(start, 3)
        c["hide"] = round(end, 3)
    return chunks


# ---------------------------------------------------------------- ASS
def ass_time(t: float) -> str:
    t = max(0.0, float(t))
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_escape(text: str) -> str:
    text = text.replace("\\", "\\\\").replace("{", "(").replace("}", ")")
    text = text.replace("\r", " ").replace("\n", " ")
    return text.strip()


def _font_size_for(text: str) -> int:
    n = len(text)
    if n <= 12:
        return 92
    if n <= 16:
        return 82
    if n <= 20:
        return 72
    if n <= 24:
        return 62
    return 54


def chunk_ass_text(chunk: dict) -> str:
    """Texto ASS del bloque, con palabras de peligro/números resaltados."""
    words = [w["w"] for w in chunk["words"]]
    plain = " ".join(words).upper()
    fs = _font_size_for(plain)
    parts = [f"{{\\fs{fs}}}"]
    for i, word in enumerate(words):
        kind = classify(word)
        txt = _ass_escape(word.upper())
        prefix = " " if i > 0 else ""
        if kind == "danger":
            parts.append(f"{prefix}{{\\c{COLOR_RED}&\\fscx112\\fscy112}}{txt}{{\\c{COLOR_WHITE}&\\fscx100\\fscy100}}")
        elif kind == "num":
            parts.append(f"{prefix}{{\\c{COLOR_YELLOW}&\\fscx108\\fscy108}}{txt}{{\\c{COLOR_WHITE}&\\fscx100\\fscy100}}")
        else:
            parts.append(f"{prefix}{txt}")
    return "".join(parts)


ASS_HEADER = """[Script Info]
Title: series-maker
ScriptType: v4.00+
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,DejaVu Sans,92,{white},{white},&H00000000,&H80000000,-1,0,0,0,100,100,1,0,1,9,3,2,60,60,{margin_v},1
Style: HudTitle,DejaVu Sans,34,{white},{white},&H90000000,&H90000000,-1,0,0,0,100,100,1,0,1,3,1,7,60,60,92,1
Style: HudCap,DejaVu Sans,30,{white},{white},{red},{red},-1,0,0,0,100,100,1,0,3,10,0,9,60,60,88,1
Style: HudPlace,DejaVu Sans,38,{white},{white},{black},{black},-1,0,0,0,100,100,1,0,3,9,0,8,60,60,186,1
Style: Badge,DejaVu Sans,54,{yellow},{yellow},{black},{black},-1,0,0,0,100,100,1,0,3,12,0,8,60,60,262,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def build_ass(words: list[dict], timeline: dict, out_ass: str | Path) -> dict:
    """Escribe el ASS y devuelve {chunks, events, ass}."""
    out_ass = Path(out_ass)
    out_ass.parent.mkdir(parents=True, exist_ok=True)
    chunks = chunk_words(words)
    dur = float(timeline["duration"])
    series = _ass_escape(str(timeline.get("series") or "ZONAS PROHIBIDAS").upper())
    episode = timeline.get("episode", 1)
    place = _ass_escape(str(timeline.get("place") or "").upper())
    threat = _ass_escape(str(timeline.get("threat") or ""))
    handle = _ass_escape(str(timeline.get("handle") or ""))

    header = ASS_HEADER.format(white=COLOR_WHITE, yellow=COLOR_YELLOW, red=COLOR_RED, black="&H00000000",
                               margin_v=SAFE_MARGIN_V)
    events: list[str] = []

    def ev(style: str, start: float, end: float, text: str, name: str = "") -> None:
        events.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},{style},{name},0,0,0,,{text}")

    # HUD superior
    ev("HudTitle", 0, dur, f"{series}  ·  {place}" if place else series)
    ev("HudCap", 0, dur, f"CAP {episode}")
    if threat and timeline.get("segments"):
        s1_end = float(timeline["segments"][0]["end"])
        ev("Badge", 0.0, s1_end, f"NIVEL DE AMENAZA  ·  {threat}/10")
    if handle:
        ev("HudTitle", 0, dur, f"{{\\an9\\marginR=60\\marginV=150}}{handle}")  # segunda línea arriba derecha

    # subtítulos palabra por palabra (bloques de 2–3)
    for c in chunks:
        ev("Sub", c["show"], c["hide"], chunk_ass_text(c))

    out_ass.write_text(header + "\n".join(events) + "\n", encoding="utf-8")

    report = {
        "ass": str(out_ass.resolve()),
        "chunks": [
            {"text": " ".join(w["w"] for w in c["words"]), "start": c["show"], "end": c["hide"],
             "words": [{"w": w["w"], "kind": classify(w["w"])} for w in c["words"]]}
            for c in chunks
        ],
    }
    return report


def build_subtitles(audio_path: str | Path, timeline: dict, out_ass: str | Path,
                    model_size: str = "base", log=print) -> dict:
    words = transcribe_words(audio_path, model_size=model_size, log=log)
    report = build_ass(words, timeline, out_ass)
    report["model"] = model_size
    report["wordCount"] = len(words)
    log(f"[subs] {out_ass} · {len(report['chunks'])} bloques de 2–3 palabras")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="Genera subtítulos ASS (2–3 palabras) con faster-whisper")
    ap.add_argument("--audio", required=True)
    ap.add_argument("--timeline", required=True)
    ap.add_argument("--out", required=True, help="archivo .ass de salida")
    ap.add_argument("--model", default="base", help="modelo faster-whisper: tiny, base, small…")
    args = ap.parse_args()
    timeline = json.loads(Path(args.timeline).read_text(encoding="utf-8"))
    rep = build_subtitles(args.audio, timeline, args.out, model_size=args.model)
    print(f"OK → {rep['ass']} ({len(rep['chunks'])} bloques)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
