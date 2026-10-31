"""Memoria en SQLite: mensajes, preferencias, hechos, eventos y resúmenes."""
import datetime
import json
import os
import sqlite3
from pathlib import Path

SCHEMA = """
PRAGMA journal_mode = WAL;
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY,
  session_id TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('user','assistant','tool')),
  lang TEXT,
  text TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS preferences (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  origin TEXT NOT NULL CHECK (origin IN ('explicit','inferred')),
  source_message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS facts (
  id INTEGER PRIMARY KEY,
  subject TEXT NOT NULL,
  predicate TEXT NOT NULL,
  value TEXT NOT NULL,
  single_valued INTEGER NOT NULL DEFAULT 1,
  valid_from TEXT,
  valid_to TEXT,
  recorded_at TEXT NOT NULL,
  retired_at TEXT,
  superseded_by INTEGER REFERENCES facts(id) ON DELETE SET NULL,
  source_message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS facts_one_current ON facts(subject, predicate)
  WHERE single_valued = 1 AND retired_at IS NULL AND valid_to IS NULL;
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL,
  name TEXT NOT NULL,
  project TEXT,
  started_at TEXT NOT NULL,
  ended_at TEXT,
  local_date TEXT NOT NULL,
  duration_s INTEGER GENERATED ALWAYS AS
    (CAST(round((julianday(ended_at) - julianday(started_at)) * 86400) AS INTEGER)) VIRTUAL,
  outcome TEXT,
  exit_code INTEGER,
  source TEXT NOT NULL CHECK (source IN ('telemetry','user_said')),
  attrs TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(attrs))
);
CREATE INDEX IF NOT EXISTS events_by_day ON events(local_date, kind);
CREATE TABLE IF NOT EXISTS summaries (
  id INTEGER PRIMARY KEY,
  scope TEXT NOT NULL CHECK (scope IN ('session','day','week','project')),
  scope_key TEXT NOT NULL,
  text TEXT NOT NULL,
  model TEXT,
  stale INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS summary_sources (
  summary_id INTEGER NOT NULL REFERENCES summaries(id) ON DELETE CASCADE,
  message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
  PRIMARY KEY (summary_id, message_id)
);
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS summary_source_gone AFTER DELETE ON summary_sources BEGIN
  UPDATE summaries SET stale = 1 WHERE id = old.summary_id;
END;
"""


def _now():
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


