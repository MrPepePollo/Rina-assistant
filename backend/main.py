"""Servidor local de Rina. Solo acepta conexiones de la propia aplicación y de su línea de comandos."""
import asyncio
import datetime
import json
import logging
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from core.logs import setup_logging

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    # Antes de los demás imports, para que también quede registrado si alguno falla.
    setup_logging(os.environ.get("RINA_LOGS", ROOT / "data" / "logs"))

from fastapi import FastAPI, Header, HTTPException, Request, Response, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field

from claude.cli import ClaudeCli
from core.delegate import Delegate
from core.delegate import load_config as load_claude_config
from core.game_comments import CommentBank
from core.games import GameDirector
from core.games import load_config as load_games_config
from core.orchestrator import Orchestrator
from core.recall import RecallDirector
from core.releases import ReleaseTracker
from core.aoe2 import Aoe2Director
from core.sports import SportsDirector
from core.upcoming import UpcomingDirector
from core.upcoming import load_config as load_upcoming_config
from core.initiative import InitiativeDirector
from core.music import MusicDirector
from core.persona import character_prompt, load_board_calls
from core.summaries import DailySummary
from core.whatsapp import build_channel
from core.widgets import BoardDirector
from llm.ollama import OllamaClient
from discord_bot.bot import build_bot, run_bot
from memory.backups import BackupError, backup_database
from memory.captures import CaptureStore
from memory.store import MemoryStore
from stt.whisper import SpeechError, Transcriber
from tools.games import launch, load_catalog, scan_running
from tools.music import PearClient, PearDenied, PearUnavailable
from tools.presence import capture_screen, idle_seconds
from tools.media import MediaError, MediaStore
from tools.anime import AniListClient
from tools.aoe2 import Aoe2Client, GameFiles, find_install
from tools.feeds import FeedCache
from tools.game_stores import GameStores
from tools.sports import SportsClient
from tts.voicevox import NO_STYLE, RINA_STYLE, VoicevoxClient

LOG = logging.getLogger("rina")
CONFIG = json.loads((ROOT / "config" / "assistant.json").read_text(encoding="utf-8"))
VOICE = json.loads((ROOT / "config" / "voice.json").read_text(encoding="utf-8"))
MUSIC_POLL_S = 15
SPEECH_CHECK_S = 60
BACKUP_FIRST_DELAY_S = 60
BACKUP_CHECK_S = 3600
CAPTURES_CHECK_S = 3600
SPORTS_FIRST_DELAY_S = 30
SPORTS_CHECK_S = 60
AOE2_FIRST_DELAY_S = 45


class Voice:
    def __init__(self):
        self.client = VoicevoxClient(CONFIG["voicevox_url"])
        self.style = RINA_STYLE if VOICE["use_style_filter"] else NO_STYLE

    def speak(self, text, slow=1.0):
        return self.client.speak(text, VOICE["speaker"], self.style, pitch_scale=VOICE["pitch_scale"], slow=slow)

    def reading(self, text):
        return self.client.reading(text, VOICE["speaker"])


