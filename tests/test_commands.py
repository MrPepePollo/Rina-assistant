"""Pruebas de avisos de comandos, filtro de secretos y línea de comandos, sin servicios externos."""
import datetime
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from core.commands import NoticeBank, classify, command_memo, duration_es, duration_ja, is_interactive, load_bank, load_config, short_command
from core.orchestrator import Orchestrator
from core.redact import MASK, clean_output, clip_tail, redact, safe_tail
from memory.store import MemoryStore
from test_backend import FakeLlm, FakeVoice, GOOD, collect

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "rina_cli.py"


def make(llm=None, memory=None):
    return Orchestrator(llm or FakeLlm(GOOD), FakeVoice(), memory or MemoryStore(":memory:"), 16, seed=1)


@pytest.mark.parametrize("secret, text", [
    ("sk-ant-api03-abcDEF123456789012345", "clave sk-ant-api03-abcDEF123456789012345 usada"),
    ("ghp_abcdefghijklmnopqrstuvwxyz123456", "remote: ghp_abcdefghijklmnopqrstuvwxyz123456"),
    ("AKIAIOSFODNN7EXAMPLE", "aws AKIAIOSFODNN7EXAMPLE"),
    ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.abcDEF_123-x", "jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.abcDEF_123-x"),
    ("abc123token", "Authorization: Bearer abc123token"),
    ("abc123token", "curl -H 'Authorization: Bearer abc123token' https://x"),
    ("s3cr3t", "postgres://rina:s3cr3t@localhost/db"),
    ("hunter2", "DB_PASSWORD=hunter2 pnpm start"),
    ("hunter2", "export ANTHROPIC_API_KEY=hunter2"),
    ("hunter2", '{"password": "hunter2", "user": "sebas"}'),
    ("hunter2", "tool --token hunter2 --verbose"),
    ("hunter2", "tool --api-key=hunter2"),
    ("hunter2", "mysql -u root -phunter2 base"),
    ("hunter2", "sshpass -p hunter2 ssh host"),
    ("hunter2", "curl -u sebas:hunter2 https://x"),
    ("sesion=abc", "Cookie: sesion=abc; otra=1"),
    ("MIIEabc", "-----BEGIN RSA PRIVATE KEY-----\nMIIEabc\n-----END RSA PRIVATE KEY-----"),
    ("MIIEabc", "-----BEGIN OPENSSH PRIVATE KEY-----\nMIIEabc"),
    ("Zm9vYmFyQkFaMTIzNDU2Nzg5MGFiY2RlZmdoaWprbG1ub3A", "valor Zm9vYmFyQkFaMTIzNDU2Nzg5MGFiY2RlZmdoaWprbG1ub3A fin"),
])
def test_filtro_quita_secretos(secret, text):
    cleaned = redact(text)
    assert secret not in cleaned and MASK in cleaned


@pytest.mark.parametrize("text", [
    "error TS1005: unexpected token }",
    "Tokens used: 1234",
    "src/core/password_reset.py:12: error",
    "PWD=/home/sebastian/Proyectos",
    "commit 3f2a9c1b7e5d4f60a8b1c2d3e4f5061728394a5b",
    "sha256:9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
    "/home/sebastian/Proyectos/Rina-assitant/app/node_modules/babylon-mmd/esm/index.js",
    "https://example.com:8080/ruta",
    "Compiling 42 modules in 2.3s",
])
def test_filtro_no_toca_lineas_normales(text):
    assert redact(text) == text


def test_limpieza_de_terminal():
    raw = "\x1b[31merror\x1b[0m\r\n10%\r50%\r100%\nfin\x1b]0;titulo\x07\x08"
    assert clean_output(raw) == "error\n100%\nfin"


def test_recorte_conserva_el_final_en_linea_completa():
    assert clip_tail("a" * 50 + "\nfinal", max_chars=10) == "final"
    assert clip_tail("\n".join(str(i) for i in range(500))).startswith("300\n")


def test_secreto_con_colores_se_filtra():
    assert "hunter2" not in safe_tail("\x1b[32mpassword=\x1b[0mhunter2")


@pytest.mark.parametrize("code, seconds, outcome", [
    (0, 70, "ok"), (0, 700, "ok_long"), (1, 70, "failed"), (2, 700, "failed_long"),
    (130, 70, "cancelled"), (148, 70, "cancelled"), (137, 70, "crashed"), (139, 900, "crashed"),
])
def test_clasificacion(code, seconds, outcome):
    assert classify(code, seconds, 600) == outcome


