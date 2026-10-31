"""Pruebas de la Etapa 8, con un modelo y una voz simulados: no usan micrófono."""
import asyncio
import json

import pytest

from core.orchestrator import Orchestrator
from core.practice import ATTEMPT_MIN, PracticeDirector, clean_reading, compare, load_lines, load_phrases, to_katakana
from memory.store import MemoryStore
from stt.whisper import SpeechError, Transcriber
from test_backend import FakeLlm, FakeVoice, GOOD, collect
from tts.voicevox import mouth_timeline, stretch

CONFIG = {"model": "m", "compute_type": "int8", "threads": 1, "beam_size": 1, "max_seconds": 60, "min_seconds": 0.3, "idle_unload_seconds": 600, "hotwords": "Rina"}
ONE_SECOND = b"\x00\x01" * 16000


class Segment:
    def __init__(self, text, no_speech=0.1):
        self.text, self.no_speech_prob = text, no_speech


class FakeModel:
    def __init__(self, *segments, fail=False):
        self.segments, self.fail, self.calls = list(segments), fail, []

    def transcribe(self, samples, **options):
        self.calls.append((samples, options))
        if self.fail:
            raise RuntimeError("roto")
        return iter(self.segments), None


def transcriber(model=None, **config):
    loads = []

    def loader(_config, _folder):
        loads.append(1)
        return model

    item = Transcriber({**CONFIG, **config}, "x", loader=loader)
    item.loads = loads
    return item


def test_transcribe_y_carga_una_sola_vez():
    model = FakeModel(Segment(" Hola "), Segment(" Rina."))
    stt = transcriber(model)
    result = stt.transcribe(ONE_SECOND, "es")
    assert result.text == "Hola Rina." and result.audio_seconds == 1 and result.language == "es"
    samples, options = model.calls[0]
    assert options["language"] == "es" and options["vad_filter"] is True and options["hotwords"] == "Rina" and options["condition_on_previous_text"] is False
    assert samples.dtype.name == "float32" and abs(samples).max() <= 1
    stt.transcribe(ONE_SECOND, "es")
    assert stt.loads == [1]


def test_japones_sin_palabras_clave_en_espanol():
    model = FakeModel(Segment("おはよう"))
    transcriber(model).transcribe(ONE_SECOND, "ja")
    assert model.calls[0][1]["hotwords"] is None and model.calls[0][1]["language"] == "ja"


def test_clip_muy_corto_no_usa_el_modelo():
    stt = transcriber(FakeModel(Segment("x")))
    assert stt.transcribe(b"\0" * 100, "es").text == "" and stt.loads == []


def test_clip_largo_se_recorta_al_final():
    model = FakeModel(Segment("x"))
    transcriber(model, max_seconds=2).transcribe(ONE_SECOND * 5, "es")
    assert len(model.calls[0][0]) == 32000


@pytest.mark.parametrize("heard", ["Gracias por ver el video.", "Subtítulos realizados por la comunidad", "¡Suscríbete al canal!", "ご視聴ありがとうございました", "字幕は視聴者によって"])
def test_alucinaciones_se_descartan(heard):
    assert transcriber(FakeModel(Segment(heard))).transcribe(ONE_SECOND, "es").text == ""


def test_lo_que_si_dijo_no_se_descarta():
    assert transcriber(FakeModel(Segment("Gracias, Rina."))).transcribe(ONE_SECOND, "es").text == "Gracias, Rina."


def test_segmentos_sin_voz_se_descartan():
    assert transcriber(FakeModel(Segment("ruido", 0.95))).transcribe(ONE_SECOND, "es").text == ""


def test_errores_de_carga_y_de_modelo():
    def broken(_config, _folder):
        raise OSError("sin red")

    with pytest.raises(SpeechError, match="cargar"):
        Transcriber(CONFIG, "x", loader=broken).transcribe(ONE_SECOND, "es")
    with pytest.raises(SpeechError, match="transcripción"):
        transcriber(FakeModel(fail=True)).transcribe(ONE_SECOND, "es")


def test_descarga_por_inactividad():
    now = [100.0]
    stt = Transcriber(CONFIG, "x", loader=lambda *_: FakeModel(Segment("a")), clock=lambda: now[0])
    stt.transcribe(ONE_SECOND, "es")
    now[0] += 500
    assert not stt.unload_if_idle() and stt.model is not None
    now[0] += 200
    assert stt.unload_if_idle() and stt.model is None and not stt.unload_if_idle()


