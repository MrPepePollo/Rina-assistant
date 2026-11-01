"""Pruebas de la Fase C: pendientes, Hoy, lanzamientos, goles y estadísticas de juegos, sin servicios externos."""
import asyncio
import datetime
import json
import re
from pathlib import Path

import httpx
import pytest

from claude.cli import ClaudeError
from core.game_comments import CommentBank
from core.orchestrator import Orchestrator
from core.releases import ReleaseTracker
from core.sports import SportsDirector
from core.today import TodayDirector
from memory.store import MemoryStore
from test_backend import FakeLlm, FakeVoice, GOOD, collect
from test_sports import BRIGHTON, MONDAY, Espn, Presence, at, coming, game, said
from tools.sports import SportsClient

ROOT = Path(__file__).resolve().parents[1]


def today_director(memory=None, espn=None, releases=None):
    memory = memory or MemoryStore(":memory:")
    sports = SportsDirector(memory, SportsClient(transport=httpx.MockTransport(espn or Espn())), seed=1, clock=lambda: MONDAY)
    return TodayDirector(memory, sports, None, releases, seed=1, clock=lambda: MONDAY)


# Pendientes

@pytest.mark.parametrize("text, saved", [
    ("apunta terminar el backend", "Terminar el backend"), ("Rina, anota comprar café", "Comprar café"), ("recuérdame llamar a mi mamá", "Llamar a mi mamá"), ("apunta que tengo que pagar la luz", "Pagar la luz"),
    ("añade revisar el log a mis pendientes", "Revisar el log"), ("pon lavar la ropa en pendientes", "Lavar la ropa"), ("anota en mis pendientes ir al banco", "Ir al banco"),
])
async def test_apuntar(text, saved):
    item = today_director()
    reply = await item.respond(text)
    assert [todo["text"] for todo in item.memory.todos()] == [saved] and reply["widget"]["open"] is False and "Apuntado" in reply["es"]


@pytest.mark.parametrize("text", ["ya hice el backend", "ya terminé el backend", "terminé terminar el backend", "marca el backend como hecho", "ya acabé con el backend"])
async def test_marcar_hecho(text):
    item = today_director()
    item.memory.add_todo("Terminar el backend")
    reply = await item.respond(text)
    assert item.memory.todos() == [] and "Buen trabajo" in reply["es"]


@pytest.mark.parametrize("text", ["ya hice la comida", "ya terminé el juego", "terminé", "hice lo que pude"])
async def test_decir_que_termine_otra_cosa_es_conversacion(text):
    item = today_director()
    item.memory.add_todo("Terminar el backend")
    assert await item.respond(text) is None and len(item.memory.todos()) == 1


async def test_quitar_pendiente():
    item = today_director()
    item.memory.add_todo("Comprar café")
    assert (await item.respond("quita comprar café de mis pendientes"))["es"] == "Quité «Comprar café» de tus pendientes."
    assert (await item.respond("borra algo raro de pendientes"))["es"] == "No tengo eso en tus pendientes."


async def test_varios_parecidos_pregunta():
    item = today_director()
    item.memory.add_todo("Comprar café")
    item.memory.add_todo("Comprar pan")
    reply = await item.respond("ya hice comprar")
    assert "Hay varios" in reply["es"] and len(item.memory.todos()) == 2


@pytest.mark.parametrize("text", ["hola", "tengo que dormir", "recuerda que me gusta el café", "pon Dream On", "quita la música", "¿qué hay de nuevo?"])
async def test_no_confunde_otras_frases(text):
    item = today_director()
    assert await item.respond(text) is None and item.memory.todos() == []


def test_hecho_desaparece_y_borrar_no_afecta_a_otros():
    memory = MemoryStore(":memory:")
    first, second = memory.add_todo("A"), memory.add_todo("B")
    memory.complete_todo(first)
    assert [todo["text"] for todo in memory.todos()] == ["B"]
    memory.delete_todo(second)
    assert memory.todos() == []


def test_acciones_de_la_app():
    item = today_director()
    item.act("todo_add", "  comprar   pan ")
    todo = item.memory.todos()[0]
    assert todo["text"] == "Comprar pan"
    for action, target in (("todo_add", "   "), ("todo_add", 3), ("todo_done", "x"), ("todo_delete", None), ("otra", 1), ("release_add", "GTA")):
        item.act(action, target)
    assert len(item.memory.todos()) == 1
    item.act("todo_done", todo["id"])
    assert item.memory.todos() == []


