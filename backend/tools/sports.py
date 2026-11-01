"""Fútbol, NBA y F1 desde la API pública de ESPN. No lleva datos de Sebas: solo liga, equipo y fecha."""
import asyncio
import datetime
import json
import re
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
TIMEOUT_S = 8
MAX_PARALLEL = 8
STANDINGS_TTL_S = 900
LEADERS_TTL_S = 1800
GAMES_TTL_S = 900
LIVE_TTL_S = 30
TEAMS_TTL_S = 86400
LEADER_ROWS = 10
COLUMNS = {
    "soccer": [("PJ", "gamesPlayed"), ("G", "wins"), ("E", "ties"), ("P", "losses"), ("DG", "pointDifferential"), ("Pts", "points")],
    "basketball": [("G", "wins"), ("P", "losses"), ("%", "winPercent"), ("Dif.", "gamesBehind"), ("Racha", "streak")],
    "racing": [("Pts", "championshipPts")],
    "constructors": [("Pts", "points")],
}
GROUP_NAMES = {"Eastern Conference": "Conferencia Este", "Western Conference": "Conferencia Oeste", "Driver Standings": "Pilotos",
               "Constructor Standings": "Constructores", "League Phase": "Fase de liga"}
ZONE_NAMES = {"Relegation": "Descenso", "Relegation Playoff": "Promoción de descenso", "Promotion": "Ascenso", "Playoffs": "Playoffs", "Qualifiers": "Clasificación"}
SOCCER_LEADERS = {"goalsLeaders": "Goleadores", "assistsLeaders": "Asistencias"}
NBA_LEADERS = [("Puntos por partido", "offensive", "avgPoints"), ("Rebotes por partido", "general", "avgRebounds"), ("Asistencias por partido", "offensive", "avgAssists")]
SESSION_NAMES = {"FP1": "Práctica 1", "FP2": "Práctica 2", "FP3": "Práctica 3", "Qual": "Clasificación", "Race": "Carrera", "SS": "Clasificación sprint", "SR": "Sprint", "Sprint": "Sprint"}
COLOR = re.compile(r"^#?[0-9a-fA-F]{6}$")
# ESPN incluye al patrocinador: «Qatar Airways Australian Grand Prix» parece la carrera de Qatar.
RACE_SPONSOR = re.compile(r"^(?:Qatar Airways|Heineken|Aramco|Gulf Air|STC|Crypto\.com|Lenovo|MSC Cruises|Pirelli|Moët & Chandon|AWS|Tag Heuer|Singapore Airlines|Etihad Airways)\s+")


class SportsError(Exception):
    """La API no respondió o cambió de forma."""


def load_config():
    return json.loads((ROOT / "config" / "sports.json").read_text(encoding="utf-8"))


def _status_label(status, kickoff, sport="soccer"):
    kind = status.get("type") or {}
    name = (kind.get("name") or "").upper()
    if "POSTPONED" in name:
        return "Aplazado"
    if "CANCELED" in name or "CANCELLED" in name:
        return "Cancelado"
    if kind.get("state") == "post" or kind.get("completed"):
        return "Final"
    if kind.get("state") == "in":
        if "HALFTIME" in name:
            return "Entretiempo"
        if sport == "basketball" and status.get("period"):
            return f"C{status['period']} {status.get('displayClock', '')}".strip()
        return status.get("displayClock") or "En juego"
    return f"{kickoff:%H:%M}"


def _goals(competition, home_id):
    """Goles y expulsiones en el orden del partido."""
    events = []
    for detail in competition.get("details") or []:
        if not (detail.get("scoringPlay") or detail.get("redCard")):
            continue
        athletes = detail.get("athleteInvolved") or detail.get("athletesInvolved") or []
        events.append({
            "minute": (detail.get("clock") or {}).get("displayValue", ""),
            "player": athletes[0].get("displayName", "") if athletes else "",
            "side": "home" if (detail.get("team") or {}).get("id") == home_id else "away",
            "kind": "red" if detail.get("redCard") else "own" if detail.get("ownGoal") else "penalty" if detail.get("penaltyKick") else "goal",
        })
    return events


def _team_logo(team):
    logos = team.get("logos") or []
    return team.get("logo") or (logos[0].get("href") if logos else None)


