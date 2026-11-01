"""El widget Hoy y los pendientes de Sebas. Todo sale de datos locales y de ESPN: abrirlo no gasta modelos."""
import datetime
import json
import re
from pathlib import Path

from core.commands import duration_es
from core.game_comments import LineBank
from core.widgets import song_state
from tools.games import normalize
from tools.music import PearDenied, PearUnavailable
from tools.sports import SportsError

ROOT = Path(__file__).resolve().parents[2]
LEAD = r"^\s*¿?\s*(?:rina[,:]?\s*)?¿?\s*(?:por favor[,\s]+)?"
END = r"\s*(?:,?\s*por favor)?\s*[?.!]*\s*$"
ADD_TODO = re.compile(LEAD + r"(?:ap[uú]nta(?:me)?|an[oó]ta(?:me)?|recu[eé]rdame)\s+(?:que\s+(?:tengo\s+que|debo)\s+|que\s+|en\s+(?:mis\s+)?pendientes\s+)?(?P<t>.+?)(?:\s+(?:en|a)\s+(?:mis\s+|los\s+)?pendientes)?" + END, re.I)
ADD_TO_LIST = re.compile(LEAD + r"(?:a[nñ]ade|agrega|pon|mete)\s+(?P<t>.+?)\s+(?:en|a)\s+(?:mis\s+|los\s+)?pendientes" + END, re.I)
DONE = re.compile(r"^(?:rina )?(?:ya )?(?:(?:hice|termine|acabe|complete)|marca(?: como hecho)?)(?: con)? (?P<t>.+?)(?: como (?:hecho|hecha|terminado|terminada))?$")
REMOVE = re.compile(r"^(?:rina )?(?:quita|borra|elimina|saca) (?P<t>.+?) de (?:mis |los )?pendientes$")
# «De la lista» también puede ser la cola de música: solo vale si ese pendiente existe.
REMOVE_FROM_LIST = re.compile(r"^(?:rina )?(?:quita|borra|elimina|saca) (?P<t>.+?) de (?:mi |la )lista$")
SHOW_TODAY = re.compile(r"^(?:rina )?(?:(?:abre|muestra|ensena|ver)(?:me)? (?:el |mi |mis |los |lo de )?(?:hoy|dia|resumen del dia|resumen de hoy|pendientes|agenda)|que (?:hay|tengo)(?: para)? hoy|que tengo pendiente|que me queda pendiente|mis pendientes|pendientes|resumen del dia|resumen de hoy|como esta mi dia)$")
SHOW_GAMES = re.compile(r"^(?:rina )?(?:(?:abre|muestra|ensena|ver)(?:me)? )?(?:mis |las |los )?(?:(?:estadisticas|partidas|juegos|lanzamientos)(?: de (?:mis )?(?:juegos|partidas))?|que he jugado|que lanzamientos sigo)$")
TODO_MAX_CHARS = 200
UPCOMING_RELEASES = 3