class MemoryStore:
    def __init__(self, path):
        self.path = path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        if "private" not in {row["name"] for row in self.db.execute("PRAGMA table_info(messages)")}:
            self.db.execute("ALTER TABLE messages ADD COLUMN private INTEGER NOT NULL DEFAULT 0")
        self.db.commit()
        self.private = self.get_setting("private") == "1"
        if path != ":memory:":
            os.chmod(path, 0o600)  # Guarda conversaciones y salida de comandos.

    def add_message(self, session_id, role, text, lang=None):
        cursor = self.db.execute(
            "INSERT INTO messages (session_id, role, lang, text, created_at, private) VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, role, lang, text, _now(), int(self.private)),
        )
        self.db.commit()
        return cursor.lastrowid

    def recent_messages(self, limit):
        rows = self.db.execute(
            "SELECT role, text FROM messages WHERE role IN ('user','assistant') ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [{"role": row["role"], "content": row["text"]} for row in reversed(rows)]

    def set_preference(self, key, value, origin="explicit", source_message_id=None):
        self.db.execute(
            "INSERT INTO preferences (key, value, origin, source_message_id, updated_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, origin = excluded.origin, "
            "source_message_id = excluded.source_message_id, updated_at = excluded.updated_at",
            (key, value, origin, source_message_id, _now()),
        )
        self.db.commit()

    def preferences(self):
        return [dict(row) for row in self.db.execute("SELECT key, value, origin FROM preferences ORDER BY updated_at")]

    def delete_preference(self, key):
        cursor = self.db.execute("DELETE FROM preferences WHERE key = ?", (key,))
        self.db.commit()
        return cursor.rowcount > 0

    def add_listen(self, artist, title, album, video_id, started_at, ended_at):
        """Canción escuchada. Solo la guarda quien respeta el modo privado y la pausa del registro."""
        cursor = self.db.execute(
            "INSERT INTO events (kind, name, project, started_at, ended_at, local_date, outcome, source, attrs) "
            "VALUES ('music', ?, ?, ?, ?, ?, 'ended', 'telemetry', ?)",
            (title, artist, started_at.isoformat(timespec="seconds"), ended_at.isoformat(timespec="seconds"),
             started_at.astimezone().date().isoformat(), json.dumps({"album": album, "video_id": video_id}, ensure_ascii=False)),
        )
        self.db.commit()
        return cursor.lastrowid

    def listening_totals(self, since, until):
        """Segundos escuchados por artista entre dos fechas locales, de mayor a menor."""
        query = "SELECT project AS artist, SUM(duration_s) AS seconds FROM events WHERE kind = 'music'"
        params = []
        if since:
            query += " AND local_date >= ?"
            params.append(since.isoformat())
        if until:
            query += " AND local_date <= ?"
            params.append(until.isoformat())
        rows = self.db.execute(query + " GROUP BY project ORDER BY seconds DESC", params).fetchall()
        return [dict(row) for row in rows if row["seconds"]]

    def delete_listening_history(self):
        cursor = self.db.execute("DELETE FROM events WHERE kind = 'music'")
        self.db.commit()
        return cursor.rowcount

    def get_setting(self, key):
        row = self.db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_setting(self, key, value):
        self.db.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
        self.db.commit()

    def set_private(self, private):
        """Persiste: un reinicio no debe dejar pasar a los resúmenes lo que Sebas creía privado."""
        self.private = private
        self.set_setting("private", "1" if private else "0")

    def _tagged(self, attrs):
        return json.dumps({**attrs, "private": True} if self.private else attrs, ensure_ascii=False)

    def shareable_messages_by_day(self, since):
        """Mensajes no privados por fecha local, los únicos que pueden salir del PC."""
        start = datetime.datetime.combine(since, datetime.time(), datetime.UTC) - datetime.timedelta(days=1)
        rows = self.db.execute(
            "SELECT id, role, text, created_at FROM messages WHERE private = 0 AND role IN ('user','assistant') "
            "AND created_at >= ? ORDER BY id", (start.isoformat(timespec="seconds"),)).fetchall()
        days = {}
        for row in rows:
            day = datetime.datetime.fromisoformat(row["created_at"]).astimezone().date()
            if day >= since:
                days.setdefault(day.isoformat(), []).append(dict(row))
        return days

    def shareable_events(self, day):
        """Partidas y comandos del día, sin la salida capturada ni lo ocurrido en modo privado."""
        rows = self.db.execute(
            "SELECT kind, name, duration_s, exit_code FROM events WHERE kind IN ('game','command') AND local_date = ? "
            "AND outcome != 'cancelled' AND json_extract(attrs, '$.private') IS NULL ORDER BY id", (day,)).fetchall()
        return [dict(row) for row in rows]

    def add_summary(self, day, text, model, message_ids):
        cursor = self.db.execute("INSERT INTO summaries (scope, scope_key, text, model, created_at) VALUES ('day', ?, ?, ?, ?)",
                                 (day, text, model, _now()))
        self.db.executemany("INSERT INTO summary_sources (summary_id, message_id) VALUES (?, ?)",
                            [(cursor.lastrowid, message_id) for message_id in message_ids])
        self.db.commit()
        return cursor.lastrowid

    def summaries(self, limit=None):
        """Del más reciente al más antiguo. `stale` marca los que perdieron alguno de sus mensajes."""
        query = "SELECT id, scope_key AS day, text, model, stale FROM summaries WHERE scope = 'day' ORDER BY scope_key DESC"
        rows = self.db.execute(query + (" LIMIT ?" if limit else ""), (limit,) if limit else ()).fetchall()
        return [dict(row) for row in rows]

    def delete_summary(self, summary_id):
        cursor = self.db.execute("DELETE FROM summaries WHERE id = ?", (summary_id,))
        self.db.commit()
        return cursor.rowcount > 0

    def add_command_event(self, command, project, started_at, ended_at, outcome, exit_code, attrs):
        cursor = self.db.execute(
            "INSERT INTO events (kind, name, project, started_at, ended_at, local_date, outcome, exit_code, source, attrs) "
            "VALUES ('command', ?, ?, ?, ?, ?, ?, ?, 'telemetry', ?)",
            (command, project, started_at.isoformat(timespec="seconds"), ended_at.isoformat(timespec="seconds"),
             ended_at.astimezone().date().isoformat(), outcome, exit_code, self._tagged(attrs)),
        )
        self.db.commit()
        return cursor.lastrowid

    def recent_commands(self, since, limit):
        """Comandos terminados desde `since`, del más reciente al más antiguo, sin los cancelados."""
        rows = self.db.execute(
            "SELECT id, name, project, ended_at, duration_s, outcome, exit_code, attrs FROM events "
            "WHERE kind = 'command' AND outcome != 'cancelled' AND ended_at >= ? ORDER BY id DESC LIMIT ?",
            (since.isoformat(timespec="seconds"), limit),
        ).fetchall()
        return [{**dict(row), "attrs": json.loads(row["attrs"])} for row in rows]

    def add_action(self, action, target, outcome, attrs):
        """Registro de acciones que Rina hizo por su cuenta."""
        now = datetime.datetime.now(datetime.UTC)
        self.db.execute(
            "INSERT INTO events (kind, name, project, started_at, ended_at, local_date, outcome, source, attrs) "
            "VALUES ('action', ?, ?, ?, ?, ?, ?, 'telemetry', ?)",
            (action, target, now.isoformat(timespec="seconds"), now.isoformat(timespec="seconds"),
             now.astimezone().date().isoformat(), outcome, json.dumps(attrs, ensure_ascii=False)),
        )
        self.db.commit()

    def open_game_session(self, game_id, name, now, launched_by):
        stamp = now.isoformat(timespec="seconds")
        cursor = self.db.execute(
            "INSERT INTO events (kind, name, started_at, ended_at, local_date, outcome, source, attrs) "
            "VALUES ('game', ?, ?, ?, ?, 'running', 'telemetry', ?)",
            (name, stamp, stamp, now.astimezone().date().isoformat(),
             self._tagged({"game_id": game_id, "launched_by": launched_by})),
        )
        self.db.commit()
        return cursor.lastrowid

    def touch_game_session(self, event_id, now):
        self.db.execute("UPDATE events SET ended_at = ? WHERE id = ?", (now.isoformat(timespec="seconds"), event_id))
        self.db.commit()

    def close_game_session(self, event_id, ended_at):
        self.db.execute("UPDATE events SET ended_at = ?, outcome = 'ended' WHERE id = ?",
                        (ended_at.isoformat(timespec="seconds"), event_id))
        self.db.commit()

    def running_game_session(self, game_id, now, window_s):
        """Sesión que se puede continuar: el juego siguió abierto mientras el backend se reiniciaba."""
        since = (now - datetime.timedelta(seconds=window_s)).isoformat(timespec="seconds")
        row = self.db.execute(
            "SELECT id, started_at FROM events WHERE kind = 'game' AND outcome = 'running' "
            "AND json_extract(attrs, '$.game_id') = ? AND ended_at >= ? ORDER BY id DESC LIMIT 1",
            (game_id, since),
        ).fetchone()
        return dict(row) if row else None

    def close_stale_game_sessions(self, window_s, now):
        """Las que quedaron abiertas hace demasiado no se reanudarán; su último latido marca el final."""
        since = (now - datetime.timedelta(seconds=window_s)).isoformat(timespec="seconds")
        self.db.execute("UPDATE events SET outcome = 'ended' WHERE kind = 'game' AND outcome = 'running' AND ended_at < ?", (since,))
        self.db.commit()

    def play_totals(self, since, until, game_id=None):
        """Segundos jugados por juego entre dos fechas locales, de mayor a menor."""
        query = "SELECT name, SUM(duration_s) AS seconds FROM events WHERE kind = 'game'"
        params = []
        if since:
            query += " AND local_date >= ?"
            params.append(since.isoformat())
        if until:
            query += " AND local_date <= ?"
            params.append(until.isoformat())
        if game_id:
            query += " AND json_extract(attrs, '$.game_id') = ?"
            params.append(game_id)
        rows = self.db.execute(query + " GROUP BY name ORDER BY seconds DESC", params).fetchall()
        return [dict(row) for row in rows if row["seconds"]]

    def add_practice(self, phrase, score, heard):
        """Solo guarda el texto entendido: el audio nunca se conserva."""
        now = datetime.datetime.now(datetime.UTC)
        stamp = now.isoformat(timespec="seconds")
        self.db.execute(
            "INSERT INTO events (kind, name, started_at, ended_at, local_date, outcome, source, attrs) VALUES ('practice', ?, ?, ?, ?, ?, 'telemetry', ?)",
            (phrase, stamp, stamp, now.astimezone().date().isoformat(), str(score), json.dumps({"heard": heard}, ensure_ascii=False)),
        )
        self.db.commit()

    def practice_best(self):
        rows = self.db.execute("SELECT name, MAX(CAST(outcome AS REAL)) AS best FROM events WHERE kind = 'practice' GROUP BY name").fetchall()
        return {row["name"]: row["best"] for row in rows}

    def play_by_day(self, game_id, days):
        """Segundos jugados en cada fecha, en el orden pedido."""
        rows = self.db.execute(
            "SELECT local_date, SUM(duration_s) AS seconds FROM events WHERE kind = 'game' AND json_extract(attrs, '$.game_id') = ? GROUP BY local_date",
            (game_id,)).fetchall()
        totals = {row["local_date"]: row["seconds"] or 0 for row in rows}
        return [totals.get(day.isoformat(), 0) for day in days]

    def close(self):
        self.db.close()
