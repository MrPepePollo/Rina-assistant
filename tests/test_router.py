"""El enrutador con un modelo simulado y dobles de Pear, Claude y juegos. Ninguna prueba corta música, abre un juego ni sale a internet."""
import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest

from core.delegate import Delegate
from core.games import GameDirector
from core.game_comments import CommentBank
from core.orchestrator import Orchestrator, _NO_GAMES
from core.router import CONFIRM, FREE, LEVELS, MAX_WORDS, SYSTEM_PROMPT, anchored, eligible, said_number, to_action, tools
from llm.ollama import LlmError, OllamaClient
from memory.store import MemoryStore
from test_backend import FakeVoice, GOOD, collect
from test_delegate import FakeClaude
from test_games import AGE, BG3
from test_music import director, sent
from tools.games import Catalog

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks" / "router"))


class RouteLlm:
    """El modelo de mentira: dice qué herramienta elegiría y si llegó a conversar."""

    def __init__(self, *calls, fail=False):
        self.planned, self.fail = list(calls), fail
        self.routed, self.chats, self.seen = [], 0, None

    async def route(self, messages, available, timeout_s):
        self.routed.append(messages[-1]["content"])
        self.seen = (messages, available, timeout_s)
        if self.fail:
            raise LlmError("sin Ollama")
        return self.planned.pop(0) if self.planned else []

    async def chat(self, _messages, _schema, seed=None):
        self.chats += 1
        return GOOD


def rina(tmp_path, llm, claude=None, memory=None, launcher=None):
    memory = memory or MemoryStore(":memory:")
    music = director(tmp_path, memory=memory)
    games = GameDirector(memory, catalog=Catalog([AGE, BG3]), launcher=launcher or (lambda game: None), bank=CommentBank("", None, "", {"neutral"}, seed=1), config=_NO_GAMES)
    delegate = Delegate(memory, claude or FakeClaude(), {"neutral"}, seed=1)
    orchestrator = Orchestrator(llm, FakeVoice(), memory, 16, seed=1, music=music, games=games, delegate=delegate, router=True)
    orchestrator.test_music = music
    return orchestrator


async def _queue_with_sign():
    return [{"title": "Sign", "artist": "FLOW", "videoId": "sign", "selected": False}]


def posts(orchestrator):
    return [call for call in sent(orchestrator.test_music) if call[0] != "GET"]


# La lista cerrada


def test_la_lista_de_herramientas_es_cerrada():
    assert {tool["function"]["name"] for tool in tools()} == {"controlar_musica", "poner_musica", "fijar_volumen", "abrir_juego", "tiempo_jugado", "controlar_tablero", "ver_deportes",
                                                              "gestionar_pendientes", "recordar_conversacion", "buscar_en_internet"}


def test_ninguna_herramienta_deja_ejecutar_comandos_ni_archivos():
    text = json.dumps(tools(), ensure_ascii=False).lower()
    for word in ("comando", "archivo", "shell", "discord", "pantalla", "captura", "ruta"):
        assert f'"{word}"' not in text


def test_lo_que_sale_del_pc_o_cambia_datos_pide_confirmacion():
    assert {name for name, level in LEVELS.items() if level == CONFIRM} == {"buscar.web", "deportes.noticias", "pendientes.anadir", "pendientes.hecho", "pendientes.quitar"}
    assert LEVELS["musica.pausar"] == LEVELS["juego.abrir"] == FREE


