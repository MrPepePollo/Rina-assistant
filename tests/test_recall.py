"""Pruebas de la Fase B: historial, capturas guardadas y preguntas sobre lo hablado, sin servicios externos."""
import asyncio
import datetime
import json
import os
import re
import stat
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient

import main
from core.delegate import Delegate, load_config as load_claude
from core.orchestrator import Orchestrator
from core.persona import build_system_prompt
from core.recall import RecallDirector, find_period, find_topic, spoken_day
from core.summaries import DailySummary
from memory.captures import CaptureStore
from memory.store import MemoryStore
from test_backend import FakeLlm, FakeVoice, GOOD, collect
from test_games import AGE, T0, director
from test_presence import FakeClaude

TODAY = datetime.date(2026, 11, 5)  # Jueves.
ORIGIN = {"origin": "rina://app"}


def say(memory, es, ja="うん。"):
    return memory.add_message("s", "assistant", json.dumps({"expression": "neutral", "ja": ja, "es": es}, ensure_ascii=False))


def backdate(memory, message_id, days):
    """Mueve un mensaje a otro día: las pruebas no pueden esperar a mañana."""
    moment = datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=days)
    memory.db.execute("UPDATE messages SET created_at = ? WHERE id = ?", (moment.isoformat(timespec="seconds"), message_id))
    memory.db.commit()


def today():
    return datetime.datetime.now().date()


# Búsqueda

def test_busca_sin_acentos_ni_mayusculas():
    memory = MemoryStore(":memory:")
    first = memory.add_message("s", "user", "Me gustan los Mongoles y el camión")
    assert [row["id"] for row in memory.search_messages("mongoles")] == [first]
    assert [row["id"] for row in memory.search_messages("CAMION")] == [first]
    assert memory.search_messages("vikingos") == []


def test_busca_en_lo_dicho_y_no_en_las_claves_del_json():
    memory = MemoryStore(":memory:")
    said = say(memory, "Los mongoles van bien", "モンゴルは強い")
    assert [row["id"] for row in memory.search_messages("モンゴル")] == [said]
    assert memory.search_messages("expression") == []
    assert memory.search_messages("neutral") == []


@pytest.mark.parametrize("query", ["東京", "京", "東"])
def test_japones_corto_usa_like(query):
    memory = MemoryStore(":memory:")
    said = say(memory, "Tokio", "東京へ行く")
    assert [row["id"] for row in memory.search_messages(query)] == [said]


def test_todas_las_palabras_y_sin_las_vacias():
    memory = MemoryStore(":memory:")
    both = memory.add_message("s", "user", "el proyecto de Rina")
    memory.add_message("s", "user", "el proyecto de otra persona")
    assert [row["id"] for row in memory.search_messages("proyecto de Rina")] == [both]


@pytest.mark.parametrize("query", ['"', "%", "_", "a*", "NEAR(", "\\", "x OR y", "-"])
def test_una_busqueda_rara_no_rompe_nada(query):
    assert MemoryStore(":memory:").search_messages(query) == []


def test_el_indice_se_crea_con_mensajes_anteriores(tmp_path):
    path = tmp_path / "rina.db"
    memory = MemoryStore(path)
    message = memory.add_message("s", "user", "hablemos de mongoles")
    memory.db.executescript("DROP TABLE memory_fts; DROP TRIGGER messages_fts_insert; DROP TRIGGER messages_fts_delete;")
    memory.close()
    assert [row["id"] for row in MemoryStore(path).search_messages("mongoles")] == [message]


def test_el_mensaje_borrado_deja_de_encontrarse():
    memory = MemoryStore(":memory:")
    memory.add_message("s", "user", "secreto de mongoles")
    memory.delete_day(today().isoformat())
    assert memory.search_messages("mongoles") == [] and memory.db.execute("SELECT COUNT(*) FROM memory_fts").fetchone()[0] == 0


# Días