def _score(side):
    """En el marcador del día es texto; en el calendario de un equipo, un objeto."""
    score = side.get("score")
    return score.get("displayValue") if isinstance(score, dict) else score


def parse_match(event, league_name, sport="soccer"):
    """Devuelve el partido con la hora ya en la zona local, o None si el formato no es el esperado."""
    try:
        competition = event["competitions"][0]
        sides = {side["homeAway"]: side for side in competition["competitors"]}
        home, away = sides["home"], sides["away"]
        kickoff = datetime.datetime.fromisoformat(event["date"]).astimezone()
        status = event.get("status") or competition.get("status") or {}
        state = (status.get("type") or {}).get("state", "pre")
        played = state != "pre"
        return {
            "id": event.get("id"), "homeId": home["team"].get("id"), "awayId": away["team"].get("id"),
            "leagueSlug": (event.get("league") or {}).get("slug"), "league": league_name,
            "home": home["team"]["displayName"], "away": away["team"]["displayName"],
            "homeScore": _score(home) if played else None, "awayScore": _score(away) if played else None,
            "state": state, "label": _status_label(status, kickoff, sport),
            "day": kickoff.date().isoformat(), "time": f"{kickoff:%H:%M}", "kickoff": kickoff.isoformat(),
            "homeShort": home["team"].get("abbreviation", ""), "awayShort": away["team"].get("abbreviation", ""),
            "homeLogo": _team_logo(home["team"]), "awayLogo": _team_logo(away["team"]),
            "homeForm": home.get("form", ""), "awayForm": away.get("form", ""),
            "events": _goals(competition, home.get("id")),
        }
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        return None


def _stats(entry):
    return {stat.get("name"): stat.get("displayValue") for stat in entry.get("stats") or []}


def _standing_row(entry, sport, position):
    stats = _stats(entry)
    who = entry.get("athlete") or entry.get("team") or {}
    columns = "constructors" if sport == "racing" and "athlete" not in entry else sport
    flag = (who.get("flag") or {}).get("href")
    note = entry.get("note") or {}
    color = note.get("color") or (who.get("color") if columns == "constructors" else None)
    rank = stats.get("playoffSeed") or stats.get("rank") or ""
    return {
        "rank": int(rank) if str(rank).isdigit() and int(rank) else position, "id": who.get("id"), "name": who.get("displayName") or who.get("name") or "?",
        "short": who.get("abbreviation") or "", "logo": flag or _team_logo(who), "cells": [stats.get(key) or "" for _, key in COLUMNS[columns]],
        "zone": ZONE_NAMES.get(note.get("description"), note.get("description")),
        "color": f"#{color.lstrip('#')}" if isinstance(color, str) and COLOR.match(color) else None,
    }


def parse_standings(data, sport):
    """Grupos con sus columnas. La NBA llega sin ordenar: siempre se ordena por posición."""
    groups = []
    try:
        for child in data.get("children") or [data]:
            entries = (child.get("standings") or {}).get("entries") or []
            rows = sorted((_standing_row(entry, sport, index + 1) for index, entry in enumerate(entries)), key=lambda row: row["rank"])
            if rows:
                columns = "constructors" if sport == "racing" and "athlete" not in entries[0] else sport
                name = child.get("name") or ""
                groups.append({"name": GROUP_NAMES.get(name, re.sub(r"^Group\b", "Grupo", name)), "columns": [label for label, _ in COLUMNS[columns]], "rows": rows})
    except (AttributeError, TypeError, KeyError) as exc:
        raise SportsError("Tabla con otro formato") from exc
    return groups


def parse_soccer_leaders(data):
    categories = []
    try:
        for stat in data.get("stats") or []:
            title = SOCCER_LEADERS.get(stat.get("name"))
            if not title:
                continue
            rows = []
            for index, leader in enumerate((stat.get("leaders") or [])[:LEADER_ROWS]):
                athlete, played = leader["athlete"], re.search(r"Matches: (\d+)", leader.get("displayValue") or "")
                team = athlete.get("team") or {}
                rows.append({"rank": index + 1, "name": athlete["displayName"], "team": team.get("displayName") or "", "short": team.get("abbreviation") or "", "logo": _team_logo(team),
                             "value": str(int(leader["value"])), "detail": f"{played[1]} PJ" if played else ""})
            if rows:
                categories.append({"name": title, "rows": rows})
    except (AttributeError, TypeError, KeyError, ValueError) as exc:
        raise SportsError("Líderes con otro formato") from exc
    return categories


