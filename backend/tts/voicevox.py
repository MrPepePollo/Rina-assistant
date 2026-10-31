"""Cliente de VOICEVOX, filtro de la forma de hablar de Rina y línea de tiempo de la boca.

Los tiempos se editan directamente en cada sílaba y `speedScale` queda en 1, así el
audio y la boca usan exactamente los mismos valores.
"""
import copy
import json
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

DEFAULT_HOST = "http://127.0.0.1:50021"
TERMS_PATH = Path(__file__).resolve().parents[2] / "config" / "voice_terms.json"

VOWEL_TO_MOUTH = {"a": "あ", "i": "い", "u": "う", "e": "え", "o": "お", "N": "ん", "cl": "ん"}
ELLIPSIS = re.compile(r"[…‥]+|\.{3,}|・{3,}")
DELIMITER = re.compile(r"[、。！？!?,]")
# El motor añade esta sílaba al final de una pregunta sin incluirla en la consulta.
INTERROGATIVE_TAIL_S = 0.15


@dataclass(frozen=True)
class SpeechStyle:
    """Todos los valores son de criterio y se ajustan por oído."""

    pitch_range: float = 0.6
    pitch_shift: float = 0.0
    length_scale: float = 1.05
    ending_pitch_floor: float = 0.75
    comma_pause_s: float = 0.16
    sentence_pause_s: float = 0.28
    ellipsis_pause_s: float = 0.42
    pre_phoneme_s: float = 0.08
    hesitation_s: float = 0.35
    post_phoneme_s: float = 0.1
    volume: float = 0.92


NO_STYLE = None
RINA_STYLE = SpeechStyle()


def load_terms(path=TERMS_PATH):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def normalize_text(text, terms=None):
    """Sustituye lo que el motor leería mal. Los términos más largos van primero."""
    terms = load_terms() if terms is None else terms
    for term in sorted(terms, key=len, reverse=True):
        pattern = re.escape(term)
        if term.isascii():
            pattern = rf"(?<![A-Za-z0-9]){pattern}(?![A-Za-z0-9])"
        text = re.sub(pattern, terms[term], text, flags=re.IGNORECASE)
    return text


def split_pauses(text):
    """Devuelve el texto para el motor y la clase de cada pausa, en orden."""
    leading = bool(ELLIPSIS.match(text))
    trailing = bool(ELLIPSIS.search(text.rstrip("。！？!?") + "$") and re.search(r"[…‥]\s*[。！？!?]?$", text))
    marked = ELLIPSIS.sub("\0", text.strip())
    marked = marked.strip("\0")
    kinds = []
    for match in re.finditer(r"\0[、。！？!?,]*|[、。！？!?,]", marked):
        token = match.group()
        if "\0" in token:
            kinds.append("ellipsis")
        elif token in "。！？!?":
            kinds.append("sentence")
        else:
            kinds.append("comma")
    engine_text = re.sub(r"\0[、,]*", "、", marked)
    if kinds and DELIMITER.fullmatch(engine_text[-1:]):
        kinds.pop()
    return engine_text, kinds, leading, trailing


def apply_style(query, kinds, leading, trailing, style):
    """Devuelve una copia de la consulta con la forma de hablar aplicada."""
    query = copy.deepcopy(query)
    voiced = [
        mora["pitch"]
        for phrase in query["accent_phrases"]
        for mora in phrase["moras"]
        if mora["pitch"] > 0
    ]
    mean_pitch = sum(voiced) / len(voiced) if voiced else 0
    pauses = iter(kinds)
    for phrase in query["accent_phrases"]:
        moras = phrase["moras"]
        for mora in moras:
            if mora["pitch"] > 0:
                mora["pitch"] = mean_pitch + (mora["pitch"] - mean_pitch) * style.pitch_range + style.pitch_shift
            if mora["consonant_length"] is not None:
                mora["consonant_length"] *= style.length_scale
            mora["vowel_length"] *= style.length_scale
        # Evita las caídas marcadas al final de frase, salvo en preguntas.
        if not phrase.get("is_interrogative"):
            floor = mean_pitch - (mean_pitch - min(voiced, default=0)) * style.ending_pitch_floor
            last = moras[-1]
            if last["pitch"] > 0:
                last["pitch"] = max(last["pitch"], floor)
        pause = phrase.get("pause_mora")
        if pause:
            kind = next(pauses, "comma")
            pause["vowel_length"] = {
                "comma": style.comma_pause_s,
                "sentence": style.sentence_pause_s,
                "ellipsis": style.ellipsis_pause_s,
            }[kind]
    query["speedScale"] = 1.0
    query["volumeScale"] = style.volume
    query["prePhonemeLength"] = style.pre_phoneme_s + (style.hesitation_s if leading else 0)
    query["postPhonemeLength"] = style.post_phoneme_s + (style.ellipsis_pause_s if trailing else 0)
    return query


def stretch(query, factor):
    """Alarga sílabas y pausas. Se edita aquí para que la línea de tiempo de la boca siga siendo exacta."""
    for phrase in query["accent_phrases"]:
        for mora in phrase["moras"]:
            if mora.get("consonant_length") is not None:
                mora["consonant_length"] *= factor
            mora["vowel_length"] *= factor
        pause = phrase.get("pause_mora")
        if pause:
            pause["vowel_length"] *= factor


def mouth_timeline(query):
    """Lista de (segundo inicial, boca). None cierra la boca."""
    time = query["prePhonemeLength"]
    timeline = [(0.0, None)]
    for phrase in query["accent_phrases"]:
        for mora in phrase["moras"]:
            timeline.append((round(time, 4), VOWEL_TO_MOUTH.get(mora["vowel"].lower() if mora["vowel"] != "N" else "N")))
            time += (mora["consonant_length"] or 0) + mora["vowel_length"]
        if phrase.get("is_interrogative"):
            time += INTERROGATIVE_TAIL_S
        pause = phrase.get("pause_mora")
        if pause:
            timeline.append((round(time, 4), None))
            time += pause["vowel_length"]
    timeline.append((round(time, 4), None))
    return timeline, round(time + query["postPhonemeLength"], 4)


class VoicevoxClient:
    def __init__(self, host=DEFAULT_HOST, terms=None):
        self.host = host
        self.terms = load_terms() if terms is None else terms

    def _post(self, path, params, body=None, timeout=120):
        request = urllib.request.Request(
            f"{self.host}{path}?{urllib.parse.urlencode(params)}",
            data=json.dumps(body).encode() if body is not None else b"",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()

    def query(self, text, speaker):
        return json.loads(self._post("/audio_query", {"text": text, "speaker": speaker}))

    def reading(self, text, speaker):
        """Cómo lee el motor un texto, en katakana con marcas de acento."""
        return self.query(normalize_text(text, self.terms), speaker).get("kana", "")

    def speak(self, text, speaker, style=RINA_STYLE, pitch_scale=0.0, slow=1.0):
        """Devuelve (WAV, línea de tiempo, duración calculada, consulta usada). `slow` alarga cada sílaba, y la boca lo sigue."""
        engine_text, kinds, leading, trailing = split_pauses(normalize_text(text, self.terms))
        query = self.query(engine_text, speaker)
        if style is not NO_STYLE:
            query = apply_style(query, kinds, leading, trailing, style)
        query["pitchScale"] = pitch_scale
        if slow != 1.0:
            stretch(query, slow)
        wav = self._post("/synthesis", {"speaker": speaker}, query)
        timeline, duration = mouth_timeline(query)
        return wav, timeline, duration, query
