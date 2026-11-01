"""Calendario y precios de juegos sin clave: tienda de Steam, Wikipedia y CheapShark. Solo viajan números de juego y títulos."""
import asyncio
import datetime
import html
import re

import httpx

from tools.feeds import FeedError

TIMEOUT_S = 15
STEAM = "https://store.steampowered.com"
WIKI_API = "https://en.wikipedia.org/w/api.php"
WIKI_PAGE = "https://en.wikipedia.org/wiki/"
CHEAPSHARK = "https://www.cheapshark.com/api/1.0"
USER_AGENT = "Rina-assistant/0.1"
PRICE_CHUNK = 50
MAX_PARALLEL = 2  # CheapShark corta a quien insiste.
MONTHS = {name: number for number, name in enumerate(("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"), 1)}
MONTHS.update({name[:3]: number for name, number in list(MONTHS.items())})
# Descriptores de contenido de Steam: 1, 3 y 4 son contenido sexual.
ADULT_DESCRIPTORS = {"1", "3", "4"}
PLATFORMS = {"WIN": "PC", "LIN": "Linux", "PS5": "PS5", "PS4": "PS4", "XBX/S": "Xbox", "XBO": "Xbox One", "NS2": "Switch 2", "NS": "Switch", "OSX": "Mac"}
WIKI_KINDS = {"original", "remake", "remaster", "expansion", "early access"}
ROW = re.compile(r'<a href="https://store\.steampowered\.com/app/\d+.*?(?=<a href="https://store\.steampowered\.com/|\Z)', re.S)
APP_ID = re.compile(r'data-ds-appid="(\d+)"')
DESCRIPTORS = re.compile(r'data-ds-descids="\[([\d,]*)\]"')
CAPSULE = re.compile(r'<img src="([^"]+)"')
TITLE = re.compile(r'<span class="title">(.*?)</span>', re.S)
RELEASED = re.compile(r'search_released[^>]*>\s*(.*?)\s*</div>', re.S)
DAY_FIRST = re.compile(r"^(\d{1,2}) ([A-Za-z]+),? (\d{4})$")
MONTH_FIRST = re.compile(r"^([A-Za-z]+) (\d{1,2}),? (\d{4})$")
MONTH_ONLY = re.compile(r"^([A-Za-z]+),? (\d{4})$")
QUARTER = re.compile(r"^Q([1-4]) (\d{4})$")
WIKI_DATE = re.compile(r"^(?:.*\|\s*)?([A-Z][a-z]+) (\d{1,2})$")
WIKI_LINK = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
STEAM_REF = re.compile(r"store\.steampowered\.com/app/(\d+)")


def parse_release(text):
    """Convierte la fecha que muestra Steam. Devuelve (día ISO o None, etiqueta en español o None)."""
    text = " ".join(html.unescape(text or "").split())
    for pattern, parts in ((DAY_FIRST, (2, 1, 3)), (MONTH_FIRST, (1, 2, 3))):
        match = pattern.match(text)
        if match:
            month, day, year = (match[index] for index in parts)
            try:
                return datetime.date(int(year), MONTHS[month.lower()], int(day)).isoformat(), None
            except (KeyError, ValueError):
                return None, None
    match = MONTH_ONLY.match(text)
    if match and match[1].lower() in MONTHS:
        return None, f"{match[2]}-{MONTHS[match[1].lower()]:02d}"
    match = QUARTER.match(text)
    if match:
        return None, f"T{match[1]} {match[2]}"
    return None, text if re.fullmatch(r"\d{4}", text) else None


def parse_steam_upcoming(results_html):
    """Las filas de la búsqueda de Steam, sin bundles ni juegos sexuales, en su orden de popularidad."""
    rows = []
    for rank, block in enumerate(ROW.findall(results_html or "")):
        app = APP_ID.search(block)
        title = TITLE.search(block)
        released = RELEASED.search(block)
        if not (app and title and released):
            continue
        descriptors = DESCRIPTORS.search(block)
        if descriptors and ADULT_DESCRIPTORS & set(descriptors[1].split(",")):
            continue
        day, label = parse_release(released[1])
        capsule = CAPSULE.search(block)
        rows.append({"id": f"steam:{app[1]}", "name": html.unescape(title[1]).strip(), "appid": int(app[1]), "day": day, "label": label, "image": capsule[1] if capsule else None,
                     "url": f"{STEAM}/app/{app[1]}/", "platforms": ["PC"], "rank": rank, "notable": False, "source": "Steam"})
    return rows


