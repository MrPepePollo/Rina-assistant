"""Cliente del API Server de Pear Desktop 3.12.0. Solo habla con 127.0.0.1 y solo con estas rutas."""
import asyncio
import json
import os
from pathlib import Path

import httpx

BASE_URL = "http://127.0.0.1:26538"
CLIENT_ID = "rina"
TIMEOUT_S = 5
# Pear muestra un diálogo y espera a que Sebas responda.
AUTH_TIMEOUT_S = 120
# Filtro de YouTube Music para buscar solo canciones.
SONGS_FILTER = "EgWKAQIIAWoKEAkQBRAKEAMQBA%3D%3D"
PEAR_CONFIG = Path.home() / ".config" / "YouTube Music" / "config.json"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
QUEUE_TRIES = 15
QUEUE_WAIT_S = 0.2


class PearUnavailable(Exception):
    """Pear está cerrado o sin su API Server."""


class PearDenied(Exception):
    """Sebas no autorizó a Rina en el diálogo de Pear."""


def exposed_to_network(config_path=PEAR_CONFIG):
    """Solo lee el ajuste: Pear escucha en 0.0.0.0 por defecto y Rina debe avisarlo, no cambiarlo."""
    try:
        api = json.loads(Path(config_path).read_text(encoding="utf-8")).get("plugins", {}).get("api-server")
    except (OSError, json.JSONDecodeError, AttributeError):
        return False
    return bool(api and api.get("enabled") and api.get("hostname", "0.0.0.0") not in LOCAL_HOSTS)


def _text(node):
    return "".join(run.get("text", "") for run in (node or {}).get("runs", []))


def _renderers(node):
    """Recorre el JSON crudo de YouTube Music, cuya forma cambia a menudo, en busca de las filas de resultados."""
    if isinstance(node, dict):
        if "musicResponsiveListItemRenderer" in node:
            yield node["musicResponsiveListItemRenderer"]
        for value in node.values():
            yield from _renderers(value)
    elif isinstance(node, list):
        for value in node:
            yield from _renderers(value)


def _video_id(item):
    video = (item.get("playlistItemData") or {}).get("videoId")
    if video:
        return video
    for value in _find_key(item, "watchEndpoint"):
        if isinstance(value, dict) and value.get("videoId"):
            return value["videoId"]
    return None


def _find_key(node, key):
    if isinstance(node, dict):
        for name, value in node.items():
            if name == key:
                yield value
            else:
                yield from _find_key(value, key)
    elif isinstance(node, list):
        for value in node:
            yield from _find_key(value, key)


def parse_search(raw):
    """Devuelve [{videoId, title, artist}] en el orden de YouTube Music."""
    results = []
    for item in _renderers(raw):
        video = _video_id(item)
        columns = item.get("flexColumns") or []
        if not video or not columns:
            continue
        cells = [_text((column.get("musicResponsiveListItemFlexColumnRenderer") or {}).get("text")) for column in columns]
        artist = cells[1].split(" • ")[0] if len(cells) > 1 else ""
        if cells[0]:
            results.append({"videoId": video, "title": cells[0], "artist": artist})
    return results


def queue_items(raw):
    """Devuelve [(videoId, seleccionado)]. Cada fila puede traer una variante de vídeo y otra de audio: vale la principal."""
    items = []
    for entry in (raw or {}).get("items") or []:
        video = next(_find_key(entry, "playlistPanelVideoRenderer"), None)
        if isinstance(video, dict) and video.get("videoId"):
            items.append((video["videoId"], bool(video.get("selected"))))
    return items


def queue_songs(raw):
    """La cola con títulos, en el orden en que Pear numera sus posiciones."""
    songs = []
    for entry in (raw or {}).get("items") or []:
        video = next(_find_key(entry, "playlistPanelVideoRenderer"), None)
        if isinstance(video, dict) and video.get("videoId"):
            songs.append({"videoId": video["videoId"], "selected": bool(video.get("selected")), "title": _text(video.get("title")), "artist": _text(video.get("shortBylineText"))})
    return songs


def queued_next(raw, video_id):
    """Si la canción ya quedó justo después de la actual. Sin selección basta con que esté en la cola."""
    items = queue_items(raw)
    current = next((index for index, item in enumerate(items) if item[1]), None)
    if current is None:
        return any(item[0] == video_id for item in items)
    return current + 1 < len(items) and items[current + 1][0] == video_id


