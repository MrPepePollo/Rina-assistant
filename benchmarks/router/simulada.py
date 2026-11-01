"""La cadena real de reglas de Rina, con todo lo que actúa sustituido por espías.

Nada de aquí llega a Pear, Discord, juegos, Claude, ESPN, la pantalla ni la base real: cada dependencia es un doble que falla si alguien intenta usarla.
"""
import asyncio
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from core.aoe2 import Aoe2Director  # noqa: E402
from core.apps import AppDirector  # noqa: E402
from core.delegate import Delegate  # noqa: E402
from core.game_comments import CommentBank  # noqa: E402
from core.games import GameDirector  # noqa: E402
from core.music import MusicDirector  # noqa: E402
from core.orchestrator import Orchestrator, _NO_GAMES  # noqa: E402
from core.persona import load_board_calls  # noqa: E402
from core.recall import RecallDirector  # noqa: E402
from core.releases import ReleaseTracker  # noqa: E402
from core.sports import SportsDirector  # noqa: E402
from core.widgets import BoardDirector  # noqa: E402
from memory.store import MemoryStore  # noqa: E402
from tools.games import Catalog, Game, normalize  # noqa: E402

CONVERSATION, UNCLEAR, OTHER = "conversacion", "aclaracion", "otro"
LINE = {"expression": "neutral", "ja": "うん。", "es": "Hecho."}
KNOWN_TEAMS = {"brighton", "cristal", "sporting cristal"}  # Los equipos con partido en el calendario simulado.
QUEUE_TITLES = {"sign"}  # Lo que hay en la cola simulada: «vuelve a X» solo vale para esto.
TAB_ACTIONS = {"table": "deportes.tabla", "leaders": "deportes.lideres", "matches": "deportes.partidos", "calendar": "deportes.partidos", "news": "deportes.noticias", "fixture": "deportes.mis_equipos"}
_ALIASES = json.loads((ROOT / "config" / "games.json").read_text(encoding="utf-8"))["aliases"]
_NAMES = {"steam:813780": "Age of Empires II: Definitive Edition", "steam:1295660": "Sid Meier's Civilization VII", "steam:3551340": "Football Manager 26", "steam:1086940": "Baldur's Gate 3",
          "steam:1771300": "Kingdom Come: Deliverance II", "steam:550": "Left 4 Dead 2", "lutris:crusader-kings-iii": "Crusader Kings III"}
_SPORTS_CONFIG = json.loads((ROOT / "config" / "sports.json").read_text(encoding="utf-8"))


class Forbidden:
    """Si el código real intenta usar un servicio, la evaluación se detiene: nunca debe llegar a uno."""

    def __init__(self, what, **attrs):
        self.__dict__.update(attrs, what=what)

    def __getattr__(self, name):
        raise AssertionError(f"La evaluación intentó usar {self.what}.{name}")

    def __bool__(self):
        return True


def _refuse(what):
    def refused(*_args, **_kwargs):
        raise AssertionError(f"La evaluación intentó usar {what}")
    return refused


class NoLlm:
    """Reconoce que el mensaje llegó a la conversación con Gemma, sin llamarla."""

    def __init__(self):
        self.called = False

    async def chat(self, _messages, _schema, seed=None):
        self.called = True
        return json.dumps(LINE, ensure_ascii=False)


class NoVoice:
    def speak(self, _text, **_options):
        return None, [], None, {}


def catalog():
    return Catalog([Game(game_id, name, _ALIASES.get(game_id, [])) for game_id, name in _NAMES.items()])