def test_voz_mas_lenta_mantiene_la_boca_sincronizada():
    mora = {"vowel": "a", "vowel_length": 0.1, "consonant_length": 0.05, "pitch": 5}
    query = {"accent_phrases": [{"moras": [dict(mora), dict(mora, consonant_length=None)], "pause_mora": {"vowel_length": 0.2}}], "prePhonemeLength": 0.1, "postPhonemeLength": 0.1}
    _, before = mouth_timeline(query)
    stretch(query, 2)
    _, after = mouth_timeline(query)
    assert round(after - 0.2, 4) == round((before - 0.2) * 2, 4)
    assert query["accent_phrases"][0]["moras"][1]["consonant_length"] is None


# Del micrófono a la conversación

class VoiceWithReading(FakeVoice):
    def __init__(self, fail_reading=False):
        super().__init__()
        self.slow_used, self.fail_reading = [], fail_reading

    def speak(self, text, slow=1.0):
        self.slow_used.append(slow)
        return super().speak(text)

    def reading(self, text):
        if self.fail_reading:
            raise ConnectionError("sin motor")
        return {"おはよう": "オ'ハヨオ", "おはよー": "オ'ハヨオ", "おはよ": "オ'ハヨ", "こんにちは": "コンニチワ'"}.get(text, text)


def make(stt=None, voice=None, llm=None, memory=None):
    return Orchestrator(llm or FakeLlm(GOOD), voice or VoiceWithReading(), memory or MemoryStore(":memory:"), 16, seed=1, stt=stt)


async def voice_flow(orchestrator, pcm=ONE_SECOND):
    events, audio = [], []

    async def send_json(event):
        events.append(event)

    async def send_bytes(data):
        audio.append(data)

    await orchestrator.handle_voice(pcm, send_json, send_bytes)
    return events, audio


async def test_lo_oido_sigue_el_flujo_normal():
    llm = FakeLlm(GOOD)
    orchestrator = make(transcriber(FakeModel(Segment("hola rina"))), llm=llm)
    events, audio = await voice_flow(orchestrator)
    assert events[0] == {"type": "state", "state": "thinking"}
    heard = next(e for e in events if e["type"] == "heard")
    assert heard["text"] == "hola rina" and heard["language"] == "es"
    assert events[-1]["type"] == "reply" and audio and llm.calls == 1
    assert orchestrator.memory.recent_messages(2)[0]["content"] == "hola rina"


async def test_ordenes_por_voz_funcionan_igual_que_escritas():
    llm = FakeLlm(GOOD)
    orchestrator = make(transcriber(FakeModel(Segment("Abre el tablero."))), llm=llm)
    events, _ = await voice_flow(orchestrator)
    assert events[-1]["boardAction"] == "open" and llm.calls == 0


async def test_silencio_no_llega_al_modelo():
    llm = FakeLlm(GOOD)
    memory = MemoryStore(":memory:")
    events, audio = await voice_flow(make(transcriber(FakeModel()), llm=llm, memory=memory))
    assert llm.calls == 0 and "no te escuché" in events[-1]["es"] and audio and memory.recent_messages(5) == []


async def test_secretos_dictados_se_filtran():
    memory = MemoryStore(":memory:")
    await voice_flow(make(transcriber(FakeModel(Segment("mi clave es password=hunter2"))), memory=memory))
    assert "hunter2" not in memory.recent_messages(5)[0]["content"]


async def test_sin_modelo_lo_dice_y_no_rompe():
    events, _ = await voice_flow(make(stt=None))
    assert "escucharte" in events[-1]["es"] and events[-1]["error"]


async def test_fallo_al_cargar_lo_dice():
    def broken(_config, _folder):
        raise OSError("sin red")

    events, _ = await voice_flow(make(Transcriber(CONFIG, "x", loader=broken)))
    assert "escucharte" in events[-1]["es"] and "cargar" in events[-1]["error"]


async def test_rina_escucha_funciona_durante_la_partida(tmp_path):
    from test_games import AGE, T0, director

    games = director(tmp_path)
    orchestrator = Orchestrator(FakeLlm(GOOD), FakeVoice(), games.memory, 16, seed=1, games=games)
    games.tick({AGE.id}, T0)
    sent = []

    async def send_json(event):
        sent.append(event)

    await orchestrator.deliver({"listen": True, "queued_at": 0}, send_json, None)
    assert sent == [{"type": "listen_toggle"}]


