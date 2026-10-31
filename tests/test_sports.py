"""Pruebas de la Fase B2: tablas, líderes, F1, mis equipos, noticias y avisos, con ESPN y Claude simulados."""
import asyncio
import datetime
import json
import re
from pathlib import Path

import httpx
import pytest

from claude.cli import ClaudeError
from core.game_comments import valid_lines
from core.orchestrator import Orchestrator
from core.sports import SportsDirector
from memory.store import MemoryStore
from test_backend import FakeLlm, FakeVoice, GOOD, collect
from tools.sports import SportsClient, parse_nba_leaders, parse_race, parse_soccer_leaders, parse_standings, race_name

MONDAY = datetime.datetime(2026, 11, 2, 9, 0).astimezone()
BRIGHTON, CRISTAL = "331", "2673"


def at(day_offset, hour, minute=0, base=MONDAY):
    return (base + datetime.timedelta(days=day_offset)).replace(hour=hour, minute=minute)


def utc(moment):
    return moment.astimezone(datetime.UTC).strftime("%Y-%m-%dT%H:%MZ")


def stats(**values):
    return [{"name": key, "displayValue": str(value)} for key, value in values.items()]


def soccer_entry(team_id, name, rank, points, zone=None):
    entry = {"team": {"id": team_id, "displayName": name, "abbreviation": name[:3].upper(), "logos": [{"href": f"https://a.espncdn.com/i/teamlogos/soccer/500/{team_id}.png"}]},
             "stats": stats(rank=rank, points=points, gamesPlayed=9, wins=6, ties=1, losses=2, pointDifferential="+5")}
    if zone:
        entry["note"] = {"description": zone, "color": "#81D6AC"}
    return entry


PREMIER_TABLE = {"children": [{"name": "2026-27 English Premier League", "standings": {"entries": [
    soccer_entry("382", "Manchester City", 1, 21, "Champions League"), soccer_entry(BRIGHTON, "Brighton & Hove Albion", 3, 19), soccer_entry("9", "Burnley", 20, 2, "Relegation"),
]}}]}
NBA_TABLE = {"children": [
    {"name": "Eastern Conference", "standings": {"entries": [
        {"team": {"id": "17", "displayName": "Brooklyn Nets", "abbreviation": "BKN"}, "stats": stats(playoffSeed=15, wins=0, losses=5, winPercent=".000", gamesBehind="4.5", streak="L5")},
        {"team": {"id": "8", "displayName": "Detroit Pistons", "abbreviation": "DET"}, "stats": stats(playoffSeed=1, wins=5, losses=0, winPercent="1.000", gamesBehind="-", streak="W5")},
    ]}},
    {"name": "Western Conference", "standings": {"entries": [
        {"team": {"id": "13", "displayName": "Los Angeles Lakers", "abbreviation": "LAL"}, "stats": stats(playoffSeed=1, wins=4, losses=1, winPercent=".800", gamesBehind="-", streak="W2")},
    ]}},
]}
F1_TABLE = {"children": [
    {"name": "Driver Standings", "standings": {"entries": [{"athlete": {"id": "5829", "displayName": "Kimi Antonelli", "abbreviation": "ANT", "flag": {"href": "https://a.espncdn.com/i/teamlogos/countries/500/ita.png"}}, "stats": stats(rank=1, championshipPts=365)}]}},
    {"name": "Constructor Standings", "standings": {"entries": [{"team": {"id": "106893", "displayName": "Mercedes", "abbreviation": "LP", "color": "00D2BE"}, "stats": stats(rank=1, points=607)}]}},
]}
SOCCER_LEADERS = {"stats": [
    {"name": "goalsLeaders", "leaders": [{"displayValue": "Matches: 8, Goals: 9", "value": 9.0, "athlete": {"displayName": "Erling Haaland", "team": {"displayName": "Manchester City", "abbreviation": "MNC", "logos": [{"href": "https://a.espncdn.com/i/teamlogos/soccer/500/382.png"}]}}}]},
    {"name": "assistsLeaders", "leaders": [{"displayValue": "Matches: 8, Assists: 4", "value": 4.0, "athlete": {"displayName": "Pascal Gross", "team": {"displayName": "Brighton", "abbreviation": "BHA"}}}]},
    {"name": "otros", "leaders": []},
]}


def nba_leaders(name, points, rebounds, assists):
    return {"categories": [{"name": "general", "names": ["gamesPlayed", "avgRebounds"]}, {"name": "offensive", "names": ["avgPoints", "avgAssists"]}],
            "athletes": [{"athlete": {"displayName": name, "teamShortName": "LAL", "teamLogos": [{"href": "https://a.espncdn.com/i/teamlogos/nba/500/lal.png"}]},
                          "categories": [{"totals": ["5", rebounds]}, {"totals": [points, assists]}]}]}


