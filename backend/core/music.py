"""Música: órdenes por código, sin LLM, y registro local de lo que suena en Pear."""
import datetime
import json
import re
import time
from pathlib import Path

from core.commands import duration_es, duration_ja
from core.game_comments import LineBank
from core.games import PERIODS, _period_of, period_range
from core.widgets import song_state, song_widget
from tools.games import normalize
from tools.music import PearDenied, PearUnavailable, exposed_to_network

ROOT = Path(__file__).resolve().parents[2]
LEAD = r"^\s*¿?\s*(?:rina[,:]?\s*)?¿?\s*(?:por favor[,\s]+)?"
END = r"\s*(?:,?\s*por favor)?\s*[?.!]*\s*$"


def _order(body):
    return re.compile(LEAD + f"(?:{body})" + END, re.I)


# «La canción que estoy escuchando» no es algo que buscar: es lo que ya suena.
CURRENT_SONG = (r"(?:(?:(?:la|esta|esa)\s+)?(?:canci[oó]n|m[uú]sica|tema)(?:\s+(?:actual|que\s+(?:estoy|estaba|estamos|est[aá]bamos)\s+(?:escuchando|oyendo)|que\s+(?:suena|sonaba)))?"
                r"|la\s+que\s+(?:estoy|estaba)\s+(?:escuchando|oyendo)|la\s+que\s+(?:suena|sonaba))")
FROM_START = r"(?:desde\s+(?:el\s+|la\s+)?(?:inicio|principio|comienzo|cero)|al\s+inicio|de\s+nuevo|otra\s+vez)"
RESTART = _order(rf"(?:(?:reprod[uú]ce(?:la)?|p[oó]n(?:la|me)?|t[oó]ca(?:la)?|empi[eé]za(?:la)?|in[ií]cia(?:la)?|vuelve\s+a\s+(?:poner(?:la)?|reproducir(?:la)?|empezar(?:la)?))\s+)?(?:{CURRENT_SONG}\s+)?{FROM_START}(?:\s+{CURRENT_SONG})?"
                 rf"|rein[ií]cia(?:la)?(?:\s+{CURRENT_SONG})?|rep[ií]te(?:la|\s+{CURRENT_SONG})|vuelve\s+a\s+empezar(?:la)?(?:\s+{CURRENT_SONG})?|(?:regresa|vuelve)\s+al\s+(?:inicio|principio|comienzo)(?:\s+de\s+{CURRENT_SONG})?|otra\s+vez\s+{FROM_START}")
CONTINUE = _order(rf"(?:contin[uú]a(?:\s+con)?|sigue(?:\s+con)?|reanuda|retoma|reprod[uú]ce|p[oó]n(?:me)?|vuelve\s+a\s+(?:poner|reproducir)|(?:dale|ponle|pon)\s+(?:al\s+)?play(?:\s+a)?)\s+{CURRENT_SONG}")
ACCEPT_GUESS = _order(r"(?:s[ií]|s[ií],?\s*p[oó]nla|dale|claro|ok|okay|va|p[oó]nla|esa|esa\s+misma)")
GUESS_MINUTES = 2
ASK = r"(?:(?:puedes|podr[ií]as)\s+)?"
SONG_WORD = r"(?:la|esta|esa)\s+(?:m[uú]sica|canci[oó]n)"
PAUSE = _order(rf"{ASK}(?:pausa|pausar|p[aá]usala|pon(?:er|le)?\s+pausa|dale\s+pausa|pon(?:er)?\s+en\s+pausa)(?:\s+(?:a\s+)?(?:(?:la|esta|esa)\s+)?(?:m[uú]sica|canci[oó]n))?"
               rf"|{ASK}pon(?:er)?\s+{SONG_WORD}\s+en\s+pausa|{ASK}(?:para|parar|det[eé]n|detener|quita|quitar|apaga|apagar)\s+{SONG_WORD}")
