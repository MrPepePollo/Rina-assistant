"""Bot privado que transmite Pear a un canal de voz. No ve la memoria, los juegos ni el modelo de Rina."""
import asyncio
import datetime
import json
import logging
import os
import time
from pathlib import Path

import discord
from discord import app_commands

from discord_bot.desk import MusicDesk
from discord_bot.voice_lines import JOIN_LEAD_FRAMES, LEAVE_LEAD_FRAMES, ChannelLines, VoiceMixer, to_discord_pcm
from tools.music import PearDenied, PearUnavailable
from tools.pear_audio import PearCapture

ROOT = Path(__file__).resolve().parents[2]
LOG = logging.getLogger("rina.discord")
TOKEN_PATH = ROOT / "data" / "discord.token"
CONFIG_PATH = ROOT / "config" / "discord.json"
RETRY_S = 60
SUGGEST_TIMEOUT_S = 2
SUGGESTIONS = 8
EMPTY_CHECK_S = 30
EMPTY_LEAVE_S = 300
FAREWELL_MARGIN_S = 3
DRAIN_POLL_S = 0.1
PCM_BYTES_PER_S = 192000


def load_config(path=CONFIG_PATH):
    return json.loads(path.read_text(encoding="utf-8"))


def load_token(path=TOKEN_PATH):
    """Sin token no hay bot, y Rina funciona igual."""
    try:
        return path.read_text(encoding="ascii").strip() or None
    except OSError:
        return None


def bot_intents():
    """Solo servidores y estados de voz: sin acceso al contenido de los mensajes."""
    intents = discord.Intents.none()
    intents.guilds = True
    intents.voice_states = True
    return intents


class PearSource(discord.AudioSource):
    def __init__(self, capture):
        self.capture = capture

    def read(self):
        return self.capture.read()

    def is_opus(self):
        return False

    def cleanup(self):
        self.capture.stop()


def register_commands(tree, desk, guild):
    """Solo en tu servidor: así aparecen al momento y no existen en ningún otro."""

    async def answer(interaction, action):
        await interaction.response.defer()  # Buscar en Pear puede pasar de los 3 s que da Discord.
        try:
            text = await action()
        except PearUnavailable:
            text = "Pear no está abierto en el PC de Rina."
        except PearDenied:
            text = "Pear no autorizó a Rina."
        await interaction.followup.send(text)

    @tree.command(name="play", description="Pide una canción, por su nombre o con un enlace de YouTube", guild=guild)
    @app_commands.describe(cancion="Nombre de la canción o enlace de YouTube o YouTube Music")
    async def play(interaction, cancion: str):
        await answer(interaction, lambda: desk.play(cancion))

    @play.autocomplete("cancion")
    async def suggest(interaction, current):
        try:
            songs = await asyncio.wait_for(desk.suggestions(current), SUGGEST_TIMEOUT_S)
        except (PearUnavailable, PearDenied, asyncio.TimeoutError):
            return []
        return [app_commands.Choice(name=f"{song['title']} — {song['artist']}"[:100], value=f"https://music.youtube.com/watch?v={song['videoId']}") for song in songs[:SUGGESTIONS]]

    for name, description, action in (
        ("skip", "Salta a la siguiente canción", desk.skip),
        ("anterior", "Vuelve a la canción anterior", desk.previous),
        ("pausa", "Pausa la música", desk.pause),
        ("sigue", "Reanuda la música", desk.resume),
        ("ahora", "Muestra lo que suena", desk.now),
        ("cola", "Muestra las próximas canciones", desk.queue),
    ):
        tree.add_command(_simple_command(name, description, action, answer), guild=guild)


def _simple_command(name, description, action, answer):
    async def callback(interaction):
        await answer(interaction, action)

    return app_commands.Command(name=name, description=description, callback=callback)