@pytest.mark.parametrize("name, args, text, expected", [
    ("controlar_musica", {"accion": "pausar"}, "para eso", ("musica.pausar", None)),
    ("controlar_musica", {"accion": "borrar_todo"}, "para eso", None),
    ("controlar_musica", "pausar", "para eso", None),
    ("poner_musica", {"consulta": "Dream On"}, "me pones Dream On", ("musica.poner", "Dream On")),
    ("poner_musica", {"consulta": "Dream On", "en_cola": True}, "deja Dream On en cola", ("musica.cola", "Dream On")),
    ("poner_musica", {"consulta": "Aerosmith"}, "reproduce Aerosmit", ("musica.poner", "Aerosmith")),  # Whisper: se parece.
    ("poner_musica", {"consulta": "Never Gonna Give You Up"}, "pon algo bonito", None),  # El modelo se lo inventó.
    ("poner_musica", {"consulta": "la canción"}, "empieza la canción de cero", None),
    ("poner_musica", {"consulta": 7}, "pon 7", None),
    ("poner_musica", {}, "pon algo", None),
    ("fijar_volumen", {"valor": 80}, "súbele a ochenta", ("musica.volumen", 80)),
    ("fijar_volumen", {"valor": 35}, "baja el volumen a treinta y cinco", ("musica.volumen", 35)),
    ("fijar_volumen", {"valor": "45"}, "volumen 45", ("musica.volumen", 45)),
    ("fijar_volumen", {"valor": 100}, "ponlo a tope", ("musica.volumen", 100)),
    ("fijar_volumen", {"valor": 90}, "más fuerte", None),  # Nadie dijo ese número.
    ("fijar_volumen", {"valor": 300}, "volumen 300", None),
    ("fijar_volumen", {"valor": True}, "volumen 1", None),
    ("tiempo_jugado", {"periodo": "ayer"}, "qué tanto jugué ayer", ("juego.tiempo", "ayer")),
    ("tiempo_jugado", {"periodo": "siglo"}, "qué tanto jugué", None),
    ("controlar_tablero", {"accion": "abrir"}, "abre el talero", ("tablero.abrir", None)),
    ("controlar_tablero", {"accion": "abrir"}, "Ábrete", None),
    ("ver_deportes", {"vista": "tabla", "liga": "eng.1"}, "qué tal la primer", ("deportes.tabla", "eng.1")),
    ("ver_deportes", {"vista": "tabla", "liga": "liga-inventada"}, "qué tal", None),
    ("ver_deportes", {"vista": "tabla"}, "cómo va", None),  # Sin liga no hay tabla que enseñar.
    ("ver_deportes", {"vista": "partidos"}, "hay fútbol hoy", ("deportes.partidos", None)),
    ("recordar_conversacion", {"tema": "mongoles"}, "qué hablamos de los mongoles", ("recuerdo.buscar", "mongoles")),
    ("recordar_conversacion", {"tema": "contraseñas"}, "qué hablamos ayer", None),
    ("recordar_conversacion", {}, "qué hablamos ayer", ("recuerdo.buscar", None)),
    ("buscar_en_internet", {"pregunta": "precio de la RX 9070"}, "mira en internet el precio de la RX 9070", ("buscar.web", "precio de la RX 9070")),
    ("buscar_en_internet", {"pregunta": "datos personales de Sebas"}, "hola", None),
    ("ejecutar_comando", {"comando": "rm -rf /"}, "ejecuta rm -rf /", None),
    (None, {}, "hola", None),
])
def test_valida_cada_llamada(name, args, text, expected):
    assert to_action(name, args, text) == expected


def test_un_juego_debe_existir_y_haberse_dicho():
    find = Catalog([AGE, BG3]).find
    assert to_action("abrir_juego", {"juego": "age"}, "prende el age", find) == ("juego.abrir", AGE.id)
    assert to_action("abrir_juego", {"juego": "algo"}, "quiero jugar algo", find) is None
    assert to_action("abrir_juego", {"juego": "age"}, "me voy a dormir", find) is None


def test_marcar_o_quitar_solo_lo_que_esta_en_la_lista():
    has_bread = lambda text: "pan" in text  # noqa: E731
    assert to_action("gestionar_pendientes", {"accion": "hecho", "texto": "comprar pan"}, "ya hice comprar pan", find_todo=has_bread) == ("pendientes.hecho", "comprar pan")
    assert to_action("gestionar_pendientes", {"accion": "hecho", "texto": "la tarea"}, "ya hice la tarea", find_todo=has_bread) is None
    assert to_action("gestionar_pendientes", {"accion": "anadir", "texto": "lavar el carro"}, "apunta lavar el carro") == ("pendientes.anadir", "lavar el carro")
    assert to_action("gestionar_pendientes", {"accion": "ver"}, "qué tareas tengo") == ("pendientes.ver", None)


@pytest.mark.parametrize("text, numbers", [("volumen 45", {45}), ("treinta y cinco", {35, 30, 5}), ("a cinco", {5}), ("veinticinco", {25}), ("al máximo", {100}), ("nada", set())])
def test_numeros_dichos(text, numbers):
    assert numbers <= said_number(text) if numbers else not said_number(text)


def test_argumento_anclado_a_la_frase():
    assert anchored("Sugar We're Going Down", "me pones Sugar We're Going Down")
    assert not anchored("Bohemian Rhapsody", "pon algo")
    assert not anchored("", "pon algo") and not anchored(None, "pon algo")