def game(game_id, home, away, kickoff, state="pre", league="Premier League", home_score=None, away_score=None, name="STATUS_SCHEDULED"):
    def side(team_id, where, score):
        data = {"id": team_id, "homeAway": where, "team": {"id": team_id, "displayName": NAMES[team_id], "abbreviation": NAMES[team_id][:3].upper(), "logos": [{"href": f"https://a.espncdn.com/i/teamlogos/soccer/500/{team_id}.png"}]}}
        if score is not None:
            data["score"] = {"displayValue": str(score), "value": float(score)}
        return data

    return {"id": game_id, "date": utc(kickoff), "league": {"name": league},
            "competitions": [{"status": {"type": {"state": state, "name": name, "completed": state == "post"}}, "competitors": [side(home, "home", home_score), side(away, "away", away_score)]}]}


NAMES = {BRIGHTON: "Brighton & Hove Albion", CRISTAL: "Sporting Cristal", "2922": "Getafe", "337": "Brentford", "2674": "Alianza Lima"}


def race(race_id, name, sessions, podium=None):
    def competition(kind, moment, state):
        data = {"date": utc(moment), "type": {"abbreviation": kind}, "status": {"type": {"state": state}}, "competitors": []}
        if kind == "Race" and podium:
            data["competitors"] = [{"order": index + 1, "athlete": {"displayName": driver}} for index, driver in enumerate(podium)]
        return data

    return {"id": race_id, "name": name, "circuit": {"fullName": "Autódromo", "address": {"city": "Ciudad de México", "country": "México"}},
            "competitions": [competition(*item) for item in sessions]}


class Espn:
    """Responde como la API según la ruta. Cuenta las llamadas para probar la caché."""

    def __init__(self, played=None, coming=None, races=(), fail=False):
        self.played, self.coming, self.races, self.fail, self.calls = played or {}, coming or {}, list(races), fail, []

    def __call__(self, request):
        path = request.url.path
        self.calls.append(str(request.url))
        if self.fail:
            return httpx.Response(500)
        if path.endswith("/standings"):
            return httpx.Response(200, json=NBA_TABLE if "/nba/" in path else F1_TABLE if "/f1/" in path else PREMIER_TABLE)
        if path.endswith("/statistics"):
            return httpx.Response(200, json=SOCCER_LEADERS)
        if path.endswith("/byathlete"):
            sort = request.url.params["sort"]
            return httpx.Response(200, json=nba_leaders({"offensive.avgPoints:desc": "Luka Doncic", "general.avgRebounds:desc": "Domantas Sabonis", "offensive.avgAssists:desc": "Trae Young"}[sort], "36.2", "13.0", "11.0"))
        if match := re.search(r"/teams/(\d+)/schedule$", path):
            source = self.coming if request.url.params.get("fixture") else self.played
            return httpx.Response(200, json={"events": source.get(match[1], [])})
        if path.endswith("/teams"):
            league = path.split("/")[-2]
            teams = {"eng.1": [("331", "Brighton & Hove Albion", "Brighton"), ("359", "Arsenal", "Arsenal")], "per.1": [("2673", "Sporting Cristal", "Cristal")], "uefa.champions": [("2250", "Sporting CP", "Sporting")]}.get(league, [])
            return httpx.Response(200, json={"sports": [{"leagues": [{"teams": [{"team": {"id": a, "displayName": b, "shortDisplayName": c, "logos": [{"href": f"https://a.espncdn.com/i/teamlogos/soccer/500/{a}.png"}]}} for a, b, c in teams]}]}]})
        if path.endswith("/f1/scoreboard"):
            return httpx.Response(200, json={"events": self.races})
        if path.endswith("/scoreboard"):
            return httpx.Response(200, json={"events": []})
        return httpx.Response(404)


class Presence:
    def __init__(self, present=True):
        self.value = present

    def present(self, now):
        return self.value


class FakeClaude:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    async def news_search(self, topic):
        self.calls.append(topic)
        if self.fail:
            raise ClaudeError("sin cuota")
        return [{"title": f"Noticia de {topic}", "source": "RPP", "date": "2026-11-01", "url": "https://rpp.pe/x", "image": None}], "Resumen."


class FakeDelegate(FakeClaude):
    claude = True


def make(espn=None, now=MONDAY, present=True, greeted=True, delegate=None, media=None):
    memory = MemoryStore(":memory:")
    if greeted:
        memory.set_setting("initiative_greeted", now.date().isoformat())
    item = SportsDirector(memory, SportsClient(transport=httpx.MockTransport(espn or Espn())), seed=1, clock=lambda: now, delegate=delegate, media=media)
    item.notices, item.initiative = asyncio.Queue(), Presence(present)
    return item


def said(item):
    found = []
    while not item.notices.empty():
        found.append(item.notices.get_nowait()["say"])
    return found


# Lectura de ESPN