def test_conversacion_por_dia_local():
    memory = MemoryStore(":memory:")
    old = memory.add_message("s", "user", "antes")
    backdate(memory, old, 3)
    say(memory, "ahora", "今")
    days = memory.message_days()
    assert [item["messages"] for item in days] == [1, 1] and days[0]["day"] == today().isoformat()
    line = memory.messages_of_day(today().isoformat())[0]
    assert line["es"] == "ahora" and line["ja"] == "今" and line["role"] == "assistant" and not line["private"]


def test_borrar_un_dia_incluye_su_resumen_y_no_toca_los_demas():
    memory = MemoryStore(":memory:")
    kept = memory.add_message("s", "user", "se queda")
    backdate(memory, kept, 2)
    gone = memory.add_message("s", "user", "se va")
    day = today().isoformat()
    memory.add_summary(day, "Resumen", "haiku", [gone])
    assert memory.delete_day(day) == 1
    assert memory.summaries() == [] and [row["day"] for row in memory.message_days()] != [day]
    assert memory.search_messages("queda")


# Capturas

@pytest.fixture
def shot(tmp_path):
    path = tmp_path / "origen.png"
    path.write_bytes(b"png")
    return path


def store(tmp_path, memory=None, keep=30):
    return CaptureStore(memory or MemoryStore(":memory:"), tmp_path / "capturas", keep)


def test_captura_con_permisos_privados(tmp_path, shot):
    captures = store(tmp_path)
    token = captures.save(shot, "Age", "うん。", "Bien.", "Un mapa.")
    file = tmp_path / "capturas" / f"{token}.png"
    assert stat.S_IMODE(os.stat(tmp_path / "capturas").st_mode) == 0o700 and stat.S_IMODE(os.stat(file).st_mode) == 0o600
    assert captures.read(token) == b"png"
    saved = captures.memory.captures()[0]
    assert saved["game"] == "Age" and saved["es"] == "Bien." and saved["detail"] == "Un mapa."


def test_modo_privado_no_guarda_nada(tmp_path, shot):
    captures = store(tmp_path)
    captures.memory.set_private(True)
    assert captures.save(shot, None, "う", "s", "d") is None
    assert captures.memory.captures() == [] and not (tmp_path / "capturas").exists()


@pytest.mark.parametrize("token", ["../../rina.db", "../origen", "", "x" * 32])
def test_leer_no_acepta_rutas(tmp_path, shot, token):
    captures = store(tmp_path)
    captures.save(shot, None, "う", "s", "d")
    assert captures.read(token) is None


def test_borrado_individual(tmp_path, shot):
    captures = store(tmp_path)
    token = captures.save(shot, None, "う", "s", "d")
    other = captures.save(shot, None, "う", "s", "d")
    assert captures.delete(token) and not (tmp_path / "capturas" / f"{token}.png").exists()
    assert [item["token"] for item in captures.memory.captures()] == [other] and not captures.delete(token)


def test_caducidad_y_restos(tmp_path, shot):
    captures = store(tmp_path, keep=30)
    old = captures.save(shot, None, "う", "s", "d")
    recent = captures.save(shot, None, "う", "s", "d")
    missing = captures.save(shot, None, "う", "s", "d")
    (tmp_path / "capturas" / f"{missing}.png").unlink()
    orphan = tmp_path / "capturas" / "huerfana.png"
    orphan.write_bytes(b"x")
    long_ago = datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=31)
    captures.memory.db.execute("UPDATE captures SET created_at = ? WHERE token = ?", (long_ago.isoformat(timespec="seconds"), old))
    captures.purge()
    assert [item["token"] for item in captures.memory.captures()] == [recent]
    assert sorted(path.stem for path in (tmp_path / "capturas").iterdir()) == [recent]


def look(tmp_path, claude=None, game=None, private=False):
    memory = MemoryStore(":memory:")
    memory.private = private
    captures = store(tmp_path, memory)

    def fake_capture(path):
        Path(path).write_bytes(b"png")

    delegate = Delegate(memory, claude or FakeClaude(), {"neutral"}, load_claude(), lambda: "carácter", seed=1, capture=fake_capture, current_game=lambda: game, captures=captures)
    delegate.notices = asyncio.Queue()
    return delegate, captures