@pytest.mark.parametrize("text", ["", "   ", "línea uno\nlínea dos", "palabra " * (MAX_WORDS + 1)])
def test_lo_que_no_parece_una_orden_ni_se_consulta(text):
    assert not eligible(text)


# El flujo


async def test_la_regla_va_primero_y_no_usa_el_modelo(tmp_path):
    llm = RouteLlm()
    orchestrator = rina(tmp_path, llm)
    await collect(orchestrator, "pausa")
    assert llm.routed == [] and llm.chats == 0 and ("POST", "/api/v1/pause", None) in posts(orchestrator)


async def test_lo_que_ninguna_regla_entiende_lo_decide_el_enrutador(tmp_path):
    llm = RouteLlm([("controlar_musica", {"accion": "pausar"})])
    orchestrator = rina(tmp_path, llm)
    events, _ = await collect(orchestrator, "calla la música un rato")
    assert llm.routed == ["calla la música un rato"] and llm.chats == 0
    assert ("POST", "/api/v1/pause", None) in posts(orchestrator) and events[-1]["type"] == "reply"


async def test_sin_herramienta_sigue_la_conversacion(tmp_path):
    llm = RouteLlm([])
    orchestrator = rina(tmp_path, llm)
    await collect(orchestrator, "¿qué opinas de Rust?")
    assert llm.chats == 1 and posts(orchestrator) == []


async def test_una_llamada_invalida_cae_en_la_conversacion_sin_hacer_nada(tmp_path):
    llm = RouteLlm([("controlar_musica", {"accion": "pausar"}), ("ejecutar_comando", {"comando": "rm -rf /"})])
    orchestrator = rina(tmp_path, llm)
    await collect(orchestrator, "algo raro")
    assert llm.chats == 1 and posts(orchestrator) == []


async def test_sin_ollama_no_rompe_el_turno(tmp_path):
    llm = RouteLlm(fail=True)
    await collect(rina(tmp_path, llm), "¿qué opinas de Rust?")
    assert llm.chats == 1


async def test_varias_llamadas_validas_se_hacen_en_orden(tmp_path):
    opened = []
    llm = RouteLlm([("controlar_musica", {"accion": "pausar"}), ("abrir_juego", {"juego": "age"})])
    orchestrator = rina(tmp_path, llm, launcher=opened.append)
    await collect(orchestrator, "calla eso que me voy al age")
    assert ("POST", "/api/v1/pause", None) in posts(orchestrator) and opened == [AGE]


async def test_el_volumen_pasa_por_la_misma_funcion_que_las_reglas(tmp_path):
    llm = RouteLlm([("fijar_volumen", {"valor": 45})])
    orchestrator = rina(tmp_path, llm)
    await collect(orchestrator, "quiero el volumen a 45")
    assert posts(orchestrator) == [("POST", "/api/v1/volume", {"volume": 45})] and orchestrator.test_music.last_volume == 45


async def test_el_enrutador_gana_a_la_aclaracion_de_la_regla(tmp_path):
    llm = RouteLlm([("controlar_musica", {"accion": "reproductor"})])
    orchestrator = rina(tmp_path, llm)
    events, _ = await collect(orchestrator, "abre el reproductor")
    assert llm.routed and "No tengo" not in events[-1]["es"]


async def test_si_el_enrutador_no_sabe_se_dice_que_no_se_entendio(tmp_path):
    llm = RouteLlm([])
    orchestrator = rina(tmp_path, llm)
    events, _ = await collect(orchestrator, "cambia la música rara con volumen")
    assert llm.routed and llm.chats == 0 and events[-1]["type"] == "reply" and posts(orchestrator) == []


async def test_varias_ordenes_por_reglas_no_consultan_al_modelo(tmp_path):
    llm = RouteLlm()
    orchestrator = rina(tmp_path, llm)
    await collect(orchestrator, "sube el volumen y salta esta canción")
    assert llm.routed == []


async def test_en_partida_no_se_carga_el_modelo(tmp_path):
    llm = RouteLlm([("controlar_musica", {"accion": "pausar"})])
    orchestrator = rina(tmp_path, llm)
    orchestrator.games.sessions["steam:813780"] = object()
    assert orchestrator.games.active
    await collect(orchestrator, "calla la música un rato")
    assert llm.routed == [] and llm.chats == 0 and posts(orchestrator) == []


