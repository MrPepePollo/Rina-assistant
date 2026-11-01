"""Pruebas de los avisos de Claude Code: qué se dice, cuándo y qué nunca llega."""
import asyncio

import pytest

from core.claude_code import ClaudeCodeDirector, load_bank, load_config

CONFIG = {"min_turn_seconds": 60, "ask_after_seconds": 0, "forget_minutes": 240}


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


class Game:
    active = False


@pytest.fixture
def director():
    item = ClaudeCodeDirector(config=CONFIG, seed=1, clock=Clock())
    item.notices, item.games = asyncio.Queue(), Game()
    return item


def said(director):
    items = []
    while not director.notices.empty():
        items.append(director.notices.get_nowait()["say"])
    return items


def test_el_banco_tiene_todos_los_avisos_y_sus_variables():
    bank = load_bank()
    assert set(bank) == {"done", "needs_you", "limit", "failed"} and load_config()["min_turn_seconds"] == 60
    for group in bank.values():
        assert len(group["lines"]) >= 2
        for line in group["lines"]:
            line["ja"].format(d="1分")
            assert "{p}" in line["es"] and "{p}" not in line["ja"]  # VOICEVOX lee mal los nombres latinos.


def test_turno_largo_avisa_al_terminar_con_duracion_y_proyecto(director):
    director.record("UserPromptSubmit", "a", "rina")
    director.clock.now += 133
    director.record("Stop", "a", "rina")
    [reply] = said(director)
    assert reply["expression"] == "nikkorin" and "rina" in reply["es"] and "2 min 13 s" in reply["es"] and "rina" not in reply["ja"]


def test_turno_corto_o_sin_inicio_conocido_no_avisa(director):
    director.record("UserPromptSubmit", "a", "rina")
    director.clock.now += 59
    director.record("Stop", "a", "rina")
    director.clock.now += 300
    director.record("Stop", "a", "rina")  # Rina se abrió a media tarea, o un segundo Stop del mismo turno.
    director.record("Stop", "b", "otro")
    assert said(director) == []


def test_las_herramientas_y_el_resto_de_eventos_no_hablan(director):
    for event in ("SessionStart", "PreToolUse", "PostToolUse", "PostToolBatch", "SubagentStart", "SubagentStop", "PreCompact", "PostCompact", "TaskCreated",
                  "TaskCompleted", "ConfigChange", "InstructionsLoaded", "CwdChanged", "DirectoryAdded", "TeammateIdle", "Setup", "UserPromptExpansion",
                  "PreModelSwitch", "PostModelSwitch"):
        director.record(event, "a", "rina", tool="Bash")
    director.record("Notification", "a", "rina", notification="idle_prompt")
    assert said(director) == []
    assert director.view()["events"]["PreToolUse"] == 1


def permiso(director, *events):
    async def run():
        for event, tool, notification in events:
            director.record(event, "a", "rina", tool=tool, notification=notification)
        await asyncio.sleep(0.01)
    asyncio.run(run())
    return said(director)


def test_permiso_sin_responder_avisa_una_vez_aunque_llegue_dos_veces(director):
    replies = permiso(director, ("PermissionRequest", "Bash", ""), ("Notification", "", "permission_prompt"))
    assert len(replies) == 1 and "rina" in replies[0]["es"]
    assert director.view()["sessions"][0]["state"] == "esperándote"


def test_permiso_respondido_a_tiempo_no_avisa(director):
    assert permiso(director, ("PermissionRequest", "Bash", ""), ("PostToolUse", "Bash", "")) == []
    assert director.view()["sessions"][0]["state"] == "trabajando"


def test_otra_herramienta_en_paralelo_no_cancela_la_espera(director):
    replies = permiso(director, ("PermissionRequest", "Bash", ""), ("PostToolUse", "Read", ""))
    assert len(replies) == 1


@pytest.mark.parametrize("event,notification", [("Notification", "agent_needs_input"), ("Notification", "elicitation_dialog"), ("Elicitation", "")])
def test_preguntas_de_otro_tipo_tambien_avisan(director, event, notification):
    assert len(permiso(director, (event, "", notification))) == 1


@pytest.mark.parametrize("error,kind", [("rate_limit", "limit"), ("billing_error", "limit"), ("server_error", "failed"), ("cosa_nueva", "failed")])
def test_fallo_siempre_avisa_segun_el_tipo(director, error, kind):
    director.record("StopFailure", "a", "rina", error=error)
    [reply] = said(director)
    assert reply["expression"] == load_bank()[kind]["expression"]
    assert director.view()["sessions"][0]["state"] == "con error"


def test_en_partida_no_interrumpe_pero_sigue_la_sesion(director):
    director.games.active = True
    director.record("UserPromptSubmit", "a", "rina")
    director.clock.now += 100
    director.record("Stop", "a", "rina")
    director.record("StopFailure", "a", "rina", error="rate_limit")
    assert said(director) == [] and director.view()["sessions"][0]["project"] == "rina"


def test_las_sesiones_terminan_y_las_abandonadas_se_olvidan(director):
    director.record("SessionStart", "a", "uno")
    director.record("SessionStart", "b", "dos")
    director.record("SessionEnd", "a")
    assert [item["project"] for item in director.view()["sessions"]] == ["dos"]
    director.clock.now += 240 * 60 + 1
    assert director.view()["sessions"] == []
    assert director.view()["events"]["SessionEnd"] == 1


def test_el_nombre_del_proyecto_pasa_por_el_filtro_de_secretos(director):
    director.record("SessionStart", "a", "sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789")
    assert "abcdefghijklmnop" not in director.view()["sessions"][0]["project"]
