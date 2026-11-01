"""Lanzamientos que Sebas sigue. Claude busca la fecha como mucho una vez al día; los días que faltan los cuenta el código."""
import asyncio
import datetime
import json
import logging
import re
import time
from pathlib import Path

from claude.cli import ClaudeError
from core.game_comments import LineBank
from tools.games import normalize

ROOT = Path(__file__).resolve().parents[2]
LOG = logging.getLogger("rina.releases")
KEY = "release_watch"
LAST_SEARCH_KEY = "release_last_search"
MAX_NAME_CHARS = 80
NOTE_CHARS = 180
LEAD = r"^\s*¿?\s*(?:rina[,:]?\s*)?¿?\s*(?:por favor[,\s]+)?"
END = r"\s*[?.!]*\s*$"
# La frase debe hablar de un lanzamiento: «sigue trabajando» o «sigue con la música» no son títulos que vigilar.
FOLLOW = re.compile(LEAD + r"(?:(?:av[ií]same\s+cuando\s+(?:salga|sale|se\s+estrene|lancen|llegue)|vigila(?:\s+el\s+lanzamiento\s+de)?|(?:sigue|rastrea)\s+el\s+lanzamiento\s+de)\s+(?:el\s+|la\s+)?(?P<a>.+?)|(?:a[nñ]ade|agrega|pon)\s+(?:el\s+|la\s+)?(?P<b>.+?)\s+(?:a|en)\s+(?:mis\s+|los\s+)?lanzamientos)" + END, re.I)
STOP = re.compile(LEAD + r"(?:deja\s+de\s+(?:seguir|vigilar)|ya\s+no\s+(?:sigas|vigiles)|(?:quita|borra)\s+)\s*(?:el\s+lanzamiento\s+de\s+|el\s+|la\s+)?(?P<name>.+?)(?:\s+de\s+(?:mis\s+)?lanzamientos)?" + END, re.I)
WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def date_label(date):
    return f"{date.day}/{date.month}/{date.year}"


