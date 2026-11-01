"""Pruebas del orquestador y del servidor, sin Ollama ni VOICEVOX."""
import asyncio
import json
import random

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from core.orchestrator import Orchestrator, parse_reply
from core.persona import BoardVoice, build_system_prompt, fix_gender, limit_ellipsis, load_board_calls
from llm.ollama import LlmError
from memory.store import MemoryStore

GOOD = json.dumps({"expression": "nikkorin", "ja": "うん、いいよ。", "es": "Sí, está bien."}, ensure_ascii=False)


class FakeLlm:
    def __init__(self, *answers):
        self.answers, self.calls, self.seen = list(answers), 0, None

    async def chat(self, messages, schema, seed=None):
        self.calls += 1
        self.seen = messages
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        if answer == "hang":
            await asyncio.sleep(30)
        return answer


class FakeVoice:
    def __init__(self, fail=False):
        self.fail, self.spoken = fail, []

    def speak(self, text):
        if self.fail:
            raise ConnectionError("sin motor")
        self.spoken.append(text)
        return b"RIFF", [(0.0, None), (0.1, "あ"), (0.3, None)], 0.4, {}


async def collect(orchestrator, text):
    events, audio = [], []

    async def send_json(event):
        events.append(event)

    async def send_bytes(data):
        audio.append(data)

    await orchestrator.handle(text, send_json, send_bytes)
    return events, audio


def make(llm, voice=None, memory=None):
    return Orchestrator(llm, voice or FakeVoice(), memory or MemoryStore(":memory:"), 16, seed=1)


async def test_flujo_normal():
    events, audio = await collect(make(FakeLlm(GOOD)), "Hola")
    assert events[0] == {"type": "state", "state": "thinking"}
    reply = events[-1]
    assert reply["type"] == "reply" and reply["expression"] == "nikkorin" and reply["hasAudio"]
    assert reply["timeline"] and reply["error"] is None and audio == [b"RIFF"]


async def test_json_invalido_reintenta_y_recupera():
    llm = FakeLlm("{no es json", GOOD)
    events, _ = await collect(make(llm), "Hola")
    assert llm.calls == 2 and events[-1]["expression"] == "nikkorin" and events[-1]["error"] is None


async def test_json_invalido_persistente_no_se_guarda():
    memory = MemoryStore(":memory:")
    events, audio = await collect(make(FakeLlm("nada"), memory=memory), "Hola")
    assert events[-1]["error"] and audio
    assert [m["role"] for m in memory.recent_messages(10)] == ["user"]


async def test_modelo_caido_no_rompe():
    events, audio = await collect(make(FakeLlm(LlmError("Ollama no responde"))), "Hola")
    assert events[-1]["expression"] == "gaan" and "Ollama" in events[-1]["error"] and audio


async def test_voz_caida_deja_subtitulos():
    events, audio = await collect(make(FakeLlm(GOOD), FakeVoice(fail=True)), "Hola")
    assert not events[-1]["hasAudio"] and "voz" in events[-1]["error"] and events[-1]["es"] and not audio


async def test_cancelar_no_guarda_respuesta():
    memory = MemoryStore(":memory:")
    orchestrator = make(FakeLlm("hang"), memory=memory)

    async def noop(_):
        pass

    task = asyncio.create_task(orchestrator.handle("Hola", noop, noop))
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert [m["role"] for m in memory.recent_messages(10)] == ["user"]


async def test_preferencia_sobrevive_al_reinicio(tmp_path):
    path = str(tmp_path / "rina.db")
    memory = MemoryStore(path)
    await collect(make(FakeLlm(GOOD), memory=memory), "Rina, recuerda que me gusta jugar con los persas.")
    memory.close()

    reopened = MemoryStore(path)
    assert [p["value"] for p in reopened.preferences()] == ["me gusta jugar con los persas"]
    llm = FakeLlm(GOOD)
    await collect(make(llm, memory=reopened), "¿Con quién juego?")
    assert "persas" in llm.seen[0]["content"]
    assert any(m["content"].startswith("Rina, recuerda") for m in llm.seen)


async def test_mensaje_vacio_se_ignora():
    llm = FakeLlm(GOOD)
    events, _ = await collect(make(llm), "   ")
    assert not events and llm.calls == 0


def test_parse_reply_expresion_desconocida_es_neutral():
    assert parse_reply(json.dumps({"expression": "x", "ja": "a", "es": "b"}), {"neutral"})["expression"] == "neutral"
    assert parse_reply("[]", {"neutral"}) is None
    assert parse_reply(json.dumps({"expression": "neutral", "ja": " ", "es": "b"}), {"neutral"}) is None