async def test_en_partida_no_carga_el_modelo_pero_atiende_ordenes(tmp_path):
    from test_games import AGE, T0, director

    games = director(tmp_path)
    llm = FakeLlm(GOOD)
    orchestrator = Orchestrator(llm, FakeVoice(), games.memory, 16, seed=1, games=games, stt=transcriber(FakeModel(Segment("cuéntame un chiste"))))
    games.tick({AGE.id}, T0)
    events, audio = await voice_flow(orchestrator)
    assert llm.calls == 0 and "partida" in events[-1]["es"] and audio
    events, _ = await collect(orchestrator, "abre el tablero")
    assert events[-1]["boardAction"] is None and llm.calls == 0 and not orchestrator.board_open


# Práctica

PHRASES = [{"level": 1, "ja": "おはよう", "reading": "おはよう", "romaji": "ohayou", "es": "Buenos días."},
           {"level": 1, "ja": "こんにちは", "reading": "こんにちは", "romaji": "konnichiwa", "es": "Hola."},
           {"level": 2, "ja": "勝ったよ", "reading": "かったよ", "romaji": "katta yo", "es": "¡Gané!"}]


def practice_orchestrator(llm=None, voice=None, stt=None, memory=None):
    orchestrator = make(stt, voice, llm, memory)
    orchestrator.practice.phrases = PHRASES
    return orchestrator


def test_lectura_y_comparacion():
    assert to_katakana("おはよう") == "オハヨウ"
    assert clean_reading("オ'ハヨオ、/_ゲ") == "オハヨオゲ"
    score, parts = compare("オハヨウ", "オハヨウ")
    assert score == 1 and parts == [{"text": "オハヨウ", "ok": True}]
    score, parts = compare("オハヨウ", "オハヨ")
    assert 0.8 < score < 1 and parts[-1] == {"text": "ウ", "ok": False}
    assert compare("オハヨウ", "")[0] == 0


def test_frases_del_banco_bien_formadas():
    phrases = load_phrases()
    assert len(phrases) >= 30 and {p["level"] for p in phrases} == {1, 2, 3}
    assert len({p["ja"] for p in phrases}) == len(phrases)
    for phrase in phrases:
        assert phrase["reading"] and phrase["romaji"].isascii() and phrase["es"] and not any(c.isascii() and c.isalpha() for c in phrase["ja"])
    for group in load_lines().values():
        for line in group["lines"]:
            assert not any(c.isascii() and c.isalpha() for c in line["ja"])


@pytest.mark.parametrize("text", ["modo práctica", "Rina, modo de práctica", "practiquemos japonés", "quiero practicar", "practicar japonés"])
async def test_entrar_en_practica(text):
    llm = FakeLlm(GOOD)
    orchestrator = practice_orchestrator(llm)
    events, audio = await collect(orchestrator, text)
    reply = events[-1]
    assert reply["widget"]["type"] == "practice" and reply["widget"]["ja"] in ("おはよう", "こんにちは") and reply["widget"]["level"] == 1
    assert llm.calls == 0 and audio and orchestrator.practice.active and reply["call"] is None and "璃奈ちゃんボード" not in reply["ja"]
    assert reply["boardAction"] is None and reply["widget"]["open"]


async def test_practica_usa_japones_en_el_microfono_y_se_recuerda(tmp_path):
    path = str(tmp_path / "r.db")
    memory = MemoryStore(path)
    model = FakeModel(Segment("おはよう"))
    orchestrator = practice_orchestrator(stt=transcriber(model), memory=memory)
    await collect(orchestrator, "modo práctica")
    orchestrator.practice.current = PHRASES[0]
    await voice_flow(orchestrator)
    assert model.calls[0][1]["language"] == "ja"
    memory.close()
    assert PracticeDirector(MemoryStore(path), phrases=PHRASES).active