async def run_look(delegate):
    delegate.look()
    await asyncio.gather(*delegate.jobs)
    return delegate.notices.get_nowait()


async def test_mirar_guarda_copia_con_comentario_y_partida(tmp_path):
    claude = FakeClaude()
    delegate, captures = look(tmp_path, claude, game="Age of Empires")
    item = await run_look(delegate)
    saved = captures.memory.captures()[0]
    assert saved["game"] == "Age of Empires" and saved["es"] == "Bien." and saved["detail"] == "Se ve un mapa." and item["say"]["capture"] == saved["token"]
    assert not claude.calls[0]["folder"].exists()  # La carpeta que Claude pudo leer no sobrevive.
    assert str(tmp_path) not in claude.calls[0]["cwd"]


async def test_mirar_en_modo_privado_no_guarda(tmp_path):
    delegate, captures = look(tmp_path, private=True)
    item = await run_look(delegate)
    assert captures.memory.captures() == [] and "capture" not in item["say"]


async def test_si_claude_falla_no_queda_captura(tmp_path):
    from claude.cli import ClaudeError

    class Failing:
        async def structured(self, *args, **options):
            raise ClaudeError("no")

    delegate, captures = look(tmp_path, Failing())
    await run_look(delegate)
    assert captures.memory.captures() == [] and not (tmp_path / "capturas").exists()


def make_with_capture(tmp_path):
    delegate, captures = look(tmp_path)
    orchestrator = Orchestrator(FakeLlm(GOOD), FakeVoice(), captures.memory, 16, seed=1, delegate=delegate, recall=RecallDirector(captures.memory, captures, seed=1))
    return orchestrator, captures


async def deliver(orchestrator, item):
    async def ignore(_):
        pass
    await orchestrator.deliver({**item, "queued_at": time.monotonic()}, ignore, ignore)


async def test_comentario_de_captura_no_entra_en_resumenes_ni_respuestas(tmp_path):
    orchestrator, captures = make_with_capture(tmp_path)
    memory = captures.memory
    memory.add_message("s", "user", "hola de verdad")
    await deliver(orchestrator, await run_look(orchestrator.delegate))
    token = memory.captures()[0]["token"]
    line = memory.messages_of_day(today().isoformat())[-1]
    assert line["capture"] == token
    shared = memory.shareable_messages_by_day(today())[today().isoformat()]
    assert [row["text"] for row in shared] == ["hola de verdad"]
    assert memory.search_messages("Bien", shareable=True) == [] and memory.search_messages("Bien")[0]["capture"] == token


async def test_el_resumen_diario_no_lleva_lo_visto(tmp_path):
    orchestrator, captures = make_with_capture(tmp_path)
    memory = captures.memory
    for index in range(5):
        backdate(memory, memory.add_message("s", "user", f"mensaje {index}"), 1)
    await deliver(orchestrator, await run_look(orchestrator.delegate))
    backdate(memory, memory.messages_of_day(today().isoformat())[-1]["id"], 1)
    seen = []

    class Summarizer:
        async def structured(self, prompt, *args, **options):
            seen.append(prompt)
            return {"text": "Resumen"}

    await DailySummary(memory, Summarizer(), load_claude()).run_if_due()
    assert seen and "mensaje 4" in seen[0] and "Bien." not in seen[0]


async def test_borrar_un_dia_incluye_sus_capturas(tmp_path):
    orchestrator, captures = make_with_capture(tmp_path)
    await deliver(orchestrator, await run_look(orchestrator.delegate))
    token = captures.memory.captures()[0]["token"]
    orchestrator.recall.delete("day", today().isoformat())
    assert captures.memory.captures() == [] and not (tmp_path / "capturas" / f"{token}.png").exists()


