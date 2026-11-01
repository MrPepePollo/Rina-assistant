"""Abrir y cerrar Discord, sin shell. Solo toca procesos que se llaman exactamente Discord."""
import os
import shutil
import signal
import subprocess
from pathlib import Path

from tools.games import launch_env

PROC = Path("/proc")
DISCORD_PROCESS = "Discord"


def discord_pids(proc=PROC):
    """Los procesos principales: los auxiliares de Electron llevan --type= y terminan con ellos."""
    pids = []
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if (entry / "comm").read_text().strip() == DISCORD_PROCESS and b"--type=" not in (entry / "cmdline").read_bytes():
                pids.append(int(entry.name))
        except OSError:  # El proceso terminó mientras se leía.
            continue
    return pids


def open_discord():
    """Discord sobrevive si Rina se cierra. Con Discord ya abierto, otra llamada trae su ventana al frente."""
    return subprocess.Popen([shutil.which("discord") or "discord"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True, env=launch_env())


def stop_discord(pids):
    """SIGTERM deja que Discord se cierre solo y guarde su estado; quien llama comprueba que terminó."""
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            continue
