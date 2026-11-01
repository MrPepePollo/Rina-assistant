"""Bot de música sin Discord, sin PipeWire y sin Pear reales."""
import asyncio
import audioop
import datetime
import io
import json
import re
import wave
from pathlib import Path
from types import SimpleNamespace


import pytest

import discord
from discord import app_commands

from core.music import MusicDirector
from discord_bot.bot import PearSource, RinaBot, bot_intents, load_config, load_token, register_commands
from discord_bot.desk import MusicDesk, parse_request, song_name
from discord_bot.voice_lines import JOIN_LEAD_FRAMES, ChannelLines, VoiceMixer, to_discord_pcm
from memory.store import MemoryStore
from tools.music import PearUnavailable
from tools.pear_audio import FRAME_BYTES, RECORDER_NAME, SILENCE, FrameBuffer, is_pear_process, missing_links

PEAR, RINA = 100, 200
GUILD, CHANNEL = 1, 2


def node(item_id, name, media_class=None, pid=None):
    props = {"node.name": name}
    if media_class:
        props["media.class"] = media_class
    if pid:
        props["application.process.id"] = pid
    return {"id": item_id, "type": "PipeWire:Interface:Node", "info": {"props": props}}


def port(item_id, node_id, direction, channel):
    return {"id": item_id, "type": "PipeWire:Interface:Port", "info": {"direction": direction, "props": {"node.id": node_id, "audio.channel": channel}}}


def link(output, recorder_input):
    return {"id": 999, "type": "PipeWire:Interface:Link", "info": {"output-port-id": output, "input-port-id": recorder_input}}


def graph():
    return [
        node(1, "Chromium", "Stream/Output/Audio", PEAR), port(11, 1, "output", "FL"), port(12, 1, "output", "FR"),
        node(2, "Chromium", "Stream/Output/Audio", RINA), port(21, 2, "output", "FL"), port(22, 2, "output", "FR"),
        node(3, "alsa_output", "Audio/Sink"), port(31, 3, "input", "FL"), port(32, 3, "input", "FR"), port(33, 3, "output", "FL"),
        node(4, RECORDER_NAME, "Stream/Input/Audio"), port(41, 4, "input", "FL"), port(42, 4, "input", "FR"),
    ]


def only_pear(pid):
    return pid == PEAR


def test_enlaza_solo_a_pear():
    assert missing_links(graph(), only_pear) == [(11, 41), (12, 42)]


def test_no_repite_un_enlace():
    assert missing_links([*graph(), link(11, 41)], only_pear) == [(12, 42)]


def test_sin_grabador_o_sin_musica_no_enlaza():
    assert missing_links([item for item in graph() if item["id"] not in (4, 41, 42)], only_pear) == []
    assert missing_links(graph(), lambda pid: False) == []


def test_no_captura_el_monitor_del_sistema():
    pairs = missing_links(graph(), lambda pid: True)
    assert {output for output, _ in pairs} == {11, 12, 21, 22}  # Ni con todos «Pear»: el sink nunca es origen.


def write_process(proc, pid, parent, cmdline):
    folder = proc / str(pid)
    folder.mkdir()
    (folder / "cmdline").write_bytes(cmdline)
    (folder / "stat").write_text(f"{pid} (electron) S {parent} 0 0")


def test_distingue_a_pear_por_su_arbol_de_procesos(tmp_path):
    write_process(tmp_path, 10, 1, b"/usr/lib/electron42/electron\x00/usr/lib/pear-desktop/app.asar\x00")
    write_process(tmp_path, 11, 10, b"/usr/lib/electron42/electron\x00--type=utility\x00")
    write_process(tmp_path, 20, 1, b"/home/s/.config/discord/app-1/Discord\x00")
    write_process(tmp_path, 21, 20, b"/home/s/.config/discord/app-1/Discord\x00--type=utility\x00")
    assert is_pear_process(11, tmp_path) and not is_pear_process(21, tmp_path)
    assert not is_pear_process(0, tmp_path) and not is_pear_process(404, tmp_path)