async def test_resumen_del_dia_se_escribe_como_recuerdo_de_rina(tmp_path):
    memory = MemoryStore(str(tmp_path / "t.db"))
    for index in range(5):
        backdate(memory, memory.add_message("s", "user", f"mensaje {index}"), 1)
    system_prompts = []

    class Summarizer:
        async def structured(self, prompt, model, system_prompt, *args, **options):
            system_prompts.append(system_prompt)
            assert model == "sonnet" and options["effort"] == "medium"
            return {"text": "Sebas jugó a Age. Yo solo miré."}

    await DailySummary(memory, Summarizer(), load_claude()).run_if_due()
    assert "primera persona" in system_prompts[0] and "femenino" in system_prompts[0]
    assert memory.summaries()[0]["text"] == "Sebas jugó a Age. Yo solo miré."
    assert "あなた自身の記憶" in build_system_prompt(summaries=["Yo solo miré."])


def test_diagnostico_no_alcanza_los_datos_de_rina():
    calls = []

    class Recorder:
        async def structured(self, prompt, *args, **options):
            calls.append(options)
            return {}

    async def scenario():
        memory = MemoryStore(":memory:")
        delegate = Delegate(memory, Recorder(), {"neutral"}, load_claude(), lambda: "", seed=1, readable=lambda cwd: "/proyecto")
        delegate.notices = asyncio.Queue()
        delegate._diagnose({"name": "make", "tail": "x", "cwd": "/proyecto"})
        await asyncio.gather(*delegate.jobs)

    asyncio.run(scenario())
    data = str(Path(__file__).resolve().parents[1] / "data")
    for tool in ("Read", "Grep", "Glob"):
        assert f"{tool}(/{data}/**)" in calls[0]["deny"]


# Fechas

@pytest.mark.parametrize("text, since, until", [
    ("ayer de los mongoles", "2026-11-04", "2026-11-04"),
    ("anteayer", "2026-11-03", "2026-11-03"),
    ("hoy", "2026-11-05", "2026-11-05"),
    ("hace 3 días", "2026-11-02", "2026-11-02"),
    ("hace dos semanas", "2026-10-22", "2026-10-22"),
    ("la semana pasada", "2026-10-26", "2026-11-01"),
    ("esta semana", "2026-11-02", "2026-11-05"),
    ("el mes pasado", "2026-10-01", "2026-10-31"),
    ("el lunes", "2026-11-02", "2026-11-02"),
    ("el miércoles", "2026-11-04", "2026-11-04"),
    ("el jueves", "2026-10-29", "2026-10-29"),  # Hoy es jueves: se pregunta por lo pasado.
    ("de los mongoles", None, None),
])
def test_fechas_las_calcula_el_codigo(text, since, until):
    assert find_period(text, TODAY)[:2] == (since, until)


@pytest.mark.parametrize("day, expected", [("2026-11-05", "hoy"), ("2026-11-04", "ayer"), ("2026-11-03", "anteayer"), ("2026-11-01", "el domingo 1"), ("2026-10-20", "el 20 de octubre")])
def test_dia_dicho(day, expected):
    assert spoken_day(day, TODAY) == expected


@pytest.mark.parametrize("rest, topic", [(" de los mongoles", "mongoles"), (" sobre mi proyecto", "proyecto"), (" acerca de la película de Naruto", "película de Naruto"), (" de eso", ""), ("", "")])
def test_tema(rest, topic):
    assert find_topic(rest) == topic


# Preguntas sobre lo hablado

def recall(memory=None):
    return RecallDirector(memory or MemoryStore(":memory:"), seed=1)


@pytest.mark.parametrize("text", [
    "¿qué me dijiste ayer de los mongoles?", "Rina, ¿qué me dijiste de los mongoles?", "qué te dije sobre los mongoles", "¿cuándo hablamos de los mongoles?",
    "¿te acuerdas de lo que hablamos sobre los mongoles?", "¿recuerdas lo que te dije de los mongoles?", "¿te dije algo de los mongoles?", "¿hablamos de los mongoles?",
])
def test_reconoce_la_pregunta(text):
    memory = MemoryStore(":memory:")
    backdate(memory, memory.add_message("s", "user", "Prefiero a los mongoles"), 1)
    assert "recall" in recall(memory).respond(text)


