"""Copias diarias de la base de datos. Usan la API de SQLite: copiar el archivo con Rina abierta podría dejarlo incoherente."""
import datetime
import os
import re
import sqlite3
from pathlib import Path

COPY_NAME = re.compile(r"rina-\d{4}-\d{2}-\d{2}\.db")
TEMP_SUFFIX = ".tmp"


class BackupError(Exception):
    """La copia se hizo, pero no se puede confiar en ella."""


def _write_copy(source, target):
    origin = sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True)
    try:
        copy = sqlite3.connect(target)
        try:
            origin.backup(copy)
            # La copia hereda WAL; con esto queda en un solo archivo, sin -wal ni -shm.
            copy.execute("PRAGMA journal_mode = DELETE")
            result = copy.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            copy.close()
    finally:
        origin.close()
    if result != "ok":
        raise BackupError("La copia no superó la comprobación de integridad")


def _prune(directory, keep):
    copies = sorted(path for path in directory.iterdir() if COPY_NAME.fullmatch(path.name))
    for path in copies[:-keep]:
        path.unlink()


def backup_database(database, directory, keep, today=None):
    """Hace la copia de hoy si aún no existe y conserva las `keep` más recientes. Devuelve la ruta creada o None."""
    source = Path(database)
    if not source.is_file():  # También cubre ":memory:".
        return None
    target_dir = Path(directory)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_dir.chmod(0o700)
    day = today or datetime.date.today()
    target = target_dir / f"rina-{day.isoformat()}.db"
    if target.exists():
        return None
    temp = target.with_name(target.name + TEMP_SUFFIX)
    temp.unlink(missing_ok=True)  # Resto de un apagón a mitad de copia.
    # Se crea antes de que SQLite la abra para que nunca exista con otros permisos.
    os.close(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    try:
        _write_copy(source, temp)
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)
    _prune(target_dir, keep)
    return target