class PearClient:
    def __init__(self, token_path, transport=None, base_url=BASE_URL, queue_tries=QUEUE_TRIES, queue_wait_s=QUEUE_WAIT_S):
        self.token_path = Path(token_path)
        self.queue_tries, self.queue_wait_s = queue_tries, queue_wait_s
        self.http = httpx.AsyncClient(base_url=base_url, timeout=TIMEOUT_S, transport=transport, trust_env=False)
        self._token = None

    @property
    def token(self):
        if self._token is None:
            try:
                self._token = self.token_path.read_text(encoding="ascii").strip() or None
            except OSError:
                pass
        return self._token

    def _save_token(self, token):
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(self.token_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="ascii") as file:
            file.write(token)
        self._token = token

    async def authorize(self):
        try:
            response = await self.http.post(f"/auth/{CLIENT_ID}", timeout=AUTH_TIMEOUT_S)
        except httpx.HTTPError as exc:
            raise PearUnavailable from exc
        if response.status_code == 403:
            raise PearDenied
        if response.status_code != 200:
            raise PearUnavailable
        self._save_token(response.json()["accessToken"])

    async def _call(self, method, path, body=None, may_authorize=True):
        if self.token is None:
            if not may_authorize:
                raise PearUnavailable
            await self.authorize()
        for attempt in (1, 2):
            try:
                response = await self.http.request(method, path, json=body, headers={"Authorization": f"Bearer {self.token}"})
            except httpx.HTTPError as exc:
                raise PearUnavailable from exc
            if response.status_code != 401 or attempt == 2 or not may_authorize:
                break
            await self.authorize()  # Pear cambió su secreto: hay que volver a autorizar.
        if response.status_code >= 400:
            raise PearUnavailable
        return response.json() if response.content else None

    async def song(self, may_authorize=True):
        """La vigilancia en segundo plano nunca abre el diálogo de autorización por su cuenta."""
        return await self._call("GET", "/api/v1/song", may_authorize=may_authorize)

    async def search(self, query):
        raw = await self._call("POST", "/api/v1/search", {"query": query, "params": SONGS_FILTER})
        return parse_search(raw or {})

    async def enqueue(self, video_id, next_up=False):
        position = "INSERT_AFTER_CURRENT_VIDEO" if next_up else "INSERT_AT_END"
        await self._call("POST", "/api/v1/queue", {"videoId": video_id, "insertPosition": position})

    async def play_now(self, video_id):
        """Devuelve True si la canción quedó sonando. Pear inserta en la cola sin esperar: saltar antes pondría otra canción."""
        await self.enqueue(video_id, next_up=True)
        for _ in range(self.queue_tries):
            if queued_next(await self._call("GET", "/api/v1/queue"), video_id):
                break
            await asyncio.sleep(self.queue_wait_s)
        else:
            return False
        await self.next()
        return await self._started(video_id)

    async def _started(self, video_id):
        """Espera a que suene esa canción y le quita la pausa, si la tenía."""
        for _ in range(self.queue_tries):
            song = await self._call("GET", "/api/v1/song")
            if song and song.get("videoId") == video_id:
                if song.get("isPaused"):
                    await self.play()
                return True
            await asyncio.sleep(self.queue_wait_s)
        return False

    async def queue(self):
        return queue_songs(await self._call("GET", "/api/v1/queue"))

    async def move(self, index, to_index):
        await self._call("PATCH", f"/api/v1/queue/{index}", {"toIndex": to_index})

    async def jump(self, index, video_id):
        """Salta a una posición de la cola sin alterarla. Ojo: PATCH /queue/{índice} no es esto, sino mover una canción."""
        await self._call("PATCH", "/api/v1/queue", {"index": index})
        return await self._started(video_id)

    async def remove_from_queue(self, indexes):
        """Quita posiciones de la cola, de atrás hacia adelante para no mover las pendientes. Devuelve si Pear lo aplicó."""
        before = await self.queue()
        gone = {before[index]["videoId"] for index in indexes}
        for index in sorted(indexes, reverse=True):
            await self._call("DELETE", f"/api/v1/queue/{index}")
        for _ in range(self.queue_tries):  # Pear lo aplica un momento después de responder.
            if len(await self.queue()) <= len(before) - len(indexes) and not gone & {song["videoId"] for song in await self.queue()}:
                return True
            await asyncio.sleep(self.queue_wait_s)
        return False

    async def back(self):
        """Vuelve a la canción anterior. Por posición, porque así queda dicho a cuál se fue. Devuelve esa canción, o None si no se sabe."""
        songs = await self.queue()
        current = next((index for index, song in enumerate(songs) if song["selected"]), 0)
        if current > 0 and await self.jump(current - 1, songs[current - 1]["videoId"]):
            return songs[current - 1]
        await self.previous()
        return None

    async def pause(self):
        await self._call("POST", "/api/v1/pause")

    async def play(self):
        await self._call("POST", "/api/v1/play")

    async def next(self):
        await self._call("POST", "/api/v1/next")

    async def previous(self):
        await self._call("POST", "/api/v1/previous")

    async def set_volume(self, value):
        await self._call("POST", "/api/v1/volume", {"volume": value})

    async def toggle(self):
        await self._call("POST", "/api/v1/toggle-play")

    async def seek(self, seconds):
        await self._call("POST", "/api/v1/seek-to", {"seconds": seconds})

    async def next_title(self):
        data = await self._call("GET", "/api/v1/queue/next")
        return (data or {}).get("title")

    async def toggle_mute(self):
        await self._call("POST", "/api/v1/toggle-mute")

    async def close(self):
        await self.http.aclose()