@pytest.mark.parametrize("text", ["hola", "¿qué es un mongol?", "¿qué dijiste?", "¿qué me dijiste?", "hablamos de eso mañana", "hablamos luego", "Recuerda que me gustan los mongoles", "¿qué opinas de los mongoles?"])
def test_no_confunde_otras_frases(text):
    assert recall().respond(text) is None


def test_memo_con_fecha_de_codigo_y_contexto():
    memory = MemoryStore(":memory:")
    backdate(memory, memory.add_message("s", "user", "¿Qué civilización juego?"), 1)
    backdate(memory, say(memory, "Prueba los mongoles", "モンゴル、いいよ。"), 1)
    answer = recall(memory).respond("¿qué me dijiste de los mongoles?")
    assert "昨日 璃奈: Prueba los mongoles" in answer["recall"] and "昨日 セバス: ¿Qué civilización juego?" in answer["recall"]
    assert answer["lead_es"] == "ayer" and answer["lead_ja"] == "昨日" and answer["add_date"]
    assert answer["widget"] == {"type": "history", "open": False, "title": "Historial", "query": "mongoles", "day": None}


def test_el_periodo_filtra():
    memory = MemoryStore(":memory:")
    backdate(memory, memory.add_message("s", "user", "mongoles antiguos"), 5)
    answer = recall(memory).respond("¿qué me dijiste ayer de los mongoles?")
    assert answer["expression"] == "thinking" and "recall" not in answer


def test_de_que_hablamos_un_dia():
    memory = MemoryStore(":memory:")
    backdate(memory, memory.add_message("s", "user", "Tema de ayer"), 1)
    answer = recall(memory).respond("¿de qué hablamos ayer?")
    assert "Tema de ayer" in answer["recall"] and not answer["add_date"]


def test_de_que_hablamos_la_semana_pasada():
    memory = MemoryStore(":memory:")
    backdate(memory, memory.add_message("s", "user", "Tema viejo"), today().weekday() + 3)
    assert "Tema viejo" in recall(memory).respond("¿de qué hablamos la semana pasada?")["recall"]


def test_no_cuenta_lo_privado_fuera_del_modo_privado():
    memory = MemoryStore(":memory:")
    memory.set_private(True)
    backdate(memory, memory.add_message("s", "user", "mongoles privados"), 1)
    memory.set_private(False)
    assert "recall" not in recall(memory).respond("¿qué te dije de los mongoles?")
    memory.set_private(True)
    assert "mongoles privados" in recall(memory).respond("¿qué te dije de los mongoles?")["recall"]


def test_no_se_encuentra_a_si_misma():
    memory = MemoryStore(":memory:")
    first = memory.add_message("s", "user", "¿qué te dije de los mongoles?")
    question = memory.add_message("s", "user", "¿qué te dije de los mongoles?")
    assert first and "recall" not in recall(memory).respond("¿qué te dije de los mongoles?", question)


async def test_rina_responde_con_la_fecha_del_codigo():
    memory = MemoryStore(":memory:")
    backdate(memory, memory.add_message("s", "user", "Prefiero a los mongoles"), 1)
    llm = FakeLlm(GOOD)
    orchestrator = Orchestrator(llm, FakeVoice(), memory, 16, seed=1)
    events, audio = await collect(orchestrator, "¿qué te dije de los mongoles?")
    reply = events[-1]
    assert reply["es"].startswith("Fue ayer. Sí, está bien.") and "昨日の話。" in reply["ja"] and audio
    assert reply["widget"]["type"] == "history" and reply["widget"]["open"] is False and reply["widget"]["query"] == "mongoles"
    assert "Prefiero a los mongoles" in llm.seen[-1]["content"] and "システムメモ" in llm.seen[-1]["content"]
    assert memory.messages_of_day(today().isoformat())[-1]["es"].startswith("Fue ayer.")  # También queda en el historial.


async def test_sin_registro_no_consulta_al_modelo():
    llm = FakeLlm(GOOD)
    events, _ = await collect(Orchestrator(llm, FakeVoice(), MemoryStore(":memory:"), 16, seed=1), "¿qué te dije de los mongoles?")
    assert llm.calls == 0 and events[-1]["expression"] == "thinking"


