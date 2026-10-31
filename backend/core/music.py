"""Música: órdenes por código, sin LLM, y registro local de lo que suena en Pear."""
import datetime
import json
import re
from pathlib import Path

from core.commands import duration_es, duration_ja
from core.game_comments import LineBank
from core.games import PERIODS, _period_of, period_range
from core.widgets import song_state, song_widget
from tools.games import normalize
from tools.music import PearDenied, PearUnavailable, exposed_to_network

ROOT = Path(__file__).resolve().parents[2]
LEAD = r"^\s*¿?\s*(?:rina[,:]?\s*)?(?:por favor[,\s]+)?"
END = r"\s*(?:,?\s*por favor)?\s*[?.!]*\s*$"


def _order(body):
    return re.compile(LEAD + body + END, re.I)


PAUSE = _order(r"(?:pausa|pausar|pon pausa)(?:\s+(?:la|esta|esa)?\s*(?:m[uú]sica|canci[oó]n))?|(?:para|det[eé]n|quita)\s+(?:la|esta|esa)\s+(?:m[uú]sica|canci[oó]n)")
RESUME = _order(r"(?:reanuda|contin[uú]a|quita la pausa|dale play|play|pon m[uú]sica|sigue con la m[uú]sica)(?:\s+(?:la|esta)?\s*(?:m[uú]sica|canci[oó]n))?")
NEXT = _order(r"(?:siguiente(?:\s+canci[oó]n)?|salta(?:\s+(?:esta|esa|la))?(?:\s+canci[oó]n)?|cambia(?:\s+de|\s+la)?\s+canci[oó]n|otra\s+canci[oó]n|p[aá]sala)")
PREVIOUS = _order(r"(?:anterior|canci[oó]n anterior|vuelve a la anterior|la anterior)")
VOLUME_SET = _order(r"(?:pon\s+)?(?:el\s+)?volumen(?:\s+(?:a|al|en))?\s+(?P<v>\d{1,3})\s*%?")
VOLUME_UP = _order(r"(?:sube(?:\s+el)?\s+(?:volumen|sonido|m[uú]sica)(?:\s+un poco)?|m[aá]s volumen)")
VOLUME_DOWN = _order(r"(?:baja(?:\s+el)?\s+(?:volumen|sonido|m[uú]sica)(?:\s+un poco)?|menos volumen)")
MUTE = _order(r"(?:silencia(?:\s+la\s+m[uú]sica)?|mute|quita el sonido|activa el sonido)")
PLAYER = _order(r"(?:abre|muestra|ens[eé][nñ]a)(?:me)?\s+(?:el\s+)?(?:reproductor|pear)")
NOW = _order(r"(?:qu[eé]\s+(?:canci[oó]n\s+)?(?:es\s+esta|es\s+esa|suena|est[aá]\s+sonando|estoy\s+escuchando)|c[oó]mo\s+se\s+llama\s+esta\s+canci[oó]n)")
PLAY = _order(r"(?:pon(?:me)?|reproduce|quiero\s+escuchar|escuchemos|toca)\s+(?P<q>.+?)")
QUEUE = _order(r"(?:a[nñ]ade|agrega|mete|pon)\s+(?P<q>.+?)\s+(?:a|en)\s+la\s+cola")
HISTORY = re.compile(r"\bqu[eé]\b.*\b(?:escuch[eé]|escuchado|escuchamos|o[ií]do|o[ií])\b|\bcu[aá]nt[oa]\b.*\b(?:m[uú]sica|escuch[eé]|escuchado)\b|\bartista\b.*\bm[aá]s\b", re.I)
LOG_OFF = _order(r"(?:pausa|det[eé]n|desactiva|para)\s+el\s+registro(?:\s+de\s+(?:m[uú]sica|lo que escucho))?|no\s+registres\s+(?:la\s+m[uú]sica|lo que escucho)")
LOG_ON = _order(r"(?:reanuda|activa|retoma)\s+el\s+registro(?:\s+de\s+(?:m[uú]sica|lo que escucho))?")
FILLER = re.compile(r"^(?:(?:la\s+canci[oó]n(?:\s+de)?|algo\s+de|un\s+poco\s+de|m[uú]sica\s+de|una\s+de|canciones\s+de)\s+)+", re.I)
NOT_MUSIC = re.compile(r"\b(?:cola|volumen|pausa|atenci[oó]n|cuidado)\b", re.I)
QUERY_STOPWORDS = {"del", "las", "los", "una", "para", "con", "algo", "musica", "cancion", "canciones"}
VOLUME_STEP = 10
MIN_LISTENED_S = 30
SAVE_EVERY_S = 60


