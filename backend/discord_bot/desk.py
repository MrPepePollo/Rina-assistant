"""Lo que tus amigos pueden pedir por el chat del servidor. Solo toca Pear, y siempre responde con lo que de verdad pasó."""
import asyncio
import re
from urllib.parse import parse_qs, urlparse

from discord.utils import escape_markdown, escape_mentions

from core.music import MusicDirector

YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be", "www.youtu.be"}
VIDEO_ID = re.compile(r"^[\w-]{11}$")
QUEUE_SHOWN = 5
CHECK_TRIES = 15
CHECK_WAIT_S = 0.2
MAX_QUERY_CHARS = 150


def parse_request(text):
    """Devuelve (tipo, valor): un vídeo, una búsqueda, una lista o un enlace de otro sitio."""
    text = text.strip()
    if not re.match(r"^(?:https?://|www\.|(?:music\.)?youtube\.com/|youtu\.be/)", text, re.I):
        return "search", text[:MAX_QUERY_CHARS]
    url = urlparse(text if "://" in text else f"https://{text}")
    if (url.hostname or "").lower() not in YOUTUBE_HOSTS:
        return "other", None
    query = parse_qs(url.query)
    video = url.path.strip("/") if (url.hostname or "").lower().endswith("youtu.be") else (query.get("v") or [""])[0]
    if VIDEO_ID.match(video):
        return "video", video
    return ("playlist" if query.get("list") else "other"), None


def _safe(text):
    return escape_mentions(escape_markdown(str(text or "?")))


def song_name(song):
    return f"**{_safe(song.get('title'))}** — {_safe(song.get('artist'))}"


def _clock(seconds):
    return f"{seconds // 60}:{seconds % 60:02d}"


class MusicDesk:
    def __init__(self, client, tries=CHECK_TRIES, wait=CHECK_WAIT_S):
        self.client = client
        self.tries, self.wait = tries, wait
        self.requested = set()

    async def play(self, text):
        kind, value = parse_request(text)
        if kind == "playlist":
            return "Por ahora no acepto listas: pásame una canción, por su nombre o con su enlace."
        if kind == "other":
            return "Solo acepto el nombre de una canción o un enlace de YouTube o YouTube Music."
        if not value:
            return "Dime qué canción quieres."
        song = None
        if kind == "search":
            results = await self.client.search(value)
            song = results[0] if results and MusicDirector._relevant(value, results[0]) else None
            if not song:
                return f"No encontré «{_safe(value)}»."
            value = song["videoId"]
        return await self._place(value, song)

    async def _place(self, video_id, song):
        """Las peticiones suenan por orden de llegada, antes que la radio automática de Pear."""
        queue = await self.client.queue()
        current = next((index for index, item in enumerate(queue) if item["selected"]), None)
        if current is None:
            if not await self.client.play_now(video_id):
                return "No pude ponerla. Revisa el enlace o inténtalo otra vez."
            playing = await self.client.song()
            return f"Ahora suena: {song_name(playing or song or {})}"
        after = {item["videoId"] for item in queue[current + 1:]}
        self.requested &= after  # Las que ya sonaron dejan de contar.
        ahead = sum(item["videoId"] in self.requested for item in queue[current + 1:])
        await self.client.enqueue(video_id, next_up=True)
        placed = await self._wait_next(current, video_id)
        if not placed:
            return "No pude añadirla a la cola. Revisa el enlace o inténtalo otra vez."
        if ahead:
            await self.client.move(current + 1, current + 1 + ahead)
        self.requested.add(video_id)
        current_song = await self.client.song()
        paused = " Pear está en pausa: usa `/sigue`." if current_song and current_song.get("isPaused") else ""
        where = "Suena después de esta" if not ahead else f"Puesto {ahead + 1} de las pedidas"
        return f"En la cola: {song_name(song or placed)}. {where}.{paused}"

    async def _wait_next(self, current, video_id):
        for _ in range(self.tries):
            queue = await self.client.queue()
            if current + 1 < len(queue) and queue[current + 1]["videoId"] == video_id:
                return queue[current + 1]
            await asyncio.sleep(self.wait)
        return None

    async def skip(self):
        before = await self.client.song()
        await self.client.next()
        for _ in range(self.tries):
            song = await self.client.song()
            if song and song.get("videoId") != (before or {}).get("videoId"):
                return f"Saltada. Ahora suena: {song_name(song)}"
            await asyncio.sleep(self.wait)
        return "No pude confirmar el salto: mira `/ahora`."

    async def previous(self):
        song = await self.client.back()
        return f"Vuelvo a: {song_name(song)}" if song else "Volví a la canción anterior."

    async def pause(self):
        await self.client.pause()
        return "En pausa."

    async def resume(self):
        await self.client.play()
        return "Sigue la música."

    async def now(self):
        song = await self.client.song()
        if not song or not song.get("videoId"):
            return "No suena nada."
        state = " (en pausa)" if song.get("isPaused") else ""
        elapsed, total = song.get("elapsedSeconds"), song.get("songDuration")
        # Pear a veces informa más tiempo transcurrido que la duración: entonces no se muestra.
        clock = f" `{_clock(elapsed)} / {_clock(total)}`" if isinstance(elapsed, int) and isinstance(total, int) and elapsed <= total else ""
        return f"Suena: {song_name(song)}{clock}{state}"

    async def queue(self):
        queue = await self.client.queue()
        current = next((index for index, item in enumerate(queue) if item["selected"]), -1)
        coming = queue[current + 1:]
        if not coming:
            return "No hay nada en la cola."
        rows = [f"{number}. {song_name(item)}{' · pedida' if item['videoId'] in self.requested else ''}" for number, item in enumerate(coming[:QUEUE_SHOWN], 1)]
        rest = len(coming) - QUEUE_SHOWN
        return "A continuación:\n" + "\n".join(rows) + (f"\n…y {rest} más." if rest > 0 else "")

    async def suggestions(self, text):
        """Para elegir la canción exacta mientras se escribe `/play`."""
        kind, value = parse_request(text)
        if kind != "search" or len(value) < 3:
            return []
        return await self.client.search(value)