def frame(value):
    return bytes([value]) * FRAME_BYTES


def test_el_colchon_espera_y_nunca_devuelve_vacio():
    buffer = FrameBuffer(start=2, limit=5)
    assert buffer.pop() == SILENCE  # Vacío: Discord terminaría la transmisión con un fotograma vacío.
    buffer.push(frame(1))
    assert buffer.pop() == SILENCE
    buffer.push(frame(2))
    assert buffer.pop() == frame(1) and buffer.pop() == frame(2)
    assert buffer.pop() == SILENCE
    buffer.push(frame(3))
    assert buffer.pop() == SILENCE  # Tras vaciarse, vuelve a llenarse antes de seguir.


def test_el_colchon_descarta_lo_mas_viejo():
    buffer = FrameBuffer(start=1, limit=2)
    for value in (1, 2, 3):
        buffer.push(frame(value))
    assert buffer.pop() == frame(2)


class FakeCapture:
    def __init__(self):
        self.started = self.stopped = 0

    def start(self):
        self.started += 1

    def read(self):
        return SILENCE

    def stop(self):
        self.stopped += 1


def test_la_fuente_entrega_pcm_y_detiene_la_captura():
    capture = FakeCapture()
    source = PearSource(capture)
    assert source.read() == SILENCE and not source.is_opus()
    source.cleanup()
    assert capture.stopped == 1


def test_no_pide_leer_mensajes():
    intents = bot_intents()
    assert intents.guilds and intents.voice_states
    assert not intents.message_content and not intents.guild_messages and not intents.members and not intents.presences


def test_token_ausente_o_vacio_no_arranca_nada(tmp_path):
    assert load_token(tmp_path / "no-existe") is None
    empty = tmp_path / "vacio"
    empty.write_text("\n")
    assert load_token(empty) is None
    good = tmp_path / "token"
    good.write_text("abc\n")
    assert load_token(good) == "abc"


def test_configuracion_real_es_valida():
    config = load_config()
    assert isinstance(config["guild_id"], int) and isinstance(config["voice_channel_id"], int) and config["volume"] > 0


class FakeGuild:
    def __init__(self, guild_id):
        self.id, self.left = guild_id, 0

    async def leave(self):
        self.left += 1


async def test_se_sale_de_cualquier_otro_servidor():
    bot = RinaBot({"guild_id": GUILD, "voice_channel_id": CHANNEL, "volume": 1})
    mine, other = FakeGuild(GUILD), FakeGuild(99)
    await bot.on_guild_join(mine)
    await bot.on_guild_join(other)
    assert mine.left == 0 and other.left == 1
    await bot.close()


class FakeVoice:
    def __init__(self):
        self.played, self.disconnected = [], 0

    def is_connected(self):
        return not self.disconnected

    def play(self, source):
        self.played.append(source)

    async def disconnect(self):
        self.disconnected += 1


class FakeChannel:
    def __init__(self, guild_id):
        self.guild = FakeGuild(guild_id)
        self.voice = FakeVoice()
        self.connects = 0
        self.members = []

    async def connect(self):
        self.connects += 1
        self.voice.channel = self
        return self.voice


def make_bot(channel, captures):
    def factory():
        captures.append(FakeCapture())
        return captures[-1]

    bot = RinaBot({"guild_id": GUILD, "voice_channel_id": CHANNEL, "volume": 2.0}, capture_factory=factory)
    bot.get_channel = lambda channel_id: channel
    bot.is_ready = lambda: True
    return bot


async def test_entrar_transmite_una_vez_y_salir_desconecta():
    channel, captures = FakeChannel(GUILD), []
    bot = make_bot(channel, captures)
    await bot.join()
    await bot.join()
    assert channel.connects == 1 and len(captures) == 1 and captures[0].started == 1
    assert channel.voice.played[0].music.volume == 2.0
    await bot.leave()
    assert channel.voice.disconnected == 1 and bot.voice is None
    await bot.close()


