"""Pruebas de los registros que no pasan por el backend: scripts/rina.sh y el proceso principal de Electron.

Nada de esto abre a Rina: rina.sh corre con docker, uv, pnpm y curl falsos, y el registro de Electron se carga con Node.
"""
import os
import pty
import shutil
import stat
import subprocess
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SECRET = "mensaje-privado-de-sebas"
TOKEN = "ghp_abcdefghijklmnopqrstuvwxyz0123456789"
BASE_UMASK = 0o022

FAKES = {
    "docker": 'echo "$0 $* $SECRET" >&2\nexit "${DOCKER_CODE:-0}"\n',
    # Como el real: /health no responde hasta que arranca uv, salvo que Rina ya estuviera abierta.
    "curl": 'case "$*" in\n  *8765*) [ -z "${HEALTH_CODE:-}" ] || exit "$HEALTH_CODE"\n    [ -z "${BACKEND_OPEN:-}" ] || exit 0\n    grep -q "^uv$" "$CALLS" 2>/dev/null; exit $? ;;\n  *50021*) exit "${VOICEVOX_CODE:-0}" ;;\n  *) exit 0 ;;\nesac\n',
    # exec para que el kill del script llegue al proceso que queda esperando.
    "uv": 'echo uv >>"$CALLS"\necho "$SECRET" >&2\n[ -z "${UV_HANGS:-}" ] || exec /usr/bin/sleep 60\nexit "${UV_CODE:-0}"\n',
    "pnpm": 'echo "$2" >>"$CALLS"\necho "$SECRET" >&2\n'
            'case "$2" in\n  vite) exit "${VITE_CODE:-0}" ;;\n  electron) exit "${ELECTRON_CODE:-0}" ;;\nesac\n',
    "notify-send": 'printf "%s\\n" "$*" >>"$NOTICES"\n',
    "sleep": "exec /usr/bin/sleep 0.01\n",
}


class Launch:
    def __init__(self, tmp_path):
        self.logs = tmp_path / "logs"
        self.calls = tmp_path / "calls"
        self.notices = tmp_path / "notices"
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        for name, body in FAKES.items():
            fake = self.bin / name
            fake.write_text(f"#!/bin/sh\n{body}", encoding="utf-8")
            fake.chmod(0o755)

    def run(self, *args, tty=False, **env):
        full_env = {
            "PATH": f"{self.bin}:/usr/bin:/bin", "RINA_LOGS": str(self.logs), "CALLS": str(self.calls),
            "NOTICES": str(self.notices), "SECRET": SECRET, **env,
        }
        script = [str(REPO / "scripts" / "rina.sh"), *args]
        if not tty:
            return subprocess.run(script, env=full_env, capture_output=True, text=True, timeout=30, umask=BASE_UMASK)
        primary, secondary = pty.openpty()
        try:
            return subprocess.run(script, env=full_env, stdout=subprocess.DEVNULL, stderr=secondary, timeout=30)
        finally:
            os.close(primary)
            os.close(secondary)

    @property
    def log(self):
        path = self.logs / "arranque.log"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    @property
    def called(self):
        return self.calls.read_text(encoding="utf-8").split() if self.calls.exists() else []

    @property
    def notified(self):
        return self.notices.read_text(encoding="utf-8") if self.notices.exists() else ""


@pytest.fixture
def launch(tmp_path):
    return Launch(tmp_path)


def test_un_arranque_normal_no_deja_registro_ni_aviso(launch):
    result = launch.run()
    assert result.returncode == 0
    assert launch.called == ["uv", "vite", "electron"]
    assert not launch.logs.exists() and launch.notified == ""


def test_si_docker_falla_lo_registra_avisa_y_no_sigue(launch):
    result = launch.run(DOCKER_CODE="3")
    assert result.returncode == 1
    assert "ERROR arranque: docker start falló (código 3)" in launch.log
    assert "docker start falló" in launch.notified and "critical" in launch.notified
    assert launch.called == []


def test_si_uv_termina_no_abre_una_ventana_sin_backend(launch):
    result = launch.run(UV_CODE="127", HEALTH_CODE="7")
    assert result.returncode == 1
    assert "uv run terminó antes de responder (código 127)" in launch.log
    assert "uv run" in launch.notified
    assert launch.called == ["uv"]


def test_con_rina_abierta_no_arranca_otro_backend(launch):
    """Solo se lanza la ventana, que al ver la primera la trae al frente y termina."""
    result = launch.run(BACKEND_OPEN="1", UV_CODE="1")
    assert result.returncode == 0 and "uv" not in launch.called and "electron" in launch.called
    assert launch.log == "" and launch.notified == ""


def test_si_la_salud_nunca_responde_lo_avisa_y_abre_igual(launch):
    result = launch.run(UV_HANGS="1", HEALTH_CODE="7")
    assert result.returncode == 0
    assert "WARNING arranque: el backend tarda en responder a /health" in launch.log
    assert "/health" in launch.notified
    assert launch.called == ["uv", "vite", "electron"]


