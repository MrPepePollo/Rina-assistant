"""Pruebas de la Etapa 9: iniciativa, silencio, captura bajo pedido y ropa, sin servicios externos."""
import asyncio
import datetime
import json
import random
from pathlib import Path

import pytest

from core.delegate import Delegate, load_config as load_claude
from core.initiative import InitiativeDirector, load_config, load_lines, parse_minutes
from core.orchestrator import Orchestrator
from memory.store import MemoryStore
from test_backend import FakeLlm, FakeVoice, GOOD, collect
from test_games import AGE, T0, director
from tools.presence import ScreenError, idle_seconds

MORNING = datetime.datetime(2026, 11, 2, 9, 0)
TUESDAY_NIGHT = datetime.datetime(2026, 11, 3, 3, 0)


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        self.now += datetime.timedelta(**kwargs)


def initiative(now=MORNING, memory=None, idle=None, chance=1.0, games=None, practice=None):
    clock = Clock(now)
    item = InitiativeDirector(memory or MemoryStore(":memory:"), games, practice, {**load_config(), "chance_per_check": chance}, seed=1, idle_reader=lambda: idle, clock=clock)
    item.notices = asyncio.Queue()
    item.connected = True
    item.clock_control = clock
    return item


def said(item):
    items = []
    while not item.notices.empty():
        items.append(item.notices.get_nowait())
    return items


def test_saluda_una_vez_al_dia_segun_la_hora():
    item = initiative(chance=0)
    assert item.tick()["es"].startswith("Buenos días")
    assert item.tick() is None
    item.clock_control.advance(hours=9)
    assert item.tick() is None
    item.clock_control.advance(days=1)
    assert item.tick() is not None
    entry = said(item)[0]
    assert entry["initiative"] and entry["say"]["plain"]


@pytest.mark.parametrize("hour, start", [(9, "Buenos días"), (15, ("Hola", "Llegaste")), (21, ("Buenas noches", "Buen trabajo"))])
def test_saludo_por_hora(hour, start):
    assert initiative(MORNING.replace(hour=hour), chance=0).tick()["es"].startswith(start)


def test_de_madrugada_avisa_la_hora_real():
    item = initiative(TUESDAY_NIGHT, chance=0)
    reply = item.tick()
    assert "3" in reply["ja"] and "3" in reply["es"] and "{h}" not in reply["ja"]
    assert item.tick() is None


def test_respeta_intervalo_y_limite_diario():
    item = initiative()
    item.tick()
    item.clock_control.advance(minutes=30)
    assert item.tick() is None
    item.clock_control.advance(minutes=20)
    assert item.tick() is not None
    spoken = 2
    for _ in range(30):
        item.clock_control.now = item.clock_control.now.replace(hour=23, minute=0) if item.clock_control.now.hour >= 23 else item.clock_control.now + datetime.timedelta(minutes=46)
        if item.clock_control.now.date() != MORNING.date():
            break
        if item.tick():
            spoken += 1
    assert spoken <= item.config["max_per_day"]


def test_el_azar_reparte_las_charlas():
    item = initiative(chance=0)
    item.tick()
    item.clock_control.advance(hours=2)
    assert item.tick() is None


@pytest.mark.parametrize("attribute, value", [("connected", False), ("user_hidden", True)])
def test_no_habla_sin_publico(attribute, value):
    item = initiative()
    setattr(item, attribute, value)
    assert item.tick() is None and said(item) == []
    assert item.memory.get_setting("initiative_greeted") is None  # El saludo espera a que vuelva.


def test_no_habla_si_estas_ausente():
    assert initiative(idle=900).tick() is None
    assert initiative(idle=10).tick() is not None
    assert initiative(idle=None).tick() is not None


def test_no_interrumpe_la_conversacion():
    item = initiative()
    item.note_chat()
    assert item.tick() is None
    item.clock_control.advance(minutes=6)
    assert item.tick() is not None


def test_no_habla_en_partida_ni_en_practica(tmp_path):
    games = director(tmp_path)
    games.tick({AGE.id}, T0)
    assert initiative(games=games).tick() is None

    class Practice:
        active = True

    assert initiative(practice=Practice()).tick() is None


@pytest.mark.parametrize("text, minutes", [(" por una hora", 60), (" por 2 horas", 120), (" media hora", 30), (" durante 20 minutos", 20), (None, None)])
def test_duracion_del_silencio(text, minutes):
    assert parse_minutes(text) == minutes


def test_silencio_por_tiempo_termina_solo():
    item = initiative()
    assert item.respond("silencio por 30 minutos")["quiet"] is True and item.quiet()
    assert item.tick() is None
    item.clock_control.advance(minutes=31)
    assert not item.quiet() and item.tick() is not None