async def test_en_partida_no_carga_el_modelo(tmp_path):
    games = director(tmp_path)
    backdate(games.memory, games.memory.add_message("s", "user", "Prefiero a los mongoles"), 1)
    llm = FakeLlm(GOOD)
    orchestrator = Orchestrator(llm, FakeVoice(), games.memory, 16, seed=1, games=games)
    games.tick({AGE.id}, T0)
    events, _ = await collect(orchestrator, "¿qué te dije de los mongoles?")
    assert llm.calls == 0 and "ayer" in events[-1]["es"] and "昨日" in events[-1]["ja"] and "{" not in events[-1]["ja"] and events[-1]["widget"]["open"] is False


# Abrir los widgets

@pytest.mark.parametrize("text, kind", [
    ("abre el historial", "history"), ("muestra mis conversaciones", "history"), ("Rina, enséñame el historial", "history"),
    ("muestra tus capturas", "captures"), ("¿qué has visto?", "captures"), ("¿qué viste?", "captures"), ("muéstrame lo que viste", "captures"),
    ("abre tu memoria", "memory"), ("¿qué recuerdas de mí?", "memory"), ("¿qué sabes de mí?", "memory"),
])
async def test_ordenes_abren_el_widget(text, kind):
    llm = FakeLlm(GOOD)
    events, _ = await collect(Orchestrator(llm, FakeVoice(), MemoryStore(":memory:"), 16, seed=1), text)
    assert events[-1]["widget"]["type"] == kind and events[-1]["widget"]["open"] and llm.calls == 0


async def test_buscar_en_historial_no_va_a_internet():
    orchestrator = Orchestrator(FakeLlm(GOOD), FakeVoice(), MemoryStore(":memory:"), 16, seed=1, delegate=Delegate(MemoryStore(":memory:"), FakeClaude(), {"neutral"}, load_claude(), seed=1))
    events, _ = await collect(orchestrator, "busca en el historial mongoles")
    assert events[-1]["widget"]["query"] == "mongoles" and not orchestrator.delegate.jobs


async def test_recuerdas_no_guarda_preferencias_rotas():
    memory = MemoryStore(":memory:")
    await collect(Orchestrator(FakeLlm(GOOD), FakeVoice(), memory, 16, seed=1), "recuerdas lo que te dije de los mongoles")
    assert memory.preferences() == []


def test_textos_de_memoria_sin_letras_latinas():
    lines = json.loads((Path(__file__).resolve().parents[1] / "persona" / "avisos_memoria.json").read_text(encoding="utf-8"))
    for group in lines.values():
        for line in group["lines"]:
            assert not re.search(r"[A-Za-z]", re.sub(r"\{\w\}", "", line["ja"]))


# Vistas y borrado

def test_vista_del_historial_elige_el_ultimo_dia_y_busca():
    memory = MemoryStore(":memory:")
    backdate(memory, memory.add_message("s", "user", "mongoles"), 2)
    memory.add_message("s", "user", "hola")
    view = recall(memory).view("history")
    assert view["day"] == today().isoformat() and [line["es"] for line in view["messages"]] == ["hola"]
    assert [line["es"] for line in recall(memory).view("history", query="mongoles")["results"]] == ["mongoles"]
    assert recall(memory).view("history", day="no-es-un-dia")["day"] == today().isoformat()
    assert recall(memory).view("otra") is None


def test_historial_va_del_mas_reciente_al_mas_antiguo_y_por_paginas():
    memory = MemoryStore(":memory:")
    for number in range(45):
        memory.add_message("s", "user", f"mongoles {number}")
    first = recall(memory).view("history")
    assert (first["page"], first["pages"], first["total"]) == (1, 3, 45)
    assert [line["es"] for line in first["messages"]][:2] == ["mongoles 44", "mongoles 43"] and len(first["messages"]) == 20
    last = recall(memory).view("history", page=3)
    assert [line["es"] for line in last["messages"]][-1] == "mongoles 0" and len(last["messages"]) == 5
    assert memory.messages_of_day(today().isoformat())[0]["es"] == "mongoles 0"  # Los resúmenes siguen leyendo el día en orden.
    found = recall(memory).view("history", query="mongoles", page=2)
    assert (found["page"], found["pages"], found["total"]) == (2, 3, 45)
    assert found["results"][0]["es"] == "mongoles 24" and len(found["results"]) == 20