# Hoy

@pytest.mark.parametrize("text", ["¿qué hay hoy?", "qué tengo hoy", "qué tengo para hoy", "¿qué tengo pendiente?", "mis pendientes", "abre hoy", "muestra mi agenda", "resumen del día", "¿cómo está mi día?"])
async def test_abrir_hoy_con_resumen(text):
    espn = coming(game("2", BRIGHTON, "337", at(0, 15)))
    item = today_director(espn=espn)
    item.memory.add_todo("Comprar café")
    reply = await item.respond(text)
    assert reply["widget"] == {"type": "today", "open": True, "title": "Hoy"}
    assert reply["es"].startswith("Brighton & Hove Albion contra Brentford, hoy a las 15:00. Tienes 1 pendiente.")


async def test_vista_de_hoy_solo_con_hoy_y_manana():
    espn = coming(game("1", BRIGHTON, "337", at(0, 15)), game("2", BRIGHTON, "337", at(1, 15)), game("3", BRIGHTON, "337", at(4, 15)), game("0", BRIGHTON, "337", at(-2, 15), "post", home_score=1, away_score=0))
    item = today_director(espn=espn)
    data = await item.view()
    assert [match["id"] for match in data["matches"]] == ["1", "2"]
    assert data["today"] == MONDAY.date().isoformat()


async def test_hoy_no_destripa_un_partido_terminado():
    espn = Espn(played={BRIGHTON: [game("1", BRIGHTON, "337", at(0, 7), "post", home_score=2, away_score=1)]}, coming={BRIGHTON: [game("2", BRIGHTON, "337", at(1, 15))]})
    item = today_director(espn=espn)
    finished, upcoming = (await item.view())["matches"]
    assert finished["homeScore"] is None and finished["label"] == "Terminó" and upcoming["id"] == "2"
    summary = (await item.respond("qué hay hoy"))["es"]
    assert summary.startswith("Brighton & Hove Albion contra Brentford, mañana a las 15:00.") and "2-1" not in summary
    item.memory.set_setting("sports_score_1", "2-1")  # Ya quiso saberlo.
    assert (await item.view())["matches"][0]["homeScore"] == "2"


async def test_ayer_jugaste():
    memory = MemoryStore(":memory:")
    start = (MONDAY - datetime.timedelta(days=1)).astimezone(datetime.UTC)
    event = memory.open_game_session("age", "Age of Empires", start, "rina")
    memory.close_game_session(event, start + datetime.timedelta(hours=2))
    item = today_director(memory)
    assert (await item.view())["played"] == [{"name": "Age of Empires", "seconds": 7200}]
    assert "Ayer jugaste 2 h a Age of Empires." in (await item.respond("qué hay hoy"))["es"]


async def test_hoy_sin_espn_sigue_funcionando():
    item = today_director(espn=Espn(fail=True))
    data = await item.view()
    assert data["matches"] == [] and data["race"] is None


async def test_sin_pear_no_rompe():
    class Down:
        client, media = None, None

    item = today_director()
    item.music = Down()
    assert (await item.view())["song"] is None


# Estadísticas

def played(memory, name, day_offset, hours):
    start = (MONDAY + datetime.timedelta(days=day_offset)).astimezone(datetime.UTC)
    event = memory.open_game_session(name.lower(), name, start, "rina")
    memory.close_game_session(event, start + datetime.timedelta(hours=hours))


def test_estadisticas_por_juego():
    memory = MemoryStore(":memory:")
    played(memory, "Age", -3, 2)
    played(memory, "Age", -1, 1)
    played(memory, "Civ", -30, 5)
    stats = memory.game_stats(MONDAY.date())
    age, civ = stats
    assert age["name"] == "Age" and age["seconds"] == 10800 and age["sessions"] == 2 and age["longest"] == 7200 and civ["name"] == "Civ"
    assert len(age["days"]) == 14 and age["days"][-1]["seconds"] == 0 and age["days"][-2]["seconds"] == 3600 and sum(day["seconds"] for day in civ["days"]) == 0