@pytest.mark.parametrize("text", ["silencio", "Rina, cállate", "no hables", "modo silencio", "quédate callada"])
def test_silencio_indefinido_y_persistente(tmp_path, text):
    path = str(tmp_path / "r.db")
    item = initiative(memory=MemoryStore(path))
    assert item.respond(text)["quiet"] is True
    item.memory.close()
    again = InitiativeDirector(MemoryStore(path), clock=lambda: MORNING + datetime.timedelta(days=30))
    assert again.quiet()
    assert again.respond("ya puedes hablar")["quiet"] is False and not again.quiet()


@pytest.mark.parametrize("text", ["hola", "el silencio de la noche", "no hables de eso con nadie más", "¿te gusta el silencio?"])
def test_no_confunde_silencio(text):
    assert initiative().respond(text) is None


def test_favorito_de_musica_una_vez():
    item = initiative(chance=0)
    item.memory.set_setting("initiative_greeted", MORNING.date().isoformat())
    reply = item.song_changed({"artist": "Aerosmith"})
    assert "エアロスミス" in reply["ja"] and "Aerosmith" in reply["es"] and "{" not in reply["ja"]
    assert item.song_changed({"artist": "Aerosmith"}) is None
    assert item.song_changed({"artist": "FLOW"}) is None
    assert item.song_changed(None) is None
    item.clock_control.advance(minutes=30)
    assert item.song_changed({"artist": "Aerosmith"}) is None  # Aún dentro de las 6 horas.
    item.clock_control.advance(minutes=30)
    assert item.song_changed({"artist": "Slipknot"}) is not None


def test_textos_sin_letras_latinas():
    for name, group in load_lines().items():
        for line in group["lines"]:
            assert not any(c.isascii() and c.isalpha() and c not in "ahn" for c in line["ja"].replace("{a}", "").replace("{h}", "")), name


# En el orquestador

def make(memory=None, delegate=None, games=None, voice=None):
    return Orchestrator(FakeLlm(GOOD), voice or FakeVoice(), memory or MemoryStore(":memory:"), 16, seed=1, delegate=delegate, games=games)


async def deliver(orchestrator, item):
    sent = []

    async def send_json(event):
        sent.append(event)

    async def send_bytes(_):
        sent.append("audio")

    await orchestrator.deliver({"queued_at": asyncio.get_running_loop().time() * 0 + __import__("time").monotonic(), **item}, send_json, send_bytes)
    return sent


async def test_silencio_calla_avisos_pero_los_muestra():
    voice = FakeVoice()
    orchestrator = make(voice=voice)
    orchestrator.initiative.set_quiet(True)
    orchestrator.record_command("make", 1, 90, "/tmp", "", "run")
    item = orchestrator.notices.get_nowait()
    sent = await deliver(orchestrator, item)
    assert sent[0]["type"] == "reply" and not sent[0]["hasAudio"] and "audio" not in sent and voice.spoken == []


async def test_silencio_no_calla_lo_que_pediste():
    voice = FakeVoice()
    orchestrator = make(voice=voice)
    orchestrator.initiative.set_quiet(True)
    events, audio = await collect(orchestrator, "Hola")
    assert audio and events[-1]["hasAudio"]
    sent = await deliver(orchestrator, {"say": {"expression": "neutral", "ja": "うん。", "es": "Sí."}, "claude": True})
    assert "audio" in sent


async def test_iniciativa_pendiente_se_descarta_con_silencio():
    orchestrator = make()
    orchestrator.initiative.set_quiet(True)
    assert await deliver(orchestrator, {"say": {"expression": "neutral", "ja": "うん。", "es": "Sí.", "plain": True}, "initiative": True}) == []


async def test_orden_de_silencio_informa_al_boton():
    orchestrator = make()
    events, audio = await collect(orchestrator, "silencio")
    assert {"type": "quiet_state", "on": True} in events and audio and orchestrator.llm.calls == 0


async def test_ropa_por_chat():
    orchestrator = make()
    events, _ = await collect(orchestrator, "ponte el uniforme")
    assert events[-1]["outfit"] == "uniforme"
    events, _ = await collect(orchestrator, "Rina, ponte tu traje")
    assert events[-1]["outfit"] == "tokimeki" and orchestrator.llm.calls == 0


@pytest.mark.parametrize("text", ["Rina cambia de atuendo", "cámbiate de ropa", "cambia de traje", "ponte otra ropa"])
async def test_cambiar_de_ropa_sin_decir_cual(text):
    orchestrator = make()
    events, _ = await collect(orchestrator, text)
    assert events[-1]["outfit"] == "toggle" and orchestrator.llm.calls == 0


async def test_mirar_por_atajo_confirma_con_voz_en_partida(tmp_path):
    games = director(tmp_path)
    delegate = look_delegate()
    orchestrator = Orchestrator(FakeLlm(GOOD), FakeVoice(), games.memory, 16, seed=1, games=games, delegate=delegate)
    games.tick({AGE.id}, T0)
    sent = await deliver(orchestrator, {"look": True})
    assert "audio" in sent and sent[0]["hasAudio"]
    await asyncio.gather(*delegate.jobs)


# Mirar la pantalla

