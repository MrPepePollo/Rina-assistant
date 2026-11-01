"""Pruebas del Rina-chan Board: partidos, widgets y anuncio de apertura, sin red."""
import datetime
import json

import httpx
import pytest

from core.delegate import Delegate, clean_headlines, load_config
from core.orchestrator import Orchestrator
from core.widgets import BoardDirector, command_widget, opening_reply, period_days, release_widget, session_widget, song_widget
from memory.store import MemoryStore
from test_backend import FakeLlm, FakeVoice, GOOD, collect
from tools.sports import SportsClient, SportsError, parse_match

TODAY = datetime.date(2026, 10, 31)  # Sábado.


def event(home, away, when, state="pre", home_score="0", away_score="0", name="STATUS_SCHEDULED", clock=None):
    return {"date": when, "status": {"displayClock": clock, "type": {"state": state, "name": name, "completed": state == "post"}},
            "competitions": [{"competitors": [
                {"homeAway": "away", "score": away_score, "team": {"displayName": away}},
                {"homeAway": "home", "score": home_score, "team": {"displayName": home}},
            ]}]}


def local(day, hour):
    moment = datetime.datetime.combine(day, datetime.time(hour)).astimezone()
    return moment.astimezone(datetime.UTC).strftime("%Y-%m-%dT%H:%MZ")


class FakeEspn:
    """Agrupa los partidos por fecha UTC, como hace la API, que no coincide con el día local."""

    def __init__(self, by_league=None, fail=False):
        self.by_league, self.fail, self.calls = by_league or {}, fail, []

    def __call__(self, request):
        league = request.url.path.split("/")[-2]
        dates = request.url.params["dates"]
        self.calls.append((league, dates))
        if self.fail:
            return httpx.Response(500)
        events = [e for e in self.by_league.get(league, []) if e["date"][:10].replace("-", "") == dates]
        return httpx.Response(200, json={"events": events})


def director(espn):
    return BoardDirector(SportsClient(transport=httpx.MockTransport(espn)), seed=1, clock=lambda: TODAY)


PREMIER = {"eng.1": [
    event("Chelsea", "Manchester United", local(TODAY, 7), "post", "2", "0", "STATUS_FULL_TIME"),
    event("Brentford", "Nottingham Forest", local(TODAY, 10), "in", "1", "0", "STATUS_IN_PROGRESS", "63'"),
    event("Arsenal", "Liverpool", local(TODAY, 12)),
]}


def test_lee_el_formato_de_espn_con_hora_local():
    match = parse_match(event("Chelsea", "United", "2026-10-31T12:30Z", "post", "2", "0", "STATUS_FULL_TIME"), "Premier League")
    assert (match["home"], match["away"], match["homeScore"], match["awayScore"], match["label"]) == ("Chelsea", "United", "2", "0", "Final")
    expected = datetime.datetime(2026, 10, 31, 12, 30, tzinfo=datetime.UTC).astimezone()
    assert match["time"] == f"{expected:%H:%M}" and match["day"] == expected.date().isoformat()
    assert parse_match({"date": "x"}, "L") is None and parse_match({}, "L") is None


@pytest.mark.parametrize("state, name, clock, label", [
    ("in", "STATUS_IN_PROGRESS", "63'", "63'"), ("in", "STATUS_HALFTIME", "45'", "Entretiempo"), ("pre", "STATUS_POSTPONED", None, "Aplazado"), ("post", "STATUS_FULL_TIME", "90'", "Final"),
])
def test_estados_de_partido(state, name, clock, label):
    assert parse_match(event("A", "B", "2026-10-31T12:30Z", state, name=name, clock=clock), "L")["label"] == label


def test_partido_sin_empezar_no_tiene_marcador():
    match = parse_match(event("A", "B", "2026-10-31T12:30Z"), "L")
    assert match["homeScore"] is None and match["label"] == match["time"]


@pytest.mark.parametrize("text", [
    "¿Qué partidos hay hoy de la Premier?", "partidos de la premier league", "resultados de la liga inglesa", "marcadores de la premier hoy", "Rina, ¿qué partidos hay de la Premier?",
])
async def test_partidos_por_liga(text):
    reply = await director(FakeEspn(PREMIER)).respond(text)
    widget = reply["widget"]
    assert widget["type"] == "matches" and widget["open"] and widget["title"] == "Premier League" and len(widget["matches"]) == 3
    assert [m["home"] for m in widget["matches"]] == ["Chelsea", "Brentford", "Arsenal"]
    assert "3 partidos, 1 en juego" in reply["es"] and not any(c.isascii() and c.isalpha() for c in reply["ja"])