@pytest.mark.parametrize("text, tab", [("mis juegos", "stats"), ("abre mis partidas", "stats"), ("estadísticas de mis juegos", "stats"), ("qué he jugado", "stats"), ("mis lanzamientos", "releases"), ("qué lanzamientos sigo", "releases")])
async def test_abrir_juegos(text, tab):
    reply = await today_director().respond(text)
    assert reply["widget"] == {"type": "games", "open": True, "title": "Juegos", "tab": tab}


# Lanzamientos

class FakeDelegate:
    claude = True

    def __init__(self, date="2027-05-26", fail=False):
        self.date, self.fail, self.calls = date, fail, []

    async def release_search(self, name):
        self.calls.append(name)
        if self.fail:
            raise ClaudeError("sin cuota")
        return self.date, "Lo confirmó el editor.", [{"title": "Fuente", "url": "https://x"}]


def tracker(delegate=None, now=MONDAY):
    memory = MemoryStore(":memory:")
    memory.set_setting("initiative_greeted", now.date().isoformat())
    item = ReleaseTracker(memory, delegate or FakeDelegate(), seed=1, clock=lambda: now, config={"release_check_days": 7, "release_check_days_soon": 2})
    item.notices, item.initiative = asyncio.Queue(), Presence()
    return item


async def settle(item):
    await asyncio.gather(*list(item.jobs.values()))
    await asyncio.sleep(0)


@pytest.mark.parametrize("text, name", [("avísame cuando salga GTA 6", "GTA 6"), ("Rina, avísame cuando salga el GTA 6", "GTA 6"), ("sigue el lanzamiento de GTA 6", "GTA 6"), ("vigila GTA 6", "GTA 6"), ("añade Hades 3 a mis lanzamientos", "Hades 3")])
async def test_seguir_lanzamiento(text, name):
    delegate = FakeDelegate()
    item = tracker(delegate)
    reply = item.respond(text)
    assert reply["es"].startswith(f"Vigilo {name}.") and reply["widget"]["tab"] == "releases" and reply["widget"]["open"] is False
    await settle(item)
    saved = item.items()[0]
    assert delegate.calls == [name] and saved["name"] == name and saved["date"] == "2027-05-26" and saved["sources"]
    assert item.view()[0]["date"] == "26/5/2027" and item.view()[0]["days"] == (datetime.date(2027, 5, 26) - MONDAY.date()).days


@pytest.mark.parametrize("text", ["sigue trabajando", "sigue con la música", "sigue así", "avísame cuando termine", "quita la música", "deja de seguir el partido", "pon la anterior", "¿cuándo sale GTA 6?"])
async def test_no_confunde_otras_frases_con_lanzamientos(text):
    item = tracker()
    assert item.respond(text) is None and item.items() == []


async def test_no_duplica_y_deja_de_seguir():
    delegate = FakeDelegate()
    item = tracker(delegate)
    item.respond("vigila GTA 6")
    await settle(item)
    assert "Ya estoy" in item.respond("avísame cuando salga gta 6")["es"] and len(delegate.calls) == 1
    assert item.respond("deja de seguir GTA 6")["es"] == "Dejo de vigilar GTA 6." and item.items() == []


async def test_sin_fecha_oficial_se_guarda_sin_fecha():
    item = tracker(FakeDelegate(date=""))
    item.respond("vigila GTA 6")
    await settle(item)
    assert item.items()[0]["date"] is None and item.view()[0]["checked"]


async def test_claude_caido_no_rompe_y_reintenta():
    delegate = FakeDelegate(fail=True)
    item = tracker(delegate)
    item.respond("vigila GTA 6")
    await settle(item)
    assert item.items()[0]["checkedAt"] is None
    delegate.fail = False
    assert item._due_search(MONDAY.date()) == item.items()[0]["id"]


def with_item(item, **values):
    item._save([{"id": "gta", "name": "GTA 6", "date": None, "note": "", "sources": [], "checkedAt": None, "change": None, **values}])


async def test_avisa_si_cambia_la_fecha_una_vez():
    item = tracker()
    with_item(item, date="2027-05-26", checkedAt="2026-11-02T08:00:00")
    item._apply("gta", "2027-11-19", "Retrasado.", [])
    await item.tick()
    reply = said(item)[0]
    assert reply["es"] == "Cambió la fecha de GTA 6: del 26/5/2027 al 19/11/2027." and not re.search(r"[A-Za-z]", reply["ja"]) and reply["widget"]["open"] is False
    assert await item.tick() is None