def load_lines():
    return json.loads((ROOT / "persona" / "avisos_musica.json").read_text(encoding="utf-8"))


def _utcnow():
    return datetime.datetime.now(datetime.UTC)


class MusicDirector:
    def __init__(self, memory, client=None, seed=None, exposed=exposed_to_network, media=None):
        self.memory, self.client, self.media = memory, client, media
        self.lines = LineBank(load_lines(), seed)
        self.exposed = exposed
        self.warned = False
        self.track = None
        self.last_volume = None

    def _line(self, group, **values):
        line = self.lines.pick(group)
        for key, value in values.items():
            line["ja"] = line["ja"].replace(f"{{{key}}}", str(value))
            line["es"] = line["es"].replace(f"{{{key}}}", str(value))
        return line

    def _song_line(self, group, song):
        return self._line(group, t=song.get("title") or "?", a=song.get("artist") or "?")

    async def respond(self, text):
        """Devuelve la respuesta si el mensaje es una orden de música, o None para que siga el modelo."""
        if LOG_OFF.match(text):
            self.memory.set_setting("music_log", "off")
            return self._line("log_off")
        if LOG_ON.match(text):
            self.memory.set_setting("music_log", "on")
            return self._line("log_on")
        if HISTORY.search(text):
            return self._history(text)
        if self.client is None:
            return None
        action = self._parse(text)
        if action is None:
            return None
        if not self.warned and self.exposed():
            self.warned = True
            return self._line("exposed")
        try:
            return await action()
        except PearDenied:
            return self._line("denied")
        except PearUnavailable:
            return self._line("unavailable")

    def _parse(self, text):
        for pattern, handler in ((PAUSE, self._pause), (NEXT, self._next), (PREVIOUS, self._previous), (MUTE, self._mute),
                                 (VOLUME_UP, lambda: self._step(VOLUME_STEP)), (VOLUME_DOWN, lambda: self._step(-VOLUME_STEP)),
                                 (RESUME, self._resume), (NOW, self._now), (PLAYER, self._now)):
            if pattern.match(text):
                return handler
        match = VOLUME_SET.match(text)
        if match:
            return lambda: self._volume(int(match["v"]))
        match = QUEUE.match(text)
        if match:
            return lambda: self._find_and(match["q"], queue=True)
        match = PLAY.match(text)
        if match and not NOT_MUSIC.search(match["q"]):
            return lambda: self._find_and(match["q"], queue=False)
        return None

    async def _pause(self):
        await self.client.pause()
        return self._line("paused")

    async def _resume(self):
        await self.client.play()
        return self._line("resumed")

    async def _next(self):
        await self.client.next()
        return self._line("next")

    async def _previous(self):
        await self.client.previous()
        return self._line("previous")

    async def _mute(self):
        await self.client.toggle_mute()
        return self._line("muted")

    async def _volume(self, value):
        value = max(0, min(100, value))
        await self.client.set_volume(value)
        self.last_volume = value
        return self._line("volume", v=value)

    async def _step(self, change):
        # Pear no informa el volumen real hasta que cambia, y a veces ni entonces: leerlo daría 0 y dejaría la música muda.
        if self.last_volume is None:
            return self._line("volume_unknown")
        return await self._volume(self.last_volume + change)

    async def _now(self):
        song = await self.client.song()
        if not (song and song.get("title")):
            return self._line("nothing_playing")
        return {**self._song_line("now", song), "widget": song_widget(song, media=self.media, next_title=await self._next_title())}

    async def _next_title(self):
        try:
            return await self.client.next_title()
        except PearUnavailable:
            return None

    async def player(self, action=None, seconds=None):
        """Controles del reproductor del tablero. Devuelve el estado o None si Pear no está. Sin voz: ya lo ves."""
        if self.client is None:
            return None
        try:
            if action == "toggle":
                await self.client.toggle()
            elif action == "next":
                await self.client.next()
            elif action == "previous":
                await self.client.previous()
            elif action == "seek" and isinstance(seconds, (int, float)):
                await self.client.seek(max(0, seconds))
            song = await self.client.song(may_authorize=False)
            return song_state(song, self.media, await self._next_title()) if song else None
        except (PearUnavailable, PearDenied):
            return None

    async def _find_and(self, query, queue):
        query = FILLER.sub("", query).strip()
        results = await self.client.search(query)
        if not results:
            return self._line("not_found", t=query)
        song = results[0]
        if queue:
            await self.client.enqueue(song["videoId"])
            return self._song_line("queued", song)
        if not await self.client.play_now(song["videoId"]):
            return self._song_line("queued", song)  # Quedó en la cola, pero no se pudo confirmar que suene.
        line = self._song_line("play" if self._relevant(query, song) else "best_guess", song)
        # Cambiar de canción no abre el tablero, pero queda el reproductor en la lista.
        playing = await self.client.song()
        return {**line, "widget": song_widget(playing, opens=False, media=self.media, next_title=await self._next_title())} if playing else line

    @staticmethod
    def _relevant(query, song):
        """YouTube Music siempre devuelve algo: si no coincide ninguna palabra, Rina no lo presenta como lo pedido."""
        found = normalize(f"{song['title']} {song['artist']}")
        words = [word for word in normalize(query).split() if len(word) >= 3 and word not in QUERY_STOPWORDS]
        return not words or any(word in found for word in words)

    def _history(self, text):
        period = _period_of(text)
        since, until = period_range(period, datetime.datetime.now().date())
        totals = self.memory.listening_totals(since, until)
        _, label, phrase = PERIODS[period]
        ja_label = PERIODS[period][0].removesuffix("は").removesuffix("で")
        seconds = sum(row["seconds"] for row in totals)
        if not seconds:
            return self._line("no_history", p=phrase)
        detail = ", ".join(f"{row['artist']} {duration_es(row['seconds'])}" for row in totals[:3])
        return self._line("history", p=ja_label, d=duration_ja(seconds), P=label, D=duration_es(seconds), x=detail)

    # Registro

    def logging_enabled(self):
        return self.memory.get_setting("music_log") != "off" and not self.memory.private

    def tick(self, song, now=None):
        """Suma el tiempo realmente escuchado. Las pausas no cuentan y lo que se salta enseguida no se guarda."""
        now = now or _utcnow()
        if not self.logging_enabled() or not song or not song.get("videoId"):
            self._flush(now)
            self.track = None
            return
        if self.track and self.track["videoId"] != song["videoId"]:
            self._flush(now)
            self.track = None
        if self.track is None:
            self.track = {"videoId": song["videoId"], "song": song, "started": now, "last": now, "listened": 0, "event": None, "saved": 0, "paused": bool(song.get("isPaused"))}
            return
        # Si estaba en pausa en la lectura anterior o lo está ahora, ese intervalo no se cuenta.
        if not self.track["paused"] and not song.get("isPaused"):
            self.track["listened"] += (now - self.track["last"]).total_seconds()
        self.track["last"], self.track["paused"] = now, bool(song.get("isPaused"))
        if self.track["listened"] - self.track["saved"] >= SAVE_EVERY_S:
            self._save()

    def _save(self):
        track = self.track
        if track["listened"] < MIN_LISTENED_S:
            return
        ended = track["started"] + datetime.timedelta(seconds=round(track["listened"]))
        if track["event"] is None:
            song = track["song"]
            track["event"] = self.memory.add_listen(song.get("artist") or "?", song.get("title") or "?", song.get("album"), song["videoId"], track["started"], ended)
        else:
            self.memory.touch_game_session(track["event"], ended)
        track["saved"] = track["listened"]

    def _flush(self, now):
        if self.track:
            self._save()
