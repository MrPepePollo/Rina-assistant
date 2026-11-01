"""Órdenes de Discord sin abrir ni cerrar nada de verdad."""
import signal
from types import SimpleNamespace

import pytest

from core.apps import AppDirector
from core.orchestrator import Orchestrator
from memory.store import MemoryStore
from test_backend import FakeLlm, FakeVoice, GOOD, collect
from tools import apps


class FakeProcess:
    def __init__(self, code=None):
        self.code = code

    def poll(self):
        return self.code


class FakeDiscord:
    def __init__(self, pids=(), code=None, closes=True, error=None):
        self.pids, self.code, self.closes, self.error = list(pids), code, closes, error
        self.launched, self.stopped = 0, []

    def launch(self):
        if self.error:
            raise self.error
        self.launched += 1
        return FakeProcess(self.code)

    def stop(self, pids):
        self.stopped.append(pids)
        if self.closes:
            self.pids = []

    def director(self):
        return AppDirector(seed=1, launcher=self.launch, running=lambda: self.pids, stopper=self.stop, close_wait=0, open_check=0)


@pytest.mark.parametrize("text", [
    "abre discord", "Abre Discord.", "abreme discord", "ábreme Discord", "abre el discord", "Rina, abre Discord por favor", "abrediscord",
    "puedes abrir discord?", "¿Podrías abrir Discord?", "inicia discord", "lanza discord", "abre discor", "abre dis cord", "abre discort", "abre díscord",
])
async def test_abrir(text):
    discord = FakeDiscord()
    reply = await discord.director().respond(text)
    assert discord.launched == 1 and "Discord" in reply["es"] and "ディスコード" in reply["ja"]


@pytest.mark.parametrize("text", [
    "cierra discord", "Cierra Discord.", "ciérrame discord", "cierre discord", "cierra el discord", "cierradiscord", "Rina, cierra Discord",
    "puedes cerrar discord?", "apaga discord", "cierra discor",
])
async def test_cerrar(text):
    discord = FakeDiscord([41])
    reply = await discord.director().respond(text)
    assert discord.stopped == [[41]] and reply["es"].lower().count("discord") == 1 and "No pude" not in reply["es"]


@pytest.mark.parametrize("text", [
    "no abras discord", "no cierres discord", "¿cómo abro discord?", "¿discord tiene api?", "¿qué es discord?", "¿por qué se cerró discord?", "me gusta discord",
    "abre discord y cierra steam", "abre el tablero", "cierra el tablero", "abre age", "sabes si puedes abrir discord",
    "ayer un amigo me dijo por discord que abre una tienda nueva en mi barrio",
])
async def test_no_es_una_orden(text):
    discord = FakeDiscord([41])
    assert await discord.director().respond(text) is None
    assert discord.launched == 0 and discord.stopped == []


class FakeBot:
    def __init__(self, error=None, broadcasting=False):
        self.error, self.broadcasting = error, broadcasting
        self.joined = self.left = 0

    async def join(self):
        if self.error:
            raise self.error
        self.joined += 1
        self.broadcasting = True
        return SimpleNamespace(channel=SimpleNamespace(name="Sala"))

    async def leave(self, farewell=False):
        self.left += 1
        self.farewell = farewell
        self.broadcasting = False


def with_bot(discord, bot):
    director = discord.director()
    director.bot = bot
    return director


@pytest.mark.parametrize("text", ["entra al canal", "Rina, entra al canal", "únete al canal", "métete a la llamada", "conéctate a discord", "entra a discord", "pon música en el canal", "transmite"])
async def test_el_bot_entra_sin_tocar_la_app(text):
    discord, bot = FakeDiscord([41]), FakeBot()
    reply = await with_bot(discord, bot).respond(text)
    assert bot.joined == 1 and "Sala" in reply["es"] and discord.launched == 0 and discord.stopped == []