async def test_si_desaparece_la_fecha_conserva_la_anterior():
    item = tracker()
    with_item(item, date="2027-05-26")
    item._apply("gta", "", "No se menciona.", [])
    assert item.items()[0]["date"] == "2027-05-26" and item.items()[0]["change"] is None


@pytest.mark.parametrize("days, text", [(0, "Hoy sale GTA 6."), (1, "Mañana sale GTA 6.")])
async def test_avisa_el_dia_y_la_vispera(days, text):
    item = tracker()
    with_item(item, date=(MONDAY.date() + datetime.timedelta(days=days)).isoformat(), checkedAt=MONDAY.isoformat())
    await item.tick()
    assert said(item)[0]["es"] == text
    assert await item.tick() is None


@pytest.mark.parametrize("days", [2, 30, 200])
async def test_si_falta_mas_calla(days):
    item = tracker()
    with_item(item, date=(MONDAY.date() + datetime.timedelta(days=days)).isoformat(), checkedAt=MONDAY.isoformat())
    assert await item.tick() is None


async def test_espera_a_que_estes():
    item = tracker()
    item.initiative.value = False
    with_item(item, date=MONDAY.date().isoformat(), checkedAt=MONDAY.isoformat())
    assert await item.tick() is None
    item.initiative.value = True
    await item.tick()
    assert said(item)[0]["es"] == "Hoy sale GTA 6."


async def test_una_sola_busqueda_al_dia_y_la_mas_antigua():
    delegate = FakeDelegate()
    item = tracker(delegate)
    base = {"date": None, "note": "", "sources": [], "change": None}
    old = (MONDAY - datetime.timedelta(days=20)).isoformat()
    older = (MONDAY - datetime.timedelta(days=30)).isoformat()
    item._save([{**base, "id": "a", "name": "A", "checkedAt": old}, {**base, "id": "b", "name": "B", "checkedAt": older}])
    await item.tick()
    await settle(item)
    await item.tick()
    await settle(item)
    assert delegate.calls == ["B"]


async def test_no_busca_si_se_miro_hace_poco_y_mas_a_menudo_si_esta_cerca():
    item = tracker()
    far = (MONDAY.date() + datetime.timedelta(days=200)).isoformat()
    near = (MONDAY.date() + datetime.timedelta(days=10)).isoformat()
    three_days = (MONDAY - datetime.timedelta(days=3)).isoformat()
    with_item(item, date=far, checkedAt=three_days)
    assert item._due_search(MONDAY.date()) is None
    with_item(item, date=near, checkedAt=three_days)
    assert item._due_search(MONDAY.date()) == "gta"


async def test_se_olvida_a_la_semana_de_salir():
    item = tracker()
    with_item(item, date=(MONDAY.date() - datetime.timedelta(days=8)).isoformat(), checkedAt=MONDAY.isoformat())
    await item.tick()
    assert item.items() == []


async def test_lanzamiento_salido_no_gasta_busquedas():
    item = tracker()
    with_item(item, date=(MONDAY.date() - datetime.timedelta(days=2)).isoformat())
    assert item._due_search(MONDAY.date()) is None


def test_textos_de_lanzamientos_y_hoy_validos_para_la_voz():
    for name in ("avisos_lanzamientos.json", "avisos_hoy.json"):
        for group in json.loads((ROOT / "persona" / name).read_text(encoding="utf-8")).values():
            for line in group["lines"]:
                assert not re.search(r"[A-Za-z]", re.sub(r"\{\w\}", "", line["ja"])), line


# Goles

def live_game(game_id, home, away, kickoff, state, home_score, away_score, scorer=None):
    event = game(game_id, home, away, kickoff, state, league="Premier League", home_score=None, away_score=None)
    competition = event["competitions"][0]
    event["league"] = {"name": "Premier League", "slug": "eng.1"}
    event["status"] = competition["status"]
    for side, score in zip(competition["competitors"], (home_score, away_score)):
        side["score"] = str(score)
    if scorer:
        competition["details"] = [{"scoringPlay": True, "clock": {"displayValue": "34'"}, "athletesInvolved": [{"displayName": scorer}], "team": {"id": home}}]
    return event


