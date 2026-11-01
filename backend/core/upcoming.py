"""Lo que viene: anime por temporada y día, calendario de juegos, ofertas y sus avisos. Datos y fechas los da el código, sin Claude ni Gemma."""
import asyncio
import datetime
import json
import logging
import re
import time
from pathlib import Path

from core.game_comments import LineBank
from core.sports import WEEKDAYS, _spoken_day, _spoken_hour
from core.widgets import media_path, release_widget
from tools.feeds import FeedCache, FeedError
from tools.game_stores import money
from tools.games import normalize

ROOT = Path(__file__).resolve().parents[2]
LOG = logging.getLogger("rina.upcoming")
FOLLOWED_KEY = "anime_followed"
WISHLIST_KEY = "game_wishlist"
LIBRARY_KEY = "game_library_steam"
TOLD_PREFIX = "upcoming_told_"
MAX_WORDS = 14
FOLLOW_UP_MINUTES = 10
MANY_ALERTS = 3
PICK_OPTIONS = 5
RESULT_ROWS = 6
MIN_QUERY_CHARS = 2
SEASONS = ["WINTER", "SPRING", "SUMMER", "FALL"]
# Temporadas de Japón: el verano de AniList no es el de Lima, por eso siempre van con sus meses.
SEASON_NAMES = {"WINTER": ("Invierno", "ene-mar", "冬", "invierno"), "SPRING": ("Primavera", "abr-jun", "春", "primavera"), "SUMMER": ("Verano", "jul-sep", "夏", "verano"), "FALL": ("Otoño", "oct-dic", "秋", "otono")}
SEASON_WORDS = {names[3]: season for season, names in SEASON_NAMES.items()}
SEASONS_SHOWN = 5
MONTH_NAMES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
WEEKDAYS_PLAIN = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
WEEKDAYS_JA = ["月曜", "火曜", "水曜", "木曜", "金曜", "土曜", "日曜"]
ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10"}
NUMBERS = {"dos": "2", "tres": "3", "cuatro": "4", "cinco": "5", "seis": "6", "siete": "7", "ocho": "8", "nueve": "9", "diez": "10"}
STEAM_LISTS = ("popularcomingsoon", "popularwishlist")

LEAD = r"^(?:rina )?(?:por favor )?(?:(?:me )?(?:puedes|podrias) )?"
FOLLOW = re.compile(LEAD + r"(?:empieza a |quiero |vamos a )?(?:sigue|sigueme|seguir|sigamos)(?: a| al)? (?:el |la |los |las )?(?:(?P<hint>anime|serie|juego|videojuego|capitulos?|episodios?) )?(?:de |del )?(?P<name>.+)$")
FOLLOW_NOTICE = re.compile(LEAD + r"avisame (?:de |cuando (?:salga|salgan|sale) )(?:el |los |un |cada |nuevo |nuevos |proximo |proximos )*(?:capitulos?|episodios?)(?: nuevos?)? (?:de |del )(?P<name>.+)$")
FOLLOW_LIST = re.compile(LEAD + r"(?:agrega|anade|pon|mete) (?:el |la |a )?(?P<name>.+?) (?:a|en) (?:mis |mi lista de |la lista de )(?:animes?|series)$")
# «Sigue trabajando» o «sigue con la música» no son títulos.
NOT_A_TITLE = re.compile(r"^(?:con\b|asi\b|adelante\b|ahi\b|aqui\b|por\b|en\b|tu\b|tus\b|igual\b|\w+ando\b|\w+iendo\b|lanzamiento\b)|\b(?:musica|cancion|canciones|playlist|reproduccion|conversacion|tema|video)\b")
STOP = re.compile(LEAD + r"(?:deja de seguir|dejes de seguir|ya no (?:sigas|quiero seguir)|no sigas|olvida|olvidate de|no me avises (?:mas )?de|quita|saca|borra|elimina)(?: a| al)? (?:el |la |los |las )?(?:anime |juego |capitulos de )?(?P<name>.+?)(?: (?:de|en) (?:mi |mis |la )?(?:lista de deseos|wish ?list|deseados|deseos|animes?|lanzamientos))?$")
WISH_ADD = re.compile(LEAD + r"(?:(?:agrega|agregame|anade|anademe|pon|ponme|mete|guarda|apunta|quiero) (?:el |la |los |las |a )?(?:juego |videojuego )?(?P<a>.+?) (?:a|en) (?:mi |mis |la |los )?(?:lista de (?:deseos?|juegos)|w?h?ish ?list|deseados?|deseos?)"
                      r"|avisame (?:si|cuando) (?:baja|bajan|baje|bajen|rebajan|rebajen)(?: de precio)? (?:el |la )?(?P<b>.+)"
                      r"|avisame (?:si|cuando) (?:el |la )?(?P<c>.+?) (?:este|esta|estan|baja|baje|tenga|tiene)(?: en)?(?: de)? (?:oferta|descuento|rebaja|precio))$")
