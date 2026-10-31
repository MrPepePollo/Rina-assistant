"""Pruebas de la Etapa 7 contra un Pear simulado con las rutas de la versión 3.12.0."""
import datetime
import json

import httpx
import pytest

from core.delegate import search_prompt
from core.music import MIN_LISTENED_S, MusicDirector
from core.orchestrator import Orchestrator
from core.persona import build_system_prompt
from memory.store import MemoryStore
from test_backend import FakeLlm, FakeVoice, GOOD, collect
from tools.music import PearClient, PearDenied, PearUnavailable, exposed_to_network, parse_search, queue_items, queued_next

T0 = datetime.datetime(2026, 10, 31, 18, 0, tzinfo=datetime.UTC)
SONG = {"title": "Dream On", "artist": "Aerosmith", "album": "Aerosmith", "videoId": "abc", "isPaused": False, "songDuration": 267}


def row(video, title, artist):
    column = lambda text: {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": text}]}}}
    return {"musicResponsiveListItemRenderer": {"playlistItemData": {"videoId": video}, "flexColumns": [column(title), column(f"{artist} • Álbum • 4:27")]}}


SEARCH = {"contents": {"tabs": [{"content": {"sections": [{"musicShelfRenderer": {"contents": [row("v1", "Dream On", "Aerosmith"), row("v2", "Crazy", "Aerosmith")]}}]}}]}}


def queue_row(video, selected=False):
    return {"playlistPanelVideoWrapperRenderer": {"primaryRenderer": {"playlistPanelVideoRenderer": {"videoId": video, "selected": selected}},
                                                   "counterpart": [{"counterpartRenderer": {"playlistPanelVideoRenderer": {"videoId": f"{video}-audio"}}}]}}


class FakePear:
    """Como el real: la cola cambia un rato después de pedirlo y el volumen informado no es fiable."""

    def __init__(self, deny=False, down=False, expired=0, queue_delay=0, never_plays=False):
        self.calls, self.deny, self.down, self.expired = [], deny, down, expired
        self.song, self.results = SONG, SEARCH
        self.queue, self.pending, self.queue_delay, self.never_plays = [("actual", True), ("otra", False)], [], queue_delay, never_plays

    def __call__(self, request):
        if self.down:
            raise httpx.ConnectError("cerrado")
        path, method = request.url.path, request.method
        body = json.loads(request.content) if request.content else None
        self.calls.append((method, path, body))
        if path == "/auth/rina":
            return httpx.Response(403) if self.deny else httpx.Response(200, json={"accessToken": "jwt"})
        if self.expired:
            self.expired -= 1
            return httpx.Response(401)
        assert request.headers["authorization"] == "Bearer jwt"
        if path == "/api/v1/song":
            return httpx.Response(200, json=self.song) if self.song else httpx.Response(204)
        if path == "/api/v1/search":
            return httpx.Response(200, json=self.results)
        if path == "/api/v1/volume" and method == "GET":
            return httpx.Response(200, json={"state": 0, "isMuted": False})
        if path == "/api/v1/queue" and method == "POST":
            self.pending.append(body["videoId"])
        if path == "/api/v1/queue" and method == "GET":
            if self.pending and self.queue_delay == 0:
                self.queue.insert(1, (self.pending.pop(), False))
            self.queue_delay = max(0, self.queue_delay - 1)
            return httpx.Response(200, json={"items": [queue_row(video, selected) for video, selected in self.queue]})
        if path == "/api/v1/next" and not self.never_plays:
            self.song = {**SONG, "videoId": self.queue[1][0], "isPaused": False}
        return httpx.Response(204)


def client(tmp_path, pear, token=True):
    path = tmp_path / "pear.token"
    if token:
        path.write_text("jwt", encoding="ascii")
    return PearClient(path, httpx.MockTransport(pear))


def director(tmp_path, pear=None, memory=None, token=True):
    pear = pear or FakePear()
    music = MusicDirector(memory or MemoryStore(":memory:"), client(tmp_path, pear, token), seed=1, exposed=lambda: False)
    music.pear = pear
    return music


def sent(music):
    return [(method, path, body) for method, path, body in music.pear.calls]


@pytest.mark.parametrize("text, path", [
    ("pausa", "/api/v1/pause"), ("pausa la música", "/api/v1/pause"), ("para la música", "/api/v1/pause"), ("detén la canción", "/api/v1/pause"),
    ("reanuda", "/api/v1/play"), ("continúa la música", "/api/v1/play"), ("pon música", "/api/v1/play"), ("dale play", "/api/v1/play"),
    ("siguiente", "/api/v1/next"), ("salta esta canción", "/api/v1/next"), ("otra canción", "/api/v1/next"), ("Rina, siguiente canción.", "/api/v1/next"),
    ("anterior", "/api/v1/previous"), ("vuelve a la anterior", "/api/v1/previous"),
    ("silencia", "/api/v1/toggle-mute"),
])
async def test_ordenes_directas(tmp_path, text, path):
    music = director(tmp_path)
    assert await music.respond(text) and sent(music) == [("POST", path, None)]


@pytest.mark.parametrize("text, value", [("volumen 30", 30), ("pon el volumen a 80", 80), ("volumen al 25%", 25), ("volumen 300", 100)])
async def test_volumen_exacto_con_limite(tmp_path, text, value):
    music = director(tmp_path)
    reply = await music.respond(text)
    assert sent(music) == [("POST", "/api/v1/volume", {"volume": value})] and str(value) in reply["es"] and str(value) in reply["ja"]


@pytest.mark.parametrize("text, value", [("sube el volumen", 60), ("más volumen", 60), ("baja el volumen un poco", 40)])
async def test_volumen_relativo_parte_del_ultimo_valor_fijado(tmp_path, text, value):
    music = director(tmp_path)
    await music.respond("volumen 50")
    await music.respond(text)
    assert sent(music)[-1] == ("POST", "/api/v1/volume", {"volume": value})


async def test_volumen_relativo_sin_dato_no_toca_nada(tmp_path):
    music = director(tmp_path)  # Pear informa 0 aunque suene: fiarse de eso dejaría la música muda.
    reply = await music.respond("baja el volumen")
    assert "número" in reply["es"] and music.pear.calls == []


@pytest.mark.parametrize("text", ["pon Dream On", "ponme algo de Aerosmith", "reproduce la canción Dream On", "quiero escuchar música de Aerosmith", "Rina, pon Dream On, por favor"])
async def test_poner_canción_suena_ahora(tmp_path, text):
    music = director(tmp_path)
    reply = await music.respond(text)
    paths = [path for _, path, _ in sent(music)]
    assert paths[:2] == ["/api/v1/search", "/api/v1/queue"] and "/api/v1/next" in paths
    assert sent(music)[1][2] == {"videoId": "v1", "insertPosition": "INSERT_AFTER_CURRENT_VIDEO"}
    assert "Dream On" in reply["es"] and "Aerosmith" in reply["es"] and not any(c.isascii() and c.isalpha() for c in reply["ja"])
    query = sent(music)[0][2]["query"]
    assert not query.lower().startswith(("algo", "la canci", "música"))


async def test_espera_a_la_cola_antes_de_saltar(tmp_path):
    music = director(tmp_path, FakePear(queue_delay=3))
    reply = await music.respond("pon Dream On")
    calls = [(method, path) for method, path, _ in sent(music)]
    assert calls.index(("POST", "/api/v1/next")) > calls.index(("GET", "/api/v1/queue")) + 2
    assert music.pear.song["videoId"] == "v1" and "Dream On" in reply["es"] and "cola" not in reply["es"]


async def test_si_la_cola_no_cambia_no_salta(tmp_path):
    music = director(tmp_path, FakePear(queue_delay=10**6))
    music.client.queue_tries, music.client.queue_wait_s = 2, 0
    reply = await music.respond("pon Dream On")
    assert "cola" in reply["es"] and ("POST", "/api/v1/next", None) not in sent(music)


async def test_si_no_llega_a_sonar_dice_la_verdad(tmp_path):
    music = director(tmp_path, FakePear(never_plays=True))
    music.client.queue_tries, music.client.queue_wait_s = 2, 0
    reply = await music.respond("pon Dream On")
    assert "cola" in reply["es"]


async def test_resultado_sin_relacion_no_se_presenta_como_lo_pedido(tmp_path):
    music = director(tmp_path)
    reply = await music.respond("pon asdfqwerzxcv")
    assert "No encontré eso exacto" in reply["es"] and "Dream On" in reply["es"]
    assert "exacto" not in (await director(tmp_path).respond("pon dream on"))["es"]
    assert "exacto" not in (await director(tmp_path).respond("ponme algo de Aerosmith"))["es"]


def test_lectura_de_la_cola():
    raw = {"items": [queue_row("a"), queue_row("b", True), queue_row("c")]}
    assert queue_items(raw) == [("a", False), ("b", True), ("c", False)]
    assert queued_next(raw, "c") and not queued_next(raw, "a") and not queued_next(raw, "b-audio")
    assert queued_next({"items": [queue_row("a")]}, "a") and not queued_next({"items": []}, "a") and queue_items(None) == []


async def test_añadir_a_la_cola_no_interrumpe(tmp_path):
    music = director(tmp_path)
    await music.respond("añade Crazy a la cola")
    assert sent(music)[0][2]["query"] == "Crazy"
    assert sent(music)[1:] == [("POST", "/api/v1/queue", {"videoId": "v1", "insertPosition": "INSERT_AT_END"})]


async def test_que_suena(tmp_path):
    music = director(tmp_path)
    reply = await music.respond("¿qué canción es esta?")
    assert "Dream On" in reply["es"] and "Aerosmith" in reply["es"]
    music.pear.song = None
    assert "no suena" in (await music.respond("¿qué suena?"))["es"]


@pytest.mark.parametrize("text", ["hola", "¿te gusta Aerosmith?", "ponte cómoda", "para", "sigue", "pon atención", "me gusta esa canción", "pon el volumen", "qué bonita canción"])
async def test_no_es_orden_de_música(tmp_path, text):
    music = director(tmp_path)
    assert await music.respond(text) is None and music.pear.calls == []


async def test_sin_resultados(tmp_path):
    music = director(tmp_path)
    music.pear.results = {}
    reply = await music.respond("pon asdfgh")
    assert "asdfgh" in reply["es"] and [p for _, p, _ in sent(music)] == ["/api/v1/search"]


async def test_pear_cerrado_no_rompe(tmp_path):
    music = director(tmp_path, FakePear(down=True))
    assert "Pear" in (await music.respond("pausa"))["es"]


async def test_autoriza_la_primera_vez_y_guarda_el_token_privado(tmp_path):
    music = director(tmp_path, token=False)
    await music.respond("pausa")
    assert [p for _, p, _ in sent(music)] == ["/auth/rina", "/api/v1/pause"]
    path = tmp_path / "pear.token"
    assert path.read_text() == "jwt" and path.stat().st_mode & 0o777 == 0o600


async def test_autorización_rechazada(tmp_path):
    music = director(tmp_path, FakePear(deny=True), token=False)
    assert "no autorizó" in (await music.respond("pausa"))["es"]
    assert not (tmp_path / "pear.token").exists()


async def test_token_caducado_se_renueva(tmp_path):
    music = director(tmp_path, FakePear(expired=1))
    assert (await music.respond("pausa"))["expression"] == "neutral"
    assert [p for _, p, _ in sent(music)] == ["/api/v1/pause", "/auth/rina", "/api/v1/pause"]


async def test_vigilancia_nunca_abre_el_dialogo(tmp_path):
    music = director(tmp_path, token=False)
    with pytest.raises(PearUnavailable):
        await music.client.song(may_authorize=False)
    assert music.pear.calls == []


async def test_llama_solo_a_localhost(tmp_path):
    seen = []

    def spy(request):
        seen.append(request.url.host)
        return httpx.Response(204)

    await PearClient(tmp_path / "t", httpx.MockTransport(spy)).http.get("/x")
    assert seen == ["127.0.0.1"]


async def test_avisa_si_pear_está_expuesto_una_vez(tmp_path):
    music = director(tmp_path)
    music.exposed = lambda: True
    assert "127.0.0.1" in (await music.respond("pausa"))["es"] and music.pear.calls == []
    assert "pausa" in (await music.respond("pausa"))["es"].lower()


def test_detecta_exposición(tmp_path):
    path = tmp_path / "config.json"
    for api, expected in (({"enabled": True, "hostname": "0.0.0.0"}, True), ({"enabled": True}, True), ({"enabled": True, "hostname": "127.0.0.1"}, False), ({"enabled": False}, False), (None, False)):
        path.write_text(json.dumps({"plugins": {"api-server": api} if api else {}}), encoding="utf-8")
        assert exposed_to_network(path) is expected
    assert exposed_to_network(tmp_path / "no") is False


def test_parser_de_búsqueda():
    assert parse_search(SEARCH) == [{"videoId": "v1", "title": "Dream On", "artist": "Aerosmith"}, {"videoId": "v2", "title": "Crazy", "artist": "Aerosmith"}]
    assert parse_search({}) == [] and parse_search({"x": [{"musicResponsiveListItemRenderer": {"flexColumns": []}}]}) == []
    watch = {"musicResponsiveListItemRenderer": {"flexColumns": row("x", "T", "A")["musicResponsiveListItemRenderer"]["flexColumns"], "overlay": {"a": {"watchEndpoint": {"videoId": "w1"}}}}}
    assert parse_search(watch)[0]["videoId"] == "w1"


# Registro

def at(seconds):
    return T0 + datetime.timedelta(seconds=seconds)


def play(music, song, *seconds):
    for second in seconds:
        music.tick(song, at(second))


def events(memory):
    return [dict(r) for r in memory.db.execute("SELECT name, project, duration_s, attrs FROM events WHERE kind = 'music' ORDER BY id")]


def test_registra_tiempo_escuchado_sin_pausas():
    memory = MemoryStore(":memory:")
    music = MusicDirector(memory)
    play(music, SONG, 0, 30, 60)
    play(music, {**SONG, "isPaused": True}, 75, 300)
    play(music, SONG, 330, 360)
    music.tick({**SONG, "videoId": "otra", "title": "Crazy"}, at(375))
    row_ = events(memory)[0]
    assert row_["name"] == "Dream On" and row_["project"] == "Aerosmith" and row_["duration_s"] == 90
    assert json.loads(row_["attrs"])["video_id"] == "abc"


def test_lo_saltado_no_cuenta():
    memory = MemoryStore(":memory:")
    music = MusicDirector(memory)
    play(music, SONG, 0, MIN_LISTENED_S - 15)
    music.tick({**SONG, "videoId": "otra"}, at(MIN_LISTENED_S))
    assert events(memory) == []


def test_canción_larga_se_guarda_una_sola_fila():
    memory = MemoryStore(":memory:")
    music = MusicDirector(memory)
    play(music, SONG, *range(0, 241, 15))
    music.tick(None, at(255))
    rows = events(memory)
    assert len(rows) == 1 and rows[0]["duration_s"] == 240


def test_privado_y_pausa_del_registro_no_guardan():
    memory = MemoryStore(":memory:")
    music = MusicDirector(memory)
    memory.set_private(True)
    play(music, SONG, *range(0, 181, 15))
    memory.set_private(False)
    memory.set_setting("music_log", "off")
    play(music, SONG, *range(200, 381, 15))
    assert events(memory) == []
    memory.set_setting("music_log", "on")
    play(music, SONG, *range(400, 521, 15))
    music.tick(None, at(530))
    assert events(memory)[0]["duration_s"] == 120


def test_activar_privado_guarda_lo_previo_sin_lo_posterior():
    memory = MemoryStore(":memory:")
    music = MusicDirector(memory)
    play(music, SONG, *range(0, 91, 15))
    memory.set_private(True)
    play(music, SONG, *range(105, 301, 15))
    assert events(memory)[0]["duration_s"] == 90 and len(events(memory)) == 1


async def test_pausar_registro_por_chat(tmp_path):
    music = director(tmp_path)
    assert "Dejo" in (await music.respond("pausa el registro de música"))["es"] and not music.logging_enabled()
    assert (await music.respond("reanuda el registro"))["ja"].startswith("記録") and music.logging_enabled()
    assert music.pear.calls == []


async def test_historial_exacto_por_chat(tmp_path):
    memory = MemoryStore(":memory:")
    now = datetime.datetime.now(datetime.UTC)
    memory.add_listen("Aerosmith", "Dream On", None, "a", now, now + datetime.timedelta(minutes=40))
    memory.add_listen("Slipknot", "Duality", None, "b", now, now + datetime.timedelta(minutes=20))
    music = director(tmp_path, memory=memory)
    reply = await music.respond("¿Qué escuché hoy?")
    assert reply["ja"] == "今日、1時間聴いてたよ。" and "Hoy: 1 h" in reply["es"] and reply["es"].index("Aerosmith") < reply["es"].index("Slipknot")
    assert "registro" in (await music.respond("¿Qué escuché ayer?"))["es"] and music.pear.calls == []


async def test_gustos_llegan_al_modelo_y_borrar(tmp_path):
    memory = MemoryStore(":memory:")
    now = datetime.datetime.now(datetime.UTC)
    memory.add_listen("Babymetal", "Gimme Chocolate", None, "a", now, now + datetime.timedelta(minutes=40))
    llm = FakeLlm(GOOD)
    await collect(Orchestrator(llm, FakeVoice(), memory, 16, seed=1), "Hola")
    assert "Babymetal" in llm.seen[0]["content"]
    assert memory.delete_listening_history() == 1 and memory.listening_totals(None, None) == []
    assert "Babymetal" not in build_system_prompt()


async def test_música_no_usa_modelo_y_queda_en_historial(tmp_path):
    memory, llm = MemoryStore(":memory:"), FakeLlm(GOOD)
    music = director(tmp_path, memory=memory)
    events_, audio = await collect(Orchestrator(llm, FakeVoice(), memory, 16, seed=1, music=music), "pon Dream On")
    assert llm.calls == 0 and audio and "Dream On" in events_[-1]["es"]
    assert [m["role"] for m in memory.recent_messages(5)] == ["user", "assistant"]


def test_búsquedas_llevan_fecha_y_zona():
    prompt = search_prompt("qué partidos hay hoy", {"neutral"}, now="2026-10-31 11:00, zona horaria UTC-0500")
    assert "2026-10-31" in prompt and "UTC-0500" in prompt
    assert "UTC" in search_prompt("x", {"neutral"})