def test_tabla_de_futbol():
    group = parse_standings(PREMIER_TABLE, "soccer")[0]
    assert group["columns"] == ["PJ", "G", "E", "P", "DG", "Pts"]
    first, _, last = group["rows"]
    assert first["name"] == "Manchester City" and first["cells"] == ["9", "6", "1", "2", "+5", "21"] and first["zone"] == "Champions League" and first["color"] == "#81D6AC"
    assert last["zone"] == "Descenso" and last["rank"] == 20


def test_la_nba_llega_desordenada_y_se_ordena():
    groups = parse_standings(NBA_TABLE, "basketball")
    assert [group["name"] for group in groups] == ["Conferencia Este", "Conferencia Oeste"]
    assert [row["name"] for row in groups[0]["rows"]] == ["Detroit Pistons", "Brooklyn Nets"] and groups[0]["rows"][0]["cells"][:2] == ["5", "0"]


def test_f1_pilotos_y_constructores():
    drivers, constructors = parse_standings(F1_TABLE, "racing")
    assert drivers["name"] == "Pilotos" and drivers["rows"][0]["name"] == "Kimi Antonelli" and drivers["rows"][0]["cells"] == ["365"] and "ita.png" in drivers["rows"][0]["logo"]
    assert constructors["name"] == "Constructores" and constructors["rows"][0]["cells"] == ["607"] and constructors["rows"][0]["color"] == "#00D2BE"


def test_grupos_de_copa_en_espanol():
    data = {"children": [{"name": "Group A", "standings": {"entries": [soccer_entry("1", "Equipo", 1, 3)]}}, {"name": "Vacío", "standings": {"entries": []}}]}
    assert [group["name"] for group in parse_standings(data, "soccer")] == ["Grupo A"]


def test_lideres():
    goals, assists = parse_soccer_leaders(SOCCER_LEADERS)
    assert goals["name"] == "Goleadores" and goals["rows"][0]["value"] == "9" and goals["rows"][0]["detail"] == "8 PJ" and goals["rows"][0]["team"] == "Manchester City"
    assert assists["rows"][0]["name"] == "Pascal Gross"
    nba = parse_nba_leaders(nba_leaders("Luka Doncic", "36.2", "8.0", "9.0"), "Puntos", "offensive", "avgPoints")
    assert nba["rows"][0]["value"] == "36.2" and "lal.png" in nba["rows"][0]["logo"]


def test_carrera_con_sesiones_en_hora_local_y_podio():
    item = parse_race(race("1", "GP de México", [("FP1", at(-1, 12), "post"), ("Qual", at(0, 16), "post"), ("Race", at(1, 15), "post")], ["Kimi Antonelli", "Charles Leclerc", "Lando Norris"]))
    assert [session["name"] for session in item["sessions"]] == ["Práctica 1", "Clasificación", "Carrera"]
    assert item["sessions"][2]["time"] == "15:00" and item["sessions"][2]["day"] == at(1, 15).date().isoformat()
    assert item["podium"][0] == "Kimi Antonelli" and item["place"] == "Ciudad de México, México"


@pytest.mark.parametrize("name, expected", [("Qatar Airways Australian Grand Prix", "Australian GP"), ("Qatar Airways Qatar Grand Prix", "Qatar GP"), ("Mexico City Grand Prix", "Mexico City GP"),
                                             ("Moët & Chandon Belgian Grand Prix", "Belgian GP"), ("Singapore Airlines Singapore Grand Prix", "Singapore GP"), ("Monaco Grand Prix", "Monaco GP")])
def test_nombre_de_carrera_sin_patrocinador(name, expected):
    assert race_name(name) == expected


async def test_calendario_de_equipo_incluye_otras_competiciones():
    espn = Espn(played={BRIGHTON: [game("1", BRIGHTON, "337", at(-3, 10), "post", home_score=2, away_score=1)]},
                coming={BRIGHTON: [game("2", "2922", BRIGHTON, at(3, 15), league="UEFA Conference League"), game("3", BRIGHTON, "337", at(6, 9))]})
    games = await SportsClient(transport=httpx.MockTransport(espn)).team_games(BRIGHTON)
    assert [item["id"] for item in games] == ["1", "2", "3"]
    assert games[0]["homeScore"] == "2" and games[0]["label"] == "Final" and games[1]["league"] == "UEFA Conference League" and games[1]["homeId"] == "2922"
    assert any("/soccer/all/teams/331/schedule" in url for url in espn.calls)


async def test_cache_y_datos_viejos_si_espn_falla():
    espn = Espn()
    client = SportsClient(transport=httpx.MockTransport(espn))
    league = client.config["leagues"][0]
    first = await client.standings(league)
    await client.standings(league)
    assert len(espn.calls) == 1
    client.cache[("standings", league["id"])] = (0, first)
    espn.fail = True
    assert await client.standings(league) == first


# Órdenes

