"""Widgets del Rina-chan Board: el código decide los datos y la app los dibuja. Nunca llega HTML de fuera."""
import datetime
import json
import re
from pathlib import Path

from core.commands import duration_es, short_command
from core.game_comments import LineBank
from core.redact import redact
from tools.games import normalize
from tools.media import small_logo
from tools.sports import SportsError

ROOT = Path(__file__).resolve().parents[2]
LEAD = r"^\s*¿?\s*(?:rina[,:]?\s*)?(?:por favor[,\s]+)?"
END = r"\s*[?.!]*\s*$"
BOARD_NAME = r"(?:el\s+)?(?:tablero|rina[- ]?chan\s*board|board)"
OPEN_BOARD = re.compile(LEAD + rf"(?:abre|muestra|ens[eé][nñ]a|ver|pon)(?:me)?\s+{BOARD_NAME}" + END, re.I)
CLOSE_BOARD = re.compile(LEAD + rf"(?:cierra|oculta|quita|esconde)\s+{BOARD_NAME}" + END, re.I)
SPORT_WORDS = re.compile(r"\b(?:partidos?|marcador(?:es)?|resultados?|juegan?|jug[oó]|gan[oó]|cotejos?)\b", re.I)
TEAM_QUESTION = re.compile(
    LEAD + r"(?:c[oó]mo\s+(?:va|van|qued[oó]|quedaron|sali[oó])|cu[aá]ndo\s+juega|contra\s+qui[eé]n\s+juega|a\s+qu[eé]\s+hora\s+juega|qu[eé]\s+tal\s+va|c[oó]mo\s+le\s+fue\s+a)"
    r"\s+(?:el\s+partido\s+(?:de|del)\s+|el\s+|la\s+|al\s+|a\s+|los\s+|las\s+)*(?P<team>[^?]+?)(?:\s+(?:hoy|ayer|ma[nñ]ana))?" + END, re.I)
WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
PERIOD_NAMES = {"hoy": ("今日", "Hoy", "hoy"), "ayer": ("昨日", "Ayer", "ayer"), "manana": ("明日", "Mañana", "mañana"),
                "finde": ("週末", "Este fin de semana", "este fin de semana"), "semana": ("今週", "Esta semana", "esta semana")}
OPENING_JA = "璃奈ちゃんボード、オープン。"
OPENING_ES = "Abriendo Rina-chan Board."


def _period_of(text):
    plain = normalize(text)
    for word, period in (("ayer", "ayer"), ("manana", "manana"), ("fin de semana", "finde"), ("finde", "finde"), ("semana", "semana")):
        if re.search(rf"\b{word}\b", plain):
            return period
    return "hoy"


def period_days(period, today):
    if period == "ayer":
        return [today - datetime.timedelta(days=1)]
    if period == "manana":
        return [today + datetime.timedelta(days=1)]
    if period == "finde":
        saturday = today + datetime.timedelta(days=(5 - today.weekday()) % 7)
        return [day for day in (saturday, saturday + datetime.timedelta(days=1)) if day >= today] if today.weekday() != 6 else [today]
    if period == "semana":
        return [today + datetime.timedelta(days=offset) for offset in range(7 - today.weekday())]
    return [today]


def media_path(media, url):
    return media.register(url) if media else None


def matches_widget(title, subtitle, matches, opens=True, media=None, logo=None, refresh=None):
    rows = [{**match, "homeLogo": media_path(media, small_logo(match.get("homeLogo"))), "awayLogo": media_path(media, small_logo(match.get("awayLogo")))}
            for match in matches]
    return {"type": "matches", "open": opens, "title": title, "subtitle": subtitle, "source": "ESPN", "matches": rows,
            "logo": media_path(media, small_logo(logo)), "refresh": refresh}


def page_image(media, explicit, page):
    """La imagen que indicó la búsqueda o, si no hay, la que declara la propia página."""
    if not media:
        return None
    return media.register(explicit) or media.register_page(page)


def release_widget(game, date_text, note, sources, today, media=None, image=None):
    """Los días restantes los calcula el código: el modelo solo aporta la fecha que encontró."""
    days = None
    try:
        days = (datetime.date.fromisoformat(date_text) - today).days
        date_label = f"{int(date_text[8:10])}/{int(date_text[5:7])}/{date_text[:4]}"
    except (TypeError, ValueError):
        date_label = "Sin fecha confirmada"
    upcoming = days is not None and days >= 0
    return {"type": "release", "open": True, "title": game, "days": days if upcoming else None, "iso": date_text if upcoming else None,
            "released": days is not None and days < 0, "date": date_label, "note": note, "sources": sources, "image": page_image(media, image, sources[0]["url"] if sources else None)}


