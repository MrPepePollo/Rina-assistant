"""Registro del backend en archivos rotativos. Guarda qué falló y dónde, nunca conversaciones, salidas de comandos ni tokens."""
import errno
import logging
import os
import sys
import threading
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

from core.redact import redact

LOG = logging.getLogger("rina")
LOG_FILE = "rina.log"
MAX_BYTES = 1_000_000
BACKUPS = 4
MAX_MESSAGE_CHARS = 500
MAX_FRAMES = 20
OMITTED = "(mensaje omitido)"
# Solo el texto de estos registros se escribe. asyncio, por ejemplo, incluye el repr de la excepción en su mensaje.
TRUSTED_LOGGERS = ("rina", "uvicorn")
# Estas excepciones las redacta el propio backend, sin datos del usuario. El resto puede llevar un prompt o una ruta.
TRUSTED_ERRORS = {"ClaudeError", "LlmError", "SpeechError", "WhatsAppError", "WhatsAppRejected"}


def describe_error(exc):
    name = type(exc).__name__
    if name in TRUSTED_ERRORS:
        return f"{name}: {exc}"
    if isinstance(exc, OSError) and exc.errno in errno.errorcode:
        return f"{name} {errno.errorcode[exc.errno]}"
    return name


def _message(record):
    if record.name.split(".")[0] not in TRUSTED_LOGGERS:
        return OMITTED
    if isinstance(record.msg, BaseException):
        text = describe_error(record.msg)
    elif isinstance(record.args, tuple) and record.args:
        text = str(record.msg) % tuple(describe_error(arg) if isinstance(arg, BaseException) else arg for arg in record.args)
    else:
        text = record.getMessage()
    lines = text.splitlines() or [""]
    # Se recorta también antes: redact tarda demasiado con cadenas enormes. Con margen, para que no quede a la vista medio token.
    return redact(lines[0][:MAX_MESSAGE_CHARS * 4])[:MAX_MESSAGE_CHARS]


def _chain(exc):
    """La excepción y sus causas, de la original a la última."""
    chain, seen = [], set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        chain.insert(0, exc)
        exc = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    return chain


def _traceback(exc):
    lines = []
    for error in _chain(exc):
        lines.append(f"  {describe_error(error)}")
        frames = traceback.extract_tb(error.__traceback__)[-MAX_FRAMES:]
        lines += [f"    {frame.filename}:{frame.lineno} en {frame.name}" for frame in frames]
    return "\n".join(lines)


class SafeFormatter(logging.Formatter):
    def format(self, record):
        text = f"{self.formatTime(record, '%Y-%m-%d %H:%M:%S')} {record.levelname} {record.name}: {_message(record)}"
        exc = record.exc_info[1] if record.exc_info else None
        return f"{text}\n{_traceback(exc)}" if exc else text


class PrivateFileHandler(RotatingFileHandler):
    def _open(self):
        # También los archivos nuevos de cada rotación nacen privados.
        descriptor = os.open(self.baseFilename, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        return os.fdopen(descriptor, "a", encoding=self.encoding, errors=self.errors)


def _log_uncaught(kind, exc, trace):
    if issubclass(kind, KeyboardInterrupt):
        sys.__excepthook__(kind, exc, trace)
        return
    LOG.critical("Error no controlado", exc_info=(kind, exc, trace))


def _log_thread_failure(args):
    if args.exc_type is not SystemExit:
        LOG.critical("Error no controlado en un hilo", exc_info=(args.exc_type, args.exc_value, args.exc_traceback))


def setup_logging(directory):
    """Escribe en `directory` y en stderr, que al abrir desde el menú acaba en el diario del sistema: el mismo filtro para ambos."""
    formatter = SafeFormatter()
    handlers = []
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler(sys.stderr))
    failure = None
    try:
        path = Path(directory)
        path.mkdir(parents=True, exist_ok=True)
        path.chmod(0o700)
        handlers.append(PrivateFileHandler(path / LOG_FILE, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8"))
    except OSError as exc:
        failure = exc  # Sin registro en archivo, Rina sigue abriendo.
    root = logging.getLogger()
    root.handlers[:] = handlers
    root.setLevel(logging.WARNING)
    for handler in handlers:
        handler.setFormatter(formatter)
    LOG.setLevel(logging.INFO)
    sys.excepthook = _log_uncaught
    threading.excepthook = _log_thread_failure
    if failure:
        LOG.warning("No se pudo abrir el registro en archivo: %s", failure)