# «A mi lista» puede ser la de la compra: solo vale si aparece un juego con ese nombre.
WISH_SOFT = re.compile(LEAD + r"(?:agrega|agregame|anade|anademe|pon|ponme|mete|guarda) (?:el |la |los |las |a )?(?:juego |videojuego )?(?P<name>.+?) (?:a|en) (?:mi|la) lista$")
# Lo que se oye justo después de que Rina pregunte cuál.
PICK_NUMBER = re.compile(r"^(?:rina )?(?:(?:el|la|opcion|numero) )*(?P<n>primer[oa]?|segund[oa]|tercer[oa]?|cuart[oa]|quint[oa]|1|2|3|4|5|uno|dos|tres|cuatro|cinco)(?: (?:opcion|juego|de la lista))?$")
PICK_YES = re.compile(r"^(?:rina )?(?:si|si (?:ese|este|por favor)|ese|este|ese mismo|exacto|correcto|claro|dale|hazlo|ok|okay|anadelo|agregalo)$")
PICK_NO = re.compile(r"^(?:rina )?(?:no|no gracias|ninguno|ninguna|ninguno de (?:esos|ellos)|cancela|cancelar|olvidalo|dejalo)$")
PICK_WORDS = {"primer": 0, "primero": 0, "primera": 0, "1": 0, "uno": 0, "segundo": 1, "segunda": 1, "2": 1, "dos": 1, "tercer": 2, "tercero": 2, "tercera": 2, "3": 2, "tres": 2, "cuarto": 3, "cuarta": 3, "4": 3, "cuatro": 3, "quinto": 4, "quinta": 4, "5": 4, "cinco": 4}
NOT_A_GAME = re.compile(r"\b(?:soundtrack|ost|artbook|dlc|pass|bonus|points|upgrade|pack|demo|dedicated server|sdk|wallpapers?)\b")
ASK = re.compile(LEAD + r"(?:(?:muestra|mostrar|ensena|ensenar|abre|abrir|ver|mira|revisa|busca|buscar|dime|decir|dame|dar|pon|poner|pasame|pasar|quiero ver|quiero saber|quiero)(?:me|las|los|nos)? |(?:que|cual|cuales|cuando|como|cuantos|cuantas|hay|tienes|sabes si hay|a que hora|en que|el|la|los|las|mis|de|del|y|calendario|agenda|horarios?|estrenos?|lista|proximos?|proximas?|temporadas?|animes?|capitulos?|episodios?|lanzamientos?|juegos?|videojuegos?|ofertas?|descuentos?|rebajas?)\b)")
NOT_ASK = re.compile(r"\b(?:recomiend\w*|opinas|piensas|favoritos?|gustan?|gusto|gustaria|viste|visto|vi|fue|estuvo|era|mejor|peor|conoces|hablame|cuentame|trabajo|empleo|celular|telefono|ropa|pelicula|peliculas|cine|netflix)\b")
DEAL_WORDS = re.compile(r"\b(?:ofertas?|descuentos?|rebajas?|rebajados?|promociones|promocion)\b")
DEAL_OF = re.compile(LEAD + r"(?:(?:esta|estara|tiene|hay) (?:en |con )?(?:oferta|descuento|rebaja) (?:para |de |el |la )*(?P<d>.+)|(?:esta|estara|tiene|hay) (?P<a>.+?) (?:en oferta|en descuento|rebajado|con descuento|descuento|oferta)|(?:hay )?(?:oferta|descuento|rebaja)s? (?:de|para|del) (?:el |la )?(?P<b>.+)|cuanto (?:cuesta|vale) (?:el |la )?(?P<c>.+))$")
NOT_ONE_GAME = re.compile(r"^(?:mis|los|las|mi|tus|algun\w*|steam|juegos?|videojuegos?)\b")
ANIME_TOPIC = re.compile(r"\b(?:animes?|animacion|capitulos?|episodios?|caps?)\b")
ANIME_WHEN = re.compile(r"\b(?:salen?|saldran?|estrenos?|estrena|estrenan|estrenaran|calendario|agenda|horarios?|temporadas?|emiten?|toca|tocan|dan|pasan|hay|hoy|manana|semana|proximos?|proximas?|nuevos?|invierno|primavera|verano|otono|lunes|martes|miercoles|jueves|viernes|sabado|domingo)\b")
PREMIERE_ONLY = re.compile(r"\b(?:estrenos?|estrena|estrenan|estrenaran)\b")
SEASON_MENTION = re.compile(r"\b(?:invierno|primavera|verano|otono|temporadas?)\b")
SEASON_ALONE = re.compile(LEAD + r"(?:y )?(?:(?:en|de|para|el|la|del) )*(?:proximo |proxima |siguiente )?(?:invierno|primavera|verano|otono)(?: 20\d\d)?$")
NEXT_WORDS = re.compile(r"\b(?:proxim[oa]s?|siguientes?|que viene)\b")
PAST_WORDS = re.compile(r"\b(?:pasad[oa]|anterior)\b")
EPISODE_WHEN = re.compile(LEAD + r"(?:y )?(?:cuando|que dia|a que hora|en que dia)(?: es| va a salir| saldra| sale| toca| dan| pasan| emiten| estrenan| se estrena)? ?(?:el |la |un |otro )?(?:(?P<cap>(?:proximo |nuevo |siguiente )?(?:capitulo|episodio|cap)) (?:nuevo )?(?:de |del )?)?(?:el |la )?(?P<name>.+)$")
GAME_TOPIC = re.compile(r"\b(?:juegos?|videojuegos?|lanzamientos?|lanzan)\b")
GAME_WHEN = re.compile(r"\b(?:salen?|saldran?|lanzan|lanzamientos?|calendario|agenda|estrenos?|estrenan|proximos?|proximas?|nuevos?|mes|semana|hoy|manana|enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre)\b")
ANSWER_ANIME = re.compile(r"^(?:rina )?(?:el |la |del )?(?:anime|serie)$")
ANSWER_GAME = re.compile(r"^(?:rina )?(?:el |del )?(?:juego|videojuego)$")
ANSWER_BOTH = re.compile(r"^(?:rina )?(?:los dos|ambos|las dos)$")


def title_words(text):
    """Las marcas se quitan antes: «FC™» se descompone en «FCTM» y dejaría de parecerse a «FC»."""
    return [ROMAN.get(word) or NUMBERS.get(word) or word for word in normalize(re.sub("[™®©]", "", text)).split()]


def title_score(wanted, title):
    """3 si es el mismo título o su sigla («GTA 6»), 2 si contiene todas las palabras pedidas, 0 si no."""
    want, have = title_words(wanted), title_words(title)
    if not want or not have:
        return 0
    joined = "".join(want)
    # Whisper y la gente separan distinto: «NBA 2K 27» es «NBA 2K27».
    if want == have or joined == "".join(have):
        return 3
    letters = want[0]
    if 2 <= len(letters) <= len(have) and letters.isalpha() and "".join(word[0] for word in have[:len(letters)]) == letters and want[1:] == have[len(letters):]:
        return 3
    if len(want) == 1 and len(want[0]) < 4:
        return 0
    if all(word in have for word in want):
        return 2
    return 2 if any("".join(have[start:end]) == joined for start in range(len(have)) for end in range(start + 1, len(have) + 1)) else 0


def search_terms(name):
    """Lo que se le pregunta a la tienda: tal como se dijo y, si no sale nada, con los números juntos («dos k 27» es «2k27»)."""
    spaced = " ".join(title_words(name))
    terms = [name, spaced, re.sub(r"\b(\d+) ?([a-z]) ?(\d+)\b", r"\1\2\3", spaced)]
    return list(dict.fromkeys(term for term in terms if term))


def store_options(name, rows, addons=False):
    """Los juegos entre lo que dio la tienda, sin bandas sonoras. Para decidir por voz, tampoco lo que parece un añadido de otro de la lista. Conserva su orden."""
    wanted = normalize(name)
    games = [row for row in rows if not NOT_A_GAME.search(normalize(row["name"])) or NOT_A_GAME.search(wanted)]
    if addons:
        return games
    words = [title_words(row["name"]) for row in games]

    def is_addon(index):
        # «Hades II» empieza por «Hades», pero es otro juego.
        own = words[index]
        return any(other != own and own[:len(other)] == other and not own[len(other)].isdigit() for other in words)

    return [row for index, row in enumerate(games) if title_score(name, row["name"]) == 3 or not is_addon(index)]


def best_score(wanted, names):
    return max((title_score(wanted, name) for name in names), default=0)