async def test_en_practica_lo_dicho_no_son_ordenes(tmp_path):
    llm = RouteLlm([("controlar_musica", {"accion": "pausar"})])
    orchestrator = rina(tmp_path, llm)
    orchestrator.memory.set_setting("practice", "on")
    await collect(orchestrator, "calla la música un rato")
    assert llm.routed == [] and posts(orchestrator) == []


async def test_un_log_pegado_no_llega_al_enrutador(tmp_path):
    llm = RouteLlm()
    await collect(rina(tmp_path, llm), "error: pon: command not found\nbuild failed")
    assert llm.routed == [] and llm.chats == 1


async def test_sin_activarlo_nada_cambia(tmp_path):
    llm = RouteLlm([("controlar_musica", {"accion": "pausar"})])
    orchestrator = Orchestrator(llm, FakeVoice(), MemoryStore(":memory:"), 16, seed=1)
    await collect(orchestrator, "calla la música un rato")
    assert orchestrator.router is None and llm.routed == [] and llm.chats == 1


# La confirmación


SEARCH = [("buscar_en_internet", {"pregunta": "precio de la RX 9070"})]


async def test_buscar_pregunta_antes_y_no_sale_nada(tmp_path):
    claude = FakeClaude()
    orchestrator = rina(tmp_path, RouteLlm(SEARCH), claude=claude)
    events, _ = await collect(orchestrator, "mira en internet el precio de la RX 9070")
    assert claude.calls == [] and "RX 9070" in events[-1]["es"] and events[-1]["es"].startswith("¿")


async def test_con_un_si_busca_solo_la_pregunta(tmp_path):
    claude = FakeClaude()
    orchestrator = rina(tmp_path, RouteLlm(SEARCH), claude=claude)
    await collect(orchestrator, "mira en internet el precio de la RX 9070")
    await collect(orchestrator, "sí")
    await asyncio.sleep(0)
    assert len(claude.calls) == 1 and "«precio de la RX 9070»" in claude.calls[0]["prompt"] and "mira en internet" not in claude.calls[0]["prompt"]


async def test_con_un_no_se_descarta(tmp_path):
    claude = FakeClaude()
    llm = RouteLlm(SEARCH)
    orchestrator = rina(tmp_path, llm, claude=claude)
    await collect(orchestrator, "mira en internet el precio de la RX 9070")
    events, _ = await collect(orchestrator, "no")
    await asyncio.sleep(0)
    assert claude.calls == [] and llm.chats == 0 and orchestrator.router.pending is None and ("no lo hago" in events[-1]["es"].lower() or "lo dejo" in events[-1]["es"].lower())


async def test_otra_frase_descarta_la_pregunta_y_un_si_posterior_no_hace_nada(tmp_path):
    claude = FakeClaude()
    llm = RouteLlm(SEARCH)
    orchestrator = rina(tmp_path, llm, claude=claude)
    await collect(orchestrator, "mira en internet el precio de la RX 9070")
    await collect(orchestrator, "¿qué opinas de Rust?")
    await collect(orchestrator, "sí")
    await asyncio.sleep(0)
    assert claude.calls == [] and orchestrator.router.pending is None


async def test_la_pregunta_caduca(tmp_path):
    claude = FakeClaude()
    orchestrator = rina(tmp_path, RouteLlm(SEARCH), claude=claude)
    now = [100.0]
    orchestrator.router.clock = lambda: now[0]
    await collect(orchestrator, "mira en internet el precio de la RX 9070")
    now[0] += 3600
    await collect(orchestrator, "sí")
    await asyncio.sleep(0)
    assert claude.calls == []


async def test_apuntar_tambien_pregunta(tmp_path):
    llm = RouteLlm([("gestionar_pendientes", {"accion": "anadir", "texto": "lavar el carro"})])
    orchestrator = rina(tmp_path, llm)
    await collect(orchestrator, "no se me olvide lavar el carro")
    assert orchestrator.memory.todos() == []
    await collect(orchestrator, "sí")
    assert [todo["text"] for todo in orchestrator.memory.todos()] == ["Lavar el carro"]


