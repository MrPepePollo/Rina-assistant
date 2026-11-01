"""Deportes de Sebas: tablas, líderes, calendarios, sus equipos y los avisos de sus partidos. Los datos y las fechas los da el código."""
import asyncio
import datetime
import json
import logging
import re
import time
from pathlib import Path

from claude.cli import ClaudeError
from core.game_comments import LineBank
from core.widgets import media_path, page_image
from tools.games import normalize
from tools.media import small_logo
from tools.sports import SportsError

ROOT = Path(__file__).resolve().parents[2]
LOG = logging.getLogger("rina.sports")
LEAD = r"^(?:rina )?(?:por favor )?"
MAX_QUESTION_WORDS = 10
HUB = re.compile(LEAD + r"(?:abre|muestra|ensena|ver|pon)(?:me)? (?:los |mis )?deportes$")
TABLE_WORDS = re.compile(r"\b(?:tabla|clasificacion|posiciones|como (?:va|van|esta|anda)|quien (?:va primero|lidera|va ganando|manda))\b")
NOT_TABLE = re.compile(r"\b(?:partidos?|marcador(?:es)?|resultados?)\b")
LEADER_WORDS = re.compile(r"\b(?:goleador(?:es)?|pichichi|asistente|asistentes|asistidor(?:es)?|asistencias|anotador(?:es)?|rebotes|lideres|maximo reboteador)\b")
ASSIST_WORDS = re.compile(r"\b(?:asistente|asistentes|asistidor(?:es)?|asistencias)\b")
REBOUND_WORDS = re.compile(r"\b(?:rebotes|maximo reboteador)\b")
RACE_CALENDAR = re.compile(r"\b(?:calendario|proxima carrera|proximo (?:gran premio|gp)|cuando (?:es|hay) (?:la |una )?carrera|cuando corren?)\b")
RACE_WORDS = re.compile(r"\b(?:gran premio|proxima carrera|proximo gp|campeonato de pilotos|clasificacion de pilotos|clasificacion de constructores|campeonato de constructores)\b")
LEAGUE_FIXTURE = re.compile(r"\b(?:fixture|calendario|proximos partidos)\b")
MY_TEAMS = r"(?:mi equipo|mis equipos)"
SHOW_TEAMS = re.compile(LEAD + rf"(?:(?:abre|muestra|ensena|ver)(?:me)? )?{MY_TEAMS}$")
MY_FIXTURE = re.compile(rf"\b(?:cuando juegan? {MY_TEAMS}|(?:fixture|calendario|proximos? partidos?) de {MY_TEAMS})\b")
MY_NEWS = re.compile(rf"\bnoticias de {MY_TEAMS}\b")
TEAM_FIXTURE = re.compile(LEAD + r"(?:cuando juegan? |(?:fixture|calendario|proximos? partidos?) (?:de |del )?)(?:el |la |al |los |las )?(?P<team>.+)$")
ADD_TEAM = re.compile(LEAD + r"(?:mi (?:otro )?equipo (?:favorito )?es (?:el |la )?(?P<a>.+)|(?:agrega|anade|suma)(?: a)? (?:el |la )?(?P<b>.+?) (?:a|en) mis equipos|sigo a (?:el |la )?(?P<c>.+))$")
REMOVE_TEAM = re.compile(LEAD + r"(?:(?:quita|saca|borra|elimina)(?: a)? (?:el |la )?(?P<a>.+?) de mis equipos|ya no sigo a (?:el |la )?(?P<b>.+))$")
FOLLOW_LEAD = LEAD + r"(?:(?:y ahora|y|ahora|tambien) )?"
FOLLOW_TAB = re.compile(FOLLOW_LEAD + r"(?:(?:la|el|los|las) )?(?P<tab>tabla|clasificacion|posiciones|partidos|fixture|calendario|noticias|lideres)$")
ONLY_NAME = re.compile(FOLLOW_LEAD + r"(?:(?:de|del|en|para) )?(?:(?:la|el|los|las) )?(?P<name>.+)$")
FOLLOW_MINUTES = 10
TAB_WORDS = {"tabla": "table", "clasificacion": "table", "posiciones": "table", "partidos": "matches", "fixture": "matches", "calendario": "matches", "noticias": "news", "lideres": "leaders"}
ROUTER_TABS = {"tabla": "table", "lideres": "leaders", "partidos": "matches", "noticias": "news"}
GOALS_OFF = re.compile(LEAD + r"(?:no me (?:avises|digas)(?: de| los)? goles|sin (?:avisos de )?goles|desactiva (?:los )?(?:avisos de )?goles)$")
GOALS_ON = re.compile(LEAD + r"(?:avisame (?:de )?(?:los )?goles|activa (?:los )?(?:avisos de )?goles)$")
GOALS_KEY = "sports_goal_alerts"
MATCH_HOURS = 3
YES = re.compile(LEAD + r"(?:si|si por favor|ok|okay|claro|dale|va|dime|cuentame|por favor|quiero|si quiero)$")
FAVORITES_KEY = "sports_favorites"
MINE = "mine"
FIXTURE_ROWS = 5
RESULT_ROWS = 3
SPOKEN_SESSIONS = {"Qual": ("予選", "la clasificación"), "Race": ("決勝", "la carrera")}
GENERIC_TEAM_JA = "応援してるチーム"
WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
CANCELLED = {"Aplazado", "Cancelado"}