@pytest.mark.parametrize("text", ["¿cómo va la Premier League?", "como va la premier", "Rina, ¿cómo va la Premier?", "tabla de la premier", "clasificación de la premier", "posiciones de la premier", "¿quién va primero en la premier?"])
async def test_como_va_la_liga_muestra_la_tabla(text):
    reply = await make().respond(text)
    assert reply["widget"] == {"type": "sports", "open": True, "title": "Deportes", "league": "eng.1", "tab": "table"}
    assert reply["es"].startswith("Manda Manchester City con 21 puntos.") and "Brighton & Hove Albion va 3.º con 19." in reply["es"]


@pytest.mark.parametrize("text", ["¿cómo va el partido de la premier?", "partidos de la premier", "¿cómo va el proyecto?", "hola", "no sé cómo va todo esto de la premier con tantos partidos que hay este mes tan raro"])
async def test_no_confunde_otras_frases(text):
    assert await make().respond(text) is None


@pytest.mark.parametrize("text, expected", [
    ("¿quién va de goleador en la premier?", "Goleadores: Erling Haaland, con 9."), ("máximo goleador de la premier", "Goleadores: Erling Haaland, con 9."),
    ("máximo asistente de la premier", "Asistencias: Pascal Gross, con 4."), ("líderes de la nba", "Puntos por partido: Luka Doncic, con 36.2."),
    ("rebotes de la nba", "Rebotes por partido: Domantas Sabonis, con 13.0."), ("asistencias de la nba", "Asistencias por partido: Trae Young, con 11.0."),
])
async def test_lideres_por_voz(text, expected):
    reply = await make().respond(text)
    assert reply["es"] == expected and reply["widget"]["tab"] == "leaders"


async def test_goleador_sin_liga_usa_la_ultima_o_pregunta():
    item = make()
    assert (await item.respond("¿quién va de goleador?"))["es"] == "¿De qué liga?"
    await item.respond("como va la premier")
    assert "Haaland" in (await item.respond("¿quién va de goleador?"))["es"]


async def test_nba_tabla_por_conferencia():
    reply = await make().respond("cómo va la NBA")
    assert reply["es"] == "Conferencia Este: Detroit Pistons. Conferencia Oeste: Los Angeles Lakers." and reply["widget"]["league"] == "nba"


@pytest.mark.parametrize("text", ["y la NBA.", "¿y la NBA?", "Rina, y la nba", "la NBA", "NBA", "ahora la nba", "de la nba"])
async def test_seguimiento_con_solo_el_nombre_de_la_liga(text):
    item = make()
    await item.respond("¿Me podrías decir cómo va la Premier League?")
    reply = await item.respond(text)
    assert reply["widget"]["league"] == "nba" and reply["widget"]["tab"] == "table" and reply["widget"]["open"]


async def test_seguimiento_conserva_lo_que_mirabas():
    item = make()
    await item.respond("goleadores de la premier")
    reply = await item.respond("y la NBA")
    assert reply["widget"] == {"type": "sports", "open": True, "title": "Deportes", "league": "nba", "tab": "leaders"}
    await item.view("per.1", "matches")  # También cuenta lo que abriste con el ratón.
    assert (await item.respond("y la premier"))["widget"]["tab"] == "matches"
    assert (await item.respond("y la f1"))["widget"]["tab"] == "calendar"
    assert (await item.respond("y la premier"))["widget"]["tab"] == "matches"


async def test_seguimiento_cambia_de_pestana_en_la_misma_liga():
    item = make()
    await item.respond("como va la premier")
    assert (await item.respond("y los partidos"))["widget"] == {"type": "sports", "open": True, "title": "Deportes", "league": "eng.1", "tab": "matches"}
    assert (await item.respond("y las noticias"))["widget"]["tab"] == "news"
    assert (await item.respond("y la tabla"))["widget"]["tab"] == "table"


async def test_seguimiento_caduca_y_sin_contexto_no_se_inventa():
    now = [MONDAY]
    memory = MemoryStore(":memory:")
    item = SportsDirector(memory, SportsClient(transport=httpx.MockTransport(Espn())), seed=1, clock=lambda: now[0])
    assert await item.respond("y los partidos") is None
    await item.respond("goleadores de la premier")
    now[0] = MONDAY + datetime.timedelta(minutes=11)
    assert await item.respond("y los partidos") is None
    assert (await item.respond("y la NBA"))["widget"]["tab"] == "table"  # Pasado el rato, lo normal es la tabla.


@pytest.mark.parametrize("text", ["y la nba me encanta", "¿te gusta la NBA?", "no me importa la nba"])
async def test_mencionar_una_liga_no_es_un_seguimiento(text):
    assert await make().respond(text) is None


def test_gemma_no_promete_lo_que_no_puede_hacer():
    prompt = (Path(__file__).resolve().parents[1] / "persona" / "prompt.txt").read_text(encoding="utf-8")
    assert "約束しない" in prompt