def news_widget(title, headlines, note, media=None):
    rows = [{**item, "image": page_image(media, item.get("image"), item.get("url"))} for item in headlines]
    return {"type": "news", "open": True, "title": title, "headlines": rows, "note": note}


def answer_widget(title, text, sources):
    return {"type": "answer", "open": True, "title": title, "text": text, "sources": sources}


def song_state(song, media=None, next_title=None):
    return {"title": song.get("title") or "?", "artist": song.get("artist") or "?", "album": song.get("album"),
            "image": media_path(media, song.get("imageSrc")), "duration": song.get("songDuration") or 0,
            "elapsed": song.get("elapsedSeconds") or 0, "paused": bool(song.get("isPaused")), "next": next_title}


def song_widget(song, opens=True, media=None, next_title=None):
    return {"type": "song", "open": opens, **song_state(song, media, next_title)}


def session_widget(game, seconds, today_seconds, stats=None, image=None):
    """Lo de esta partida junto a su historia. La más larga solo se celebra si hay con qué comparar."""
    stats = stats or {}
    days = stats.get("days") or []
    sessions = stats.get("sessions") or 1
    total = stats.get("seconds") or seconds
    return {"type": "session", "open": False, "title": game, "duration": duration_es(seconds), "seconds": round(seconds), "today": duration_es(today_seconds), "days": days, "image": image,
            "week": duration_es(sum(day["seconds"] for day in days[-7:])), "total": duration_es(total), "sessions": sessions, "average": duration_es(total / sessions),
            "longest": duration_es(stats.get("longest") or seconds), "record": sessions > 1 and seconds >= (stats.get("longest") or 0)}


def command_widget(command, exit_code, seconds, tail=None):
    last = (tail or "").strip().split("\n")[-4:]
    return {"type": "command", "open": False, "title": short_command(redact(command)), "ok": exit_code == 0, "code": exit_code,
            "duration": duration_es(seconds), "lines": last if exit_code else []}


def opening_reply(reply):
    """Rina anuncia el tablero con su voz solo cuando se abre, no con cada widget."""
    return {**reply, "ja": OPENING_JA + reply["ja"], "es": f"{OPENING_ES} {reply['es']}"}


def _score_line(match):
    if match["homeScore"] is None:
        return f"{match['home']} vs. {match['away']}, a las {match['time']}."
    return f"{match['home']} {match['homeScore']}-{match['awayScore']} {match['away']}. {match['label']}."