async def test_sin_conexion_no_intenta_entrar():
    channel, captures = FakeChannel(GUILD), []
    bot = make_bot(channel, captures)
    bot.is_ready = lambda: False
    with pytest.raises(discord.ClientException):
        await bot.join()
    assert channel.connects == 0 and captures == []
    await bot.close()


async def test_no_entra_a_un_canal_de_otro_servidor():
    channel, captures = FakeChannel(99), []
    bot = make_bot(channel, captures)
    with pytest.raises(ValueError):
        await bot.join()
    assert channel.connects == 0 and captures == []
    await bot.close()


# Peticiones

@pytest.mark.parametrize("text, expected", [
    ("Colors de FLOW", ("search", "Colors de FLOW")),
    ("https://music.youtube.com/watch?v=ecYqnhOrppc", ("video", "ecYqnhOrppc")),
    ("https://www.youtube.com/watch?v=ecYqnhOrppc&list=RDx&t=3", ("video", "ecYqnhOrppc")),
    ("https://youtu.be/ecYqnhOrppc?si=abc", ("video", "ecYqnhOrppc")),
    ("youtube.com/watch?v=ecYqnhOrppc", ("video", "ecYqnhOrppc")),
    ("https://music.youtube.com/playlist?list=PL123", ("playlist", None)),
    ("https://open.spotify.com/track/abc", ("other", None)),
    ("https://youtube.com.malo.example/watch?v=ecYqnhOrppc", ("other", None)),
    ("https://www.youtube.com/watch?v=corto", ("other", None)),
])
def test_entiende_nombres_y_enlaces(text, expected):
    assert parse_request(text) == expected


def item(video, selected=False, title=None):
    return {"videoId": video, "selected": selected, "title": title or f"T{video}", "artist": "A"}


VIDEO = {name: name * 11 for name in "abcdefgh"}


class FakePear:
    """Una cola como la de Pear: lo insertado va tras la actual, y aparece en la cola al instante."""

    def __init__(self, videos=("a", "b", "c"), current=0, paused=False, results=None, reachable=True, accepts=True):
        self.songs = [item(VIDEO[name], index == current) for index, name in enumerate(videos)]
        self.paused, self.results, self.reachable, self.accepts = paused, results or [], reachable, accepts
        self.calls = []

    def check(self):
        if not self.reachable:
            raise PearUnavailable

    async def queue(self):
        self.check()
        return [dict(song) for song in self.songs]

    def _current(self):
        return next(index for index, song in enumerate(self.songs) if song["selected"])

    async def song(self):
        self.check()
        if not any(song["selected"] for song in self.songs):
            return None
        return {**self.songs[self._current()], "isPaused": self.paused, "elapsedSeconds": 61, "songDuration": 200}

    async def search(self, query):
        self.check()
        self.calls.append(("search", query))
        return self.results

    async def enqueue(self, video, next_up=False):
        self.calls.append(("enqueue", video, next_up))
        if self.accepts:
            self.songs.insert(self._current() + 1, item(video))

    async def move(self, index, to_index):
        self.calls.append(("move", index, to_index))
        self.songs.insert(to_index, self.songs.pop(index))

    async def play_now(self, video):
        self.calls.append(("play_now", video))
        self.songs = [item(video, True)]
        return True

    async def next(self):
        self.calls.append("next")
        index = self._current()
        self.songs[index]["selected"] = False
        self.songs[index + 1]["selected"] = True

    async def back(self):
        return self.songs[0]

    async def pause(self):
        self.calls.append("pause")

    async def play(self):
        self.calls.append("play")


def desk_for(pear):
    return MusicDesk(pear, tries=2, wait=0)


