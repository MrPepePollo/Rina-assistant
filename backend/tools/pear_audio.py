"""Captura solo la salida de Pear con PipeWire. Nunca el sistema entero: se oirían la voz de Rina, los avisos y el propio Discord."""
import json
import logging
import subprocess
import threading
from collections import deque
from pathlib import Path

LOG = logging.getLogger("rina.discord")
PROC = Path("/proc")
PEAR_MARK = "pear-desktop"
RECORDER_NAME = "rina-discord-captura"
FRAME_BYTES = 3840  # 20 ms de PCM a 48 kHz, estéreo y 16 bits: lo que pide Discord.
SYNC_SECONDS = 1
# Un colchón pequeño absorbe los tirones sin retrasar la música; lo que sobra se descarta.
START_FRAMES = 5
MAX_FRAMES = 25
SILENCE = bytes(FRAME_BYTES)


def _parent(pid, proc):
    try:
        return int((proc / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()[1])
    except (OSError, IndexError, ValueError):
        return 0


def is_pear_process(pid, proc=PROC):
    """Pear, Rina y Discord se presentan todos como «Chromium»: solo el árbol de procesos los distingue."""
    while pid > 1:
        try:
            if PEAR_MARK.encode() in (proc / str(pid) / "cmdline").read_bytes():
                return True
        except OSError:
            return False
        pid = _parent(pid, proc)
    return False


def _props(item):
    return (item.get("info") or {}).get("props") or {}


def _ports(objects, node, direction):
    return {_props(item).get("audio.channel"): item["id"] for item in objects
            if item.get("type") == "PipeWire:Interface:Port" and _props(item).get("node.id") == node and item["info"].get("direction") == direction}


def missing_links(objects, is_pear=is_pear_process):
    """Pares de puertos por enlazar, de cada salida de Pear al grabador. Sin grabador o sin música, ninguno."""
    recorder = next((item["id"] for item in objects if _props(item).get("node.name") == RECORDER_NAME), None)
    if recorder is None:
        return []
    inputs = _ports(objects, recorder, "input")
    linked = {(item["info"].get("output-port-id"), item["info"].get("input-port-id")) for item in objects if item.get("type") == "PipeWire:Interface:Link"}
    pairs = []
    for item in objects:
        props = _props(item)
        if props.get("media.class") != "Stream/Output/Audio" or not is_pear(int(props.get("application.process.id") or 0)):
            continue
        for channel, output in _ports(objects, item["id"], "output").items():
            if channel in inputs and (output, inputs[channel]) not in linked:
                pairs.append((output, inputs[channel]))
    return pairs


class FrameBuffer:
    """Entre el grabador, que llega a tirones, y Discord, que pide un fotograma cada 20 ms."""

    def __init__(self, start=START_FRAMES, limit=MAX_FRAMES):
        self.frames = deque(maxlen=limit)
        self.start = start
        self.filling = True
        self.lock = threading.Lock()

    def push(self, frame):
        with self.lock:
            self.frames.append(frame)

    def pop(self):
        """Con Pear en pausa no llega nada: se envía silencio, porque un fotograma vacío terminaría la transmisión."""
        with self.lock:
            if self.filling and len(self.frames) < self.start:
                return SILENCE
            self.filling = False
            if not self.frames:
                self.filling = True
                return SILENCE
            return self.frames.popleft()


class PearCapture:
    """Mantiene un grabador enlazado a Pear, aunque Pear cree otra salida al pausar y reanudar."""

    def __init__(self):
        self.buffer = FrameBuffer()
        self.stopping = threading.Event()
        self.process = None

    def start(self):
        self.process = subprocess.Popen(
            ["pw-record", "--raw", "--format=s16", "--rate=48000", "--channels=2", "-P", f"{{node.name={RECORDER_NAME} node.autoconnect=false}}", "-"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        threading.Thread(target=self._read, daemon=True, name="pear-lectura").start()
        threading.Thread(target=self._sync, daemon=True, name="pear-enlaces").start()

    def read(self):
        return self.buffer.pop()

    def stop(self):
        self.stopping.set()
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()

    def _read(self):
        while not self.stopping.is_set():
            frame = self.process.stdout.read(FRAME_BYTES)
            if len(frame) < FRAME_BYTES:
                if not self.stopping.is_set():
                    LOG.warning("El grabador de Pear terminó")
                return
            self.buffer.push(frame)

    def _sync(self):
        while not self.stopping.is_set():
            try:
                objects = json.loads(subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=5, check=True).stdout)
                for output, recorder_input in missing_links(objects):
                    subprocess.run(["pw-link", str(output), str(recorder_input)], capture_output=True, timeout=5, check=False)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                LOG.warning("No se pudo revisar la salida de Pear: %s", type(error).__name__)
            self.stopping.wait(SYNC_SECONDS)
