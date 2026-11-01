"""Age of Empires II: la API pública del juego y sus archivos instalados. Solo lectura: no toca el juego.

La API no tiene documentación oficial. A ella solo llega el número de perfil.
"""
import base64
import json
import re
import zlib
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
API = "https://aoe-api.worldsedgelink.com/community/leaderboard/"
TITLE = "age2"
TIMEOUT_S = 15
STEAM_ROOT = Path.home() / ".local" / "share" / "Steam"
WIN, LOSS = 1, 0
STRING_LINE = re.compile(r'^(\d+)\s+"(.*)"')
MAP_OPTION = b"10"
UNKNOWN_MAP = {"name": "Mapa desconocido", "image": None}


class Aoe2Error(Exception):
    """La API no respondió o cambió de forma."""


def load_config():
    return json.loads((ROOT / "config" / "aoe2.json").read_text(encoding="utf-8"))


def parse_races(data):
    """Número de civilización → nombre interno. Hay huecos: no se puede deducir por posición."""
    try:
        return {int(race["id"]): race["name"] for race in data["races"]}
    except (KeyError, TypeError, ValueError) as exc:
        raise Aoe2Error("Tabla de civilizaciones inesperada") from exc


def parse_stats(data):
    """Datos del perfil y totales por clasificación."""
    try:
        members = [member for group in data["statGroups"] for member in group["members"]]
        groups = {group["id"]: group for group in data["statGroups"]}
        ladders = [{
            "id": stat["leaderboard_id"], "rating": stat["rating"], "highest": stat["highestrating"], "wins": stat["wins"], "losses": stat["losses"],
            "streak": stat["streak"], "rank": stat["rank"], "last": stat["lastmatchdate"],
        } for stat in data["leaderboardStats"] if len(groups[stat["statgroup_id"]]["members"]) == 1]
    except (KeyError, TypeError) as exc:
        raise Aoe2Error("Estadísticas inesperadas") from exc
    return {"alias": members[0]["alias"] if members else "", "country": members[0].get("country", "") if members else "", "ladders": ladders}


def _result(value):
    return value if value in (WIN, LOSS) else None


def parse_map_id(options):
    """El mapa que se jugó, o None. `mapname` no sirve: en muchas partidas nombra otro mapa, y aquí viene el real, como número de su nombre en el juego.

    `options` es base64 de zlib de un texto entre comillas, y ese texto es base64 de un byte seguido de pares «clave:valor» con su largo delante.
    """
    try:
        payload = base64.b64decode(zlib.decompress(base64.b64decode(options)).strip(b'"\0'))
        position = 1
        while position < len(payload):
            size = int.from_bytes(payload[position:position + 4], "little")
            key, _, value = payload[position + 4:position + 4 + size].partition(b":")
            if key == MAP_OPTION:
                return int(value)
            position += 4 + size
    except (TypeError, ValueError, zlib.error):
        pass
    return None


def parse_match(raw, profile_id, races, aliases):
    """Convierte una partida en la fila que se guarda, o None si Sebas no está en ella o el formato no es el esperado."""
    try:
        results = raw["matchhistoryreportresults"]
        mine = next((row for row in results if row["profile_id"] == profile_id), None)
        if mine is None:
            return None
        member = next((row for row in raw.get("matchhistorymember") or [] if row["profile_id"] == profile_id), {})
        players = [{"id": row["profile_id"], "alias": aliases.get(row["profile_id"], ""), "civ": races.get(row["civilization_id"], f"#{row['civilization_id']}"),
                    "team": row["teamid"], "won": _result(row["resulttype"])} for row in results]
        return {
            "id": raw["id"], "started_at": raw["startgametime"], "ended_at": raw["completiontime"], "map": raw["mapname"], "map_id": parse_map_id(raw.get("options")), "match_type": raw["matchtype_id"],
            "civ": races.get(mine["civilization_id"], f"#{mine['civilization_id']}"), "won": _result(mine["resulttype"]),
            "old_rating": member.get("oldrating"), "new_rating": member.get("newrating"), "players": players,
        }
    except (KeyError, TypeError) as exc:
        raise Aoe2Error("Partida inesperada") from exc


