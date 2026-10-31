#!/usr/bin/env python3
"""Mide faster-whisper con frases de uso real. Uso: bench.py CARPETA_DE_MUESTRAS CARPETA_DE_MODELOS [modelo ...]"""
import difflib
import json
import re
import subprocess
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import wave
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel

WORK, MODELS = Path(sys.argv[1]), Path(sys.argv[2])
CANDIDATES = {"small": "Systran/faster-whisper-small", "turbo": "deepdml/faster-whisper-large-v3-turbo-ct2"}
SPANISH = [
    "abre age", "qué partidos hay hoy de la premier", "pon algo de aerosmith", "cuándo sale gta seis",
    "revisa el último error", "recuerda que mañana tengo una reunión a las nueve", "sube el volumen",
    "cuánto jugué ayer a age of empires", "busca la última versión de electron", "cómo va el chelsea",
    "se rompió el build otra vez y no sé por qué", "hoy gané una partida con los bengalíes en arabia",
]
JAPANESE = [
    "おはよう", "今日は天気がいいね", "このゲームは面白い", "ありがとう、助かったよ", "何を食べたいですか",
    "明日は友達と映画を見に行きます", "ちょっと待ってください", "プログラムにバグがあります",
]


def plain(text):
    text = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"[^\w]+", "", "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)))


def score(expected, heard):
    return difflib.SequenceMatcher(None, plain(expected), plain(heard)).ratio()


def duration(path):
    with wave.open(str(path)) as file:
        return file.getnframes() / file.getframerate()


def pcm(path):
    """Como en la app: muestras en memoria. El decodificador por archivo de faster-whisper 1.2.1 no funciona con este av."""
    with wave.open(str(path)) as file:
        return np.frombuffer(file.readframes(file.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def to_16k(source, target):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(source), "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(target)], check=True)


def make_samples():
    WORK.mkdir(parents=True, exist_ok=True)
    samples = []
    for index, text in enumerate(SPANISH):
        target = WORK / f"es{index}.wav"
        if not target.exists():
            raw = WORK / f"es{index}.raw.wav"
            subprocess.run(["espeak-ng", "-v", "es-419", "-s", "150", "-w", str(raw), text], check=True)
            to_16k(raw, target)
            raw.unlink()
        samples.append(("es", text, target))
    for index, text in enumerate(JAPANESE):
        target = WORK / f"ja{index}.wav"
        if not target.exists():
            query = urllib.parse.urlencode({"text": text, "speaker": 47})
            audio_query = urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:50021/audio_query?{query}", method="POST"), timeout=20).read()
            wav = urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:50021/synthesis?speaker=47", data=audio_query, headers={"Content-Type": "application/json"}), timeout=60).read()
            raw = WORK / f"ja{index}.raw.wav"
            raw.write_bytes(wav)
            to_16k(raw, target)
            raw.unlink()
        samples.append(("ja", text, target))
    return samples


def bench(name, samples, threads=8):
    started = time.perf_counter()
    engine = WhisperModel(CANDIDATES[name], device="cpu", compute_type="int8", cpu_threads=threads, download_root=str(MODELS))
    load = time.perf_counter() - started
    # La primera llamada calienta; no se cuenta.
    list(engine.transcribe(pcm(samples[0][2]), language="es", beam_size=1)[0])
    rows = []
    for language, text, path in samples:
        started = time.perf_counter()
        segments, _ = engine.transcribe(pcm(path), language=language, beam_size=1, condition_on_previous_text=False)
        heard = "".join(segment.text for segment in segments).strip()
        rows.append((language, text, heard, time.perf_counter() - started, duration(path)))
    print(f"\n=== {name}, int8, {threads} hilos, carga {load:.1f} s")
    for language in ("es", "ja"):
        selected = [row for row in rows if row[0] == language]
        times = sorted(row[3] for row in selected)
        print(language, {"acierto": round(sum(score(r[1], r[2]) for r in selected) / len(selected), 3), "media_s": round(sum(times) / len(times), 2),
                         "max_s": round(times[-1], 2), "x_tiempo_real": round(sum(r[4] for r in selected) / sum(times), 1)})
    for language, text, heard, elapsed, _ in rows:
        print(f"  {language} {elapsed:5.2f}s {score(text, heard):4.2f} | {text} => {heard}")
    return {"carga_s": load, "filas": rows}


def main():
    samples = make_samples()
    results = {name: bench(name, samples) for name in (sys.argv[3:] or list(CANDIDATES))}
    (WORK / "resultados.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