@pytest.mark.parametrize("alias, league", [("liga 1", "per.1"), ("Liga peruana", "per.1"), ("champions", "uefa.champions"), ("LaLiga", "esp.1"), ("la liga", "esp.1"), ("libertadores", "conmebol.libertadores")])
async def test_alias_de_ligas(alias, league):
    espn = FakeEspn()
    await director(espn).respond(f"partidos de {alias} hoy")
    assert espn.calls and {call[0] for call in espn.calls} == {league}


@pytest.mark.parametrize("text, league", [("¿Qué partidos hay hoy de la Liga 1?", "per.1"), ("partidos de la liga hoy", "esp.1"), ("resultados de LaLiga", "esp.1")])
async def test_liga_1_no_se_confunde_con_laliga(text, league):
    espn = FakeEspn()
    await director(espn).respond(text)
    assert {call[0] for call in espn.calls} == {league}


async def test_sin_partidos_hoy_muestra_los_proximos():
    next_day = TODAY + datetime.timedelta(days=3)
    reply = await director(FakeEspn({"uefa.champions": [event("Inter", "Barça", local(next_day, 14))]})).respond("¿Qué partidos hay hoy de la Champions?")
    assert "Hoy no hay" in reply["es"] and "martes 3" in reply["es"] and reply["widget"]["subtitle"] == "Próximos: martes 3"


async def test_ayer_no_busca_futuro():
    reply = await director(FakeEspn()).respond("resultados de la Liga 1 ayer")
    assert "No encontré" in reply["es"] and "ayer" in reply["es"] and "widget" not in reply


async def test_todas_las_ligas_si_no_nombra_una():
    espn = FakeEspn(PREMIER)
    reply = await director(espn).respond("¿Qué partidos hay hoy?")
    assert reply["widget"]["title"] == "Partidos" and {c[0] for c in espn.calls} >= {"eng.1", "per.1", "uefa.champions"}


@pytest.mark.parametrize("text, wanted", [("¿Cómo va el Chelsea?", "Chelsea"), ("¿Cómo quedó Brentford?", "Brentford"), ("¿Cuándo juega el Arsenal?", "Arsenal"), ("¿cómo le fue a Chelsea?", "Chelsea")])
async def test_equipo(text, wanted):
    reply = await director(FakeEspn(PREMIER)).respond(text)
    assert wanted in reply["es"] and any(wanted in (m["home"], m["away"]) for m in reply["widget"]["matches"])


async def test_conversacion_normal_no_se_confunde_con_equipo():
    espn = FakeEspn(PREMIER)
    assert await director(espn).respond("¿Cómo va el proyecto?") is None
    assert await director(espn).respond("hola, jugué mucho hoy") is None
    assert await director(FakeEspn()).respond("¿Qué tal estuvo el partido de ayer?") is None


async def test_api_caida_se_dice_y_no_rompe():
    reply = await director(FakeEspn(fail=True)).respond("partidos de la Premier")
    assert "no pude consultar" in reply["es"]
    assert await director(FakeEspn(fail=True)).respond("¿Cómo va el Chelsea?") is None


async def test_formato_inesperado_de_la_api():
    client = SportsClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, text="no es json")))
    with pytest.raises(SportsError):
        await client.matches([{"id": "eng.1", "name": "P"}], [TODAY])


def test_dias_de_cada_periodo():
    assert period_days("hoy", TODAY) == [TODAY] and period_days("ayer", TODAY) == [datetime.date(2026, 10, 30)]
    assert period_days("manana", TODAY) == [datetime.date(2026, 11, 1)]
    assert period_days("finde", TODAY) == [TODAY, datetime.date(2026, 11, 1)]
    assert period_days("finde", datetime.date(2026, 11, 1)) == [datetime.date(2026, 11, 1)]
    assert period_days("finde", datetime.date(2026, 11, 2))[0] == datetime.date(2026, 11, 7)
    assert period_days("semana", TODAY) == [TODAY, datetime.date(2026, 11, 1)]


