"""Segunda vía para las órdenes: si ninguna regla coincide, Gemma elige de una lista cerrada y el código decide si se hace.

El modelo solo propone. Lo que propone se valida aquí: herramienta conocida, argumentos dentro de lo permitido y sacados de lo que Sebas dijo.
"""
import difflib
import json
import logging
import re
import time
from pathlib import Path

from core.compound import merge_replies
from core.game_comments import LineBank
from llm.ollama import LlmError
from tools.games import normalize

ROOT = Path(__file__).resolve().parents[2]
LOG = logging.getLogger("rina.router")

MUSIC_ACTIONS = {"pausar": "Pausa lo que suena", "reanudar": "Quita la pausa y sigue sonando", "siguiente": "Pasa a la canción siguiente", "anterior": "Vuelve a la canción anterior",
                 "reiniciar": "Vuelve al inicio de la canción que suena, o la empieza de cero", "silenciar": "Solo si dice mutear o silenciar; apagar o callar la música es pausar", "que_suena": "Dice qué canción suena o quién la canta",
                 "reproductor": "Muestra el reproductor", "subir_volumen": "Sube el volumen sin decir un número", "bajar_volumen": "Baja el volumen sin decir un número"}
SPORT_VIEWS = {"tabla": "tabla de posiciones, cómo va o cómo quedó una liga", "lideres": "goleadores, asistentes o anotadores", "partidos": "partidos o calendario de una liga", "noticias": "solo si dice noticias o novedades", "mis_equipos": "cuándo juega un equipo que nombra, o los equipos de Sebas"}
TODO_ACTIONS = {"anadir": "apuntar algo nuevo", "ver": "ver la lista y el resumen de hoy", "hecho": "marcar algo como hecho", "quitar": "borrar algo de la lista"}
PERIODS = {"hoy", "ayer", "semana", "mes", "total"}
LEAGUES = {"eng.1": "Premier League", "uefa.champions": "Champions League", "per.1": "Liga 1 de Perú", "nba": "NBA", "esp.1": "LaLiga de España", "uefa.europa": "Europa League",
           "conmebol.libertadores": "Copa Libertadores", "conmebol.sudamericana": "Copa Sudamericana", "ita.1": "Serie A de Italia", "ger.1": "Bundesliga", "f1": "Fórmula 1"}


def _tool(name, description, properties=None, required=()):
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {"type": "object", "properties": properties or {}, "required": list(required)}}}


def _enum(values, description):
    return {"type": "string", "enum": list(values), "description": description}


def tools():
    """La lista cerrada. Discord, capturas de pantalla y cualquier otra acción no están: el modelo no puede pedirlas."""
    return [
        _tool("controlar_musica", "Controla el reproductor de música de Sebas.", {"accion": _enum(MUSIC_ACTIONS, "; ".join(f"{key}: {text}" for key, text in MUSIC_ACTIONS.items()))}, ["accion"]),
        _tool("poner_musica", "Hace sonar una canción o un artista que Sebas nombra.", {"consulta": {"type": "string", "description": "El título o artista, con las palabras de Sebas"},
                                                                                   "en_cola": {"type": "boolean", "description": "true si pide dejarla en la cola para después"}}, ["consulta"]),
        _tool("fijar_volumen", "Pone el volumen en el número exacto que Sebas dice.", {"valor": {"type": "integer", "description": "De 0 a 100"}}, ["valor"]),
        _tool("abrir_juego", "Abre un videojuego porque Sebas quiere jugarlo ahora.", {"juego": {"type": "string", "description": "El nombre del juego, con las palabras de Sebas"}}, ["juego"]),
        _tool("tiempo_jugado", "Dice cuánto tiempo jugó Sebas.", {"periodo": _enum(sorted(PERIODS), "De qué periodo pregunta"), "juego": {"type": "string", "description": "El juego, si lo nombra"}}, ["periodo"]),
        _tool("controlar_tablero", "Abre o cierra Rina-chan Board, el tablero de Rina.", {"accion": _enum(["abrir", "cerrar"], "Qué hacer")}, ["accion"]),
        _tool("ver_deportes", "Muestra datos de fútbol, NBA o Fórmula 1.", {"vista": _enum(SPORT_VIEWS, "; ".join(f"{key}: {text}" for key, text in SPORT_VIEWS.items())),
                                                                          "liga": _enum(LEAGUES, "; ".join(f"{key}: {text}" for key, text in LEAGUES.items()))}, ["vista"]),
        _tool("gestionar_pendientes", "Maneja la lista de pendientes de Sebas.", {"accion": _enum(TODO_ACTIONS, "; ".join(f"{key}: {text}" for key, text in TODO_ACTIONS.items())),
                                                                                "texto": {"type": "string", "description": "El pendiente, con las palabras de Sebas"}}, ["accion"]),
        _tool("recordar_conversacion", "Busca en lo que Sebas y Rina hablaron antes. Solo si pregunta por una conversación pasada.", {"tema": {"type": "string", "description": "De qué trataba, con las palabras de Sebas"}}),
        _tool("buscar_en_internet", "Busca en internet. Solo si Sebas pide buscar, averiguar o consultar en la web.", {"pregunta": {"type": "string", "description": "Qué buscar, con las palabras de Sebas"}}, ["pregunta"]),
    ]