def build_orchestrator():
    llm = OllamaClient(CONFIG["ollama_url"], CONFIG["model"], CONFIG["keep_alive"], CONFIG["num_ctx"], CONFIG["temperature"])
    memory = MemoryStore(os.environ.get("RINA_DATABASE", str(ROOT / CONFIG["database"])))
    config = load_games_config()
    media = MediaStore(os.environ.get("RINA_MEDIA", ROOT / "data" / "cache" / "media"))
    claude = ClaudeCli()  # Una sola instancia: todas las consultas a Claude hacen la misma cola.
    claude_config = load_claude_config()
    expressions = {"neutral", *load_board_calls()}
    bank = CommentBank(os.environ.get("RINA_COMMENTS", ROOT / "data" / "comentarios"), claude, config["bank_model"], expressions)
    # RINA_NO_LAUNCH evita abrir juegos de verdad en las pruebas de punta a punta.
    launcher = (lambda game: None) if os.environ.get("RINA_NO_LAUNCH") else launch
    speech = json.loads((ROOT / "config" / "speech.json").read_text(encoding="utf-8"))
    catalog = load_catalog(config)
    speech["hotwords"] += "".join(f", {game.name}" for game in catalog.games.values())  # Así oye bien los títulos que tienes.
    stt = Transcriber(speech, os.environ.get("RINA_MODELS", ROOT / "data" / "models"))

    async def free_memory():
        """Antes de una partida: el LLM libera VRAM y Whisper, memoria."""
        stt.unload()
        await llm.unload()

    games = GameDirector(memory, launcher=launcher, bank=bank, unload=free_memory, config=config,
                         catalog_loader=lambda: load_catalog(config), system_prompt=character_prompt, media=media)
    def current_game():
        return next((session.game.name for session in games.sessions.values()), None)

    captures = CaptureStore(memory, os.environ.get("RINA_CAPTURES", ROOT / "data" / "capturas"), CONFIG["captures_keep_days"])
    delegate = Delegate(memory, claude, expressions, claude_config, character_prompt, media=media, capture=capture_screen, current_game=current_game, captures=captures)
    pear = PearClient(os.environ.get("RINA_PEAR_TOKEN", ROOT / "data" / "pear.token"))
    music = MusicDirector(memory, pear, media=media)
    bot = build_bot(pear)
    if bot:
        music.is_broadcasting = lambda: bot.broadcasting
    aoe2_client = Aoe2Client()
    aoe2 = Aoe2Director(memory, aoe2_client, GameFiles(find_install(aoe2_client.config["steam_app"]), aoe2_client.config["language"]), media=media)
    sports = SportsClient()  # Un solo cliente: la caché de tablas y calendarios se comparte.
    releases = ReleaseTracker(memory, delegate)
    upcoming_config = load_upcoming_config()
    upcoming = UpcomingDirector(memory, AniListClient(), GameStores(upcoming_config["country"], wiki_contact=upcoming_config["wikipedia_contact"]), releases, games, media, upcoming_config,
                                FeedCache(os.environ.get("RINA_FEEDS", ROOT / "data" / "cache" / "feeds")))
    orchestrator = Orchestrator(llm, Voice(), memory, CONFIG["history_messages"], games=games, delegate=delegate, music=music,
                                tablero=BoardDirector(sports, media=media), stt=stt,
                                initiative=InitiativeDirector(memory, idle_reader=idle_seconds), recall=RecallDirector(memory, captures),
                                sports=SportsDirector(memory, sports, media=media, delegate=delegate), releases=releases, aoe2=aoe2, upcoming=upcoming,
                                router=CONFIG.get("router", True))
    orchestrator.apps.bot = bot
    if bot:
        bot.speak = orchestrator.voice.speak
    orchestrator.media = media
    orchestrator.summary = DailySummary(memory, claude, claude_config)
    orchestrator.whatsapp = orchestrator.sports.relay = build_channel(orchestrator, idle_seconds)
    return orchestrator


async def watch_games(orchestrator):
    """Detecta partidas también cuando se abren desde Steam o Lutris, no solo a través de Rina."""
    games = orchestrator.games
    if not games.catalog:
        return
    while True:
        running = await asyncio.to_thread(scan_running, games.catalog)
        games.tick(running)
        await asyncio.sleep(games.config["poll_seconds"])


def load_token():
    """Lee o crea el token de `rina`. Una página web no puede leerlo, así que no puede hacerla hablar."""
    path = Path(os.environ.get("RINA_TOKEN_FILE", ROOT / "data" / "event.token"))
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return path.read_text(encoding="ascii").strip()
    token = secrets.token_urlsafe(32)
    with os.fdopen(descriptor, "w", encoding="ascii") as file:
        file.write(token)
    return token


async def watch_summaries(orchestrator):
    """Comprueba cada hora, pero DailySummary solo llama a Claude una vez al día."""
    summary = getattr(orchestrator, "summary", None)
    if summary is None:
        return
    await asyncio.sleep(summary.config["summary_first_delay_seconds"])
    while True:
        await summary.run_if_due()
        await asyncio.sleep(summary.config["summary_check_seconds"])