class LiveEspn(Espn):
    def __init__(self, scheduled, live=None):
        super().__init__(coming={BRIGHTON: [scheduled]})
        self.live = live

    def __call__(self, request):
        if request.url.path.endswith("/eng.1/scoreboard"):
            self.calls.append(str(request.url))
            return httpx.Response(200, json={"events": [self.live] if self.live else []})
        return super().__call__(request)


def goals_director(espn, now=None):
    now = now or at(0, 15, 40)
    memory = MemoryStore(":memory:")
    memory.set_setting("initiative_greeted", now.date().isoformat())
    item = SportsDirector(memory, SportsClient(transport=httpx.MockTransport(espn)), seed=1, clock=lambda: now)
    item.notices, item.initiative = asyncio.Queue(), Presence()
    return item


def scheduled():
    event = game("2", BRIGHTON, "337", at(0, 15))
    event["league"] = {"name": "Premier League", "slug": "eng.1"}
    return event


def expire_live(item):
    item.client.cache.pop(("live", "2"), None)


async def warned_match():
    """Rina avisó antes de empezar, así que Sebas ya sabe del partido."""
    espn = LiveEspn(scheduled())
    item = goals_director(espn, at(0, 9))
    await item.tick()
    said(item)
    return item, espn


async def test_gol_de_mi_equipo_con_goleador():
    item, espn = await warned_match()
    espn.live = live_game("2", BRIGHTON, "337", at(0, 15), "in", 1, 0, "Mitoma")
    await item.tick(at(0, 15, 40))
    reply = said(item)[0]
    assert reply["es"] == "¡Gol de Brighton, Mitoma! Brighton & Hove Albion 1-0 Brentford." and "ゴール" in reply["ja"] and "ブライトン" in reply["ja"] and not re.search(r"[A-Za-z]", reply["ja"])
    assert await item.tick(at(0, 15, 41)) is None  # Un gol, un aviso.


async def test_gol_del_rival_cuando_soy_visitante():
    item, espn = await warned_match()
    espn.live = live_game("2", BRIGHTON, "337", at(0, 15), "in", 0, 1)
    await item.tick(at(0, 15, 40))
    reply = said(item)[0]
    assert reply["es"] == "Gol de Brentford. Brighton & Hove Albion 0-1 Brentford." and reply["expression"] == "shun"


async def test_varios_a_la_vez_y_var():
    item, espn = await warned_match()
    espn.live = live_game("2", BRIGHTON, "337", at(0, 15), "in", 1, 1)
    await item.tick(at(0, 15, 40))
    assert said(item)[0]["es"] == "Cambió el marcador: Brighton & Hove Albion 1-1 Brentford."
    expire_live(item)
    espn.live = live_game("2", BRIGHTON, "337", at(0, 15), "in", 1, 0)
    await item.tick(at(0, 15, 45))
    assert said(item)[0]["es"] == "Cambió el marcador: Brighton & Hove Albion 1-0 Brentford."


async def test_final_una_sola_vez():
    item, espn = await warned_match()
    espn.live = live_game("2", BRIGHTON, "337", at(0, 15), "post", 2, 1)
    await item.tick(at(0, 16, 50))
    assert said(item)[0]["es"] == "Final: Brighton & Hove Albion 2-1 Brentford."
    expire_live(item)
    assert await item.tick(at(0, 16, 55)) is None


async def test_no_destripa_si_abriste_con_el_partido_empezado():
    espn = LiveEspn(live_game("2", BRIGHTON, "337", at(0, 15), "in", 0, 0))
    item = goals_director(espn)
    await item.tick()
    assert "¿Quieres el marcador?" in said(item)[0]["es"]
    espn.live = live_game("2", BRIGHTON, "337", at(0, 15), "in", 1, 0)
    await item.tick(at(0, 15, 45))
    assert said(item) == []


async def test_si_aceptas_el_marcador_si_avisa_los_goles():
    espn = LiveEspn(live_game("2", BRIGHTON, "337", at(0, 15), "in", 0, 0))
    item = goals_director(espn)
    await item.tick()
    said(item)
    assert "0-0" in (await item.respond("sí"))["es"]
    espn.live = live_game("2", BRIGHTON, "337", at(0, 15), "in", 1, 0)
    await item.tick(at(0, 15, 45))
    assert said(item)[0]["es"].startswith("¡Gol de Brighton")


