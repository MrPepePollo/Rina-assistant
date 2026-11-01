"""Atiende cada mensaje: memoria, modelo, reglas del personaje y voz. Nunca debe tumbar la app."""
import asyncio
import datetime
import json
import logging
import random
import re
import time
import uuid

from core.apps import AppDirector
from core.claude_code import ClaudeCodeDirector
from core.compound import merge_replies, split_orders
from core.delegate import Delegate
from core.recall import RecallDirector
from core.router import Router
from core.releases import ReleaseTracker
from core.aoe2 import Aoe2Director
from core.sports import SportsDirector
from core.today import TodayDirector
from core.upcoming import UpcomingDirector
from core.game_comments import CommentBank
from core.initiative import InitiativeDirector
from core.games import GameDirector
from core.commands import NoticeBank, classify, command_memo, is_interactive, load_bank, load_config
from core.music import MusicDirector
from core.practice import PracticeDirector
from core.widgets import BoardDirector, command_widget, opening_reply
from core.persona import BoardVoice, build_system_prompt, example_messages, fix_gender, limit_ellipsis, load_board_calls, relative_day, reply_schema
from core.redact import clip_tail, redact, safe_tail
from llm.ollama import LlmError
from stt.whisper import SpeechError

REMEMBER = re.compile(r"^\s*(?:rina[,:]?\s*)?(?:recuerda|acuérdate|acuerdate|no olvides)\b\s*(?:de\s+)?(?:que\s+)?(.+?)\s*[.!]?\s*$", re.I)
LLM_FAILURE = {"expression": "gaan", "ja": "ごめん、今、考えられない。", "es": "Perdón, ahora no puedo pensar."}
BAD_REPLY = {"expression": "thinking", "ja": "ごめん、もう一回、言って。", "es": "Perdón, repítelo otra vez."}
MAX_ATTEMPTS = 2
MAX_USER_CHARS = 4000  # Un log pegado no debe desplazar al personaje fuera del contexto del modelo.
MAX_COMMAND_CHARS = 2000
SUMMARIES_IN_PROMPT = 3
ARTISTS_IN_PROMPT = 5
ARTISTS_DAYS = 30
LOG = logging.getLogger("rina")
# «Abre el tablero» no debe confundirse con abrir un juego.
BOARD_FIRST = re.compile(r"\b(?:tablero|board)\b", re.I)
_NO_GAMES = {"resume_window_seconds": 600, "end_misses": 2, "launch_wait_seconds": 600, "brief_session_seconds": 120}


def parse_reply(content, expressions):
    """Devuelve la respuesta validada o None."""
    try:
        data = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    ja, es, expression = data.get("ja"), data.get("es"), data.get("expression")
    if not (isinstance(ja, str) and ja.strip() and isinstance(es, str) and es.strip()):
        return None
    return {"expression": expression if expression in expressions else "neutral", "ja": ja.strip(), "es": es.strip()}


def _utcnow():
    return datetime.datetime.now(datetime.UTC)
# Whisper oye «Irina, pon...» o «Reina, pon...». Sin la coma podría ser otra persona: «Irina es mi amiga».
# «¿Y puedes buscar…?» sigue la conversación, pero es la misma orden. Solo se quita para reconocerla: el historial guarda la frase entera.
LEADING_FILLER = re.compile(r"^\s*¿?\s*(?P<name>rina[,:]?\s*)?¿?\s*(?:(?:y|oye|bueno|entonces|ahora|pues|a ver)[,\s]+)+(?=\S)", re.I)
# Gemma no puede buscar ni tocar la música. Copia estas frases del historial y parece que algo empezó.
PROMISED_ACTION = re.compile(r"\b(?:voy a (?:buscar|investigar|consultar|reproducir)\w*|(?:buscar|investigar|consultar|reproducir)[eé]\b|lo (?:busco|investigo|consulto|reproduzco)\b"
                             r"|(?:voy a )?(?:sub|baj)(?:ir|ar|ir[eé]|ar[eé]|o|e)\s+(?:el\s+)?(?:volumen|sonido|m[uú]sica)|(?:voy a poner|pondr[eé]|pongo)\s+(?:la\s+|esa\s+|esta\s+)?(?:canci[oó]n|m[uú]sica))", re.I)
MISHEARD_NAME = re.compile(r"^(?:irina|erina|arina|reina|lina)\s*[,:]", re.I)


