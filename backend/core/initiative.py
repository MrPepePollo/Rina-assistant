"""Rina habla por su cuenta, con moderación. Todo se decide por código: frecuencia, momento y silencio. Sin LLM."""
import datetime
import json
import random
import re
import time
from pathlib import Path

from core.game_comments import LineBank

ROOT = Path(__file__).resolve().parents[2]
LEAD = r"^\s*¿?\s*(?:rina[,:]?\s*)?(?:por favor[,\s]+)?"
END = r"\s*[?.!]*\s*$"
QUIET_ON = re.compile(LEAD + r"(?:silencio|modo\s+silencio|c[aá]llate|no\s+hables(?:\s+sola)?|qu[eé]date\s+callada)(?P<time>\s+(?:por|durante|una|un|media)\b.*)?" + END, re.I)
QUIET_OFF = re.compile(LEAD + r"(?:puedes\s+hablar|ya\s+puedes\s+hablar|habla\s+otra\s+vez|quita\s+el\s+silencio|fin\s+del\s+silencio)" + END, re.I)
DURATION = re.compile(r"(?:(\d+)|\bun[ao]?\b|\bmedia\b)\s*(hora|minuto)", re.I)
OUTFIT_UNIFORM = re.compile(LEAD + r"(?:ponte|c[aá]mbiate(?:\s+al?)?|usa)\s+(?:el\s+|tu\s+)?uniforme" + END, re.I)
OUTFIT_RUNNERS = re.compile(LEAD + r"(?:ponte|c[aá]mbiate(?:\s+al?)?|usa)\s+(?:el\s+|tu\s+)?(?:traje|ropa\s+de\s+siempre|ropa\s+normal|tokimeki)" + END, re.I)
OUTFIT_CHANGE = re.compile(LEAD + r"(?:c[aá]mbia(?:te)?\s+(?:de\s+)?(?:atuendo|ropa|traje|outfit)|ponte\s+otra\s+ropa)" + END, re.I)
DEFAULT_QUIET_MINUTES = 60


def load_config():
    return json.loads((ROOT / "config" / "initiative.json").read_text(encoding="utf-8"))


def load_lines():
    return json.loads((ROOT / "persona" / "iniciativa.json").read_text(encoding="utf-8"))


def parse_minutes(text):
    match = DURATION.search(text or "")
    if not match:
        return DEFAULT_QUIET_MINUTES if text else None
    if "media" in match[0].lower():
        return 30
    amount = int(match[1]) if match[1] else 1
    return amount * 60 if match[2].lower().startswith("hora") else amount


def _greeting_group(hour):
    if hour < 5:
        return None  # De madrugada el aviso de la hora ya hace de saludo.
    if hour < 12:
        return "morning"
    return "afternoon" if hour < 19 else "evening"