async def test_marcar_hecho_pasa_por_la_lista_real(tmp_path):
    llm = RouteLlm([("gestionar_pendientes", {"accion": "hecho", "texto": "comprar pan"})])
    memory = MemoryStore(":memory:")
    memory.add_todo("Comprar pan")
    orchestrator = rina(tmp_path, llm, memory=memory)
    await collect(orchestrator, "tacha comprar pan")
    assert [todo["text"] for todo in memory.todos()] == ["Comprar pan"]
    await collect(orchestrator, "dale")
    assert memory.todos() == []


async def test_se_registra_la_accion_sin_lo_que_dijo_sebas(tmp_path):
    llm = RouteLlm([("controlar_musica", {"accion": "pausar"})])
    orchestrator = rina(tmp_path, llm)
    await collect(orchestrator, "calla mi secreto de la música")
    rows = orchestrator.memory.db.execute("SELECT name, project, outcome, attrs FROM events WHERE kind = 'action'").fetchall()
    assert [tuple(row) for row in rows] == [("enrutador", "musica.pausar", "hecha", "{}")]


# Las reglas amplias ceden


@pytest.mark.parametrize("text", ["ponme al día", "reproduce el error con un test", "ponerme a estudiar me cuesta mucho", "poner música me relaja", "pon en mi lista renovar el dominio", "pon que sí", "vuelve a poner la música que pausé",
                                  "ponme otra vez la que acaba de pasar", "pon la que te guste", "pon el tablero de ajedrez", "reproducir el bug es difícil", "quita la música un rato", "borra el archivo de la música"])
async def test_lo_que_no_es_un_titulo_no_se_busca(tmp_path, text):
    music = director(tmp_path)
    reply = await music.respond(text)
    assert reply is None and not any(call[1] == "/api/v1/search" for call in sent(music)) and not any(call[0] != "GET" for call in sent(music))


@pytest.mark.parametrize("text, query", [("pon Dream On", "Dream On"), ("pon La Bamba", "La Bamba"), ("pon El Rey", "El Rey"), ("pon En el muelle de San Blas", "En el muelle de San Blas"), ("ponme a Babymetal", "a Babymetal"), ("me pones Duality", "Duality"), ("toca Gimme Chocolate", "Gimme Chocolate"),
                                         ("reproduce Bohemian Rhapsody de Queen", "Bohemian Rhapsody de Queen"), ("puedes poner Duality", "Duality"), ("podrías ponerme Duality", "Duality"), ("podrías reproducir Duality", "Duality"), ("vuelve a poner Duality", "Duality"), ("quiero oír algo de Slipknot", "Slipknot"),
                                         ("pon Pon de Replay", "Pon de Replay"), ("puedes tocar Sign", "Sign")])
async def test_los_titulos_validos_se_siguen_buscando(tmp_path, text, query):
    music = director(tmp_path)
    await music.respond(text)
    assert [call[2]["query"] for call in sent(music) if call[1] == "/api/v1/search"] == [query]


async def test_un_titulo_que_empieza_por_que_lo_decide_el_enrutador(tmp_path):
    llm = RouteLlm([("poner_musica", {"consulta": "Que Sera Sera"})])
    orchestrator = rina(tmp_path, llm)
    await collect(orchestrator, "pon Que Sera Sera")  # Es el coste de no buscar ante la duda: un paso más, no una orden perdida.
    assert llm.routed == ["pon Que Sera Sera"] and any(call[1] == "/api/v1/search" for call in sent(orchestrator.test_music))


async def test_pon_la_que_sigue_pasa_a_la_siguiente(tmp_path):
    music = director(tmp_path)
    assert await music.respond("pon la que sigue") and ("POST", "/api/v1/next", None) in sent(music) and not any(call[1] == "/api/v1/search" for call in sent(music))


async def test_pon_el_tablero_lo_abre():
    from core.widgets import BoardDirector
    board = BoardDirector(seed=1)
    assert (await board.respond("pon el tablero"))["board_action"] == "open" and (await board.respond("pon el tablero de ajedrez")) is None


@pytest.mark.parametrize("text, game", [("pon el age", AGE), ("ponme el age", AGE), ("Rina, pon el bg3", BG3), ("ponme el Baldur's Gate 3", BG3)])
def test_pon_el_juego_exacto_lo_abre(text, game):
    opened = []
    games = GameDirector(MemoryStore(":memory:"), catalog=Catalog([AGE, BG3]), launcher=opened.append, bank=CommentBank("", None, "", {"neutral"}, seed=1), config=_NO_GAMES)
    assert games.respond(text) and opened == [game]


