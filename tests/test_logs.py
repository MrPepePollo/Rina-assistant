"""Pruebas del registro en archivo: rotación limitada, permisos y nada de contenido privado."""
import asyncio
import logging
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

from claude.cli import ClaudeError
from core.logs import BACKUPS, LOG_FILE, MAX_BYTES, SafeFormatter, setup_logging

BACKEND = Path(__file__).resolve().parents[1] / "backend"
SECRET = "mensaje-privado-de-sebas"
TOKEN = "ghp_abcdefghijklmnopqrstuvwxyz0123456789"


@pytest.fixture
def logs(tmp_path):
    """Instala el registro en una carpeta temporal y deja todo como estaba al terminar."""
    root, rina = logging.getLogger(), logging.getLogger("rina")
    saved = root.handlers[:], root.level, rina.level, sys.excepthook
    directory = tmp_path / "logs"
    setup_logging(directory)
    yield directory
    for handler in root.handlers:
        handler.close()
    root.handlers[:], root.level = saved[0], saved[1]
    rina.setLevel(saved[2])
    sys.excepthook = saved[3]


def written(directory):
    for handler in logging.getLogger().handlers:
        handler.flush()
    return "".join(path.read_text(encoding="utf-8") for path in directory.iterdir())


def format_record(name, msg, args=(), exc=None):
    exc_info = (type(exc), exc, exc.__traceback__) if exc else None
    return SafeFormatter().format(logging.LogRecord(name, logging.ERROR, __file__, 1, msg, args, exc_info))


def raised(error):
    try:
        raise error
    except Exception as exc:
        return exc


def test_el_mensaje_de_una_excepcion_no_se_escribe(logs):
    exc = raised(ValueError(SECRET))
    logging.getLogger("rina").error("Falló", exc_info=exc)
    logging.getLogger("rina").warning("Detalle: %s", exc)
    text = written(logs)
    assert SECRET not in text
    assert "Falló" in text and "ValueError" in text and "test_logs.py" in text


def test_tampoco_las_causas_encadenadas():
    try:
        try:
            raise KeyError(SECRET)
        except KeyError as first:
            raise RuntimeError(SECRET) from first
    except RuntimeError as exc:
        text = format_record("rina", "Falló", exc=exc)
    assert SECRET not in text
    assert text.index("KeyError") < text.index("RuntimeError")


def test_una_orden_con_prompt_no_se_filtra():
    error = subprocess.TimeoutExpired(["claude", "-p", SECRET], 180)
    assert SECRET not in format_record("rina", "Consulta: %s", (error,))


def test_los_errores_propios_conservan_su_motivo():
    assert "claude superó el tiempo límite" in format_record("rina.claude", "Consulta a Claude: %s", (ClaudeError("claude superó el tiempo límite"),))


def test_los_errores_del_sistema_dan_solo_su_codigo():
    text = format_record("uvicorn.error", OSError(98, f"ocupado {SECRET}"))
    assert "EADDRINUSE" in text and SECRET not in text


def test_los_tokens_se_tapan():
    assert TOKEN not in format_record("rina", "Respuesta con %s", (TOKEN,))
    assert TOKEN not in format_record("rina", f"Authorization: Bearer {TOKEN}")


def test_otras_librerias_no_escriben_su_texto():
    # Es el formato real de asyncio: el repr de la excepción va dentro del mensaje.
    exc = raised(ValueError(SECRET))
    text = format_record("asyncio", f"Task exception was never retrieved\nfuture: <Task exception=ValueError('{SECRET}')>", exc=exc)
    assert SECRET not in text and "ValueError" in text


def test_una_sola_linea_por_mensaje():
    assert format_record("rina", f"primera\n{SECRET}").count("\n") == 0


def test_un_mensaje_enorme_se_recorta_sin_trabar_el_backend():
    start = time.perf_counter()
    assert len(format_record("rina", "x" * 1_000_000)) < 1000
    assert time.perf_counter() - start < 1


async def test_una_conversacion_que_falla_no_deja_rastro(logs):
    from core.orchestrator import Orchestrator
    from llm.ollama import LlmError
    from memory.store import MemoryStore

    class BrokenLlm:
        async def chat(self, messages, schema, seed=None):
            raise LlmError(f"Ollama cayó con {messages[-1]['content']}")

    class Voice:
        def speak(self, text):
            return b"RIFF", [], 0.1, {}

    async def ignore(_):
        pass

    orchestrator = Orchestrator(BrokenLlm(), Voice(), MemoryStore(":memory:"), 16, seed=1)
    await orchestrator.handle(SECRET, ignore, ignore)
    assert SECRET not in written(logs)


