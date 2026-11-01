"""Pruebas de anime, calendario de juegos, ofertas y sus avisos, sin red: todas las respuestas son simuladas."""
import asyncio
import datetime
import json
from pathlib import Path

import httpx
import pytest

from core.orchestrator import Orchestrator
from core.releases import ReleaseTracker
from core.today import TodayDirector
from core.upcoming import UpcomingDirector, load_config, next_season, search_terms, season_of, start_label, store_options, title_score, wanted_day, wanted_month, wanted_season
from memory.store import MemoryStore
from test_backend import FakeLlm, FakeVoice, GOOD
from test_sports import Presence, said
from tools.anime import AniListClient, parse_media
from tools.feeds import RETRY_S, FeedCache, FeedError
from tools.game_stores import GameStores, money, parse_prices, parse_release, parse_steam_upcoming, parse_wiki_releases
from tools.games import Catalog, Game, normalize
from tools.media import MediaStore

LIMA = datetime.timezone(datetime.timedelta(hours=-5))
NOW = datetime.datetime(2026, 11, 2, 9, 0, tzinfo=LIMA)  # Lunes, en la temporada de otoño.
TODAY = NOW.date()


def stamp(day_offset, hour, minute=0):
    return int((NOW + datetime.timedelta(days=day_offset)).replace(hour=hour, minute=minute).timestamp())


def anime(media_id, title, popularity=50000, status="RELEASING", episodes=12, next_at=None, next_episode=6, english=None, start=None, adult=False):
    return {"id": media_id, "title": {"romaji": title, "english": english, "native": None}, "synonyms": [], "format": "TV", "status": status, "episodes": episodes, "season": "FALL", "seasonYear": 2026,
            "startDate": start or {"year": 2026, "month": 10, "day": 3}, "coverImage": {"medium": f"https://s4.anilist.co/{media_id}.jpg"}, "siteUrl": f"https://anilist.co/anime/{media_id}", "averageScore": 80, "popularity": popularity,
            "isAdult": adult, "nextAiringEpisode": {"episode": next_episode, "airingAt": next_at} if next_at else None}


CLOVER = anime(195604, "Black Clover 2nd Season", english="Black Clover Season 2", next_at=stamp(5, 9), popularity=102567, episodes=None)
OLD_CLOVER = anime(97940, "Black Clover", status="FINISHED", popularity=600608, episodes=170)
DIARIES = anime(195516, "Kusuriya no Hitorigoto 3rd Season", english="The Apothecary Diaries Season 3", next_at=stamp(0, 11), popularity=108141)
TINY = anime(1, "Corto Desconocido", popularity=40, next_at=stamp(0, 12))
SCHEDULE = [{"episode": 6, "airingAt": stamp(0, 11), "media": DIARIES}, {"episode": 1, "airingAt": stamp(0, 12), "media": TINY}, {"episode": 6, "airingAt": stamp(5, 9), "media": CLOVER},
            {"episode": 1, "airingAt": stamp(1, 20), "media": anime(3, "Estreno Nuevo", next_at=stamp(1, 20), next_episode=1)}]
WINTER = [anime(177704, "MASHLE 3", status="NOT_YET_RELEASED", start={"year": 2027, "month": 1, "day": None}, popularity=41390, episodes=None),
          anime(4, "Love Live! Nuevo", status="NOT_YET_RELEASED", start={"year": 2027, "month": 1, "day": 10}, popularity=3000, episodes=None)]
FALL = [DIARIES, CLOVER, anime(5, "Tercero", next_at=stamp(2, 10))]
STEAM_ROW = """<a href="https://store.steampowered.com/app/{app}/X/?snr=1" data-ds-appid="{app}" data-ds-descids="[{desc}]" class="search_result_row">
<div class="search_capsule"><img src="https://shared.akamai.steamstatic.com/{app}/capsule.jpg"></div>
<span class="title">{title}</span><div class="search_released responsive_secondrow">{date}</div></a>"""
COMING = "".join(STEAM_ROW.format(app=app, desc=desc, title=title, date=date) for app, desc, title, date in [
    (4530370, "", "Football Manager 27", "10 Nov, 2026"), (2, "1,5", "Juego Sexual", "11 Nov, 2026"), (3, "5", "Juego Maduro", "12 Nov, 2026"), (4, "", "Sin Dia", "Q1 2027"), (5, "", "Hollow &amp; Light", "20 Dec, 2026")])
WISHED = STEAM_ROW.format(app=6, desc="", title="Fable", date="23 Feb, 2027") + STEAM_ROW.format(app=7, desc="", title="Deadlock", date="Coming soon")
WIKI = """==October–December==
{| class="wikitable"
|-
| November 19
| ''[[Grand Theft Auto VI]]''
| PS5, XBX/S
| Original
| Action-adventure
| colspan="2" | [[Rockstar Games]]
| <ref>{{#invoke:cite|web|title=GTA}}</ref>
|-
| November 19
| ''Evil Origin''
| WIN
| Original
| RPG
| colspan="2" | Kevin Musto
| <ref group="‡">{{#invoke:cite|web|url=https://store.steampowered.com/app/3666820/Evil_Origin/}}</ref>
|-
| November 20
| ''[[Un Port]]''
| NS2
| Port
| RPG
|-
| November 21
| ''Pequeño Sin Articulo''
| PS5
| Original
| RPG
|}"""