class Aoe2Client:
    def __init__(self, config=None, transport=None):
        self.config = config or load_config()
        self.http = httpx.AsyncClient(timeout=TIMEOUT_S, transport=transport)

    async def _get(self, path, params):
        try:
            response = await self.http.get(API + path, params={"title": TITLE, **params})
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise Aoe2Error(type(exc).__name__) from exc
        if not isinstance(data, dict) or (data.get("result") or {}).get("code") != 0:
            raise Aoe2Error("Respuesta rechazada")
        return data

    async def races(self):
        return parse_races(await self._get("getAvailableLeaderboards", {}))

    async def stats(self):
        return parse_stats(await self._get("getPersonalStat", {"profile_ids": f"[{self.config['profile_id']}]"}))

    async def matches(self, races):
        """Como mucho las 10 últimas de cada modo: por eso Rina las va guardando."""
        profile_id = self.config["profile_id"]
        data = await self._get("getRecentMatchHistory", {"profile_ids": f"[{profile_id}]"})
        try:
            aliases = {profile["profile_id"]: profile["alias"] for profile in data.get("profiles") or []}
            rows = [parse_match(raw, profile_id, races, aliases) for raw in data["matchHistoryStats"]]
        except (KeyError, TypeError) as exc:
            raise Aoe2Error("Historial inesperado") from exc
        return [row for row in rows if row]

    async def close(self):
        await self.http.aclose()


def find_install(app_id, steam_root=STEAM_ROOT):
    """Carpeta del juego en cualquier biblioteca de Steam, o None. Un disco desmontado simplemente no aporta."""
    try:
        folders = (Path(steam_root) / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for library in re.findall(r'"path"\s+"([^"]+)"', folders):
        try:
            manifest = Path(library, "steamapps", f"appmanifest_{app_id}.acf").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        folder = re.search(r'"installdir"\s+"([^"]+)"', manifest)
        if folder and Path(library, "steamapps", "common", folder[1]).is_dir():
            return Path(library, "steamapps", "common", folder[1])
    return None


def _strings(path):
    found = {}
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            match = STRING_LINE.match(line)
            if match:
                found.setdefault(match[1], match[2])
    return found


class GameFiles:
    """Nombres, logos e iconos del juego instalado. Sin el juego, las civilizaciones usan el nombre de la API, los mapas no tienen nombre y no hay imágenes."""

    def __init__(self, install, language="mx"):
        self.civs, self.maps = {}, {}
        if install is None:
            return
        resources = Path(install) / "resources"
        try:
            strings = _strings(resources / language / "strings" / "key-value" / "key-value-strings-utf8.txt")
            civ_list = json.loads((resources / "_common" / "dat" / "civilizations.json").read_text(encoding="utf-8"))["civilization_list"]
            map_list = json.loads((resources / "_common" / "dat" / "maps.json").read_text(encoding="utf-8"))["map_list"]
        except (OSError, ValueError, KeyError):
            return
        art = resources / "_common" / "wpfg"
        for civ in civ_list:
            image = art / civ.get("tech_tree_image_path", "").lstrip("/")
            self.civs[civ["internal_name"]] = {"name": strings.get(str(civ.get("name_string_id")), civ["internal_name"]), "image": image if image.is_file() else None}
        for item in map_list:
            script = item.get("script_filename")
            if script:
                icon = art / "resources" / "mapicons" / f"{item.get('map_icon_filename')}.png"
                self.maps[item.get("name_string_id")] = {"name": strings.get(str(item.get("name_string_id")), script), "image": icon if icon.is_file() else None}

    def civ(self, key):
        return self.civs.get(key) or {"name": key, "image": None}

    def map(self, map_id):
        return self.maps.get(map_id) or UNKNOWN_MAP