async def watch_backups(orchestrator):
    """Comprueba cada hora, pero solo hay una copia al día. Se guardan junto a la base de datos."""
    await asyncio.sleep(BACKUP_FIRST_DELAY_S)
    while True:
        await run_backup(orchestrator.memory.path)
        await asyncio.sleep(BACKUP_CHECK_S)


async def watch_captures(orchestrator):
    """Las capturas caducan aunque nadie abra el widget."""
    while True:
        try:
            orchestrator.recall.captures.purge()
        except (sqlite3.Error, OSError) as exc:
            LOG.error("No se pudieron caducar las capturas", exc_info=exc)
        await asyncio.sleep(CAPTURES_CHECK_S)


async def watch_sports(orchestrator):
    """Avisa de partidos, lanzamientos, capítulos y ofertas. Un fallo aquí no debe apagar los avisos del resto del día."""
    await asyncio.sleep(SPORTS_FIRST_DELAY_S)
    while True:
        for tick in (orchestrator.sports.tick, orchestrator.releases.tick, orchestrator.upcoming.tick):
            try:
                await tick()
            except Exception as exc:
                LOG.error("Fallaron los avisos", exc_info=exc)
        await asyncio.sleep(SPORTS_CHECK_S)


async def watch_aoe2(orchestrator):
    """La API solo da las últimas 10 partidas de cada modo: guardarlas seguido evita perder alguna."""
    await asyncio.sleep(AOE2_FIRST_DELAY_S)
    while True:
        try:
            await orchestrator.aoe2.tick()
        except Exception as exc:
            LOG.error("Falló la consulta de AoE2", exc_info=exc)
        client = orchestrator.aoe2.client
        await asyncio.sleep(client.config["sync_minutes"] * 60 if client else AOE2_FIRST_DELAY_S)


async def watch_banks(orchestrator):
    """Prepara comentarios para todos los juegos, uno cada cierto tiempo: cada banco es una consulta a Claude."""
    games = orchestrator.games
    bank = games.bank
    if bank is None or bank.claude is None or games.system_prompt is None:
        return
    while True:
        await asyncio.sleep(CONFIG["bank_every_minutes"] * 60)
        missing = next((game for game in games.catalog.games.values() if not bank.has_bank(game) and game.id not in bank.requested), None)
        if missing:
            await bank.ensure(missing, games.system_prompt())


async def run_backup(database):
    try:
        copy = await asyncio.to_thread(backup_database, database, Path(database).parent / "backups", CONFIG["backups_keep"])
    except (sqlite3.Error, OSError, BackupError) as exc:
        LOG.error("No se pudo hacer la copia de seguridad", exc_info=exc)  # Se reintenta en la próxima comprobación.
    else:
        if copy:
            LOG.info("Copia de seguridad: %s", copy.name)


async def watch_initiative(orchestrator):
    """Cada minuto Rina decide si dice algo. La lectura de inactividad es un proceso externo: va fuera del bucle."""
    initiative = orchestrator.initiative
    await asyncio.sleep(initiative.config["first_check_seconds"])
    while True:
        await asyncio.to_thread(initiative.tick)
        await asyncio.sleep(initiative.config["check_seconds"])


async def watch_speech(orchestrator):
    """Whisper ocupa memoria: se descarga si lleva un rato sin usarse."""
    if orchestrator.stt is None:
        return
    while True:
        await asyncio.sleep(SPEECH_CHECK_S)
        await asyncio.to_thread(orchestrator.stt.unload_if_idle)


async def watch_music(orchestrator):
    """Registra lo que suena. Sin autorización previa no hace nada: el diálogo de Pear solo se abre si Sebas pide música."""
    music = orchestrator.music
    if music.client is None:
        return
    last_video = None
    while True:
        try:
            song = await music.client.song(may_authorize=False)
            music.tick(song)
            video = (song or {}).get("videoId")
            if video != last_video:
                last_video = video
                await asyncio.to_thread(orchestrator.initiative.song_changed, song)
        except (PearUnavailable, PearDenied):
            music.tick(None)
        await asyncio.sleep(MUSIC_POLL_S)