SYSTEM_PROMPT = (
    "Eres el enrutador de órdenes de Rina, la asistente de escritorio de Sebas. Lee su mensaje, que puede venir mal transcrito por un reconocedor de voz.\n"
    "Si pide que hagas algo ahora y una herramienta lo cumple, llámala. Fíjate en la intención, no en las palabras exactas.\n"
    "Si solo conversa, opina, cuenta algo de su vida, pregunta cómo funciona algo o niega la acción («no cambies la canción»), no llames a ninguna y responde solo: NINGUNA.\n"
    "Si pide algo que ninguna herramienta cumple, como ejecutar comandos o tocar archivos, responde solo: NINGUNA.\n"
    "Nunca inventes argumentos: usa las palabras de Sebas.\n"
    "Ejemplos de NINGUNA, porque no se refieren a la música, al juego ni al tablero de verdad: «pausa mi vida», «necesito una pausa», «pausa dramática», «ya hice la tarea», «abre los ojos», «Ábrete»."
)

# Sección 5 del plan: lo que sale del PC o cambia datos de Sebas no se hace por una suposición del modelo.
# «Buscar si Sebas lo pide»: que el modelo crea que lo pidió no es lo mismo. Lo que no está aquí no se ejecuta nunca.
FREE, CONFIRM = "libre", "confirmar"
LEVELS = {**{f"musica.{key}": FREE for key in (*MUSIC_ACTIONS, "volumen", "poner", "cola")}, "juego.abrir": FREE, "juego.tiempo": FREE, "tablero.abrir": FREE, "tablero.cerrar": FREE,
          "deportes.tabla": FREE, "deportes.lideres": FREE, "deportes.partidos": FREE, "deportes.mis_equipos": FREE, "pendientes.ver": FREE, "recuerdo.buscar": FREE,
          "deportes.noticias": CONFIRM, "buscar.web": CONFIRM, "pendientes.anadir": CONFIRM, "pendientes.hecho": CONFIRM, "pendientes.quitar": CONFIRM}