def _wiki_plain(cell):
    cell = re.sub(r"<ref.*?(?:</ref>|/>)", "", cell, flags=re.S)
    cell = WIKI_LINK.sub(lambda match: match[2] or match[1], cell)
    cell = re.sub(r"\{\{[^{}]*\}\}", "", cell)
    return " ".join(cell.replace("''", "").split()).strip(" |")


def parse_wiki_releases(wikitext, year):
    """Filas de «List of video games released in AAAA». Solo con día exacto: lo demás no sirve para un calendario."""
    rows = []
    for block in (wikitext or "").split("\n|-"):
        cells = [line[1:].strip() for line in block.split("\n") if line.startswith("|") and not line.startswith("|}") and not line.startswith("|+")]
        if len(cells) < 4:
            continue
        date = WIKI_DATE.match(cells[0])
        if not date or date[1].lower() not in MONTHS:
            continue
        # La celda del título puede llevar atributos: «rowspan="2" | ''Juego''».
        title_cell = cells[1].rsplit(" | ", 1)[-1]
        name = _wiki_plain(title_cell)
        kind = _wiki_plain(cells[3]).lower()
        if not name or kind not in WIKI_KINDS:
            continue
        try:
            day = datetime.date(year, MONTHS[date[1].lower()], int(date[2])).isoformat()
        except ValueError:
            continue
        link = WIKI_LINK.search(title_cell)
        steam = STEAM_REF.search(block)
        platforms = [PLATFORMS[word.strip()] for word in _wiki_plain(cells[2]).split(",") if word.strip() in PLATFORMS]
        # Con artículo propio en Wikipedia es un juego conocido: es lo que separa a un GTA de cientos de títulos menores.
        rows.append({"id": f"wiki:{name.lower()}", "name": name, "appid": int(steam[1]) if steam else None, "day": day, "label": None, "image": None,
                     "url": f"{WIKI_PAGE}{link[1].strip().replace(' ', '_')}" if link else None, "platforms": platforms, "rank": None, "notable": bool(link), "source": "Wikipedia"})
    return rows


def parse_prices(data):
    prices = {}
    for app, entry in (data or {}).items():
        overview = (entry.get("data") or {}).get("price_overview") if isinstance(entry, dict) and entry.get("success") and isinstance(entry.get("data"), dict) else None
        prices[app] = None if not overview else {"final": overview.get("final"), "initial": overview.get("initial"), "percent": overview.get("discount_percent") or 0,
                                                 "currency": overview.get("currency")}
    return prices


def money(cents, currency):
    """Los céntimos de la tienda, como los lee Sebas: «S/ 103.60»."""
    symbol = {"PEN": "S/", "USD": "$"}.get(currency, currency or "")
    return f"{symbol} {cents / 100:.2f}".strip()