def test_tablero_respeta_intervalo_y_no_repite():
    calls = load_board_calls()
    board = BoardVoice(calls, seed=3)
    results = [board.apply("nikkorin", "よし。", "Bien.")[2] for _ in range(60)]
    indices = [i for i, call in enumerate(results) if call]
    assert indices and all(b - a > 2 for a, b in zip(indices, indices[1:]))
    spoken = [call for call in results if call]
    assert all(a != b for a, b in zip(spoken, spoken[1:]))
    assert board.apply("neutral", "よし。", "Bien.")[2] is None


def test_anuncio_conserva_subtitulo_y_voz():
    board = BoardVoice({"mun": [{"ja": "むんっ", "es": "mun"}]}, seed=1)
    ja, es, call = board.apply("mun", "やる。", "Lo haré.")
    assert call == "むんっ" and "璃奈ちゃんボード、むんっ。" in ja and "Rina-chan Board: ¡mun!" in es


def test_limite_de_pausas():
    rng = random.Random(0)
    for _ in range(50):
        assert limit_ellipsis("……えっと……ログ……見せて。", rng).count("…") <= 2
    assert limit_ellipsis("うん、見せて。", rng) == "うん、見せて。"


def test_genero_de_sebas():
    assert fix_gender("Bienvenida. Veámoslo juntas.") == "Bienvenido. Veámoslo juntos."


def test_prompt_incluye_gustos_y_recuerdos():
    prompt = build_system_prompt(["me gustan los persas"])
    assert "鋼の錬金術師" in prompt and "エアロスミス" in prompt and "persas" in prompt


@pytest.fixture
def client(monkeypatch, tmp_path):
    import main

    class NoClose(FakeLlm):
        async def close(self):
            pass

    monkeypatch.setenv("RINA_TOKEN_FILE", str(tmp_path / "event.token"))
    monkeypatch.setattr(main, "build_orchestrator", lambda: make(NoClose(GOOD), memory=MemoryStore(str(tmp_path / "t.db"))))
    with TestClient(main.app) as test_client:
        yield test_client


def test_websocket_rechaza_otros_origenes(client):
    for origin in ("http://evil.example", "http://localhost:3000", None):
        headers = {"origin": origin} if origin else {}
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws", headers=headers):
                pass


def test_websocket_flujo_completo(client):
    with client.websocket_connect("/ws", headers={"origin": "rina://app"}) as socket:
        socket.send_json({"type": "user", "text": "Hola"})
        assert socket.receive_json() == {"type": "state", "state": "thinking"}
        assert socket.receive_json()["type"] == "reply"
        assert socket.receive_bytes() == b"RIFF"


def test_avisos_de_comandos_con_token(client, tmp_path):
    token = client.app.state.token
    body = {"via": "hook", "command": "pnpm build", "exit_code": 1, "seconds": 133}
    assert client.post("/events/command", json=body).status_code == 401
    assert client.post("/events/command", json=body, headers={"X-Rina-Token": "otro"}).status_code == 401
    with client.websocket_connect("/ws", headers={"origin": "rina://app"}) as socket:
        response = client.post("/events/command", json=body, headers={"X-Rina-Token": token})
        assert response.status_code == 202 and response.json() == {"result": "queued"}
        event = socket.receive_json()
        assert event["notice"] is True and event["expression"] == "shun"
        assert "pnpm build" in event["es"] and "コード1" in event["ja"] and "2 min 13 s" in event["es"]
        assert socket.receive_bytes() == b"RIFF"


def test_eventos_de_claude_code_con_token_y_aviso_por_voz(client):
    token = {"X-Rina-Token": client.app.state.token}
    assert client.post("/events/claude", json={"event": "Stop", "session": "a"}).status_code == 401
    assert client.get("/claude-code").status_code == 401
    director = client.app.state.orchestrator.claude_code
    director.clock = lambda: 1000.0
    with client.websocket_connect("/ws", headers={"origin": "rina://app"}) as socket:
        client.post("/events/claude", json={"event": "UserPromptSubmit", "session": "a", "project": "rina", "prompt": "no debe entrar"}, headers=token)
        director.clock = lambda: 1100.0
        assert client.post("/events/claude", json={"event": "Stop", "session": "a", "project": "rina"}, headers=token).status_code == 202
        event = socket.receive_json()
        while "Claude" not in event["es"]:  # El saludo del día puede llegar antes.
            assert socket.receive_bytes() == b"RIFF"
            event = socket.receive_json()
        assert event["notice"] is True and "rina" in event["es"] and "rina" not in event["ja"]
        assert socket.receive_bytes() == b"RIFF"
    view = client.get("/claude-code", headers=token).json()
    assert view["sessions"][0]["project"] == "rina" and view["events"] == {"UserPromptSubmit": 1, "Stop": 1}


