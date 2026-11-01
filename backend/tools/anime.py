"""Anime desde la API GraphQL pública de AniList, sin clave. Solo viajan temporada, fechas o el título buscado, nunca datos de Sebas."""
import httpx

from tools.feeds import FeedError

URL = "https://graphql.anilist.co"
TIMEOUT_S = 12
PER_PAGE = 50
MAX_AIRING_PAGES = 6  # Una semana real ocupa 3 páginas: esto solo evita un bucle si la API cambia.
FORMATS = ["TV", "TV_SHORT", "ONA", "OVA", "SPECIAL", "MOVIE"]
ACTIVE = ["RELEASING", "NOT_YET_RELEASED", "HIATUS"]
MEDIA = """id title{romaji english native} synonyms format status episodes season seasonYear startDate{year month day}
coverImage{large medium} siteUrl averageScore popularity isAdult nextAiringEpisode{episode airingAt}"""
SEASON_QUERY = f"""query($page:Int,$season:MediaSeason,$year:Int,$formats:[MediaFormat]){{Page(page:$page,perPage:{PER_PAGE}){{pageInfo{{hasNextPage}}
media(type:ANIME,season:$season,seasonYear:$year,sort:POPULARITY_DESC,isAdult:false,format_in:$formats){{{MEDIA}}}}}}}"""
AIRING_QUERY = f"""query($page:Int,$start:Int,$end:Int){{Page(page:$page,perPage:{PER_PAGE}){{pageInfo{{hasNextPage}}
airingSchedules(airingAt_greater:$start,airingAt_lesser:$end,sort:TIME){{episode airingAt media{{{MEDIA}}}}}}}}}"""
SEARCH_QUERY = f"""query($search:String,$status:[MediaStatus]){{Page(page:1,perPage:10){{
media(search:$search,type:ANIME,sort:SEARCH_MATCH,isAdult:false,status_in:$status){{{MEDIA}}}}}}}"""
BY_ID_QUERY = f"""query($ids:[Int]){{Page(page:1,perPage:{PER_PAGE}){{media(id_in:$ids,type:ANIME){{{MEDIA}}}}}}}"""


def parse_media(media):
    """Lo mínimo para listas y avisos. None si es para adultos o no tiene la forma esperada."""
    try:
        if media.get("isAdult"):
            return None
        title = media["title"]
        names = [title.get("english"), title.get("romaji"), *(media.get("synonyms") or [])]
        next_episode = media.get("nextAiringEpisode")
        cover = media.get("coverImage") or {}
        return {
            "id": media["id"], "title": title.get("english") or title.get("romaji") or title.get("native") or "?", "names": [name for name in names if name],
            "format": media.get("format"), "status": media.get("status"), "episodes": media.get("episodes"), "cover": cover.get("medium") or cover.get("large"),
            "url": media.get("siteUrl"), "score": media.get("averageScore"), "popularity": media.get("popularity") or 0, "start": media.get("startDate") or {},
            "next": {"episode": next_episode["episode"], "at": next_episode["airingAt"]} if next_episode else None,
        }
    except (KeyError, TypeError, AttributeError):
        return None


class AniListClient:
    def __init__(self, transport=None):
        self.http = httpx.AsyncClient(timeout=TIMEOUT_S, transport=transport, headers={"Accept": "application/json"})

    async def _query(self, query, **variables):
        """La API está limitada a 30 consultas por minuto: quien llama guarda el resultado horas."""
        try:
            response = await self.http.post(URL, json={"query": query, "variables": variables})
            response.raise_for_status()
            page = response.json()["data"]["Page"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            raise FeedError(f"AniList: {exc.__class__.__name__}") from exc
        if not isinstance(page, dict):
            raise FeedError("AniList: respuesta sin datos")
        return page

    async def season(self, season, year, pages):
        rows = []
        for page in range(1, pages + 1):
            data = await self._query(SEASON_QUERY, page=page, season=season, year=year, formats=FORMATS)
            rows += [row for row in map(parse_media, data.get("media") or []) if row]
            if not (data.get("pageInfo") or {}).get("hasNextPage"):
                break
        return rows

    async def airing(self, start, end):
        """Capítulos entre dos instantes, en orden. Incluye las series que siguen de otras temporadas."""
        rows = []
        for page in range(1, MAX_AIRING_PAGES + 1):
            data = await self._query(AIRING_QUERY, page=page, start=start, end=end)
            for entry in data.get("airingSchedules") or []:
                media = parse_media(entry.get("media") or {})
                if media and isinstance(entry.get("airingAt"), int):
                    rows.append({"episode": entry.get("episode"), "at": entry["airingAt"], "media": media})
            if not (data.get("pageInfo") or {}).get("hasNextPage"):
                break
        return rows

    async def search(self, title):
        """Primero lo que está en emisión o anunciado: «Black Clover» acabó, pero su segunda temporada no."""
        active = await self._query(SEARCH_QUERY, search=title, status=ACTIVE)
        finished = await self._query(SEARCH_QUERY, search=title, status=["FINISHED"])
        return [[row for row in map(parse_media, page.get("media") or []) if row] for page in (active, finished)]

    async def by_ids(self, ids):
        data = await self._query(BY_ID_QUERY, ids=list(ids)[:PER_PAGE])
        return [row for row in map(parse_media, data.get("media") or []) if row]

    async def close(self):
        await self.http.aclose()
