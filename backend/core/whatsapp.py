"""Canal de WhatsApp: avisos al celular si Sebas no está y una lista cerrada de consultas de solo lectura.

Lo que llega es un dato: se compara con la lista y nunca alcanza al modelo, a la memoria ni a las órdenes de Rina.
"""
import asyncio
import collections
import datetime
import logging
import os
import time
from pathlib import Path

from core.commands import _minutes_ago, duration_es, short_command
from core.redact import redact
from tools.games import normalize
from tools.whatsapp import CREDENTIALS_PATH, WhatsAppClient, WhatsAppError, WhatsAppRejected, load_config, load_credentials

LOG = logging.getLogger("rina.whatsapp")
MENU = "Puedo decirte: estado, claude, hoy o pendientes."
PRIVATE = "Rina está en modo privado: no envío datos por WhatsApp."
UNAVAILABLE = "No pude leerlo ahora."
TEXT_FIELDS = {"textMessage": ("textMessageData", "textMessage"), "extendedTextMessage": ("extendedTextMessageData", "text")}
MAX_ORDER_CHARS = 64
HOUR_S = 3600


def build_channel(orchestrator, idle_reader, path=None, transport=None):
    """Devuelve el canal, o None si no se activó en las credenciales. Sin canal no se abre ninguna conexión."""
    credentials = load_credentials(Path(path or os.environ.get("RINA_WHATSAPP", CREDENTIALS_PATH)))
    if credentials is None or not (credentials.notices or credentials.orders):
        return None
    return WhatsAppChannel(WhatsAppClient(credentials, transport), credentials, load_config(), orchestrator, idle_reader)