def _spoken_hour(moment):
    return f"{moment.hour}時" + (f"{moment.minute}分" if moment.minute else "")


def _spoken_day(day, today):
    delta = (day - today).days
    if delta in (0, 1, 2):
        return ("今日", "明日", "明後日")[delta], ("hoy", "mañana", "pasado mañana")[delta]
    return f"{delta}日後", f"el {WEEKDAYS[day.weekday()]} {day.day}"


def score_line(match):
    return f"{match['home']} {match['homeScore']}-{match['awayScore']} {match['away']}, {match['label'].lower()}." if match["homeScore"] is not None else f"{match['home']} contra {match['away']}."


class SportsDirector:
    def __init__(self, memory, client=None, media=None, delegate=None, seed=None, clock=None):
        self.memory, self.client, self.media, self.delegate = memory, client, media, delegate
        self.lines = LineBank(json.loads((ROOT / "persona" / "avisos_deportes.json").read_text(encoding="utf-8")), seed)
        self.clock = clock or (lambda: datetime.datetime.now().astimezone())
        self.notices, self.initiative, self.relay = None, None, None
        self.offer = None
        self.last_league = None
        self.last_tab, self.last_at = None, None
        self.news_jobs = {}

    def _remember(self, league_id, tab):
        """Para entender «¿y la NBA?»: lo último que se pidió o se está mirando."""
        self.last_league, self.last_tab, self.last_at = league_id, tab, self.clock()

    def _recent(self):
        return self.last_at is not None and (self.clock() - self.last_at).total_seconds() < FOLLOW_MINUTES * 60

    # Datos de configuración

    @property
    def config(self):
        return self.client.config

    @property
    def leagues(self):
        return [*self.config["leagues"], *self.config["racing"]] if self.client else []

    def _league(self, league_id):
        return next((league for league in self.leagues if league["id"] == league_id), None)

    def _league_in(self, plain):
        found = [(alias, league) for league in self.leagues for alias in league["aliases"] if re.search(rf"(?:^| ){re.escape(normalize(alias))}(?: (?!\d)|$)", plain)]
        return max(found, key=lambda item: len(item[0]))[1] if found else None

    # Mis equipos

    def favorites(self):
        saved = self.memory.get_setting(FAVORITES_KEY)
        if saved:
            return json.loads(saved)
        return list(self.config["favorites"]) if self.client else []

    def _save_favorites(self, teams):
        self.memory.set_setting(FAVORITES_KEY, json.dumps(teams, ensure_ascii=False))

    def _favorite_named(self, name):
        wanted = normalize(name)
        return next((team for team in self.favorites() if wanted and (wanted in normalize(team["name"]) or wanted == normalize(team.get("short", "")))), None)

    def _ja_name(self, team):
        return self.config["katakana"].get(team["id"], GENERIC_TEAM_JA)

    async def search_teams(self, text):
        """Equipos de las ligas de fútbol configuradas. Las que fallen no impiden encontrar en las demás."""
        wanted = normalize(text)
        if len(wanted) < 3:
            return []
        soccer = [league for league in self.config["leagues"] if league.get("sport", "soccer") == "soccer"]
        pages = await asyncio.gather(*(self.client.league_teams(league) for league in soccer), return_exceptions=True)
        found = {}
        for page in pages:
            if isinstance(page, list):
                for team in page:
                    if wanted in normalize(team["name"]) or wanted in normalize(team["short"]):
                        found.setdefault(team["id"], team)
        return list(found.values())

    async def act(self, action, team_id):
        """Solo acepta identificadores que ESPN acaba de devolver: la app no decide qué se guarda."""
        if action == "remove":
            self._save_favorites([team for team in self.favorites() if team["id"] != team_id])
        elif action == "add" and isinstance(team_id, str):
            known = [team for league in self.config["leagues"] if league.get("sport", "soccer") == "soccer" for team in await self._teams_or_empty(league)]
            team = next((item for item in known if item["id"] == team_id), None)
            if team and all(item["id"] != team_id for item in self.favorites()):
                self._save_favorites([*self.favorites(), team])

    async def _teams_or_empty(self, league):
        try:
            return await self.client.league_teams(league)
        except SportsError:
            return []

    # Órdenes

    def _widget(self, league, tab, opens=True):
        return {"type": "sports", "open": opens, "title": "Deportes", "league": league, "tab": tab}

    def _line(self, group, **values):
        line = self.lines.pick(group)
        for key, value in values.items():
            line["ja"] = line["ja"].replace(f"{{{key}}}", str(value))
            line["es"] = line["es"].replace(f"{{{key}}}", str(value))
        return line

    async def respond(self, text):
        """Devuelve la frase con su widget, o None si no es una orden de deportes."""
        offer, self.offer = self.offer, None
        if self.client is None:
            return None
        plain = normalize(text)
        if offer and YES.match(plain):
            return await self._tell_scores(offer)
        if GOALS_OFF.match(plain):
            self.memory.set_setting(GOALS_KEY, "off")
            return self._line("goals_off")
        if GOALS_ON.match(plain):
            self.memory.set_setting(GOALS_KEY, "on")
            return self._line("goals_on")
        if len(plain.split()) > MAX_QUESTION_WORDS:
            return None
        if HUB.match(plain):
            return {**self._line("open_hub"), "widget": self._widget(MINE, "fixture")}
        if MY_NEWS.search(plain):
            return {**self._line("news"), "widget": self._widget(MINE, "news")}
        if MY_FIXTURE.search(plain) or SHOW_TEAMS.match(plain):
            return await self._my_fixture()
        if match := REMOVE_TEAM.match(plain):
            return self._remove_team(match["a"] or match["b"])
        if match := ADD_TEAM.match(plain):
            return await self._add_team(match["a"] or match["b"] or match["c"])
        league = self._league_in(plain)
        if league and self._only_names(plain, league):
            return await self._same_view(league, self.last_tab if self._recent() else "table")
        if not league and self._recent() and self.last_league != MINE and (follow := FOLLOW_TAB.match(plain)):
            return await self._same_view(self._league(self.last_league), TAB_WORDS[follow["tab"]])
        if (league and league.get("sport") == "racing") or RACE_WORDS.search(plain):
            return await self._racing(plain)
        if LEADER_WORDS.search(plain):
            return await self._leaders(league or self._league(self.last_league), plain)
        if league:
            if LEAGUE_FIXTURE.search(plain):
                self._remember(league["id"], "matches")
                return {**self._line("open_hub"), "widget": self._widget(league["id"], "matches")}
            if TABLE_WORDS.search(plain) and not NOT_TABLE.search(plain):
                return await self._table(league)
            return None
        if match := TEAM_FIXTURE.match(plain):
            team = self._favorite_named(match["team"])
            if team:
                return await self._my_fixture(team)
        return None

    async def perform(self, view, league_id=None):
        """Lo que pide el enrutador, con una vista y una liga de lista cerrada."""
        if self.client is None:
            return None
        if view == "mis_equipos":
            return await self._my_fixture()
        if view == "noticias" and league_id is None:
            return {**self._line("news"), "widget": self._widget(MINE, "news")}
        league = self._league(league_id)
        return await self._same_view(league, ROUTER_TABS[view]) if league else None

    @staticmethod
    def _only_names(plain, league):
        match = ONLY_NAME.match(plain)
        return bool(match) and match["name"] in {normalize(alias) for alias in league["aliases"]}

    async def _same_view(self, league, tab):
        """Sin más datos en la frase, se muestra lo mismo que antes pero de otra liga."""
        if league.get("sport") == "racing":
            return await self._racing("calendario" if tab in ("calendar", "matches") else "")
        if tab == "leaders":
            return await self._leaders(league, "")
        tab = "matches" if tab == "calendar" else tab  # El calendario de la F1 equivale a los partidos de una liga.
        if tab in ("matches", "news"):
            self._remember(league["id"], tab)
            return {**self._line("open_hub"), "widget": self._widget(league["id"], tab)}
        return await self._table(league)

    async def _table(self, league):
        self._remember(league["id"], "table")
        try:
            groups = await self.client.standings(league)
        except SportsError:
            return self._line("failed")
        return {**self._line("table", x=self._table_summary(league, groups)), "widget": self._widget(league["id"], "table")}

    def _table_summary(self, league, groups):
        if not groups:
            return f"{league['name']} no tiene tabla ahora mismo."
        if len(groups) > 1:
            leaders = [group for group in groups if group["rows"]][:2]
            return " ".join(f"{group['name']}: {group['rows'][0]['name']}." for group in leaders)
        rows = groups[0]["rows"]
        first = rows[0]
        points = first["cells"][-1]
        summary = f"Manda {first['name']} con {points} puntos." if league.get("sport", "soccer") == "soccer" else f"Va primero {first['name']}."
        ids = {team["id"] for team in self.favorites()}
        mine = next((row for row in rows[1:] if row["id"] in ids), None)
        return f"{summary} {mine['name']} va {mine['rank']}.º con {mine['cells'][-1]}." if mine else summary

    async def _leaders(self, league, plain):
        if league is None:
            return self._line("ask_league")
        self._remember(league["id"], "leaders")
        try:
            categories = await self.client.leaders(league)
        except SportsError:
            return self._line("failed")
        if not categories:
            return self._line("failed")
        wanted = 1 if ASSIST_WORDS.search(plain) else 0
        if league.get("sport") == "basketball":
            wanted = 2 if ASSIST_WORDS.search(plain) else 1 if REBOUND_WORDS.search(plain) else 0
        category = categories[min(wanted, len(categories) - 1)]
        top = category["rows"][0]
        return {**self._line("leaders", x=f"{category['name']}: {top['name']}, con {top['value']}."), "widget": self._widget(league["id"], "leaders")}

    async def _racing(self, plain):
        self._remember("f1", "calendar" if RACE_CALENDAR.search(plain) else "table")
        league = self._league("f1")
        if not RACE_CALENDAR.search(plain):
            try:
                groups = await self.client.standings(league)
            except SportsError:
                return self._line("failed")
            drivers = groups[0]["rows"][0] if groups and groups[0]["rows"] else None
            summary = f"Lidera {drivers['name']} con {drivers['cells'][0]} puntos." if drivers else "Todavía no hay clasificación."
            return {**self._line("table", x=summary), "widget": self._widget("f1", "table")}
        now = self.clock()
        try:
            races = await self.client.races(now.year)
        except SportsError:
            return self._line("failed")
        upcoming = self._next_race(races, now)
        if not upcoming:
            return {**self._line("calendar_empty"), "widget": self._widget("f1", "calendar")}
        race, session = upcoming
        ja_day, es_day = _spoken_day(datetime.date.fromisoformat(session["day"]), now.date())
        return {**self._line("calendar", d=ja_day, n=race["name"], w=es_day, c=session["time"]), "widget": self._widget("f1", "calendar")}

    def _next_race(self, races, now):
        for race in races:
            session = next((item for item in race["sessions"] if item["kind"] == "Race" and datetime.datetime.fromisoformat(item["iso"]) > now), None)
            if session:
                return race, session
        return None

    async def _my_fixture(self, only=None):
        teams = [only] if only else self.favorites()
        games = await self._upcoming(teams)
        if games is None:
            return self._line("failed")
        if not games:
            return {**self._line("no_games"), "widget": self._widget(MINE, "fixture")}
        match, team = games[0]
        _, day = _spoken_day(datetime.date.fromisoformat(match["day"]), self.clock().date())
        rival = match["away"] if match["homeId"] == team["id"] else match["home"]
        return {**self._line("fixture", x=f"{team.get('short') or team['name']} juega {day} contra {rival}, a las {match['time']}."), "widget": self._widget(MINE, "fixture")}

    async def _upcoming(self, teams):
        """Próximos partidos de todos, del más cercano al más lejano. None si no se pudo consultar ninguno."""
        pages = await asyncio.gather(*(self.client.team_games(team["id"]) for team in teams), return_exceptions=True)
        if pages and all(isinstance(page, Exception) for page in pages):
            return None
        games = [(match, team) for team, page in zip(teams, pages) if isinstance(page, list) for match in page if match["state"] == "pre" and match["label"] not in CANCELLED]
        return sorted(games, key=lambda item: item[0]["kickoff"])

    async def _add_team(self, name):
        try:
            found = await self.search_teams(name)
        except SportsError:
            return self._line("failed")
        # Solo el nombre completo resuelve una duda: «Sporting» es a la vez el corto de uno y parte de otro.
        found = [team for team in found if normalize(team["name"]) == normalize(name)] or found
        if not found:
            return self._line("team_none")
        if len(found) > 1:
            return {**self._line("team_many", x=", ".join(team["name"] for team in found[:5])), "widget": self._widget(MINE, "teams")}
        team = found[0]
        if all(item["id"] != team["id"] for item in self.favorites()):
            self._save_favorites([*self.favorites(), team])
        return {**self._line("team_added", n=team["name"]), "widget": self._widget(MINE, "teams")}

    def _remove_team(self, name):
        team = self._favorite_named(name)
        if not team:
            return self._line("team_none")
        self._save_favorites([item for item in self.favorites() if item["id"] != team["id"]])
        return {**self._line("team_removed", n=team["name"]), "widget": self._widget(MINE, "teams")}

    async def _tell_scores(self, offer):
        """Se vuelve a consultar: desde la pregunta pudo cambiar el marcador."""
        lines = []
        for team_id, match_id in offer:
            try:
                games = await self.client.team_games(team_id)
            except SportsError:
                return self._line("failed")
            match = next((game for game in games if game["id"] == match_id), None)
            if match:
                lines.append(score_line(match))
                self._follow_goals(match)  # Ya quiere saberlo: desde aquí sí se avisan los goles.
        if not lines:
            return self._line("failed")
        return {**self._line("score", x=" ".join(lines)), "widget": self._widget(MINE, "fixture")}

    # Avisos

    def _told(self, key):
        return self.memory.get_setting(f"sports_told_{key}") is not None

    def _mark(self, key, now):
        self.memory.set_setting(f"sports_told_{key}", now.isoformat(timespec="seconds"))

    def _match_values(self, match, team):
        mine_at_home = match["homeId"] == team["id"]
        moment = datetime.datetime.fromisoformat(match["kickoff"])
        return {"t": self._ja_name(team), "n": team.get("short") or team["name"], "r": match["away"] if mine_at_home else match["home"],
                "h": _spoken_hour(moment), "c": match["time"], "l": f", por {match['league']}" if match["league"] else ""}

    def _due_for_match(self, match, team, now):
        """Hoy o mañana, nunca antes. Devuelve (claves que marcar, grupo de frase, oferta) o None."""
        if match["label"] in CANCELLED:
            return None
        day = datetime.date.fromisoformat(match["day"])
        today = now.date()
        kickoff = datetime.datetime.fromisoformat(match["kickoff"])
        key = match["id"]
        if day == today + datetime.timedelta(days=1):
            return None if match["state"] != "pre" or self._told(f"{key}_eve") else ([f"{key}_eve"], "tomorrow", None)
        if day != today:
            return None
        started = match["state"] != "pre" or kickoff <= now
        soon = not started and (kickoff - now).total_seconds() <= self.config["reminder_minutes"] * 60
        if not self._told(f"{key}_day"):
            if match["state"] == "post":
                return [f"{key}_day", f"{key}_soon"], "finished", (team["id"], key)
            if started:
                return [f"{key}_day", f"{key}_soon"], "live", (team["id"], key)
            # Si ya falta poco, este aviso hace también de recordatorio.
            return [f"{key}_day", *([f"{key}_soon"] if soon else [])], "today", None
        if soon and not self._told(f"{key}_soon"):
            return [f"{key}_soon"], "reminder", None
        return None

    def _due_races(self, races, now):
        """Solo clasificación y carrera: avisar de cada práctica sería demasiado."""
        due = []
        today = now.date()
        for race in races:
            for session in race["sessions"]:
                spoken = SPOKEN_SESSIONS.get(session["kind"])
                if not spoken or session["state"] != "pre":
                    continue
                day = datetime.date.fromisoformat(session["day"])
                moment = datetime.datetime.fromisoformat(session["iso"])
                if moment <= now:
                    continue
                if day == today and not self._told(f"{session['id']}_day"):
                    due.append(([f"{session['id']}_day"], "race_today", race, session, spoken, moment))
                elif day == today + datetime.timedelta(days=1) and not self._told(f"{session['id']}_eve"):
                    due.append(([f"{session['id']}_eve"], "race_tomorrow", race, session, spoken, moment))
        return due

    async def tick(self, now=None):
        """Se llama cada minuto. Decide con lo que ESPN acaba de decir y habla solo tras el saludo del día, una vez por partido."""
        if self.client is None or self.notices is None or self.initiative is None:
            return None
        now = now or self.clock()
        # De madrugada no se avisa; el saludo marca el inicio del día de Sebas.
        if now.hour < 5 or self.memory.get_setting("initiative_greeted") != now.date().isoformat():
            return None
        due = [*await self._goal_alerts(now), *await self._collect_due(now)]
        if not due:
            return None
        if not await asyncio.to_thread(self.initiative.present, now.replace(tzinfo=None)):
            return await self._relay_goals(due, now)
        return self._announce(due, now)

    async def _relay_goals(self, due, now):
        """Sebas no está: los goles pueden ir al celular. Lo que no salga, y todo lo demás, espera a que vuelva."""
        goals = [item for item in due if item.get("score")]
        if self.relay is None or not goals or not await self.relay.relay_goals(" ".join(item["line"]["es"] for item in goals)):
            return None
        for item in goals:
            self._settle(item, now)
        return None

    def _settle(self, item, now):
        for key in item["keys"]:
            self._mark(key, now)
        if item.get("score"):
            self.memory.set_setting(*item["score"])

    async def _collect_due(self, now):
        due, seen = [], set()
        for team in self.favorites():
            try:
                games = await self.client.team_games(team["id"])
            except SportsError as exc:
                LOG.warning("Calendario de %s: %s", team["id"], exc.__class__.__name__)  # Se reintenta en la próxima comprobación.
                continue
            for match in games:
                if match["id"] in seen:
                    continue
                found = self._due_for_match(match, team, now)
                if found:
                    seen.add(match["id"])
                    keys, group, offer = found
                    minutes = max(1, round((datetime.datetime.fromisoformat(match["kickoff"]) - now).total_seconds() / 60))
                    due.append({"keys": keys, "group": group, "line": self._line(group, m=minutes, **self._match_values(match, team)), "offer": offer, "match": match})
        try:
            for keys, group, race, session, spoken, moment in self._due_races(await self.client.races(now.year), now):
                due.append({"keys": keys, "line": self._line(group, s=spoken[0], e=spoken[1], n=race["name"], h=_spoken_hour(moment), c=session["time"]), "offer": None, "match": None})
        except SportsError as exc:
            LOG.warning("Calendario de F1: %s", exc.__class__.__name__)
        return due

    def _follow_goals(self, match):
        self.memory.set_setting(f"sports_score_{match['id']}", f"{match['homeScore'] or 0}-{match['awayScore'] or 0}")

    def _goal_line(self, match, team, before, values):
        home, away = int(match["homeScore"] or 0), int(match["awayScore"] or 0)
        old_home, old_away = (int(part) for part in before.split("-"))
        score = f"{match['home']} {home}-{away} {match['away']}"
        names = {**values, "x": score}
        mine_at_home = match["homeId"] == team["id"]
        mine, rival = (home - old_home, away - old_away) if mine_at_home else (away - old_away, home - old_home)
        if match["state"] == "post":
            return self._line("final", **names)
        if mine + rival != 1 or min(mine, rival) < 0:
            return self._line("score_changed", **names)  # Varios a la vez, o el VAR anuló uno.
        scorer = next((event["player"] for event in reversed(match["events"]) if event["kind"] != "red" and event["player"]), "")
        return self._line("goal" if mine else "goal_against", p=f", {scorer}" if scorer else "", **names)

    async def _goal_alerts(self, now):
        """Solo si Sebas ya sabe del partido: al que abre con el partido empezado y no pidió el marcador no se le destripa."""
        if self.memory.get_setting(GOALS_KEY) == "off":
            return []
        due = []
        for team in self.favorites():
            try:
                games = await self.client.team_games(team["id"])
            except SportsError:
                continue
            for match in games:
                kickoff = datetime.datetime.fromisoformat(match["kickoff"])
                key = f"sports_score_{match['id']}"
                before = self.memory.get_setting(key)
                if before is None or self._told(f"{match['id']}_final") or not kickoff <= now <= kickoff + datetime.timedelta(hours=MATCH_HOURS):
                    continue
                try:
                    live = await self.client.live_match(match)
                except SportsError:
                    continue
                if not live or live["state"] == "pre":
                    continue
                score = f"{live['homeScore'] or 0}-{live['awayScore'] or 0}"
                if score == before and live["state"] != "post":
                    continue
                keys = [f"{match['id']}_final"] if live["state"] == "post" else []
                due.append({"keys": keys, "score": (key, score), "line": self._goal_line(live, team, before, self._match_values(live, team)), "offer": None, "match": live})
        return due

    def _announce(self, due, now):
        for item in due:
            self._settle(item, now)
            # Avisado antes de empezar: ya sabe del partido, así que sus goles se pueden decir.
            match = item.get("match")
            if match and match["state"] == "pre" and item.get("group") in ("today", "reminder"):
                self.memory.set_setting(f"sports_score_{match['id']}", "0-0")
        first = due[0]["line"]
        reply = {"expression": first["expression"], "ja": "".join(item["line"]["ja"] for item in due), "es": " ".join(item["line"]["es"] for item in due),
                 "plain": True, "widget": self._widget(MINE, "fixture", opens=False)}
        offers = [item["offer"] for item in due if item["offer"]]
        if offers:
            self.offer = offers
        self.memory.set_setting("initiative_last", now.replace(tzinfo=None).isoformat(timespec="seconds"))
        self.notices.put_nowait({"say": reply, "initiative": True, "queued_at": time.monotonic()})
        return reply

    # Datos de los widgets

    def _leagues_view(self):
        return [{"id": MINE, "name": "Mis equipos", "sport": MINE}, *({"id": league["id"], "name": league["name"], "sport": league.get("sport", "soccer")} for league in self.leagues)]

    def _logo(self, url):
        return media_path(self.media, small_logo(url))

    def _match_row(self, match):
        return {**match, "homeLogo": self._logo(match.get("homeLogo")), "awayLogo": self._logo(match.get("awayLogo"))}

    async def view(self, league_id, tab, query=None, force=False):
        """Los datos de una pestaña. Un fallo de red se informa en la pestaña, sin cerrar nada."""
        base = {"leagues": self._leagues_view(), "league": league_id, "tab": tab}
        if self.client is None:
            return {**base, "error": True}
        try:
            if league_id == MINE:
                return {**base, **await self._mine_view(tab, query, force)}
            league = self._league(league_id)
            if league is None:
                return {**base, "error": True}
            self._remember(league_id, tab)
            base["title"] = league["name"]
            base["logo"] = self._logo(self.client.league_logos.get(league_id))
            if tab == "table":
                return {**base, "groups": self._table_view(await self.client.standings(league)), "note": league.get("table_note")}
            if tab == "leaders":
                return {**base, "categories": [{"name": item["name"], "rows": [{**row, "logo": self._logo(row["logo"])} for row in item["rows"]]} for item in await self.client.leaders(league)]}
            if tab == "matches":
                return {**base, "matches": await self._league_matches(league)}
            if tab == "calendar":
                return {**base, **self._calendar_view(await self.client.races(self.clock().year))}
            if tab == "news":
                return {**base, **await self.news(league["name"], force)}
        except SportsError as exc:
            LOG.warning("Pestaña %s de %s: %s", tab, league_id, exc.__class__.__name__)
            return {**base, "error": True}
        return {**base, "error": True}

    def _table_view(self, groups):
        ids = {team["id"] for team in self.favorites()}
        return [{**group, "rows": [{**row, "logo": self._logo(row["logo"]), "favorite": row["id"] in ids} for row in group["rows"]]} for group in groups]

    async def _league_matches(self, league):
        today = self.clock().date()
        ahead = self.config["tab_days_ahead"].get(league.get("sport", "soccer"), 7)
        days = [today + datetime.timedelta(days=offset) for offset in range(-1, ahead + 1)]
        matches = await self.client.tab_matches(league, days)
        return [self._match_row(match) for match in matches[: self.config["tab_max_rows"]]]

    def _calendar_view(self, races):
        now = self.clock()
        upcoming = self._next_race(races, now)
        finished = [race for race in races if race["podium"]]
        rows = [{"id": race["id"], "name": race["name"], "place": race["place"], "day": race["sessions"][-1]["day"] if race["sessions"] else None, "done": bool(race["podium"]), "podium": race["podium"]} for race in races]
        return {"next": {**upcoming[0], "raceIso": upcoming[1]["iso"]} if upcoming else None, "last": finished[-1] if finished else None, "races": rows}

    async def _mine_view(self, tab, query, force):
        teams = self.favorites()
        view = {"title": "Mis equipos", "teams": [{**team, "logo": self._logo(team.get("logo"))} for team in teams]}
        if tab == "fixture":
            return {**view, "fixtures": await self._fixtures(teams)}
        if tab == "news":
            team = next((item for item in teams if item["id"] == query), teams[0] if teams else None)
            if not team:
                return {**view, "selected": None, "headlines": [], "note": ""}
            league = self._league(team.get("league"))
            topic = f"{team['name']}, equipo de {league['name']}" if league else team["name"]
            return {**view, "selected": team["id"], **await self.news(topic, force)}
        if tab == "teams":
            found = await self.search_teams(query) if isinstance(query, str) and query.strip() else []
            ids = {team["id"] for team in teams}
            return {**view, "results": [{**team, "logo": self._logo(team.get("logo"))} for team in found[:8] if team["id"] not in ids], "query": query or ""}
        return {**view, "error": True}

    async def _fixtures(self, teams):
        pages = await asyncio.gather(*(self.client.team_games(team["id"]) for team in teams), return_exceptions=True)
        rows = []
        for team, page in zip(teams, pages):
            if isinstance(page, Exception):
                rows.append({"id": team["id"], "name": team["name"], "error": True, "next": [], "last": []})
                continue
            coming = [match for match in page if match["state"] != "post"][:FIXTURE_ROWS]
            played = [match for match in page if match["state"] == "post"][-RESULT_ROWS:]
            rows.append({"id": team["id"], "name": team["name"], "next": [self._match_row(match) for match in coming], "last": [self._match_row(match) for match in reversed(played)]})
        return rows

    async def news(self, topic, force=False):
        """Noticias con el modelo más capaz, sin voz. Se guardan unas horas: cada búsqueda gasta cuota de Claude."""
        if self.delegate is None or self.delegate.claude is None:
            return {"headlines": [], "note": "", "error": True}
        key = f"sports_news_{normalize(topic)}"
        saved = self.memory.get_setting(key)
        cached = json.loads(saved) if saved else None
        fresh = cached and time.time() - cached["at"] < self.config["news_hours"] * 3600
        if fresh and not force:
            return self._news_view(cached)
        job = self.news_jobs.get(key)
        if job is None:  # Dos pestañas no lanzan dos búsquedas.
            job = asyncio.ensure_future(self.delegate.news_search(topic))
            self.news_jobs[key] = job
            job.add_done_callback(lambda _: self.news_jobs.pop(key, None))
        try:
            headlines, note = await asyncio.shield(job)
        except ClaudeError as exc:
            LOG.warning("Noticias: %s", exc)
            return {**self._news_view(cached), "stale": True} if cached else {"headlines": [], "note": "", "error": True}
        entry = {"at": time.time(), "headlines": headlines, "note": note}
        self.memory.set_setting(key, json.dumps(entry, ensure_ascii=False))
        return self._news_view(entry)

    def _news_view(self, entry):
        rows = [{**item, "image": page_image(self.media, item.get("image"), item.get("url"))} for item in entry["headlines"]]
        return {"headlines": rows, "note": entry["note"], "searchedAt": entry["at"]}
