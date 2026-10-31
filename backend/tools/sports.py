"""Partidos de fútbol desde la API pública de ESPN. No lleva datos de Sebas: solo liga y fecha."""
import asyncio
import datetime
import json
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
TIMEOUT_S = 8
MAX_PARALLEL = 8


class SportsError(Exception):
    """La API no respondió o cambió de forma."""


def load_config():
    return json.loads((ROOT / "config" / "sports.json").read_text(encoding="utf-8"))


def _status_label(status, kickoff):
    kind = status.get("type") or {}
    name = (kind.get("name") or "").upper()
    if "POSTPONED" in name:
        return "Aplazado"
    if "CANCELED" in name or "CANCELLED" in name:
        return "Cancelado"
    if kind.get("state") == "post" or kind.get("completed"):
        return "Final"
    if kind.get("state") == "in":
        return "Entretiempo" if "HALFTIME" in name else (status.get("displayClock") or "En juego")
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


def parse_match(event, league_name):
    """Devuelve el partido con la hora ya en la zona local, o None si el formato no es el esperado."""
    try:
        competition = event["competitions"][0]
        sides = {side["homeAway"]: side for side in competition["competitors"]}
        home, away = sides["home"], sides["away"]
        kickoff = datetime.datetime.fromisoformat(event["date"]).astimezone()
        status = event.get("status") or {}
        state = (status.get("type") or {}).get("state", "pre")
        played = state != "pre"
        return {
            "league": league_name,
            "home": home["team"]["displayName"], "away": away["team"]["displayName"],
            "homeScore": home.get("score") if played else None, "awayScore": away.get("score") if played else None,
            "state": state, "label": _status_label(status, kickoff),
            "day": kickoff.date().isoformat(), "time": f"{kickoff:%H:%M}", "kickoff": kickoff.isoformat(),
            "homeShort": home["team"].get("abbreviation", ""), "awayShort": away["team"].get("abbreviation", ""),
            "homeLogo": home["team"].get("logo"), "awayLogo": away["team"].get("logo"),
            "homeForm": home.get("form", ""), "awayForm": away.get("form", ""),
            "events": _goals(competition, home.get("id")),
        }
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        return None


class SportsClient:
    def __init__(self, config=None, transport=None):
        self.config = config or load_config()
        self.http = httpx.AsyncClient(timeout=TIMEOUT_S, transport=transport)
        self.limit = asyncio.Semaphore(MAX_PARALLEL)
        self.league_logos = {}

    async def _fetch_day(self, league, day):
        url = f"{self.config['base_url']}/{league['id']}/scoreboard"
        async with self.limit:
            try:
                response = await self.http.get(url, params={"dates": day.strftime("%Y%m%d")})
                response.raise_for_status()
                data = response.json()
                events = data.get("events") or []
                logos = (data.get("leagues") or [{}])[0].get("logos") or []
                if logos:
                    self.league_logos[league["id"]] = logos[0].get("href")
            except (httpx.HTTPError, ValueError, AttributeError) as exc:
                raise SportsError(str(exc)) from exc
        return [match for match in (parse_match(event, league["name"]) for event in events) if match]

    async def matches(self, leagues, days):
        """Partidos cuya fecha LOCAL está en `days`. ESPN agrupa por otra zona, así que se pide también el día siguiente."""
        wanted = {day.isoformat() for day in days}
        asked = sorted({*days, *(day + datetime.timedelta(days=1) for day in days)})
        pages = await asyncio.gather(*(self._fetch_day(league, day) for league in leagues for day in asked))
        unique = {(m["home"], m["away"], m["kickoff"]): m for page in pages for m in page if m["day"] in wanted}
        return sorted(unique.values(), key=lambda m: m["kickoff"])

    async def close(self):
        await self.http.aclose()