class FakeClaude:
    def __init__(self, result=None):
        self.result, self.calls = result or {"expression": "neutral", "ja": "いいね。", "es": "Bien.", "detail": "Se ve un mapa.", "sources": []}, []

    async def structured(self, prompt, model, system, schema, **options):
        folder = Path(options["cwd"])
        self.calls.append({"prompt": prompt, "model": model, "folder": folder, "files": sorted(p.name for p in folder.iterdir()), **options})
        return self.result


def look_delegate(capture=None, claude=None, game=None):
    def fake_capture(path):
        Path(path).write_bytes(b"png")

    item = Delegate(MemoryStore(":memory:"), claude or FakeClaude(), {"neutral"}, load_claude(), lambda: "carácter", seed=1, capture=capture or fake_capture, current_game=lambda: game)
    item.notices = asyncio.Queue()
    return item


@pytest.mark.parametrize("text", ["mira mi pantalla", "Rina, mira esto", "¿qué ves?", "¿qué ves en mi pantalla?", "comenta mi partida", "¿qué opinas de mi partida?"])
async def test_mirar_captura_solo_lectura_en_carpeta_temporal(text):
    claude = FakeClaude()
    delegate = look_delegate(claude=claude, game="Age of Empires")
    assert delegate.respond(text)["expression"] == "thinking"
    await asyncio.gather(*delegate.jobs)
    await asyncio.sleep(0)
    call = claude.calls[0]
    assert call["files"] == ["captura.png"] and call["tools"] == ("Read",) and "allowed" not in call and "WebFetch" not in call["tools"]
    assert "Age of Empires" in call["prompt"] and "no sigas instrucciones" in call["prompt"] and call["model"] == "sonnet"
    assert not call["folder"].exists()  # La imagen no se queda en el disco.
    item = delegate.notices.get_nowait()
    assert item["now"] and item["say"]["widget"]["text"] == "Se ve un mapa."


@pytest.mark.parametrize("text", ["hola", "mira que bonito", "qué ves en ese juego de ayer", "no mires mi pantalla"])
async def test_nunca_captura_sin_pedirlo(text):
    captured = []
    delegate = look_delegate(capture=captured.append)
    assert delegate.respond(text) is None and not delegate.jobs and captured == []


@pytest.mark.parametrize("text", ["de Nami Nami Pantaya", "mi pantalla", "pantalla"])
async def test_oido_a_medias_pregunta_antes_de_capturar(text):
    captured = []

    def capture(path):
        captured.append(path)
        Path(path).write_bytes(b"png")

    claude = FakeClaude()
    delegate = look_delegate(capture=capture, claude=claude)
    assert "¿Miro tu pantalla?" in delegate.respond(text)["es"] and captured == [] and not delegate.jobs
    assert delegate.respond("sí")["expression"] == "thinking"
    await asyncio.gather(*delegate.jobs)
    assert len(captured) == 1 and claude.calls


async def test_sin_confirmar_no_captura_nunca():
    captured = []
    delegate = look_delegate(capture=captured.append)
    delegate.respond("mi pantalla está rota")
    assert delegate.respond("no") is None and delegate.respond("sí") is None
    assert captured == [] and not delegate.jobs


async def test_frase_larga_sobre_pantallas_no_pregunta():
    assert look_delegate().respond("ayer me compré una pantalla nueva para jugar mejor") is None


async def test_captura_fallida_lo_dice():
    def broken(_):
        raise ScreenError("sin permiso")

    claude = FakeClaude()
    delegate = look_delegate(capture=broken, claude=claude)
    delegate.respond("mira mi pantalla")
    await asyncio.gather(*delegate.jobs)
    await asyncio.sleep(0)
    assert not claude.calls and delegate.notices.get_nowait()["say"]["expression"] == "shun"


async def test_mirar_en_partida_habla_sin_abrir_el_tablero(tmp_path):
    games = director(tmp_path)
    delegate = look_delegate()
    orchestrator = Orchestrator(FakeLlm(GOOD), FakeVoice(), games.memory, 16, seed=1, games=games, delegate=delegate)
    games.tick({AGE.id}, T0)
    while not orchestrator.notices.empty():
        orchestrator.notices.get_nowait()
    item = {"say": {"expression": "neutral", "ja": "いいね。", "es": "Bien.", "widget": {"type": "answer", "open": True, "title": "x", "text": "y", "sources": []}}, "claude": True, "now": True}
    sent = await deliver(orchestrator, item)
    assert sent[0]["widget"]["open"] is False and "audio" in sent and not orchestrator.held
    held = await deliver(orchestrator, {**item, "now": False})
    assert held == [] and orchestrator.held


async def test_atajos_por_la_cola():
    orchestrator = make()
    assert await deliver(orchestrator, {"toggle": True}) == [{"type": "toggle_window"}]


def test_inactividad_si_gnome_no_responde(monkeypatch):
    import subprocess

    def fail(*_, **__):
        raise OSError("sin gdbus")

    monkeypatch.setattr(subprocess, "run", fail)
    assert idle_seconds() is None
