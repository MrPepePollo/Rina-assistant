#!/usr/bin/env python3
"""Línea de comandos de Rina. Solo usa la biblioteca estándar para arrancar rápido desde cualquier shell.

  rina run -- comando...   Ejecuta el comando, captura el final de su salida y avisa al terminar.
  rina log [archivo]       Le pasa a Rina un log, desde un archivo o por la entrada estándar.
  rina show                Muestra a Rina durante una partida, por si la detección se quedó colgada.
  rina escucha             Empieza o termina de escuchar. Pensado para un atajo de teclado del sistema.
  rina alternar            Muestra u oculta a Rina.
  rina mira                Le enseña tu pantalla a Rina: la captura sale hacia Claude y queda una copia en «Lo que vi».
  rina memoria [borrar]    Muestra lo que Rina recuerda de ti y permite borrarlo.
  rina claude              Muestra las sesiones de Claude Code que Rina está siguiendo.
  rina notify ...          Lo usa el hook de zsh; lee el comando por la entrada estándar.
  rina claude-hook         Lo usan los hooks de Claude Code; lee el evento por la entrada estándar.
"""
import argparse
import fcntl
import json
import os
import pty
import select
import signal
import sys
import termios
import time
import tty
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAIL_BYTES = 64 * 1024
CHILD_POLL_S = 0.2
REPORT_TIMEOUT_S = 3
NOT_RUNNING = "rina: Rina no está abierta; no se entregó el aviso."


def call(method, path, payload=None):
    """Llama al backend local y devuelve el JSON de la respuesta. Lanza OSError o ValueError si no se puede."""
    config = json.loads((ROOT / "config" / "assistant.json").read_text(encoding="utf-8"))
    token = Path(os.environ.get("RINA_TOKEN_FILE", ROOT / "data" / "event.token")).read_text(encoding="ascii").strip()
    request = urllib.request.Request(
        f"http://{config['host']}:{config['port']}{path}", method=method,
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "X-Rina-Token": token},
    )
    # Sin proxy: una variable http_proxy no debe desviar datos locales.
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=REPORT_TIMEOUT_S) as response:
        body = response.read()
    return json.loads(body) if body else None


def post(path, payload):
    """Envía el evento. Devuelve False si Rina no está disponible: nunca debe estorbar al comando."""
    try:
        call("POST", path, payload)
        return True
    except (OSError, ValueError):
        return False


class Tail:
    """Conserva solo los últimos bytes de la salida, en memoria."""

    def __init__(self, limit=TAIL_BYTES):
        self.chunks, self.size, self.limit = deque(), 0, limit

    def feed(self, data):
        self.chunks.append(data)
        self.size += len(data)
        while self.size - len(self.chunks[0]) >= self.limit:
            self.size -= len(self.chunks.popleft())

    def text(self):
        data = b"".join(self.chunks)
        clipped = len(data) > self.limit
        data = data[-self.limit:]
        if clipped and b"\n" in data:  # Una línea cortada podría dejar medio secreto que el filtro no reconozca.
            data = data.split(b"\n", 1)[1]
        return data.decode("utf-8", "replace")


def _exec_child(argv):
    # Ctrl+Z detendría al hijo sin que nadie pudiera reanudarlo: aquí no hay shell que controle el trabajo.
    attrs = termios.tcgetattr(0)
    attrs[6][termios.VSUSP] = b"\0"
    termios.tcsetattr(0, termios.TCSANOW, attrs)
    try:
        os.execvp(argv[0], argv)
    except OSError as exc:
        os.write(2, f"rina: {argv[0]}: {exc.strerror}\n".encode())
        os._exit(127)


def _write_out(data):
    try:
        os.write(1, data)
    except OSError:  # Si nadie lee (`| head`), el comando sigue y se conserva su salida.
        pass