def fill(monkeypatch, tmp_path):
    """Con un límite pequeño, para no escribir megabytes en cada prueba."""
    monkeypatch.setattr("core.logs.MAX_BYTES", 2000)
    directory = tmp_path / "rotacion"
    setup_logging(directory)
    for _ in range(100):
        logging.getLogger("rina").info("x" * 240)
    return directory


def test_rota_con_tamano_y_numero_limitados(logs, monkeypatch, tmp_path):
    directory = fill(monkeypatch, tmp_path)
    files = [path.name for path in directory.iterdir()]
    assert len(files) == BACKUPS + 1 and LOG_FILE in files
    assert all(path.stat().st_size <= 2000 for path in directory.iterdir())


def test_el_registro_ocupa_como_mucho_cinco_megas():
    assert MAX_BYTES * (BACKUPS + 1) <= 5_000_000


def test_carpeta_y_archivos_privados(logs, monkeypatch, tmp_path):
    directory = fill(monkeypatch, tmp_path)
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    assert len(list(directory.iterdir())) > 1
    assert all(stat.S_IMODE(path.stat().st_mode) == 0o600 for path in directory.iterdir())


def test_sin_poder_crear_la_carpeta_el_backend_sigue(tmp_path):
    root = logging.getLogger()
    saved = root.handlers[:], root.level, logging.getLogger("rina").level, sys.excepthook
    blocker = tmp_path / "archivo"
    blocker.write_text("")
    try:
        setup_logging(blocker / "logs")
        logging.getLogger("rina").info("sigue")
    finally:
        root.handlers[:], root.level = saved[0], saved[1]
        logging.getLogger("rina").setLevel(saved[2])
        sys.excepthook = saved[3]


def launcher_env(directory, tmp_path):
    """Como el lanzador de GNOME: sin terminal y con otra carpeta de trabajo."""
    return {"PATH": os.environ["PATH"], "HOME": os.environ["HOME"], "RINA_LOGS": str(directory),
            "RINA_DATABASE": str(tmp_path / "t.db"), "PYTHONPATH": str(BACKEND)}


def test_main_registra_sin_terminal_y_desde_otra_carpeta(tmp_path):
    """Ejecuta main.py de verdad, salvo uvicorn, que abriría el puerto de la Rina que pueda estar abierta."""
    directory = tmp_path / "logs"
    script = (
        "import runpy, logging, uvicorn\n"
        "def fake_run(app, **options):\n"
        "    logging.getLogger('rina').info('log_config=%s', options.get('log_config', 'sin indicar'))\n"
        "    logging.getLogger('uvicorn.error').error('desde uvicorn')\n"
        f"    raise ValueError({SECRET!r})\n"
        "uvicorn.run = fake_run\n"
        f"runpy.run_path({str(BACKEND / 'main.py')!r}, run_name='__main__')\n"
    )
    done = subprocess.run([sys.executable, "-c", script], cwd="/", env=launcher_env(directory, tmp_path), timeout=60,
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert done.returncode != 0
    text = (directory / LOG_FILE).read_text(encoding="utf-8")
    assert "log_config=None" in text and "desde uvicorn" in text
    assert "Error no controlado" in text and "ValueError" in text and SECRET not in text


def test_un_import_que_falla_queda_registrado(tmp_path):
    directory = tmp_path / "logs"
    env = launcher_env(directory, tmp_path) | {"PYTHONPATH": f"{tmp_path}:{BACKEND}"}
    (tmp_path / "fastapi.py").write_text("raise ImportError('fastapi roto')\n")
    subprocess.run([sys.executable, str(BACKEND / "main.py")], cwd="/", env=env, timeout=60,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert "ImportError" in (directory / LOG_FILE).read_text(encoding="utf-8")


async def test_una_tarea_que_falla_se_registra_al_momento(logs):
    import main

    async def broken():
        raise ValueError(SECRET)

    task = main.start_task(broken(), "vigilante")
    await asyncio.wait([task])
    await asyncio.sleep(0)
    text = written(logs)
    assert "vigilante" in text and "ValueError" in text and SECRET not in text