class ReleaseTracker:
    def __init__(self, memory, delegate=None, seed=None, clock=None, config=None):
        self.memory, self.delegate = memory, delegate
        self.lines = LineBank(json.loads((ROOT / "persona" / "avisos_lanzamientos.json").read_text(encoding="utf-8")), seed)
        self.clock = clock or (lambda: datetime.datetime.now().astimezone())
        self.config = config or json.loads((ROOT / "config" / "assistant.json").read_text(encoding="utf-8"))
        self.notices, self.initiative = None, None
        self.jobs = {}

    def items(self):
        saved = self.memory.get_setting(KEY)
        return json.loads(saved) if saved else []

    def _save(self, items):
        self.memory.set_setting(KEY, json.dumps(items, ensure_ascii=False))

    def _find(self, name):
        wanted = normalize(name)
        return next((item for item in self.items() if wanted and (wanted == normalize(item["name"]) or wanted in normalize(item["name"]))), None)

    def _line(self, group, **values):
        line = self.lines.pick(group)
        for key, value in values.items():
            line["ja"] = line["ja"].replace(f"{{{key}}}", str(value))
            line["es"] = line["es"].replace(f"{{{key}}}", str(value))
        return line

    def respond(self, text):
        """Seguir y dejar de seguir son órdenes: nunca pasan por el modelo."""
        stop = STOP.match(text)
        # «Quita» sin decir lanzamiento solo vale si ya lo sigues: «quita la música» no es para aquí.
        if stop and self._find(stop["name"]):
            return self.stop(stop["name"])
        follow = FOLLOW.match(text)
        if follow and len((follow["a"] or follow["b"]).split()) <= 8:
            return self.follow(follow["a"] or follow["b"])
        return None

    def follow(self, name, date=None, source=None):
        """Con `date` la fecha ya se sabe por un calendario público: no hace falta gastar una búsqueda de Claude."""
        name = " ".join(name.split())[:MAX_NAME_CHARS]
        if not name:
            return self._line("follow_none")
        widget = {"type": "games", "open": False, "title": "Juegos", "tab": "releases"}
        existing = self._find(name)
        if existing:
            return {**self._line("already", n=existing["name"]), "widget": widget}
        item = {"id": normalize(name).replace(" ", "-"), "name": name, "date": date, "note": "", "sources": [], "checkedAt": None, "change": None}
        if source:  # Lo mantiene al día el calendario: `apply_found` cambia la fecha y Rina avisa igual que siempre.
            item.update(source=source, sources=source.get("sources", []), checkedAt=self.clock().isoformat(timespec="seconds"))
        self._save([*self.items(), item])
        if not source:
            self._start_search(item["id"])
        return {**self._line("following", n=name), "widget": widget}

    def stop(self, name):
        item = self._find(name)
        if not item:
            return self._line("follow_none")
        self._save([other for other in self.items() if other["id"] != item["id"]])
        return self._line("stopped", n=item["name"])

    def remove(self, item_id):
        self._save([item for item in self.items() if item["id"] != item_id])

    # Búsqueda

    def _start_search(self, item_id):
        if self.delegate is None or self.delegate.claude is None or item_id in self.jobs:
            return
        self.memory.set_setting(LAST_SEARCH_KEY, self.clock().date().isoformat())
        task = asyncio.ensure_future(self._search(item_id))
        self.jobs[item_id] = task
        task.add_done_callback(lambda _: self.jobs.pop(item_id, None))

    async def _search(self, item_id):
        item = next((candidate for candidate in self.items() if candidate["id"] == item_id), None)
        if not item:
            return
        try:
            date_text, note, sources = await self.delegate.release_search(item["name"])
        except ClaudeError as exc:
            LOG.warning("Lanzamiento: %s", exc)  # Se reintenta en otra comprobación.
            return
        self._apply(item_id, date_text, note, sources)

    def apply_found(self, item_id, date_text, sources):
        self._apply(item_id, date_text, "", sources)

    def _apply(self, item_id, date_text, note, sources):
        """Solo una fecha válida cambia lo guardado: que hoy no aparezca no significa que la hayan quitado."""
        try:
            found = datetime.date.fromisoformat(date_text).isoformat()
        except (TypeError, ValueError):
            found = None
        now = self.clock().isoformat(timespec="seconds")
        items = self.items()
        for item in items:
            if item["id"] != item_id:
                continue
            if found and item["date"] and found != item["date"]:
                item["change"] = {"from": item["date"], "to": found}
            if found:
                item["date"] = found
            item["note"], item["sources"], item["checkedAt"] = note, sources, now
        self._save(items)

    def _due_search(self, today):
        """La más antigua de las que tocan. Con fecha cercana se mira más a menudo, porque es cuando más se mueve."""
        every = self.config.get("release_check_days", 7)
        soon = self.config.get("release_check_days_soon", 2)
        candidates = []
        for item in self.items():
            if item.get("source"):
                continue
            checked = datetime.datetime.fromisoformat(item["checkedAt"]).date() if item["checkedAt"] else None
            close = item["date"] and 0 <= (datetime.date.fromisoformat(item["date"]) - today).days <= 30
            released = item["date"] and datetime.date.fromisoformat(item["date"]) < today
            if not released and (checked is None or (today - checked).days >= (soon if close else every)):
                candidates.append((item["checkedAt"] or "", item["id"]))
        return min(candidates)[1] if candidates else None

    # Avisos

    def _told(self, key):
        return self.memory.get_setting(f"release_told_{key}") is not None

    def _due(self, today):
        due = []
        items = self.items()
        for item in items:
            if item["change"]:
                change = item["change"]
                due.append(("change", item, self._line("changed", n=item["name"], a=date_label(datetime.date.fromisoformat(change["from"])), b=date_label(datetime.date.fromisoformat(change["to"]))), None))
                continue
            if not item["date"]:
                continue
            days = (datetime.date.fromisoformat(item["date"]) - today).days
            if days == 0 and not self._told(f"{item['id']}_{item['date']}_day"):
                due.append(("told", item, self._line("today", n=item["name"]), f"{item['id']}_{item['date']}_day"))
            elif days == 1 and not self._told(f"{item['id']}_{item['date']}_eve"):
                due.append(("told", item, self._line("tomorrow", n=item["name"]), f"{item['id']}_{item['date']}_eve"))
        return due

    async def tick(self, now=None):
        """Se llama cada minuto. Primero lo ya sabido, sin gastar nada; luego, como mucho, una búsqueda al día."""
        if self.notices is None or self.initiative is None:
            return None
        now = now or self.clock()
        today = now.date()
        self._purge(today)
        if self.memory.get_setting(LAST_SEARCH_KEY) != today.isoformat() and now.hour >= 5:
            item_id = self._due_search(today)
            if item_id:
                self._start_search(item_id)
        if now.hour < 5 or self.memory.get_setting("initiative_greeted") != today.isoformat():
            return None
        due = self._due(today)
        if not due or not await asyncio.to_thread(self.initiative.present, now.replace(tzinfo=None)):
            return None
        return self._announce(due, now)

    def _announce(self, due, now):
        items = self.items()
        for kind, item, _, key in due:
            if kind == "change":
                for saved in items:
                    if saved["id"] == item["id"]:
                        saved["change"] = None
            else:
                self.memory.set_setting(f"release_told_{key}", now.isoformat(timespec="seconds"))
        self._save(items)
        lines = [line for _, _, line, _ in due]
        reply = {"expression": lines[0]["expression"], "ja": "".join(line["ja"] for line in lines), "es": " ".join(line["es"] for line in lines), "plain": True,
                 "widget": {"type": "games", "open": False, "title": "Juegos", "tab": "releases"}}
        self.memory.set_setting("initiative_last", now.replace(tzinfo=None).isoformat(timespec="seconds"))
        self.notices.put_nowait({"say": reply, "initiative": True, "queued_at": time.monotonic()})
        return reply

    def _purge(self, today):
        """A la semana de salir ya no hay nada que vigilar."""
        items = self.items()
        kept = [item for item in items if not item["date"] or (today - datetime.date.fromisoformat(item["date"])).days <= 7]
        if len(kept) != len(items):
            self._save(kept)

    # Vista

    def view(self):
        today = self.clock().date()
        rows = []
        for item in self.items():
            date = datetime.date.fromisoformat(item["date"]) if item["date"] else None
            rows.append({"id": item["id"], "name": item["name"], "note": item["note"][:NOTE_CHARS].rsplit(" ", 1)[0] + "…" if len(item["note"]) > NOTE_CHARS else item["note"], "sources": item["sources"], "searching": item["id"] in self.jobs, "checked": bool(item["checkedAt"]),
                         "date": date_label(date) if date else None, "days": (date - today).days if date else None})
        return sorted(rows, key=lambda row: (row["days"] is None, row["days"] if row["days"] is not None else 0))