def test_cuenta_atras_la_calcula_el_codigo():
    widget = release_widget("GTA 6", "2026-11-19", "nota", [], TODAY)
    assert widget["days"] == 19 and widget["date"] == "19/11/2026" and widget["open"]
    assert release_widget("X", "", "", [], TODAY)["days"] is None and release_widget("X", "", "", [], TODAY)["date"] == "Sin fecha confirmada"
    assert release_widget("X", "pronto", "", [], TODAY)["days"] is None
    past = release_widget("X", "2020-01-01", "", [], TODAY)
    assert past["days"] is None and past["released"]


def test_widgets_propios_no_abren_el_tablero_sin_pedirlo():
    assert not session_widget("Age", 60, 120)["open"] and not command_widget("make", 0, 5)["open"] and song_widget({"title": "T"})["open"]
    failed = command_widget("make DB_PASSWORD=hunter2", 2, 75, "a\nb\nc\nd\ne\nerror final")
    assert failed["lines"][-1] == "error final" and len(failed["lines"]) == 4 and "hunter2" not in failed["title"]
    assert command_widget("make", 0, 5, "todo bien")["lines"] == []


def test_estado_de_cancion():
    state = song_widget({"title": "Sign", "artist": "FLOW", "isPaused": True, "elapsedSeconds": 12, "songDuration": 236, "imageSrc": "https://x"}, next_title="Otra")
    assert state["paused"] and state["elapsed"] == 12 and state["duration"] == 236 and state["next"] == "Otra" and state["image"] is None


def test_titulares_validados():
    kept = clean_headlines([{"title": "A", "source": "S", "date": "2026-10-31", "url": "javascript:x"}, {"title": " "}, "x", {"title": "B", "url": "https://b"}], 5)
    assert kept[0]["url"] is None and kept[1]["url"] == "https://b" and len(kept) == 2


def test_anuncio_de_apertura():
    reply = opening_reply({"expression": "neutral", "ja": "どうぞ。", "es": "Aquí está."})
    assert reply["ja"] == "璃奈ちゃんボード、オープン。どうぞ。" and reply["es"] == "Abriendo Rina-chan Board. Aquí está."


def make(espn=None):
    return Orchestrator(FakeLlm(GOOD), FakeVoice(), MemoryStore(":memory:"), 16, seed=1, tablero=director(espn or FakeEspn(PREMIER)))


async def test_rina_anuncia_el_tablero_solo_al_abrirlo():
    orchestrator = make()
    first, audio = await collect(orchestrator, "partidos de la Premier")
    reply = first[-1]
    assert reply["ja"].startswith("璃奈ちゃんボード、オープン。") and reply["es"].startswith("Abriendo Rina-chan Board.")
    assert reply["widget"]["type"] == "matches" and audio and orchestrator.llm.calls == 0 and orchestrator.board_open
    assert orchestrator.voice.spoken[0].startswith("璃奈ちゃんボード、オープン。")
    second, _ = await collect(orchestrator, "partidos de la Premier")
    assert "オープン" not in second[-1]["ja"] and second[-1]["widget"]


async def test_lo_guardado_en_memoria_no_lleva_el_widget():
    orchestrator = make()
    await collect(orchestrator, "partidos de la Premier")
    stored = json.loads(orchestrator.memory.recent_messages(1)[0]["content"])
    assert set(stored) == {"expression", "ja", "es"}


@pytest.mark.parametrize("text, action", [("abre el tablero", "open"), ("muestra el Rina-chan Board", "open"), ("Rina, cierra el tablero", "close"), ("oculta el tablero", "close")])
async def test_ordenes_del_tablero_ganan_a_abrir_juegos(text, action):
    orchestrator = make()
    events, _ = await collect(orchestrator, text)
    assert events[-1]["boardAction"] == action and orchestrator.llm.calls == 0 and "lista" not in events[-1]["es"]


async def test_cerrar_y_reabrir_vuelve_a_anunciar():
    orchestrator = make()
    await collect(orchestrator, "abre el tablero")
    await collect(orchestrator, "cierra el tablero")
    assert not orchestrator.board_open
    events, _ = await collect(orchestrator, "abre el tablero")
    assert "Abriendo Rina-chan Board" in events[-1]["es"]


async def test_aviso_de_comando_lleva_widget_que_no_abre():
    orchestrator = make()
    orchestrator.record_command("make", 2, 90, "/tmp", "error: libfoo", "run")
    sent = []

    async def send_json(event_):
        sent.append(event_)

    async def send_bytes(_):
        pass

    await orchestrator.deliver(orchestrator.notices.get_nowait(), send_json, send_bytes)
    assert sent[0]["widget"]["type"] == "command" and not sent[0]["widget"]["open"] and "オープン" not in sent[0]["ja"] and not orchestrator.board_open