@pytest.mark.parametrize("page, expected", [(99, 3), (0, 1), (-2, 1), ("2", 1), (True, 1), (None, 1)])
def test_historial_corrige_la_pagina_que_no_existe(page, expected):
    memory = MemoryStore(":memory:")
    for number in range(45):
        memory.add_message("s", "user", f"hola {number}")
    assert recall(memory).view("history", page=page)["page"] == expected


def test_historial_vacio_tiene_una_sola_pagina():
    view = recall(MemoryStore(":memory:")).view("history")
    assert (view["day"], view["page"], view["pages"], view["total"], view["messages"]) == (None, 1, 1, 0, [])
    assert recall(MemoryStore(":memory:")).view("history", query="nada")["results"] == []


def test_vista_de_memoria_y_borrados():
    memory = MemoryStore(":memory:")
    memory.set_preference("cafe", "Me gusta el café")
    summary = memory.add_summary("2026-11-01", "Resumen", "haiku", [])
    now = datetime.datetime.now(datetime.UTC)
    memory.add_listen("Aerosmith", "Crazy", None, "id", now - datetime.timedelta(minutes=4), now)
    event = memory.open_game_session("age", "Age of Empires", now - datetime.timedelta(hours=1), "rina")
    memory.close_game_session(event, now)
    director = recall(memory)
    view = director.view("memory")
    assert view["preferences"][0]["value"] == "Me gusta el café" and view["summaries"][0]["id"] == summary
    assert view["artists"][0]["artist"] == "Aerosmith" and view["games"][0] == {"name": "Age of Empires", "seconds": 3600}
    for what, target in (("preference", "cafe"), ("summary", summary), ("music", None), ("game", "Age of Empires")):
        director.delete(what, target)
    view = director.view("memory")
    assert not view["preferences"] and not view["summaries"] and not view["artists"] and not view["games"]


def test_no_borra_una_partida_en_curso():
    memory = MemoryStore(":memory:")
    now = datetime.datetime.now(datetime.UTC)
    memory.open_game_session("age", "Age of Empires", now, "rina")
    assert memory.delete_play_history("Age of Empires") == 0


@pytest.mark.parametrize("what, target", [("day", "1' OR 1=1"), ("day", 5), ("capture", "../rina"), ("summary", "uno"), ("preference", 3), ("game", None), ("otra", "x")])
def test_borrado_no_reconocido_no_hace_nada(what, target):
    memory = MemoryStore(":memory:")
    memory.add_message("s", "user", "se queda")
    memory.set_preference("cafe", "café")
    recall(memory).delete(what, target)
    assert memory.message_days() and memory.preferences()


async def test_repetir_un_mensaje_no_lo_guarda_de_nuevo():
    memory = MemoryStore(":memory:")
    said = say(memory, "Hola", "こんにちは。")
    user = memory.add_message("s", "user", "hola")
    voice = FakeVoice()
    orchestrator = Orchestrator(FakeLlm(GOOD), voice, memory, 16, seed=1)
    sent, audio = [], []

    async def send_json(event):
        sent.append(event)

    async def send_bytes(data):
        audio.append(data)

    await orchestrator.replay(said, send_json, send_bytes)
    assert voice.spoken == ["こんにちは。"] and sent[-1]["es"] == "Hola" and audio and sent[-1]["widget"] is None
    await orchestrator.replay(user, send_json, send_bytes)
    await orchestrator.replay(9999, send_json, send_bytes)
    assert len(sent) == 1 and memory.db.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 2