async def test_ausente_se_entera_al_volver_con_el_marcador_acumulado():
    item, espn = await warned_match()
    item.initiative.value = False
    espn.live = live_game("2", BRIGHTON, "337", at(0, 15), "in", 1, 0)
    assert await item.tick(at(0, 15, 40)) is None
    item.initiative.value = True
    expire_live(item)
    espn.live = live_game("2", BRIGHTON, "337", at(0, 15), "in", 2, 0)
    await item.tick(at(0, 15, 50))
    assert said(item)[0]["es"] == "Cambió el marcador: Brighton & Hove Albion 2-0 Brentford."


@pytest.mark.parametrize("text", ["no me avises de goles", "sin goles", "desactiva los goles"])
async def test_se_puede_apagar(text):
    item, espn = await warned_match()
    assert "no te aviso" in (await item.respond(text))["es"]
    espn.live = live_game("2", BRIGHTON, "337", at(0, 15), "in", 1, 0)
    assert await item.tick(at(0, 15, 40)) is None
    assert "te aviso" in (await item.respond("avísame de los goles"))["es"]
    await item.tick(at(0, 15, 41))
    assert said(item)[0]["es"].startswith("¡Gol")


async def test_sin_partido_en_juego_no_consulta_el_marcador():
    espn = LiveEspn(scheduled())
    item = goals_director(espn, at(0, 9))
    await item.tick()
    await item.tick(at(0, 10))
    assert not any("/eng.1/scoreboard" in url for url in espn.calls)


async def test_tras_el_partido_deja_de_consultar():
    item, espn = await warned_match()
    espn.live = live_game("2", BRIGHTON, "337", at(0, 15), "in", 0, 0)
    await item.tick(at(0, 19))
    assert not any("/eng.1/scoreboard" in url for url in espn.calls)


async def test_marcador_caido_no_rompe_los_avisos():
    item, espn = await warned_match()

    def broken(request):
        return httpx.Response(500) if request.url.path.endswith("/eng.1/scoreboard") else Espn.__call__(espn, request)

    item.client.http = httpx.AsyncClient(transport=httpx.MockTransport(broken))
    assert await item.tick(at(0, 15, 40)) is None


# Ficha de una partida y abrir juegos

def test_ficha_con_su_historia():
    from core.widgets import session_widget
    memory = MemoryStore(":memory:")
    played(memory, "Age", -1, 2)
    played(memory, "Age", -3, 1)
    stats = memory.game_stats(MONDAY.date())[0]
    widget = session_widget("Age", 3600, 3600, stats, "/media/x")
    assert widget["total"] == "3 h" and widget["sessions"] == 2 and widget["average"] == "1 h 30 min" and widget["longest"] == "2 h" and not widget["record"] and len(widget["days"]) == 14 and widget["open"] is False
    assert session_widget("Age", 7200, 7200, stats)["record"]


def test_primera_partida_no_es_un_record():
    from core.widgets import session_widget
    widget = session_widget("Nuevo", 600, 600)
    assert not widget["record"] and widget["sessions"] == 1 and widget["total"] == "10 min" and widget["days"] == []


async def test_portada_de_steam_por_la_tienda(tmp_path):
    from tools.media import MediaStore
    asked = []

    def steam(request):
        asked.append(request.url.host)
        if request.url.host == "store.steampowered.com":
            assert request.url.params["appids"] == "3551340" and request.url.params["filters"] == "basic"
            return httpx.Response(200, json={"3551340": {"success": True, "data": {"header_image": "https://shared.akamai.steamstatic.com/x/header.jpg"}}}, headers={"content-type": "application/json"})
        return httpx.Response(200, content=b"jpg", headers={"content-type": "image/jpeg"})

    media = MediaStore(tmp_path, transport=httpx.MockTransport(steam), public_check=lambda host: True)
    path = media.register_steam("3551340")
    assert media.register_steam("../x") is None
    assert (await media.get(path.rsplit("/", 1)[1])) == (b"jpg", "image/jpeg")
    assert asked == ["store.steampowered.com", "shared.akamai.steamstatic.com"]