def test_duraciones():
    assert duration_ja(133) == "2分13秒" and duration_es(133) == "2 min 13 s"
    assert duration_ja(3900) == "1時間5分" and duration_es(3900) == "1 h 5 min"
    assert duration_ja(7200) == "2時間" and duration_es(120) == "2 min"
    assert duration_ja(0.2) == "1秒"


@pytest.mark.parametrize("command", [
    "vim main.py", "sudo nvim /etc/hosts", "EDITOR=x git commit", "/usr/bin/htop", "cat log | less",
    "make && vim x", "docker exec -it db bash", "rina run -- make", "tail -f app.log", "ssh casa", "python3", "bash",
])
def test_interactivos_se_ignoran(command):
    config = load_config()
    assert is_interactive(command, config["ignore"], config["ignore_alone"])


@pytest.mark.parametrize("command", [
    "pnpm build", "cargo build --release", "git push", "docker build .", "tail -n 5 x && make",
    "python3 entrena.py", "bash build.sh", "node server.js", "echo 'sin cerrar",
])
def test_comandos_normales_no_se_ignoran(command):
    config = load_config()
    assert not is_interactive(command, config["ignore"], config["ignore_alone"])


def test_comando_corto_para_subtitulo():
    assert short_command("pnpm   build\n --x") == "pnpm build --x"
    assert len(short_command("x" * 100)) == 40


def test_banco_completo_y_sin_repetir():
    bank = load_bank()
    calls = json.loads((ROOT / "config" / "board_calls.json").read_text(encoding="utf-8"))
    notices = NoticeBank(bank, seed=2)
    for outcome, group in bank.items():
        assert group["expression"] in calls and len(group["lines"]) >= 2
        said = [notices.compose(outcome, "make", 1, 133)["ja"] for _ in range(20)]
        assert all(a != b for a, b in zip(said, said[1:]))
        assert all("{" not in line for line in said)
    failed = NoticeBank(bank, seed=2).compose("failed", "make", 3, 133)
    assert "コード3" in failed["ja"] and "make" in failed["es"] and "3" in failed["es"] and "2 min 13 s" in failed["es"]


async def _deliver_all(orchestrator):
    events = []

    async def send_json(event):
        events.append(event)

    async def send_bytes(_):
        pass

    while not orchestrator.notices.empty():
        await orchestrator.deliver(orchestrator.notices.get_nowait(), send_json, send_bytes)
    return events


async def test_registro_filtra_y_guarda_en_eventos():
    memory = MemoryStore(":memory:")
    orchestrator = make(memory=memory)
    result = orchestrator.record_command("DB_PASSWORD=hunter2 make", 2, 75, "/home/sebas/proyecto", "\x1b[31mfallo\x1b[0m token=abc123", "run")
    assert result == "queued"
    now = datetime.datetime.now(datetime.UTC)
    event = memory.recent_commands(now - datetime.timedelta(minutes=1), 5)[0]
    assert event["exit_code"] == 2 and event["outcome"] == "failed" and event["project"] == "proyecto"
    assert 74 <= event["duration_s"] <= 76
    stored = json.dumps(event)
    assert "hunter2" not in stored and "abc123" not in stored and "fallo" in stored and "\\u001b" not in stored
    events = await _deliver_all(orchestrator)
    assert "hunter2" not in events[0]["es"] and "hunter2" not in events[0]["ja"]


async def test_cancelado_e_interactivo_no_hablan():
    memory = MemoryStore(":memory:")
    orchestrator = make(memory=memory)
    assert orchestrator.record_command("make", 130, 90, "/tmp", "", "hook") == "recorded"
    assert orchestrator.record_command("vim x", 0, 900, "/tmp", "", "hook") == "ignored"
    assert orchestrator.notices.empty()
    since = datetime.datetime.now(datetime.UTC) - datetime.timedelta(minutes=1)
    assert memory.recent_commands(since, 5) == []
    assert memory.db.execute("SELECT count(*) FROM events").fetchone()[0] == 1


async def test_rina_run_avisa_aunque_sea_interactivo():
    assert make().record_command("vim x", 0, 3, "/tmp", "", "run") == "queued"