@pytest.mark.parametrize("text", ["sal del canal", "Rina, sal del canal", "sal de discord", "sal de la llamada", "salte del canal", "desconéctate del canal", "deja el canal", "deja de transmitir"])
async def test_el_bot_sale_y_nunca_cierra_la_app(text):
    discord, bot = FakeDiscord([41]), FakeBot(broadcasting=True)
    assert "Salí" in (await with_bot(discord, bot).respond(text))["es"]
    assert bot.left == 1 and bot.farewell and discord.stopped == []  # Sebas puede estar en una llamada.


@pytest.mark.parametrize("text", ["¿qué canal es ese?", "no entres al canal", "cambia de canal de youtube", "me gusta esa sala", "¿cómo entra uno al canal?"])
async def test_mencionar_el_canal_no_mueve_al_bot(text):
    bot = FakeBot()
    assert await with_bot(FakeDiscord(), bot).respond(text) is None
    assert bot.joined == 0


async def test_el_bot_no_finge():
    assert "ya estoy" in (await with_bot(FakeDiscord(), FakeBot(broadcasting=True)).respond("entra al canal"))["es"].lower()
    assert "No pude entrar" in (await with_bot(FakeDiscord(), FakeBot(error=OSError())).respond("entra al canal"))["es"]
    assert "No estoy" in (await with_bot(FakeDiscord(), FakeBot()).respond("sal del canal"))["es"]
    assert "no está configurado" in (await FakeDiscord().director().respond("entra al canal"))["es"]


async def test_ya_abierto_lo_trae_al_frente():
    discord = FakeDiscord([41])
    reply = await discord.director().respond("abre discord")
    assert discord.launched == 1 and "ya estaba abierto" in reply["es"]


async def test_cerrar_sin_abrir_no_toca_nada():
    discord = FakeDiscord()
    assert "no estaba abierto" in (await discord.director().respond("cierra discord"))["es"]
    assert discord.stopped == []


async def test_no_finge_si_no_se_cierra():
    discord = FakeDiscord([41], closes=False)
    assert "No pude cerrar" in (await discord.director().respond("cierra discord"))["es"]


@pytest.mark.parametrize("failing", [{"error": FileNotFoundError()}, {"code": 2}])
async def test_no_finge_si_no_se_abre(failing):
    assert "No pude abrir" in (await FakeDiscord(**failing).director().respond("abre discord"))["es"]


def write_process(proc, pid, comm, cmdline):
    folder = proc / str(pid)
    folder.mkdir()
    (folder / "comm").write_text(comm + "\n")
    (folder / "cmdline").write_bytes(cmdline)


def test_solo_encuentra_el_proceso_principal_de_discord(tmp_path):
    write_process(tmp_path, 10, "Discord", b"/home/s/.config/discord/app-1/Discord\x00")
    write_process(tmp_path, 11, "Discord", b"/home/s/.config/discord/app-1/Discord\x00--type=renderer\x00")
    write_process(tmp_path, 12, "zsh", b"zsh\x00")
    write_process(tmp_path, 13, "nvim", b"nvim\x00discord.txt\x00")
    write_process(tmp_path, 14, "discord-rpc", b"discord-rpc\x00")
    (tmp_path / "version").write_text("no es un proceso")
    (tmp_path / "20").mkdir()  # Terminó mientras se leía.
    assert apps.discord_pids(tmp_path) == [10]


def test_cerrar_pide_terminar_y_tolera_el_que_ya_no_esta(monkeypatch):
    sent = []

    def kill(pid, sig):
        sent.append((pid, sig))
        if pid == 2:
            raise ProcessLookupError

    monkeypatch.setattr(apps.os, "kill", kill)
    apps.stop_discord([1, 2, 3])
    assert sent == [(1, signal.SIGTERM), (2, signal.SIGTERM), (3, signal.SIGTERM)]


async def test_la_orden_no_pasa_por_el_modelo_ni_por_los_juegos():
    discord = FakeDiscord()
    llm = FakeLlm(GOOD)
    orchestrator = Orchestrator(llm, FakeVoice(), MemoryStore(":memory:"), 16, seed=1)
    orchestrator.apps = discord.director()
    events, _ = await collect(orchestrator, "Rina, abre Discord")
    reply = next(event for event in events if event["type"] == "reply")
    assert discord.launched == 1 and "Discord" in reply["es"] and llm.calls == 0
