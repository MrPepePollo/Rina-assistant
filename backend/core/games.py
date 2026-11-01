"""Juegos: intención de abrir, sesiones, modo juego y consultas de tiempo. Las cifras salen de la base, nunca del modelo."""
import asyncio
import datetime
import json
import logging
import re
import time
from pathlib import Path

from core.commands import duration_es, duration_ja
from core.widgets import session_widget
from tools.games import Catalog

ROOT = Path(__file__).resolve().parents[2]
LOG = logging.getLogger("rina.games")
MAX_TARGET_WORDS = 7
OPEN_VERBS = r"abre|ábreme|abreme|abrir|lanza|lanzar|inicia|iniciar|arranca|arrancar|ejecuta|ejecutar"
PLAY_VERBS = r"quiero jugar|vamos a jugar|juguemos|voy a jugar"
INTENT = re.compile(
    rf"^\s*(?:rina[,:]?\s*)?(?:por favor[,\s]+)?(?P<verb>{OPEN_VERBS}|{PLAY_VERBS})[\s,]+(?P<target>[^?¿]+?)\s*(?:,?\s*por favor)?[.!¡]*\s*$", re.I)
# Whisper a veces pega el verbo al nombre: «Abrefootball Manager». Solo vale si es un juego.
JOINED = re.compile(r"^\s*(?:rina[,:]?\s*)?abre(?P<target>[a-z0-9][^?¿]+?)[.!¡]*\s*$", re.I)
# «Pon el age»: «pon» también es para música, así que el artículo y un nombre exacto del catálogo deben decir que es un juego.
PUT_GAME = re.compile(r"^\s*(?:rina[,:]?\s*)?(?:por favor[,\s]+)?(?:pon|ponme)\s+el\s+(?P<target>[^?¿]+?)\s*(?:,?\s*por favor)?[.!¡]*\s*$", re.I)
ARTICLES = re.compile(r"^(?:(?:a|al|el|la|los|las|un|una|juego|videojuego|de)\s+)+", re.I)
PLAYED = r"(?:jugu[eé]|jugado|jugaste|jugamos|jugando)"
PLAY_QUERY = re.compile(rf"cu[aá]nt[oa]s?\b.*\b{PLAYED}\b|\b{PLAYED}\b.*\bcu[aá]nt[oa]s?\b", re.I)
PERIODS = {
    "hoy": ("今日は", "Hoy", "hoy"),
    "ayer": ("昨日は", "Ayer", "ayer"),
    "semana": ("今週は", "Esta semana", "esta semana"),
    "mes": ("今月は", "Este mes", "este mes"),
    "total": ("全部で", "En total", "desde que llevo la cuenta"),
}


def load_config():
    return json.loads((ROOT / "config" / "games.json").read_text(encoding="utf-8"))


def _period_of(text):
    lower = text.lower()
    if re.search(r"\bhoy\b", lower):
        return "hoy"
    if re.search(r"\bayer\b", lower):
        return "ayer"
    if "semana" in lower:
        return "semana"
    if re.search(r"\bmes\b", lower):
        return "mes"
    return "total"


def period_range(period, today):
    """Fechas locales [desde, hasta] de cada periodo. None significa sin límite."""
    if period == "hoy":
        return today, today
    if period == "ayer":
        day = today - datetime.timedelta(days=1)
        return day, day
    if period == "semana":
        return today - datetime.timedelta(days=today.weekday()), today
    if period == "mes":
        return today.replace(day=1), today
    return None, None


def _utcnow():
    return datetime.datetime.now(datetime.UTC)


class Session:
    def __init__(self, game, event_id, started_at, now):
        self.game, self.event_id, self.started_at = game, event_id, started_at
        self.last_seen, self.last_saved, self.misses = now, now, 0