async def test_aviso_viejo_se_descarta():
    orchestrator = make()
    orchestrator.record_command("make", 0, 90, "/tmp", "", "run")
    item = orchestrator.notices.get_nowait()
    item["queued_at"] -= orchestrator.commands["notice_max_age_seconds"] + 1
    orchestrator.notices.put_nowait(item)
    assert await _deliver_all(orchestrator) == []


async def test_aviso_no_usa_el_modelo_y_queda_en_historial():
    llm = FakeLlm(GOOD)
    memory = MemoryStore(":memory:")
    orchestrator = make(llm, memory)
    orchestrator.record_command("make", 0, 90, "/tmp", "", "run")
    events = await _deliver_all(orchestrator)
    assert llm.calls == 0 and events[0]["notice"] and events[0]["llmMs"] == 0
    assert "make" in memory.recent_messages(1)[0]["content"]


async def test_modelo_recibe_nota_con_el_fallo_sin_guardarla():
    llm = FakeLlm(GOOD)
    memory = MemoryStore(":memory:")
    orchestrator = make(llm, memory)
    orchestrator.record_command("make", 2, 90, "/tmp", "error: falta libfoo", "run")
    await collect(orchestrator, "¿Qué falló?")
    prompt = llm.seen[-1]["content"]
    assert llm.seen[-1]["role"] == "user" and prompt.startswith("¿Qué falló?")
    assert "make" in prompt and "コード2" in prompt and "libfoo" in prompt and "1分30秒" in prompt
    assert all(m["content"] == "¿Qué falló?" for m in memory.recent_messages(5) if m["role"] == "user")
    assert "libfoo" not in llm.seen[0]["content"]


async def test_sin_comandos_recientes_no_hay_nota():
    llm = FakeLlm(GOOD)
    await collect(make(llm), "Hola")
    assert llm.seen[-1]["content"] == "Hola"
    assert command_memo([], datetime.datetime.now(datetime.UTC), 100) == ""


async def test_log_pegado_se_filtra_y_recorta():
    llm = FakeLlm(GOOD)
    memory = MemoryStore(":memory:")
    log = "\n".join(f"linea {i}" for i in range(2000)) + "\npassword=hunter2\nerror final"
    await collect(make(llm, memory), log)
    stored = memory.recent_messages(5)[0]["content"]
    assert "hunter2" not in stored and stored.endswith("error final") and len(stored) <= 4000


def test_base_de_datos_privada(tmp_path):
    path = tmp_path / "rina.db"
    MemoryStore(str(path)).close()
    assert path.stat().st_mode & 0o777 == 0o600


# Línea de comandos, contra un servidor falso para observar lo que envía.

@pytest.fixture
def receiver(tmp_path):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread

    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append((self.path, self.headers["X-Rina-Token"], body))
            self.send_response(202)
            self.end_headers()

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    root = tmp_path / "raiz"
    (root / "scripts").mkdir(parents=True)
    (root / "config").mkdir()
    (root / "data").mkdir()
    (root / "scripts" / "rina_cli.py").write_text(CLI.read_text(encoding="utf-8"), encoding="utf-8")
    (root / "config" / "assistant.json").write_text(json.dumps({"host": "127.0.0.1", "port": server.server_address[1]}), encoding="utf-8")
    (root / "data" / "event.token").write_text("clave", encoding="ascii")
    yield root / "scripts" / "rina_cli.py", received
    server.shutdown()


def run_cli(cli, *args, **kwargs):
    env = {k: v for k, v in os.environ.items() if k != "RINA_TOKEN_FILE"}
    return subprocess.run([sys.executable, str(cli), *args], capture_output=True, text=True, timeout=30, env=env, **kwargs)


def test_rina_run_conserva_salida_y_codigo(receiver):
    cli, received = receiver
    done = run_cli(cli, "run", "--", "sh", "-c", "echo hola; printf '\\033[31mmal\\033[0m\\n'; exit 7", stdin=subprocess.DEVNULL)
    assert done.returncode == 7 and "hola" in done.stdout
    path, token, body = received[0]
    assert path == "/events/command" and token == "clave"
    assert body["via"] == "run" and body["exit_code"] == 7 and "mal" in body["tail"] and body["command"].startswith("sh -c")