@pytest.mark.parametrize("text", ["cómo va la f1", "clasificación de la fórmula 1", "campeonato de pilotos"])
async def test_f1_tabla(text):
    reply = await make().respond(text)
    assert reply["es"] == "Lidera Kimi Antonelli con 365 puntos." and reply["widget"] == {"type": "sports", "open": True, "title": "Deportes", "league": "f1", "tab": "table"}


async def test_proxima_carrera_con_fecha_del_codigo():
    espn = Espn(races=[race("1", "GP de EE. UU.", [("Race", at(-7, 15), "post")], ["Antonelli"]), race("2", "GP de México", [("Qual", at(0, 16), "pre"), ("Race", at(1, 15), "pre")])])
    reply = await make(espn).respond("¿cuándo es la próxima carrera?")
    assert reply["es"] == "La próxima carrera es GP de México, mañana a las 15:00." and "明日" in reply["ja"] and reply["widget"]["tab"] == "calendar"


async def test_temporada_terminada():
    reply = await make(Espn(races=[race("1", "GP", [("Race", at(-7, 15), "post")], ["Antonelli"])])).respond("próxima carrera")
    assert reply["es"].startswith("Ya terminaron")


@pytest.mark.parametrize("text", ["¿cuándo juega mi equipo?", "cuándo juegan mis equipos", "fixture de mis equipos", "próximos partidos de mis equipos", "mis equipos"])
async def test_mi_fixture(text):
    espn = Espn(coming={CRISTAL: [game("9", CRISTAL, "2674", at(5, 15), league="Liga 1")], BRIGHTON: [game("2", "2922", BRIGHTON, at(3, 15), league="UEFA Conference League")]})
    reply = await make(espn).respond(text)
    assert reply["es"] == "Brighton juega el jueves 5 contra Getafe, a las 15:00." and reply["widget"]["tab"] == "fixture"


@pytest.mark.parametrize("text", ["cuándo juega Brighton", "¿cuándo juega el Brighton?", "próximo partido de Cristal", "fixture de Cristal"])
async def test_fixture_de_un_favorito(text):
    espn = Espn(coming={CRISTAL: [game("9", CRISTAL, "2674", at(5, 15), league="Liga 1")], BRIGHTON: [game("2", "2922", BRIGHTON, at(3, 15))]})
    reply = await make(espn).respond(text)
    assert reply["widget"]["league"] == "mine" and ("Cristal juega" in reply["es"] or "Brighton juega" in reply["es"])


async def test_equipo_que_no_sigo_lo_atiende_el_tablero():
    assert await make().respond("cuándo juega Arsenal") is None


async def test_aplazado_no_cuenta_como_proximo():
    espn = Espn(coming={BRIGHTON: [game("2", "2922", BRIGHTON, at(3, 15), name="STATUS_POSTPONED"), game("3", BRIGHTON, "337", at(6, 9))]})
    item = make(espn)
    item._save_favorites([{"id": BRIGHTON, "name": "Brighton & Hove Albion", "short": "Brighton", "league": "eng.1"}])
    assert "Brentford" in (await item.respond("cuándo juega mi equipo"))["es"]


# Mis equipos

def test_equipos_iniciales():
    assert {team["short"] for team in make().favorites()} == {"Cristal", "Brighton"}


@pytest.mark.parametrize("text", ["mi equipo es el Arsenal", "mi otro equipo es Arsenal", "añade a Arsenal a mis equipos", "sigo a Arsenal"])
async def test_anadir_equipo(text):
    item = make()
    reply = await item.respond(text)
    assert reply["es"] == "Listo, Arsenal ya está en tus equipos." and {team["short"] for team in item.favorites()} == {"Cristal", "Brighton", "Arsenal"}
    await item.respond(text)
    assert len(item.favorites()) == 3


async def test_nombre_ambiguo_pregunta_y_no_guarda():
    item = make()
    reply = await item.respond("mi equipo es Sporting")
    assert "Sporting Cristal" in reply["es"] and "Sporting CP" in reply["es"] and len(item.favorites()) == 2 and reply["widget"]["tab"] == "teams"


async def test_equipo_desconocido():
    item = make()
    assert (await item.respond("mi equipo es Patito FC"))["es"] == "No encuentro ese equipo." and len(item.favorites()) == 2


@pytest.mark.parametrize("text", ["quita a Brighton de mis equipos", "ya no sigo a Brighton", "borra a Brighton de mis equipos"])
async def test_quitar_equipo(text):
    item = make()
    assert "Brighton" in (await item.respond(text))["es"] and [team["short"] for team in item.favorites()] == ["Cristal"]


async def test_acciones_de_la_app_solo_con_ids_de_espn():
    item = make()
    await item.act("add", "999999")
    await item.act("add", {"id": "x"})
    assert len(item.favorites()) == 2
    await item.act("add", "359")
    assert item.favorites()[-1]["name"] == "Arsenal"
    await item.act("remove", "359")
    assert len(item.favorites()) == 2