class Orchestrator:
    def __init__(self, llm, voice, memory, history_messages, seed=None, commands=None, games=None, delegate=None, music=None, tablero=None, stt=None, initiative=None, recall=None, sports=None, releases=None, aoe2=None, upcoming=None, router=False):
        self.llm, self.voice, self.memory = llm, voice, memory
        self.history_messages = history_messages
        self.calls = load_board_calls()
        self.schema = reply_schema(self.calls)
        self.expressions = {"neutral", *self.calls}
        self.board = BoardVoice(self.calls, seed)
        self.random = random.Random(seed)
        self.session_id = uuid.uuid4().hex
        self.commands = commands or load_config()
        self.notice_bank = NoticeBank(load_bank(), seed)
        self.notices = asyncio.Queue()
        self.games = games or GameDirector(memory, bank=CommentBank("", None, "", self.expressions, seed=seed), config=_NO_GAMES)
        self.games.notices = self.notices
        self.delegate = delegate or Delegate(memory, expressions=self.expressions, seed=seed)
        self.delegate.notices = self.notices
        self.music = music or MusicDirector(memory, seed=seed)
        self.tablero = tablero or BoardDirector(seed=seed)
        self.board_open = False
        self.stt = stt
        self.practice = PracticeDirector(memory, voice if hasattr(voice, "reading") else None, seed=seed)
        self.initiative = initiative or InitiativeDirector(memory, self.games, self.practice, seed=seed)
        self.initiative.games, self.initiative.practice = self.games, self.practice
        self.initiative.notices = self.notices
        self.recall = recall or RecallDirector(memory, seed=seed)
        self.sports = sports or SportsDirector(memory, seed=seed)
        self.sports.notices, self.sports.initiative = self.notices, self.initiative
        self.releases = releases or ReleaseTracker(memory, seed=seed)
        self.releases.notices, self.releases.initiative = self.notices, self.initiative
        self.upcoming = upcoming or UpcomingDirector(memory, releases=self.releases, games=self.games, seed=seed)
        self.upcoming.notices, self.upcoming.initiative = self.notices, self.initiative
        self.today = TodayDirector(memory, self.sports, self.music, self.releases, seed=seed, upcoming=self.upcoming)
        self.aoe2 = aoe2 or Aoe2Director(memory, seed=seed)
        self.apps = AppDirector(seed=seed)
        self.claude_code = ClaudeCodeDirector(seed=seed)
        self.claude_code.notices, self.claude_code.games = self.notices, self.games
        self.held = []
        self.router = Router(llm, memory, self.music, self.games, self.tablero, self.sports, self.today, self.recall, self.delegate, seed=seed) if router else None
        self.whatsapp = None

    def _remember(self, text, message_id):
        match = REMEMBER.match(text)
        if match:
            value = match.group(1)
            self.memory.set_preference(value.lower()[:80], value, "explicit", message_id)

    def _messages(self, recalled=None):
        remembered = [item["value"] for item in self.memory.preferences()]
        today = datetime.datetime.now().date()
        summaries = [f"{relative_day(item['day'], today)}: {item['text']}" for item in self.memory.summaries(SUMMARIES_IN_PROMPT) if not item["stale"]]
        history = self.memory.recent_messages(self.history_messages)
        # La nota va en el último mensaje: así el inicio del prompt no cambia y Ollama aprovecha su caché.
        now = _utcnow()
        since = now - datetime.timedelta(minutes=self.commands["memo_minutes"])
        memo = command_memo(self.memory.recent_commands(since, self.commands["memo_commands"]), now, self.commands["memo_tail_chars"])
        memo = "\n\n".join(note for note in (memo, self.practice.memo(), recalled) if note)
        if memo and history and history[-1]["role"] == "user":
            history[-1] = {"role": "user", "content": f"{history[-1]['content']}\n\n{memo}"}
        month_ago = today - datetime.timedelta(days=ARTISTS_DAYS)
        artists = [row["artist"] for row in self.memory.listening_totals(month_ago, today)[:ARTISTS_IN_PROMPT]]
        return [
            {"role": "system", "content": build_system_prompt(remembered, summaries, artists)},
            *example_messages(),
            *history,
        ]

    async def _generate(self, recalled=None):
        """Devuelve (respuesta, detalle del fallo). Reintenta una vez si el JSON no sirve."""
        messages = self._messages(recalled)
        for _ in range(MAX_ATTEMPTS):
            try:
                content = await self.llm.chat(messages, self.schema)
            except LlmError as exc:
                return dict(LLM_FAILURE), str(exc)
            reply = parse_reply(content, self.expressions)
            if reply:
                return reply, None
        return dict(BAD_REPLY), "Respuesta del modelo inválida"

    async def _say(self, reply, ja, es, call, failure, llm_ms, send_json, send_bytes, notice=False, silent=False):
        """Sintetiza y envía. El JSON y su audio van juntos: el cliente los empareja por orden."""
        tts_started = time.perf_counter()
        wav, timeline, duration, tts_error = None, [], None, None
        try:
            if not silent:
                options = {"slow": reply["slow"]} if reply.get("slow") else {}
                wav, timeline, duration, _ = await asyncio.to_thread(self.voice.speak, ja, **options)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # El motor puede caer de muchas formas: Rina sigue con subtítulos.
            tts_error = f"La voz no está disponible: {exc.__class__.__name__}"
        tts_ms = round((time.perf_counter() - tts_started) * 1000)

        await send_json({
            "type": "reply",
            "notice": notice,
            "widget": reply.get("widget"),
            "boardAction": reply.get("board_action"),
            "outfit": reply.get("outfit"),
            "expression": reply["expression"],
            "ja": ja,
            "es": es,
            "call": call,
            "timeline": timeline,
            "duration": duration,
            "hasAudio": wav is not None,
            "error": failure or tts_error,
            "llmMs": llm_ms,
            "ttsMs": tts_ms,
        })
        if wav is not None:
            await send_bytes(wav)

    async def _direct(self, order, message_id, may_ask=False):
        """Lo que atiende el código, sin modelo. Devuelve la respuesta, o None. Con `may_ask`, lo dudoso espera al enrutador."""
        return self.initiative.respond(order) or await self.practice.respond(order) or await self.apps.respond(order) or (await self.tablero.respond(order) if BOARD_FIRST.search(order) else None) \
            or self.recall.respond(order, message_id) or await self.aoe2.respond(order) or await self.today.respond(order) or await self.upcoming.respond(order) or self.releases.respond(order) or await self.sports.respond(order) or self.delegate.respond(order) or self.games.respond(order) \
            or await self.music.respond(order, may_ask) or await self.tablero.respond(order) or self.music.unclear(order)

    async def _several(self, orders, message_id):
        """Una tras otra, en el orden dicho. La que nadie reconoce se dice: Gemma prometería algo que no pasa."""
        replies = []
        for order in orders:
            reply = await self._direct(order, message_id)
            replies.append(reply if reply and "recall" not in reply else self.apps.unknown(order))
        return merge_replies(replies)

    async def handle(self, text, send_json, send_bytes):
        """Procesa un mensaje. Cancelar la tarea interrumpe la generación sin guardar la respuesta."""
        text = MISHEARD_NAME.sub("Rina,", clip_tail(redact(text.strip()), MAX_USER_CHARS), count=1)
        if not text:
            return
        started = time.perf_counter()
        await send_json({"type": "state", "state": "thinking"})
        self.initiative.note_chat()
        message_id = self.memory.add_message(self.session_id, "user", text, "es")
        self._remember(text, message_id)

        order = LEADING_FILLER.sub(lambda match: match["name"] or "", text, count=1)
        answered = await self.router.answer_pending(order) if self.router else None
        if answered:
            await self._say_direct(answered, send_json, send_bytes)
            return
        # En la práctica de japonés lo que se dice es una frase por repetir, no órdenes.
        orders = None if self.practice.active else split_orders(order)
        # En partida no se carga a Gemma, así que ahí manda la regla, igual que sin enrutador.
        may_ask = self.router is not None and not orders and not self.games.active and not self.practice.active
        direct = await self._several(orders, message_id) if orders else await self._direct(order, message_id, may_ask)
        recalled = direct if direct and "recall" in direct else None
        # «No entendí» es lo último que se dice: antes el enrutador puede saber qué se pidió.
        tentative = direct if direct and direct.get("unclear") and not orders else None
        if direct and not recalled and not tentative:
            await self._say_direct(direct, send_json, send_bytes)
            return

        if self.games.active:
            # Cargar Gemma quitaría VRAM al juego: en partida solo se atienden órdenes directas.
            line = self.recall.found_in_game(recalled) if recalled else tentative or {**self.practice.line("game_busy"), "plain": True}
            await self._say_direct(line, send_json, send_bytes)
            return

        routed = await self.router.route(order, message_id) if self.router and not recalled and not orders and not self.practice.active else None
        if not routed and may_ask and self.router.failed:  # Sin Ollama, «pon Dream On» debe seguir funcionando como siempre.
            routed = await self.music.respond(order)
        if routed and "recall" in routed:
            recalled = routed
        elif routed or tentative:
            await self._say_direct(routed or tentative, send_json, send_bytes)
            return

        reply, failure = await self._generate(recalled["recall"] if recalled else None)
        llm_ms = round((time.perf_counter() - started) * 1000)

        if failure is None and PROMISED_ACTION.search(reply["es"]):
            LOG.info("Gemma prometió una acción que no puede hacer")
            reply = self.delegate.cant_do()
        if failure is None:
            reply["ja"] = limit_ellipsis(reply["ja"], self.random)
            reply["es"] = fix_gender(reply["es"])
            if recalled and recalled["add_date"]:  # La fecha la pone el código, no el modelo.
                reply["ja"] = f"{recalled['lead_ja']}の話。{reply['ja']}"
                reply["es"] = f"Fue {recalled['lead_es']}. {reply['es']}"
            self.memory.add_message(self.session_id, "assistant", json.dumps(reply, ensure_ascii=False))
            ja, es, call = self.board.apply(reply["expression"], reply["ja"], reply["es"])
        else:
            ja, es, call = reply["ja"], reply["es"], None
        if recalled:
            reply = {**reply, "widget": recalled["widget"]}

        await self._say(reply, ja, es, call, failure, llm_ms, send_json, send_bytes)

    async def replay(self, message_id, send_json, send_bytes):
        """Vuelve a decir un mensaje del historial. El audio nunca se guardó: se sintetiza de nuevo, y no cuenta como conversación."""
        line = self.memory.spoken_line(message_id)
        if line:
            await self._say(line, line["ja"], line["es"], None, None, 0, send_json, send_bytes)

    async def _say_direct(self, reply, send_json, send_bytes, notice=False, silent=False):
        """Lo que decide el código, sin modelo: abrir juegos, avisos y datos."""
        if "quiet" in reply:
            await send_json({"type": "quiet_state", "on": reply["quiet"]})
        message_id = self.memory.add_message(self.session_id, "assistant", json.dumps(
            {key: reply[key] for key in ("expression", "ja", "es")}, ensure_ascii=False))
        if reply.get("capture"):
            self.memory.link_capture(reply["capture"], message_id)
        if self.games.active:  # El tablero no se abre sobre el juego: queda en la lista para después.
            reply = {**reply, "board_action": None}
            if reply.get("widget"):
                reply["widget"] = {**reply["widget"], "open": False}
        action = reply.get("board_action")
        widget = reply.get("widget")
        opens = action == "open" or (widget is not None and widget.get("open"))
        if action == "close":
            self.board_open = False
        if opens:
            already_open, self.board_open = self.board_open, True
        if reply.get("plain"):
            ja, es, call = reply["ja"], reply["es"], None  # En la práctica se escucha la frase, sin anuncios.
        elif opens and not already_open:
            announced = opening_reply(reply)
            ja, es, call = announced["ja"], announced["es"], None
        else:
            ja, es, call = self.board.apply(reply["expression"], reply["ja"], reply["es"])
        await self._say(reply, ja, es, call, None, 0, send_json, send_bytes, notice=notice, silent=silent)

    async def handle_voice(self, pcm, send_json, send_bytes):
        """Del micrófono al flujo normal: lo oído se trata igual que un mensaje escrito. El audio no se guarda."""
        await send_json({"type": "state", "state": "thinking"})
        language = "ja" if self.practice.active else "es"
        try:
            if self.stt is None:
                raise SpeechError("Sin modelo de voz")
            transcript = await asyncio.to_thread(self.stt.transcribe, pcm, language)
        except SpeechError as exc:
            LOG.warning("Voz: %s", exc)
            reply = self.practice.line("stt_failed")
            await self._say(reply, reply["ja"], reply["es"], None, str(exc), 0, send_json, send_bytes)
            return
        await send_json({"type": "heard", "text": transcript.text, "language": language, "ms": transcript.elapsed_ms})
        if not transcript.text:
            reply = self.practice.line("not_heard")
            await self._say(reply, reply["ja"], reply["es"], None, None, 0, send_json, send_bytes)
            return
        await self.handle(transcript.text, send_json, send_bytes)

    def record_command(self, command, exit_code, seconds, cwd, tail, via):
        """Guarda el resultado y encola el aviso. Devuelve qué se hizo con él."""
        command = redact(command.strip())[:MAX_COMMAND_CHARS]
        if via == "hook" and is_interactive(command, self.commands["ignore"], self.commands["ignore_alone"]):
            return "ignored"
        outcome = classify(exit_code, seconds, self.commands["long_seconds"])
        ended_at = _utcnow()
        attrs = {"via": via, "cwd": redact(cwd), "kind": outcome}
        if tail:
            attrs["tail"] = safe_tail(tail)
        event_id = self.memory.add_command_event(
            command, cwd.rstrip("/").rsplit("/", 1)[-1] or None, ended_at - datetime.timedelta(seconds=seconds), ended_at,
            "cancelled" if outcome == "cancelled" else ("ok" if exit_code == 0 else "failed"), exit_code, attrs,
        )
        # Durante la partida Rina no interrumpe: el resultado queda guardado.
        if outcome == "cancelled" or self.games.active:
            return "recorded"
        self.notices.put_nowait({"outcome": outcome, "command": command, "exit_code": exit_code, "seconds": seconds, "queued_at": time.monotonic(), "tail": attrs.get("tail"),
                                 "review": {"name": command, "exit_code": exit_code, "seconds": seconds, "tail": attrs.get("tail"), "cwd": attrs["cwd"]} if attrs.get("tail") and exit_code else None})
        return "queued"

    def record_log(self, name, tail):
        """Un log entregado con `rina log` se trata como si Sebas lo hubiera pegado en el chat."""
        name, tail = redact(name), safe_tail(tail)
        self.delegate.remember_log(name, tail)
        self.notices.put_nowait({"log": f"Mira este log ({name}):\n{tail}", "queued_at": time.monotonic()})
        return "queued"

    async def deliver(self, item, send_json, send_bytes):
        """Dice en voz alta lo que esperaba en la cola. Lo muy viejo se descarta: ya no es un aviso."""
        if "listen" in item:
            await send_json({"type": "listen_toggle"})
            return
        if "game_mode" in item:
            await send_json({"type": "game_mode", "on": item["game_mode"]})
            if not item["game_mode"]:  # Lo que llegó de Claude durante la partida se dice al volver.
                for held in self.held:
                    self.notices.put_nowait({**held, "queued_at": time.monotonic()})
                self.held = []
            return
        if "toggle" in item:
            if not self.games.active:
                await send_json({"type": "toggle_window"})
            return
        if "look" in item:
            reply = self.delegate.look()
            if reply:  # También en partida: con Rina oculta, la voz es lo único que confirma que te oyó.
                await self._say_direct(reply, send_json, send_bytes, notice=True)
            return
        if item.get("initiative") and (self.initiative.quiet() or self.games.active):
            return
        if item.get("claude") and self.games.active:
            if not item.get("now"):
                self.held.append(item)
                return
            # Lo pidió durante la partida: lo dice ya, pero el tablero no tapa el juego.
            if item["say"].get("widget"):
                item = {**item, "say": {**item["say"], "widget": {**item["say"]["widget"], "open": False}}}
        if time.monotonic() - item["queued_at"] > self.commands["notice_max_age_seconds"]:
            return
        if "log" in item:
            await self.handle(item["log"], send_json, send_bytes)
            return
        reply = item.get("say")
        if reply is None:
            reply = {**self.notice_bank.compose(item["outcome"], item["command"], item["exit_code"], item["seconds"]),
                     "widget": command_widget(item["command"], item["exit_code"], item["seconds"], item.get("tail"))}
        if self.whatsapp:  # Antes de ofrecer revisar el log: esa pregunta solo se contesta en el PC.
            self.whatsapp.notify(item, reply)
        if item.get("review") and self.delegate.claude:
            reply = {**reply, "ja": f"{reply['ja']}ログ、見る？", "es": f"{reply['es']} ¿Reviso el log?"}
            self.delegate.offer_review({**item["review"], "at": time.time()})
        # El silencio calla lo no pedido: el aviso se ve en el subtítulo y se guarda, pero sin voz.
        silent = self.initiative.quiet() and not item.get("claude")
        await self._say_direct(reply, send_json, send_bytes, notice=True, silent=silent)