class InitiativeDirector:
    def __init__(self, memory, games=None, practice=None, config=None, seed=None, idle_reader=None, clock=None):
        self.memory, self.games, self.practice = memory, games, practice
        self.config = config or load_config()
        self.lines = LineBank(load_lines(), seed)
        self.random = random.Random(seed)
        self.idle_reader = idle_reader or (lambda: None)
        self.clock = clock or datetime.datetime.now
        self.notices = None
        self.connected = False
        self.user_hidden = False
        self.last_chat = None
        self.last_artist = None

    # Silencio

    def quiet(self):
        until = self.memory.get_setting("quiet_until")
        if until == "always":
            return True
        if not until:
            return False
        if self.clock() < datetime.datetime.fromisoformat(until):
            return True
        self.memory.set_setting("quiet_until", "")
        return False

    def set_quiet(self, on, minutes=None):
        if not on:
            value = ""
        elif minutes:
            value = (self.clock() + datetime.timedelta(minutes=minutes)).isoformat(timespec="seconds")
        else:
            value = "always"
        self.memory.set_setting("quiet_until", value)

    def line(self, group):
        return self.lines.pick(group)

    def respond(self, text):
        """Órdenes de silencio y de ropa. Devuelve la respuesta, o None."""
        match = QUIET_ON.match(text)
        if match:
            minutes = parse_minutes(match["time"])
            self.set_quiet(True, minutes)
            return {**self.line("quiet_for" if minutes else "quiet_on"), "quiet": True}
        if QUIET_OFF.match(text):
            self.set_quiet(False)
            return {**self.line("quiet_off"), "quiet": False}
        if OUTFIT_CHANGE.match(text):
            return {**self.line("outfit_change"), "outfit": "toggle"}
        if OUTFIT_UNIFORM.match(text):
            return {**self.line("outfit_uniform"), "outfit": "uniforme"}
        if OUTFIT_RUNNERS.match(text):
            return {**self.line("outfit_runners"), "outfit": "tokimeki"}
        return None

    def note_chat(self):
        self.last_chat = self.clock()

    # Decidir

    def present(self, now):
        return self._present(now)

    def _present(self, now):
        """Solo se habla si hay alguien para escucharlo y no se interrumpe nada."""
        if not self.connected or self.user_hidden or self.quiet():
            return False
        if self.games and self.games.active:
            return False
        if self.practice and self.practice.active:
            return False
        if self.last_chat and (now - self.last_chat).total_seconds() < self.config["recent_chat_minutes"] * 60:
            return False
        idle = self.idle_reader()
        return idle is None or idle < self.config["idle_limit_seconds"]

    def _count(self, now):
        return int(self.memory.get_setting(f"initiative_count_{now.date().isoformat()}") or 0)

    def _gap_passed(self, now, minutes=None):
        last = self.memory.get_setting("initiative_last")
        if not last:
            return True
        gap = minutes if minutes is not None else self.config["min_gap_minutes"]
        return (now - datetime.datetime.fromisoformat(last)).total_seconds() >= gap * 60

    def _say(self, reply, now):
        self.memory.set_setting("initiative_last", now.isoformat(timespec="seconds"))
        self.memory.set_setting(f"initiative_count_{now.date().isoformat()}", str(self._count(now) + 1))
        self.notices.put_nowait({"say": {**reply, "plain": True}, "initiative": True, "queued_at": time.monotonic()})
        return reply

    def tick(self, now=None):
        """Se llama cada minuto. Devuelve lo que decidió decir, o None."""
        now = now or self.clock()
        if not self._present(now):
            return None
        today = now.date().isoformat()
        if self.memory.get_setting("initiative_greeted") != today:
            self.memory.set_setting("initiative_greeted", today)
            group = _greeting_group(now.hour)
            if group:
                return self._say(self.line(group), now)
        if now.hour < 5 and self.memory.get_setting("initiative_late") != today:
            self.memory.set_setting("initiative_late", today)
            line = self.line("late")
            return self._say({**line, "ja": line["ja"].replace("{h}", str(now.hour or 12)), "es": line["es"].replace("{h}", str(now.hour or 12))}, now)
        if self._count(now) >= self.config["max_per_day"] or not self._gap_passed(now):
            return None
        if self.random.random() >= self.config["chance_per_check"]:
            return None
        return self._say(self.line("chatter"), now)

    def song_changed(self, song, now=None):
        """Si suena uno de sus artistas favoritos lo comenta, sin repetirlo a cada canción."""
        now = now or self.clock()
        artist = (song or {}).get("artist") or ""
        katakana = self.config["favorite_artists"].get(artist.lower())
        if not katakana or artist == self.last_artist:
            return None
        self.last_artist = artist
        key = f"initiative_artist_{artist.lower()}"
        said = self.memory.get_setting(key)
        recent = said and (now - datetime.datetime.fromisoformat(said)).total_seconds() < self.config["favorite_gap_hours"] * 3600
        if recent or not self._present(now) or self._count(now) >= self.config["max_per_day"] or not self._gap_passed(now, self.config["min_gap_minutes"] / 2):
            return None
        self.memory.set_setting(key, now.isoformat(timespec="seconds"))
        line = self.line("favorite")
        return self._say({**line, "ja": line["ja"].replace("{a}", katakana), "es": line["es"].replace("{n}", artist)}, now)
