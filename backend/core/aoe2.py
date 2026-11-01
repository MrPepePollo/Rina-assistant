"""Las partidas de Age of Empires II de Sebas: las guarda, calcula sus estadísticas y responde. Los números los da el código."""
import asyncio
import datetime
import json
import logging
import re
from pathlib import Path

from core.game_comments import LineBank
from tools.aoe2 import UNKNOWN_MAP, Aoe2Error
from tools.games import normalize

ROOT = Path(__file__).resolve().parents[2]
LOG = logging.getLogger("rina.aoe2")
STATS_KEY = "aoe2_stats"
DEFAULT_FILTER = "ranked"
MATCH_ROWS = 100
SERIES_POINTS = 60
FORM_ROWS = 10
TOP_CIVS = 3
VOICE_WAIT_S = 6
LEAD = r"^(?:rina )?(?:por favor )?"
SHOW = r"(?:(?:abre|muestra|ensena|ver|dame|dime)(?:me)? )?"
GAME = r"(?:age(?: of empires)?(?: ?2| ii)?|aoe ?2?)"
IN_GAME = rf"(?: (?:de|del|en) {GAME})?"
SUMMARY = re.compile(LEAD + rf"(?:{SHOW}(?:mis |las |los )?(?:estadisticas|stats|numeros) (?:de|del|en) {GAME}"
                            rf"|como (?:voy|me va|ando|estoy) en {GAME}"
                            rf"|(?:cual es |cuanto tengo de |dime )?mi (?:elo|rating){IN_GAME}"
                            rf"|(?:cual es )?mi puntuacion (?:de|del|en) {GAME})$")
CIVS = re.compile(LEAD + rf"(?:{SHOW}mis civilizaciones{IN_GAME}"
                         rf"|(?:con )?(?:que|cual) (?:civ|civs|civilizacion|civilizaciones)(?: es la que)? (?:he jugado|juego|uso|he usado)(?: mas)?{IN_GAME}"
                         rf"|(?:cual es )?mi civilizacion (?:favorita|mas jugada){IN_GAME})$")
MAPS = re.compile(LEAD + rf"(?:{SHOW}(?:mis )?mapas (?:de|del|en) {GAME}|en (?:que|cual) mapas? (?:gano|juego|he jugado|me va)(?: mas| mejor)?{IN_GAME})$")
MATCHES = re.compile(LEAD + rf"{SHOW}(?:mis )?(?:ultimas )?partidas (?:de|del|en) {GAME}$")
LAST = re.compile(LEAD + rf"(?:como me fue en (?:mi )?ultima partida|(?:gane|perdi) (?:mi )?ultima partida|{SHOW}(?:mi )?ultima partida (?:de|del|en) {GAME}){IN_GAME}$")
CIV_STAT = re.compile(LEAD + r"(?:como me va|que tal me va|cuanto gano|como voy) con (?:los |las |el |la )?(?P<civ>.+)$")


def _stem(word):
    return re.sub(r"(?:es|s)$", "", word)


def _count(number, one, many):
    return f"{number} {one if number == 1 else many}"


def _rate(wins, losses):
    decided = wins + losses
    return round(100 * wins / decided) if decided else None


def _group(rows, key_of):
    """Partidas, victorias y derrotas por civilización o mapa, primero lo más jugado."""
    groups = {}
    for row in rows:
        item = groups.setdefault(key_of(row), {"key": key_of(row), "games": 0, "wins": 0, "losses": 0, "last": 0})
        item["games"] += 1
        item["wins"] += row["won"] == 1
        item["losses"] += row["won"] == 0
        item["last"] = max(item["last"], row["started_at"])
    found = [{**item, "rate": _rate(item["wins"], item["losses"])} for item in groups.values()]
    return sorted(found, key=lambda item: (-item["games"], -(item["rate"] or 0), item["key"]))