def parse_nba_leaders(data, title, category, stat):
    try:
        index = next(i for i, item in enumerate(data["categories"]) if item["name"] == category)
        position = data["categories"][index]["names"].index(stat)
        rows = []
        for rank, item in enumerate(data["athletes"][:LEADER_ROWS]):
            athlete = item["athlete"]
            logos = athlete.get("teamLogos") or []
            rows.append({"rank": rank + 1, "name": athlete["displayName"], "team": athlete.get("teamName") or athlete.get("teamShortName") or "", "short": athlete.get("teamShortName") or "",
                         "logo": logos[0].get("href") if logos else None, "value": item["categories"][index]["totals"][position], "detail": ""})
    except (AttributeError, TypeError, KeyError, ValueError, IndexError, StopIteration) as exc:
        raise SportsError("Líderes con otro formato") from exc
    return {"name": title, "rows": rows}


def race_name(name):
    return RACE_SPONSOR.sub("", name).replace("Grand Prix", "GP")


def parse_race(event):
    """Un Gran Premio con sus sesiones en hora local. Los pilotos solo se conocen cuando la carrera terminó."""
    circuit = event.get("circuit") or {}
    sessions, podium = [], []
    for competition in event.get("competitions") or []:
        kind = (competition.get("type") or {}).get("abbreviation") or ""
        moment = datetime.datetime.fromisoformat(competition["date"]).astimezone()
        state = ((competition.get("status") or {}).get("type") or {}).get("state", "pre")
        sessions.append({"id": f"{event.get('id')}-{kind}", "kind": kind, "name": SESSION_NAMES.get(kind, kind), "iso": moment.isoformat(), "day": moment.date().isoformat(), "time": f"{moment:%H:%M}", "state": state})
        if kind == "Race" and state == "post":
            finishers = sorted(competition.get("competitors") or [], key=lambda item: item.get("order") or 99)
            podium = [item["athlete"]["displayName"] for item in finishers[:3]]
    address = circuit.get("address") or {}
    return {"id": event.get("id"), "name": race_name(event.get("name") or "?"), "circuit": circuit.get("fullName") or "", "place": ", ".join(part for part in (address.get("city"), address.get("country")) if part), "sessions": sessions, "podium": podium}


