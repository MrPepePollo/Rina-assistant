"""Capturas que Sebas pidió, en una carpeta privada. Nunca vuelven a salir del PC y caducan solas."""
import datetime
import logging
import os
import secrets
from pathlib import Path

LOG = logging.getLogger("rina.captures")


class CaptureStore:
    def __init__(self, memory, folder, keep_days):
        self.memory, self.folder, self.keep_days = memory, Path(folder), keep_days

    def _path(self, token):
        return self.folder / f"{token}.png"

    def save(self, source, game, ja, es, detail):
        """Devuelve el identificador, o None en modo privado o si no se pudo guardar. Es aleatorio: abre la imagen sin más credencial."""
        if self.memory.private:
            return None
        token = secrets.token_hex(16)
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            os.chmod(self.folder, 0o700)
            descriptor = os.open(self._path(token), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as file:
                file.write(Path(source).read_bytes())
        except OSError as exc:
            LOG.warning("No se pudo guardar la captura: %s", exc.__class__.__name__)
            self._path(token).unlink(missing_ok=True)
            return None
        self.memory.add_capture(token, game, ja, es, detail)
        return token

    def read(self, token):
        """Bytes de la imagen, o None. Solo acepta identificadores registrados: nunca una ruta."""
        if token not in self.memory.capture_tokens():
            return None
        try:
            return self._path(token).read_bytes()
        except OSError:
            return None

    def delete(self, token):
        """Primero el archivo: si fallara, la fila sigue y se puede volver a intentar."""
        if token not in self.memory.capture_tokens():
            return False
        self._path(token).unlink(missing_ok=True)
        return self.memory.delete_capture(token)

    def delete_day(self, day):
        for token in self.memory.captures_of_day(day):
            self.delete(token)

    def purge(self, now=None):
        """Borra las caducadas y lo que quedó a medias, como archivos sin fila tras restaurar una copia."""
        now = now or datetime.datetime.now(datetime.UTC)
        for token in self.memory.captures_before(now - datetime.timedelta(days=self.keep_days)):
            self.delete(token)
        known = self.memory.capture_tokens()
        for token in known:
            if not self._path(token).exists():
                self.memory.delete_capture(token)
        if self.folder.is_dir():
            for path in self.folder.iterdir():
                if path.stem not in known:
                    path.unlink(missing_ok=True)