class Web:
    """Las API simuladas. Guarda cada petición: las pruebas comprueban qué sale de la máquina."""

    def __init__(self):
        self.requests = []
        self.down = set()
        self.percent = {"3159330": 60}

    def __call__(self, request):
        self.requests.append(request)
        host = request.url.host
        if host in self.down:
            return httpx.Response(503)
        if host == "graphql.anilist.co":
            return self._anilist(json.loads(request.content))
        if host == "store.steampowered.com":
            return self._steam(request)
        if host == "www.cheapshark.com":
            return self._cheapshark(request)
        if host == "en.wikipedia.org":
            return httpx.Response(200, json={"parse": {"wikitext": WIKI if request.url.params["page"].endswith("2026") else ""}})
        return httpx.Response(404)

    def _anilist(self, body):
        query, variables = body["query"], body["variables"]
        if "airingSchedules" in query:
            rows = [row for row in SCHEDULE if variables["start"] < row["airingAt"] < variables["end"]]
            return httpx.Response(200, json={"data": {"Page": {"pageInfo": {"hasNextPage": False}, "airingSchedules": rows}}})
        if "id_in" in query:
            rows = [row for row in [*FALL, *WINTER] if row["id"] in variables["ids"]]
        elif "search:" in query:
            wanted = normalize(variables["search"])
            pool = [row for row in [CLOVER, OLD_CLOVER, DIARIES] if row["status"] in variables["status"]]
            rows = [row for row in pool if wanted in normalize(row["title"]["romaji"]) or wanted in normalize(row["title"]["english"] or "")]
        else:
            rows = WINTER if variables["season"] == "WINTER" else FALL if variables["season"] == "FALL" else []
        return httpx.Response(200, json={"data": {"Page": {"pageInfo": {"hasNextPage": False}, "media": rows}}})

    def _steam(self, request):
        path, params = request.url.path, request.url.params
        if path.startswith("/search/results"):
            return httpx.Response(200, json={"success": 1, "results_html": COMING if params["filter"] == "popularcomingsoon" else WISHED})
        if path.endswith("storesearch/"):
            games = [(3159330, "Assassin’s Creed Shadows"), (3362570, "Assassin's Creed Shadows - Premium Starter Pack"), (1030300, "Hollow Knight: Silksong"), (1158310, "Crusader Kings III"), (9, "Black Clover Quartet Knights"),
                     (4356430, "NBA 2K27"), (4357610, "NBA 2K27 Hall of Fame Pass: Season 2"), (4357600, "NBA 2K27 Pro Pass: Season 2"), (2050650, "Resident Evil 4"), (418370, "Resident Evil 7 Biohazard"), (3764200, "Resident Evil Requiem")]
            wanted = normalize(params["term"])
            found = [(app, name) for app, name in games if wanted in normalize(name) or (wanted == "nba 2k 27" and "2K27" in name)]
            if wanted == "civ 7":  # La tienda entiende lo que Rina no puede comparar.
                found = [(1295660, "Sid Meier's Civilization VII"), (5032500, "Sid Meier's Civilization® VII: Earthrise")]
            return httpx.Response(200, json={"items": [{"type": "app", "id": app, "name": name, "tiny_image": f"https://shared.akamai.steamstatic.com/{app}.jpg", "price": self._search_price(app)} for app, name in found]})
        if path.endswith("featuredcategories"):
            return httpx.Response(200, json={"specials": {"items": [{"id": 77, "name": "Destacado", "discounted": True, "discount_percent": 50, "original_price": 2000, "final_price": 1000, "currency": "PEN", "small_capsule_image": "https://shared.akamai.steamstatic.com/77.jpg"}]}})
        if params.get("filters") == "release_date":
            app = params["appids"]
            return httpx.Response(200, json={app: {"success": True, "data": {"release_date": {"coming_soon": app == "4530370", "date": "10 Nov, 2026" if app == "4530370" else "19 Mar, 2025"}}}})
        answer = {}
        for app in params["appids"].split(","):
            percent = self.percent.get(app, 0)
            answer[app] = {"success": True, "data": {"price_overview": {"currency": "PEN", "initial": 25900, "final": 25900 - 25900 * percent // 100, "discount_percent": percent, "final_formatted": "x"}}}
        return httpx.Response(200, json=answer)

    def _search_price(self, app):
        percent = self.percent.get(str(app), 0)
        initial = 25900 if percent else 26000
        return {"currency": "PEN", "initial": initial, "final": initial - initial * percent // 100}

    def _cheapshark(self, request):
        path, params = request.url.path, request.url.params
        if path.endswith("/stores"):
            return httpx.Response(200, json=[{"storeID": "3", "storeName": "GreenManGaming"}])
        if "steamAppID" in params:
            return httpx.Response(200, json=[{"gameID": "42"}])
        return httpx.Response(200, json={"cheapestPriceEver": {"price": "25.20"}, "deals": [{"storeID": "3", "dealID": "abc", "price": "25.20", "retailPrice": "69.99"}]})


def director(web=None, config=None, wiki="", releases=True, clock=None, games=None, folder=None):
    web = web or Web()
    memory = MemoryStore(":memory:")
    transport = httpx.MockTransport(web)
    tracker = ReleaseTracker(memory, clock=clock or (lambda: NOW), seed=1) if releases else None
    item = UpcomingDirector(memory, AniListClient(transport=transport), GameStores("pe", transport=transport, wiki_contact=wiki), tracker, games, MediaStore("/nonexistent", transport=transport, public_check=lambda host: True),
                            config or load_config(), FeedCache(folder), seed=1, clock=clock or (lambda: NOW))
    item.notices, item.initiative = asyncio.Queue(), Presence(True)
    memory.set_setting("initiative_greeted", TODAY.isoformat())
    return item, web


# Órdenes: por verbo y referencia, con lo que transcribe Whisper

@pytest.mark.parametrize("text, tab, value", [
    ("¿Qué anime sale hoy?", "week", "2026-11-02"), ("que anime sale hoy", "week", "2026-11-02"), ("Rina, ¿qué animes salen hoy?", "week", "2026-11-02"), ("¿Qué ánime hay hoy?", "week", "2026-11-02"),
    ("muéstrame los capítulos de hoy", "week", "2026-11-02"), ("qué capítulos salen mañana", "week", "2026-11-03"), ("¿Hay anime el viernes?", "week", "2026-11-06"), ("dime qué episodios salen el sábado", "week", "2026-11-07"),
    ("calendario de anime", "week", "2026-11-02"), ("El calendario de anime.", "week", "2026-11-02"), ("agenda de anime", "week", "2026-11-02"), ("horario de animes de la semana", "week", "2026-11-02"), ("abre el calendario de anime", "week", "2026-11-02"),
    ("qué se estrena hoy", "week", "2026-11-02"), ("¿Me puedes mostrar el anime de esta semana?", "week", "2026-11-02"),
])
async def test_ordenes_de_dias_de_anime(text, tab, value):
    item, _ = director()
    reply = await item.respond(text)
    assert reply["widget"]["type"] == "anime" and reply["widget"]["open"] and reply["widget"]["tab"] == tab and reply["widget"]["day"] == value


@pytest.mark.parametrize("text, season", [
    ("estrenos del próximo invierno", "WINTER-2027"), ("Estrenos del invierno", "WINTER-2027"), ("qué se estrena en primavera", "SPRING-2027"), ("¿qué anime sale en verano?", "SUMMER-2027"), ("anime de la próxima temporada", "WINTER-2027"),
    ("próxima temporada de anime", "WINTER-2027"), ("anime de esta temporada", "FALL-2026"), ("animes de la temporada actual", "FALL-2026"), ("anime de la temporada", "FALL-2026"), ("estrenos del otoño de 2027", "FALL-2027"), ("estrenos del próximo otoño", "FALL-2027"),
    ("temporada de invierno 2027 de anime", "WINTER-2027"), ("qué anime hay en otoño", "FALL-2026"), ("anime de la temporada pasada", "SUMMER-2026"),
])
async def test_ordenes_de_temporadas(text, season):
    item, _ = director()
    reply = await item.respond(text)
    assert reply["widget"]["type"] == "anime" and reply["widget"]["tab"] == "seasons" and reply["widget"]["season"] == season


async def test_y_en_verano_sigue_la_conversacion_de_anime():
    item, _ = director()
    assert await item.respond("y en verano") is None  # Sin hablar antes de anime no significa nada.
    await item.respond("anime de esta temporada")
    assert (await item.respond("y en verano"))["widget"]["season"] == "SUMMER-2027"


@pytest.mark.parametrize("text, month", [
    ("¿qué juegos salen este mes?", "2026-11"), ("que juegos salen este mes", "2026-11"), ("juegos de diciembre", "2026-12"), ("¿Qué videojuegos salen en diciembre?", "2026-12"), ("calendario de juegos", "2026-11"),
    ("próximos lanzamientos", "2026-11"), ("Rina, muéstrame los próximos juegos", "2026-11"), ("qué juegos salen en febrero", "2027-02"), ("juegos del mes que viene", "2026-12"), ("lanzamientos de setiembre", "2027-09"),
])
async def test_ordenes_de_calendario_de_juegos(text, month):
    item, _ = director()
    reply = await item.respond(text)
    assert reply["widget"]["type"] == "games" and reply["widget"]["tab"] == "calendar" and reply["widget"]["month"] == month


@pytest.mark.parametrize("text", ["ofertas de mis juegos", "¿Hay ofertas de mis juegos?", "mis ofertas", "qué juegos están en oferta", "hay descuentos", "muéstrame las rebajas", "los descuentos de steam", "dime las ofertas"])
async def test_ordenes_de_ofertas(text):
    item, _ = director()
    reply = await item.respond(text)
    assert reply["widget"]["type"] == "games" and reply["widget"]["tab"] == "deals" and reply["widget"]["open"]


@pytest.mark.parametrize("text", [
    "sigue trabajando", "sigue con la música", "sigue la canción", "sigue así", "sigue contando", "sigue adelante", "qué anime me recomiendas", "¿cuál es tu anime favorito?", "vi un anime hoy", "me gusta el anime",
    "el anime de ayer fue bueno", "ayer jugué un juego", "me hicieron una oferta de trabajo", "ofertas de trabajo", "abre el juego", "juegos", "hola", "cuéntame del anime de hoy", "¿cuándo sale el sol?", "cuánto cuesta un café",
    "quita la música", "deja de seguir algo que no existe", "qué estrenos de cine hay", "qué haré este verano",
])
async def test_la_conversacion_no_es_una_orden(text):
    item, _ = director()
    assert await item.respond(text) is None


@pytest.mark.parametrize("text", ["sigue trabajando", "sigue con la música", "qué anime me recomiendas", "hola", "qué tal"])
async def test_lo_que_no_es_orden_no_sale_a_la_red(text):
    item, web = director()
    await item.respond(text)
    assert web.requests == []


async def test_una_frase_muy_larga_es_conversacion():
    item, _ = director()
    assert await item.respond("qué anime sale hoy " + "y además te cuento una historia larguísima que no tiene nada que ver " * 2) is None


# Capítulo concreto y zona horaria

@pytest.mark.parametrize("text", ["¿Cuándo sale el próximo capítulo de Black Clover?", "cuando sale el capitulo de black clover", "qué día sale Black Clover", "a qué hora sale Black Clover", "cuándo sale el episodio de Black Clover", "cuándo toca el nuevo capítulo de Black Clover"])
async def test_cuando_sale_un_capitulo(text):
    item, _ = director()
    reply = await item.respond(text)
    assert "capítulo 6" in reply["es"] and "Black Clover Season 2" in reply["es"] and "09:00" in reply["es"] and "sábado 7" in reply["es"]


async def test_la_voz_no_lee_nombres_latinos_pero_el_subtitulo_si():
    item, _ = director()
    reply = await item.respond("cuándo sale el capítulo de Black Clover")
    assert "Black" not in reply["ja"] and "Clover" not in reply["ja"] and "Black Clover" in reply["es"]


async def test_capitulo_de_una_serie_sin_emision():
    item, _ = director()
    item.cache.saved["anime_week"] = {"at": item.cache.clock(), "value": []}
    reply = await item._when_searched("Kusuriya", NOW, True)
    assert "capítulo 6" in reply["es"]  # En emisión: da su próximo capítulo aunque no salga esta semana.

    async def finished(name):
        return [], [parse_media(OLD_CLOVER)]

    item.anime.search = finished
    assert "no tiene capítulos programados" in (await item.respond("cuándo sale el capítulo de Black Clover"))["es"]


async def test_capitulo_de_algo_que_no_existe():
    item, _ = director()
    assert "No encontré" in (await item.respond("cuándo sale el capítulo de algo inexistente"))["es"]


async def test_cuando_sale_un_juego_del_calendario_no_gasta_claude():
    item, _ = director()
    reply = await item.respond("¿Cuándo sale Football Manager 27?")
    assert reply["widget"]["type"] == "release" and reply["widget"]["days"] == 8 and "10/11/2026" in reply["es"]
    assert reply["widget"]["sources"][0]["title"] == "Steam"


async def test_cuando_sale_algo_desconocido_lo_atiende_la_busqueda():
    item, _ = director()
    assert await item.respond("¿Cuándo sale Half Life 3?") is None


async def test_la_hora_es_la_de_lima_aunque_la_maquina_tenga_otra_zona():
    item, _ = director()
    view = await item.anime_view("week")
    # 11:00 en Lima son las 16:00 UTC: se calcula con la zona del reloj.
    assert view["rows"][0]["time"] == "11:00" and view["rows"][0]["title"] == "The Apothecary Diaries Season 3"
    tokyo = datetime.timezone(datetime.timedelta(hours=9))
    other, _ = director(clock=lambda: NOW.astimezone(tokyo))
    assert (await other.anime_view("week", day="2026-11-03"))["rows"][0]["time"] == "01:00"  # Allí ya es el día siguiente.


async def test_un_capitulo_de_madrugada_cae_en_su_dia_local():
    item, _ = director()
    late = int(datetime.datetime(2026, 11, 3, 0, 30, tzinfo=LIMA).timestamp())
    entry = {"episode": 2, "at": late, "media": parse_media(DIARIES)}
    view = item._week_view([entry], "2026-11-03", NOW)
    assert view["selected"] == "2026-11-03" and view["rows"][0]["time"] == "00:30"


# Temporadas y fechas

@pytest.mark.parametrize("month, season, year", [(1, "WINTER", 2026), (3, "WINTER", 2026), (4, "SPRING", 2026), (7, "SUMMER", 2026), (10, "FALL", 2026), (12, "FALL", 2026)])
def test_temporada_de_cada_mes(month, season, year):
    assert season_of(datetime.date(2026, month, 15)) == (season, year)


def test_siguiente_temporada_cruza_el_ano():
    assert next_season("FALL", 2026) == ("WINTER", 2027) and next_season("WINTER", 2027, -1) == ("FALL", 2026) and next_season("FALL", 2026, 4) == ("FALL", 2027)


@pytest.mark.parametrize("plain, today, wanted", [
    ("proximo invierno", datetime.date(2026, 11, 1), ("WINTER", 2027)), ("invierno", datetime.date(2027, 2, 1), ("WINTER", 2027)), ("proximo invierno", datetime.date(2027, 2, 1), ("WINTER", 2028)),
    ("verano", datetime.date(2026, 3, 1), ("SUMMER", 2026)), ("primavera", datetime.date(2026, 12, 31), ("SPRING", 2027)), ("verano 2028", datetime.date(2026, 3, 1), ("SUMMER", 2028)), ("verano pasado", datetime.date(2026, 11, 1), ("SUMMER", 2026)),
    ("invierno pasado", datetime.date(2026, 2, 1), ("WINTER", 2025)), ("temporada pasada", datetime.date(2026, 1, 15), ("FALL", 2025)), ("temporada", datetime.date(2026, 12, 31), ("FALL", 2026)),
])
def test_temporada_pedida(plain, today, wanted):
    assert wanted_season(plain, today) == wanted


def test_dias_y_meses_pedidos():
    assert wanted_day("hoy", TODAY) == TODAY and wanted_day("manana", TODAY) == TODAY + datetime.timedelta(days=1) and wanted_day("pasado manana", TODAY) == TODAY + datetime.timedelta(days=2)
    assert wanted_day("el lunes", TODAY) == TODAY and wanted_day("el domingo", TODAY).day == 8 and wanted_day("la semana", TODAY) is None
    assert wanted_month("enero", datetime.date(2026, 12, 1)) == "2027-01" and wanted_month("proximo mes", datetime.date(2026, 12, 1)) == "2027-01" and wanted_month("este mes", TODAY) == "2026-11"


def test_lo_anunciado_dice_solo_lo_que_se_sabe():
    assert start_label({"year": 2027, "month": 1, "day": 10}) == "10 ene" and start_label({"year": 2027, "month": 1}) == "Enero" and start_label({"year": 2027}) == "Sin fecha" and start_label(None) == "Sin fecha"


@pytest.mark.parametrize("wanted, title, score", [
    ("Fable", "Fable", 3), ("gta 6", "Grand Theft Auto VI", 3), ("GTA VI", "Grand Theft Auto VI", 3), ("gta seis", "Grand Theft Auto VI", 3), ("black clover", "Black Clover Season 2", 2), ("crusader kings 3", "Crusader Kings III", 3),
    ("baldurs gate", "Baldur's Gate 3", 2), ("assassins creed shadows", "Assassin’s Creed Shadows", 3), ("una", "Una historia", 0), ("gta 5", "Grand Theft Auto VI", 0), ("el sol", "Half-Life", 0), ("", "Fable", 0),
])
def test_coincidencia_de_titulos(wanted, title, score):
    assert title_score(wanted, title) == score


# AniList

def test_anilist_sin_titulo_ni_adultos():
    assert parse_media(anime(1, "X", adult=True)) is None and parse_media({"id": 1}) is None and parse_media(None) is None
    row = parse_media(CLOVER)
    assert row["title"] == "Black Clover Season 2" and "Black Clover 2nd Season" in row["names"]


async def test_anilist_recorre_las_paginas():
    pages = []

    def handler(request):
        page = json.loads(request.content)["variables"]["page"]
        pages.append(page)
        return httpx.Response(200, json={"data": {"Page": {"pageInfo": {"hasNextPage": page < 5}, "media": [anime(page, f"Serie {page}")]}}})

    rows = await AniListClient(httpx.MockTransport(handler)).season("FALL", 2026, 2)
    assert pages == [1, 2] and len(rows) == 2  # Con el límite configurado, aunque haya más.


@pytest.mark.parametrize("response", [httpx.Response(429, headers={"Retry-After": "60"}), httpx.Response(500), httpx.Response(200, text="<html>"), httpx.Response(200, json={"data": None}), httpx.Response(200, json={"errors": [{}]})])
async def test_anilist_que_falla_da_feederror(response):
    with pytest.raises(FeedError):
        await AniListClient(httpx.MockTransport(lambda request: response)).airing(1, 2)


async def test_a_anilist_no_salen_datos_de_sebas():
    item, web = director()
    item.memory.set_preference("nombre", "Sebas", "explicit", None)
    await item.respond("calendario de anime")
    await item.respond("sigue The Apothecary Diaries")
    body = "".join(request.content.decode() for request in web.requests)
    assert "Sebas" not in body and not any("authorization" in request.headers for request in web.requests)


# Steam

@pytest.mark.parametrize("text, day, label", [("3 Nov, 2026", "2026-11-03", None), ("Nov 3, 2026", "2026-11-03", None), ("November 2026", None, "2026-11"), ("Q1 2027", None, "T1 2027"), ("2027", None, "2027"), ("Coming soon", None, None), ("To be announced", None, None), ("", None, None), (None, None, None), ("31 Feb, 2027", None, None)])
def test_fechas_de_steam(text, day, label):
    assert parse_release(text) == (day, label)


def test_filas_de_steam_sin_contenido_sexual():
    rows = parse_steam_upcoming(COMING)
    names = [row["name"] for row in rows]
    assert "Juego Sexual" not in names and "Juego Maduro" in names and "Hollow & Light" in names
    assert rows[0]["appid"] == 4530370 and rows[0]["day"] == "2026-11-10" and rows[0]["image"].endswith("capsule.jpg")


def test_steam_que_cambia_de_forma_no_rompe():
    assert parse_steam_upcoming("<html>nada</html>") == [] and parse_steam_upcoming(None) == []


def test_precios():
    prices = parse_prices({"1": {"success": True, "data": {"price_overview": {"currency": "PEN", "initial": 25900, "final": 10360, "discount_percent": 60}}}, "2": {"success": True, "data": []}, "3": {"success": False}})
    assert prices["1"]["percent"] == 60 and prices["2"] is None and prices["3"] is None
    assert money(10360, "PEN") == "S/ 103.60" and money(1999, "USD") == "$ 19.99"


async def test_el_mejor_precio_de_otras_tiendas():
    best = await GameStores(transport=httpx.MockTransport(Web())).best_price(3159330)
    assert best["store"] == "GreenManGaming" and best["atLowest"] and best["price"] == 25.2


# Wikipedia

def test_wikipedia_solo_filas_con_dia_y_sin_ports():
    rows = {row["name"]: row for row in parse_wiki_releases(WIKI, 2026)}
    gta = rows["Grand Theft Auto VI"]
    assert gta["day"] == "2026-11-19" and gta["notable"] and gta["platforms"] == ["PS5", "Xbox"] and gta["url"].endswith("/Grand_Theft_Auto_VI") and "Un Port" not in rows
    assert not rows["Evil Origin"]["notable"] and rows["Evil Origin"]["appid"] == 3666820


async def test_sin_contacto_no_se_consulta_wikipedia():
    web = Web()
    item, _ = director(web)
    await item.respond("calendario de juegos")
    assert not any(request.url.host == "en.wikipedia.org" for request in web.requests)


async def test_con_contacto_se_identifica_y_trae_lo_de_consola():
    web = Web()
    item, _ = director(web, wiki="alguien@example.org")
    view = await item.games_view("calendar")
    wiki = next(request for request in web.requests if request.url.host == "en.wikipedia.org")
    assert "alguien@example.org" in wiki.headers["user-agent"] and view["wikipedia"]
    names = [row["name"] for row in view["rows"]]
    # Con artículo propio o tienda de Steam. Los títulos menores de solo consola, no.
    assert "Grand Theft Auto VI" in names and "Evil Origin" in names and "Pequeño Sin Articulo" not in names


# Caché

async def test_la_cache_sirve_lo_ultimo_si_la_fuente_cae(tmp_path):
    moment = [1000.0]
    cache = FeedCache(tmp_path, clock=lambda: moment[0])
    calls = []

    async def good():
        calls.append("ok")
        return [1, 2]

    async def bad():
        calls.append("bad")
        raise FeedError("caída")

    assert await cache.get("x", 60, good) == [1, 2]
    assert await cache.get("x", 60, good) == [1, 2] and len(calls) == 1
    moment[0] += 61
    assert await cache.get("x", 60, bad) == [1, 2]
    assert await cache.get("x", 60, bad) == [1, 2] and calls.count("bad") == 1  # No insiste en cada comprobación.
    moment[0] += RETRY_S
    assert await cache.get("x", 60, good) == [1, 2] and calls[-1] == "ok"


async def test_la_cache_sobrevive_a_un_reinicio(tmp_path):
    async def fetch():
        return {"a": 1}

    await FeedCache(tmp_path).get("y", 60, fetch)

    async def down():
        raise FeedError("caída")

    assert await FeedCache(tmp_path).get("y", 60, down) == {"a": 1} and FeedCache(tmp_path).peek("y") == {"a": 1}


async def test_sin_nada_guardado_el_fallo_se_nota():
    async def down():
        raise FeedError("caída")

    cache = FeedCache()
    with pytest.raises(FeedError):
        await cache.get("z", 60, down)
    with pytest.raises(FeedError):  # En reposo: no vuelve a consultar.
        await cache.get("z", 60, down)


async def test_dos_vistas_a_la_vez_hacen_una_consulta():
    calls = []

    async def slow():
        calls.append(1)
        await asyncio.sleep(0)
        return "dato"

    cache = FeedCache()
    assert await asyncio.gather(cache.get("k", 60, slow), cache.get("k", 60, slow)) == ["dato", "dato"] and len(calls) == 1


async def test_vista_vieja_responde_al_momento_y_renueva_detras():
    moment = [0.0]
    cache = FeedCache(clock=lambda: moment[0])
    answers = iter(["viejo", "nuevo"])

    async def fetch():
        return next(answers)

    await cache.get("k", 60, fetch)
    moment[0] = 100
    assert await cache.get("k", 60, fetch, background=True) == "viejo"
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert cache.peek("k") == "nuevo"


async def test_sin_anilist_la_vista_informa_sin_romper():
    web = Web()
    web.down.add("graphql.anilist.co")
    item, _ = director(web)
    assert (await item.anime_view("week"))["error"] and (await item.respond("calendario de anime"))["es"].startswith("Perdón")


async def test_anilist_caido_conserva_lo_ultimo():
    web = Web()
    moment = [1000.0]
    item, _ = director(web)
    item.cache = FeedCache(clock=lambda: moment[0])
    first = await item.anime_view("week")
    web.down.add("graphql.anilist.co")
    moment[0] += 4 * 3600
    assert (await item.anime_view("week"))["rows"] == first["rows"]


async def test_steam_caido_quedan_las_demas_fuentes():
    web = Web()
    web.down.add("store.steampowered.com")
    item, _ = director(web, wiki="alguien@example.org")
    assert [row["name"] for row in (await item.games_view("calendar"))["rows"]][0] == "Grand Theft Auto VI"


# Seguir

async def test_sigue_un_anime_prefiere_el_que_esta_en_emision():
    item, _ = director()
    reply = await item.respond("sigue Black Clover")
    assert "Black Clover Season 2" in reply["es"] and [row["id"] for row in item.followed()] == [195604] and reply["widget"]["open"] is False


@pytest.mark.parametrize("text", ["sigue Black Clover", "Rina, sigue Black Clover", "sigue el anime Black Clover", "quiero seguir Black Clover", "sigue a Black Clover", "avísame de los capítulos de Black Clover", "avísame cuando salga el capítulo de Black Clover", "agrega Black Clover a mis animes", "sigue los capítulos de Black Clover"])
async def test_variantes_de_seguir_un_anime(text):
    item, _ = director()
    await item.respond(text)
    assert [row["id"] for row in item.followed()] == [195604]


@pytest.mark.parametrize("text", ["deja de seguir Black Clover", "ya no sigas Black Clover", "no me avises de Black Clover", "quita Black Clover de mis animes", "olvídate de Black Clover"])
async def test_variantes_de_dejar_de_seguir(text):
    item, _ = director()
    await item.respond("sigue Black Clover")
    reply = await item.respond(text)
    assert item.followed() == [] and "Dejo de seguir" in reply["es"]


async def test_seguir_dos_veces_no_duplica():
    item, _ = director()
    await item.respond("sigue Black Clover")
    assert "Ya sigo" in (await item.respond("sigue Black Clover"))["es"] and len(item.followed()) == 1


async def test_nada_se_sigue_sin_pedirlo():
    item, _ = director()
    reply = await item.respond("anime de esta temporada")
    assert item.followed() == [] and "sigue Black Clover Season 2" in reply["es"]


async def test_sigue_un_anime_terminado_lo_dice():
    item, web = director()
    web.requests.clear()
    reply = await item._follow_anime("Black Clover Quartet", explicit=True)
    assert "No encontré" in reply["es"] and item.followed() == []


async def test_sigue_algo_desconocido_sigue_la_conversacion():
    item, _ = director()
    assert await item.respond("sigue a Sporting Cristal") is None


async def test_sigue_un_juego_que_aun_no_sale_usa_el_seguimiento_de_lanzamientos():
    item, _ = director()
    reply = await item.respond("sigue Football Manager 27")
    saved = item.releases.items()[0]
    assert saved["name"] == "Football Manager 27" and saved["date"] == "2026-11-10" and saved["source"] and "10/11/2026" in reply["es"]
    assert [row["appid"] for row in item.wishlist()] == [4530370] and item.followed() == []
    assert item.releases.view()[0]["days"] == 8


async def test_el_seguimiento_con_fecha_de_calendario_no_gasta_claude():
    calls = []

    class Delegate:
        claude = object()

        async def release_search(self, name):
            calls.append(name)
            return "", "", []

    item, _ = director()
    item.releases.delegate = Delegate()
    await item.respond("sigue Football Manager 27")
    await asyncio.sleep(0)
    assert calls == [] and item.releases._due_search(TODAY) is None


async def test_el_seguimiento_de_siempre_sigue_igual():
    item, _ = director()
    item.releases.follow("Half Life 3")
    assert item.releases.items()[0]["date"] is None and item.releases._due_search(TODAY) == "half-life-3"


async def test_si_el_calendario_cambia_la_fecha_avisa_el_seguimiento():
    item, _ = director()
    await item.respond("sigue Football Manager 27")
    item.releases.notices, item.releases.initiative = item.notices, item.initiative
    item.cache.saved["game_calendar"]["value"][0]["day"] = "2026-11-20"
    assert next(row for row in item.cache.peek("game_calendar") if row["name"] == "Football Manager 27")["day"] == "2026-11-20"
    await item.tick()
    assert item.releases.items()[0]["date"] == "2026-11-20" and item.releases.items()[0]["change"] == {"from": "2026-11-10", "to": "2026-11-20"}


async def test_sigue_un_juego_ya_lanzado_va_a_la_lista_de_deseos():
    item, _ = director()
    reply = await item.respond("sigue Crusader Kings III")
    assert item.releases.items() == [] and item.wishlist()[0]["appid"] == 1158310 and reply["widget"]["tab"] == "deals"


async def test_deja_de_seguir_un_juego_lo_quita_de_todas_partes():
    item, _ = director()
    await item.respond("sigue Football Manager 27")
    reply = await item.respond("deja de seguir Football Manager 27")
    assert item.releases.items() == [] and item.wishlist() == [] and "Dejo de seguir" in reply["es"]


async def test_mismo_nombre_exacto_pregunta_y_entiende_la_respuesta():
    item, _ = director()
    both_anime = parse_media(anime(9, "Fable", next_at=stamp(1, 9)))

    async def fake(name):
        return both_anime, None

    item._anime_candidates = fake
    reply = await item.respond("sigue Fable")
    assert reply["es"].startswith("¿Fable el anime") and item.followed() == [] and item.wishlist() == []
    await item.respond("el juego")
    assert item.followed() == [] and item.releases.items()[0]["name"] == "Fable"


async def test_la_respuesta_a_la_duda_caduca_si_se_habla_de_otra_cosa():
    item, _ = director()
    item.pending = {"at": 0, "anime": parse_media(CLOVER), "game": {"name": "Fable", "coming": True}}
    assert await item.respond("hola") is None and item.pending is None


async def test_nombre_de_alias():
    item, _ = director()
    item.config = {**item.config, "aliases": {"fmb": "Black Clover"}}
    await item.respond("sigue FMB")
    assert len(item.followed()) == 1


# Añadir: Rina busca y, si no está claro, pregunta

@pytest.mark.parametrize("wanted, title, score", [("nba 2k 27", "NBA 2K27", 3), ("NBA 2K27", "NBA 2K27", 3), ("2k 27", "NBA 2K27", 2), ("nba 2k 27", "NBA 2K27 Pro Pass", 2), ("ea sports fc 26", "EA SPORTS FC™ 26", 3), ("civilization 7", "Sid Meier's Civilization® VII", 2), ("nba 2k 26", "NBA 2K27", 0)])
def test_titulos_con_otra_separacion(wanted, title, score):
    assert title_score(wanted, title) == score


def test_lo_que_se_le_pregunta_a_la_tienda():
    assert search_terms("nba dos k 27")[-1] == "nba 2k27" and search_terms("nba 2k 27") == ["nba 2k 27", "nba 2k27"] and search_terms("Hades") == ["Hades", "hades"]


def test_solo_los_juegos_entre_lo_que_da_la_tienda():
    rows = [{"name": name} for name in ("NBA 2K27", "NBA 2K27 Hall of Fame Pass: Season 2", "NBA 2K27 MyTEAM Mode", "Hades Original Soundtrack")]
    assert [row["name"] for row in store_options("nba 2k 27", rows)] == ["NBA 2K27"]
    assert [row["name"] for row in store_options("hades", [{"name": "Hades"}, {"name": "Hades II"}, {"name": "Hades Harem"}])] == ["Hades", "Hades II"]
    assert [row["name"] for row in store_options("hades harem", [{"name": "Hades"}, {"name": "Hades Harem"}])] == ["Hades", "Hades Harem"]
    assert store_options("banda sonora", []) == []
    both = [{"name": "Hollow Knight"}, {"name": "Hollow Knight: Silksong"}, {"name": "Hollow Knight Soundtrack"}]
    assert [row["name"] for row in store_options("hollow knight", both)] == ["Hollow Knight"]
    assert [row["name"] for row in store_options("hollow knight", both, addons=True)] == ["Hollow Knight", "Hollow Knight: Silksong"]


@pytest.mark.parametrize("text", ["añade nba 2k 27 a mi lista de deseos", "Añade NBA 2K27 a mi lista de deseos.", "agrega el juego nba 2k27 a mis deseados", "pon nba 2k 27 en mi lista de deseo", "agrégame nba 2k 27 a la wishlist", "avísame si baja nba 2k 27", "añade nba 2k 27 a mi lista", "quiero nba 2k 27 en mi lista de deseos"])
async def test_si_es_claro_lo_anade_y_abre_el_tablero(text):
    item, _ = director()
    reply = await item.respond(text)
    assert [row["appid"] for row in item.wishlist()] == [4356430] and reply["widget"]["open"] and reply["widget"]["tab"] == "deals" and "NBA 2K27 queda" in reply["es"] and "S/ 260.00" in reply["es"] and "NBA" not in reply["ja"]
    view = await item.games_view("deals")
    assert view["notice"]["appid"] == 4356430 and view["wish"][0]["name"] == "NBA 2K27"
    assert "notice" not in await item.games_view("deals")  # Se dice una vez.


async def test_si_hay_varios_pregunta_en_el_widget_y_no_anade_nada():
    item, _ = director()
    reply = await item.respond("añade resident evil a mi lista de deseos")
    assert item.wishlist() == [] and reply["widget"]["open"] and "¿Cuál" in reply["es"]
    view = await item.games_view("deals")
    assert [row["name"] for row in view["pick"]["options"]] == ["Resident Evil 4", "Resident Evil 7 Biohazard", "Resident Evil Requiem"] and view["pick"]["query"] == "resident evil" and view["transient"]


@pytest.mark.parametrize("answer, appid", [("el primero", 2050650), ("el segundo", 418370), ("la tercera", 3764200), ("3", 3764200), ("opción 2", 418370), ("Resident Evil Requiem", 3764200), ("el Resident Evil 7", 418370)])
async def test_responder_a_la_pregunta(answer, appid):
    item, _ = director()
    await item.respond("añade resident evil a mi lista de deseos")
    reply = await item.respond(answer)
    assert [row["appid"] for row in item.wishlist()] == [appid] and item.pick is None and reply["widget"]["open"]


@pytest.mark.parametrize("answer", ["no", "ninguno", "cancela", "olvídalo"])
async def test_cancelar_la_pregunta(answer):
    item, _ = director()
    await item.respond("añade resident evil a mi lista de deseos")
    reply = await item.respond(answer)
    assert item.wishlist() == [] and item.pick is None and "no añado" in reply["es"]


async def test_si_con_varios_opciones_vuelve_a_preguntar():
    item, _ = director()
    await item.respond("añade resident evil a mi lista de deseos")
    assert "¿Cuál" in (await item.respond("sí"))["es"] and item.wishlist() == [] and item.pick
    assert "¿Cuál" in (await item.respond("el quinto"))["es"] and item.wishlist() == []


async def test_lo_que_entiende_la_tienda_pero_no_rina_se_confirma():
    item, _ = director()
    reply = await item.respond("añade civ 7 a mi lista de deseos")
    assert item.wishlist() == [] and "¿Es Sid Meier's Civilization VII?" in reply["es"]
    await item.respond("sí")
    assert item.wishlist()[0]["appid"] == 1295660


async def test_otra_orden_durante_la_pregunta_sigue_su_camino():
    item, _ = director()
    await item.respond("añade resident evil a mi lista de deseos")
    assert (await item.respond("calendario de anime"))["widget"]["type"] == "anime" and item.pick and item.wishlist() == []
    assert await item.respond("hola") is None


async def test_la_pregunta_caduca():
    item, _ = director()
    await item.respond("añade resident evil a mi lista de deseos")
    item.pick["at"] -= 3600
    assert "pick" not in await item.games_view("deals")
    assert await item.respond("el primero") is None and item.wishlist() == []


async def test_sin_pregunta_abierta_si_y_el_primero_no_hacen_nada():
    item, web = director()
    assert await item.respond("sí") is None and await item.respond("el primero") is None and web.requests == []


async def test_ya_estaba_en_la_lista():
    item, _ = director()
    await item.respond("añade nba 2k 27 a mi lista de deseos")
    assert "ya está" in (await item.respond("añade NBA 2K27 a mi lista de deseos"))["es"] and len(item.wishlist()) == 1


async def test_a_mi_lista_sin_ningun_juego_no_es_una_orden_de_juegos():
    item, _ = director()
    assert await item.respond("añade leche a mi lista") is None


async def test_la_caja_busca_sin_anadir_y_el_clic_anade():
    item, _ = director()
    view = await item.games_view("deals", query="nba 2k 27")
    assert [row["name"] for row in view["results"]] == ["NBA 2K27"] and view["results"][0]["price"] == "S/ 260.00" and view["results"][0]["image"].startswith("/media/") and item.wishlist() == []
    await item.act("wish_pick", 4356430)
    view = await item.games_view("deals")
    assert view["wish"][0]["name"] == "NBA 2K27" and view["notice"]["text"] == "NBA 2K27 queda en tu lista de deseos." and "results" not in view
    assert (await item.games_view("deals", query="nba 2k 27"))["results"][0]["wished"]


async def test_la_caja_sin_resultados_lo_dice():
    item, _ = director()
    view = await item.games_view("deals", query="zzzz")
    assert view["results"] == [] and view["query"] == "zzzz" and item.wishlist() == []


async def test_una_letra_no_busca():
    web = Web()
    item, _ = director(web)
    await item.games_view("deals", query="n")
    assert not any(request.url.path.endswith("storesearch/") for request in web.requests)


async def test_steam_caido_al_buscar_lo_dice():
    web = Web()
    item, _ = director(web)
    await item.games_view("deals")
    web.down.add("store.steampowered.com")
    assert (await item.games_view("deals", query="hades"))["searchFailed"]
    assert (await item.respond("añade hades a mi lista de deseos"))["es"].startswith("Perdón")


async def test_el_clic_solo_acepta_lo_ofrecido():
    item, _ = director()
    await item.act("wish_pick", 4356430)
    await item.act("wish_pick", "cualquier cosa")
    assert item.wishlist() == []


async def test_el_clic_en_ninguno_cierra_la_pregunta():
    item, _ = director()
    await item.respond("añade resident evil a mi lista de deseos")
    await item.act("wish_cancel", None)
    assert "pick" not in await item.games_view("deals") and item.wishlist() == []


# Ofertas

@pytest.mark.parametrize("text", ["añade Crusader Kings III a mi lista de deseos", "agrega Crusader Kings III a mis deseados", "pon Crusader Kings III en mi lista de deseos", "avísame si baja Crusader Kings III", "avísame cuando baje de precio Crusader Kings III", "avísame cuando Crusader Kings III esté en oferta", "guarda Crusader Kings III en la wish list"])
async def test_variantes_de_lista_de_deseos(text):
    item, _ = director()
    await item.respond(text)
    assert [row["appid"] for row in item.wishlist()] == [1158310]


async def test_quitar_de_la_lista_de_deseos():
    item, _ = director()
    await item.respond("añade Crusader Kings III a mi lista de deseos")
    await item.respond("quita Crusader Kings III de mi lista de deseos")
    assert item.wishlist() == []


async def test_lista_de_deseos_elige_el_juego_y_no_su_edicion():
    item, _ = director()
    reply = await item.respond("añade Assassin's Creed Shadows a mi lista de deseos")
    assert item.wishlist()[0]["appid"] == 3159330 and "60 % de descuento" in reply["es"] and "S/ 103.60" in reply["es"]


async def test_lista_de_deseos_tiene_limite():
    item, _ = director()
    item.config = {**item.config, "wishlist_max": 0}
    assert "llena" in (await item.respond("añade Crusader Kings III a mi lista de deseos"))["es"] and item.wishlist() == []


async def test_juego_que_no_esta_en_steam():
    item, _ = director()
    reply = await item.respond("añade Bloodborne a mi lista de deseos")
    assert "No encontré" in reply["es"] and item.wishlist() == []


@pytest.mark.parametrize("text", ["¿Está en oferta Assassin's Creed Shadows?", "está Assassin's Creed Shadows en oferta", "tiene descuento Assassin's Creed Shadows", "hay oferta de Assassin's Creed Shadows", "cuánto cuesta Assassin's Creed Shadows"])
async def test_oferta_de_un_juego(text):
    item, _ = director()
    reply = await item.respond(text)
    assert "S/ 103.60" in reply["es"] and "60 %" in reply["es"] and "Assassin" not in reply["ja"]


async def test_juego_sin_descuento_lo_dice_con_su_precio():
    item, _ = director()
    assert "sin descuento" in (await item.respond("cuánto cuesta Crusader Kings III"))["es"]


def library():
    return type("Games", (), {"catalog": Catalog([Game("steam:813780", "Age of Empires II"), Game("steam:3159330", "Assassin's Creed Shadows"), Game("lutris:crusader-kings-iii", "Crusader Kings III"), Game("lutris:nada", "Juego Rarísimo")])})()


async def test_las_ofertas_parten_de_la_biblioteca():
    item, _ = director(games=library())
    view = await item.games_view("deals")
    assert [row["name"] for row in view["library"]] == ["Assassin's Creed Shadows"] and view["library"][0]["old"] == "S/ 259.00" and view["featured"] == []


async def test_lutris_se_busca_una_sola_vez_por_titulo():
    web = Web()
    item, _ = director(web, games=library())
    await item._library()
    first = sum(request.url.path.endswith("storesearch/") for request in web.requests)
    await item._library()
    assert first == 2 and sum(request.url.path.endswith("storesearch/") for request in web.requests) == first
    assert 1158310 in [row["appid"] for row in await item._library()]


async def test_sin_descuentos_propios_muestra_destacadas():
    web = Web()
    web.percent = {}
    item, _ = director(web, games=library())
    view = await item.games_view("deals")
    assert view["library"] == [] and view["featured"][0]["name"] == "Destacado"


async def test_ofertas_sin_descuento_lo_dice():
    web = Web()
    web.percent = {}
    item, _ = director(web, games=library())
    reply = await item.respond("ofertas de mis juegos")
    assert "Ninguno" in reply["es"]


async def test_cheapshark_caido_no_quita_el_precio():
    web = Web()
    web.down.add("www.cheapshark.com")
    item, _ = director(web)
    await item.respond("añade Assassin's Creed Shadows a mi lista de deseos")
    row = (await item.games_view("deals"))["wish"][0]
    assert row["percent"] == 60 and row["best"] is None


# Avisos

def told_lines(item):
    return [line["es"] for line in said(item)]


async def test_aviso_del_capitulo_el_dia_y_antes():
    item, _ = director(clock=lambda: NOW)
    await item.respond("sigue The Apothecary Diaries")
    assert await item.tick(NOW)
    first = said(item)[0]
    assert "Hoy sale el capítulo 6 de The Apothecary Diaries Season 3, a las 11:00" in first["es"] and "Apothecary" not in first["ja"] and first["plain"]
    assert await item.tick(NOW) is None
    soon = NOW.replace(hour=10, minute=40)
    assert await item.tick(soon)
    assert "En 20 minutos" in said(item)[0]["es"]
    assert await item.tick(soon + datetime.timedelta(minutes=5)) is None


async def test_si_abre_tarde_dice_que_ya_salio():
    late = NOW.replace(hour=15)
    item, _ = director(clock=lambda: late)
    await item.respond("sigue The Apothecary Diaries")
    await item.tick(late)
    assert told_lines(item) == ["Ya salió el capítulo 6 de The Apothecary Diaries Season 3."]
    assert await item.tick(late) is None


async def test_si_ya_falta_poco_es_un_solo_aviso():
    near = NOW.replace(hour=10, minute=45)
    item, _ = director(clock=lambda: near)
    await item.respond("sigue The Apothecary Diaries")
    await item.tick(near)
    assert len(told_lines(item)) == 1
    assert await item.tick(near + datetime.timedelta(minutes=1)) is None


async def test_sin_seguir_nada_no_avisa_ni_consulta():
    item, web = director()
    assert await item.tick(NOW) is None and web.requests == []


async def test_otro_dia_no_avisa():
    item, _ = director()
    await item.respond("sigue Black Clover")
    assert await item.tick(NOW) is None


async def test_en_silencio_o_partida_no_avisa_y_lo_dice_despues():
    item, _ = director()
    await item.respond("sigue The Apothecary Diaries")
    item.initiative.value = False
    assert await item.tick(NOW) is None and item.notices.empty()
    item.initiative.value = True
    assert await item.tick(NOW) and len(said(item)) == 1


async def test_antes_del_saludo_no_avisa():
    item, _ = director()
    await item.respond("sigue The Apothecary Diaries")
    item.memory.set_setting("initiative_greeted", "2026-11-01")
    assert await item.tick(NOW) is None


async def test_de_madrugada_no_avisa():
    early = NOW.replace(hour=3)
    item, _ = director()
    await item.respond("sigue The Apothecary Diaries")
    assert await item.tick(early) is None


async def test_el_aviso_va_a_la_cola_como_iniciativa():
    item, _ = director()
    await item.respond("sigue The Apothecary Diaries")
    await item.tick(NOW)
    entry = item.notices.get_nowait()
    assert entry["initiative"] is True and entry["say"]["widget"]["type"] == "anime" and entry["say"]["widget"]["open"] is False


async def test_muchos_a_la_vez_son_una_frase():
    item, _ = director()
    media = [anime(100 + index, f"Serie {index}", next_at=stamp(0, 20 + index % 3)) for index in range(5)]
    item._save_followed([{"id": row["id"], "title": row["title"]["romaji"], "names": [row["title"]["romaji"]]} for row in media])
    item.cache.saved["anime_week"] = {"at": item.cache.clock(), "value": [{"episode": 2, "at": row["nextAiringEpisode"]["airingAt"], "media": parse_media(row)} for row in media]}
    await item.tick(NOW)
    assert len(said(item)) == 1 and await item.tick(NOW) is None


async def test_aviso_de_descuento_solo_de_la_lista_y_una_vez():
    web = Web()
    item, _ = director(web, games=library())
    assert await item.tick(NOW) is None  # El de su biblioteca no interrumpe.
    await item.respond("añade Assassin's Creed Shadows a mi lista de deseos")
    await item.tick(NOW)
    line = said(item)[0]
    assert "60 % de descuento" in line["es"] and "Assassin" not in line["ja"] and line["widget"]["tab"] == "deals"
    assert await item.tick(NOW) is None


async def test_una_rebaja_mayor_se_vuelve_a_decir():
    web = Web()
    item, _ = director(web)
    await item.respond("añade Assassin's Creed Shadows a mi lista de deseos")
    await item.tick(NOW)
    said(item)
    web.percent["3159330"] = 75
    item.cache.forget("deals")
    await item.tick(NOW)
    assert "75 %" in said(item)[0]["es"]


async def test_fuente_caida_no_rompe_los_avisos():
    web = Web()
    item, _ = director(web)
    await item.respond("sigue The Apothecary Diaries")
    web.down.update({"graphql.anilist.co", "store.steampowered.com"})
    item.cache = FeedCache()
    assert await item.tick(NOW) is None


# Vistas

async def test_vista_de_la_semana():
    item, _ = director()
    await item.respond("sigue The Apothecary Diaries")
    view = await item.anime_view("week", day="2026-11-03")
    assert [day["count"] for day in view["days"]][:2] == [1, 1] and view["days"][0]["mine"] == 1 and view["days"][1]["premieres"] == 1 and view["selected"] == "2026-11-03" and view["rows"][0]["premiere"]
    today = await item.anime_view("week", day="1999-01-01")
    assert today["selected"] == "2026-11-02" and today["rows"][0]["followed"]
    assert all(row["title"] != "Corto Desconocido" for row in today["rows"])  # Lo casi desconocido no llena la lista.


async def test_lo_seguido_se_ve_aunque_sea_poco_conocido():
    item, _ = director()
    item._save_followed([{"id": 1, "title": "Corto Desconocido", "names": ["Corto Desconocido"]}])
    assert "Corto Desconocido" in [row["title"] for row in (await item.anime_view("week"))["rows"]]


async def test_vista_de_temporadas():
    item, _ = director()
    view = await item.anime_view("seasons", season="WINTER-2027")
    assert [season["key"] for season in view["seasons"]] == ["FALL-2026", "WINTER-2027", "SPRING-2027", "SUMMER-2027", "FALL-2027"] and view["seasons"][1]["months"] == "ene-mar"
    assert view["seasons"][0]["current"] and view["rows"][0]["start"] == "Enero" and view["rows"][1]["start"] == "10 ene" and view["rows"][1]["interest"]
    current = await item.anime_view("seasons")
    assert current["selected"] == "FALL-2026" and current["rows"][0]["next"]["time"] == "11:00" and current["rows"][0]["next"]["weekday"] == 0


async def test_clave_de_temporada_invalida():
    item, _ = director()
    assert (await item.anime_view("seasons", season="nada"))["selected"] == "FALL-2026"
    assert (await item.anime_view("seasons", season="WINTER-x"))["selected"] == "FALL-2026"


async def test_vista_de_seguidos_y_sugerencias():
    item, _ = director()
    empty = await item.anime_view("follow")
    assert empty["rows"] == [] and [row["title"] for row in empty["suggested"]] == ["Black Clover Season 2"]
    await item.respond("sigue Black Clover")
    view = await item.anime_view("follow")
    assert [row["title"] for row in view["rows"]] == ["Black Clover Season 2"] and view["suggested"] == []


async def test_vista_del_calendario():
    item, _ = director()
    view = await item.games_view("calendar", "2026-12")
    assert [month["key"] for month in view["months"]] == ["2026-11", "2026-12", "2027-02"] and view["selected"] == "2026-12" and view["rows"][0]["name"] == "Hollow & Light"
    assert {row["name"] for row in view["undated"]} == {"Sin Dia", "Deadlock"} and not view["wikipedia"]
    assert (await item.games_view("calendar", "1999-01"))["selected"] == "2026-11"


async def test_lo_mas_deseado_de_steam_es_destacado():
    item, _ = director()
    rows = await item._calendar()
    assert next(row for row in rows if row["name"] == "Fable")["notable"] and not next(row for row in rows if row["name"] == "Football Manager 27")["notable"]
    assert "Destaca Fable" in (await item.respond("juegos de febrero"))["es"]


async def test_estrella_del_calendario_sigue_y_deja_de_seguir():
    item, _ = director()
    await item.games_view("calendar")
    await item.act("game_follow", "steam:4530370")
    assert item.releases.items()[0]["name"] == "Football Manager 27" and (await item.games_view("calendar"))["rows"][0]["following"]
    await item.act("game_unfollow", "steam:4530370")
    assert item.releases.items() == []


async def test_las_acciones_solo_aceptan_lo_conocido():
    item, _ = director()
    await item.games_view("calendar")
    await item.act("game_follow", "steam:999999")
    await item.act("anime_follow", 999999)
    await item.act("anime_follow", "no es un número")
    await item.act("wish_add", "   ")
    await item.act("desconocida", 1)
    assert item.releases.items() == [] and item.followed() == [] and item.wishlist() == []


async def test_estrella_de_anime():
    item, _ = director()
    await item.act("anime_follow", 195604)
    assert item.followed()[0]["title"] == "Black Clover Season 2"
    await item.act("anime_unfollow", 195604)
    assert item.followed() == []


async def test_las_imagenes_quedan_registradas_en_el_servidor():
    item, _ = director()
    rows = (await item.anime_view("week"))["rows"]
    assert rows[0]["image"].startswith("/media/") and rows[0]["image"].split("/")[-1] in item.media.urls


# Hoy

async def test_hoy_lee_lo_guardado_sin_esperar():
    web = Web()
    item, _ = director(web)
    assert item.today_view() == {"anime": [], "games": [], "deals": []}
    await asyncio.sleep(0.05)  # Lo renovó por detrás, sin retener a quien mira.
    view = item.today_view()
    assert view["anime"][0]["title"] == "The Apothecary Diaries Season 3" and view["anime"][0]["time"] == "11:00"
    assert view["games"] == []  # Football Manager 27 sale en 8 días: aún no es de esta semana.


async def test_hoy_muestra_los_juegos_de_la_semana():
    later = NOW + datetime.timedelta(days=3)
    item, _ = director(clock=lambda: later)
    await item._calendar()
    assert [row["name"] for row in item.today_view()["games"]] == ["Football Manager 27", "Juego Maduro"]


async def test_hoy_no_lista_lo_que_ya_paso_si_no_lo_sigue():
    late = NOW.replace(hour=15)
    item, _ = director(clock=lambda: late)
    await item._week()
    assert item.today_view()["anime"] == []
    await item.respond("sigue The Apothecary Diaries")
    assert [row["followed"] for row in item.today_view()["anime"]] == [True]  # Lo suyo sí, aunque ya saliera.


async def test_hoy_prefiere_lo_seguido():
    item, _ = director()
    await item.respond("sigue The Apothecary Diaries")
    await item._week()
    assert [row["followed"] for row in item.today_view()["anime"]] == [True]


async def test_hoy_muestra_las_ofertas():
    item, _ = director()
    await item.respond("añade Assassin's Creed Shadows a mi lista de deseos")
    await item._deals()
    assert item.today_view()["deals"] == [{"name": "Assassin’s Creed Shadows", "price": "S/ 103.60", "percent": 60}]


async def test_el_resumen_de_hoy_nombra_el_capitulo():
    item, _ = director()
    await item.respond("sigue The Apothecary Diaries")
    await item._week()
    today = TodayDirector(item.memory, seed=1, clock=lambda: NOW, upcoming=item)
    assert "Hoy sale The Apothecary Diaries Season 3, a las 11:00." in (await today.respond("qué hay hoy"))["es"]


async def test_hoy_sin_director_sigue_funcionando():
    today = TodayDirector(MemoryStore(":memory:"), seed=1, clock=lambda: NOW)
    assert (await today.view())["upcoming"] == {"anime": [], "games": [], "deals": []}


# Por el flujo completo

def orchestrator_with(item):
    return Orchestrator(FakeLlm(GOOD), FakeVoice(), item.memory, 10, seed=1, releases=item.releases, upcoming=item)


@pytest.mark.parametrize("text, kind", [("¿qué anime sale hoy?", "anime"), ("calendario de anime", "anime"), ("estrenos del próximo invierno", "anime"), ("¿qué juegos salen este mes?", "games"), ("ofertas de mis juegos", "games")])
async def test_las_ordenes_no_pasan_por_el_modelo(text, kind):
    item, _ = director()
    orchestrator = orchestrator_with(item)
    reply = await orchestrator._direct(text, 1)
    assert reply["widget"]["type"] == kind and orchestrator.llm.calls == 0


@pytest.mark.parametrize("text", ["pausa la música", "abre el tablero", "apunta comprar café", "mis pendientes", "qué lanzamientos sigo", "mis juegos", "silencio", "avísame cuando salga GTA 6"])
async def test_no_se_lleva_las_ordenes_de_otros(text):
    item, web = director()
    orchestrator = orchestrator_with(item)
    await orchestrator._direct(text, 1)
    assert web.requests == []


async def test_avisame_cuando_salga_sigue_en_el_seguimiento_de_siempre():
    item, _ = director()
    orchestrator = orchestrator_with(item)
    await orchestrator._direct("avísame cuando salga GTA 6", 1)
    assert item.releases.items()[0]["name"] == "GTA 6" and not item.releases.items()[0].get("source")


async def test_la_cola_de_avisos_y_la_presencia_son_las_de_rina():
    item, _ = director()
    orchestrator = orchestrator_with(item)
    assert item.notices is orchestrator.notices and item.initiative is orchestrator.initiative


async def test_un_aviso_no_se_dice_en_silencio():
    item, _ = director()
    orchestrator = orchestrator_with(item)
    orchestrator.initiative.connected = True
    await item.respond("sigue The Apothecary Diaries")
    orchestrator.initiative.set_quiet(True)
    assert await item.tick(NOW) is None and orchestrator.notices.empty()


def test_frases_sin_nombres_latinos_en_la_voz():
    bank = json.loads((Path(__file__).resolve().parents[1] / "persona" / "avisos_estrenos.json").read_text(encoding="utf-8"))
    for group in bank.values():
        for line in group["lines"]:
            assert "{n}" not in line["ja"] and "{x}" not in line["ja"] and "{N}" not in line["ja"] and "{c}" not in line["ja"], line["ja"]


async def test_sin_fuentes_nada_se_rompe():
    item = UpcomingDirector(MemoryStore(":memory:"), seed=1, clock=lambda: NOW)
    assert (await item.anime_view("week"))["error"] and (await item.games_view("calendar"))["error"] and (await item.games_view("deals"))["error"]
    assert await item.respond("sigue trabajando") is None and await item.respond("hola") is None
    assert (await item.respond("calendario de anime"))["es"].startswith("Perdón")
    assert await item.respond("cuánto cuesta un café") is None
    assert item.today_view() == {"anime": [], "games": [], "deals": []}
