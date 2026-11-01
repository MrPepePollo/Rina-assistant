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
CREATE TABLE IF NOT EXISTS todos (
  id INTEGER PRIMARY KEY,
  text TEXT NOT NULL,
  created_at TEXT NOT NULL,
  done_at TEXT
);
CREATE TABLE IF NOT EXISTS captures (
  token TEXT PRIMARY KEY,
  game TEXT,
  ja TEXT NOT NULL,
  es TEXT NOT NULL,
  detail TEXT NOT NULL,
  message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS aoe2_matches (
  id INTEGER PRIMARY KEY,
  started_at INTEGER NOT NULL,
  ended_at INTEGER NOT NULL,
  map TEXT NOT NULL,
  match_type INTEGER NOT NULL,
  civ TEXT NOT NULL,
  won INTEGER,
  old_rating INTEGER,
  new_rating INTEGER,
  players TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS aoe2_matches_started ON aoe2_matches(started_at);
"""
# Los mensajes de Rina se guardan como JSON: se indexa lo que dijo, no las claves.
_SPOKEN_SQL = """CASE WHEN {row}role = 'assistant' AND json_valid({row}text)
  THEN coalesce(json_extract({row}text, '$.es'), '') || ' ' || coalesce(json_extract({row}text, '$.ja'), '')
  ELSE {row}text END"""
FTS_SCHEMA = f"""
CREATE VIRTUAL TABLE memory_fts USING fts5(text, tokenize = 'trigram remove_diacritics 1');
INSERT INTO memory_fts(memory_fts, rank) VALUES ('secure-delete', 1);
INSERT INTO memory_fts(rowid, text) SELECT id, {_SPOKEN_SQL.format(row="")} FROM messages;
CREATE TRIGGER messages_fts_insert AFTER INSERT ON messages BEGIN
  INSERT INTO memory_fts(rowid, text) VALUES (new.id, {_SPOKEN_SQL.format(row="new.")});
END;
CREATE TRIGGER messages_fts_delete AFTER DELETE ON messages BEGIN
  DELETE FROM memory_fts WHERE rowid = old.id;
END;
"""
TRIGRAM = 3  # Lo más corto que encuentra el índice: lo demás, como el japonés de dos caracteres, usa LIKE.
STOPWORDS = frozenset("a al con de del el en la las lo los mi mis o para por que su sus tu tus un una y".split())


def _now():
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


def search_terms(query):
    """Palabras que deben aparecer todas. Si solo hay palabras vacías, se buscan tal cual."""
    words = query.lower().split()
    return [word for word in words if word not in STOPWORDS] or words


def _spoken(row):
    """Devuelve (subtítulo, japonés) de un mensaje."""
    if row["role"] != "assistant":
        return row["text"], None
    try:
        data = json.loads(row["text"])
        return data.get("es", ""), data.get("ja")
    except (json.JSONDecodeError, AttributeError):
        return row["text"], None


def _message_view(row):
    es, ja = _spoken(row)
    return {"id": row["id"], "role": row["role"], "es": es, "ja": ja, "day": row["day"], "at": row["created_at"],
            "private": bool(row["private"]), "capture": row["capture"]}


class MemoryStore:
    def __init__(self, path):
        self.path = path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA secure_delete = ON")  # Lo borrado se sobrescribe en vez de quedar en páginas libres.
        self.db.executescript(SCHEMA)
        if "private" not in {row["name"] for row in self.db.execute("PRAGMA table_info(messages)")}:
            self.db.execute("ALTER TABLE messages ADD COLUMN private INTEGER NOT NULL DEFAULT 0")
        if "map_id" not in {row["name"] for row in self.db.execute("PRAGMA table_info(aoe2_matches)")}:
            self.db.execute("ALTER TABLE aoe2_matches ADD COLUMN map_id INTEGER")
        if not self.db.execute("SELECT 1 FROM sqlite_master WHERE name = 'memory_fts'").fetchone():
            self.db.executescript(FTS_SCHEMA)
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

    def message_days(self):
        """Días con conversación, del más reciente al más antiguo."""
        rows = self.db.execute(
            "SELECT date(created_at, 'localtime') AS day, COUNT(*) AS messages FROM messages "
            "WHERE role IN ('user','assistant') GROUP BY day ORDER BY day DESC").fetchall()
        return [dict(row) for row in rows]

    _MESSAGE_FROM = "FROM messages LEFT JOIN captures ON captures.message_id = messages.id "
    _MESSAGE_ROW = ("SELECT messages.id, messages.role, messages.text, messages.created_at, messages.private, "
                    "date(messages.created_at, 'localtime') AS day, captures.token AS capture " + _MESSAGE_FROM)

    def messages_of_day(self, day):
        rows = self.db.execute(self._MESSAGE_ROW + "WHERE messages.role IN ('user','assistant') "
                               "AND date(messages.created_at, 'localtime') = ? ORDER BY messages.id", (day,)).fetchall()
        return [_message_view(row) for row in rows]

    def messages_page(self, day, limit, offset=0):
        """Un tramo del día, del mensaje más reciente al más antiguo."""
        rows = self.db.execute(self._MESSAGE_ROW + "WHERE messages.role IN ('user','assistant') "
                               "AND date(messages.created_at, 'localtime') = ? ORDER BY messages.id DESC LIMIT ? OFFSET ?", (day, limit, offset)).fetchall()
        return [_message_view(row) for row in rows]

    def search_messages(self, query, since=None, until=None, before_id=None, shareable=False, limit=50, offset=0):
        """Coincidencias de la más reciente a la más antigua. `shareable` deja fuera lo que no puede acabar en un resumen."""
        sql, params = self._search_filter(query, since, until, before_id, shareable)
        return [_message_view(row) for row in self.db.execute(self._MESSAGE_ROW + sql + " ORDER BY messages.id DESC LIMIT ? OFFSET ?", (*params, limit, offset)).fetchall()]

    def count_matches(self, query):
        sql, params = self._search_filter(query)
        return self.db.execute("SELECT COUNT(*) " + self._MESSAGE_FROM + sql, params).fetchone()[0]

    def _search_filter(self, query, since=None, until=None, before_id=None, shareable=False):
        terms = search_terms(query)
        indexed = [term for term in terms if len(term) >= TRIGRAM]
        short = [term for term in terms if len(term) < TRIGRAM]
        sql, params = "JOIN memory_fts ON memory_fts.rowid = messages.id WHERE messages.role IN ('user','assistant')", []
        if indexed:
            sql += " AND memory_fts MATCH ?"
            params.append(" ".join('"' + term.replace('"', '""') + '"' for term in indexed))
        for term in short:
            sql += " AND memory_fts.text LIKE ? ESCAPE '\\'"
            params.append("%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        if not terms:
            sql += " AND 0"
        if since:
            sql += " AND date(messages.created_at, 'localtime') >= ?"
            params.append(since)
        if until:
            sql += " AND date(messages.created_at, 'localtime') <= ?"
            params.append(until)
        if before_id:
            sql += " AND messages.id < ?"
            params.append(before_id)
        if shareable:
            sql += " AND messages.private = 0 AND captures.token IS NULL"
        return sql, params

    def messages_around(self, message_id, shareable=False):
        """El mensaje anterior y el siguiente: una coincidencia suelta no se entiende sin su pregunta o su respuesta."""
        allowed = " AND messages.private = 0 AND captures.token IS NULL" if shareable else ""
        where = f"WHERE messages.role IN ('user','assistant'){allowed} AND messages.id "
        previous = self.db.execute(self._MESSAGE_ROW + where + "< ? ORDER BY messages.id DESC LIMIT 1", (message_id,)).fetchone()
        following = self.db.execute(self._MESSAGE_ROW + where + "> ? ORDER BY messages.id LIMIT 1", (message_id,)).fetchone()
        return [_message_view(row) for row in (previous, following) if row]

    def spoken_line(self, message_id):
        """Lo que Rina dijo en ese mensaje, para repetirlo. Solo los suyos tienen voz."""
        row = self.db.execute("SELECT role, text FROM messages WHERE id = ? AND role = 'assistant'", (message_id,)).fetchone()
        if not row:
            return None
        try:
            data = json.loads(row["text"])
            return {"expression": data.get("expression", "neutral"), "ja": data["ja"], "es": data["es"]}
        except (json.JSONDecodeError, KeyError, TypeError):
            return None

    def delete_day(self, day):
        """Borra la conversación de un día y su resumen. Fuerza el volcado del WAL para que no quede allí."""
        cursor = self.db.execute("DELETE FROM messages WHERE date(created_at, 'localtime') = ?", (day,))
        self.db.execute("DELETE FROM summaries WHERE scope = 'day' AND scope_key = ?", (day,))
        self.db.commit()
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return cursor.rowcount

    def add_capture(self, token, game, ja, es, detail):
        self.db.execute("INSERT INTO captures (token, game, ja, es, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                        (token, game, ja, es, detail, _now()))
        self.db.commit()

    def link_capture(self, token, message_id):
        self.db.execute("UPDATE captures SET message_id = ? WHERE token = ?", (message_id, token))
        self.db.commit()

    def captures(self):
        rows = self.db.execute("SELECT token, game, ja, es, detail, created_at AS at, date(created_at, 'localtime') AS day "
                               "FROM captures ORDER BY created_at DESC, rowid DESC").fetchall()
        return [dict(row) for row in rows]

    def captures_of_day(self, day):
        return [row["token"] for row in self.db.execute("SELECT token FROM captures WHERE date(created_at, 'localtime') = ?", (day,))]

    def captures_before(self, moment):
        return [row["token"] for row in self.db.execute("SELECT token FROM captures WHERE created_at < ?", (moment.isoformat(timespec="seconds"),))]

    def capture_tokens(self):
        return {row["token"] for row in self.db.execute("SELECT token FROM captures")}

    def delete_capture(self, token):
        cursor = self.db.execute("DELETE FROM captures WHERE token = ?", (token,))
        self.db.commit()
        return cursor.rowcount > 0

    def add_todo(self, text):
        cursor = self.db.execute("INSERT INTO todos (text, created_at) VALUES (?, ?)", (text, _now()))
        self.db.commit()
        return cursor.lastrowid

    def todos(self):
        """Pendientes sin hacer, del más antiguo al más nuevo."""
        return [dict(row) for row in self.db.execute("SELECT id, text, date(created_at, 'localtime') AS day FROM todos WHERE done_at IS NULL ORDER BY id")]

    def complete_todo(self, todo_id):
        self.db.execute("UPDATE todos SET done_at = ? WHERE id = ? AND done_at IS NULL", (_now(), todo_id))
        self.db.commit()

    def delete_todo(self, todo_id):
        self.db.execute("DELETE FROM todos WHERE id = ?", (todo_id,))
        self.db.commit()

    def game_stats(self, today, days=14):
        """Por juego: total, partidas, la más larga, la última vez y los últimos días, de lo más reciente a lo más antiguo."""
        rows = self.db.execute(
            "SELECT name, SUM(duration_s) AS seconds, COUNT(*) AS sessions, MAX(duration_s) AS longest, MAX(local_date) AS last_day "
            "FROM events WHERE kind = 'game' GROUP BY name ORDER BY last_day DESC, seconds DESC").fetchall()
        wanted = [today - datetime.timedelta(days=offset) for offset in range(days - 1, -1, -1)]
        result = []
        for row in rows:
            daily = {item["local_date"]: item["seconds"] or 0 for item in self.db.execute(
                "SELECT local_date, SUM(duration_s) AS seconds FROM events WHERE kind = 'game' AND name = ? AND local_date >= ? GROUP BY local_date", (row["name"], wanted[0].isoformat()))}
            result.append({**dict(row), "seconds": row["seconds"] or 0, "longest": row["longest"] or 0, "days": [{"day": day.isoformat(), "seconds": daily.get(day.isoformat(), 0)} for day in wanted]})
        return result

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

    def recent_listens(self, limit):
        """Las últimas canciones distintas que se pueden volver a poner, de la más reciente a la más antigua."""
        rows = self.db.execute(
            "SELECT name AS title, project AS artist, json_extract(attrs, '$.album') AS album, json_extract(attrs, '$.video_id') AS video_id, "
            "MAX(started_at) AS started_at FROM events WHERE kind = 'music' AND json_extract(attrs, '$.video_id') IS NOT NULL "
            "GROUP BY video_id ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def delete_listening_history(self):
        cursor = self.db.execute("DELETE FROM events WHERE kind = 'music'")
        self.db.commit()
        return cursor.rowcount

    def add_aoe2_matches(self, rows):
        """Una partida ya guardada no se reescribe, salvo para completar el mapa si aún no lo tenía. Devuelve cuántas son nuevas."""
        before = self.db.total_changes
        self.db.executemany(
            "INSERT OR IGNORE INTO aoe2_matches (id, started_at, ended_at, map, map_id, match_type, civ, won, old_rating, new_rating, players) "
            "VALUES (:id, :started_at, :ended_at, :map, :map_id, :match_type, :civ, :won, :old_rating, :new_rating, :players)",
            [{**row, "players": json.dumps(row["players"], ensure_ascii=False)} for row in rows])
        added = self.db.total_changes - before
        self.db.executemany("UPDATE aoe2_matches SET map_id = :map_id WHERE id = :id AND map_id IS NULL", [{"id": row["id"], "map_id": row["map_id"]} for row in rows])
        self.db.commit()
        return added

    def aoe2_matches(self):
        """De la más reciente a la más antigua."""
        rows = self.db.execute("SELECT * FROM aoe2_matches ORDER BY started_at DESC, id DESC").fetchall()
        return [{**dict(row), "players": json.loads(row["players"])} for row in rows]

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
            # Lo que Rina comentó de una captura describe la pantalla: tampoco sale del PC en un resumen.
            "SELECT id, role, text, created_at FROM messages WHERE private = 0 AND role IN ('user','assistant') "
            "AND created_at >= ? AND id NOT IN (SELECT message_id FROM captures WHERE message_id IS NOT NULL) ORDER BY id",
            (start.isoformat(timespec="seconds"),)).fetchall()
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

    def delete_play_history(self, name):
        """Borra el tiempo jugado de un juego. Una partida en curso se conserva: sigue contándose."""
        cursor = self.db.execute("DELETE FROM events WHERE kind = 'game' AND name = ? AND outcome != 'running'", (name,))
        self.db.commit()
        return cursor.rowcount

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