class Fake:
    def __init__(self, result):
        self.result, self.prompts = result, []

    async def structured(self, prompt, model, system, schema, **options):
        self.prompts.append((prompt, model))
        return self.result


@pytest.mark.parametrize("text, kind, model", [
    ("¿Cuándo sale GTA 6?", "release", "sonnet"), ("cuando se estrena la película de Zelda", "release", "sonnet"),
    ("¿Qué noticias hay de Age of Empires?", "news", "sonnet"), ("busca qué es Wayland", "answer", "haiku"),
])
async def test_tipo_de_widget_segun_la_pregunta(text, kind, model):
    import asyncio

    claude = Fake({"expression": "neutral", "ja": "うん。", "es": "Sí.", "detail": "Texto.", "sources": [], "release_date": "2027-01-01",
                   "headlines": [{"title": "T", "source": "S", "date": "2026-10-30", "url": "https://x"}]})
    delegate = Delegate(MemoryStore(":memory:"), claude, {"neutral"}, load_config(), lambda: "carácter", seed=1)
    delegate.notices = asyncio.Queue()
    assert delegate.respond(text)["expression"] == "thinking"
    await asyncio.gather(*delegate.jobs)
    await asyncio.sleep(0)
    widget = delegate.notices.get_nowait()["say"]["widget"]
    assert widget["type"] == kind and widget["open"] and claude.prompts[0][1] == model
    if kind == "release":
        assert widget["title"] in ("GTA 6", "la película de Zelda") and widget["days"] > 0 and "AAAA-MM-DD" in claude.prompts[0][0]


# Imágenes

def media_store(tmp_path, handler, public=lambda host: True):
    from tools.media import MediaStore

    return MediaStore(tmp_path / "media", httpx.MockTransport(handler), public)


async def test_imagen_se_descarga_y_guarda_en_cache(tmp_path):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, content=b"png", headers={"content-type": "image/png"})

    store = media_store(tmp_path, handler)
    path = store.register("https://a.espncdn.com/i/x.png")
    media_id = path.split("/")[-1]
    assert await store.get(media_id) == (b"png", "image/png")
    assert await store.get(media_id) == (b"png", "image/png") and len(calls) == 1


async def test_solo_sirve_lo_registrado(tmp_path):
    from tools.media import MediaError

    store = media_store(tmp_path, lambda _: httpx.Response(200))
    with pytest.raises(MediaError):
        await store.get("desconocido")
    for bad in ("http://a.espncdn.com/x.png", "file:///etc/passwd", None, 3, "https://x/" + "a" * 3000):
        assert store.register(bad) is None


@pytest.mark.parametrize("media_type", ["image/svg+xml", "text/html", ""])
async def test_rechaza_tipos_peligrosos(tmp_path, media_type):
    from tools.media import MediaError

    store = media_store(tmp_path, lambda _: httpx.Response(200, content=b"x", headers={"content-type": media_type}))
    with pytest.raises(MediaError):
        await store.get(store.register("https://a.espncdn.com/x").split("/")[-1])


async def test_rechaza_host_de_red_local_y_redirecciones(tmp_path):
    from tools.media import MediaError, is_public_host

    seen = []

    def handler(request):
        seen.append(request.url.host)
        return httpx.Response(302, headers={"location": "http://169.254.169.254/"})

    store = media_store(tmp_path, handler, public=lambda host: host != "interno.example")
    with pytest.raises(MediaError):
        await store.get(store.register("https://interno.example/x.png").split("/")[-1])
    assert seen == []
    with pytest.raises(MediaError):
        await store.get(store.register("https://publico.example/x.png").split("/")[-1])
    assert seen == ["publico.example"]
    assert not is_public_host("localhost") and not is_public_host("127.0.0.1")


async def test_imagen_declarada_por_la_pagina(tmp_path):
    def handler(request):
        if request.url.path == "/nota":
            return httpx.Response(200, text='<head><meta content="/img/a.jpg" property="og:image"></head>', headers={"content-type": "text/html; charset=utf-8"})
        assert request.url.path == "/img/a.jpg"
        return httpx.Response(200, content=b"jpg", headers={"content-type": "image/jpeg"})

    store = media_store(tmp_path, handler)
    assert await store.get(store.register_page("https://sitio.example/nota").split("/")[-1]) == (b"jpg", "image/jpeg")