# Servidor

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("RINA_DATABASE", str(tmp_path / "rina.db"))
    monkeypatch.setenv("RINA_CAPTURES", str(tmp_path / "capturas"))
    monkeypatch.setenv("RINA_TOKEN_FILE", str(tmp_path / "token"))
    monkeypatch.setenv("RINA_COMMENTS", str(tmp_path / "comentarios"))
    monkeypatch.setenv("RINA_MEDIA", str(tmp_path / "media"))
    monkeypatch.setenv("RINA_PEAR_TOKEN", str(tmp_path / "pear"))
    monkeypatch.setenv("RINA_NO_LAUNCH", "1")
    with TestClient(main.app) as test_client:
        yield test_client


def saved_capture(client, tmp_path, shot):
    return client.app.state.orchestrator.recall.captures.save(shot, "Age", "うん。", "Bien.", "Un mapa.")


def playing(client):
    """Una partida en marcha, como Football Manager abierto antes que Rina."""
    games = client.app.state.orchestrator.games
    catalog_game = type("Game", (), {"id": "fm", "name": "Football Manager 26"})()
    games.sessions["fm"] = type("Session", (), {"game": catalog_game})()
    return games


def game_modes(socket):
    """Los avisos de modo juego hasta que el servidor responde a una consulta de memoria."""
    socket.send_json({"type": "memory", "view": "memory", "seq": 1})
    found = []
    while True:
        event = socket.receive_json()
        if event["type"] == "memory_data":
            return found
        if event["type"] == "game_mode":
            found.append(event["on"])


def test_abrir_con_el_icono_en_partida_la_muestra(client):
    games = playing(client)
    with client.websocket_connect("/ws?show=1", headers=ORIGIN) as socket:
        assert True not in game_modes(socket)  # Nunca llega a ocultarse.
    assert not games.active and games.dismissed


def test_reconectar_en_partida_la_mantiene_oculta(client):
    games = playing(client)
    with client.websocket_connect("/ws", headers=ORIGIN) as socket:
        assert game_modes(socket) == [True]
    assert games.active


def test_pulsar_el_icono_con_rina_abierta_la_devuelve(client):
    games = playing(client)
    with client.websocket_connect("/ws", headers=ORIGIN) as socket:
        assert game_modes(socket) == [True]
        socket.send_json({"type": "show"})
        assert game_modes(socket) == [False]
    assert not games.active


def test_sin_partida_abrir_no_cambia_nada(client):
    games = client.app.state.orchestrator.games
    with client.websocket_connect("/ws?show=1", headers=ORIGIN) as socket:
        socket.send_json({"type": "show"})
        assert game_modes(socket) == []
    assert not games.dismissed


def test_una_pagina_web_no_puede_pedir_que_se_muestre(client):
    games = playing(client)
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws?show=1", headers={"origin": "https://otra.example"}):
            pass
    assert games.active


def test_la_imagen_solo_se_sirve_a_la_app(client, tmp_path, shot):
    token = saved_capture(client, tmp_path, shot)
    answer = client.get(f"/captures/{token}", headers=ORIGIN)
    assert answer.status_code == 200 and answer.content == b"png" and answer.headers["cache-control"] == "no-store"
    assert answer.headers["access-control-allow-origin"] == "rina://app"
    assert client.get(f"/captures/{token}").status_code == 404
    assert client.get(f"/captures/{token}", headers={"origin": "https://otra.example"}).status_code == 404
    assert client.get("/captures/" + "0" * 32, headers=ORIGIN).status_code == 404


def test_websocket_entrega_y_borra(client, tmp_path, shot):
    token = saved_capture(client, tmp_path, shot)
    with client.websocket_connect("/ws", headers=ORIGIN) as socket:
        socket.send_json({"type": "memory", "view": "captures", "seq": 7})
        data = socket.receive_json()
        while data["type"] != "memory_data":
            data = socket.receive_json()
        assert data["seq"] == 7 and data["data"]["captures"][0]["token"] == token and data["data"]["keepDays"] == 30
        socket.send_json({"type": "memory_delete", "view": "captures", "seq": 8, "what": "capture", "target": token})
        data = socket.receive_json()
        assert data["seq"] == 8 and data["data"]["captures"] == []
    assert client.get(f"/captures/{token}", headers=ORIGIN).status_code == 404