def run_in_pty(argv, tail):
    """Ejecuta en una terminal propia: el comando conserva colores, barras de progreso y entrada interactiva."""
    pid, master = pty.fork()
    if pid == 0:
        _exec_child(argv)

    stdin_is_tty = os.isatty(0)

    def copy_window_size(*_):
        fcntl.ioctl(master, termios.TIOCSWINSZ, fcntl.ioctl(0, termios.TIOCGWINSZ, b"\0" * 8))

    saved = None
    if stdin_is_tty:
        copy_window_size()
        signal.signal(signal.SIGWINCH, copy_window_size)
        saved = termios.tcgetattr(0)
        tty.setraw(0)
    status = None
    inputs = [master, 0]
    try:
        while True:
            ready, _, _ = select.select(inputs, [], [], CHILD_POLL_S)
            if master in ready:
                try:
                    data = os.read(master, 65536)
                except OSError:  # Linux devuelve EIO cuando se cierra el otro extremo.
                    data = b""
                if not data:
                    break
                _write_out(data)
                tail.feed(data)
            if 0 in ready:
                data = os.read(0, 65536)
                if data:
                    os.write(master, data)
                else:
                    inputs.remove(0)
                    os.write(master, b"\x04")
            if not ready:
                # Un proceso en segundo plano puede dejar la terminal abierta aunque el comando ya terminó.
                finished, wait_status = os.waitpid(pid, os.WNOHANG)
                if finished:
                    status = wait_status
                    break
    finally:
        if saved is not None:
            termios.tcsetattr(0, termios.TCSAFLUSH, saved)
        os.close(master)
    if status is None:
        _, status = os.waitpid(pid, 0)
    code = os.waitstatus_to_exitcode(status)
    return 128 - code if code < 0 else code


def command_run(args):
    argv = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not argv:
        print("Uso: rina run -- comando...", file=sys.stderr)
        return 2
    tail = Tail()
    started = time.monotonic()
    code = run_in_pty(argv, tail)
    delivered = post("/events/command", {
        "via": "run", "command": " ".join(argv), "exit_code": code,
        "seconds": time.monotonic() - started, "cwd": os.getcwd(), "tail": tail.text(),
    })
    if not delivered:
        print(NOT_RUNNING, file=sys.stderr)
    return code


def command_log(args):
    if args.file:
        with open(args.file, "rb") as file:
            file.seek(0, os.SEEK_END)
            # Un byte de más permite a Tail saber que hubo recorte y descartar la línea cortada.
            file.seek(max(0, file.tell() - TAIL_BYTES - 1))
            data = file.read()
    else:
        if sys.stdin.isatty():
            print("Uso: rina log archivo, o comando | rina log", file=sys.stderr)
            return 2
        data = sys.stdin.buffer.read()[-TAIL_BYTES - 1:]
    tail = Tail()
    tail.feed(data)
    if not post("/events/log", {"name": Path(args.file).name if args.file else "entrada estándar", "tail": tail.text()}):
        print(NOT_RUNNING, file=sys.stderr)
        return 1
    return 0


def command_show(_args):
    if not post("/events/show", {}):
        print(NOT_RUNNING, file=sys.stderr)
        return 1
    return 0


def command_listen(_args):
    if not post("/events/listen", {}):
        print(NOT_RUNNING, file=sys.stderr)
        return 1
    return 0


def command_toggle(_args):
    if not post("/events/toggle", {}):
        print(NOT_RUNNING, file=sys.stderr)
        return 1
    return 0


def command_look(_args):
    if not post("/events/look", {}):
        print(NOT_RUNNING, file=sys.stderr)
        return 1
    return 0


def command_memory(args):
    try:
        if args.what == "resumen":
            call("DELETE", f"/memory/summaries/{int(args.target)}")
        elif args.what == "preferencia":
            call("DELETE", "/memory/preferences?" + urllib.parse.urlencode({"key": args.target}))
        elif args.what == "musica":
            call("DELETE", "/memory/music")
        else:
            view = call("GET", "/memory")
            print("Modo privado: " + ("activado" if view["private"] else "desactivado"))
            print("\nPreferencias:")
            for item in view["preferences"]:
                print(f"  {item['key']}")
            print("\nResúmenes diarios:")
            for item in view["summaries"]:
                print(f"  [{item['id']}] {item['day']}{' (incompleto)' if item['stale'] else ''}\n      " + item["text"].replace("\n", "\n      "))
            print("\nMúsica, últimos 30 días (registro " + ("activo" if view["music_log"] else "en pausa") + "):")
            for item in view["artists"]:
                print(f"  {item['artist']}: {item['seconds'] // 60} min")
            print("\nPara borrar: rina memoria borrar resumen ID  |  rina memoria borrar preferencia \"texto\"  |  rina memoria borrar musica")
            return 0
    except urllib.error.HTTPError:
        print("rina: no existe ese recuerdo.", file=sys.stderr)
        return 1
    except (OSError, ValueError):
        print("rina: Rina no está abierta.", file=sys.stderr)
        return 1
    print("Borrado.")
    return 0


