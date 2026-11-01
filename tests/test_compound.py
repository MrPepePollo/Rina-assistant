"""Varias órdenes en una frase, con la cadena real de directores y sin servicios externos."""
import pytest

from core.apps import AppDirector
from core.compound import merge_replies, split_orders
from core.orchestrator import Orchestrator
from memory.store import MemoryStore
from test_apps import FakeBot, FakeDiscord
from test_backend import FakeLlm, FakeVoice, GOOD, collect
from test_music import FakePear, director


@pytest.mark.parametrize("text, parts", [
    ("Pausa y sal del canal", ["Pausa", "sal del canal"]),
    ("Pausa y sal del canal.", ["Pausa", "sal del canal"]),
    ("pausa, y luego sal del canal", ["pausa", "sal del canal"]),
    ("pausa y después sal del canal", ["pausa", "sal del canal"]),
    ("primero pausa y luego sal del canal", ["pausa", "sal del canal"]),
    ("Rina, pausa y sal del canal", ["pausa", "sal del canal"]),
    ("¿Puedes pausar y salir del canal?", ["pausar", "salir del canal"]),
    ("pausa por favor y sal del canal por favor", ["pausa", "sal del canal"]),
    ("entra al canal y dale play a la canción", ["entra al canal", "dale play a la canción"]),
    ("sal del canal y cierra discord", ["sal del canal", "cierra discord"]),
    ("pausa, sal del canal y cierra discord", ["pausa", "sal del canal", "cierra discord"]),
    ("sube el volumen y salta esta canción", ["sube el volumen", "salta esta canción"]),
    ("pausa e inicia discord", ["pausa", "inicia discord"]),
])
def test_separa_las_ordenes(text, parts):
    assert split_orders(text) == parts


@pytest.mark.parametrize("text", [
    "sal del canal", "pausa", "pon Simon y Garfunkel", "pon sal y pimienta", "abre age y bg3", "apunta sal y pimienta", "apunta comprar pan y pon música",
    "pon música para estudiar y relajarme", "¿cómo pauso y salgo del canal?", "no pauses y sal del canal", "pausa y cuéntame un chiste", "me gustó la canción y el canal",
    "busca mongoles y vikingos", "¿qué partidos hay hoy y mañana?", "cómo va Brighton y Arsenal", "", "y", "pausa y", "sal después", "avísame cuando salga GTA 6 y pon música",
])
def test_no_separa_lo_que_no_son_varias_ordenes(text):
    assert split_orders(text) is None


def test_une_las_respuestas_sin_perder_datos():
    merged = merge_replies([
        {"expression": "neutral", "ja": "一。", "es": "Uno.", "widget": {"type": "song"}},
        {"expression": "shun", "ja": "二。", "es": "Dos.", "widget": None},
    ])
    assert merged == {"expression": "shun", "ja": "一。二。", "es": "Uno. Dos.", "widget": {"type": "song"}}


def rina(tmp_path, pear=None, bot=None, discord=None, llm=None):
    memory = MemoryStore(":memory:")
    pear = pear or FakePear()
    orchestrator = Orchestrator(llm or FakeLlm(GOOD), FakeVoice(), memory, 16, seed=1, music=director(tmp_path, pear, memory))
    orchestrator.apps = AppDirector(seed=1, bot=bot, launcher=(discord or FakeDiscord()).launch, running=lambda: (discord or FakeDiscord()).pids, stopper=(discord or FakeDiscord()).stop, close_wait=0, open_check=0)
    return orchestrator


def asked(pear, path):
    return [call for call in pear.calls if call[1] == path]


async def spoken(orchestrator, text):
    events, audio = await collect(orchestrator, text)
    replies = [event for event in events if event["type"] == "reply"]
    assert len(replies) == 1 and len(audio) == 1  # Una sola respuesta: una frase no corta a la otra.
    return replies[0]


@pytest.mark.parametrize("text", ["Pausa y sal del canal", "pausa, luego sal del canal", "¿Puedes pausar y salir del canal?"])
async def test_el_caso_que_vio_sebas_ejecuta_las_dos(tmp_path, text):
    pear, bot, llm = FakePear(), FakeBot(broadcasting=True), FakeLlm(GOOD)
    reply = await spoken(rina(tmp_path, pear, bot, llm=llm), text)
    assert asked(pear, "/api/v1/pause") and bot.left == 1 and bot.farewell and "Salí del canal" in reply["es"] and llm.calls == 0


async def test_las_ejecuta_en_el_orden_dicho(tmp_path):
    seen = []
    pear, bot = FakePear(), FakeBot()
    orchestrator = rina(tmp_path, pear, bot)
    original_join, original_pause = bot.join, orchestrator.music.client.pause

    async def join():
        seen.append("entrar")
        return await original_join()

    async def pause():
        seen.append("pausar")
        await original_pause()

    bot.join, orchestrator.music.client.pause = join, pause
    await spoken(orchestrator, "entra al canal y pausa")
    assert seen == ["entrar", "pausar"]


async def test_la_que_no_reconoce_lo_dice_y_la_otra_se_ejecuta(tmp_path):
    pear, llm = FakePear(), FakeLlm(GOOD)
    reply = await spoken(rina(tmp_path, pear, llm=llm), "pausa y cierra steam")
    assert asked(pear, "/api/v1/pause") and "No entendí «cierra steam»" in reply["es"] and llm.calls == 0


async def test_si_una_falla_lo_dice_y_sigue_con_la_otra(tmp_path):
    pear, bot = FakePear(down=True), FakeBot(broadcasting=True)
    reply = await spoken(rina(tmp_path, pear, bot), "pausa y sal del canal")
    assert bot.left == 1 and "Salí del canal" in reply["es"] and len(reply["es"]) > len("Salí del canal.")


async def test_cerrar_discord_solo_si_se_pide_de_verdad(tmp_path):
    discord = FakeDiscord([41])
    bot = FakeBot(broadcasting=True)
    await spoken(rina(tmp_path, bot=bot, discord=discord), "sal del canal y pausa")
    assert bot.left == 1 and discord.stopped == []


async def test_una_sola_orden_sigue_igual(tmp_path):
    pear, llm = FakePear(), FakeLlm(GOOD)
    await spoken(rina(tmp_path, pear, llm=llm), "pausa")
    assert len(asked(pear, "/api/v1/pause")) == 1 and llm.calls == 0


async def test_conversacion_con_y_sigue_yendo_al_modelo(tmp_path):
    llm = FakeLlm(GOOD)
    await spoken(rina(tmp_path, llm=llm), "me gusta el rock y el metal")
    assert llm.calls == 1


async def test_en_la_practica_no_separa_nada(tmp_path):
    pear = FakePear()
    orchestrator = rina(tmp_path, pear)
    orchestrator.memory.set_setting("practice", "on")
    await collect(orchestrator, "pausa y sal del canal")
    assert not asked(pear, "/api/v1/pause")
