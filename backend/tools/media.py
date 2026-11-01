"""Imágenes para el tablero: logos, portadas y arte de juegos. El backend las descarga para que la página pueda convertirlas a puntos.

La página solo pide identificadores ya registrados: nadie puede usar este puerto para descargar una dirección cualquiera.
"""
import hashlib
import ipaddress
import json
import re
import socket
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

TRUSTED_SUFFIXES = (".espncdn.com", ".googleusercontent.com", ".ggpht.com", ".ytimg.com", ".steamstatic.com", ".anilist.co")
ALLOWED_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}
MAX_BYTES = 3 * 1024 * 1024
TIMEOUT_S = 8
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140 Safari/537.36"
MAX_PAGE_BYTES = 512 * 1024
MAX_REDIRECTS = 3
PAGE_PREFIX = "page:"
STEAM_PREFIX = "steam:"
FILE_PREFIX = "file:"
# Los juegos recientes ya no tienen portada en la dirección clásica: la tienda dice cuál es.
STEAM_DETAILS = "https://store.steampowered.com/api/appdetails?filters=basic&appids="
SOCIAL_IMAGE = re.compile(r"""<meta\b[^>]*(?:property|name)=["'](?:og:image|twitter:image)["'][^>]*>""", re.I)
CONTENT = re.compile(r"""content=["']([^"']+)["']""", re.I)
ESPN_LOGO = re.compile(r"^https://a\.espncdn\.com(/i/(?:team|league)logos/.+\.png)$")
LOGO_SIZE = 96


class MediaError(Exception):
    """La imagen no existe, no está permitida o no se pudo descargar."""


def small_logo(url):
    """Un logo de ESPN pesa mucho a 500 px; para convertirlo a puntos basta uno pequeño."""
    match = ESPN_LOGO.match(url or "")
    return f"https://a.espncdn.com/combiner/i?img={match[1]}&w={LOGO_SIZE}&h={LOGO_SIZE}" if match else url


def _is_trusted(host):
    return any(host == suffix[1:] or host.endswith(suffix) for suffix in TRUSTED_SUFFIXES)


def is_public_host(host):
    """Las imágenes de noticias vienen de la web: no deben poder apuntar a la red local."""
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        return False
    return bool(addresses) and all(ipaddress.ip_address(item[4][0]).is_global for item in addresses)


class MediaStore:
    def __init__(self, folder, transport=None, public_check=is_public_host):
        self.folder = Path(folder)
        self.urls = {}
        self.public_check = public_check
        # Algunos sitios rechazan el identificador por defecto de httpx aunque la página sea pública.
        self.http = httpx.AsyncClient(timeout=TIMEOUT_S, transport=transport, follow_redirects=False,
                                      headers={"User-Agent": USER_AGENT, "Accept": "text/html,image/*;q=0.9,*/*;q=0.5"})

    def register(self, url):
        """Devuelve la ruta local de una imagen https, o None si la dirección no sirve."""
        if not isinstance(url, str) or not url.startswith("https://") or len(url) > 2000:
            return None
        media_id = hashlib.sha256(url.encode()).hexdigest()[:24]
        self.urls[media_id] = url
        return f"/media/{media_id}"

    def register_page(self, url):
        """Para noticias y lanzamientos: la imagen de portada que la propia página declara, buscada solo si se llega a mostrar."""
        if not isinstance(url, str) or not url.startswith("https://") or len(url) > 2000:
            return None
        media_id = hashlib.sha256(f"{PAGE_PREFIX}{url}".encode()).hexdigest()[:24]
        self.urls[media_id] = f"{PAGE_PREFIX}{url}"
        return f"/media/{media_id}"

    def register_steam(self, app_id):
        """Portada de un juego de Steam, buscada solo si se llega a mostrar. Solo viaja el número del juego."""
        if not str(app_id).isdigit():
            return None
        media_id = hashlib.sha256(f"{STEAM_PREFIX}{app_id}".encode()).hexdigest()[:24]
        self.urls[media_id] = f"{STEAM_PREFIX}{app_id}"
        return f"/media/{media_id}"

    def register_file(self, path):
        """Imagen PNG local que el backend eligió, como un logo del juego instalado. Se lee sin copiarla."""
        if path is None or path.suffix.lower() != ".png":
            return None
        media_id = hashlib.sha256(f"{FILE_PREFIX}{path}".encode()).hexdigest()[:24]
        self.urls[media_id] = f"{FILE_PREFIX}{path}"
        return f"/media/{media_id}"

    def _cached(self, media_id):
        for media_type, extension in ALLOWED_TYPES.items():
            path = self.folder / f"{media_id}.{extension}"
            if path.exists():
                return path.read_bytes(), media_type
        return None

    async def _download(self, url, limit):
        """Descarga con límite de tamaño. Cada redirección se valida como una dirección nueva."""
        for _ in range(MAX_REDIRECTS + 1):
            host = urlsplit(url).hostname or ""
            if not url.startswith("https://") or (not _is_trusted(host) and not self.public_check(host)):
                raise MediaError("Host no permitido")
            try:
                async with self.http.stream("GET", url) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        url = urljoin(url, response.headers.get("location", ""))
                        continue
                    if response.status_code != 200:
                        raise MediaError(f"Estado {response.status_code}")
                    media_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
                    data = b""
                    async for chunk in response.aiter_bytes():
                        data += chunk
                        if len(data) > limit:
                            if limit == MAX_PAGE_BYTES:  # La etiqueta está al principio: basta con esta parte de la página.
                                return data, media_type
                            raise MediaError("Imagen demasiado grande")
                    return data, media_type
            except httpx.HTTPError as exc:
                raise MediaError(str(exc)) from exc
        raise MediaError("Demasiadas redirecciones")

    async def _page_image(self, page_url):
        html, media_type = await self._download(page_url, MAX_PAGE_BYTES)
        if media_type not in ("text/html", "application/xhtml+xml"):
            raise MediaError("La página no es HTML")
        tag = SOCIAL_IMAGE.search(html.decode("utf-8", "replace"))
        content = CONTENT.search(tag[0]) if tag else None
        if not content:
            raise MediaError("La página no declara imagen")
        return urljoin(page_url, content[1].replace("&amp;", "&"))

    async def _steam_image(self, app_id):
        data, _ = await self._download(f"{STEAM_DETAILS}{app_id}", MAX_PAGE_BYTES)
        try:
            image = json.loads(data)[app_id]["data"]["header_image"]
        except (ValueError, KeyError, TypeError) as exc:
            raise MediaError("Steam no da portada") from exc
        return image

    async def get(self, media_id):
        cached = self._cached(media_id)
        if cached:
            return cached
        url = self.urls.get(media_id)
        if url is None:
            raise MediaError("Identificador desconocido")
        if url.startswith(FILE_PREFIX):
            try:
                return Path(url[len(FILE_PREFIX):]).read_bytes(), "image/png"
            except OSError as exc:
                raise MediaError("Imagen local no disponible") from exc
        if url.startswith(PAGE_PREFIX):
            url = await self._page_image(url[len(PAGE_PREFIX):])
        elif url.startswith(STEAM_PREFIX):
            url = await self._steam_image(url[len(STEAM_PREFIX):])
        data, media_type = await self._download(url, MAX_BYTES)
        if media_type not in ALLOWED_TYPES:  # Sin SVG: puede contener código.
            raise MediaError(f"Tipo no permitido: {media_type}")
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / f"{media_id}.{ALLOWED_TYPES[media_type]}").write_bytes(data)
        return data, media_type

    async def close(self):
        await self.http.aclose()