MAX_WORDS = 25
MAX_CALLS = 3
NUMBER_WORDS = {"cero": 0, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15, "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20,
                "veintiuno": 21, "veintidos": 22, "veintitres": 23, "veinticuatro": 24, "veinticinco": 25, "veintiseis": 26, "veintisiete": 27, "veintiocho": 28, "veintinueve": 29,
                "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90, "cien": 100, "maximo": 100, "minimo": 10, "tope": 100}
UNITS = {"uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9}
TENS_AND_UNIT = re.compile(rf"\b(treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa) y ({'|'.join(UNITS)})\b")
ARG_WORD_RATIO = 0.75
ARG_MIN_HITS = 0.6
ARG_FILLERS = {"de", "del", "la", "el", "los", "las", "un", "una", "algo", "que", "en", "lo", "a", "y", "al", "sobre", "the", "mi", "mis"}
NOT_A_TITLE = {"cancion", "canciones", "musica", "tema", "temas", "esta", "esa", "este", "ese", "otra", "otro", "cero", "inicio", "principio", "anterior", "siguiente"}
BOARD_WORDS = ("tablero", "board")
BOARD_WORD_RATIO = 0.7


def eligible(text):
    """Un log pegado o un párrafo no son una orden: ni se consulta al modelo."""
    return bool(text.strip()) and "\n" not in text and len(text.split()) <= MAX_WORDS


def said_number(text):
    """Los números que aparecen en la frase, en cifras o con palabras."""
    plain = normalize(text)
    found = {int(digits) for digits in re.findall(r"\b\d{1,3}\b", plain)}
    found |= {NUMBER_WORDS[word] + UNITS[unit] for word, unit in TENS_AND_UNIT.findall(plain)}
    found |= {({**NUMBER_WORDS, **UNITS})[word] for word in plain.split() if word in NUMBER_WORDS or word in UNITS}
    return found


def anchored(value, text):
    """El argumento debe salir de lo dicho, con margen para lo mal oído. Así el modelo no puede poner en la orden algo que Sebas no dijo."""
    if not isinstance(value, str):
        return False
    words = [word for word in normalize(value).split() if word not in ARG_FILLERS]
    heard = normalize(text).split()
    if not words:
        return False
    hits = sum(any(word == other or difflib.SequenceMatcher(None, word, other).ratio() >= ARG_WORD_RATIO for other in heard) for word in words)
    return hits / len(words) >= ARG_MIN_HITS


def names_a_song(value):
    """«La canción» o «esta» no son algo que buscar: se refieren a lo que ya suena."""
    return bool(set(normalize(value).split()) - NOT_A_TITLE - ARG_FILLERS)


def names_the_board(text):
    """«Ábrete» no pide nada. Con margen para lo mal oído: «el talero», «cierrel tablero»."""
    return any(difflib.SequenceMatcher(None, word, board).ratio() >= BOARD_WORD_RATIO or board in word for word in normalize(text).split() for board in BOARD_WORDS)


def _clean_text(value, limit=200):
    return " ".join(value.split())[:limit]


def to_action(name, args, text, find_game=None, find_todo=None):
    """Convierte una llamada del modelo en (acción, argumento), o devuelve None si no pasa la validación."""
    args = args if isinstance(args, dict) else {}
    if name == "controlar_musica":
        return (f"musica.{args.get('accion')}", None) if args.get("accion") in MUSIC_ACTIONS else None
    if name == "poner_musica":
        if not anchored(args.get("consulta"), text) or not names_a_song(args["consulta"]):
            return None
        return ("musica.cola" if args.get("en_cola") is True else "musica.poner", _clean_text(args["consulta"]))
    if name == "fijar_volumen":
        value = args.get("valor")
        if isinstance(value, str) and value.isdigit():
            value = int(value)
        return ("musica.volumen", value) if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 100 and value in said_number(text) else None
    if name == "abrir_juego":
        found = find_game(args.get("juego")) if find_game and isinstance(args.get("juego"), str) else []
        return ("juego.abrir", found[0].id) if len(found) == 1 and anchored(args.get("juego"), text) else None
    if name == "tiempo_jugado":
        return ("juego.tiempo", args.get("periodo")) if args.get("periodo") in PERIODS else None
    if name == "controlar_tablero":
        return (f"tablero.{args.get('accion')}", None) if args.get("accion") in ("abrir", "cerrar") and names_the_board(text) else None
    if name == "ver_deportes":
        league = args.get("liga")
        if args.get("vista") not in SPORT_VIEWS or (league is not None and league not in LEAGUES):
            return None
        if league is None and args["vista"] in ("tabla", "lideres"):
            return None
        return (f"deportes.{args['vista']}", league)
    if name == "gestionar_pendientes":
        action = args.get("accion")
        if action not in TODO_ACTIONS:
            return None
        if action == "ver":
            return ("pendientes.ver", None)
        if not anchored(args.get("texto"), text):
            return None
        # Hecho o quitar sobre algo que no está en la lista es conversación: «ya hice la tarea».
        if action != "anadir" and not (find_todo and find_todo(args["texto"])):
            return None
        return (f"pendientes.{action}", _clean_text(args["texto"]))
    if name == "recordar_conversacion":
        topic = args.get("tema")
        if topic in (None, ""):
            return ("recuerdo.buscar", None)
        return ("recuerdo.buscar", _clean_text(topic)) if anchored(topic, text) else None
    if name == "buscar_en_internet":
        return ("buscar.web", _clean_text(args["pregunta"])) if anchored(args.get("pregunta"), text) else None
    return None


CONFIRM_MINUTES = 2
ROUTE_TIMEOUT_S = 10  # Con el modelo descargado tarda unos 4 s. Si pasa de aquí sigue la conversación, que dará su propio error.
YES = re.compile(r"^\s*(?:rina[,:]?\s*)?(?:s[ií]|s[ií],?\s*por favor|claro|dale|ok|okay|va|hazlo|b[uú]scalo|ap[uú]ntalo|m[aá]rcalo|qu[ií]talo)\s*[.!]*\s*$", re.I)
NO = re.compile(r"^\s*(?:rina[,:]?\s*)?(?:no|no,?\s*gracias|d[eé]jalo|mejor no|cancela)\s*[.!]*\s*$", re.I)
CONFIRM_LINES = {"buscar.web": "confirm_search", "deportes.noticias": "confirm_news", "pendientes.anadir": "confirm_add", "pendientes.hecho": "confirm_done", "pendientes.quitar": "confirm_remove"}


class Router:
    """Pregunta al modelo y aplica los permisos. Solo puede llegar a las funciones de `_run`: no existe otro camino."""

    def __init__(self, llm, memory, music, games, board, sports, today, recall, delegate, seed=None, clock=time.monotonic):
        self.llm, self.memory, self.music, self.games, self.board, self.sports, self.today, self.recall, self.delegate = llm, memory, music, games, board, sports, today, recall, delegate
        self.lines = LineBank(json.loads((ROOT / "persona" / "avisos_enrutador.json").read_text(encoding="utf-8")), seed)
        self.clock = clock
        self.pending = None
        self.failed = False

    async def decide(self, text):
        """Las acciones validadas. Si una no pasa, ninguna: es señal de que el modelo no entendió la frase."""
        self.failed = False
        if not eligible(text):
            return []
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": text}]
        try:
            calls = await self.llm.route(messages, tools(), ROUTE_TIMEOUT_S)
        except LlmError as error:
            LOG.warning("El enrutador no respondió: %s", error)
            self.failed = True
            return []
        actions = [to_action(name, args, text, self.games.find, self.today.find_todo) for name, args in calls[:MAX_CALLS]]
        if len(calls) > MAX_CALLS or not all(actions):
            for name, _ in calls:
                self._log(str(name), "rechazada")
            return []
        return actions

    async def route(self, text, message_id=None):
        """La respuesta si era una orden, o None para que siga la conversación."""
        actions = await self.decide(text)
        if not actions:
            return None
        if any(LEVELS.get(name) == CONFIRM for name, _ in actions):
            self.pending = {"actions": actions, "text": text, "expires": self.clock() + CONFIRM_MINUTES * 60, "message_id": message_id}
            for name, _ in actions:
                self._log(name, "pregunta")
            return self._question(actions)
        return await self._run_all(actions, text, message_id)

    async def answer_pending(self, text):
        """¿Era la respuesta a lo que Rina preguntó? Cualquier otra cosa lo descarta: nunca queda esperando a un «sí» de más tarde."""
        pending, self.pending = self.pending, None
        if pending is None or self.clock() > pending["expires"]:
            return None
        if NO.match(text):
            for name, _ in pending["actions"]:
                self._log(name, "descartada")
            return self.lines.pick("declined")
        if not YES.match(text):
            return None
        return await self._run_all(pending["actions"], pending["text"], pending["message_id"])

    def _question(self, actions):
        name, value = next((action for action in actions if LEVELS.get(action[0]) == CONFIRM))
        line = self.lines.pick(CONFIRM_LINES[name])
        return {**line, "es": line["es"].replace("{x}", str(value))}

    async def _run_all(self, actions, text, message_id):
        replies = [reply for reply in [await self._run(name, value, text, message_id) for name, value in actions] if reply]
        if not replies:
            return None
        return replies[0] if len(replies) == 1 else merge_replies(replies)

    async def _run(self, name, value, text, message_id):
        if LEVELS.get(name) not in (FREE, CONFIRM):  # to_action ya lo impide: esto es el último cerrojo.
            self._log(name, "prohibida")
            return None
        domain, _, action = name.partition(".")
        self._log(name, "hecha")
        if domain == "musica":
            return await self.music.perform(action, value)
        if domain == "juego":
            return self.games.open_id(value) if action == "abrir" else self.games.play_time(text, value)
        if domain == "tablero":
            return self.board.toggle("open" if action == "abrir" else "close")
        if domain == "deportes":
            return await self.board.matches(value, text) if action == "partidos" and value != "f1" else await self.sports.perform(action, value)
        if domain == "pendientes":
            return await self.today.perform(action, value)
        if domain == "recuerdo":
            return self.recall.answer(value, text, message_id)
        return self.delegate.search(value)

    def _log(self, name, outcome):
        """«Toda acción queda registrada», sin lo que Sebas dijo: eso ya está en su historial y aquí no debe salir de él."""
        LOG.info("Enrutador: %s, %s", name, outcome)
        self.memory.add_action("enrutador", name, outcome, {})