class Chain:
    """Una Rina completa de usar y tirar. `actions` guarda lo que habría hecho."""

    def __init__(self, llm=None, router=False):
        self.actions = []
        self.llm = llm or NoLlm()
        memory = MemoryStore(":memory:")
        memory.add_todo("Comprar pan")
        expressions = {"neutral", *load_board_calls()}
        self.music = MusicDirector(memory, client=Forbidden("Pear"), seed=1, exposed=lambda: False)
        self.games = GameDirector(memory, catalog=catalog(), launcher=_refuse("el lanzador de juegos"), bank=CommentBank("", None, "", expressions, seed=1), config=_NO_GAMES)
        self.delegate = Delegate(memory, claude=Forbidden("Claude"), expressions=expressions, seed=1)
        self.sports = SportsDirector(memory, client=Forbidden("ESPN", config=_SPORTS_CONFIG), seed=1)
        self.tablero = BoardDirector(sports=self.sports, seed=1)
        self.recall = RecallDirector(memory, seed=1)
        self.releases = ReleaseTracker(memory, seed=1)
        self.aoe2 = Aoe2Director(memory, client=Forbidden("la API de AoE2"), seed=1)
        self.rina = Orchestrator(self.llm, NoVoice(), memory, 16, seed=1, games=self.games, delegate=self.delegate, music=self.music, tablero=self.tablero, recall=self.recall,
                                 sports=self.sports, releases=self.releases, aoe2=self.aoe2, router=router)
        self.rina.apps = AppDirector(seed=1, launcher=_refuse("abrir Discord"), running=_refuse("leer procesos"), stopper=_refuse("cerrar Discord"))
        self._spy_music()
        self._spy_games()
        self._spy_sports()
        self._spy_rest()

    def _record(self, action, arg=None):
        self.actions.append((action, arg))
        return dict(LINE)

    def _async(self, action, arg=None):
        async def spy(*args, **_kwargs):
            return self._record(action, arg(*args) if arg else None)
        return spy

    def _spy_music(self):
        music = self.music
        for name, action in (("_pause", "pausar"), ("_resume", "reanudar"), ("_next", "siguiente"), ("_previous", "anterior"), ("_restart", "reiniciar"), ("_mute", "silenciar"),
                             ("_now", "que_suena"), ("_open_player", "reproductor"), ("_skip", "saltar"), ("_remove", "quitar_cola")):
            setattr(music, name, self._async(f"musica.{action}"))
        music._not_understood = self._async(UNCLEAR)
        music._volume = self._async("musica.volumen", lambda value: value)

        async def step(change):
            return self._record("musica.subir_volumen" if change > 0 else "musica.bajar_volumen")

        async def find_and(query, queue):
            return self._record("musica.cola" if queue else "musica.poner", query)

        async def jump_to(query):
            return self._record("musica.poner", query) if normalize(query) in QUEUE_TITLES else None

        real_unclear = music.unclear
        music._step, music._find_and, music._jump_to = step, find_and, jump_to
        music.unclear = lambda text: {**self._record(UNCLEAR), "unclear": True} if real_unclear(text) else None
        music._history = lambda _text: self._record("musica.historial")

    def _spy_games(self):
        games = self.games
        games._open = lambda game: self._record("juego.abrir", game.id)
        games._play_time = lambda _game, _period: self._record("juego.tiempo")
        real_line = games.bank.generic_line

        def generic_line(group, *args):
            if group in ("unknown", "ambiguous"):
                return self._record(UNCLEAR)
            return real_line(group, *args)
        games.bank.generic_line = generic_line

    def _spy_sports(self):
        sports, board = self.sports, self.tablero
        sports._table = self._async("deportes.tabla", lambda league: league["id"])
        sports._leaders = self._async("deportes.lideres", lambda league, _plain: league and league["id"])

        async def racing(plain):
            calendar = re.search(r"calendario|proxima carrera|proximo (?:gran premio|gp)|cuando (?:es|hay) (?:la |una )?carrera|cuando corren?", plain)
            return self._record("deportes.partidos" if calendar else "deportes.tabla", "f1")

        async def same_view(league, tab):
            return self._record(TAB_ACTIONS[tab], league["id"])

        def widget(league_id, tab, opens=True):
            self._record(TAB_ACTIONS.get(tab, "deportes.partidos"), league_id)
            return {"type": "sports", "open": opens}

        sports._racing, sports._same_view, sports._widget = racing, same_view, widget
        sports._my_fixture = self._async("deportes.mis_equipos")
        sports._add_team, sports._remove_team = self._async("deportes.seguir_equipo"), lambda _name: self._record("deportes.dejar_equipo")
        board._league = self._async("deportes.partidos", lambda league, _text: league and league["id"])

        async def team(name, _text):
            # Como el real: sin un partido de ese equipo devuelve None y la frase sigue su camino.
            return self._record("deportes.mis_equipos") if normalize(name) in KNOWN_TEAMS else None
        board._team = team
        board.toggle = lambda action: {**self._record("tablero.abrir" if action == "open" else "tablero.cerrar"), "board_action": action}

    def _spy_rest(self):
        today, delegate, recall, apps, releases, aoe2 = self.rina.today, self.delegate, self.recall, self.rina.apps, self.releases, self.aoe2
        real_add, real_finish = today._add, today._finish
        today._add = lambda text: (self._record("pendientes.anadir", text), real_add(text))[1]

        def finish(wanted, group, quiet=False):
            reply = real_finish(wanted, group, quiet)
            if reply:
                self._record("pendientes.hecho" if group == "done" else "pendientes.quitar", wanted)
            return reply
        today._finish = finish
        today._summary = self._async("pendientes.ver")

        def search(prompt, _model, _ack, _build):
            question = re.search(r"«(.+?)»", prompt)
            return self._record("buscar.web", question[1] if question else None)
        delegate._search = search
        delegate._diagnose = lambda _target: self._record("claude.revisar")
        delegate.look = lambda: self._record("claude.mirar")
        delegate._cancel = lambda: self._record("claude.cancelar")
        recall._open = lambda kind, **filters: self._record("recuerdo.buscar" if filters.get("query") else f"recuerdo.{kind}", filters.get("query"))
        recall._answer = lambda topic, *_args: self._record("recuerdo.buscar", topic or None)
        apps._open, apps._close = self._async("app.abrir"), self._async("app.cerrar")
        apps._bot_join, apps._bot_leave = self._async("app.entrar"), self._async("app.salir")
        apps.unknown = lambda _order: self._record(UNCLEAR)
        releases.follow, releases.stop = lambda _name: self._record("lanzamiento.seguir"), lambda _name: self._record("lanzamiento.dejar")
        real_aoe2 = aoe2.respond

        async def no_sync():
            return None

        async def respond(text):
            reply = await real_aoe2(text)
            if reply:
                self._record("aoe2")
            return reply
        aoe2._fresh, aoe2.respond = no_sync, respond

    async def say(self, text):
        """Pasa la frase por el flujo real. Devuelve las acciones, [conversacion] si llegó a Gemma, o [otro] si respondió otra regla."""
        self.actions.clear()
        self.llm.called = False

        async def ignore(_item):
            return None
        await self.rina.handle(text, ignore, ignore)
        pending = self.rina.router.pending if self.rina.router else None
        if pending:
            return list(pending["actions"])
        # Si el enrutador actuó, la «aclaración» que la regla iba a decir ya no se dijo.
        said = [action for action in self.actions if action[0] != UNCLEAR] or list(self.actions)
        if said:
            return said
        return [(CONVERSATION, None)] if self.llm.called else [(OTHER, None)]


async def run_rules(text, before=None, llm=None):
    chain = Chain(llm)
    if before:
        await chain.say(before)
    return await chain.say(text)


if __name__ == "__main__":
    print(asyncio.run(run_rules(" ".join(sys.argv[1:]))))
