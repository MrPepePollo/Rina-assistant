"""Sigue las sesiones de Claude Code por sus hooks. Solo recibe metadatos: nunca prompts, respuestas ni archivos."""
import asyncio
import json
import random
import time
from collections import Counter
from pathlib import Path

from core.commands import duration_es, duration_ja
from core.redact import redact

ROOT = Path(__file__).resolve().parents[2]
ASKS_FOR_YOU = {"permission_prompt", "agent_needs_input", "elicitation_dialog", "elicitation_url_dialog"}
LIMIT_ERRORS = {"rate_limit", "billing_error", "account_on_hold"}
MAX_SESSIONS = 50


def load_config():
    return json.loads((ROOT / "config" / "claude_code.json").read_text(encoding="utf-8"))


def load_bank():
    return json.loads((ROOT / "persona" / "avisos_claude_code.json").read_text(encoding="utf-8"))


class ClaudeCodeDirector:
    def __init__(self, config=None, bank=None, seed=None, clock=time.monotonic):
        self.config, self.bank = config or load_config(), bank or load_bank()
        self.random, self.clock = random.Random(seed), clock
        self.sessions, self.counts, self.last = {}, Counter(), {}
        self.notices, self.games = None, None

    def record(self, event, session_id, project="", tool="", notification="", error=""):
        """Actualiza la sesión y avisa solo de lo que necesita a Sebas: casi todos los eventos no dicen nada."""
        self.counts[event] += 1
        if event == "SessionEnd":
            self.sessions.pop(session_id, None)
            return
        now = self.clock()
        session = self.sessions.setdefault(session_id, {"state": "en reposo", "project": "", "tool": "", "tools": 0, "turn_started": None, "waiting": None})
        session["updated"] = now
        session["project"] = redact(project) or session["project"]
        self._forget_old(now)
        if event == "UserPromptSubmit":
            session.update(state="trabajando", turn_started=now, waiting=None)
        elif event == "PreToolUse":
            session["tools"] += 1
            session.update(state="trabajando", tool=tool)
        elif event in ("PostToolUse", "PostToolUseFailure"):
            # Otra herramienta en paralelo no responde al permiso; la misma sí.
            waiting = session["waiting"]
            if waiting is None or waiting["tool"] in ("", tool):
                session.update(state="trabajando", waiting=None)
        elif event in ("PermissionDenied", "ElicitationResult"):
            session.update(state="trabajando", waiting=None)
        elif event in ("PermissionRequest", "Elicitation") or (event == "Notification" and notification in ASKS_FOR_YOU):
            self._wait(session_id, session, tool)
        elif event == "Stop":
            self._stopped(session, now)
        elif event == "StopFailure":
            session.update(state="con error", turn_started=None, waiting=None)
            self._say("limit" if error in LIMIT_ERRORS else "failed", session)

    def _forget_old(self, now):
        """Una sesión que se cierra a la fuerza no manda SessionEnd."""
        limit = self.config["forget_minutes"] * 60
        for session_id, session in list(self.sessions.items()):
            if now - session["updated"] > limit:
                del self.sessions[session_id]
        while len(self.sessions) > MAX_SESSIONS:
            del self.sessions[min(self.sessions, key=lambda key: self.sessions[key]["updated"])]

    def _wait(self, session_id, session, tool):
        """Si Sebas está delante aprueba enseguida: la voz es para cuando la pregunta se queda sin respuesta."""
        session["state"] = "esperándote"
        waiting = session["waiting"]
        if waiting is not None:  # La misma pregunta llega como PermissionRequest y como Notification.
            waiting["tool"] = waiting["tool"] or tool
            return
        session["waiting"] = waiting = {"tool": tool}
        asyncio.get_running_loop().call_later(self.config["ask_after_seconds"], self._still_waiting, session_id, waiting)

    def _still_waiting(self, session_id, waiting):
        session = self.sessions.get(session_id)
        if session is not None and session["waiting"] is waiting:
            self._say("needs_you", session)

    def _stopped(self, session, now):
        started = session["turn_started"]
        session.update(state="en reposo", turn_started=None, waiting=None)
        # Como con los comandos: una respuesta rápida la estabas viendo. Sin inicio conocido no hay duración que dar.
        if started is not None and now - started >= self.config["min_turn_seconds"]:
            self._say("done", session, now - started)

    def _say(self, kind, session, seconds=0):
        if self.notices is None or (self.games is not None and self.games.active):
            return
        group = self.bank[kind]
        line = self.random.choice([item for item in group["lines"] if item["ja"] != self.last.get(kind)])
        self.last[kind] = line["ja"]
        project = session["project"] or "tu proyecto"
        self.notices.put_nowait({"queued_at": time.monotonic(), "say": {
            "expression": group["expression"],
            "ja": line["ja"].format(d=duration_ja(seconds)),
            "es": line["es"].format(p=project, d=duration_es(seconds)),
        }})

    def view(self):
        now = self.clock()
        self._forget_old(now)
        sessions = sorted(self.sessions.values(), key=lambda session: -session["updated"])
        return {
            "sessions": [{"project": session["project"], "state": session["state"], "tool": session["tool"], "tools": session["tools"],
                          "seconds_ago": round(now - session["updated"])} for session in sessions],
            "events": dict(self.counts),
        }