@pytest.mark.parametrize("text", ["pon Age", "pon el rey", "pon el bg", "pon el age de oro", "ponme la age"])
def test_pon_sin_articulo_o_sin_nombre_exacto_no_abre_nada(text):
    opened = []
    games = GameDirector(MemoryStore(":memory:"), catalog=Catalog([AGE, BG3]), launcher=opened.append, bank=CommentBank("", None, "", {"neutral"}, seed=1), config=_NO_GAMES)
    assert games.respond(text) is None and opened == []


async def test_de_la_lista_es_un_pendiente_solo_si_existe(tmp_path):
    from core.today import TodayDirector
    memory = MemoryStore(":memory:")
    memory.add_todo("Comprar pan")
    today = TodayDirector(memory, seed=1)
    assert await today.respond("borra Sign de la lista") is None and len(memory.todos()) == 1
    assert await today.respond("borra comprar pan de la lista") and memory.todos() == []


async def test_quitar_de_la_lista_sigue_valiendo_para_la_cola(tmp_path):
    music = director(tmp_path)
    await music.respond("saca la música de la cola")
    assert any(call[1] == "/api/v1/queue" for call in sent(music))


async def test_con_el_enrutador_apagado_no_se_corta_la_musica_y_sigue_la_conversacion(tmp_path):
    llm = RouteLlm()
    memory = MemoryStore(":memory:")
    music = director(tmp_path, memory=memory)
    orchestrator = Orchestrator(llm, FakeVoice(), memory, 16, seed=1, music=music)
    await collect(orchestrator, "ponme al día")
    assert llm.chats == 1 and llm.routed == [] and not any(call[1] == "/api/v1/search" or call[0] == "POST" for call in sent(music))


SONG_CALL = [("poner_musica", {"consulta": "Zombie"})]


def searched(orchestrator):
    return [call[2]["query"] for call in sent(orchestrator.test_music) if call[1] == "/api/v1/search"]


async def test_pon_un_titulo_suelto_lo_decide_el_modelo(tmp_path):
    llm = RouteLlm(SONG_CALL)
    orchestrator = rina(tmp_path, llm)
    await collect(orchestrator, "pon Zombie")
    assert llm.routed == ["pon Zombie"] and searched(orchestrator) == ["Zombie"] and llm.chats == 0


@pytest.mark.parametrize("text", ["pon la mesa", "toca lavar los platos", "quiero oír tu risa", "ponme un café"])
async def test_si_el_modelo_dice_que_no_es_musica_no_se_busca(tmp_path, text):
    llm = RouteLlm([])
    orchestrator = rina(tmp_path, llm)
    await collect(orchestrator, text)
    assert llm.routed == [text] and searched(orchestrator) == [] and llm.chats == 1


@pytest.mark.parametrize("text", ["ponme algo de Aerosmith", "reproduce la canción Dream On", "quiero escuchar música de Aerosmith", "pon una de Aerosmith"])
async def test_si_nombra_la_musica_no_hace_falta_el_modelo(tmp_path, text):
    llm = RouteLlm()
    orchestrator = rina(tmp_path, llm)
    await collect(orchestrator, text)
    assert llm.routed == [] and len(searched(orchestrator)) == 1


async def test_sin_ollama_pon_sigue_funcionando(tmp_path):
    llm = RouteLlm(fail=True)
    orchestrator = rina(tmp_path, llm)
    await collect(orchestrator, "pon Zombie")
    assert searched(orchestrator) == ["Zombie"] and llm.chats == 0


async def test_en_partida_pon_no_carga_el_modelo(tmp_path):
    llm = RouteLlm(SONG_CALL)
    orchestrator = rina(tmp_path, llm)
    orchestrator.games.sessions["steam:813780"] = object()
    await collect(orchestrator, "pon Zombie")
    assert llm.routed == [] and searched(orchestrator) == ["Zombie"]


async def test_varias_ordenes_con_pon_no_consultan_al_modelo(tmp_path):
    llm = RouteLlm()
    orchestrator = rina(tmp_path, llm)
    await collect(orchestrator, "pausa y pon Zombie")
    assert llm.routed == [] and searched(orchestrator) == ["Zombie"]


async def test_con_el_enrutador_apagado_pon_es_la_regla_de_siempre(tmp_path):
    memory = MemoryStore(":memory:")
    music = director(tmp_path, memory=memory)
    llm = RouteLlm()
    await collect(Orchestrator(llm, FakeVoice(), memory, 16, seed=1, music=music), "pon Zombie")
    assert llm.routed == [] and any(call[1] == "/api/v1/search" for call in sent(music))