async def test_steam_sin_portada_es_un_error_controlado(tmp_path):
    from tools.media import MediaError, MediaStore
    media = MediaStore(tmp_path, transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"1": {"success": False}})), public_check=lambda host: True)
    with pytest.raises(MediaError):
        await media.get(media.register_steam("1").rsplit("/", 1)[1])


class FmGame:
    id, name, source, ref, aliases = "steam:3551340", "Football Manager 26", "steam", "3551340", ("fm", "fm26", "fm 26", "football manager")


@pytest.mark.parametrize("target, found", [("football manager 26", True), ("Football Managear 26", True), ("football manajer", True), ("fm26", True), ("fm", True), ("football", True), ("baloncesto", False), ("mi trabajo", False)])
def test_catalogo_entiende_lo_que_whisper_oye_casi_bien(target, found):
    from tools.games import Catalog
    assert bool(Catalog([FmGame]).find(target)) is found


@pytest.mark.parametrize("text", ["Abre, Football Manager, 26", "abre football manager 26", "Abrefootball Manager", "Abre Football Managear 26", "Rina, abre, fm26."])
async def test_abrir_con_comas_y_palabras_pegadas(text, tmp_path):
    from core.game_comments import CommentBank
    from core.games import GameDirector
    from tools.games import Catalog
    opened = []
    memory = MemoryStore(":memory:")
    games = GameDirector(memory, catalog=Catalog([FmGame]), launcher=opened.append, bank=CommentBank(tmp_path, None, "", {"neutral"}, seed=1), config={"resume_window_seconds": 600, "end_misses": 2, "launch_wait_seconds": 600, "brief_session_seconds": 120})
    assert games.respond(text) and opened == [FmGame]


@pytest.mark.parametrize("text", ["abrelatas", "abrelo", "abre la ventana", "abreme la puerta"])
async def test_abrir_otras_cosas_no_abre_un_juego(text, tmp_path):
    from core.game_comments import CommentBank
    from core.games import GameDirector
    from tools.games import Catalog
    opened = []
    games = GameDirector(MemoryStore(":memory:"), catalog=Catalog([FmGame]), launcher=opened.append, bank=CommentBank(tmp_path, None, "", {"neutral"}, seed=1), config={"resume_window_seconds": 600, "end_misses": 2, "launch_wait_seconds": 600, "brief_session_seconds": 120})
    games.respond(text)
    assert opened == []


# Bancos para todos los juegos

async def test_banco_solo_con_nombre_del_juego_y_caracter(tmp_path):
    seen = []

    class Claude:
        async def structured(self, prompt, model, system, schema, **options):
            seen.append((prompt, system, options))
            lines = [{"expression": "neutral", "ja": "いいね。", "es": f"Bien {index}."} for index in range(8)]
            return {"open": lines, "close": lines}

    game_item = type("Game", (), {"id": "steam:1", "name": "Hades"})()
    bank = CommentBank(tmp_path, Claude(), "sonnet", {"neutral"}, seed=1)
    await bank.ensure(game_item, "carácter")
    await bank.ensure(game_item, "carácter")
    assert bank.has_bank(game_item) and len(seen) == 1 and "Hades" in seen[0][0] and seen[0][1] == "carácter" and "Sebas" not in seen[0][1] and not seen[0][2].get("tools")


# Dentro de la conversación

def conversation():
    memory = MemoryStore(":memory:")
    sports = SportsDirector(memory, SportsClient(transport=httpx.MockTransport(Espn())), seed=1, clock=lambda: MONDAY)
    llm = FakeLlm(GOOD)
    return Orchestrator(llm, FakeVoice(), memory, 16, seed=1, sports=sports), llm


@pytest.mark.parametrize("text, kind", [("¿qué hay hoy?", "today"), ("apunta comprar café", "today"), ("mis juegos", "games"), ("avísame cuando salga GTA 6", "games")])
async def test_no_consume_el_modelo(text, kind):
    orchestrator, llm = conversation()
    events, audio = await collect(orchestrator, text)
    assert llm.calls == 0 and events[-1]["widget"]["type"] == kind and audio


async def test_abrir_mis_juegos_no_intenta_abrir_un_juego():
    orchestrator, _ = conversation()
    events, _ = await collect(orchestrator, "abre mis juegos")
    assert events[-1]["widget"]["type"] == "games"