def test_si_un_servicio_no_responde_lo_avisa_y_abre_igual(launch):
    result = launch.run(VOICEVOX_CODE="7")
    assert result.returncode == 0
    assert "WARNING arranque: VOICEVOX no responde" in launch.log
    assert "Ollama" not in launch.log
    assert launch.called == ["uv", "vite", "electron"]


def test_si_vite_falla_lo_registra_y_no_abre(launch):
    result = launch.run(VITE_CODE="2")
    assert result.returncode == 1
    assert "vite build falló (código 2)" in launch.log
    assert launch.called == ["uv", "vite"]


def test_si_la_ventana_falla_lo_registra_y_conserva_el_codigo(launch):
    result = launch.run(ELECTRON_CODE="139")
    assert result.returncode == 139
    assert "la ventana terminó con el código 139" in launch.log
    assert "código 139" in launch.notified


def test_cerrar_con_ctrl_c_no_cuenta_como_fallo(launch):
    assert launch.run(ELECTRON_CODE="130").returncode == 130
    assert launch.log == "" and launch.notified == ""


def test_en_una_terminal_no_envia_aviso_de_escritorio(launch):
    result = launch.run(tty=True, DOCKER_CODE="1")
    assert result.returncode == 1
    assert "docker start falló" in launch.log
    assert launch.notified == ""


def test_el_registro_no_guarda_salida_ni_argumentos(launch):
    launch.run(TOKEN, DOCKER_CODE="1")
    launch.run(TOKEN, ELECTRON_CODE="1")
    assert launch.log
    assert SECRET not in launch.log and TOKEN not in launch.log


def test_el_registro_es_privado(launch):
    launch.run(DOCKER_CODE="1")
    assert stat.S_IMODE(launch.logs.stat().st_mode) == 0o700
    assert stat.S_IMODE((launch.logs / "arranque.log").stat().st_mode) == 0o600


def test_el_registro_rota_con_un_limite(launch):
    launch.logs.mkdir()
    path = launch.logs / "arranque.log"
    for _ in range(7):
        path.write_text("x" * 1_000_000, encoding="utf-8")
        launch.run(DOCKER_CODE="1")
    names = sorted(item.name for item in launch.logs.iterdir())
    assert names == ["arranque.log", "arranque.log.1", "arranque.log.2", "arranque.log.3", "arranque.log.4"]
    assert path.stat().st_size < 1_000


def test_el_umask_privado_no_llega_a_los_servicios(launch):
    (launch.bin / "uv").write_text('#!/bin/sh\numask >>"$CALLS"\n', encoding="utf-8")
    launch.run(VOICEVOX_CODE="7")
    assert launch.called[0] == f"{BASE_UMASK:04o}"


node = pytest.mark.skipif(shutil.which("node") is None, reason="hace falta Node")
LOADER = """
const { EventEmitter } = require("node:events");
const fs = require("node:fs");
const logs = require(process.env.LOGS_MODULE);
const app = new EventEmitter();
const contents = new EventEmitter();
const log = logs.setupLogging(process.env.RINA_LOGS, app);
log.watch(contents);
const SECRET = process.env.SECRET;
"""


def run_node(tmp_path, body, check=True):
    env = {
        **os.environ, "LOGS_MODULE": str(REPO / "app" / "electron" / "logs.cjs"), "RINA_LOGS": str(tmp_path / "logs"),
        "SECRET": SECRET,
    }
    script = tmp_path / "prueba.cjs"
    script.write_text(LOADER + textwrap.dedent(body), encoding="utf-8")
    result = subprocess.run(["node", str(script)], env=env, capture_output=True, text=True, timeout=30)
    if check:
        assert result.returncode == 0, result.stderr
    return result


def window_log(tmp_path):
    return (tmp_path / "logs" / "ventana.log").read_text(encoding="utf-8")


@node
def test_ventana_no_guarda_el_texto_de_la_consola(tmp_path):
    run_node(tmp_path, f"""
        const send = (level, message, sourceId = "rina://app/assets/index.js?q=" + SECRET) =>
          contents.emit("console-message", {{ level, message, lineNumber: 12, sourceId }});
        send("error", "Uncaught TypeError: " + SECRET);
        send("error", "Uncaught (in promise) RangeError: " + SECRET);
        send("error", SECRET + "\\n{TOKEN}");
        send("error", SECRET + "Error: algo");
        send("error", "falló", "https://ejemplo.com/" + SECRET + "?t={TOKEN}");
        send("warning", "Uncaught TypeError: no debe aparecer");
        send("info", "tampoco debe aparecer");
    """)
    text = window_log(tmp_path)
    assert SECRET not in text and TOKEN not in text and "no debe aparecer" not in text
    lines = text.splitlines()
    assert len(lines) == 5
    assert "ERROR ventana: Error de consola: TypeError en rina://app/assets/index.js:12" in lines[0]
    assert "RangeError en rina://app/assets/index.js:12" in lines[1]
    assert "Error de consola: en rina://app/assets/index.js:12" in lines[2]
    assert "Error de consola: en rina://app/assets/index.js:12" in lines[3]
    assert "en https://ejemplo.com" in lines[4]