def season_of(day):
    return SEASONS[(day.month - 1) // 3], day.year


def next_season(season, year, step=1):
    index = SEASONS.index(season) + step
    return SEASONS[index % 4], year + index // 4


def season_key(season, year):
    return f"{season}-{year}"


def parse_season_key(key):
    try:
        season, year = str(key).split("-")
        return (season, int(year)) if season in SEASONS else None
    except ValueError:
        return None


def wanted_season(plain, today):
    """La temporada de la que habla la frase. Sin año, la próxima vez que llegue; esta, si es la que corre."""
    current, year = season_of(today)
    explicit = re.search(r"\b(20\d\d)\b", plain)
    past = bool(PAST_WORDS.search(plain))
    later = bool(NEXT_WORDS.search(plain))
    named = next((season for word, season in SEASON_WORDS.items() if re.search(rf"\b{word}\b", plain)), None)
    if named is None:
        if past:
            return next_season(current, year, -1)
        return next_season(current, year) if later else (current, year)
    if explicit:
        return named, int(explicit[1])
    ahead = SEASONS.index(named) - SEASONS.index(current)
    if past:
        return named, year if ahead < 0 else year - 1
    if ahead == 0:
        return named, year + 1 if later else year
    return named, year + 1 if ahead < 0 else year


def season_label(season, year):
    names = SEASON_NAMES[season]
    return f"{names[0]} {year}", names[1], f"{year}年の{names[2]}"


def wanted_day(plain, today):
    """Día concreto de la frase, o None si pregunta por la semana."""
    if re.search(r"\bsemana\b", plain):
        return None
    if re.search(r"\bpasado manana\b", plain):
        return today + datetime.timedelta(days=2)
    if re.search(r"\bmanana\b", plain):
        return today + datetime.timedelta(days=1)
    for index, word in enumerate(WEEKDAYS_PLAIN):
        if re.search(rf"\b{word}\b", plain):
            return today + datetime.timedelta(days=(index - today.weekday()) % 7)
    return today if re.search(r"\bhoy\b", plain) else None


def wanted_month(plain, today):
    """Mes pedido como AAAA-MM. Sin mes, el actual."""
    plain = plain.replace("setiembre", "septiembre")
    if re.search(r"\b(?:proximo mes|mes que viene|siguiente mes)\b", plain):
        following = today.month % 12 + 1
        return f"{today.year + (following == 1)}-{following:02d}"
    for index, name in enumerate(MONTH_NAMES, 1):
        if re.search(rf"\b{name}\b", plain):
            return f"{today.year + (index < today.month)}-{index:02d}"
    return f"{today.year}-{today.month:02d}"


def month_label(month):
    year, number = month.split("-")
    return f"{MONTH_NAMES[int(number) - 1].capitalize()} {year}"


def long_day(day):
    return f"{day.day}/{day.month}/{day.year}"


def start_label(start):
    """Lo anunciado rara vez trae día: se dice solo lo que se sabe."""
    start = start or {}
    if start.get("month") and start.get("day"):
        return f"{start['day']} {MONTH_NAMES[start['month'] - 1][:3]}"
    if start.get("month"):
        return MONTH_NAMES[start["month"] - 1].capitalize()
    return "Sin fecha"


class UpcomingDirector:
    def __init__(self, memory, anime=None, stores=None, releases=None, games=None, media=None, config=None, cache=None, seed=None, clock=None):
        self.memory, self.anime, self.stores, self.releases, self.games, self.media = memory, anime, stores, releases, games, media
        self.config = config or load_config()
        self.cache = cache or FeedCache()
        self.lines = LineBank(json.loads((ROOT / "persona" / "avisos_estrenos.json").read_text(encoding="utf-8")), seed)
        self.clock = clock or (lambda: datetime.datetime.now().astimezone())
        self.notices, self.initiative = None, None
        self.pending = None
        self.pick = None
        self.offered = {}
        self.notice = None
        self.last_anime_at = None

    def _line(self, group, **values):
        line = self.lines.pick(group)
        for key, value in values.items():
            line["ja"] = line["ja"].replace(f"{{{key}}}", str(value))
            line["es"] = line["es"].replace(f"{{{key}}}", str(value))
        line["es"] = " ".join(line["es"].split())
        return line

    # Lo guardado

    def followed(self):
        saved = self.memory.get_setting(FOLLOWED_KEY)
        return json.loads(saved) if saved else []

    def _save_followed(self, rows):
        self.memory.set_setting(FOLLOWED_KEY, json.dumps(rows, ensure_ascii=False))

    def wishlist(self):
        saved = self.memory.get_setting(WISHLIST_KEY)
        return json.loads(saved) if saved else []

    def _save_wishlist(self, rows):
        self.memory.set_setting(WISHLIST_KEY, json.dumps(rows, ensure_ascii=False))
        self.cache.forget("deals")

    # Fuentes

    def _hours(self, name):
        return self.config[name] * 3600

    async def _fetch_week(self):
        start = self.clock().replace(hour=0, minute=0, second=0, microsecond=0)
        return await self.anime.airing(int(start.timestamp()), int((start + datetime.timedelta(days=8)).timestamp()))

    async def _week(self, background=False):
        if self.anime is None:
            raise FeedError("Sin AniList")
        return await self.cache.get("anime_week", self._hours("schedule_ttl_hours"), self._fetch_week, background)

    async def _season(self, season, year, background=False):
        if self.anime is None:
            raise FeedError("Sin AniList")
        return await self.cache.get(f"anime_{season_key(season, year)}", self._hours("season_ttl_hours"), lambda: self.anime.season(season, year, self.config["season_pages"]), background)

    async def _fetch_calendar(self):
        """Basta con que una lista responda: si Steam falla, queda Wikipedia, y al revés."""
        today = self.clock().date()
        pages = await asyncio.gather(*(self.stores.steam_upcoming(kind) for kind in STEAM_LISTS), self.stores.wiki_releases(today.year), self.stores.wiki_releases(today.year + 1), return_exceptions=True)
        if all(isinstance(page, Exception) for page in pages):
            raise FeedError("Ninguna fuente de lanzamientos respondió")
        merged = {}
        for index, page in enumerate(pages):
            if isinstance(page, Exception):
                LOG.warning("Calendario de juegos: %s", page)
                continue
            for row in page:
                if row["source"] == "Wikipedia" and not (row["notable"] or row["appid"]):
                    continue
                if index == STEAM_LISTS.index("popularwishlist"):  # Lo más deseado de Steam es lo que se espera de verdad.
                    row = {**row, "notable": True}
                key = " ".join(title_words(row["name"]))
                known = merged.get(key)
                if known:  # Steam aporta imagen y enlace; Wikipedia, sus plataformas y el día si Steam aún no lo da.
                    known.update(platforms=sorted({*known["platforms"], *row["platforms"]}), notable=known["notable"] or row["notable"], day=known["day"] or row["day"], appid=known["appid"] or row["appid"])
                else:
                    merged[key] = dict(row)
        return list(merged.values())

    async def _calendar(self, background=False):
        if self.stores is None:
            raise FeedError("Sin tiendas")
        return await self.cache.get("game_calendar", self._hours("calendar_ttl_hours"), self._fetch_calendar, background)

    async def _library(self):
        """Los de Steam ya traen su número. Los de Lutris se buscan una vez por título, sin datos de Sebas."""
        if self.games is None:
            return []
        saved = json.loads(self.memory.get_setting(LIBRARY_KEY) or "{}")
        rows, lookups, changed = [], 0, False
        for game in self.games.catalog.games.values():
            if game.source == "steam":
                if game.ref.isdigit():
                    rows.append({"appid": int(game.ref), "name": game.name})
                continue
            if game.id not in saved and lookups < self.config["library_lookups"]:
                lookups += 1
                try:
                    match = self._best_store_match(game.name, await self.stores.search(game.name))
                except FeedError:
                    continue
                saved[game.id], changed = match["appid"] if match else 0, True
            if saved.get(game.id):
                rows.append({"appid": saved[game.id], "name": game.name})
        if changed:
            self.memory.set_setting(LIBRARY_KEY, json.dumps(saved))
        return rows

    async def _fetch_deals(self):
        wish = [item for item in self.wishlist() if item.get("appid")]
        library = await self._library()
        ids = {item["appid"] for item in wish} | {row["appid"] for row in library}
        prices = await self.stores.prices(ids) if ids else {}
        best = {}
        for item in wish:  # De uno en uno: CheapShark corta a quien insiste, y un fallo aquí no quita el precio de Steam.
            try:
                best[str(item["appid"])] = await self.stores.best_price(item["appid"])
            except FeedError as exc:
                LOG.info("Otras tiendas: %s", exc)
        try:
            featured = await self.stores.featured()
        except FeedError:
            featured = []
        return {"prices": prices, "best": best, "library": library, "featured": featured}

    async def _deals(self, background=False):
        if self.stores is None:
            raise FeedError("Sin tiendas")
        return await self.cache.get("deals", self._hours("deals_ttl_hours"), self._fetch_deals, background)

    # Órdenes

    async def respond(self, text):
        """Devuelve la frase con su widget, o None si no va de esto. Nunca consulta la red si la frase no encaja."""
        plain = normalize(text)
        if len(plain.split()) > MAX_WORDS:
            return None
        pending, self.pending = self.pending, None
        if pending and time.monotonic() - pending["at"] < FOLLOW_UP_MINUTES * 60:
            answer = await self._answer_which(plain, pending)
            if answer:
                return answer
        if self.pick and time.monotonic() - self.pick["at"] < FOLLOW_UP_MINUTES * 60:
            answer = self._answer_pick(plain)
            if answer:
                return await answer if asyncio.iscoroutine(answer) else answer
        if match := WISH_ADD.match(plain):
            return await self._wish_add(match["a"] or match["b"] or match["c"])
        if match := WISH_SOFT.match(plain):
            answer = await self._wish_add(match["name"], soft=True)
            if answer:
                return answer
        if match := STOP.match(plain):
            stopped = self._stop(match["name"])
            if stopped:
                return stopped
        if match := (FOLLOW_NOTICE.match(plain) or FOLLOW_LIST.match(plain)):
            return await self._follow_anime(match["name"], explicit=True)
        if (match := FOLLOW.match(plain)) and not NOT_A_TITLE.search(match["name"]):
            return await self._follow(match["name"], match["hint"])
        if (match := DEAL_OF.match(plain)) and not NOT_ONE_GAME.match(match["a"] or match["b"] or match["c"] or match["d"]):
            answer = await self._deal_of(match["a"] or match["b"] or match["c"] or match["d"])
            if answer:
                return answer
        if not ASK.match(plain) or NOT_ASK.search(plain):
            return None
        if DEAL_WORDS.search(plain):
            return await self._show_deals()
        if match := EPISODE_WHEN.match(plain):
            answer = await self._when(match["name"], bool(match["cap"]), plain.startswith("a que hora"))
            if answer:
                return answer
        if ANIME_TOPIC.search(plain) and ANIME_WHEN.search(plain) or (PREMIERE_ONLY.search(plain) and not GAME_TOPIC.search(plain)) or (SEASON_ALONE.match(plain) and self._recent_anime()):
            return await self._show_anime(plain)
        if GAME_TOPIC.search(plain) and GAME_WHEN.search(plain):
            return await self._show_games(plain)
        return None

    def _recent_anime(self):
        return self.last_anime_at is not None and time.monotonic() - self.last_anime_at < FOLLOW_UP_MINUTES * 60

    # Anime

    def _anime_widget(self, opens=True, **view):
        return {"type": "anime", "open": opens, "title": "Anime", **view}

    def _interesting(self, names):
        return any(best_score(term, names) >= 2 for term in self.config["interests"])

    def _suggestion(self, rows):
        """Sus gustos sirven para sugerir, nunca para seguir nada sin que lo pida."""
        followed = {row["id"] for row in self.followed()}
        pick = next((row for row in rows if row["id"] not in followed and self._interesting(row["names"])), None)
        return f"Está {pick['title']}, por si te interesa: dime «sigue {pick['title']}»." if pick else ""

    def _visible(self, rows, followed):
        return [entry for entry in rows if entry["media"]["popularity"] >= self.config["min_popularity"] or entry["media"]["id"] in followed]

    async def _show_anime(self, plain):
        self.last_anime_at = time.monotonic()
        today = self.clock().date()
        if SEASON_MENTION.search(plain):
            return await self._show_season(plain, today)
        return await self._show_days(plain, today)

    async def _show_season(self, plain, today):
        season, year = wanted_season(plain, today)
        name, _, ja = season_label(season, year)
        widget = self._anime_widget(tab="seasons", season=season_key(season, year))
        try:
            rows = await self._season(season, year)
        except FeedError:
            return self._line("failed")
        if not rows:
            return {**self._line("season_empty", s=ja, N=name), "widget": widget}
        top = rows[0]["title"]
        detail = self._suggestion(rows) or f"Lo más esperado: {top}."
        return {**self._line("season", s=ja, N=name, k=len(rows), x=detail), "widget": widget}

    async def _show_days(self, plain, today):
        day = wanted_day(plain, today)
        now = self.clock()
        try:
            rows = await self._week()
        except FeedError:
            return self._line("failed")
        followed = {row["id"] for row in self.followed()}
        rows = self._visible(rows, followed)
        if day is None:
            widget = self._anime_widget(tab="week", day=today.isoformat())
            shown = [entry for entry in rows if 0 <= (self._moment(entry["at"], now).date() - today).days < 7]
            premieres = [entry for entry in shown if entry["episode"] == 1]
            detail = self._suggestion([entry["media"] for entry in shown])
            return {**self._line("anime_week", k=len(shown), e=len(premieres), x=detail), "widget": widget}
        widget = self._anime_widget(tab="week", day=day.isoformat())
        ja, es = _spoken_day(day, today) if (day - today).days < 3 else (WEEKDAYS_JA[day.weekday()], f"el {WEEKDAYS[day.weekday()]}")
        title = es.capitalize()
        shown = [entry for entry in rows if self._moment(entry["at"], now).date() == day]
        if not shown:
            return {**self._line("anime_day_none", p=ja, P=title), "widget": widget}
        mine = [entry for entry in shown if entry["media"]["id"] in followed]
        lead = (mine or sorted(shown, key=lambda entry: -entry["media"]["popularity"]))[0]
        when = f"{self._moment(lead['at'], now):%H:%M}"
        detail = f"{'De los tuyos' if mine else 'Destaca'}: {lead['media']['title']}, a las {when}."
        return {**self._line("anime_day", p=ja, P=title, k=len(shown), x=detail), "widget": widget}

    @staticmethod
    def _moment(stamp, now):
        return datetime.datetime.fromtimestamp(stamp, now.tzinfo)

    def _alias(self, name):
        return self.config["aliases"].get(normalize(name), name)

    async def _when(self, name, explicit, hour=False):
        """Sin la palabra «capítulo» manda el título: «¿cuándo sale GTA 6?» es de juegos, y si nada encaja, responde quien sabe buscar."""
        name = self._alias(name)
        now = self.clock()
        found = None
        try:
            rows = await self._week(background=True)
        except FeedError:
            rows = []
        scored = [(best_score(name, entry["media"]["names"]), entry["media"]["popularity"], entry) for entry in rows]
        scored = [item for item in scored if item[0]]
        if scored:
            top = max(item[:2] for item in scored)
            found = next(item[2] for item in scored if item[:2] == top)
        if found:
            when = self._moment(found["at"], now)
            ja, es = _spoken_day(when.date(), now.date())
            return {**self._line("episode", e=found["episode"], d=ja, h=_spoken_hour(when), n=found["media"]["title"], w=es, c=f"{when:%H:%M}"),
                    "widget": self._anime_widget(tab="week", day=when.date().isoformat())}
        if not explicit:
            game = None if hour else await self._game_date(name)
            if game:
                return game
        return await self._when_searched(name, now, explicit) if self.anime else None

    async def _when_searched(self, name, now, explicit):
        try:
            active, finished = await self.anime.search(name)
        except FeedError:
            return self._line("failed") if explicit else None
        needed = 2 if explicit else 3  # Sin decir «capítulo», «¿cuándo sale el sol?» no debe encontrar un anime parecido.
        pool = [row for row in active if best_score(name, row["names"]) >= needed] or [row for row in finished if best_score(name, row["names"]) >= needed]
        if not pool:
            return self._line("not_found", n=name) if explicit else None
        row = max(pool, key=lambda item: item["popularity"])
        if not row["next"]:
            return self._line("not_airing", n=row["title"])
        when = self._moment(row["next"]["at"], now)
        ja, es = _spoken_day(when.date(), now.date())
        return {**self._line("episode", e=row["next"]["episode"], d=ja, h=_spoken_hour(when), n=row["title"], w=es, c=f"{when:%H:%M}"), "widget": self._anime_widget(tab="follow")}

    # Seguir

    async def _follow(self, name, hint):
        name = self._alias(name)
        if hint in ("juego", "videojuego"):
            return await self._follow_game_named(name, explicit=True)
        if hint:
            return await self._follow_anime(name, explicit=True)
        known = self._followed_named(name)
        if known:
            return self._line("already", n=known["title"])
        anime, finished = await self._anime_candidates(name)
        game = await self._game_candidate(name)
        strong_anime = anime and best_score(name, anime["names"]) == 3
        strong_game = game and title_score(name, game["name"]) == 3
        if strong_anime and strong_game:  # Solo se pregunta si los dos se llaman exactamente así.
            self.pending = {"at": time.monotonic(), "anime": anime, "game": game}
            return self._line("which", n=name.title())
        if anime and not (strong_game and not strong_anime):
            return self._store_anime(anime)
        if game:
            return await self._store_game(game)
        return self._line("anime_finished", n=finished["title"]) if finished else None

    async def _answer_which(self, plain, pending):
        replies = []
        if ANSWER_ANIME.match(plain) or ANSWER_BOTH.match(plain):
            replies.append(self._store_anime(pending["anime"]))
        if ANSWER_GAME.match(plain) or ANSWER_BOTH.match(plain):
            replies.append(await self._store_game(pending["game"]))
        if not replies:
            return None
        merged = dict(replies[-1])
        merged["ja"] = "".join(reply["ja"] for reply in replies)
        merged["es"] = " ".join(reply["es"] for reply in replies)
        return merged

    async def _anime_candidates(self, name):
        """(en emisión o anunciado, ya terminado). Solo cuenta si el título encaja de verdad."""
        if self.anime is None:
            return None, None
        try:
            active, finished = await self.anime.search(name)
        except FeedError:
            return None, None
        pick = lambda rows: max(((best_score(name, row["names"]), row["popularity"], index) for index, row in enumerate(rows) if best_score(name, row["names"])), default=None)
        chosen = pick(active)
        ended = pick(finished)
        return active[chosen[2]] if chosen else None, finished[ended[2]] if ended else None

    async def _follow_anime(self, name, explicit=False):
        name = self._alias(name)
        known = self._followed_named(name)
        if known:
            return self._line("already", n=known["title"])
        active, finished = await self._anime_candidates(name)
        if active:
            return self._store_anime(active)
        if finished:
            return self._line("anime_finished", n=finished["title"])
        return self._line("not_found", n=name) if explicit else None

    def _store_anime(self, row):
        rows = self.followed()
        if all(item["id"] != row["id"] for item in rows):
            self._save_followed([*rows, {"id": row["id"], "title": row["title"], "names": row["names"], "cover": row["cover"], "url": row["url"]}])
        return {**self._line("anime_followed", n=row["title"]), "widget": self._anime_widget(opens=False, tab="follow")}

    def _followed_named(self, name):
        return next((row for row in self.followed() if best_score(name, [row["title"], *row.get("names", [])])), None)

    async def _game_candidate(self, name):
        """Primero el calendario, que ya trae la fecha; si no está, la tienda de Steam."""
        if self.stores is None:
            return None
        try:
            rows = await self._calendar(background=True)
        except FeedError:
            rows = []
        scored = [row for row in rows if title_score(name, row["name"])]
        if scored:
            row = max(scored, key=lambda item: (title_score(name, item["name"]), item["notable"], -len(item["name"])))
            return {"name": row["name"], "appid": row["appid"], "day": row["day"], "coming": True, "image": row["image"], "url": row["url"], "source": row["source"]}
        try:
            match = self._best_store_match(name, await self.stores.search(name))
        except FeedError:
            return None
        if not match:
            return None
        try:
            release = await self.stores.release(match["appid"])
        except FeedError:
            release = {"coming": False, "day": None}
        return {**match, "coming": release["coming"], "day": release["day"], "url": f"https://store.steampowered.com/app/{match['appid']}/", "source": "Steam"}

    @staticmethod
    def _best_store_match(name, rows):
        scored = [row for row in rows if title_score(name, row["name"])]
        # El nombre más corto: es el juego, no su edición especial ni su banda sonora.
        return min(scored, key=lambda row: (-title_score(name, row["name"]), len(row["name"]))) if scored else None

    async def _follow_game_named(self, name, explicit=False):
        game = await self._game_candidate(name)
        if game:
            return await self._store_game(game)
        return self._line("not_found", n=name) if explicit else None

    async def _store_game(self, game):
        """Lo que aún no sale va al seguimiento de lanzamientos, que ya sabe avisar. Lo que tiene tienda, además, a la lista de deseos."""
        if game.get("appid"):
            self._add_wish(game)
        widget = {"type": "games", "open": False, "title": "Juegos", "tab": "calendar"}
        if not game["coming"]:
            return {**self._line("wish_added", n=game["name"], x="Te aviso cuando baje de precio."), "widget": {**widget, "tab": "deals"}}
        if self.releases is not None and not self.releases._find(game["name"]):
            source = {"appid": game.get("appid"), "sources": [{"title": game["source"], "url": game["url"]}] if game.get("url") else []}
            self.releases.follow(game["name"], game.get("day"), source=source)
        if game.get("day"):
            return {**self._line("game_followed", n=game["name"], d=long_day(datetime.date.fromisoformat(game["day"]))), "widget": widget}
        return {**self._line("game_followed_nodate", n=game["name"]), "widget": widget}

    def _add_wish(self, game):
        rows = self.wishlist()
        if any(item.get("appid") == game["appid"] for item in rows):
            return True
        if len(rows) >= self.config["wishlist_max"]:
            return False
        self._save_wishlist([*rows, {"id": f"steam:{game['appid']}", "name": game["name"], "appid": game["appid"], "image": game.get("image")}])
        return True

    def _stop(self, name):
        """Deja de seguirlo en todas partes: quien dice «deja de seguir» no piensa en cuál de las listas estaba."""
        name = self._alias(name)
        found = None
        anime = self._followed_named(name)
        if anime:
            found = anime["title"]
            self._save_followed([row for row in self.followed() if row["id"] != anime["id"]])
        wish = next((item for item in self.wishlist() if title_score(name, item["name"])), None)
        if wish:
            found = found or wish["name"]
            self._save_wishlist([item for item in self.wishlist() if item["id"] != wish["id"]])
        release = next((item for item in self.releases.items() if title_score(name, item["name"])), None) if self.releases else None
        if release:
            found = found or release["name"]
            self.releases.remove(release["id"])
        return self._line("stopped", n=found) if found else None

    # Ofertas

    def _deals_widget(self, opens=True):
        return {"type": "games", "open": opens, "title": "Juegos", "tab": "deals"}

    async def _store_search(self, name):
        """Se prueba con otra escritura solo si la primera no da nada."""
        for term in search_terms(name):
            rows = await self.stores.search(term)
            if rows:
                return rows
        return []

    async def _wish_add(self, name, soft=False):
        """Rina busca. Si es claro lo añade, y el tablero se abre para que se vea. Si no, pregunta: nunca adivina en silencio."""
        name = " ".join(name.split())[:80]
        if self.stores is None:
            return self._line("failed")
        try:
            options = store_options(name, await self._store_search(name))[:PICK_OPTIONS]
        except FeedError:
            return self._line("failed")
        if not options:
            return None if soft else self._line("wish_not_found", n=name.title())
        exact = [row for row in options if title_score(name, row["name"]) == 3]
        if len(exact) == 1:
            return await self._wish_store(exact[0])
        if len(options) == 1 and title_score(name, options[0]["name"]):
            return await self._wish_store(options[0])
        self.pick = {"at": time.monotonic(), "query": name, "options": options}
        self.offered.update({row["appid"]: row for row in options})
        group = "wish_confirm" if len(options) == 1 else "wish_which"
        return {**self._line(group, n=options[0]["name"], q=name), "widget": self._deals_widget()}

    async def _wish_store(self, row):
        self.pick = None
        if any(item.get("appid") == row["appid"] for item in self.wishlist()):
            return {**self._line("wish_already", n=row["name"]), "widget": self._deals_widget()}
        if not self._add_wish(row):
            return self._line("wish_full")
        price = row.get("price")
        if price is None and self.stores:
            try:
                price = (await self.stores.prices([row["appid"]])).get(str(row["appid"]))
            except FeedError:
                price = None
        detail = f"Ahora tiene {price['percent']} % de descuento: {money(price['final'], price['currency'])}." if price and price["percent"] else f"Cuesta {money(price['final'], price['currency'])}. Te aviso cuando baje." if price else "Te aviso cuando baje de precio."
        self.notice = {"text": f"{row['name']} queda en tu lista de deseos.", "appid": row["appid"]}
        return {**self._line("wish_added", n=row["name"], x=detail), "widget": self._deals_widget()}

    def _answer_pick(self, plain):
        """Devuelve una corutina si la frase responde a la pregunta, o None para que siga como cualquier otra orden."""
        options = self.pick["options"]
        if PICK_NO.match(plain):
            self.pick = None
            return self._line("wish_cancelled")
        number = PICK_NUMBER.match(plain)
        if number:
            index = PICK_WORDS.get(number["n"], len(options))
            return self._wish_store(options[index]) if index < len(options) else self._line("wish_which_again")
        if PICK_YES.match(plain):
            return self._wish_store(options[0]) if len(options) == 1 else self._line("wish_which_again")
        named = [row for row in options if title_score(re.sub(r"^(?:rina )?(?:el |la )", "", plain), row["name"])]
        return self._wish_store(named[0]) if len(named) == 1 else None

    async def _deal_of(self, name):
        """«Cuánto cuesta un café» también llega aquí: sin juego parecido, sigue la conversación."""
        if self.stores is None:
            return None
        try:
            match = self._best_store_match(name, await self.stores.search(name))
            price = (await self.stores.prices([match["appid"]])).get(str(match["appid"])) if match else None
        except FeedError:
            return self._line("failed")
        if not match or not price:
            return None
        text = money(price["final"], price["currency"])
        group = "deal_of" if price["percent"] else "deal_of_none"
        return {**self._line(group, n=match["name"], c=text, p=price["percent"]), "widget": {"type": "games", "open": True, "title": "Juegos", "tab": "deals"}}

    async def _show_deals(self):
        widget = {"type": "games", "open": True, "title": "Juegos", "tab": "deals"}
        try:
            data = await self._deals()
        except FeedError:
            return self._line("failed")
        rows = [*self._wish_rows(data), *self._library_rows(data)]
        discounted = [row for row in rows if row["percent"]]
        if not discounted:
            return {**self._line("deals_none"), "widget": widget}
        top = max(discounted, key=lambda row: row["percent"])
        return {**self._line("deals", k=len(discounted), x=f"El mejor: {top['name']}, a {top['price']} ({top['percent']} % menos)."), "widget": widget}

    # Calendario de juegos

    async def _show_games(self, plain):
        today = self.clock().date()
        month = wanted_month(plain, today)
        name = "Este mes" if month == f"{today.year}-{today.month:02d}" else month_label(month)
        widget = {"type": "games", "open": True, "title": "Juegos", "tab": "calendar", "month": month}
        ja = "今月" if name == "Este mes" else f"{int(month[5:])}月"
        try:
            rows = await self._calendar()
        except FeedError:
            return self._line("failed")
        shown = [row for row in rows if row["day"] and row["day"].startswith(month) and row["day"] >= today.isoformat()]
        if not shown:
            return {**self._line("games_none", p=ja, P=name), "widget": widget}
        first = min(shown, key=lambda row: (not row["notable"], row["rank"] if row["rank"] is not None else 999, row["day"]))
        day = datetime.date.fromisoformat(first["day"])
        return {**self._line("games_month", p=ja, P=name, k=len(shown), x=f"Destaca {first['name']}, el {day.day}/{day.month}."), "widget": widget}

    async def _game_date(self, name):
        """«¿Cuándo sale X?»: si está en el calendario, no hace falta gastar una búsqueda de Claude."""
        if self.stores is None:
            return None
        try:
            rows = await self._calendar(background=True)
        except FeedError:
            return None
        scored = [row for row in rows if row["day"] and title_score(name, row["name"]) == 3]
        if not scored:
            return None
        row = max(scored, key=lambda item: item["notable"])
        sources = [{"title": row["source"], "url": row["url"]}] if row["url"] else []
        day = datetime.date.fromisoformat(row["day"])
        image = media_path(self.media, row["image"]) if row["image"] else None
        widget = release_widget(row["name"], row["day"], f"Fecha según {row['source']}.", sources, self.clock().date(), media=None, image=None)
        return {**self._line("game_date", n=row["name"], d=long_day(day)), "widget": {**widget, "image": image or (self.media.register_steam(row["appid"]) if self.media and row["appid"] else None)}}

    # Avisos

    def _told(self, key):
        return self.memory.get_setting(f"{TOLD_PREFIX}{key}") is not None

    async def tick(self, now=None):
        """Se llama cada minuto. Sin nada seguido no consulta nada. Habla tras el saludo, y nunca en silencio ni en partida."""
        if self.notices is None or self.initiative is None:
            return None
        now = now or self.clock()
        await self._sync_release_dates(now)
        if now.hour < 5 or self.memory.get_setting("initiative_greeted") != now.date().isoformat():
            return None
        due = [*await self._due_episodes(now), *await self._due_deals()]
        if not due or not await asyncio.to_thread(self.initiative.present, now.replace(tzinfo=None)):
            return None
        return self._announce(due, now)

    async def _sync_release_dates(self, now):
        """Lo que se sigue por calendario se mantiene al día sin Claude. Un cambio de fecha lo avisa el seguimiento de siempre."""
        if self.releases is None or self.stores is None:
            return
        tracked = [item for item in self.releases.items() if item.get("source")]
        if not tracked:
            return
        try:
            rows = await self._calendar()
        except FeedError:
            return
        for item in tracked:
            row = next((candidate for candidate in rows if candidate["day"] and title_score(item["name"], candidate["name"]) == 3), None)
            if row and row["day"] != item["date"]:
                self.releases.apply_found(item["id"], row["day"], item["sources"])

    async def _due_episodes(self, now):
        followed = {row["id"] for row in self.followed()}
        if not followed:
            return []
        try:
            rows = await self._week()
        except FeedError:
            return []
        due = []
        for entry in rows:
            media = entry["media"]
            moment = self._moment(entry["at"], now)
            if media["id"] not in followed or moment.date() != now.date():
                continue
            key = f"{media['id']}_{entry['episode']}"
            soon = now < moment and (moment - now).total_seconds() <= self.config["reminder_minutes"] * 60
            values = {"e": entry["episode"], "n": media["title"], "h": _spoken_hour(moment), "c": f"{moment:%H:%M}", "m": max(1, round((moment - now).total_seconds() / 60))}
            if not self._told(f"{key}_day"):
                group = "ep_aired" if moment <= now else "ep_soon" if soon else "ep_today"
                due.append({"keys": [f"{key}_day", *([f"{key}_soon"] if soon or moment <= now else [])], "kind": "anime", "group": group, "values": values})
            elif soon and not self._told(f"{key}_soon"):
                due.append({"keys": [f"{key}_soon"], "kind": "anime", "group": "ep_soon", "values": values})
        return due

    async def _due_deals(self):
        """Solo la lista de deseos: un descuento de lo que ya tienes se ve en el widget, pero no merece interrumpir."""
        if not any(item.get("appid") for item in self.wishlist()) or self.stores is None:
            return []
        try:
            data = await self._deals()
        except FeedError:
            return []
        due = []
        for row in self._wish_rows(data):
            if row["percent"]:
                key = f"deal_{row['appid']}_{row['final']}"  # Una rebaja mayor sí se vuelve a decir.
                if not self._told(key):
                    due.append({"keys": [key], "kind": "deal", "group": "deal_notice", "values": {"n": row["name"], "c": row["price"], "p": row["percent"]}})
        return due

    def _spoken(self, due):
        """Con muchos a la vez, una sola frase: no debe leer una lista entera."""
        lines = []
        for kind, group in (("anime", "ep_many"), ("deal", "deal_many")):
            items = [item for item in due if item["kind"] == kind]
            if len(items) > MANY_ALERTS:
                lines.append(self._line(group, k=len(items), x=", ".join(item["values"]["n"] for item in items[:MANY_ALERTS]) + "…"))
            else:
                lines += [self._line(item["group"], **item["values"]) for item in items]
        return lines

    def _announce(self, due, now):
        for item in due:
            for key in item["keys"]:
                self.memory.set_setting(f"{TOLD_PREFIX}{key}", now.isoformat(timespec="seconds"))
        lines = self._spoken(due)
        widget = self._anime_widget(opens=False, tab="week") if any(item["kind"] == "anime" for item in due) else {"type": "games", "open": False, "title": "Juegos", "tab": "deals"}
        reply = {"expression": lines[0]["expression"], "ja": "".join(line["ja"] for line in lines), "es": " ".join(line["es"] for line in lines), "plain": True, "widget": widget}
        self.memory.set_setting("initiative_last", now.replace(tzinfo=None).isoformat(timespec="seconds"))
        self.notices.put_nowait({"say": reply, "initiative": True, "queued_at": time.monotonic()})
        return reply

    # Vistas

    def _anime_row(self, media, followed, now):
        moment = self._moment(media["next"]["at"], now) if media.get("next") else None
        return {"id": media["id"], "title": media["title"], "image": media_path(self.media, media.get("cover")), "format": media.get("format"), "episodes": media.get("episodes"), "score": media.get("score"), "url": media.get("url"),
                "status": media.get("status"), "start": start_label(media.get("start")), "followed": media["id"] in followed, "interest": self._interesting(media.get("names") or [media["title"]]),
                "next": {"episode": media["next"]["episode"], "day": moment.date().isoformat(), "time": f"{moment:%H:%M}", "weekday": moment.weekday(), "days": (moment.date() - now.date()).days} if moment else None}

    def _week_view(self, entries, day, now):
        followed = {row["id"] for row in self.followed()}
        today = now.date()
        days = [today + datetime.timedelta(days=offset) for offset in range(7)]
        groups = {date.isoformat(): [] for date in days}
        for entry in self._visible(entries, followed):
            moment = self._moment(entry["at"], now)
            key = moment.date().isoformat()
            if key in groups:
                media = entry["media"]
                groups[key].append({**self._anime_row(media, followed, now), "episode": entry["episode"], "time": f"{moment:%H:%M}", "premiere": entry["episode"] == 1, "finale": entry["episode"] == media.get("episodes"), "aired": moment <= now})
        selected = day if day in groups else today.isoformat()
        return {"days": [{"day": key, "count": len(rows), "mine": sum(row["followed"] for row in rows), "premieres": sum(row["premiere"] for row in rows)} for key, rows in groups.items()], "selected": selected, "rows": groups[selected]}

    async def anime_view(self, tab, day=None, season=None):
        now = self.clock()
        base = {"tab": tab, "followedCount": len(self.followed())}
        try:
            if tab == "seasons":
                return {**base, **await self._seasons_view(season, now)}
            if tab == "follow":
                return {**base, **await self._follow_view(now)}
            return {**base, **self._week_view(await self._week(background=True), day, now)}
        except FeedError as exc:
            LOG.warning("Anime: %s", exc)
            return {**base, "error": True}

    async def _seasons_view(self, wanted, now):
        current = season_of(now.date())
        seasons = [next_season(*current, step) for step in range(SEASONS_SHOWN)]
        parsed = parse_season_key(wanted)
        selected = parsed if parsed else current
        if selected not in seasons:
            seasons.insert(0, selected)
        rows = await self._season(*selected, background=True)
        followed = {row["id"] for row in self.followed()}
        shown = [self._anime_row(row, followed, now) for row in rows[:self.config["season_rows"]]]
        return {"seasons": [{"key": season_key(*item), "name": season_label(*item)[0], "months": season_label(*item)[1], "current": item == current} for item in seasons], "selected": season_key(*selected), "rows": shown, "total": len(rows)}

    async def _follow_view(self, now):
        saved = self.followed()
        ids = {row["id"] for row in saved}
        rows = []
        if saved:
            fresh = await self.cache.get(f"anime_followed_{len(saved)}_{sum(ids)}", self._hours("schedule_ttl_hours"), lambda: self.anime.by_ids(ids), background=True)
            rows = [self._anime_row(row, ids, now) for row in fresh]
            rows.sort(key=lambda row: (row["next"] is None, (row["next"] or {}).get("day") or ""))
        suggested = []
        try:
            season = await self._season(*season_of(now.date()), background=True)
            suggested = [self._anime_row(row, ids, now) for row in season if row["id"] not in ids and self._interesting(row["names"])][:6]
        except FeedError:
            pass
        return {"rows": rows, "suggested": suggested}

    def _following_games(self):
        return {normalize(item["name"]) for item in (self.releases.items() if self.releases else [])}

    def _calendar_row(self, row):
        image = media_path(self.media, row["image"]) if row["image"] else self.media.register_steam(row["appid"]) if self.media and row["appid"] else self.media.register_page(row["url"]) if self.media and row["url"] else None
        return {"id": row["id"], "name": row["name"], "day": row["day"], "label": row["label"], "platforms": row["platforms"], "url": row["url"], "image": image, "notable": row["notable"], "following": normalize(row["name"]) in self._following_games()}

    def _calendar_view(self, rows, month, now):
        today = now.date().isoformat()
        coming = [row for row in rows if row["day"] and row["day"] >= today]
        counts = {}
        for row in coming:
            counts[row["day"][:7]] = counts.get(row["day"][:7], 0) + 1
        months = sorted(counts)
        selected = month if month in counts else (months[0] if months else None)
        shown = sorted((row for row in coming if row["day"][:7] == selected), key=lambda row: (row["day"], not row["notable"], row["rank"] if row["rank"] is not None else 999))
        undated = [row for row in rows if not row["day"] and row["rank"] is not None]
        wiki = bool(self.stores and self.stores.wiki_contact)
        return {"months": [{"key": key, "label": month_label(key), "count": counts[key]} for key in months], "selected": selected, "wikipedia": wiki,
                "rows": [self._calendar_row(row) for row in shown[:self.config["calendar_rows"]]], "undated": [self._calendar_row(row) for row in undated[:self.config["calendar_rows"] // 2]]}

    def _price_row(self, appid, name, price, image=None):
        return {"id": f"steam:{appid}", "appid": appid, "name": name, "url": f"https://store.steampowered.com/app/{appid}/", "image": media_path(self.media, image) if image else self.media.register_steam(appid) if self.media else None,
                "percent": price["percent"] if price else 0, "final": price["final"] if price else None, "price": money(price["final"], price["currency"]) if price else None,
                "old": money(price["initial"], price["currency"]) if price and price["percent"] and price.get("initial") else None}

    def _wish_rows(self, data):
        rows = []
        for item in self.wishlist():
            if not item.get("appid"):
                continue
            price = data["prices"].get(str(item["appid"]))
            best = data["best"].get(str(item["appid"]))
            rows.append({**self._price_row(item["appid"], item["name"], price, item.get("image")), "best": best})
        return sorted(rows, key=lambda row: (-row["percent"], row["name"]))

    def _library_rows(self, data):
        wished = {item.get("appid") for item in self.wishlist()}
        rows = [self._price_row(row["appid"], row["name"], data["prices"].get(str(row["appid"]))) for row in data["library"] if row["appid"] not in wished]
        return sorted((row for row in rows if row["percent"]), key=lambda row: -row["percent"])

    def _offer_rows(self, rows):
        wished = {item.get("appid") for item in self.wishlist()}
        return [{**self._price_row(row["appid"], row["name"], row.get("price"), row.get("image")), "wished": row["appid"] in wished} for row in rows]

    async def _deals_extras(self, query):
        """Lo que solo vale en este momento: la pregunta abierta, lo recién añadido y lo que se está buscando. No se guarda."""
        extras = {}
        if self.pick and time.monotonic() - self.pick["at"] < FOLLOW_UP_MINUTES * 60:
            extras["pick"] = {"query": self.pick["query"], "options": self._offer_rows(self.pick["options"])}
        if self.notice:
            extras["notice"], self.notice = self.notice, None
        query = " ".join(query.split())[:80] if isinstance(query, str) else ""
        if len(query) >= MIN_QUERY_CHARS and self.stores:
            extras["query"] = query
            try:
                rows = store_options(query, await self._store_search(query), addons=True)[:RESULT_ROWS]  # Se ve y se elige: «Silksong» no debe esconderse tras «Hollow Knight».
            except FeedError:
                return {**extras, "results": [], "searchFailed": True}
            self.offered.update({row["appid"]: row for row in rows})
            extras["results"] = self._offer_rows(rows)
        return extras

    async def games_view(self, tab, month=None, query=None):
        now = self.clock()
        try:
            if tab == "deals":
                data = await self._deals(background=True)
                wish = self._wish_rows(data)
                library = self._library_rows(data)
                featured = [] if any(row["percent"] for row in [*wish, *library]) else [self._price_row(row["appid"], row["name"], row["price"], row["image"]) for row in data["featured"][:6]]
                extras = await self._deals_extras(query)
                return {"tab": tab, "wish": wish, "library": library, "featured": featured, **extras, "transient": bool(extras)}
            return {"tab": tab, **self._calendar_view(await self._calendar(background=True), month, now)}
        except FeedError as exc:
            LOG.warning("Juegos: %s", exc)
            return {"tab": tab, "error": True}

    async def act(self, action, target):
        """Solo acepta identificadores de lo que las fuentes acaban de dar: la app no decide qué se guarda."""
        if action == "anime_follow" and isinstance(target, int) and self.anime:
            rows = await self.anime.by_ids([target])
            if rows:
                self._store_anime(rows[0])
        elif action == "anime_unfollow" and isinstance(target, int):
            self._save_followed([row for row in self.followed() if row["id"] != target])
        elif action == "game_follow" and isinstance(target, str):
            row = next((item for item in self.cache.peek("game_calendar") or [] if item["id"] == target), None)
            if row:
                await self._store_game({"name": row["name"], "appid": row["appid"], "day": row["day"], "coming": True, "image": row["image"], "url": row["url"], "source": row["source"]})
        elif action == "game_unfollow" and isinstance(target, str):
            row = next((item for item in self.cache.peek("game_calendar") or [] if item["id"] == target), None)
            if row:
                self._stop(row["name"])
        elif action == "wish_pick" and target in self.offered:
            await self._wish_store(self.offered[target])
        elif action == "wish_cancel":
            self.pick = None
        elif action == "wish_remove" and isinstance(target, str):
            self._save_wishlist([item for item in self.wishlist() if item["id"] != target])

    # Hoy

    def today_view(self):
        """Lo más cercano para el widget Hoy. Solo lee lo guardado: abrir Hoy no espera a nadie y lo viejo se renueva por detrás."""
        now = self.clock()
        today = now.date()
        self._refresh_in_background()
        followed = {row["id"] for row in self.followed()}
        entries = [entry for entry in self.cache.peek("anime_week") or [] if self._moment(entry["at"], now).date() == today]
        visible = self._visible(entries, followed)
        mine = [entry for entry in visible if entry["media"]["id"] in followed]
        # De lo que no sigue solo interesa lo que falta: lo de esta mañana ya no es una novedad.
        chosen = mine or sorted((entry for entry in visible if self._moment(entry["at"], now) > now), key=lambda entry: -entry["media"]["popularity"])[:3]
        anime = [{"title": entry["media"]["title"], "episode": entry["episode"], "time": f"{self._moment(entry['at'], now):%H:%M}", "followed": entry["media"]["id"] in followed,
                  "image": media_path(self.media, entry["media"].get("cover"))} for entry in sorted(chosen, key=lambda entry: entry["at"])]
        calendar = self.cache.peek("game_calendar") or []
        soon_limit = (today + datetime.timedelta(days=7)).isoformat()
        soon = sorted((row for row in calendar if row["day"] and today.isoformat() <= row["day"] <= soon_limit), key=lambda row: (not row["notable"], row["rank"] if row["rank"] is not None else 999))[:3]
        deals_data = self.cache.peek("deals")
        deals = []
        if deals_data:
            discounted = [row for row in [*self._wish_rows(deals_data), *self._library_rows(deals_data)] if row["percent"]]
            deals = [{"name": row["name"], "price": row["price"], "percent": row["percent"]} for row in sorted(discounted, key=lambda row: -row["percent"])[:3]]
        return {"anime": anime, "games": [{"name": row["name"], "day": row["day"], "image": self._calendar_row(row)["image"]} for row in sorted(soon, key=lambda row: row["day"])], "deals": deals}

    def _refresh_in_background(self):
        if self.anime is not None:
            self.cache.refresh("anime_week", self._hours("schedule_ttl_hours"), self._fetch_week)
        if self.stores is not None:
            self.cache.refresh("game_calendar", self._hours("calendar_ttl_hours"), self._fetch_calendar)
            self.cache.refresh("deals", self._hours("deals_ttl_hours"), self._fetch_deals)

    async def close(self):
        if self.anime:
            await self.anime.close()
        if self.stores:
            await self.stores.close()


def load_config():
    return json.loads((ROOT / "config" / "upcoming.json").read_text(encoding="utf-8"))