def test_rina_run_comando_inexistente(receiver):
    cli, received = receiver
    done = run_cli(cli, "run", "--", "comando-que-no-existe", stdin=subprocess.DEVNULL)
    assert done.returncode == 127 and received[0][2]["exit_code"] == 127


def test_rina_run_senal_y_terminal(receiver):
    cli, received = receiver
    done = run_cli(cli, "run", "--", "sh", "-c", "test -t 1 && echo terminal; kill -9 $$", stdin=subprocess.DEVNULL)
    assert done.returncode == 137 and "terminal" in done.stdout and received[0][2]["exit_code"] == 137


def test_rina_run_sin_rina_abierta_no_cambia_el_codigo(tmp_path, receiver):
    cli, _ = receiver
    (cli.parents[1] / "data" / "event.token").unlink()
    done = run_cli(cli, "run", "--", "sh", "-c", "exit 3", stdin=subprocess.DEVNULL)
    assert done.returncode == 3 and "no está abierta" in done.stderr


def test_rina_run_sale_aunque_quede_un_proceso_de_fondo(receiver):
    cli, received = receiver
    done = run_cli(cli, "run", "--", "sh", "-c", "sleep 20 & echo listo", stdin=subprocess.DEVNULL)
    assert done.returncode == 0 and "listo" in done.stdout and received


def test_rina_notify_lee_el_comando_por_stdin(receiver):
    cli, received = receiver
    run_cli(cli, "notify", "--code", "1", "--seconds", "75", "--cwd", "/tmp", input="make secreto")
    assert received[0][2] == {"via": "hook", "command": "make secreto", "exit_code": 1, "seconds": 75.0, "cwd": "/tmp"}


def test_rina_log_archivo_y_stdin(receiver, tmp_path):
    cli, received = receiver
    log = tmp_path / "build.log"
    log.write_text("x" * 70000 + "\nerror final\n", encoding="utf-8")
    run_cli(cli, "log", str(log), stdin=subprocess.DEVNULL)
    run_cli(cli, "log", input="desde tubo")
    assert received[0][0] == "/events/log" and received[0][2]["name"] == "build.log" and received[0][2]["tail"] == "error final\n"
    assert received[1][2] == {"name": "entrada estándar", "tail": "desde tubo"}


def test_tail_corta_en_inicio_de_linea():
    spec = importlib.util.spec_from_file_location("rina_cli", CLI)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tail = module.Tail(limit=10)
    for chunk in (b"aaaaaaaaaaaa", b"bbb\nfin", b"\n"):
        tail.feed(chunk)
    assert tail.text() == "fin\n"


def test_hook_de_claude_solo_envia_metadatos(receiver):
    cli, received = receiver
    event = {"hook_event_name": "PreToolUse", "session_id": "s1", "cwd": "/home/x/Proyectos/rina/.claude/worktrees/rama", "tool_name": "Bash", "prompt": "SECRETO-PROMPT",
             "transcript_path": "/home/x/SECRETO-RUTA", "tool_input": {"command": "SECRETO-COMANDO"}, "last_assistant_message": "SECRETO-RESPUESTA", "message": "SECRETO-AVISO"}
    done = run_cli(cli, "claude-hook", input=json.dumps(event))
    assert done.returncode == 0 and done.stdout == "" and done.stderr == ""
    path, token, body = received[0]
    assert path == "/events/claude" and token == "clave"
    assert body == {"event": "PreToolUse", "session": "s1", "project": "rina", "tool": "Bash", "notification": "", "error": ""}
    assert "SECRETO" not in json.dumps(body)


@pytest.mark.parametrize("payload", ["", "no es json", "[]", "{}", '{"hook_event_name": "Stop"}'])
def test_hook_de_claude_no_falla_con_entrada_rara(receiver, payload):
    cli, received = receiver
    done = run_cli(cli, "claude-hook", input=payload)
    assert done.returncode == 0 and done.stdout == "" and done.stderr == "" and received == []


def test_hook_de_claude_sin_rina_abierta_no_dice_nada(receiver):
    cli, _ = receiver
    (cli.parents[1] / "data" / "event.token").unlink()
    done = run_cli(cli, "claude-hook", input=json.dumps({"hook_event_name": "Stop", "session_id": "s1"}))
    assert done.returncode == 0 and done.stdout == "" and done.stderr == ""