class SportsClient:
    def __init__(self, config=None, transport=None):
        self.config = config or load_config()
        self.http = httpx.AsyncClient(timeout=TIMEOUT_S, transport=transport)
        self.limit = asyncio.Semaphore(MAX_PARALLEL)
        self.league_logos = {}
        self.cache = {}

    async def _get(self, url, params=None):
        async with self.limit:
            try:
                response = await self.http.get(url, params=params)
                response.raise_for_status()
                return response.json()
            except (httpx.HTTPError, ValueError) as exc:
                raise SportsError(str(exc)) from exc

    async def _cached(self, key, seconds, fetch):
        """Si ESPN falla, lo último conseguido sirve mejor que un error: una tabla no cambia cada minuto."""
        saved = self.cache.get(key)
        if saved and time.monotonic() < saved[0]:
            return saved[1]
        try:
            value = await fetch()
        except SportsError:
            if saved:
                return saved[1]
            raise
        self.cache[key] = (time.monotonic() + seconds, value)
        return value

    def _league_url(self, league):
        return f"{self.config['site_url']}/{league.get('sport', 'soccer')}/{league['id']}"

    async def standings(self, league):
        sport = league.get("sport", "soccer")
        url = f"{self.config['standings_url']}/{sport}/{league['id']}/standings"

        async def fetch():
            return parse_standings(await self._get(url), sport)
        return await self._cached(("standings", league["id"]), STANDINGS_TTL_S, fetch)

    async def leaders(self, league):
        async def fetch():
            if league.get("sport") == "basketball":
                url = f"{self.config['athletes_url']}/basketball/{league['id']}/statistics/byathlete"
                pages = await asyncio.gather(*(self._get(url, {"limit": LEADER_ROWS, "sort": f"{category}.{stat}:desc"}) for _, category, stat in NBA_LEADERS))
                return [parse_nba_leaders(page, title, category, stat) for page, (title, category, stat) in zip(pages, NBA_LEADERS)]
            return parse_soccer_leaders(await self._get(f"{self._league_url(league)}/statistics"))
        return await self._cached(("leaders", league["id"]), LEADERS_TTL_S, fetch)

    async def team_games(self, team_id):
        """Todos los partidos de un equipo, en cualquier competición. Por liga se perderían las copas."""
        url = f"{self.config['site_url']}/soccer/all/teams/{team_id}/schedule"

        async def fetch():
            played, coming = await asyncio.gather(self._get(url), self._get(url, {"fixture": "true"}))
            games = {}
            for event in [*(played.get("events") or []), *(coming.get("events") or [])]:
                match = parse_match(event, (event.get("league") or {}).get("name") or "") if isinstance(event, dict) else None
                if match:
                    games[match["id"]] = match
            return sorted(games.values(), key=lambda match: match["kickoff"])
        return await self._cached(("team", team_id), GAMES_TTL_S, fetch)

    async def live_match(self, match):
        """El marcador de ahora: el calendario de un equipo tarda en actualizarse. ESPN agrupa los partidos por fecha UTC."""
        slug = match.get("leagueSlug")
        if not slug:
            return None
        kickoff = datetime.datetime.fromisoformat(match["kickoff"]).astimezone(datetime.UTC)
        url = f"{self.config['site_url']}/soccer/{slug}/scoreboard"

        async def fetch():
            data = await self._get(url, {"dates": kickoff.strftime("%Y%m%d")})
            events = data.get("events") or [] if isinstance(data, dict) else []
            found = next((event for event in events if event.get("id") == match["id"]), None)
            return parse_match(found, match["league"]) if found else None
        return await self._cached(("live", match["id"]), LIVE_TTL_S, fetch)

    async def league_teams(self, league):
        url = f"{self._league_url(league)}/teams"

        async def fetch():
            data = await self._get(url)
            try:
                teams = data["sports"][0]["leagues"][0]["teams"]
                return [{"id": item["team"]["id"], "name": item["team"]["displayName"], "short": item["team"].get("shortDisplayName") or item["team"]["displayName"],
                         "league": league["id"], "logo": _team_logo(item["team"])} for item in teams]
            except (KeyError, IndexError, TypeError) as exc:
                raise SportsError("Equipos con otro formato") from exc
        return await self._cached(("teams", league["id"]), TEAMS_TTL_S, fetch)

    async def races(self, year):
        url = f"{self.config['site_url']}/racing/f1/scoreboard"

        async def fetch():
            data = await self._get(url, {"dates": str(year)})
            try:
                return sorted((parse_race(event) for event in data.get("events") or []), key=lambda race: race["sessions"][-1]["iso"] if race["sessions"] else "")
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                raise SportsError("Calendario con otro formato") from exc
        return await self._cached(("races", year), GAMES_TTL_S, fetch)

    async def tab_matches(self, league, days):
        """Para la pestaña Partidos: se refresca sola si hay algo en juego, sin castigar a ESPN."""
        async def fetch():
            return await self.matches([league], days)
        return await self._cached(("tab", league["id"], days[0].isoformat()), LIVE_TTL_S, fetch)

    async def _fetch_day(self, league, day):
        url = f"{self._league_url(league)}/scoreboard"
        data = await self._get(url, {"dates": day.strftime("%Y%m%d")})
        try:
            events = data.get("events") or []
            logos = (data.get("leagues") or [{}])[0].get("logos") or []
            if logos:
                self.league_logos[league["id"]] = logos[0].get("href")
        except (AttributeError, IndexError) as exc:
            raise SportsError(str(exc)) from exc
        return [match for match in (parse_match(event, league["name"], league.get("sport", "soccer")) for event in events) if match]

    async def matches(self, leagues, days):
        """Partidos cuya fecha LOCAL está en `days`. ESPN agrupa por otra zona, así que se pide también el día siguiente."""
        wanted = {day.isoformat() for day in days}
        asked = sorted({*days, *(day + datetime.timedelta(days=1) for day in days)})
        pages = await asyncio.gather(*(self._fetch_day(league, day) for league in leagues for day in asked))
        unique = {(m["home"], m["away"], m["kickoff"]): m for page in pages for m in page if m["day"] in wanted}
        return sorted(unique.values(), key=lambda m: m["kickoff"])

    async def close(self):
        await self.http.aclose()