class GameStores:
    def __init__(self, country="pe", transport=None, wiki_contact=""):
        self.country = country
        self.wiki_contact = wiki_contact
        self.http = httpx.AsyncClient(timeout=TIMEOUT_S, transport=transport, headers={"User-Agent": USER_AGENT})
        self.limit = asyncio.Semaphore(MAX_PARALLEL)
        self.store_names = {}

    async def _get(self, url, params=None, headers=None):
        async with self.limit:
            try:
                response = await self.http.get(url, params=params, headers=headers)
                response.raise_for_status()
                return response.json()
            except (httpx.HTTPError, ValueError) as exc:
                raise FeedError(f"{url.split('/')[2]}: {exc.__class__.__name__}") from exc

    # Calendario

    async def steam_upcoming(self, kind, count=50):
        """No es una API documentada, pero es lo que usa la propia tienda. «popularcomingsoon» da lo inminente; «popularwishlist», lo grande y lejano."""
        data = await self._get(f"{STEAM}/search/results/", {"filter": kind, "category1": 998, "cc": self.country, "l": "english", "count": count, "start": 0, "infinite": 1, "ndl": 1})
        if not isinstance(data, dict) or "results_html" not in data:
            raise FeedError("Steam: respuesta sin resultados")
        return parse_steam_upcoming(data["results_html"])

    async def wiki_releases(self, year):
        """Añade lo que no sale en Steam, como GTA VI. Wikipedia exige un contacto real en el User-Agent: sin él, no se consulta."""
        if not self.wiki_contact:
            return []
        data = await self._get(WIKI_API, {"action": "parse", "page": f"List_of_video_games_released_in_{year}", "prop": "wikitext", "format": "json", "formatversion": 2},
                               {"User-Agent": f"{USER_AGENT} ({self.wiki_contact})"})
        try:
            return parse_wiki_releases(data["parse"]["wikitext"], year)
        except (KeyError, TypeError) as exc:
            raise FeedError("Wikipedia: sin esa página") from exc

    # Tienda de Steam

    async def prices(self, app_ids):
        """Precio en la moneda del país de Sebas. Solo con este filtro la tienda acepta varios juegos a la vez."""
        ids = sorted({str(app_id) for app_id in app_ids})
        found = {}
        for start in range(0, len(ids), PRICE_CHUNK):
            chunk = ids[start:start + PRICE_CHUNK]
            found.update(parse_prices(await self._get(f"{STEAM}/api/appdetails", {"appids": ",".join(chunk), "cc": self.country, "filters": "price_overview"})))
        return found

    async def featured(self):
        """Las ofertas que destaca la tienda: es lo que se muestra si ninguno de los tuyos está rebajado."""
        data = await self._get(f"{STEAM}/api/featuredcategories", {"cc": self.country, "l": "english"})
        rows = []
        for item in ((data or {}).get("specials") or {}).get("items") or []:
            if item.get("id") and item.get("discounted") and item.get("final_price") is not None:
                rows.append({"appid": item["id"], "name": item.get("name") or "?", "image": item.get("small_capsule_image") or item.get("header_image"),
                             "price": {"final": item["final_price"], "initial": item.get("original_price"), "percent": item.get("discount_percent") or 0, "currency": item.get("currency")}})
        return rows

    async def search(self, term):
        data = await self._get(f"{STEAM}/api/storesearch/", {"term": term, "cc": self.country, "l": "english"})
        rows = []
        for item in (data or {}).get("items") or []:
            if item.get("type") == "app" and item.get("id"):
                price = item.get("price") or {}
                initial, final = price.get("initial"), price.get("final")
                rows.append({"appid": int(item["id"]), "name": item.get("name") or "?", "image": item.get("tiny_image"),
                             "price": {"final": final, "initial": initial, "percent": round((initial - final) * 100 / initial) if initial else 0, "currency": price.get("currency")} if final is not None else None})
        return rows

    async def release(self, app_id):
        """Si aún no sale y cuándo. Una consulta por juego: solo se usa al seguir uno."""
        data = await self._get(f"{STEAM}/api/appdetails", {"appids": str(app_id), "filters": "release_date", "l": "english"})
        try:
            info = data[str(app_id)]["data"]["release_date"]
        except (KeyError, TypeError) as exc:
            raise FeedError("Steam: sin fecha") from exc
        day, label = parse_release(info.get("date"))
        return {"coming": bool(info.get("coming_soon")), "day": day, "label": label}

    # CheapShark

    async def _store_name(self, store_id):
        if not self.store_names:
            rows = await self._get(f"{CHEAPSHARK}/stores")
            self.store_names = {row.get("storeID"): row.get("storeName") for row in rows if isinstance(row, dict)}
        return self.store_names.get(store_id) or "otra tienda"

    async def best_price(self, app_id):
        """Otras tiendas y mínimo histórico, en dólares. None si CheapShark no conoce el juego."""
        matches = await self._get(f"{CHEAPSHARK}/games", {"steamAppID": str(app_id)})
        if not matches:
            return None
        data = await self._get(f"{CHEAPSHARK}/games", {"id": matches[0]["gameID"]})
        try:
            deals = sorted(data["deals"], key=lambda deal: float(deal["price"]))
            lowest = float(data["cheapestPriceEver"]["price"])
            best = deals[0]
            price = float(best["price"])
            return {"store": await self._store_name(best["storeID"]), "price": price, "retail": float(best["retailPrice"]), "lowest": lowest, "atLowest": price <= lowest,
                    "url": f"https://www.cheapshark.com/redirect?dealID={best['dealID']}"}
        except (KeyError, IndexError, TypeError, ValueError):
            return None

    async def close(self):
        await self.http.aclose()