class GameDirector:
    def __init__(self, memory, catalog=None, launcher=None, bank=None, unload=None, config=None, catalog_loader=None, system_prompt=None, media=None):
        self.memory, self.launcher, self.bank, self.unload, self.media = memory, launcher, bank, unload, media
        self.config = config or load_config()
        self.catalog_loader = catalog_loader
        self.catalog = catalog if catalog is not None else (catalog_loader() if catalog_loader else Catalog([]))
        self.system_prompt = system_prompt
        self.notices = None
        self.sessions = {}
        self.pending = {}
        self.dismissed = False
        self.background = set()
        memory.close_stale_game_sessions(self.config["resume_window_seconds"], _utcnow())

    @property
    def active(self):
        """Modo juego: hay una partida y Sebas no pidió ver a Rina."""
        return bool(self.sessions) and not self.dismissed

    def _queue(self, item):
        self.notices.put_nowait({**item, "queued_at": time.monotonic()})

    def _say(self, reply):
        self._queue({"say": reply})

    def _prepare_bank(self, game):
        if self.bank is None or self.bank.claude is None or self.system_prompt is None:
            return
        task = asyncio.ensure_future(self.bank.ensure(game, self.system_prompt()))
        self.background.add(task)
        task.add_done_callback(self.background.discard)

    def _comment(self, game, kind):
        comment = self.bank.next_comment(game, kind) if self.bank else None
        return comment or self.bank.generic_line(kind, game.name)

    # Conversación

    def respond(self, text):
        """Atiende por código lo que es dato o acción. Devuelve la respuesta, o None para que siga el modelo."""
        return self._answer_open(text) or self._answer_play_time(text)

    def _answer_open(self, text):
        put = PUT_GAME.match(text)
        named = self.catalog.named(put["target"]) if put else []
        if len(named) == 1:
            return self._open(named[0])
        match = INTENT.match(text)
        if not match:
            joined = JOINED.match(text)
            found = self._find(joined["target"]) if joined else []
            return self._open(found[0]) if len(found) == 1 else None
        target = ARTICLES.sub("", match["target"]).strip()
        if not target or len(target.split()) > MAX_TARGET_WORDS:
            return None
        found = self._find(target)
        is_open_verb = re.fullmatch(OPEN_VERBS, match["verb"], re.I) is not None
        if not found:
            # «Quiero jugar algo» es conversación; «abre eso» pide una acción que no se puede fingir.
            return {**self.bank.generic_line("unknown", target), "unclear": True} if is_open_verb and self.bank else None
        if len(found) > 1:
            return self.bank.generic_line("ambiguous", ", ".join(game.name for game in found))
        return self._open(found[0])

    def find(self, target):
        return self._find(target)

    def open_id(self, game_id):
        """Para el enrutador, que ya comprobó que el juego existe."""
        return self._open(self.catalog.games[game_id])

    def _find(self, target):
        found = self.catalog.find(target)
        if not found and self.catalog_loader:  # Puede haberse instalado después de arrancar.
            self.catalog = self.catalog_loader()
            found = self.catalog.find(target)
        return found

    def _open(self, game):
        if game.id in self.sessions or game.id in self.pending:
            return self.bank.generic_line("already", game.name)
        try:
            self.launcher(game)
        except (OSError, ValueError) as exc:
            LOG.warning("No se pudo abrir %s: %s", game.name, exc)
            self.memory.add_action("open_game", game.name, "failed", {"game_id": game.id})
            return self.bank.generic_line("failed", game.name)
        self.memory.add_action("open_game", game.name, "ok", {"game_id": game.id})
        self.pending[game.id] = time.monotonic()
        self._prepare_bank(game)
        return self._comment(game, "open") if self.bank.has_bank(game) else self.bank.generic_line("open", game.name)

    def _answer_play_time(self, text):
        if not PLAY_QUERY.search(text):
            return None
        return self._play_time(self.catalog.mentioned_in(text), _period_of(text))

    def play_time(self, text, period):
        """Para el enrutador: el periodo lo propone el modelo y el juego se lee de la frase."""
        return self._play_time(self.catalog.mentioned_in(text), period)

    def _play_time(self, game, period):
        since, until = period_range(period, datetime.datetime.now().date())
        totals = self.memory.play_totals(since, until, game.id if game else None)
        ja_label, es_label, es_phrase = PERIODS[period]
        seconds = sum(row["seconds"] for row in totals)
        if not seconds:
            what = f"de {game.name}" if game else "de juegos"
            return {"expression": "thinking", "ja": "記録に、ないよ。", "es": f"No tengo registro {what} {es_phrase}."}
        detail = game.name if game else ", ".join(f"{row['name']} {duration_es(row['seconds'])}" for row in totals[:3])
        es = f"{es_label}: {duration_es(seconds)} a {game.name}." if game else f"{es_label}: {duration_es(seconds)}. {detail}."
        return {"expression": "neutral", "ja": f"{ja_label}、{duration_ja(seconds)}。", "es": es}

    # Vigilancia de procesos

    def tick(self, running, now=None):
        """Compara los procesos vivos con las sesiones abiertas y anuncia los cambios."""
        now = now or _utcnow()
        for game_id in running:
            session = self.sessions.get(game_id)
            if session:
                session.last_seen, session.misses = now, 0
                if (now - session.last_saved).total_seconds() >= 60:
                    # Si el backend se cierra de golpe, se pierde como mucho un minuto de la cuenta.
                    self.memory.touch_game_session(session.event_id, now)
                    session.last_saved = now
            else:
                self._start(game_id, now)
        for game_id in [g for g in self.sessions if g not in running]:
            session = self.sessions[game_id]
            session.misses += 1
            if session.misses >= self.config["end_misses"]:
                self._end(session)
        deadline = time.monotonic() - self.config["launch_wait_seconds"]
        self.pending = {game_id: since for game_id, since in self.pending.items() if since > deadline}

    def _start(self, game_id, now):
        game = self.catalog.games[game_id]
        was_idle = not self.sessions
        launched_here = self.pending.pop(game_id, None) is not None
        resumed = self.memory.running_game_session(game_id, now, self.config["resume_window_seconds"])
        if resumed:
            self.sessions[game_id] = Session(game, resumed["id"], datetime.datetime.fromisoformat(resumed["started_at"]), now)
        else:
            event_id = self.memory.open_game_session(game_id, game.name, now, "rina" if launched_here else "external")
            self.sessions[game_id] = Session(game, event_id, now, now)
            if not launched_here and self.bank:
                self._prepare_bank(game)
                self._say(self._comment(game, "open") if self.bank.has_bank(game) else self.bank.generic_line("started", game.name))
        if was_idle:
            self.dismissed = False
            self._queue({"game_mode": True})
            if self.unload:
                task = asyncio.ensure_future(self.unload())
                self.background.add(task)
                task.add_done_callback(self.background.discard)

    def _end(self, session):
        del self.sessions[session.game.id]
        self.memory.close_game_session(session.event_id, session.last_seen)
        if not self.sessions:
            self.dismissed = False
            self._queue({"game_mode": False})
        if self.bank:
            self._say(self._closing(session))

    def _closing(self, session):
        seconds = (session.last_seen - session.started_at).total_seconds()
        game = session.game
        duration = (game.name, duration_ja(seconds), duration_es(seconds))
        today = datetime.datetime.now().date()
        played_today = sum(row["seconds"] for row in self.memory.play_totals(today, today, game.id))
        stats = next((row for row in self.memory.game_stats(today) if row["name"] == game.name), None)
        art = self.media.register_steam(game.ref) if self.media and game.source == "steam" else None
        widget = session_widget(game.name, seconds, played_today, stats, art)
        if seconds < self.config["brief_session_seconds"]:
            return {**self.bank.generic_line("brief", *duration), "widget": widget}
        time_line = self.bank.generic_line("time", *duration)
        comment = self._comment(game, "close")
        return {"expression": comment["expression"], "ja": time_line["ja"] + comment["ja"], "es": f"{time_line['es']} {comment['es']}", "widget": widget}

    def dismiss(self):
        """`rina show`: la devuelve aunque la partida siga, por si el proceso quedó colgado."""
        self.dismissed = True
        self._queue({"game_mode": False})
