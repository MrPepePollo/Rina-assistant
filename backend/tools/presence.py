"""Lecturas del escritorio: si Sebas está presente y capturas de pantalla bajo pedido."""
import re
import subprocess

IDLE_COMMAND = ["gdbus", "call", "--session", "--dest", "org.gnome.Mutter.IdleMonitor", "--object-path", "/org/gnome/Mutter/IdleMonitor/Core",
                "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime"]
SCREENSHOT_TIMEOUT_S = 15


class ScreenError(Exception):
    """No se pudo capturar la pantalla."""


def idle_seconds():
    """Segundos sin teclado ni ratón, o None si GNOME no responde."""
    try:
        done = subprocess.run(IDLE_COMMAND, capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"(\d+)", done.stdout) if done.returncode == 0 else None
    return int(match[1]) / 1000 if match else None


def capture_screen(path):
    """Solo se llama cuando Sebas lo pide. El archivo se escribe en una carpeta temporal, la única que Claude puede leer."""
    try:
        done = subprocess.run(["gnome-screenshot", "-f", str(path)], capture_output=True, timeout=SCREENSHOT_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ScreenError(exc.__class__.__name__) from exc
    if done.returncode != 0:
        raise ScreenError(f"código {done.returncode}")
