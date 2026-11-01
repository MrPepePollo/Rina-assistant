"""Órdenes para abrir y cerrar Discord y para llevar al bot al canal. Rina solo dice que lo hizo si de verdad ocurrió."""
import asyncio
import json
import logging
import re
from pathlib import Path

import discord

from core.game_comments import LineBank
from tools.apps import discord_pids, open_discord, stop_discord

ROOT = Path(__file__).resolve().parents[2]
LOG = logging.getLogger("rina.apps")
# Whisper también oye «discor», «discort», «dis cord» y pega el verbo: «abrediscord».
DISCORD = re.compile(r"(?:\b|(?<=abre)|(?<=cierra))d[ií]s ?[ck]or[dt]?\b", re.I)
OPEN = re.compile(r"\b(?:abre|[aá]bre(?:me|lo)|abra|abrir(?:me|lo)?|lanza(?:r)?|inicia(?:r)?|arranca(?:r)?|ejecuta(?:r)?|enciende|prende)(?:\b|(?=d[ií]s))", re.I)
CLOSE = re.compile(r"\b(?:cierra|ci[eé]rra(?:me|lo)|cierre|cerrar(?:me|lo)?|apaga(?:r)?|mata(?:r)?)(?:\b|(?=d[ií]s))", re.I)
# «Sal de Discord» saca al bot; nunca cierra la app, donde Sebas puede estar en una llamada.
BOT_PLACE = r"(?:canal|discord|d[ií]s ?[ck]or[dt]?|sala|llamada)"
BOT_JOIN = re.compile(rf"\b(?:entra|[uú]nete|con[eé]ctate|m[eé]tete|ponte)\b.*\b{BOT_PLACE}\b|\btransmite\b|\bm[uú]sica\b.*\b(?:en|a|al) (?:el )?{BOT_PLACE}\b", re.I)
BOT_LEAVE = re.compile(rf"\b(?:sal|s[aá]lte|salir|descon[eé]ctate|desconecta(?:r)?|deja)\b.*\b{BOT_PLACE}\b|\bdeja de transmitir\b", re.I)
BOT_ERRORS = (OSError, ValueError, asyncio.TimeoutError, discord.ClientException, discord.HTTPException)
# «¿Cómo abro Discord?» o «no cierres Discord» no son órdenes; tampoco lo es una frase larga que lo menciona.
NOT_ORDER = re.compile(r"\b(?:no|c[oó]mo|por\s?qu[eé]|cu[aá]ndo|qu[eé]|si|sabes|deber[ií]a|api)\b", re.I)
MAX_ORDER_WORDS = 9
OPEN_CHECK_S = 0.5
CLOSE_POLL_S = 0.25
CLOSE_WAIT_S = 15  # Medido: con dos instancias tardó entre 5 y 7 s en terminar.


class AppDirector:
    def __init__(self, seed=None, launcher=open_discord, running=discord_pids, stopper=stop_discord, close_wait=CLOSE_WAIT_S, open_check=OPEN_CHECK_S, bot=None):
        self.bot = bot
        self.lines = LineBank(json.loads((ROOT / "persona" / "avisos_apps.json").read_text(encoding="utf-8")), seed)
        self.launcher, self.running, self.stopper = launcher, running, stopper
        self.close_wait, self.open_check = close_wait, open_check

    async def respond(self, text):
        if NOT_ORDER.search(text) or len(text.split()) > MAX_ORDER_WORDS:
            return None
        joins, leaves = BOT_JOIN.search(text), BOT_LEAVE.search(text)
        if bool(joins) != bool(leaves):
            return await (self._bot_join() if joins else self._bot_leave())
        if not DISCORD.search(text):
            return None
        opens, closes = OPEN.search(text), CLOSE.search(text)
        if bool(opens) == bool(closes):  # Sin verbo, o con los dos: no es una orden clara.
            return None
        return await (self._open() if opens else self._close())

    def unknown(self, order):
        line = self.lines.pick("order_unknown")
        return {**line, "es": line["es"].replace("{o}", order)}

    async def _bot_join(self):
        if not self.bot:
            return self.lines.pick("bot_missing")
        if self.bot.broadcasting:
            return self.lines.pick("bot_already")
        try:
            voice = await self.bot.join()
        except BOT_ERRORS as error:
            LOG.warning("El bot no pudo entrar al canal: %s", type(error).__name__)
            return self.lines.pick("bot_failed")
        line = self.lines.pick("bot_joined")
        return {**line, "es": line["es"].replace("{c}", voice.channel.name)}

    async def _bot_leave(self):
        if not self.bot or not self.bot.broadcasting:
            return self.lines.pick("bot_not_in")
        await self.bot.leave(farewell=True)
        return self.lines.pick("bot_left")

    async def _open(self):
        was_running = bool(self.running())
        try:
            process = self.launcher()
            await asyncio.sleep(self.open_check)  # Un lanzador roto termina enseguida con error.
            failed = process.poll() not in (None, 0)
        except OSError as error:
            LOG.warning("No se pudo abrir Discord: %s", type(error).__name__)
            failed = True
        if failed:
            return self.lines.pick("open_failed")
        return self.lines.pick("already_open" if was_running else "opened")

    async def _close(self):
        pids = self.running()
        if not pids:
            return self.lines.pick("not_open")
        self.stopper(pids)
        waited = 0
        while self.running() and waited < self.close_wait:
            await asyncio.sleep(CLOSE_POLL_S)
            waited += CLOSE_POLL_S
        if self.running():
            LOG.warning("Discord sigue abierto tras pedirle que se cierre")
            return self.lines.pick("close_failed")
        return self.lines.pick("closed")