def order(pear):
    return [song["videoId"][0] for song in pear.songs]


async def test_buscar_por_nombre_la_pone_despues_de_la_actual():
    pear = FakePear(results=[{"videoId": VIDEO["d"], "title": "Colors", "artist": "FLOW"}])
    text = await desk_for(pear).play("colors")
    assert order(pear) == ["a", "d", "b", "c"] and "Colors" in text and "después de esta" in text


async def test_por_enlace_no_busca_y_usa_el_titulo_de_la_cola():
    pear = FakePear()
    text = await desk_for(pear).play(f"https://youtu.be/{VIDEO['d']}")
    assert order(pear) == ["a", "d", "b", "c"] and f"T{VIDEO['d']}" in text and not any(call[0] == "search" for call in pear.calls)


async def test_las_peticiones_suenan_por_orden_de_llegada():
    pear = FakePear()
    desk = desk_for(pear)
    await desk.play(f"https://youtu.be/{VIDEO['d']}")
    await desk.play(f"https://youtu.be/{VIDEO['e']}")
    text = await desk.play(f"https://youtu.be/{VIDEO['f']}")
    assert order(pear) == ["a", "d", "e", "f", "b", "c"] and "Puesto 3" in text


async def test_la_que_ya_sono_no_cuenta_para_el_orden():
    pear = FakePear()
    desk = desk_for(pear)
    await desk.play(f"https://youtu.be/{VIDEO['d']}")
    await pear.next()  # Ya suena «d».
    assert "después de esta" in await desk.play(f"https://youtu.be/{VIDEO['e']}")
    assert order(pear) == ["a", "d", "e", "b", "c"]


async def test_con_la_cola_vacia_suena_enseguida():
    pear = FakePear(videos=())
    assert "Ahora suena" in await desk_for(pear).play(f"https://youtu.be/{VIDEO['d']}")
    assert ("play_now", VIDEO["d"]) in pear.calls


async def test_avisa_si_pear_esta_en_pausa():
    assert "/sigue" in await desk_for(FakePear(paused=True)).play(f"https://youtu.be/{VIDEO['d']}")


async def test_no_finge_si_no_aparece_en_la_cola():
    pear = FakePear(accepts=False)
    assert "No pude añadirla" in await desk_for(pear).play(f"https://youtu.be/{VIDEO['d']}")
    assert VIDEO["d"] not in pear.songs


@pytest.mark.parametrize("results", [[], [{"videoId": VIDEO["d"], "title": "Otra cosa", "artist": "Nadie"}]])
async def test_busqueda_sin_parecido_no_toca_la_cola(results):
    pear = FakePear(results=results)
    assert "No encontré «slipknot»" in await desk_for(pear).play("slipknot")
    assert order(pear) == ["a", "b", "c"]


@pytest.mark.parametrize("text, expected", [("https://music.youtube.com/playlist?list=PL1", "listas"), ("https://open.spotify.com/track/x", "YouTube"), ("   ", "qué canción")])
async def test_lo_que_no_acepta_lo_dice(text, expected):
    pear = FakePear()
    assert expected in await desk_for(pear).play(text)
    assert order(pear) == ["a", "b", "c"]


def test_un_titulo_no_puede_avisar_a_nadie():
    name = song_name({"title": "@everyone *hola*", "artist": "<@123456789012345678>"})
    assert "@everyone" not in name and "<@123456789012345678>" not in name and "\\*hola\\*" in name


async def test_skip_dice_lo_que_suena_ahora():
    pear = FakePear()
    assert f"T{VIDEO['b']}" in await desk_for(pear).skip()


async def test_ahora_oculta_un_tiempo_imposible():
    pear = FakePear()
    assert "`1:01 / 3:20`" in await desk_for(pear).now()
    async def broken():
        return {**pear.songs[0], "elapsedSeconds": 492, "songDuration": 219, "isPaused": True}
    pear.song = broken
    text = await desk_for(pear).now()
    assert "492" not in text and "8:12" not in text and "en pausa" in text