class WhatsAppChannel:
    def __init__(self, client, credentials, config, orchestrator, idle_reader, clock=time.monotonic, wall_clock=time.time):
        self.client, self.config, self.orchestrator, self.idle_reader = client, config, orchestrator, idle_reader
        self.owner_chat, self.notices, self.orders = credentials.owner_chat, credentials.notices, credentials.orders
        self.clock, self.wall_clock = clock, wall_clock
        self.memory = orchestrator.memory
        self.outbox = asyncio.Queue()
        self.sent = collections.deque()
        self.halted = False
        self.last_claude = None
        self.answers = {"estado": self._commands, "comandos": self._commands, "estado de comandos": self._commands, "claude": self._claude, "hoy": self._today, "pendientes": self._todos}

    # Salida

    def _spend(self):
        """Pocos mensajes por hora: una ráfaga automática es lo que más arriesga el número."""
        now = self.clock()
        while self.sent and now - self.sent[0] >= HOUR_S:
            self.sent.popleft()
        if len(self.sent) >= self.config["max_sends_per_hour"]:
            LOG.warning("WhatsApp: se alcanzó el límite de mensajes por hora")
            return False
        self.sent.append(now)
        return True

    async def _send(self, text):
        text = redact(text).strip()[:self.config["max_chars"]]
        if self.halted or not text or not self._spend():
            return False
        try:
            await self.client.send_message(self.owner_chat, text)
        except WhatsAppError as exc:
            LOG.warning("WhatsApp: no se pudo enviar: %s", exc)
            self.halted = isinstance(exc, WhatsAppRejected)
            return False
        return True

    async def _away(self):
        """Si no se sabe si Sebas está, no sale nada: el mensaje pasa por un tercero."""
        if self.memory.private or self.orchestrator.initiative.quiet() or self.orchestrator.games.active:
            return False
        idle = await asyncio.to_thread(self.idle_reader)
        return idle is not None and idle > self.config["away_seconds"]

    def _wanted(self, item):
        """Lista cerrada. Un comentario de la pantalla (`now`) no sale: describe lo que Sebas tenía a la vista."""
        if "outcome" in item:
            return item["seconds"] >= self.orchestrator.commands["long_seconds"]
        return bool(item.get("claude")) and not item.get("now")

    def notify(self, item, reply):
        """Lo llama `deliver` y no espera a la red. Solo sale el subtítulo: el japonés es para la voz."""
        if not self._wanted(item) or self.memory.private:
            return
        text = redact(reply["es"])
        if item.get("claude"):
            self.last_claude = (text, self.clock())
        if self.notices:
            self.outbox.put_nowait(text)

    async def _push(self, text):
        return self.notices and await self._away() and await self._send(text)

    async def relay_goals(self, text):
        """Los goles no pasan por `deliver` si Sebas no está. Devuelve si salió, para que lo no enviado se diga al volver."""
        return bool(await self._push(text))

    # Entrada

    def _order_text(self, body):
        """El texto de Sebas, o None si hay que descartarlo sin responder: otro chat, un grupo, un eco o algo viejo."""
        if not isinstance(body, dict) or body.get("typeWebhook") != "incomingMessageReceived":
            return None
        sender = body.get("senderData")
        if not isinstance(sender, dict) or sender.get("chatId") != self.owner_chat or sender.get("sender") != self.owner_chat:
            LOG.info("WhatsApp: mensaje descartado de otro chat")
            return None
        stamp = body.get("timestamp")
        if not isinstance(stamp, int) or abs(self.wall_clock() - stamp) > self.config["max_order_age_seconds"]:
            return None
        data = body.get("messageData")
        if not isinstance(data, dict) or data.get("typeMessage") not in TEXT_FIELDS:
            return None
        group, field = TEXT_FIELDS[data["typeMessage"]]
        text = data[group].get(field) if isinstance(data.get(group), dict) else None
        return text if isinstance(text, str) else None

    async def _answer(self, text):
        if self.memory.private:
            return PRIVATE
        plain = normalize(text[:MAX_ORDER_CHARS + 1])
        answer = self.answers.get(plain.removeprefix("rina ")) if len(text) <= MAX_ORDER_CHARS else None
        if answer is None:
            return MENU
        try:
            return await answer()
        except Exception as exc:  # ESPN o la base de datos pueden fallar de muchas formas: el sondeo sigue.
            LOG.warning("WhatsApp: no se pudo responder: %s", exc.__class__.__name__)
            return UNAVAILABLE

    async def _commands(self):
        since = datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=1)
        shown = self.config["commands_shown"]
        events = [event for event in self.memory.recent_commands(since, shown * 4) if not event["attrs"].get("private")][:shown]
        if not events:
            return "No hay comandos en las últimas 24 horas."
        now = datetime.datetime.now(datetime.UTC)
        lines = ["Últimos comandos:"]
        for event in events:
            result = "bien" if event["exit_code"] == 0 else f"falló ({event['exit_code']})"
            lines.append(f"- {short_command(event['name'])}: {result}, {duration_es(event['duration_s'])}, hace {_minutes_ago(event['ended_at'], now)} min")
        return "\n".join(lines)

    async def _claude(self):
        jobs = len(self.orchestrator.delegate.jobs)
        lines = [f"Consultas de Claude en curso: {jobs}."]
        if self.last_claude:
            text, at = self.last_claude
            lines.append(f"La última, hace {round((self.clock() - at) / 60)} min: {text}")
        return "\n".join(lines)

    async def _today(self):
        return (await self.orchestrator.today._summary())["es"]

    async def _todos(self):
        todos = self.memory.todos()
        if not todos:
            return "No tienes pendientes."
        shown = self.config["todos_shown"]
        lines = ["Pendientes:", *(f"- {todo['text']}" for todo in todos[:shown])]
        if len(todos) > shown:
            lines.append(f"Y {len(todos) - shown} más.")
        return "\n".join(lines)

    async def poll(self):
        """Una vuelta. Primero se confirma y después se atiende: un fallo al responder no debe repetir la orden."""
        note = await self.client.receive(self.config["receive_timeout_seconds"])
        if note is None:
            return
        if not await self.client.delete(note["receipt"]):
            raise WhatsAppError("no se confirmó la notificación")
        body = note["body"]
        instance = body.get("instanceData") if isinstance(body, dict) else None
        if isinstance(instance, dict) and instance.get("wid") == self.owner_chat:
            # El número vinculado debe ser el secundario: nunca el suyo.
            raise WhatsAppRejected("el número vinculado es el de Sebas")
        text = self._order_text(body)
        if text is not None:
            await self._send(await self._answer(text))

    # Bucles

    async def _run_outbox(self):
        while True:
            await self._push(await self.outbox.get())

    async def _run_inbox(self):
        while not self.halted:
            try:
                await self.poll()
            except WhatsAppRejected as exc:
                LOG.error("WhatsApp: se detiene el canal: %s", exc)
                self.halted = True
            except WhatsAppError as exc:
                LOG.warning("WhatsApp: %s", exc)
                await asyncio.sleep(self.config["retry_seconds"])
            else:
                await asyncio.sleep(self.config["poll_gap_seconds"])

    async def run(self):
        await asyncio.gather(*(loop() for enabled, loop in ((self.notices, self._run_outbox), (self.orders, self._run_inbox)) if enabled))

    async def close(self):
        await self.client.close()