class BoardDirector:
    """Órdenes del tablero y consultas de partidos."""

    def __init__(self, sports=None, seed=None, clock=None, media=None):
        self.sports, self.media = sports, media
        self.lines = LineBank(json.loads((ROOT / "persona" / "avisos_tablero.json").read_text(encoding="utf-8")), seed)
        self.clock = clock or (lambda: datetime.datetime.now().date())
        self.leagues = sports.config["leagues"] if sports else []

    def _line(self, group, **values):
        line = self.lines.pick(group)
        for key, value in values.items():
            line["ja"] = line["ja"].replace(f"{{{key}}}", str(value))
            line["es"] = line["es"].replace(f"{{{key}}}", str(value))
        return line

    def _league_in(self, text):
        plain = f" {normalize(text)} "
        # «la Liga 1» contiene «la liga»: un número detrás indica otra competición.
        found = [(alias, league) for league in self.leagues for alias in league["aliases"]
                 if re.search(rf" {re.escape(normalize(alias))} (?!\d)", plain)]
        return max(found, key=lambda item: len(item[0]))[1] if found else None

    async def respond(self, text):
        if OPEN_BOARD.match(text):
            return self.toggle("open")
        if CLOSE_BOARD.match(text):
            return self.toggle("close")
        if self.sports is None:
            return None
        league = self._league_in(text)
        team = TEAM_QUESTION.match(text)
        if team and not league:
            return await self._team(team["team"].strip(), text)
        if SPORT_WORDS.search(text) and (league or re.search(r"\bpartidos\b.*\b(?:hoy|ayer|ma[nñ]ana|semana|finde)\b", text, re.I)):
            return await self._league(league, text)
        return None

    def toggle(self, action):
        return {**self._line(action), "board_action": action}

    async def matches(self, league_id, text):
        """Para el enrutador: los partidos de una liga, o de todas si no nombró ninguna."""
        if self.sports is None:
            return None
        return await self._league(next((league for league in self.leagues if league["id"] == league_id), None), text)

    async def _league(self, league, text):
        period = _period_of(text)
        today = self.clock()
        ja_period, es_period, es_lower = PERIOD_NAMES[period]
        name = league["name"] if league else "tus ligas"
        leagues = [league] if league else self.leagues
        try:
            matches = await self.sports.matches(leagues, period_days(period, today))
            if not matches and league and period != "ayer":
                return await self._next_matches(league, today, ja_period, es_period)
        except SportsError:
            return self._line("matches_failed")
        if not matches:
            return self._line("matches_none", l=name, p2=es_lower)
        rows = matches[: self.sports.config["max_rows"]]
        live = sum(match["state"] == "in" for match in matches)
        if len(matches) == 1:
            reply = self._line("match_one", x=_score_line(matches[0]))
        elif live:
            reply = self._line("matches_live", n=len(matches), v=live, l=name)
        else:
            reply = self._line("matches", n=len(matches), l=name, p=ja_period, P=es_period, p2=es_lower)
        return {**reply, "widget": self._matches_widget(league["name"] if league else "Partidos", es_period, rows, league, period_days(period, today))}

    def _matches_widget(self, title, subtitle, rows, league, days, team=None):
        logo = self.sports.league_logos.get(league["id"]) if league else None
        refresh = {"league": league["id"] if league else None, "days": [day.isoformat() for day in days], "team": team, "title": title, "subtitle": subtitle}
        return matches_widget(title, subtitle, rows, media=self.media, logo=logo, refresh=refresh)

    async def refresh(self, spec):
        """Vuelve a consultar un widget abierto, sin voz. Devuelve None si no se pudo: se conserva lo que había."""
        try:
            leagues = [league for league in self.leagues if not spec.get("league") or league["id"] == spec["league"]]
            days = [datetime.date.fromisoformat(day) for day in spec["days"]][:self.sports.config["lookahead_days"] + 1]
            matches = await self.sports.matches(leagues, days)
        except (SportsError, KeyError, TypeError, ValueError, AttributeError):
            return None
        team = spec.get("team")
        if team:
            wanted = normalize(team)
            matches = [m for m in matches if wanted in normalize(m["home"]) or wanted in normalize(m["away"])]
        league = next((league for league in self.leagues if league["id"] == spec.get("league")), None)
        return self._matches_widget(spec.get("title", ""), spec.get("subtitle", ""), matches[: self.sports.config["max_rows"]], league, days, team)

    async def _next_matches(self, league, today, ja_period, es_period):
        for offset in range(1, self.sports.config["lookahead_days"] + 1):
            day = today + datetime.timedelta(days=offset)
            matches = await self.sports.matches([league], [day])
            if matches:
                label = f"{WEEKDAYS[day.weekday()]} {day.day}"
                reply = self._line("matches_next", p=ja_period, P=es_period, l=league["name"], d=label)
                return {**reply, "widget": self._matches_widget(league["name"], f"Próximos: {label}", matches[: self.sports.config["max_rows"]], league, [day])}
        return self._line("matches_none", l=league["name"], p2="en los próximos días")

    async def _team(self, team, text):
        """«¿Cómo va el proyecto?» también llega aquí: si ningún equipo coincide, sigue el modelo como si nada."""
        wanted = normalize(team)
        if len(wanted) < 3:
            return None
        today = self.clock()
        future = "juega" in normalize(text)
        offsets = range(0, self.sports.config["lookahead_days"] + 1) if future else (-1, 0)
        days = [today + datetime.timedelta(days=offset) for offset in offsets]
        try:
            matches = await self.sports.matches(self.leagues, days)
        except SportsError:
            return None
        found = [m for m in matches if wanted in normalize(m["home"]) or wanted in normalize(m["away"])]
        if not found:
            return None
        if future:
            found = [m for m in found if m["state"] != "post"] or found
        match = found[0] if future else found[-1]
        return {**self._line("match_one", x=_score_line(match)), "widget": self._matches_widget(match["league"], team.title(), found[:6], None, days, team)}