async def test_la_cola_muestra_las_primeras_y_marca_las_pedidas():
    pear = FakePear(videos=tuple("abcdefgh"))
    desk = desk_for(pear)
    desk.requested.add(VIDEO["b"])
    text = await desk.queue()
    assert text.count("\n") == 6 and "…y 2 más" in text and "pedida" in text.splitlines()[1] and "Ta" not in text.splitlines()[1]


async def test_sugerencias_solo_para_nombres():
    pear = FakePear(results=[{"videoId": VIDEO["d"], "title": "x", "artist": "y"}])
    desk = desk_for(pear)
    assert await desk.suggestions("co") == [] and await desk.suggestions("https://youtu.be/x") == []
    assert len(await desk.suggestions("colors")) == 1


# Comandos

class FakeInteraction:
    def __init__(self):
        self.deferred, self.sent = 0, []
        self.response = SimpleNamespace(defer=self._defer)
        self.followup = SimpleNamespace(send=self._send)

    async def _defer(self):
        self.deferred += 1

    async def _send(self, text):
        self.sent.append(text)


async def commands_for(pear):
    bot = RinaBot({"guild_id": GUILD, "voice_channel_id": CHANNEL, "volume": 1})
    guild = discord.Object(id=GUILD)
    register_commands(bot.tree, desk_for(pear), guild)
    return bot, guild


async def test_comandos_solo_en_tu_servidor():
    bot, guild = await commands_for(FakePear())
    assert {command.name for command in bot.tree.get_commands(guild=guild)} == {"play", "skip", "anterior", "pausa", "sigue", "ahora", "cola"}
    assert bot.tree.get_commands() == []
    await bot.close()


@pytest.mark.parametrize("name, call", [("pausa", "pause"), ("sigue", "play")])
async def test_comando_llega_a_pear_y_responde(name, call):
    pear = FakePear()
    bot, guild = await commands_for(pear)
    interaction = FakeInteraction()
    await bot.tree.get_command(name, guild=guild).callback(interaction)
    assert call in pear.calls and interaction.deferred == 1 and len(interaction.sent) == 1
    await bot.close()


async def test_play_por_comando_y_pear_cerrado():
    pear = FakePear()
    bot, guild = await commands_for(pear)
    interaction = FakeInteraction()
    await bot.tree.get_command("play", guild=guild).callback(interaction, f"https://youtu.be/{VIDEO['d']}")
    assert "En la cola" in interaction.sent[0]
    pear.reachable = False
    interaction = FakeInteraction()
    await bot.tree.get_command("play", guild=guild).callback(interaction, "colors")
    assert "Pear no está abierto" in interaction.sent[0]
    await bot.close()


async def test_autocompletar_da_enlaces_y_no_falla_sin_pear():
    pear = FakePear(results=[{"videoId": VIDEO["d"], "title": "Colors " * 30, "artist": "FLOW"}])
    bot, guild = await commands_for(pear)
    play = bot.tree.get_command("play", guild=guild)
    choices = await play._params["cancion"].autocomplete(FakeInteraction(), "colors")
    assert len(choices[0].name) == 100 and choices[0].value.endswith(VIDEO["d"]) and isinstance(choices[0], app_commands.Choice)
    pear.reachable = False
    assert await play._params["cancion"].autocomplete(FakeInteraction(), "colors") == []
    await bot.close()


# Vida del bot

async def test_sale_solo_si_el_canal_queda_vacio():
    channel, captures = FakeChannel(GUILD), []
    bot = make_bot(channel, captures)
    await bot.join()
    bot.empty_watch.cancel()
    channel.members = [SimpleNamespace(bot=True)]
    await bot._leave_when_empty(check=0, limit=0)
    assert channel.voice.disconnected == 1 and not bot.broadcasting
    await bot.close()