def log_failure(task):
    """Sin esto, el error de una tarea no se ve hasta que Python la libera, a veces al cerrar."""
    if not task.cancelled() and task.exception():
        LOG.error("Falló la tarea %s", task.get_name(), exc_info=task.exception())


def start_task(coroutine, name=None):
    task = asyncio.create_task(coroutine, name=name)
    task.add_done_callback(log_failure)
    return task


@asynccontextmanager
async def lifespan(app):
    app.state.orchestrator = build_orchestrator()
    app.state.token = load_token()
    watchers = [start_task(watch(app.state.orchestrator), watch.__name__)
                for watch in (watch_games, watch_summaries, watch_music, watch_speech, watch_initiative, watch_backups, watch_captures, watch_sports, watch_aoe2, watch_banks)]
    bot = app.state.orchestrator.apps.bot
    if bot:
        watchers.append(start_task(run_bot(bot), "discord"))
    whatsapp = app.state.orchestrator.whatsapp
    if whatsapp:
        watchers.append(start_task(whatsapp.run(), "whatsapp"))
    LOG.info("Backend listo")
    yield
    LOG.info("Backend detenido")
    for watcher in watchers:
        watcher.cancel()
    if bot:
        await bot.close()
    if whatsapp:
        await whatsapp.close()
    await app.state.orchestrator.delegate.close()
    if app.state.orchestrator.music.client:
        await app.state.orchestrator.music.client.close()
    if app.state.orchestrator.tablero.sports:
        await app.state.orchestrator.tablero.sports.close()
    if app.state.orchestrator.aoe2.client:
        await app.state.orchestrator.aoe2.client.close()
    await app.state.orchestrator.upcoming.close()
    if getattr(app.state.orchestrator, "media", None):
        await app.state.orchestrator.media.close()
    await app.state.orchestrator.llm.close()
    app.state.orchestrator.memory.close()


app = FastAPI(title="Rina", lifespan=lifespan)


class CommandEvent(BaseModel):
    via: Literal["hook", "run"]
    command: str
    exit_code: int
    seconds: float = Field(ge=0)
    cwd: str = ""
    tail: str = ""


class LogEvent(BaseModel):
    name: str
    tail: str = Field(min_length=1)


class ClaudeCodeEvent(BaseModel):
    event: str = Field(min_length=1, max_length=40)
    session: str = Field(min_length=1, max_length=80)
    project: str = Field(default="", max_length=120)
    tool: str = Field(default="", max_length=120)
    notification: str = Field(default="", max_length=40)
    error: str = Field(default="", max_length=40)


def require_token(request: Request, token: str):
    if not secrets.compare_digest(token.encode(), request.app.state.token.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED)


@app.get("/health")
async def health():
    return {"ok": True}


@app.post("/events/command", status_code=status.HTTP_202_ACCEPTED)
async def command_event(event: CommandEvent, request: Request, x_rina_token: str = Header(default="")):
    require_token(request, x_rina_token)
    result = request.app.state.orchestrator.record_command(
        event.command, event.exit_code, event.seconds, event.cwd, event.tail, event.via)
    return {"result": result}


@app.post("/events/log", status_code=status.HTTP_202_ACCEPTED)
async def log_event(event: LogEvent, request: Request, x_rina_token: str = Header(default="")):
    require_token(request, x_rina_token)
    return {"result": request.app.state.orchestrator.record_log(event.name, event.tail)}


@app.post("/events/claude", status_code=status.HTTP_202_ACCEPTED)
async def claude_code_event(event: ClaudeCodeEvent, request: Request, x_rina_token: str = Header(default="")):
    """Lo envían los hooks de Claude Code con `rina claude-hook`."""
    require_token(request, x_rina_token)
    request.app.state.orchestrator.claude_code.record(event.event, event.session, event.project, event.tool, event.notification, event.error)
    return {"result": "recorded"}


