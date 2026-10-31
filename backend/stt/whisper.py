"""Voz a texto con faster-whisper en CPU. El audio solo existe en memoria, y el modelo se carga cuando hace falta."""
import ctypes
import gc
import logging
import re
import threading
import time
from dataclasses import dataclass

LOG = logging.getLogger("rina.stt")
SAMPLE_RATE = 16000
BYTES_PER_SAMPLE = 2
NO_SPEECH_LIMIT = 0.7
# Whisper aprendió estas frases de subtítulos de vídeos y las inventa cuando apenas oye nada.
HALLUCINATIONS = re.compile(
    r"^\W*(?:gracias por ver(?: el v[ií]deo)?|subt[ií]tulos? .*|subtitulado por .*|suscr[ií]bete.*|ご視聴ありがとうございました|字幕.*)\W*$", re.I)


class SpeechError(Exception):
    """El modelo no se pudo cargar o falló al transcribir."""


@dataclass
class Transcript:
    text: str
    language: str
    audio_seconds: float
    elapsed_ms: int


def _load_faster_whisper(config, models_dir):
    # Importarlo al arrancar añadiría segundos para quien nunca use el micrófono.
    from faster_whisper import WhisperModel

    return WhisperModel(config["model"], device="cpu", compute_type=config["compute_type"], cpu_threads=config["threads"], download_root=str(models_dir))


def _return_memory_to_system():
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


def _to_samples(pcm):
    import numpy as np

    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768


class Transcriber:
    def __init__(self, config, models_dir, loader=None, clock=time.monotonic):
        self.config, self.models_dir = config, models_dir
        self.loader = loader or _load_faster_whisper
        self.clock = clock
        self.model = None
        self.last_used = 0
        self.lock = threading.Lock()

    def preload(self):
        """Se llama al pulsar para hablar: así la carga no se suma a la espera al soltar."""
        with self.lock:
            self._ensure()

    def _ensure(self):
        self.last_used = self.clock()
        if self.model is not None:
            return
        try:
            self.model = self.loader(self.config, self.models_dir)
        except Exception as exc:
            raise SpeechError(f"No se pudo cargar el modelo: {exc.__class__.__name__}") from exc

    def transcribe(self, pcm, language):
        """Devuelve el texto oído, vacío si no hubo voz. Bloquea: hay que llamarlo fuera del bucle de eventos."""
        started = time.perf_counter()
        seconds = len(pcm) / (SAMPLE_RATE * BYTES_PER_SAMPLE)
        if seconds < self.config["min_seconds"]:
            return Transcript("", language, seconds, 0)
        pcm = pcm[-int(self.config["max_seconds"] * SAMPLE_RATE * BYTES_PER_SAMPLE):]
        with self.lock:
            self._ensure()
            try:
                segments, _ = self.model.transcribe(
                    _to_samples(pcm), language=language, beam_size=self.config["beam_size"], vad_filter=True, condition_on_previous_text=False,
                    hotwords=self.config["hotwords"] if language == "es" else None)
                kept = [segment.text for segment in segments if segment.no_speech_prob < NO_SPEECH_LIMIT]
            except Exception as exc:
                raise SpeechError(f"Falló la transcripción: {exc.__class__.__name__}") from exc
            self.last_used = self.clock()
        text = " ".join("".join(kept).split())
        if HALLUCINATIONS.match(text):
            LOG.info("Descartada una alucinación de Whisper")
            text = ""
        return Transcript(text, language, seconds, round((time.perf_counter() - started) * 1000))

    def unload(self):
        """Libera la memoria, por ejemplo antes de una partida."""
        with self.lock:
            if self.model is None:
                return
            self.model = None
            # Sin esto la memoria sigue reservada para el proceso y una partida no la aprovecha.
            gc.collect()
            _return_memory_to_system()

    def unload_if_idle(self):
        if self.model is not None and self.clock() - self.last_used > self.config["idle_unload_seconds"]:
            self.unload()
            return True
        return False