class RinaBot(discord.Client):
    def __init__(self, config, capture_factory=PearCapture, desk=None, speak=None, clock=datetime.datetime.now):
        # Un título de canción con «@everyone» no debe avisar a nadie.
        super().__init__(intents=bot_intents(), allowed_mentions=discord.AllowedMentions.none())
        self.config = config
        self.capture_factory = capture_factory
        self.desk = desk
        self.speak, self.clock = speak, clock
        self.lines = ChannelLines()
        self.mixer = None
        self.voice = None
        self.empty_watch = None
        self.tree = app_commands.CommandTree(self)

    @property
    def broadcasting(self):
        return bool(self.voice and self.voice.is_connected())

    async def setup_hook(self):
        if self.desk:
            guild = discord.Object(id=self.config["guild_id"])
            register_commands(self.tree, self.desk, guild)
            await self.tree.sync(guild=guild)

    async def on_ready(self):
        for guild in self.guilds:
            await self.keep_only_mine(guild)

    async def on_guild_join(self, guild):
        await self.keep_only_mine(guild)

    async def keep_only_mine(self, guild):
        if guild.id != self.config["guild_id"]:
            LOG.warning("Bot agregado a un servidor no permitido: se sale")
            await guild.leave()

    async def join(self):
        """Entra al canal configurado y empieza a transmitir. Si ya está dentro, no hace nada."""
        if self.broadcasting:
            return self.voice
        if not self.is_ready():  # Recién arrancado, sin internet o con el token rechazado.
            raise discord.ClientException("El bot no está conectado")
        channel = self.get_channel(self.config["voice_channel_id"]) or await self.fetch_channel(self.config["voice_channel_id"])
        if channel.guild.id != self.config["guild_id"]:
            raise ValueError("El canal no es del servidor permitido")
        greeting = await self._spoken("join")  # Antes de entrar: así no se queda callada al llegar.
        self.voice = await channel.connect()
        capture = self.capture_factory()
        capture.start()
        self.mixer = VoiceMixer(discord.PCMVolumeTransformer(PearSource(capture), volume=self.config["volume"]))
        self.voice.play(self.mixer)
        if greeting:
            self.mixer.say(greeting, JOIN_LEAD_FRAMES)
        self.empty_watch = asyncio.create_task(self._leave_when_empty(), name="discord-sin-oyentes")
        return self.voice

    async def _spoken(self, kind):
        """La voz es un adorno: si VOICEVOX falla, el bot entra y sale igual, sin hablar."""
        if not self.speak:
            return None
        try:
            wav = (await asyncio.to_thread(self.speak, self.lines.pick(kind, self.clock().hour)))[0]
            return await asyncio.to_thread(to_discord_pcm, wav)
        except Exception as error:  # El motor puede caer de muchas formas.
            LOG.warning("Rina no pudo hablar en el canal: %s", type(error).__name__)
            return None

    async def _farewell(self):
        farewell = await self._spoken("leave")
        if not farewell or not self.broadcasting:
            return
        self.mixer.say(farewell, LEAVE_LEAD_FRAMES)
        limit = time.monotonic() + len(farewell) / PCM_BYTES_PER_S + FAREWELL_MARGIN_S
        while not self.mixer.drained and self.broadcasting and time.monotonic() < limit:
            await asyncio.sleep(DRAIN_POLL_S)

    async def leave(self, farewell=False):
        """Solo se despide cuando Sebas lo pide: sin oyentes o al cerrar Rina no hay a quién."""
        if farewell and self.broadcasting:
            await self._farewell()
        if self.empty_watch and self.empty_watch is not asyncio.current_task():
            self.empty_watch.cancel()
        self.empty_watch = None
        if self.voice:
            await self.voice.disconnect()
            self.voice = None
        self.mixer = None

    async def close(self):
        await self.leave()
        await super().close()

    async def _leave_when_empty(self, check=EMPTY_CHECK_S, limit=EMPTY_LEAVE_S):
        """No transmite al vacío, y así tus estadísticas vuelven a contar aunque olvides sacarlo."""
        empty_since = None
        while self.broadcasting:
            await asyncio.sleep(check)
            if not self.broadcasting:
                return
            if any(not member.bot for member in self.voice.channel.members):
                empty_since = None
                continue
            empty_since = empty_since or time.monotonic()
            if time.monotonic() - empty_since >= limit:
                LOG.info("Nadie en el canal: el bot sale")
                await self.leave()
                return


def build_bot(pear):
    """Sin token, Rina funciona igual y no hay bot."""
    token = load_token(Path(os.environ.get("RINA_DISCORD_TOKEN", TOKEN_PATH)))
    if not token:
        return None
    bot = RinaBot(load_config(), desk=MusicDesk(pear))
    bot.token = token
    return bot


async def run_bot(bot):
    """Si no hay internet al arrancar, reintenta. Un token rechazado no se arregla solo."""
    while not bot.is_closed():
        try:
            await bot.start(bot.token)
            return
        except discord.LoginFailure:
            LOG.error("Discord rechazó el token del bot")
            return
        except (OSError, discord.HTTPException, discord.GatewayNotFound) as error:
            LOG.warning("El bot no pudo conectarse: %s", type(error).__name__)
            await asyncio.sleep(RETRY_S)