@node
def test_ventana_limita_los_errores_de_consola_repetidos(tmp_path):
    run_node(tmp_path, """
        const start = Date.now();
        Date.now = () => start;
        const send = () => contents.emit("console-message", { level: "error", message: "x", lineNumber: 1, sourceId: "rina://app/a.js" });
        for (let i = 0; i < 100; i++) send();
        contents.emit("render-process-gone", {}, { reason: "crashed", exitCode: 139 });
        Date.now = () => start + 120000;
        send();
    """)
    text = window_log(tmp_path)
    assert text.count("Error de consola") == 31
    assert "Se omitieron 70 errores de consola por exceso" in text
    assert "El renderer terminó: crashed, código 139" in text


@node
def test_ventana_registra_caidas_sin_contar_las_normales(tmp_path):
    run_node(tmp_path, f"""
        contents.emit("render-process-gone", {{}}, {{ reason: "clean-exit", exitCode: 0 }});
        contents.emit("render-process-gone", {{}}, {{ reason: "oom", exitCode: 9 }});
        app.emit("child-process-gone", {{}}, {{ type: "Utility", reason: "clean-exit", exitCode: 0 }});
        app.emit("child-process-gone", {{}}, {{ type: "GPU", reason: "crashed", exitCode: 139, name: "{SECRET}" }});
        contents.emit("did-fail-load", {{}}, -3, "ERR_ABORTED", "rina://app/index.html", true);
        contents.emit("did-fail-load", {{}}, -6, "ERR_FILE_NOT_FOUND", "rina://app/{SECRET}", true);
        contents.emit("did-fail-load", {{}}, -6, "ERR_FILE_NOT_FOUND", "https://a/", false);
    """)
    lines = window_log(tmp_path).splitlines()
    assert len(lines) == 3
    assert "CRITICAL ventana: El renderer terminó: oom, código 9" in lines[0]
    assert "ERROR ventana: Un proceso auxiliar terminó: GPU, crashed, código 139" in lines[1]
    assert "La página no cargó: ERR_FILE_NOT_FOUND, código -6" in lines[2]
    assert SECRET not in "".join(lines)


@node
def test_ventana_registra_tipo_y_lugar_de_un_error_no_controlado(tmp_path):
    result = run_node(tmp_path, f"""
        function falla() {{
          const causa = Object.assign(new Error(SECRET + "\\n    at falsa (/{SECRET}:1:1)"), {{ code: "ENOENT", path: "/{SECRET}" }});
          throw new TypeError(SECRET, {{ cause: causa }});
        }}
        falla();
    """, check=False)
    assert result.returncode != 0  # El monitor no impide lo que el proceso haría sin él.
    text = window_log(tmp_path)
    assert "CRITICAL ventana: Error no controlado" in text
    assert "  Error ENOENT" in text and "  TypeError" in text
    assert " en falla" in text
    assert SECRET not in text


@node
def test_ventana_no_guarda_un_valor_lanzado_ni_un_rechazo(tmp_path):
    run_node(tmp_path, f"""
        Promise.reject("{SECRET}");
        Promise.reject(Object.assign(new Error(SECRET), {{ code: "{SECRET}", name: "{SECRET} con espacios" }}));
    """)
    text = window_log(tmp_path)
    assert "Promesa rechazada sin controlar" in text
    assert "Valor lanzado de tipo string" in text
    assert SECRET not in text


@node
def test_ventana_no_copia_una_pila_cuyo_mensaje_cambio(tmp_path):
    run_node(tmp_path, f"""
        const error = new Error(SECRET + "\\n    at falsa (/{SECRET}:1:1)");
        error.message = "otro";
        Promise.reject(error);
    """)
    assert SECRET not in window_log(tmp_path)


@node
def test_ventana_es_privada_y_rota_con_un_limite(tmp_path):
    run_node(tmp_path, """
        const file = process.env.RINA_LOGS + "/ventana.log";
        const crash = () => contents.emit("render-process-gone", {}, { reason: "crashed", exitCode: 1 });
        crash();
        for (let i = 0; i < 7; i++) {
          fs.writeFileSync(file, "x".repeat(logs.MAX_BYTES));
          crash();
        }
    """)
    directory = tmp_path / "logs"
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    names = sorted(item.name for item in directory.iterdir())
    assert names == ["ventana.log", "ventana.log.1", "ventana.log.2", "ventana.log.3", "ventana.log.4"]
    assert stat.S_IMODE((directory / "ventana.log").stat().st_mode) == 0o600
    assert (directory / "ventana.log").stat().st_size < 1_000


@node
def test_ventana_sigue_abierta_si_no_puede_escribir(tmp_path):
    (tmp_path / "logs").write_text("no soy una carpeta", encoding="utf-8")
    result = run_node(tmp_path, """
        contents.emit("render-process-gone", {}, { reason: "crashed", exitCode: 1 });
        contents.emit("render-process-gone", {}, { reason: "crashed", exitCode: 1 });
        console.log("sigue");
    """)
    assert result.stdout.strip() == "sigue"
    assert result.stderr.count("No se pudo escribir el registro de la ventana") == 1