class TodayDirector:
    def __init__(self, memory, sports=None, music=None, releases=None, seed=None, clock=None, upcoming=None):
        self.memory, self.sports, self.music, self.releases, self.upcoming = memory, sports, music, releases, upcoming
        self.lines = LineBank(json.loads((ROOT / "persona" / "avisos_hoy.json").read_text(encoding="utf-8")), seed)
        self.clock = clock or (lambda: datetime.datetime.now().astimezone())

    def _line(self, group, **values):
        line = self.lines.pick(group)
        for key, value in values.items():
            line["ja"] = line["ja"].replace(f"{{{key}}}", str(value))
            line["es"] = line["es"].replace(f"{{{key}}}", str(value))
        return line

    def widget(self, kind="today", opens=True, tab=None):
        data = {"type": kind, "open": opens, "title": "Hoy" if kind == "today" else "Juegos"}
        return {**data, "tab": tab} if tab else data

    async def respond(self, text):
        """Devuelve la frase con su widget, o None si no va de esto."""
        adding = ADD_TO_LIST.match(text) or ADD_TODO.match(text)
        if adding:
            return self._add(adding["t"])
        plain = normalize(text)
        if match := REMOVE.match(plain):
            return self._finish(match["t"], "removed")
        if (match := REMOVE_FROM_LIST.match(plain)) and (reply := self._finish(match["t"], "removed", quiet=True)):
            return reply
        if match := DONE.match(plain):
            # «Ya terminé el juego» es conversación si no está en la lista.
            return self._finish(match["t"], "done", quiet=True)
        if SHOW_TODAY.match(plain):
            return await self._summary()
        if SHOW_GAMES.match(plain):
            tab = "releases" if "lanzamientos" in plain else "stats"
            return {**self._line("games"), "widget": self.widget("games", tab=tab)}
        return None

    async def perform(self, action, text=None):
        """Lo que pide el enrutador. Para añadir, marcar o quitar, Sebas ya lo confirmó."""
        if action == "ver":
            return await self._summary()
        return self._add(text) if action == "anadir" else self._finish(text, "done" if action == "hecho" else "removed")

    def find_todo(self, text):
        return self._matching(text)

    def _add(self, text):
        text = " ".join(text.split())[:TODO_MAX_CHARS]
        self.memory.add_todo(text[0].upper() + text[1:])
        return {**self._line("added", t=text), "widget": self.widget(opens=False)}

    def _matching(self, wanted):
        wanted = normalize(wanted)
        words = [word for word in wanted.split() if word not in {"el", "la", "los", "las", "lo", "de", "del", "un", "una", "mi", "mis"}]
        todos = self.memory.todos()
        exact = [todo for todo in todos if normalize(todo["text"]) == wanted]
        return exact or [todo for todo in todos if words and all(word in normalize(todo["text"]) for word in words)]

    def _finish(self, wanted, group, quiet=False):
        found = self._matching(wanted)
        if not found:
            return None if quiet else self._line("not_found")
        if len(found) > 1:
            return self._line("many", x=", ".join(f"«{todo['text']}»" for todo in found[:4]))
        todo = found[0]
        if group == "done":
            self.memory.complete_todo(todo["id"])
        else:
            self.memory.delete_todo(todo["id"])
        return {**self._line(group, t=todo["text"]), "widget": self.widget(opens=False)}

    async def _summary(self):
        data = await self.view()
        parts = []
        coming = [match for match in data["matches"] if match["state"] == "pre"]
        if coming:
            first = coming[0]
            parts.append(f"{first['home']} contra {first['away']}, {'hoy' if first['day'] == data['today'] else 'mañana'} a las {first['time']}.")
        mine = [row for row in data["upcoming"]["anime"] if row["followed"]]
        if mine:
            parts.append(f"Hoy sale {mine[0]['title']}, a las {mine[0]['time']}.")
        count = len(data["todos"])
        parts.append("No tienes pendientes." if not count else "Tienes 1 pendiente." if count == 1 else f"Tienes {count} pendientes.")
        if data["played"]:
            parts.append(f"Ayer jugaste {duration_es(data['played'][0]['seconds'])} a {data['played'][0]['name']}.")
        return {**self._line("today", x=" ".join(parts)), "widget": self.widget()}

    # Vista

    async def view(self):
        now = self.clock()
        today = now.date()
        yesterday = today - datetime.timedelta(days=1)
        return {"today": today.isoformat(), "todos": self.memory.todos(), "matches": await self._matches(today), "race": await self._race(now), "song": await self._song(),
                "played": self.memory.play_totals(yesterday, yesterday), "releases": self._releases(),
                "upcoming": self.upcoming.today_view() if self.upcoming else {"anime": [], "games": [], "deals": []}}

    async def _matches(self, today):
        if self.sports is None or self.sports.client is None:
            return []
        wanted = {today.isoformat(), (today + datetime.timedelta(days=1)).isoformat()}
        rows = {}
        for team in self.sports.favorites():
            try:
                games = await self.sports.client.team_games(team["id"])
            except SportsError:
                continue
            for match in games:
                if match["day"] in wanted:
                    rows[match["id"]] = self.sports._match_row(self._without_spoiler(match))
        return sorted(rows.values(), key=lambda match: match["kickoff"])

    def _without_spoiler(self, match):
        """Hoy se abre solo con el tablero: el marcador de un partido que Sebas no pidió se queda en la pestaña Fixture."""
        if match["state"] == "pre" or self.memory.get_setting(f"sports_score_{match['id']}") is not None:
            return match
        return {**match, "homeScore": None, "awayScore": None, "events": [], "homeForm": "", "awayForm": "", "label": "En juego" if match["state"] == "in" else "Terminó"}

    async def _race(self, now):
        if self.sports is None or self.sports.client is None:
            return None
        try:
            upcoming = self.sports._next_race(await self.sports.client.races(now.year), now)
        except SportsError:
            return None
        if not upcoming:
            return None
        race, session = upcoming
        return {"name": race["name"], "day": session["day"], "time": session["time"]}

    async def _song(self):
        client = self.music.client if self.music else None
        if client is None:
            return None
        try:
            song = await client.song(may_authorize=False)
        except (PearUnavailable, PearDenied):
            return None
        return song_state(song, self.music.media) if song and song.get("title") else None

    def _releases(self):
        if self.releases is None:
            return []
        return [row for row in self.releases.view() if row["days"] is not None and row["days"] >= 0][:UPCOMING_RELEASES]

    def games_view(self):
        return {"stats": self.memory.game_stats(self.clock().date()), "releases": self.releases.view() if self.releases else []}

    def act(self, action, target):
        """Lo no reconocido no hace nada: quien llama vuelve a enviar la vista."""
        if action == "todo_add" and isinstance(target, str) and target.strip():
            text = " ".join(target.split())[:TODO_MAX_CHARS]
            self.memory.add_todo(text[0].upper() + text[1:])
        elif action == "todo_done" and isinstance(target, int):
            self.memory.complete_todo(target)
        elif action == "todo_delete" and isinstance(target, int):
            self.memory.delete_todo(target)
        elif self.releases and action == "release_add" and isinstance(target, str) and target.strip():
            self.releases.follow(target)
        elif self.releases and action == "release_remove" and isinstance(target, str):
            self.releases.remove(target)