@pytest.mark.parametrize("html, media_type", [("<head></head>", "text/html"), ("{}", "application/json")])
async def test_pagina_sin_imagen(tmp_path, html, media_type):
    from tools.media import MediaError

    store = media_store(tmp_path, lambda _: httpx.Response(200, text=html, headers={"content-type": media_type}))
    with pytest.raises(MediaError):
        await store.get(store.register_page("https://sitio.example/nota").split("/")[-1])


async def test_imagen_de_pagina_no_puede_apuntar_a_la_red_local(tmp_path):
    from tools.media import MediaError

    seen = []

    def handler(request):
        seen.append(request.url.host)
        return httpx.Response(200, text='<meta property="og:image" content="https://interno.example/a.png">', headers={"content-type": "text/html"})

    store = media_store(tmp_path, handler, public=lambda host: host != "interno.example")
    with pytest.raises(MediaError):
        await store.get(store.register_page("https://sitio.example/nota").split("/")[-1])
    assert seen == ["sitio.example"]


async def test_redireccion_valida_se_sigue(tmp_path):
    def handler(request):
        if request.url.path == "/a":
            return httpx.Response(302, headers={"location": "/b"})
        return httpx.Response(200, content=b"png", headers={"content-type": "image/png"})

    store = media_store(tmp_path, handler)
    assert await store.get(store.register("https://sitio.example/a").split("/")[-1]) == (b"png", "image/png")


async def test_noticias_y_lanzamiento_buscan_imagen_de_la_pagina(tmp_path):
    from core.widgets import news_widget

    store = media_store(tmp_path, lambda _: httpx.Response(404))
    widget = news_widget("T", [{"title": "A", "url": "https://a.example/n", "image": None}, {"title": "B", "url": None, "image": None}], "", store)
    assert widget["headlines"][0]["image"].startswith("/media/") and widget["headlines"][1]["image"] is None
    assert release_widget("G", "2027-01-01", "", [{"title": "F", "url": "https://f.example"}], TODAY, store)["image"].startswith("/media/")
    assert release_widget("G", "2027-01-01", "", [], TODAY, store)["image"] is None


async def test_imagen_demasiado_grande(tmp_path):
    from tools.media import MAX_BYTES, MediaError

    store = media_store(tmp_path, lambda _: httpx.Response(200, content=b"x" * (MAX_BYTES + 1), headers={"content-type": "image/png"}))
    with pytest.raises(MediaError):
        await store.get(store.register("https://a.espncdn.com/x").split("/")[-1])
    assert not list((tmp_path / "media").glob("*")) if (tmp_path / "media").exists() else True


def test_logo_pequeno():
    from tools.media import small_logo

    assert small_logo("https://a.espncdn.com/i/teamlogos/soccer/500/363.png") == "https://a.espncdn.com/combiner/i?img=/i/teamlogos/soccer/500/363.png&w=96&h=96"
    assert small_logo("https://x/y.png") == "https://x/y.png" and small_logo(None) is None


def test_partido_trae_logos_goles_y_racha():
    raw = event("Chelsea", "United", "2026-10-31T12:30Z", "in", "1", "0", "STATUS_IN_PROGRESS", "31'")
    home = raw["competitions"][0]["competitors"][1]
    home.update({"id": "1", "form": "WWDLW"})
    home["team"].update({"logo": "https://a.espncdn.com/i/teamlogos/soccer/500/363.png", "abbreviation": "CHE"})
    raw["competitions"][0]["details"] = [
        {"scoringPlay": True, "team": {"id": "1"}, "clock": {"displayValue": "31'"}, "athletesInvolved": [{"displayName": "Palmer"}], "penaltyKick": True},
        {"redCard": True, "team": {"id": "2"}, "clock": {"displayValue": "40'"}, "athletesInvolved": [{"displayName": "Casemiro"}]},
        {"yellowCard": True, "team": {"id": "2"}, "clock": {"displayValue": "44'"}},
    ]
    match = parse_match(raw, "Premier")
    assert match["homeShort"] == "CHE" and match["homeForm"] == "WWDLW" and match["homeLogo"].endswith("363.png")
    assert match["events"] == [
        {"minute": "31'", "player": "Palmer", "side": "home", "kind": "penalty"},
        {"minute": "40'", "player": "Casemiro", "side": "away", "kind": "red"},
    ]


