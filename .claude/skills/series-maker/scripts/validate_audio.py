"""Validación del audio del Short con faster-whisper.

Transcribe el audio del video final y lo compara con el guion. Detecta audio
silencioso, voces mal asignadas, texto cortado o palabras que edge-tts no dijo.

Uso:
    python3 validate_audio.py out/video.mp4 --timeline work/timeline.json [--model tiny] [--threshold 0.75]
    python3 validate_audio.py out/video.mp4 --text "Nadie sabía por qué..." 
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

from env import ffmpeg_bin


def _norm(text: str) -> str:
    text = text.lower()
    text = "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^a-z0-9ñ\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_wav(src: Path, dst: Path, sr: int = 16000) -> None:
    cmd = [ffmpeg_bin(), "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", str(sr),
           "-c:a", "pcm_s16le", str(dst)]
    subprocess.run(cmd, check=True)


def _mean_volume_db(src: Path) -> float | None:
    """Volumen medio (dB) con ffmpeg volumedetect; None si no se puede medir."""
    cmd = [ffmpeg_bin(), "-hide_banner", "-i", str(src), "-vn", "-af", "volumedetect", "-f", "null", "-"]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True)
    except OSError:
        return None
    m = re.search(r"mean_volume:\s*(-?[\d.]+)\s*dB", res.stderr)
    return float(m.group(1)) if m else None


def _duration(src: Path) -> float | None:
    cmd = [ffmpeg_bin(), "-hide_banner", "-i", str(src)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr)
    if not m:
        return None
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def expected_text_from_timeline(timeline: dict) -> str:
    return " ".join(s["text"] for s in timeline["segments"])


def validate_audio(path: str | Path, expected_text: str, model_size: str = "tiny",
                   threshold: float = 0.75, language: str = "es", log=print) -> dict:
    """Devuelve dict con ok, similarity, transcript, duration, mean_volume_db, missing."""
    path = Path(path)
    if not path.exists():
        raise SystemExit(f"No existe el archivo: {path}")

    mean_db = _mean_volume_db(path)
    duration = _duration(path)

    with tempfile.TemporaryDirectory() as td:
        wav = Path(td) / "audio16k.wav"
        _extract_wav(path, wav)
        import numpy as np
        import wave
        with wave.open(str(wav), "rb") as wf:
            sr = wf.getframerate()
            audio_np = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        from faster_whisper import WhisperModel  # import tardío (descarga modelo la 1ª vez)
        log(f"[whisper] transcribiendo con modelo '{model_size}'…")
        model = WhisperModel(model_size, device="cpu", compute_type="int8")
        # se pasa un array float32 y no una ruta: evita incompatibilidades PyAV/faster-whisper
        segments, info = model.transcribe(audio_np, language=language, beam_size=1,
                                          vad_filter=False, condition_on_previous_text=False)
        transcript = " ".join(seg.text.strip() for seg in segments).strip()

    exp_words = _norm(expected_text).split()
    hyp_words = _norm(transcript).split()
    sim = SequenceMatcher(None, exp_words, hyp_words, autojunk=False).ratio() if exp_words else 0.0

    # palabras esperadas que no aparecen en la transcripción
    hyp_set = set(hyp_words)
    exp_set = set(exp_words)
    missing = [w for w in dict.fromkeys(exp_words) if w not in hyp_set]

    silent = mean_db is not None and mean_db < -45.0
    has_speech = len(hyp_words) >= max(1, int(len(exp_words) * 0.4))
    ok = (sim >= threshold) and not silent and has_speech

    report = {
        "ok": ok,
        "similarity": round(sim, 4),
        "threshold": threshold,
        "expectedWords": len(exp_words),
        "heardWords": len(hyp_words),
        "missingWords": missing[:25],
        "transcript": transcript,
        "duration": duration,
        "meanVolumeDb": mean_db,
        "silent": silent,
        "model": model_size,
    }
    return report


def print_report(report: dict) -> None:
    print(f"[validación] ok={report['ok']} similitud={report['similarity']:.2%} "
          f"(umbral {report['threshold']:.0%}) palabras={report['heardWords']}/{report['expectedWords']} "
          f"volumen={report['meanVolumeDb']}dB duración={report['duration']}")
    print(f"[validación] transcripción: {report['transcript']}")
    if report["missingWords"]:
        print(f"[validación] palabras no detectadas: {', '.join(report['missingWords'])}")
    if report["silent"]:
        print("[validación] ERROR: el audio está en silencio o demasiado bajo")


def main() -> int:
    ap = argparse.ArgumentParser(description="Valida el audio de un Short con faster-whisper")
    ap.add_argument("media", help="video o audio a validar")
    ap.add_argument("--timeline", help="timeline.json (toma el texto de los segmentos)")
    ap.add_argument("--text", help="texto esperado (alternativa a --timeline)")
    ap.add_argument("--model", default="tiny", help="modelo faster-whisper: tiny, base, small…")
    ap.add_argument("--threshold", type=float, default=0.75)
    args = ap.parse_args()

    if args.timeline:
        tl = json.loads(Path(args.timeline).read_text(encoding="utf-8"))
        expected = expected_text_from_timeline(tl)
    elif args.text:
        expected = args.text
    else:
        ap.error("indica --timeline o --text")

    rep = validate_audio(args.media, expected, model_size=args.model, threshold=args.threshold)
    print_report(rep)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