def command_notify(args):
    post("/events/command", {
        "via": "hook", "command": sys.stdin.read(), "exit_code": args.code, "seconds": args.seconds, "cwd": args.cwd,
    })
    return 0


def claude_event(data):
    """Solo salen estos campos. El evento también trae el prompt, la respuesta y el contenido de los archivos."""
    cwd = str(data.get("cwd") or "").split("/.claude/worktrees/")[0]
    return {
        "event": data["hook_event_name"], "session": data["session_id"], "project": Path(cwd).name[:120],
        "tool": str(data.get("tool_name") or "")[:120], "notification": str(data.get("notification_type") or "")[:40], "error": str(data.get("error") or "")[:40],
    }


def command_claude_hook(_args):
    """Nunca escribe nada ni falla: Claude Code añadiría la salida a su contexto."""
    try:
        post("/events/claude", claude_event(json.load(sys.stdin)))
    except (KeyError, TypeError, AttributeError, ValueError):
        pass
    return 0


def command_claude(_args):
    try:
        view = call("GET", "/claude-code")
    except (OSError, ValueError):
        print("rina: Rina no está abierta.", file=sys.stderr)
        return 1
    if not view["sessions"]:
        print("Ninguna sesión de Claude Code activa.")
    for item in view["sessions"]:
        print(f"{item['project'] or 'sin proyecto'}: {item['state']}, {item['tools']} herramientas, última actividad hace {item['seconds_ago']} s")
    print("\nEventos recibidos desde que abriste a Rina:")
    for name, count in sorted(view["events"].items()):
        print(f"  {name}: {count}")
    return 0


def main():
    parser = argparse.ArgumentParser(prog="rina", description="Avisos de Rina desde la terminal.")
    commands = parser.add_subparsers(dest="action", required=True)
    run = commands.add_parser("run", help="ejecuta un comando y avisa al terminar")
    run.add_argument("command", nargs=argparse.REMAINDER)
    run.set_defaults(function=command_run)
    log = commands.add_parser("log", help="le pasa un log a Rina")
    log.add_argument("file", nargs="?")
    log.set_defaults(function=command_log)
    show = commands.add_parser("show", help="muestra a Rina durante una partida")
    show.set_defaults(function=command_show)
    listen = commands.add_parser("escucha", help="empieza o termina de escuchar")
    listen.set_defaults(function=command_listen)
    toggle = commands.add_parser("alternar", help="muestra u oculta a Rina")
    toggle.set_defaults(function=command_toggle)
    look = commands.add_parser("mira", help="le enseña tu pantalla a Rina")
    look.set_defaults(function=command_look)
    memory = commands.add_parser("memoria", help="muestra o borra lo que Rina recuerda")
    memory.add_argument("action", nargs="?", choices=["borrar"])
    memory.add_argument("what", nargs="?", choices=["resumen", "preferencia", "musica"])
    memory.add_argument("target", nargs="?")
    memory.set_defaults(function=command_memory)
    notify = commands.add_parser("notify", help=argparse.SUPPRESS)
    notify.add_argument("--code", type=int, required=True)
    notify.add_argument("--seconds", type=float, required=True)
    notify.add_argument("--cwd", default="")
    notify.set_defaults(function=command_notify)
    claude = commands.add_parser("claude", help="muestra las sesiones de Claude Code que Rina sigue")
    claude.set_defaults(function=command_claude)
    claude_hook = commands.add_parser("claude-hook", help=argparse.SUPPRESS)
    claude_hook.set_defaults(function=command_claude_hook)
    args = parser.parse_args()
    return args.function(args)


if __name__ == "__main__":
    sys.exit(main())
