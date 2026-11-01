"""Rina saluda y se despide en el canal según la hora. Las frases son fijas: nada de lo que dice viene de su memoria."""
import audioop
import io
import json
import random
import threading
import wave
from collections import deque
from pathlib import Path

import discord

from tools.pear_audio import FRAME_BYTES

ROOT = Path(__file__).resolve().parents[2]
LINES_PATH = ROOT / "persona" / "avisos_canal.json"
CALLS_PATH = ROOT / "config" / "board_calls.json"
RATE = 48000
SAMPLE_BYTES = 2
# Cada fotograma son 20 ms. Al entrar, el cifrado tarda un momento: lo primero que se dice no llegaría.
JOIN_LEAD_FRAMES = 75
LEAVE_LEAD_FRAMES = 5
DUCKED = 0.25
DUCK_STEP = 0.05


def _slot(hour):
    if hour < 5:
        return "late"
    if hour < 12:
        return "morning"
    return "afternoon" if hour < 19 else "evening"


class ChannelLines:
    def __init__(self, seed=None):
        self.groups = json.loads(LINES_PATH.read_text(encoding="utf-8"))
        self.calls = json.loads(CALLS_PATH.read_text(encoding="utf-8"))
        self.random = random.Random(seed)
        self.last = {}

    def pick(self, kind, hour):
        """Saludo o despedida de esta hora, con la frase del tablero de esa expresión."""
        group = f"{kind}_{_slot(hour)}"
        data = self.groups[group]
        options = [line for line in data["lines"] if line["ja"] != self.last.get(group)] or data["lines"]
        line = self.random.choice(options)
        self.last[group] = line["ja"]
        call = self.random.choice(self.calls[data["expression"]])
        return f"{line['ja']}璃奈ちゃんボード、{call['ja']}。"


def to_discord_pcm(wav_bytes):
    """VOICEVOX entrega mono a 24 kHz; Discord pide estéreo a 48 kHz."""
    with wave.open(io.BytesIO(wav_bytes)) as wav:
        channels, width, rate = wav.getnchannels(), wav.getsampwidth(), wav.getframerate()
        pcm = wav.readframes(wav.getnframes())
    if width != SAMPLE_BYTES:
        pcm = audioop.lin2lin(pcm, width, SAMPLE_BYTES)
    if channels == 2:
        pcm = audioop.tomono(pcm, SAMPLE_BYTES, 0.5, 0.5)
    if rate != RATE:
        pcm, _ = audioop.ratecv(pcm, SAMPLE_BYTES, 1, rate, RATE, None)
    return audioop.tostereo(pcm, SAMPLE_BYTES, 1, 1)


class VoiceMixer(discord.AudioSource):
    """Pone la voz de Rina sobre la música, que baja mientras habla. El reproductor lee desde su propio hilo."""

    def __init__(self, music):
        self.music = music
        self.frames = deque()
        self.lock = threading.Lock()
        self.level = 1.0

    def say(self, pcm, lead=0):
        chunks = [pcm[start:start + FRAME_BYTES].ljust(FRAME_BYTES, b"\0") for start in range(0, len(pcm), FRAME_BYTES)]
        with self.lock:
            self.frames.extend([None] * lead)
            self.frames.extend(chunks)

    @property
    def drained(self):
        with self.lock:
            return not self.frames

    def read(self):
        frame = self.music.read()
        with self.lock:
            voice = self.frames.popleft() if self.frames else None
        target = DUCKED if voice else 1.0
        self.level += max(-DUCK_STEP, min(DUCK_STEP, target - self.level))
        if self.level < 1.0:
            frame = audioop.mul(frame, SAMPLE_BYTES, self.level)
        return audioop.add(frame, voice, SAMPLE_BYTES) if voice else frame

    def is_opus(self):
        return False

    def cleanup(self):
        self.music.cleanup()