# Avisos: hoy o mañana, nunca antes

def coming(*games_):
    return Espn(coming={BRIGHTON: list(games_)})


async def test_partido_hoy_avisa_con_rival_y_hora():
    item = make(coming(game("2", "2922", BRIGHTON, at(0, 15), league="UEFA Conference League")))
    await item.tick()
    reply = said(item)[0]
    assert reply["es"] == "Hoy juega Brighton contra Getafe a las 15:00, por UEFA Conference League."
    assert "ブライトン" in reply["ja"] and "15時" in reply["ja"] and "今日" in reply["ja"]
    assert reply["widget"]["open"] is False and reply["plain"]


async def test_voz_sin_letras_latinas_ni_rival():
    item = make(coming(game("2", "2922", BRIGHTON, at(0, 15))))
    await item.tick()
    assert not re.search(r"[A-Za-z]", said(item)[0]["ja"])


async def test_partido_manana_avisa():
    item = make(coming(game("2", BRIGHTON, "337", at(1, 9, 30))))
    await item.tick()
    reply = said(item)[0]
    assert reply["es"].startswith("Mañana juega Brighton contra Brentford a las 09:30") and "9時30分" in reply["ja"] and "明日" in reply["ja"]


@pytest.mark.parametrize("days", [2, 3, 5, 12])
async def test_si_falta_mas_no_dice_nada(days):
    item = make(coming(game("2", BRIGHTON, "337", at(days, 15))))
    assert await item.tick() is None and said(item) == []


async def test_lunes_con_partido_el_sabado_y_el_viernes_si_avisa():
    espn = coming(game("2", BRIGHTON, "337", at(5, 15)))
    item = make(espn)
    await item.tick()
    assert said(item) == []
    friday = at(4, 9)
    item.clock = lambda: friday
    item.memory.set_setting("initiative_greeted", friday.date().isoformat())
    await item.tick()
    assert said(item)[0]["es"].startswith("Mañana juega")


async def test_cada_aviso_una_sola_vez():
    item = make(coming(game("2", BRIGHTON, "337", at(0, 15))))
    await item.tick()
    await item.tick()
    assert len(said(item)) == 1


async def test_recordatorio_30_minutos_antes():
    espn = coming(game("2", BRIGHTON, "337", at(0, 15)))
    item = make(espn)
    await item.tick()
    said(item)
    assert await item.tick(at(0, 14, 29)) is None
    await item.tick(at(0, 14, 31))
    assert said(item)[0]["es"] == "En 29 minutos juega Brighton contra Brentford."
    assert await item.tick(at(0, 14, 40)) is None


async def test_si_abres_poco_antes_no_avisa_dos_veces():
    item = make(coming(game("2", BRIGHTON, "337", at(0, 9, 15))))
    await item.tick()
    assert said(item)[0]["es"].startswith("Hoy juega")
    assert await item.tick(at(0, 9, 5)) is None


async def test_si_ya_termino_pregunta_antes_de_destripar():
    item = make(Espn(played={BRIGHTON: [game("2", BRIGHTON, "337", at(0, 7), "post", home_score=2, away_score=1)]}))
    await item.tick()
    reply = said(item)[0]
    assert reply["es"] == "Brighton contra Brentford ya terminó. ¿Quieres el resultado?" and "2" not in reply["es"]
    answer = await item.respond("sí")
    assert "Brighton & Hove Albion 2-1 Brentford" in answer["es"]


async def test_si_ya_empezo_ofrece_el_marcador():
    item = make(Espn(played={BRIGHTON: [game("2", BRIGHTON, "337", at(0, 8), "in", home_score=1, away_score=0)]}))
    await item.tick()
    assert said(item)[0]["es"].endswith("ya empezó. ¿Quieres el marcador?")
    assert "1-0" in (await item.respond("dale"))["es"]


async def test_decir_otra_cosa_retira_la_oferta():
    item = make(Espn(played={BRIGHTON: [game("2", BRIGHTON, "337", at(0, 7), "post", home_score=2, away_score=1)]}))
    await item.tick()
    await item.respond("hola")
    assert await item.respond("sí") is None


async def test_calendario_viejo_no_dice_hoy_juega_si_ya_paso_la_hora():
    item = make(coming(game("2", BRIGHTON, "337", at(0, 8))))
    await item.tick()
    assert "ya empezó" in said(item)[0]["es"]


@pytest.mark.parametrize("status", ["STATUS_POSTPONED", "STATUS_CANCELED"])
async def test_aplazado_no_avisa(status):
    item = make(coming(game("2", BRIGHTON, "337", at(0, 15), name=status)))
    assert await item.tick() is None


async def test_ayer_no_cuenta():
    item = make(Espn(played={BRIGHTON: [game("2", BRIGHTON, "337", at(-1, 15), "post", home_score=0, away_score=0)]}))
    assert await item.tick() is None