async def test_intento_perfecto_y_racha():
    llm = FakeLlm(GOOD)
    orchestrator = practice_orchestrator(llm)
    await collect(orchestrator, "modo práctica")
    orchestrator.practice.current = PHRASES[0]
    events, _ = await collect(orchestrator, "おはよう")
    widget = events[-1]["widget"]
    assert widget["score"] == 100 and widget["heard"] == "おはよう" and widget["parts"][0]["ok"] and widget["streak"] == 1 and widget["mastered"] == 1
    assert llm.calls == 0 and events[-1]["expression"] == "nikkorin"
    assert orchestrator.memory.practice_best()["おはよう"] == 1


async def test_intento_parcial_marca_lo_que_fallo():
    orchestrator = practice_orchestrator()
    await collect(orchestrator, "modo práctica")
    orchestrator.practice.current = PHRASES[0]
    orchestrator.practice.streak = 3
    events, _ = await collect(orchestrator, "おは")
    widget = events[-1]["widget"]
    assert 0 < widget["score"] < 90 and any(not part["ok"] for part in widget["parts"]) and widget["streak"] == 0


async def test_escritura_distinta_pero_mismo_sonido_cuenta():
    orchestrator = practice_orchestrator()
    await collect(orchestrator, "modo práctica")
    orchestrator.practice.current = {"level": 1, "ja": "こんにちは", "reading": "こんにちわ", "romaji": "k", "es": "Hola."}
    events, _ = await collect(orchestrator, "こんにちは")
    assert events[-1]["widget"]["score"] == 100


async def test_sin_relacion_es_conversacion_facil_con_el_modelo():
    llm = FakeLlm(GOOD)
    orchestrator = practice_orchestrator(llm)
    await collect(orchestrator, "modo práctica")
    orchestrator.practice.current = PHRASES[2]
    events, _ = await collect(orchestrator, "猫が好きです")
    assert llm.calls == 1 and "日本語の練習中" in llm.seen[-1]["content"] and "widget" not in events[-1] or events[-1]["widget"] is None
    assert orchestrator.memory.practice_best() == {}
    assert "日本語の練習中" not in orchestrator.memory.recent_messages(5)[-2]["content"]
    assert ATTEMPT_MIN > 0


async def test_espanol_en_practica_tambien_conversa():
    llm = FakeLlm(GOOD)
    orchestrator = practice_orchestrator(llm)
    await collect(orchestrator, "modo práctica")
    await collect(orchestrator, "¿qué significa eso?")
    assert llm.calls == 1 and "日本語の練習中" in llm.seen[-1]["content"]


async def test_botones_de_la_practica():
    voice = VoiceWithReading()
    orchestrator = practice_orchestrator(voice=voice)
    await collect(orchestrator, "modo práctica")
    first = orchestrator.practice.current["ja"]
    events, _ = await collect(orchestrator, "otra frase")
    assert orchestrator.practice.current["ja"] != first and events[-1]["ja"] == orchestrator.practice.current["ja"] and voice.slow_used[-1] == 1.0
    current = orchestrator.practice.current["ja"]
    events, _ = await collect(orchestrator, "repite")
    assert events[-1]["ja"] == current
    await collect(orchestrator, "más lento")
    assert voice.slow_used[-1] == 1.4 and orchestrator.practice.current["ja"] == current
    events, _ = await collect(orchestrator, "salir de práctica")
    assert not orchestrator.practice.active and "widget" in events[-1] and events[-1]["widget"] is None


async def test_primero_lo_facil_y_lo_no_dominado():
    orchestrator = practice_orchestrator()
    memory = orchestrator.memory
    memory.add_practice("おはよう", 0.95, "おはよう")
    await collect(orchestrator, "modo práctica")
    assert orchestrator.practice.current["ja"] == "こんにちは"
    memory.add_practice("こんにちは", 0.95, "こんにちは")
    await collect(orchestrator, "otra frase")
    assert orchestrator.practice.current["level"] == 2


async def test_fuera_de_practica_el_japones_va_al_modelo():
    llm = FakeLlm(GOOD)
    orchestrator = practice_orchestrator(llm)
    await collect(orchestrator, "おはよう")
    assert llm.calls == 1 and "日本語の練習中" not in llm.seen[-1]["content"]


async def test_sin_voicevox_compara_la_escritura():
    orchestrator = practice_orchestrator(voice=VoiceWithReading(fail_reading=True))
    await collect(orchestrator, "modo práctica")
    orchestrator.practice.current = PHRASES[0]
    events, _ = await collect(orchestrator, "おはよう")
    assert events[-1]["widget"]["score"] == 100