def test_aviso_espera_a_la_respuesta_en_curso(client):
    orchestrator = client.app.state.orchestrator
    with client.websocket_connect("/ws", headers={"origin": "rina://app"}) as socket:
        socket.send_json({"type": "user", "text": "Hola"})
        assert socket.receive_json()["type"] == "state"
        client.post("/events/command", json={"via": "run", "command": "make", "exit_code": 0, "seconds": 5},
                    headers={"X-Rina-Token": client.app.state.token})
        first = socket.receive_json()
        assert first["type"] == "reply" and first["notice"] is False
        assert socket.receive_bytes() == b"RIFF"
        assert socket.receive_json()["notice"] is True
        assert socket.receive_bytes() == b"RIFF"
    assert orchestrator.notices.empty()


def test_rina_log_pasa_por_el_chat_sin_secretos(client):
    orchestrator = client.app.state.orchestrator
    with client.websocket_connect("/ws", headers={"origin": "rina://app"}) as socket:
        client.post("/events/log", json={"name": "build.log", "tail": "error: fallo\npassword=hunter2"},
                    headers={"X-Rina-Token": client.app.state.token})
        assert socket.receive_json()["type"] == "state"
        assert socket.receive_json()["notice"] is False
        socket.receive_bytes()
    stored = orchestrator.memory.recent_messages(5)[0]["content"]
    assert "build.log" in stored and "hunter2" not in stored and "error: fallo" in stored


def test_rina_show_exige_token(client):
    assert client.post("/events/show").status_code == 401
    with client.websocket_connect("/ws", headers={"origin": "rina://app"}) as socket:
        response = client.post("/events/show", headers={"X-Rina-Token": client.app.state.token})
        assert response.status_code == 202
        assert socket.receive_json() == {"type": "game_mode", "on": False}


def test_memoria_visible_y_borrable(client):
    headers = {"X-Rina-Token": client.app.state.token}
    assert client.get("/memory").status_code == 401 and client.delete("/memory/summaries/1").status_code == 401
    memory = client.app.state.orchestrator.memory
    memory.set_preference("clave", "valor")
    message = memory.add_message("s", "user", "hola")
    summary = memory.add_summary("2026-10-30", "Resumen.", "haiku", [message])
    view = client.get("/memory", headers=headers).json()
    assert view["private"] is False and view["preferences"][0]["key"] == "clave" and view["summaries"][0]["id"] == summary
    assert client.delete(f"/memory/summaries/{summary}", headers=headers).status_code == 200
    assert client.delete(f"/memory/summaries/{summary}", headers=headers).status_code == 404
    assert client.delete("/memory/preferences", params={"key": "clave"}, headers=headers).status_code == 200
    view = client.get("/memory", headers=headers).json()
    assert view["preferences"] == [] and view["summaries"] == []


def test_websocket_recibe_audio_y_responde(client):
    with client.websocket_connect("/ws", headers={"origin": "rina://app"}) as socket:
        socket.send_json({"type": "voice_start"})
        socket.send_bytes(b"\x00\x01" * 16000)
        assert socket.receive_json() == {"type": "state", "state": "thinking"}
        reply = socket.receive_json()
        assert reply["type"] == "reply" and reply["error"] and "escucharte" in reply["es"]
        socket.receive_bytes()


def test_rina_escucha_exige_token(client):
    assert client.post("/events/listen").status_code == 401
    with client.websocket_connect("/ws", headers={"origin": "rina://app"}) as socket:
        assert client.post("/events/listen", headers={"X-Rina-Token": client.app.state.token}).status_code == 202
        assert socket.receive_json() == {"type": "listen_toggle"}


def test_controles_exigen_token_y_silencio_por_websocket(client):
    for path in ("/events/toggle", "/events/look"):
        assert client.post(path).status_code == 401
    with client.websocket_connect("/ws", headers={"origin": "rina://app"}) as socket:
        socket.send_json({"type": "quiet", "on": True})
        assert socket.receive_json() == {"type": "quiet_state", "on": True}
        socket.send_json({"type": "presence", "hidden": True})
        socket.send_json({"type": "quiet", "on": False})
        assert socket.receive_json() == {"type": "quiet_state", "on": False}
        assert client.post("/events/toggle", headers={"X-Rina-Token": client.app.state.token}).status_code == 202
        assert socket.receive_json() == {"type": "toggle_window"}