RESUME = _order(rf"{ASK}(?:reanuda|reanudar|rean[uú]dala|contin[uú]a|continuar|qu[ií]ta(?:le)?\s+la\s+pausa|dale\s+(?:al\s+)?play|ponle\s+play|pon\s+play|play|pon\s+m[uú]sica|sigue\s+con\s+la\s+m[uú]sica|sigue\s+reproduciendo)(?:\s+(?:(?:la|esta)\s+)?(?:m[uú]sica|canci[oó]n))?")
NEXT = _order(r"(?:siguiente(?:\s+canci[oó]n)?|la\s+siguiente|la\s+que\s+sigue|salta(?:\s+(?:esta|esa|la))?(?:\s+canci[oó]n)?|cambia(?:\s+de|\s+la)?\s+canci[oó]n|c[aá]mbiala|otra\s+canci[oó]n|p[aá]sala)")
PREVIOUS = _order(r"(?:p[oó]n\s+)?(?:anterior|(?:la\s+)?canci[oó]n anterior|vuelve a la(?:\s+canci[oó]n)?\s+(?:anterior|de antes)|la anterior|la de antes)")
VOLUME_WORDS = {"diez": 10, "veinte": 20, "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90, "cien": 100, "máximo": 100, "maximo": 100, "mínimo": 10, "minimo": 10}
VOLUME_VERB = r"(?:(?:puedes|podr[ií]as)\s+)?(?:pon|poner|ponle|sube|subo|suba|subir|s[uú]bele|s[uú]bale|baja|bajo|bajar|b[aá]jale|ajusta|ajustar|deja|dejar|cambia|cambiar)"
VOLUME_TO = r"(?:a|al|en|hasta)"
# «Música» necesita «a»: «pon música 80» es una búsqueda. Y sin objeto solo valen subir y bajar: «ponlo a 80» podría ser otra cosa.
VOLUME_SET = _order(rf"(?:(?:{VOLUME_VERB}\s+)?(?:el\s+)?volumen(?:\s+{VOLUME_TO})?"
                    rf"|(?:{VOLUME_VERB}\s+)?(?:el\s+|la\s+)?(?:sonido|m[uú]sica)\s+{VOLUME_TO}"
                    rf"|(?:(?:puedes|podr[ií]as)\s+)?(?:s[uú]belo|s[uú]bele|s[uú]bela|sube|subirlo|b[aá]jalo|b[aá]jale|b[aá]jala|baja|bajarlo)\s+{VOLUME_TO})"
                    rf"\s+(?P<v>\d{{1,3}}|{'|'.join(VOLUME_WORDS)})\s*(?:%|por\s+ciento)?")
# Whisper también oye «subo», «suba» o «subir».
VOLUME_UP = _order(rf"(?:{ASK}(?:sube|subo|suba|subir|s[uú]bele|s[uú]bale)(?:\s+(?:el|la|al))?\s+(?:volumen|sonido|m[uú]sica)(?:\s+un poco)?|m[aá]s volumen|s[uú]bele|s[uú]belo|(?:un\s+poco\s+)?m[aá]s\s+alto)")
VOLUME_DOWN = _order(rf"(?:{ASK}(?:baja|bajo|bajar|b[aá]jale)(?:\s+(?:el|la|al))?\s+(?:volumen|sonido|m[uú]sica)(?:\s+un poco)?|menos volumen|b[aá]jale|b[aá]jalo|(?:un\s+poco\s+)?m[aá]s\s+bajo)")
MUTE = _order(r"(?:silencia(?:\s+la\s+m[uú]sica)?|mute|quita el sonido|activa el sonido|p[oó]nla\s+en\s+silencio|pon\s+la\s+m[uú]sica\s+en\s+silencio)")
# Una orden de música que nadie reconoció: Gemma no puede cumplirla y prometería algo que no pasa.
UNCLEAR = re.compile(LEAD + r"(?:(?:puedes|podr[ií]as)\s+)?(?:sube|subir|s[uú]bele|s[uú]belo|baja|bajar|b[aá]jale|b[aá]jalo|pon|ponle|poner|ajusta|cambia|deja|dale|pausa|pausar|para|parar|det[eé]n|quita|apaga|reproduce|salta|pasa|regresa|vuelve)\b.*\b(?:volumen|play|pausa|canci[oó]n|m[uú]sica)\b", re.I)
RECENT_ROWS = 8
ARTIST_ROWS = 6
ARTIST_DAYS = 30
IDLE_WIDGET = {"type": "song", "open": True, "title": "Música"}
PLAYER = _order(r"(?:abre|muestra|ens[eé][nñ]a)(?:me)?\s+(?:el\s+|la\s+)?(?:reproductor|pear|m[uú]sica)")
NOW = _order(r"(?:qu[eé]\s+(?:canci[oó]n\s+)?(?:es\s+esta|es\s+esa|suena|est[aá]\s+sonando|estoy\s+escuchando)|c[oó]mo\s+se\s+llama\s+esta\s+canci[oó]n|qu[eé]\s+canci[oó]n\s+es|cu[aá]l\s+es\s+(?:esta|esa)\s+canci[oó]n)")
PLAY = _order(r"(?:(?:puedes|podr[ií]as)\s+)?(?:me\s+)?(?:pon(?:me|es|er|erme)?|reproduc(?:e|eme|ir|irme)|quiero\s+(?:escuchar|o[ií]r)|escuchemos|toca(?:r|me)?|vuelve\s+a\s+(?:poner|reproducir)|volver\s+a\s+(?:poner|reproducir))\s+(?P<q>.+?)")
# «Vuelve a Sign»: solo si ya está en la cola. «Vuelve a intentarlo» no tiene nada que ver con la música.
BACK_TO = _order(r"(?:vuelve|vuelva|volver|regresa|regrese|regresar)\s+a\s+(?:escuchar\s+)?(?:(?:la\s+canci[oó]n|el\s+tema)\s+)?(?P<q>.+?)")
QUEUE = _order(r"(?:a[nñ]ade|agrega|mete|pon)\s+(?P<q>.+?)\s+(?:a|en)\s+la\s+cola")
HISTORY = re.compile(r"\bqu[eé]\b.*\b(?:escuch[eé]|escuchado|escuchamos|o[ií]do|o[ií])\b|\bcu[aá]nt[oa]\b.*\b(?:m[uú]sica|escuch[eé]|escuchado)\b|\bartista\b.*\bm[aá]s\b", re.I)
LOG_OFF = _order(r"(?:pausa|det[eé]n|desactiva|para)\s+el\s+registro(?:\s+de\s+(?:m[uú]sica|lo que escucho))?|no\s+registres\s+(?:la\s+m[uú]sica|lo que escucho)")
LOG_ON = _order(r"(?:reanuda|activa|retoma)\s+el\s+registro(?:\s+de\s+(?:m[uú]sica|lo que escucho))?")
FILLER = re.compile(r"^(?:(?:la\s+canci[oó]n(?:\s+de)?|algo\s+de|un\s+poco\s+de|m[uú]sica\s+de|una\s+de|canciones\s+de)\s+)+", re.I)
NOT_MUSIC = re.compile(r"\b(?:cola|volumen|pausa|atenci[oó]n|cuidado|tablero|board|error|errores|bug|bugs|fallo|fallos)\b", re.I)
# «Pon» sirve para casi todo y buscar puede cortar lo que suena: ante la duda no se busca, y decide el enrutador.
# Lo que no se puede ser es título: «la música que pausé» o «otra vez la que acaba de pasar» hablan de algo que ya sonó, «al día» o «en mi lista» no nombran nada.
NOT_A_TITLE = re.compile(r"^(?:al\s|que\b|otra\s+vez\b|en\s+(?:mi|mis|los)\s+(?:lista|pendientes|tareas)\b|(?:la|esa|esta)(?:\s+(?:m[uú]sica|canci[oó]n))?\s+que\b)", re.I)
# «Ponerme a estudiar me cuesta» cuenta algo; «puedes ponerme Duality» o «pon Duality» lo piden.
TELLING = re.compile(LEAD + r"(?:poner|ponerme|ponerla|reproducir|reproducirme|tocar|tocarme|volver\s+a\s+(?:poner|reproducir))\b", re.I)


def needs_judgment(text):
    """«Pon X», «toca X» o «quiero oír X» sin nombrar música: «pon Zombie» y «pon la mesa» se escriben igual, y ninguna lista de excepciones las separa.

    «Algo de X» o «la canción X» sí lo dicen, y esas no necesitan al modelo.
    """
    match = PLAY.match(text)
    return bool(match) and not FILLER.match(match["q"])


QUERY_STOPWORDS = {"del", "las", "los", "una", "para", "con", "algo", "musica", "cancion", "canciones", "que", "estoy", "estaba", "escuchando", "desde", "esta", "esa"}
VOLUME_STEP = 10
MIN_LISTENED_S = 30
SAVE_EVERY_S = 60


# Con voz las frases varían demasiado para enumerarlas: importa el verbo y a qué canción se refiere, no el orden exacto.
ASK_WORDS = {"rina", "por", "favor", "puedes", "podrias", "quiero", "necesito", "me", "gustaria", "mejor", "ahora", "y", "oye"}
SONG_NOUNS = {"cancion", "tema", "musica", "pista"}
SONG_FILLERS = {"a", "al", "la", "el", "de", "del", "esta", "esa", "este", "ese", "lo", "una", "un", "por", "favor", "que"}
CHANGE_VERBS = {"cambia", "cambie", "cambiar", "cambiala", "cambiarla", "pasa", "pase", "pasar", "pasala", "pasarla", "salta", "salte", "saltar", "saltala", "saltarla", "adelanta", "adelante", "adelantar"}
BACK_VERBS = {"vuelve", "vuelva", "volver", "regresa", "regrese", "regresar", "retrocede", "retroceda", "retroceder"}
PLAY_VERBS = {"pon", "ponme", "ponla", "pones", "ponga", "poner", "ponerme", "ponerla", "reproduce", "reproduzca", "reproducir", "reproducela", "toca", "toque", "tocar", "escuchar", "escuchemos", "oir"}
PREVIOUS_WORDS = {"anterior", "antes", "pasada", "atras"}
NEXT_WORDS = {"siguiente", "proxima", "otra", "otro", "adelante", "sigue"}
NUMBER_WORDS = {"dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10}
SONG_PLURALS = {"canciones", "temas", "pistas"}
REMOVE_VERB = r"(?:quita|quitala|quitalas|quitar|elimina|eliminala|eliminalas|eliminar|borra|borrala|borralas|borrar|saca|sacala|sacalas|sacar)"
REMOVE_ORDER = re.compile(rf"^{REMOVE_VERB}(?: a)?(?: (?P<q>.*?))??(?P<queue> (?:de|en) (?:la |mi )?(?:cola|lista))?$")
SKIP_AND_REMOVE = re.compile(rf"^(?:salta|saltate|pasa|adelanta) (?P<n>\S+)(?: canciones| temas)? y {REMOVE_VERB}(?: (?:de|en) (?:la |mi )?(?:cola|lista))?$")
REMOVE_FILLERS = {"la", "las", "el", "los", "esta", "estas", "esa", "esas", "este", "estos", "ese", "esos", "de", "a"}


def _count(word):
    if word in NUMBER_WORDS:
        return NUMBER_WORDS[word]
    return int(word) if word.isdigit() and 0 < int(word) <= 20 else None


def _plain_order(text):
    words = normalize(text).split()
    while words and words[0] in ASK_WORDS:
        words.pop(0)
    return " ".join(words)


def remove_request(text):
    """Qué quitar de la cola: {"next": n}, {"previous": n}, {"current"}, {"which"}, {"title": ...}, o None si la frase no va de esto."""
    plain = _plain_order(text)
    if match := SKIP_AND_REMOVE.match(plain):
        return {"next": _count(match["n"])} if _count(match["n"]) else None
    match = REMOVE_ORDER.match(plain)
    if not match:
        return None
    query = match["q"] or ""
    words = query.split()
    has_noun = bool((SONG_NOUNS - {"musica"} | SONG_PLURALS) & set(words))
    # Sin «de la cola» debe nombrar una canción: «borra el archivo» no es para Rina-DJ, y «quita la música un rato» no habla de la cola.
    if not match["queue"] and not has_noun:
        return None
    named = [word for word in words if word not in REMOVE_FILLERS and word not in SONG_NOUNS | SONG_PLURALS]
    amount = next((_count(word) for word in named if _count(word)), None)
    rest = [word for word in named if not _count(word)]
    if set(rest) <= {"siguiente", "siguientes", "proxima", "proximas"} and rest:
        return {"next": amount or 1}
    if set(rest) <= {"anterior", "anteriores"} and rest:
        return {"previous": amount or 1}
    if not rest:
        if amount:
            return {"next": amount}  # «Esas dos canciones»: las que vienen, nunca la que suena.
        plural = bool({"las", "los", "estas", "esas", "estos", "esos"} & set(words)) or bool(SONG_PLURALS & set(words))
        return {"which": True} if plural else {"current": True}
    # «La canción Cada día…»: el artículo era de «canción», no del título. En «El día de mi suerte» sí es parte de él.
    return {"title": re.sub(r"^(?:(?:la|el|esta|esa) )?(?:cancion|tema) ", "", query)}
ALONE_WORDS = {"anterior", "siguiente", "atras"}


def song_move(text):
    """Devuelve (tipo, cuántas). Tipo: "next" o "previous" si pide moverse por la cola, "unknown" si habla de la canción pero no se entiende, None si no va de esto."""
    words = _plain_order(text).split()
    verb = words[0] if words and words[0] in CHANGE_VERBS | BACK_VERBS | PLAY_VERBS else None
    rest = words[1:] if verb else words
    amount = next((_count(word) for word in rest if _count(word)), None) if verb in CHANGE_VERBS | BACK_VERBS else None
    if amount:
        rest = [word for word in rest if not _count(word)]
    named = {word for word in rest if word not in SONG_FILLERS and word not in SONG_NOUNS | SONG_PLURALS}
    kind = _song_kind(verb, named, bool((SONG_NOUNS | SONG_PLURALS) & set(rest)), amount)
    return kind, amount or 1


def _song_kind(verb, named, has_noun, amount):
    if not verb and not has_noun and not (len(named) == 1 and named <= ALONE_WORDS):
        return None
    if amount and not named:
        return "next" if verb in CHANGE_VERBS else "previous"
    if named and named <= PREVIOUS_WORDS:
        return "previous"
    if named and named <= NEXT_WORDS:
        return "next"
    if not named and has_noun and verb in CHANGE_VERBS:
        return "next"
    if not named and has_noun and verb in BACK_VERBS:
        return "previous"
    # Solo con «cambia»: «pasa algo con la música» o «vuelve a la canción Sign» no piden moverse por la cola.
    return "unknown" if has_noun and verb in {"cambia", "cambie", "cambiar"} else None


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
        self.guess = None
        # Mientras el bot transmite, lo que suena lo piden también los amigos de Sebas: no son sus gustos.
        self.is_broadcasting = lambda: False

    def _line(self, group, **values):
        line = self.lines.pick(group)
        for key, value in values.items():
            line["ja"] = line["ja"].replace(f"{{{key}}}", str(value))
            line["es"] = line["es"].replace(f"{{{key}}}", str(value))
        return line

    def _song_line(self, group, song):
        return self._line(group, t=song.get("title") or "?", a=song.get("artist") or "?")

    async def respond(self, text, may_ask=False):
        """Devuelve la respuesta si el mensaje es una orden de música, o None para que siga el modelo. Con `may_ask`, lo dudoso queda para el enrutador."""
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
        guess, self.guess = self.guess, None
        action = self._parse(text, may_ask)
        if guess and time.monotonic() < guess["expires"] and ACCEPT_GUESS.match(text):
            action = lambda: self._play_found(guess["song"], False)
        return None if action is None else await self._run(action)

    async def _run(self, action):
        if not self.warned and self.exposed():
            self.warned = True
            return self._line("exposed")
        try:
            return await action()
        except PearDenied:
            return self._line("denied")
        except PearUnavailable:
            return self._line("unavailable")

    async def perform(self, action, value=None):
        """Lo que pide el enrutador: las mismas funciones que una orden por reglas, ya validadas. Sin Pear no hace nada."""
        if self.client is None:
            return None
        handlers = {"pausar": self._pause, "reanudar": self._resume, "siguiente": self._next, "anterior": self._previous, "reiniciar": self._restart, "silenciar": self._mute,
                    "que_suena": self._now, "reproductor": self._open_player, "subir_volumen": lambda: self._step(VOLUME_STEP), "bajar_volumen": lambda: self._step(-VOLUME_STEP),
                    "volumen": lambda: self._volume(value), "poner": lambda: self._find_and(value, queue=False), "cola": lambda: self._find_and(value, queue=True)}
        return await self._run(handlers[action])

    def _parse(self, text, may_ask=False):
        for pattern, handler in ((PAUSE, self._pause), (NEXT, self._next), (PREVIOUS, self._previous), (MUTE, self._mute), (RESTART, self._restart), (CONTINUE, self._resume),
                                 (VOLUME_UP, lambda: self._step(VOLUME_STEP)), (VOLUME_DOWN, lambda: self._step(-VOLUME_STEP)),
                                 (RESUME, self._resume), (NOW, self._now), (PLAYER, self._open_player)):
            if pattern.match(text):
                return handler
        removal = remove_request(text)
        if removal:
            return lambda: self._remove(removal)
        reference, amount = song_move(text)
        if reference in ("next", "previous") and amount > 1:
            return lambda: self._skip(amount if reference == "next" else -amount)
        if reference:
            return {"next": self._next, "previous": self._previous, "unknown": self._not_understood}[reference]
        match = VOLUME_SET.match(text)
        if match:
            return lambda: self._volume(VOLUME_WORDS.get(match["v"].lower()) or int(match["v"]))
        match = QUEUE.match(text)
        if match:
            return lambda: self._find_and(match["q"], queue=True)
        match = PLAY.match(text) if not (may_ask and needs_judgment(text)) else None
        if match and not NOT_MUSIC.search(match["q"]) and not NOT_A_TITLE.match(match["q"]) and not TELLING.match(text):
            return lambda: self._find_and(match["q"], queue=False)
        match = BACK_TO.match(text)
        if match and not NOT_MUSIC.search(match["q"]):
            return lambda: self._jump_to(match["q"])
        return None

    async def _pause(self):
        await self.client.pause()
        return self._line("paused")

    async def _resume(self):
        await self.client.play()
        return self._line("resumed")

    async def _restart(self):
        song = await self.client.song()
        if not (song and song.get("title")):
            return self._line("nothing_playing")
        await self._seek_start(song)
        return self._song_line("restarted", song)

    async def _seek_start(self, song=None):
        """Vuelve al inicio de la misma canción y le quita la pausa, si la tenía."""
        song = song or await self.client.song(may_authorize=False)
        await self.client.seek(0)
        if song and song.get("isPaused"):
            await self.client.play()

    async def _next(self):
        await self.client.next()
        return self._line("next")

    async def _previous(self):
        song = await self.client.back()
        return self._song_line("jumped", song) if song else self._line("previous")

    async def _skip(self, delta):
        """Varias canciones de una vez, como pulsar Siguiente otras tantas veces."""
        songs = await self.client.queue()
        current = next((index for index, song in enumerate(songs) if song["selected"]), 0)
        target = current + delta
        if not 0 <= target < len(songs):
            return self._line("skip_end")
        if not await self.client.jump(target, songs[target]["videoId"]):
            return self._line("unavailable")
        return self._line("skipped", n=abs(delta), t=songs[target]["title"], a=songs[target]["artist"])

    async def _remove(self, request):
        if request.get("which"):
            return self._line("remove_which")
        songs = await self.client.queue()
        current = next((index for index, song in enumerate(songs) if song["selected"]), 0)
        if "title" in request:
            wanted = request["title"]
            found = [index for index, song in enumerate(songs) if normalize(song["title"]) == wanted] or [index for index, song in enumerate(songs) if wanted and wanted in normalize(song["title"])]
            if not found:
                return self._line("remove_none", t=wanted)
            if len(found) > 1:
                return self._line("remove_many", x=", ".join(f"«{songs[index]['title']}»" for index in found[:5]))
        elif "next" in request:
            found = list(range(current + 1, min(current + 1 + request["next"], len(songs))))
        elif "previous" in request:
            found = list(range(max(0, current - request["previous"]), current))
        else:
            found = [current]
        if not found:
            return self._line("skip_end")
        # Antes de quitar la que suena hay que dejarla: quitarla sin más podría cortar la música.
        if current in found:
            following = max(found) + 1
            if following >= len(songs) or not await self.client.jump(following, songs[following]["videoId"]):
                return self._line("remove_failed")
        if not await self.client.remove_from_queue(found):
            return self._line("remove_failed")
        return self._line("removed", x=", ".join(f"«{songs[index]['title']}»" for index in found))

    async def _not_understood(self):
        return {**self._line("not_understood"), "unclear": True}

    async def _in_queue(self, query):
        """La canción de la cola con ese título exacto y su posición. Volver a ella no la duplica ni corta la lista."""
        wanted = normalize(FILLER.sub("", query))
        for index, song in enumerate(await self.client.queue()):
            title = normalize(song["title"])
            if title and wanted in (title, f"{title} {normalize(song['artist'])}", f"{title} de {normalize(song['artist'])}"):
                return index, song
        return None

    async def _jump_to(self, query):
        """Sin esa canción en la cola devuelve None y sigue la conversación."""
        found = await self._in_queue(query)
        if not found:
            return None
        index, song = found
        if not await self.client.jump(index, song["videoId"]):
            return self._line("unavailable")
        return self._song_line("jumped", song)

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

    async def _open_player(self):
        """Pedir el reproductor siempre lo abre: si no suena nada, muestra lo último que se escuchó."""
        try:
            reply = await self._now()
        except (PearUnavailable, PearDenied):
            reply = self._line("nothing_playing")
        return reply if "widget" in reply else {**reply, "widget": IDLE_WIDGET}

    def unclear(self, text):
        """Se consulta al final: lo que sí es una orden ya lo atendió `respond`."""
        return {**self._line("unclear"), "unclear": True} if self.client is not None and UNCLEAR.match(text) else None

    async def idle_view(self, action=None, video_id=None):
        """La sección Música cuando no suena nada. Solo se vuelve a poner una canción de lo ya escuchado: la app no decide qué suena."""
        played = await self._replay(video_id) if action == "play" else None
        today = datetime.datetime.now().date()
        return {"status": await self._pear_status(), "played": played, "logging": self.memory.get_setting("music_log") != "off",
                "recent": [{key: listen[key] for key in ("title", "artist", "album", "started_at")} | {"id": listen["video_id"]} for listen in self.memory.recent_listens(RECENT_ROWS)],
                "artists": self.memory.listening_totals(today - datetime.timedelta(days=ARTIST_DAYS), today)[:ARTIST_ROWS], "artistDays": ARTIST_DAYS}

    async def _pear_status(self):
        if self.client is None:
            return "closed"
        try:
            return "playing" if await self.client.song(may_authorize=False) else "idle"
        except PearDenied:
            return "denied"
        except PearUnavailable:
            return "closed"

    async def _replay(self, video_id):
        if self.client is None or video_id not in {listen["video_id"] for listen in self.memory.recent_listens(RECENT_ROWS)}:
            return False
        try:
            return await self.client.play_now(video_id)
        except (PearUnavailable, PearDenied):
            return False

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
                await self.client.back()
            elif action == "restart":
                await self._seek_start()
            elif action == "seek" and isinstance(seconds, (int, float)):
                await self.client.seek(max(0, seconds))
            song = await self.client.song(may_authorize=False)
            return song_state(song, self.media, await self._next_title()) if song else None
        except (PearUnavailable, PearDenied):
            return None

    async def _find_and(self, query, queue):
        query = FILLER.sub("", query).strip()
        if not queue:
            found = await self._jump_to(query)
            if found:
                return found
        results = await self.client.search(query)
        if not results:
            return self._line("not_found", t=query)
        song = results[0]
        if not queue and not self._relevant(query, song):
            # YouTube Music siempre devuelve algo: sin parecido se pregunta antes de cortar lo que suena.
            self.guess = {"song": song, "expires": time.monotonic() + GUESS_MINUTES * 60}
            return self._song_line("best_guess", song)
        return await self._play_found(song, queue)

    async def _play_found(self, song, queue):
        if queue:
            await self.client.enqueue(song["videoId"])
            return self._song_line("queued", song)
        if not await self.client.play_now(song["videoId"]):
            return self._song_line("queued", song)  # Quedó en la cola, pero no se pudo confirmar que suene.
        line = self._song_line("play", song)
        # Cambiar de canción no abre el tablero, pero queda el reproductor en la lista.
        playing = await self.client.song()
        return {**line, "widget": song_widget(playing, opens=False, media=self.media, next_title=await self._next_title())} if playing else line

    @staticmethod
    def _relevant(query, song):
        """Si no coincide ninguna palabra, no es lo pedido."""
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
        return self.memory.get_setting("music_log") != "off" and not self.memory.private and not self.is_broadcasting()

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