async def test_con_alguien_en_el_canal_se_queda():
    channel, captures = FakeChannel(GUILD), []
    bot = make_bot(channel, captures)
    await bot.join()
    bot.empty_watch.cancel()
    channel.members = [SimpleNamespace(bot=False)]
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(bot._leave_when_empty(check=0, limit=0), 0.05)
    assert bot.broadcasting
    await bot.close()


def test_mientras_transmite_no_cuenta_en_tus_estadisticas():
    music = MusicDirector(MemoryStore(":memory:"), seed=1)
    assert music.logging_enabled()
    music.is_broadcasting = lambda: True
    assert not music.logging_enabled()


# Saludo y despedida

ROOT = Path(__file__).resolve().parents[1]


def tone(seconds=0.1, rate=24000, level=8000):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(level.to_bytes(2, "little", signed=True) * int(seconds * rate))
    return buffer.getvalue()


@pytest.mark.parametrize("hour, greeting, farewell", [
    (3, "起きてる|夜ふかし", "遅い|おやすみ"), (8, "おはよう|朝", "一日"), (15, "こんにちは|午後", "そろそろ"), (21, "こんばんは|今夜", "今夜"),
])
def test_frase_segun_la_hora_con_la_del_tablero(hour, greeting, farewell):
    lines = ChannelLines(seed=1)
    joined, left = lines.pick("join", hour), lines.pick("leave", hour)
    assert re.search(greeting, joined) and re.search(farewell, left)
    assert "璃奈ちゃんボード、" in joined and "璃奈ちゃんボード、" in left


def test_las_horas_limite():
    lines = ChannelLines(seed=1)
    assert re.search("起きてる|夜ふかし", lines.pick("join", 4)) and re.search("おはよう|朝", lines.pick("join", 5))
    assert re.search("おはよう|朝", lines.pick("join", 11)) and re.search("こんにちは|午後", lines.pick("join", 12))
    assert re.search("こんにちは|午後", lines.pick("join", 18)) and re.search("こんばんは|今夜", lines.pick("join", 19))


def test_el_banco_es_valido_y_no_nombra_a_sebas():
    groups = json.loads((ROOT / "persona" / "avisos_canal.json").read_text(encoding="utf-8"))
    calls = json.loads((ROOT / "config" / "board_calls.json").read_text(encoding="utf-8"))
    assert {f"{kind}_{slot}" for kind in ("join", "leave") for slot in ("morning", "afternoon", "evening", "late")} == set(groups)
    for data in groups.values():
        assert calls[data["expression"]]
        for line in data["lines"]:
            assert line["es"] and not re.search(r"[A-Za-z]", line["ja"]) and "セバス" not in line["ja"] and "Sebas" not in line["es"]


def test_no_repite_la_misma_frase_seguida():
    lines = ChannelLines(seed=3)
    first = [lines.pick("join", 21).split("璃奈ちゃんボード")[0] for _ in range(6)]
    assert all(one != two for one, two in zip(first, first[1:]))


def test_convierte_la_voz_al_formato_de_discord():
    pcm = to_discord_pcm(tone(seconds=0.1))
    assert abs(len(pcm) - 19200) < 16 and len(pcm) % 4 == 0  # 0,1 s a 48 kHz, estéreo y 16 bits.
    assert audioop.rms(pcm, 2) > 7000