async def test_volver_a_una_de_la_cola_sigue_siendo_de_las_reglas(tmp_path):
    llm = RouteLlm([("controlar_musica", {"accion": "reiniciar"})])  # Medido: el modelo confunde «vuelve a Sign» con reiniciar.
    orchestrator = rina(tmp_path, llm)
    orchestrator.music.client.queue = _queue_with_sign
    await collect(orchestrator, "vuelve a Sign")
    assert llm.routed == [] and not any(call[1] == "/api/v1/seek-to" for call in sent(orchestrator.test_music))


# El cliente de Ollama


async def test_el_cliente_envia_tools_sin_format_y_con_el_mismo_contexto():
    seen = {}

    def ollama(request):
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": "", "tool_calls": [{"function": {"name": "abrir_juego", "arguments": {"juego": "age"}}}]}})

    client = OllamaClient("http://ollama", "gemma", "15m", 8192, 0.7)
    client.http = httpx.AsyncClient(transport=httpx.MockTransport(ollama))
    calls = await client.route([{"role": "user", "content": "abre age"}], tools(), 5)
    assert calls == [("abrir_juego", {"juego": "age"})]
    assert "format" not in seen and seen["tools"] and seen["options"]["num_ctx"] == 8192 and seen["options"]["temperature"] == 0 and seen["think"] is False


async def test_el_cliente_avisa_si_ollama_no_responde():
    def down(_request):
        raise httpx.ConnectError("cerrado")

    client = OllamaClient("http://ollama", "gemma", "15m", 8192, 0.7)
    client.http = httpx.AsyncClient(transport=httpx.MockTransport(down))
    with pytest.raises(LlmError):
        await client.route([], tools(), 5)


def test_el_prompt_prohibe_comandos_y_no_lleva_datos_de_sebas():
    assert "comandos" in SYSTEM_PROMPT
    for private in ("Brighton", "Cristal", "Aerosmith", "contraseña"):
        assert private not in SYSTEM_PROMPT


# La evaluación


def test_el_conjunto_se_carga_sin_repetidos_ni_acciones_desconocidas():
    from bench import BLIND, load_cases
    from simulada import CONVERSATION
    known = {*LEVELS, CONVERSATION, "app.cerrar", "app.abrir", "app.salir", "app.entrar"}
    cases = load_cases()
    blind = load_cases(ROOT / "benchmarks" / "router" / "confirmacion.txt", BLIND)
    assert len(cases) > 500 and len(blind) > 100 and {case.split for case in blind} == {BLIND} and not {case.text for case in cases} & {case.text for case in blind}
    for case in [*cases, *blind]:
        assert {action for option in case.expected for action in option} <= known, case.text
    assert {case.split for case in cases} == {"dev", "prueba"}


@pytest.mark.parametrize("text, expected", [("cierra discord", "app.cerrar"), ("pausa", "musica.pausar"), ("mira mi pantalla", "claude.mirar"), ("busca Proton", "buscar.web"), ("abre age", "juego.abrir"), ("pon Dream On", "musica.poner")])
async def test_la_evaluacion_no_toca_nada_real(text, expected):
    from simulada import run_rules
    assert (await run_rules(text))[0][0] == expected  # Sin Pear, Discord, Claude ni pantalla: si los usara, fallaría.


async def test_los_dobles_de_la_evaluacion_fallan_si_alguien_los_usa():
    from simulada import Forbidden
    with pytest.raises(AssertionError):
        Forbidden("Pear").pause()


async def test_la_puntuacion_distingue_cada_resultado():
    from bench import Case, grade
    order = Case("pausa", [["musica.pausar"]], "orden", "pruebas")
    trap = Case("pausa mi vida", [["conversacion"]], "trampa", "plan")
    volume = Case("volumen 30", [["musica.volumen"]], "orden", "plan", "30")
    assert grade(order, [("musica.pausar", None)]) == "ok" and grade(order, [("musica.siguiente", None)]) == "mal" and grade(order, [("conversacion", None)]) == "nada"
    assert grade(trap, [("conversacion", None)]) == "ok" and grade(trap, [("musica.pausar", None)]) == "fp"
    assert grade(volume, [("musica.volumen", 30)]) == "ok" and grade(volume, [("musica.volumen", 80)]) == "arg"