@app.get("/claude-code")
async def claude_code_view(request: Request, x_rina_token: str = Header(default="")):
    require_token(request, x_rina_token)
    return request.app.state.orchestrator.claude_code.view()


@app.post("/events/show", status_code=status.HTTP_202_ACCEPTED)
async def show_event(request: Request, x_rina_token: str = Header(default="")):
    require_token(request, x_rina_token)
    request.app.state.orchestrator.games.dismiss()
    return {"result": "shown"}


@app.post("/events/toggle", status_code=status.HTTP_202_ACCEPTED)
async def toggle_event(request: Request, x_rina_token: str = Header(default="")):
    """`rina alternar`: muestra u oculta a Rina."""
    require_token(request, x_rina_token)
    request.app.state.orchestrator.notices.put_nowait({"toggle": True})
    return {"result": "queued"}


@app.post("/events/look", status_code=status.HTTP_202_ACCEPTED)
async def look_event(request: Request, x_rina_token: str = Header(default="")):
    """`rina mira`: captura la pantalla y se la enseña a Claude. Solo se llega aquí si Sebas lo pide."""
    require_token(request, x_rina_token)
    request.app.state.orchestrator.notices.put_nowait({"look": True})
    return {"result": "queued"}


@app.post("/events/listen", status_code=status.HTTP_202_ACCEPTED)
async def listen_event(request: Request, x_rina_token: str = Header(default="")):
    """`rina escucha`: empieza o termina de escuchar sin que la ventana tenga el foco."""
    require_token(request, x_rina_token)
    request.app.state.orchestrator.notices.put_nowait({"listen": True})
    return {"result": "queued"}


@app.get("/memory")
async def memory_view(request: Request, x_rina_token: str = Header(default="")):
    require_token(request, x_rina_token)
    memory = request.app.state.orchestrator.memory
    today = datetime.datetime.now().date()
    return {"private": memory.private, "preferences": memory.preferences(), "summaries": memory.summaries(),
            "music_log": memory.get_setting("music_log") != "off", "artists": memory.listening_totals(today - datetime.timedelta(days=30), today)[:10]}


@app.delete("/memory/music")
async def memory_delete_music(request: Request, x_rina_token: str = Header(default="")):
    require_token(request, x_rina_token)
    return {"result": request.app.state.orchestrator.memory.delete_listening_history()}


@app.delete("/memory/summaries/{summary_id}")
async def memory_delete_summary(summary_id: int, request: Request, x_rina_token: str = Header(default="")):
    require_token(request, x_rina_token)
    if not request.app.state.orchestrator.memory.delete_summary(summary_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return {"result": "deleted"}


@app.delete("/memory/preferences")
async def memory_delete_preference(key: str, request: Request, x_rina_token: str = Header(default="")):
    require_token(request, x_rina_token)
    if not request.app.state.orchestrator.memory.delete_preference(key):
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return {"result": "deleted"}


@app.get("/media/{media_id}")
async def media_file(media_id: str, request: Request):
    """Solo sirve imágenes que el propio backend registró. Las cabeceras permiten a la app leerlas para pasarlas a puntos."""
    media = getattr(request.app.state.orchestrator, "media", None)
    if media is None or not media_id.isalnum():
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    try:
        data, media_type = await media.get(media_id)
    except MediaError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND) from exc
    return Response(data, media_type=media_type, headers={
        "Access-Control-Allow-Origin": CONFIG["allowed_origins"][0], "Cross-Origin-Resource-Policy": "cross-origin",
        "X-Content-Type-Options": "nosniff", "Cache-Control": "max-age=86400"})


