"""Catálogo de juegos de Steam y Lutris, lanzamiento y detección de procesos. No usa LLM ni comandos libres."""
import difflib
import os
import re
import shutil
import sqlite3
import subprocess
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

STEAM_ROOT = Path.home() / ".local" / "share" / "Steam"
LUTRIS_DB = Path.home() / ".local" / "share" / "lutris" / "pga.db"
PROC = Path("/proc")
# Así lanza Steam cada juego; el proceso vive tanto como la partida.
STEAM_PROCESS = re.compile(rb"SteamLaunch\x00AppId=(\d+)\x00")
LUTRIS_TITLE = re.compile(rb"lutris-wrapper: ([^\x00]+)")
LUTRIS_ARGV = re.compile(rb"lutris-wrapper\x00([^\x00]+)\x00")


@dataclass
class Game:
    id: str
    name: str
    aliases: list[str] = field(default_factory=list)

    @property
    def source(self):
        return self.id.split(":", 1)[0]

    @property
    def ref(self):
        return self.id.split(":", 1)[1]


def normalize(text):
    """Minúsculas, sin acentos ni signos: «Baldur's Gate 3» y «baldurs gate 3» son lo mismo."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    plain = re.sub(r"['’`]", "", plain.lower())
    return " ".join(re.sub(r"[^\w]+", " ", plain).split())


MIN_FUZZY_CHARS = 8
FUZZY_RATIO = 0.85


class Catalog:
    def __init__(self, games):
        self.games = {game.id: game for game in games}
        self.by_lutris_name = {game.name: game.id for game in games if game.source == "lutris"}

    def __bool__(self):
        return bool(self.games)

    def find(self, target):
        """Devuelve los juegos que coinciden, de la coincidencia más exacta a la más amplia."""
        wanted = normalize(target)
        if not wanted:
            return []
        exact = [g for g in self.games.values() if wanted == normalize(g.name) or wanted in map(normalize, g.aliases)]
        if exact:
            return exact
        words = wanted.split()
        found = [g for g in self.games.values() if all(_has_word_start(normalize(g.name), word) for word in words)]
        return found or self._close_to(wanted)

    def named(self, target):
        """Solo el nombre completo o un alias, sin parecidos: para frases donde el verbo no dice que sea un juego."""
        wanted = normalize(target)
        return [g for g in self.games.values() if wanted and (wanted == normalize(g.name) or wanted in map(normalize, g.aliases))]

    def _close_to(self, wanted):
        """Lo que Whisper oye casi bien, como «Football Managear 26». Solo si no hay duda de cuál es."""
        close = {g.id: g for g in self.games.values() for name in [g.name, *g.aliases] if len(name) >= MIN_FUZZY_CHARS and difflib.SequenceMatcher(None, wanted, normalize(name)).ratio() >= FUZZY_RATIO}
        return list(close.values()) if len(close) == 1 else []

    def mentioned_in(self, text):
        """Busca un juego nombrado dentro de una frase: alias o nombre completo, entre palabras."""
        plain = f" {normalize(text)} "
        hits = [g for g in self.games.values() if any(f" {normalize(a)} " in plain for a in [g.name, *g.aliases])]
        return hits[0] if len(hits) == 1 else None


def _has_word_start(name, word):
    return any(part.startswith(word) for part in name.split())


def _steam_games(root):
    games = {}
    try:
        folders = (root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return games
    for library in re.findall(r'"path"\s+"([^"]+)"', folders):
        # Un disco desmontado simplemente no aporta manifiestos.
        for manifest in Path(library, "steamapps").glob("appmanifest_*.acf"):
            try:
                text = manifest.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            appid, name = re.search(r'"appid"\s+"(\d+)"', text), re.search(r'"name"\s+"([^"]+)"', text)
            if appid and name:
                games[f"steam:{appid[1]}"] = name[1]
    return games


def _lutris_games(path):
    """Solo los que corre Lutris: sus entradas de Steam ya vienen de los manifiestos, que son más fiables."""
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            rows = db.execute("SELECT slug, name FROM games WHERE installed = 1 AND runner != 'steam' AND name IS NOT NULL").fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return {}
    return {f"lutris:{slug}": name for slug, name in rows if slug}


def load_catalog(config, steam_root=STEAM_ROOT, lutris_db=LUTRIS_DB):
    found = {**_steam_games(steam_root), **_lutris_games(lutris_db)}
    excluded = [re.compile(pattern) for pattern in config["exclude"]]
    return Catalog([
        Game(game_id, name, config["aliases"].get(game_id, []))
        for game_id, name in found.items() if not any(pattern.search(name) for pattern in excluded)
    ])


def launch_command(game):
    if game.source == "steam" and game.ref.isdigit():
        return [shutil.which("steam") or "steam", f"steam://rungameid/{game.ref}"]
    if game.source == "lutris" and re.fullmatch(r"[\w-]+", game.ref):
        return [shutil.which("lutris") or "lutris", f"lutris:rungame/{game.ref}"]
    raise ValueError(f"Juego no lanzable: {game.id}")


def launch(game):
    """Lanza sin shell y solo con identificadores del catálogo. El juego sobrevive si Rina se cierra."""
    subprocess.Popen(launch_command(game), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, env=launch_env())


def launch_env(environ=None):
    """El juego, y Steam si arranca con él, no deben heredar el entorno virtual del backend ni variables de la app."""
    environ = os.environ if environ is None else environ
    env = {key: value for key, value in environ.items()
           if not key.startswith(("RINA_", "ELECTRON_")) and key not in ("VIRTUAL_ENV", "VIRTUAL_ENV_PROMPT", "UV", "PYTHONHOME", "PYTHONPATH")}
    venv = environ.get("VIRTUAL_ENV")
    if venv and "PATH" in env:
        env["PATH"] = os.pathsep.join(part for part in env["PATH"].split(os.pathsep) if not part.startswith(venv))
    return env


def scan_running(catalog, proc=PROC):
    """Identificadores de los juegos del catálogo que tienen un proceso vivo."""
    running = set()
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            raw = (entry / "cmdline").read_bytes()
        except OSError:
            continue
        steam = STEAM_PROCESS.search(raw)
        if steam:
            running.add(f"steam:{steam[1].decode()}")
        lutris = LUTRIS_TITLE.search(raw) or LUTRIS_ARGV.search(raw)
        if lutris:
            game_id = catalog.by_lutris_name.get(lutris[1].decode("utf-8", "replace"))
            if game_id:
                running.add(game_id)
    return {game_id for game_id in running if game_id in catalog.games}