class Steady:
    def __init__(self, level=1000):
        self.frame = level.to_bytes(2, "little", signed=True) * (FRAME_BYTES // 2)
        self.cleaned = 0

    def read(self):
        return self.frame

    def cleanup(self):
        self.cleaned += 1


def peak(frame):
    return audioop.max(frame, 2)


def test_la_musica_baja_mientras_habla_y_luego_vuelve():
    mixer = VoiceMixer(Steady(1000))
    assert peak(mixer.read()) == 1000
    mixer.say(bytes(FRAME_BYTES) * 30)
    levels = [peak(mixer.read()) for _ in range(30)]
    assert levels[0] > levels[-1] == 250 and all(one >= two for one, two in zip(levels, levels[1:]))
    assert mixer.drained
    after = [peak(mixer.read()) for _ in range(20)]
    assert after[-1] == 1000 and all(one <= two for one, two in zip(after, after[1:]))


def test_la_espera_inicial_no_baja_la_musica():
    mixer = VoiceMixer(Steady(1000))
    mixer.say(bytes(FRAME_BYTES), lead=3)
    assert [peak(mixer.read()) for _ in range(3)] == [1000] * 3 and not mixer.drained


def test_mezcla_voz_y_musica_y_rellena_el_ultimo_fotograma():
    mixer = VoiceMixer(Steady(0))
    mixer.say((5000).to_bytes(2, "little", signed=True) * 100)
    frame = mixer.read()
    assert len(frame) == FRAME_BYTES and peak(frame) == 5000 and frame[-2:] == b"\0\0" and mixer.drained


def test_limpiar_el_mezclador_detiene_la_captura():
    music = Steady()
    mixer = VoiceMixer(music)
    mixer.cleanup()
    assert music.cleaned == 1


def speaking_bot(channel, captures, speak, hour=21):
    bot = make_bot(channel, captures)
    bot.speak = speak
    bot.clock = lambda: datetime.datetime(2026, 11, 1, hour)
    return bot


async def test_saluda_al_entrar_tras_la_espera_del_cifrado():
    said = []

    def speak(text):
        said.append(text)
        return tone(), [], 0.1, {}

    channel, captures = FakeChannel(GUILD), []
    bot = speaking_bot(channel, captures, speak)
    await bot.join()
    assert re.search("こんばんは|今夜", said[0]) and "璃奈ちゃんボード、" in said[0]
    frames = list(bot.mixer.frames)
    assert frames[:JOIN_LEAD_FRAMES] == [None] * JOIN_LEAD_FRAMES and frames[JOIN_LEAD_FRAMES] is not None
    await bot.close()


async def test_se_despide_al_pedirselo_y_espera_a_terminar_de_hablar():
    said = []

    def speak(text):
        said.append(text)
        return tone(), [], 0.1, {}

    channel, captures = FakeChannel(GUILD), []
    bot = speaking_bot(channel, captures, speak)
    await bot.join()
    mixer = bot.mixer
    mixer.frames.clear()

    async def player():  # El hilo del reproductor, que aquí no existe.
        while True:
            await asyncio.sleep(0.001)
            if mixer.frames:
                mixer.frames.popleft()
            if channel.voice.disconnected:
                return

    running = asyncio.create_task(player())
    await bot.leave(farewell=True)
    await running
    assert len(said) == 2 and re.search("今夜", said[1]) and mixer.drained and channel.voice.disconnected == 1
    await bot.close()


@pytest.mark.parametrize("how", ["sin oyentes", "al cerrar"])
async def test_no_se_despide_si_no_hay_a_quien(how):
    said = []

    def speak(text):
        said.append(text)
        return tone(), [], 0.1, {}

    channel, captures = FakeChannel(GUILD), []
    bot = speaking_bot(channel, captures, speak)
    await bot.join()
    said.clear()
    bot.empty_watch.cancel()
    if how == "sin oyentes":
        await bot._leave_when_empty(check=0, limit=0)
    await bot.close()
    assert said == [] and channel.voice.disconnected == 1


async def test_sin_voicevox_entra_y_sale_igual():
    def broken(text):
        raise ConnectionError

    channel, captures = FakeChannel(GUILD), []
    bot = speaking_bot(channel, captures, broken)
    await bot.join()
    assert bot.broadcasting and bot.mixer.drained
    await bot.leave(farewell=True)
    assert channel.voice.disconnected == 1
    await bot.close()