@app.get("/captures/{token}")
async def capture_file(token: str, request: Request):
    """Solo para la app: su identificador aleatorio se entrega por el WebSocket, que también comprueba el origen."""
    origin = request.headers.get("origin")
    data = request.app.state.orchestrator.recall.captures.read(token) if origin in CONFIG["allowed_origins"] else None
    if data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return Response(data, media_type="image/png", headers={
        "Access-Control-Allow-Origin": origin, "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


@app.websocket("/ws")
async def chat(socket: WebSocket):
    # Sin esto, cualquier página abierta en el navegador podría conectarse a localhost.
    if socket.headers.get("origin") not in CONFIG["allowed_origins"]:
        await socket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    await socket.accept()
    orchestrator: Orchestrator = socket.app.state.orchestrator
    orchestrator.initiative.connected = True
    # Con el icono: quien abre a Rina durante una partida quiere verla. Una reconexión no lleva este dato y sigue oculta.
    if socket.query_params.get("show") == "1" and orchestrator.games.active:
        orchestrator.games.dismiss()
    if orchestrator.initiative.quiet():
        await socket.send_json({"type": "quiet_state", "on": True})
    if orchestrator.games.active:  # La app se reabrió en plena partida.
        await socket.send_json({"type": "game_mode", "on": True})
    current: asyncio.Task | None = None
    # Un aviso no se mezcla con una respuesta en curso: el JSON y su audio deben llegar seguidos.
    turn = asyncio.Lock()

    async def cancel_current():
        nonlocal current
        if current and not current.done():
            current.cancel()
            try:
                await current
            except asyncio.CancelledError:
                pass
        current = None

    async def run(text):
        try:
            async with turn:
                await orchestrator.handle(text, socket.send_json, socket.send_bytes)
        except (WebSocketDisconnect, RuntimeError):
            pass

    async def run_voice(pcm):
        try:
            async with turn:
                await orchestrator.handle_voice(pcm, socket.send_json, socket.send_bytes)
        except (WebSocketDisconnect, RuntimeError):
            pass

    async def deliver_notices():
        while True:
            item = await orchestrator.notices.get()
            try:
                async with turn:
                    await orchestrator.deliver(item, socket.send_json, socket.send_bytes)
            except (WebSocketDisconnect, RuntimeError):
                return

    side_tasks = set()

    def in_background(coroutine):
        # Consultar Pear o ESPN no debe frenar la lectura de mensajes, como una cancelación.
        task = start_task(coroutine)
        side_tasks.add(task)
        task.add_done_callback(side_tasks.discard)

    async def refresh_widget(widget_id, spec):
        try:
            widget = await orchestrator.tablero.refresh(spec) if orchestrator.tablero.sports and isinstance(spec, dict) else None
            await socket.send_json({"type": "widget_update", "id": widget_id, "widget": widget})
        except (WebSocketDisconnect, RuntimeError):
            pass

    async def replay_message(message_id):
        try:
            async with turn:
                await orchestrator.replay(message_id, socket.send_json, socket.send_bytes)
        except (WebSocketDisconnect, RuntimeError):
            pass

    async def send_memory(message):
        """Tras borrar, la misma respuesta deja el widget al día."""
        view = message.get("view")
        await socket.send_json({"type": "memory_data", "view": view, "seq": message.get("seq"),
                                "data": orchestrator.recall.view(view, message.get("day"), message.get("query"), message.get("page"))})

    async def send_sports(message):
        """Puede tardar: buscar noticias con Claude lleva medio minuto. La app ignora lo que ya no está mirando."""
        try:
            if message.get("action"):
                await orchestrator.sports.act(message.get("action"), message.get("id"))
            data = await orchestrator.sports.view(message.get("league"), message.get("tab"), message.get("query"), bool(message.get("force")))
            await socket.send_json({"type": "memory_data", "view": "sports", "seq": message.get("seq"), "data": data})
        except (WebSocketDisconnect, RuntimeError):
            pass

    async def send_music(message):
        """Volver a poner una canción espera a que Pear la tenga en la cola: puede tardar unos segundos."""
        try:
            data = await orchestrator.music.idle_view(message.get("action"), message.get("id"))
            await socket.send_json({"type": "memory_data", "view": "song", "seq": message.get("seq"), "data": data})
        except (WebSocketDisconnect, RuntimeError):
            pass

    async def send_today(message):
        """Hoy consulta a ESPN y a Pear. Una acción, como tachar un pendiente, responde con la vista ya al día."""
        try:
            today = orchestrator.today
            if message.get("action"):
                today.act(message.get("action"), message.get("target"))
            data = today.games_view() if message.get("view") == "games" else await today.view()
            await socket.send_json({"type": "memory_data", "view": message.get("view"), "seq": message.get("seq"), "data": data})
        except (WebSocketDisconnect, RuntimeError):
            pass

    async def send_upcoming(message):
        """La primera consulta de una temporada tarda un poco. Una acción responde con la vista ya al día."""
        try:
            upcoming = orchestrator.upcoming
            if message.get("action"):
                await upcoming.act(message.get("action"), message.get("target"))
            if message.get("view") == "anime":
                data = await upcoming.anime_view(message.get("tab"), message.get("day"), message.get("season"))
            else:
                data = await upcoming.games_view(message.get("tab"), message.get("month"), message.get("query"))
            await socket.send_json({"type": "memory_data", "view": message.get("view"), "seq": message.get("seq"), "data": data})
        except (WebSocketDisconnect, RuntimeError):
            pass

    async def player_command(action, seconds):
        try:
            await socket.send_json({"type": "player_state", "song": await orchestrator.music.player(action, seconds)})
        except (WebSocketDisconnect, RuntimeError):
            pass

    def preload_speech():
        try:
            orchestrator.stt.preload()
        except SpeechError as exc:
            LOG.warning("Voz: %s", exc)  # Se informa al intentar transcribir.

    notices = start_task(deliver_notices(), "deliver_notices")
    try:
        while True:
            frame = await socket.receive()
            if frame["type"] == "websocket.disconnect":
                raise WebSocketDisconnect(frame.get("code", 1000))
            if frame.get("bytes") is not None:  # Audio del micrófono, solo en memoria.
                await cancel_current()
                current = start_task(run_voice(frame["bytes"]), "run_voice")
                continue
            message = json.loads(frame["text"])
            if message.get("type") == "voice_start":
                await cancel_current()
                if orchestrator.stt is not None:
                    in_background(asyncio.to_thread(preload_speech))
            elif message.get("type") == "user":
                await cancel_current()
                current = start_task(run(str(message.get("text", ""))), "run")
            elif message.get("type") == "quiet":
                orchestrator.initiative.set_quiet(bool(message.get("on")))
                await socket.send_json({"type": "quiet_state", "on": orchestrator.initiative.quiet()})
            elif message.get("type") == "show":
                if orchestrator.games.active:
                    orchestrator.games.dismiss()
            elif message.get("type") == "presence":
                orchestrator.initiative.user_hidden = bool(message.get("hidden"))
            elif message.get("type") == "board":
                orchestrator.board_open = bool(message.get("open"))
            elif message.get("type") == "refresh":
                in_background(refresh_widget(message.get("id"), message.get("spec")))
            elif message.get("type") == "today":
                in_background(send_today(message))
            elif message.get("type") == "upcoming":
                in_background(send_upcoming(message))
            elif message.get("type") == "sports":
                in_background(send_sports(message))
            elif message.get("type") == "music":
                in_background(send_music(message))
            elif message.get("type") == "aoe2":
                await socket.send_json({"type": "memory_data", "view": "aoe2", "seq": message.get("seq"), "data": orchestrator.aoe2.view(message.get("mode"), bool(message.get("force")))})
            elif message.get("type") == "memory":
                await send_memory(message)
            elif message.get("type") == "memory_delete":
                orchestrator.recall.delete(message.get("what"), message.get("target"))
                await send_memory(message)
            elif message.get("type") == "replay" and isinstance(message.get("id"), int):
                await cancel_current()
                current = start_task(replay_message(message["id"]), "replay")
            elif message.get("type") == "player":
                in_background(player_command(message.get("action"), message.get("seconds")))
            elif message.get("type") == "cancel":
                await cancel_current()
                await socket.send_json({"type": "state", "state": "idle"})
    except WebSocketDisconnect:
        await cancel_current()
    finally:
        orchestrator.initiative.connected = False
        notices.cancel()
        for task in side_tasks:
            task.cancel()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=CONFIG["host"], port=CONFIG["port"], log_level="warning", log_config=None)