@pytest.mark.parametrize("options", [{"present": False}, {"greeted": False}])
async def test_espera_al_saludo_y_a_que_estes(options):
    espn = coming(game("2", BRIGHTON, "337", at(0, 15)))
    item = make(espn, **options)
    assert await item.tick() is None
    item.initiative.value = True
    item.memory.set_setting("initiative_greeted", MONDAY.date().isoformat())
    await item.tick()
    assert said(item)[0]["es"].startswith("Hoy juega")  # No se perdió: se dice en cuanto se puede.


async def test_de_madrugada_no_avisa():
    night = at(0, 3)
    item = make(coming(game("2", BRIGHTON, "337", at(0, 15))), now=night)
    assert await item.tick() is None


async def test_si_espn_falla_no_inventa_y_reintenta():
    espn = coming(game("2", BRIGHTON, "337", at(0, 15)))
    espn.fail = True
    item = make(espn)
    assert await item.tick() is None
    espn.fail = False
    await item.tick()
    assert said(item)[0]["es"].startswith("Hoy juega")


async def test_dos_equipos_el_mismo_dia_en_una_sola_frase():
    espn = Espn(coming={BRIGHTON: [game("2", BRIGHTON, "337", at(0, 15))], CRISTAL: [game("9", CRISTAL, "2674", at(1, 15), league="Liga 1")]})
    item = make(espn)
    await item.tick()
    found = said(item)
    assert len(found) == 1 and "Hoy juega Brighton" in found[0]["es"] and "Mañana juega Cristal" in found[0]["es"]


async def test_equipo_quitado_deja_de_avisar():
    item = make(coming(game("2", BRIGHTON, "337", at(0, 15))))
    await item.respond("ya no sigo a Brighton")
    assert await item.tick() is None


async def test_f1_clasificacion_y_carrera_pero_no_practicas():
    espn = Espn(races=[race("7", "GP de México", [("FP3", at(0, 11), "pre"), ("Qual", at(0, 16), "pre"), ("Race", at(1, 15), "pre")])])
    item = make(espn)
    item._save_favorites([])
    item.memory.set_setting("sports_favorites", "[]")
    await item.tick()
    reply = said(item)[0]
    assert "Hoy es la clasificación de GP de México, a las 16:00." in reply["es"] and "Mañana es la carrera de GP de México, a las 15:00." in reply["es"]
    assert "Práctica" not in reply["es"] and "予選" in reply["ja"] and "決勝" in reply["ja"]
    assert await item.tick() is None


async def test_nba_nunca_avisa():
    espn = Espn()
    item = make(espn)
    item.memory.set_setting("sports_favorites", "[]")
    assert await item.tick() is None and not any("/nba/" in url for url in espn.calls)


def test_frases_validas_para_la_voz():
    groups = json.loads((Path(__file__).resolve().parents[1] / "persona" / "avisos_deportes.json").read_text(encoding="utf-8"))
    for group in groups.values():
        for line in group["lines"]:
            clean = re.sub(r"\{\w\}", "", line["ja"])
            assert valid_lines([{"expression": group["expression"], "ja": clean, "es": line["es"]}], {group["expression"]}, 60, 200), line


# Vistas del widget

class Media:
    def register(self, url):
        return f"/media/{abs(hash(url))}" if url else None

    def register_page(self, url):
        return None


async def test_vista_de_tabla_marca_mi_equipo_y_nunca_pasa_urls_de_fuera():
    data = await make(media=Media()).view("eng.1", "table")
    rows = data["groups"][0]["rows"]
    assert rows[1]["favorite"] and not rows[0]["favorite"] and rows[0]["logo"].startswith("/media/")
    assert data["leagues"][0]["id"] == "mine" and any(item["id"] == "f1" for item in data["leagues"]) and any(item["id"] == "nba" for item in data["leagues"])


async def test_vista_de_lideres_y_calendario():
    espn = Espn(races=[race("1", "GP pasado", [("Race", at(-7, 15), "post")], ["Antonelli", "Leclerc", "Norris"]), race("2", "GP de México", [("Race", at(1, 15), "pre")])])
    item = make(espn)
    assert (await item.view("nba", "leaders"))["categories"][1]["rows"][0]["name"] == "Domantas Sabonis"
    calendar = await item.view("f1", "calendar")
    assert calendar["next"]["name"] == "GP de México" and calendar["last"]["podium"][0] == "Antonelli" and calendar["races"][0]["done"] and not calendar["races"][1]["done"]


async def test_liga_1_avisa_que_no_hay_acumulado():
    assert "acumulado" in (await make().view("per.1", "table"))["note"]