async def test_refrescar_widget_sin_voz():
    espn = FakeEspn(PREMIER)
    tablero = director(espn)
    widget = (await tablero.respond("partidos de la Premier"))["widget"]
    assert widget["refresh"]["league"] == "eng.1" and widget["refresh"]["days"] == [TODAY.isoformat()]
    fresh = await tablero.refresh(widget["refresh"])
    assert fresh["type"] == "matches" and len(fresh["matches"]) == 3 and fresh["title"] == "Premier League"
    assert await tablero.refresh({"days": ["mal"]}) is None and await tablero.refresh({}) is None


async def test_refrescar_por_equipo_filtra():
    tablero = director(FakeEspn(PREMIER))
    widget = (await tablero.respond("¿Cómo va el Chelsea?"))["widget"]
    fresh = await tablero.refresh(widget["refresh"])
    assert fresh and all("Chelsea" in (m["home"], m["away"]) for m in fresh["matches"])


class FakePearPlayer:
    def __init__(self):
        self.actions = []

    async def song(self, may_authorize=True):
        return {"title": "Sign", "artist": "FLOW", "elapsedSeconds": 30, "songDuration": 236, "isPaused": False}

    async def next_title(self):
        return "Otra"

    async def toggle(self):
        self.actions.append("toggle")

    async def next(self):
        self.actions.append("next")

    async def back(self):
        self.actions.append("previous")

    async def seek(self, seconds):
        self.actions.append(("seek", seconds))


async def test_controles_del_reproductor():
    from core.music import MusicDirector

    pear = FakePearPlayer()
    music = MusicDirector(MemoryStore(":memory:"), pear, exposed=lambda: False)
    for action, seconds in (("toggle", None), ("next", None), ("previous", None), ("seek", 90), (None, None), ("borrar", None)):
        state = await music.player(action, seconds)
        assert state["title"] == "Sign" and state["next"] == "Otra" and state["elapsed"] == 30
    assert pear.actions == ["toggle", "next", "previous", ("seek", 90)]
    assert await MusicDirector(MemoryStore(":memory:")).player("next") is None


async def test_reproductor_por_chat():
    from core.music import MusicDirector

    music = MusicDirector(MemoryStore(":memory:"), FakePearPlayer(), exposed=lambda: False)
    for text in ("abre el reproductor", "muestra pear", "¿qué suena?"):
        assert (await music.respond(text))["widget"]["type"] == "song"


def test_widget_de_partida_con_semana():
    from core.widgets import session_widget

    days = [{"day": f"2026-10-{day}", "seconds": 60} for day in range(18, 32)]
    widget = session_widget("Age", 120, 300, {"days": days, "sessions": 2, "seconds": 840, "longest": 600})
    assert widget["open"] is False and widget["days"] == days and widget["today"] == "5 min" and widget["week"] == "7 min" and widget["average"] == "7 min"


def test_semana_de_juego_en_memoria():
    memory = MemoryStore(":memory:")
    start = datetime.datetime(2026, 10, 31, 15, tzinfo=datetime.UTC)
    event_id = memory.open_game_session("steam:1", "Age", start, "rina")
    memory.close_game_session(event_id, start + datetime.timedelta(minutes=10))
    day = start.astimezone().date()
    assert memory.play_by_day("steam:1", [day - datetime.timedelta(days=1), day]) == [0, 600]
    assert memory.play_by_day("steam:2", [day]) == [0]


def test_ruta_de_imagen(tmp_path, monkeypatch):
    import main
    from starlette.testclient import TestClient
    from test_backend import make as make_orchestrator

    def build():
        orchestrator = make_orchestrator(FakeLlm(GOOD), memory=MemoryStore(str(tmp_path / "t.db")))
        orchestrator.media = media_store(tmp_path, lambda _: httpx.Response(200, content=b"png", headers={"content-type": "image/png"}))
        return orchestrator

    async def noop(self=None):
        pass

    FakeLlm.close = noop
    monkeypatch.setenv("RINA_TOKEN_FILE", str(tmp_path / "t"))
    monkeypatch.setattr(main, "build_orchestrator", build)
    with TestClient(main.app) as client:
        path = client.app.state.orchestrator.media.register("https://a.espncdn.com/x.png")
        response = client.get(path)
        assert response.status_code == 200 and response.content == b"png"
        assert response.headers["access-control-allow-origin"] == "rina://app" and response.headers["cross-origin-resource-policy"] == "cross-origin"
        assert client.get("/media/noexiste").status_code == 404
