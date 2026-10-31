"""Práctica de japonés: Rina dice una frase, Sebas la repite y el código compara lo que Whisper entendió, por sonidos."""
import asyncio
import difflib
import json
import random
import re
from pathlib import Path

from core.game_comments import LineBank

ROOT = Path(__file__).resolve().parents[2]
LEAD = r"^\s*¿?\s*(?:rina[,:]?\s*)?(?:por favor[,\s]+)?"
END = r"\s*[?.!]*\s*$"
ON = re.compile(LEAD + r"(?:modo\s+(?:de\s+)?pr[aá]ctica|practiquemos(?:\s+japon[eé]s)?|practicar\s+japon[eé]s|quiero\s+practicar(?:\s+japon[eé]s)?)" + END, re.I)
OFF = re.compile(LEAD + r"(?:sal(?:ir)?\s+de\s+(?:la\s+)?pr[aá]ctica|fin\s+de\s+la\s+pr[aá]ctica|termina\s+la\s+pr[aá]ctica|deja\s+de\s+practicar)" + END, re.I)
NEXT = re.compile(LEAD + r"(?:otra\s+frase|siguiente\s+frase)" + END, re.I)
REPEAT = re.compile(LEAD + r"(?:repite(?:\s+la\s+frase)?|escuchar(?:\s+otra\s+vez)?|otra\s+vez)" + END, re.I)
SLOW = re.compile(LEAD + r"(?:m[aá]s\s+(?:lento|despacio)|lento|despacio)" + END, re.I)
JAPANESE = re.compile(r"[぀-ヿ㐀-鿿]")
GREAT, GOOD = 0.9, 0.65
# Por debajo no parece un intento de repetir la frase: se conversa con normalidad.
ATTEMPT_MIN = 0.3
SLOW_FACTOR = 1.4
MEMO = "（日本語の練習中。相手は初心者。やさしい言葉だけで、とても短く話す。間違いは一つだけ、やさしく直す。es には意味を書く。）"


def load_phrases():
    return json.loads((ROOT / "persona" / "practica.json").read_text(encoding="utf-8"))


def load_lines():
    return json.loads((ROOT / "persona" / "avisos_voz.json").read_text(encoding="utf-8"))


def to_katakana(text):
    """Una sola escritura para comparar: lo que importa es el sonido."""
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in text)


def clean_reading(text):
    """Quita signos y las marcas de acento de VOICEVOX. Las sílabas apagadas ya no se distinguen."""
    return re.sub(r"[^ァ-ー㐀-鿿a-zA-Z0-9]", "", to_katakana(text))


def compare(expected, heard):
    """Devuelve el parecido y qué partes de la frase coinciden con lo oído."""
    matcher = difflib.SequenceMatcher(None, expected, heard, autojunk=False)
    parts = []
    for tag, start, end, _, _ in matcher.get_opcodes():
        if end > start:
            parts.append({"text": expected[start:end], "ok": tag == "equal"})
    return round(matcher.ratio(), 3), parts


class PracticeDirector:
    def __init__(self, memory, voice=None, phrases=None, seed=None):
        self.memory, self.voice = memory, voice
        self.phrases = phrases if phrases is not None else load_phrases()
        self.lines = LineBank(load_lines(), seed)
        self.random = random.Random(seed)
        self.current = None
        self.streak = 0

    @property
    def active(self):
        return self.memory.get_setting("practice") == "on"

    def line(self, group):
        return self.lines.pick(group)

    def memo(self):
        return MEMO if self.active else ""

    def _next_phrase(self):
        """Primero lo que aún no sale bien, empezando por lo más fácil. Nunca repite la anterior."""
        best = self.memory.practice_best()
        pending = [p for p in self.phrases if best.get(p["ja"], 0) < GREAT and p is not self.current] or [p for p in self.phrases if p is not self.current]
        level = min(p["level"] for p in pending)
        self.current = self.random.choice([p for p in pending if p["level"] == level])
        return self.current

    def _widget(self, heard=None, score=None, parts=None):
        phrase = self.current
        best = self.memory.practice_best()
        return {"type": "practice", "open": True, "title": "Práctica de japonés", "ja": phrase["ja"], "reading": phrase["reading"], "romaji": phrase["romaji"], "es": phrase["es"],
                "level": phrase["level"], "heard": heard, "score": score, "parts": parts or [], "streak": self.streak,
                "mastered": sum(best.get(p["ja"], 0) >= GREAT for p in self.phrases), "total": len(self.phrases)}

    def _present(self, intro=None, slow=False):
        """Rina dice la frase. Sin anuncios del tablero: ahora se viene a escuchar el japonés."""
        phrase = self.current
        ja = f"{intro['ja']}{phrase['ja']}" if intro else phrase["ja"]
        es = f"{intro['es']} «{phrase['es']}»" if intro else phrase["es"]
        return {"expression": intro["expression"] if intro else "neutral", "ja": ja, "es": es, "plain": True, "widget": self._widget(), **({"slow": SLOW_FACTOR} if slow else {})}

    async def respond(self, text):
        if ON.match(text):
            self.memory.set_setting("practice", "on")
            self.streak = 0
            self._next_phrase()
            return self._present(self.line("practice_on"))
        if not self.active:
            return None
        if OFF.match(text):
            self.memory.set_setting("practice", "off")
            return {**self.line("practice_off"), "plain": True}
        if self.current is None:
            self._next_phrase()
        if NEXT.match(text):
            self._next_phrase()
            return self._present()
        if REPEAT.match(text):
            return self._present()
        if SLOW.match(text):
            return self._present(slow=True)
        if JAPANESE.search(text):
            return await self._attempt(text)
        return None

    async def _reading(self, text):
        """Cómo suena un texto, según VOICEVOX. Sin el motor se compara la escritura."""
        if self.voice is None:
            return clean_reading(text)
        try:
            return clean_reading(await asyncio.to_thread(self.voice.reading, text))
        except Exception:
            return clean_reading(text)

    async def _attempt(self, heard):
        phrase = self.current
        # Las dos pasan por el mismo lector: VOICEVOX escribe «オハヨオ» donde la ortografía dice «おはよう».
        score, parts = compare(await self._reading(phrase["ja"]), await self._reading(heard))
        if score < ATTEMPT_MIN:
            return None
        self.memory.add_practice(phrase["ja"], score, heard)
        group = "great" if score >= GREAT else "good" if score >= GOOD else "retry"
        self.streak = self.streak + 1 if group == "great" else 0
        reply = self.line(group)
        return {**reply, "plain": True, "widget": self._widget(heard, round(score * 100), parts)}