async def test_vista_de_mis_equipos():
    espn = Espn(played={BRIGHTON: [game("1", BRIGHTON, "337", at(-3, 10), "post", home_score=2, away_score=1)]}, coming={BRIGHTON: [game("2", "2922", BRIGHTON, at(3, 15))]})
    data = await make(espn).view("mine", "fixture")
    brighton = next(row for row in data["fixtures"] if row["id"] == BRIGHTON)
    assert [match["id"] for match in brighton["next"]] == ["2"] and [match["id"] for match in brighton["last"]] == ["1"]
    assert data["title"] == "Mis equipos"
    found = await make().view("mine", "teams", "ars")
    assert [team["name"] for team in found["results"]] == ["Arsenal"]
    assert (await make().view("mine", "teams", "brighton"))["results"] == []  # Ya lo sigues.


@pytest.mark.parametrize("league, tab", [("nada", "table"), ("eng.1", "otra"), ("mine", "otra")])
async def test_vista_desconocida(league, tab):
    assert (await make().view(league, tab))["error"]


async def test_vista_con_espn_caido():
    assert (await make(Espn(fail=True)).view("eng.1", "table"))["error"]


# Noticias

async def test_noticias_una_busqueda_y_se_guardan():
    delegate = FakeDelegate()
    item = make(delegate=delegate)
    first = await item.view("nba", "news")
    second = await item.view("nba", "news")
    assert first["headlines"][0]["title"] == "Noticia de NBA" and first["note"] == "Resumen." and second["headlines"] == first["headlines"] and delegate.calls == ["NBA"]
    await item.view("nba", "news", force=True)
    assert len(delegate.calls) == 2


async def test_noticias_caducan():
    delegate = FakeDelegate()
    item = make(delegate=delegate)
    await item.news("NBA")
    key = "sports_news_nba"
    entry = json.loads(item.memory.get_setting(key))
    entry["at"] -= 7 * 3600
    item.memory.set_setting(key, json.dumps(entry))
    await item.news("NBA")
    assert len(delegate.calls) == 2


async def test_dos_pedidos_a_la_vez_una_sola_busqueda():
    delegate = FakeDelegate()
    item = make(delegate=delegate)
    await asyncio.gather(item.news("NBA"), item.news("NBA"))
    assert delegate.calls == ["NBA"]


async def test_noticias_de_mi_equipo_solo_envian_su_nombre():
    delegate = FakeDelegate()
    data = await make(delegate=delegate).view("mine", "news", BRIGHTON)
    assert delegate.calls == ["Brighton & Hove Albion, equipo de Premier League"] and data["selected"] == BRIGHTON


async def test_si_claude_falla_quedan_las_anteriores():
    delegate = FakeDelegate()
    item = make(delegate=delegate)
    await item.news("NBA")
    delegate.fail = True
    answer = await item.news("NBA", force=True)
    assert answer["stale"] and answer["headlines"]
    assert (await item.news("F1"))["error"]


async def test_sin_claude_no_hay_noticias():
    assert (await make().view("nba", "news"))["error"]


# Dentro de la conversación

def conversation(espn=None):
    memory = MemoryStore(":memory:")
    sports = SportsDirector(memory, SportsClient(transport=httpx.MockTransport(espn or Espn())), seed=1, clock=lambda: MONDAY)
    llm = FakeLlm(GOOD)
    return Orchestrator(llm, FakeVoice(), memory, 16, seed=1, sports=sports), llm


@pytest.mark.parametrize("text, tab", [("¿cómo va la Premier?", "table"), ("abre deportes", "fixture"), ("noticias de mis equipos", "news")])
async def test_no_consume_el_modelo(text, tab):
    orchestrator, llm = conversation()
    events, audio = await collect(orchestrator, text)
    assert llm.calls == 0 and events[-1]["widget"]["tab"] == tab and audio


async def test_abrir_deportes_no_abre_un_juego():
    orchestrator, _ = conversation()
    events, _ = await collect(orchestrator, "abre deportes")
    assert events[-1]["widget"]["type"] == "sports"


async def test_conversacion_normal_sigue_al_modelo():
    orchestrator, llm = conversation()
    await collect(orchestrator, "¿cómo estás?")
    assert llm.calls == 1


async def test_aviso_entregado_con_voz_y_sin_abrir_el_tablero():
    orchestrator, _ = conversation(coming(game("2", BRIGHTON, "337", at(0, 15))))
    orchestrator.memory.set_setting("initiative_greeted", MONDAY.date().isoformat())
    orchestrator.initiative.connected = True
    orchestrator.initiative.idle_reader = lambda: 0
    await orchestrator.sports.tick()
    sent, audio = [], []

    async def send_json(event):
        sent.append(event)

    async def send_bytes(data):
        audio.append(data)

    await orchestrator.deliver(orchestrator.notices.get_nowait(), send_json, send_bytes)
    assert sent[-1]["es"].startswith("Hoy juega Brighton") and sent[-1]["widget"]["open"] is False and audio and sent[-1]["notice"]