class Aoe2Director:
    def __init__(self, memory, client=None, files=None, media=None, seed=None, clock=None):
        self.memory, self.client, self.files, self.media = memory, client, files, media
        self.lines = LineBank(json.loads((ROOT / "persona" / "avisos_aoe2.json").read_text(encoding="utf-8")), seed)
        self.clock = clock or (lambda: datetime.datetime.now().astimezone())
        self.task = None
        self.checked = None
        self.failed = False

    @property
    def config(self):
        return self.client.config

    # Sincronización

    async def sync(self):
        """Guarda lo nuevo. Si la API falla, lo guardado sigue valiendo y se reintenta en la siguiente vuelta."""
        try:
            races = await self.client.races()
            matches = await self.client.matches(races)
            stats = await self.client.stats()
        except Aoe2Error as exc:
            self.failed = True
            LOG.warning("No se pudo consultar AoE2: %s", exc)
            return
        self.memory.add_aoe2_matches(matches)
        self.memory.set_setting(STATS_KEY, json.dumps(stats, ensure_ascii=False))
        self.failed = False
        self.checked = self.clock()

    def _stale(self):
        return self.checked is None or (self.clock() - self.checked).total_seconds() >= self.config["stale_seconds"]

    def _start_sync(self):
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self.sync(), name="aoe2_sync")
        return self.task

    async def tick(self):
        if self.client is not None:
            await self._start_sync()

    # Datos para mostrar

    def _stats(self):
        saved = self.memory.get_setting(STATS_KEY)
        return json.loads(saved) if saved else {"alias": "", "country": "", "ladders": []}

    def _image(self, path):
        return self.media.register_file(path) if self.media and path else None

    def _civ(self, key):
        civ = self.files.civ(key) if self.files else {"name": key, "image": None}
        return {"name": civ["name"], "image": self._image(civ["image"])}

    def _map(self, map_id):
        found = self.files.map(map_id) if self.files else UNKNOWN_MAP
        return {"name": found["name"], "image": self._image(found["image"])}

    def _map_key(self, row):
        """Las de mapa desconocido se agrupan todas en una, con 0 y no None porque las claves se ordenan."""
        return row["map_id"] if self.files and row["map_id"] in self.files.maps else 0

    def _rows(self, mode):
        rows = self.memory.aoe2_matches()
        types = self.config["filters"][mode]["types"]
        return rows if types is None else [row for row in rows if row["match_type"] in types]

    def _ladders(self, rows):
        """Totales de toda la carrera según el juego, con la evolución de lo que Rina ha guardado."""
        found = []
        stats = {ladder["id"]: ladder for ladder in self._stats()["ladders"]}
        for ladder in self.config["ladders"]:
            stat = stats.get(ladder["id"])
            if stat is None:
                continue
            played = [row for row in rows if row["match_type"] in ladder["types"] and row["new_rating"]]
            series = [{"t": row["started_at"], "r": row["new_rating"]} for row in reversed(played)][-SERIES_POINTS:]
            found.append({**stat, "name": ladder["name"], "rate": _rate(stat["wins"], stat["losses"]), "series": series})
        return found

    def _match_view(self, row):
        when = datetime.datetime.fromtimestamp(row["started_at"]).astimezone()
        delta = row["new_rating"] - row["old_rating"] if row["match_type"] in self._rated_types() and row["new_rating"] and row["old_rating"] else None
        return {
            "id": row["id"], "day": when.date().isoformat(), "time": f"{when:%H:%M}", "mode": self.config["modes"].get(str(row["match_type"]), "Otro modo"),
            "map": self._map(row["map_id"]), "civ": self._civ(row["civ"]), "won": row["won"], "delta": delta,
            "rating": row["new_rating"] if delta is not None else None, "seconds": max(0, row["ended_at"] - row["started_at"]),
            "players": [{"alias": player["alias"], "civ": self._civ(player["civ"]), "team": player["team"], "won": player["won"], "me": player["id"] == self.config["profile_id"]} for player in row["players"]],
        }

    def _rated_types(self):
        return {kind for ladder in self.config["ladders"] for kind in ladder["types"]}

    def view(self, mode=None, force=False):
        """Responde con lo guardado sin esperar a la API; si hace falta, consulta aparte y la app vuelve a pedir."""
        if self.client is None:
            return {"available": False}
        if force or self._stale():
            self._start_sync()
        mode = mode if mode in self.config["filters"] else DEFAULT_FILTER
        rows = self._rows(mode)
        everything = self.memory.aoe2_matches()
        civs = [{**item, **self._civ(item["key"])} for item in _group(rows, lambda row: row["civ"])]
        maps = [{**item, **self._map(item["key"])} for item in _group(rows, self._map_key)]
        stats = self._stats()
        return {
            "available": True, "alias": stats["alias"], "ladders": self._ladders(everything), "mode": mode,
            "filters": [{"id": key, "label": value["label"]} for key, value in self.config["filters"].items()],
            "count": len(rows), "total": len(everything), "since": min((row["started_at"] for row in everything), default=None),
            "form": [row["won"] for row in rows[:FORM_ROWS]], "top": civs[:TOP_CIVS], "civs": civs, "maps": maps,
            "matches": [self._match_view(row) for row in rows[:MATCH_ROWS]],
            "syncing": self.task is not None and not self.task.done(), "failed": self.failed,
        }

    # Órdenes

    def _widget(self, tab):
        return {"type": "aoe2", "open": True, "title": "AoE2", "tab": tab}

    def _line(self, group, **values):
        line = self.lines.pick(group)
        for key, value in values.items():
            line["ja"] = line["ja"].replace(f"{{{key}}}", str(value))
            line["es"] = line["es"].replace(f"{{{key}}}", str(value))
        return line

    def _civ_named(self, text):
        """La clave de la civilización que se nombró, en español o en el inglés del juego, o None."""
        wanted = _stem(normalize(text))
        civs = self.files.civs if self.files else {}
        return next((key for key, civ in civs.items() if key != "Gaia" and wanted in (_stem(normalize(civ["name"])), _stem(normalize(key)))), None)

    async def _fresh(self):
        """Para responder con la última partida. Si la API tarda, se responde con lo guardado."""
        if not self._stale():
            return
        try:
            await asyncio.wait_for(asyncio.shield(self._start_sync()), VOICE_WAIT_S)
        except TimeoutError:
            pass

    async def respond(self, text):
        """Devuelve la frase con su widget, o None si no es una orden sobre AoE2."""
        if self.client is None:
            return None
        plain = normalize(text)
        civ_match = CIV_STAT.match(plain)
        civ = self._civ_named(civ_match["civ"]) if civ_match else None
        action = (self._last if LAST.match(plain) else self._summary if SUMMARY.match(plain) else self._civ_list if CIVS.match(plain)
                  else self._map_list if MAPS.match(plain) else self._match_list if MATCHES.match(plain) else None)
        if action is None and civ is None:
            return None
        await self._fresh()
        if not self.memory.aoe2_matches():
            return self._line("failed" if self.failed else "no_data")
        return self._civ_stat(civ) if civ else action()

    def _summary(self):
        parts = [f"{ladder['name']}: {ladder['rating']}, con {ladder['rate']} % de victorias." for ladder in self._ladders([])]
        top = _group(self._rows(DEFAULT_FILTER), lambda row: row["civ"])
        if top:
            parts.append(f"Más jugada: {self._civ(top[0]['key'])['name']}.")
        return {**self._line("summary", x=" ".join(parts) or "Aquí tienes tus números."), "widget": self._widget("summary")}

    def _civ_list(self):
        rows = self._rows("all")
        top = _group(rows, lambda row: row["civ"])
        names = ", ".join(f"{self._civ(item['key'])['name']} ({item['games']})" for item in top[:TOP_CIVS])
        return {**self._line("civs", x=f"Las que más juegas: {names}. Son {len(rows)} partidas guardadas."), "widget": self._widget("civs")}

    def _map_list(self):
        rows = self._rows("all")
        top = _group(rows, self._map_key)
        names = ", ".join(f"{self._map(item['key'])['name']} ({item['games']})" for item in top[:TOP_CIVS])
        return {**self._line("maps", x=f"Donde más juegas: {names}. Son {len(rows)} partidas guardadas."), "widget": self._widget("maps")}

    def _match_list(self):
        form = [row["won"] for row in self._rows("all")[:FORM_ROWS]]
        wins, losses = form.count(1), form.count(0)
        return {**self._line("matches", x=f"De las últimas {len(form)}: {_count(wins, 'victoria', 'victorias')} y {_count(losses, 'derrota', 'derrotas')}."), "widget": self._widget("matches")}

    def _last(self):
        row = self.memory.aoe2_matches()[0]
        view = self._match_view(row)
        result = "Ganaste" if row["won"] == 1 else "Perdiste" if row["won"] == 0 else "Sin resultado"
        delta = f" ({view['delta']:+d})" if view["delta"] is not None else ""
        group = "last_win" if row["won"] == 1 else "last_loss" if row["won"] == 0 else "matches"
        return {**self._line(group, x=f"{result}{delta}: {view['civ']['name']} en {view['map']['name']}, {view['mode']}."), "widget": self._widget("matches")}

    def _civ_stat(self, key):
        name = self._civ(key)["name"]
        item = next((item for item in _group(self._rows("all"), lambda row: row["civ"]) if item["key"] == key), None)
        if item is None:
            return {**self._line("no_civ", x=name), "widget": self._widget("civs")}
        rate = f", {item['rate']} % de victorias" if item["rate"] is not None else ""
        record = f"{_count(item['games'], 'partida guardada', 'partidas guardadas')}, {_count(item['wins'], 'victoria', 'victorias')} y {_count(item['losses'], 'derrota', 'derrotas')}"
        return {**self._line("civ_stat", x=f"{name}: {record}{rate}."), "widget": self._widget("civs")}
