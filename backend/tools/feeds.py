"""Caché de fuentes públicas: si una falla o tarda, sirve lo último conseguido. Sobrevive a un reinicio para que el tablero abra sin esperar."""
import asyncio
import json
import logging
import os
import time
from pathlib import Path

LOG = logging.getLogger("rina.feeds")
RETRY_S = 300  # Tras un fallo no se insiste cada minuto: AniList castiga con un minuto de espera.


class FeedError(Exception):
    """La fuente no respondió o cambió de forma."""


class FeedCache:
    def __init__(self, folder=None, clock=time.time):
        self.folder = Path(folder) if folder else None
        self.clock = clock
        self.saved = {}
        self.jobs = {}
        self.failed = {}

    def _path(self, key):
        return self.folder / f"{key}.json"

    def _load(self, key):
        if key not in self.saved and self.folder:
            try:
                self.saved[key] = json.loads(self._path(key).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        return self.saved.get(key)

    def _store(self, key, value):
        entry = {"at": self.clock(), "value": value}
        self.saved[key] = entry
        if not self.folder:
            return
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            temporary = self._path(key).with_suffix(".tmp")
            temporary.write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, self._path(key))
        except OSError as exc:
            LOG.warning("No se pudo guardar %s: %s", key, exc.__class__.__name__)  # Sigue en memoria.

    def peek(self, key):
        """Lo guardado, por viejo que sea, sin consultar nada."""
        entry = self._load(key)
        return entry["value"] if entry else None

    def expired(self, key, ttl):
        entry = self._load(key)
        return entry is None or self.clock() - entry["at"] >= ttl

    def forget(self, key):
        self.saved.pop(key, None)
        self.failed.pop(key, None)
        if self.folder:
            self._path(key).unlink(missing_ok=True)

    def _start(self, key, fetch):
        """Dos pestañas o el aviso y el widget no lanzan dos consultas."""
        job = self.jobs.get(key)
        if job is None:
            job = asyncio.ensure_future(self._run(key, fetch))
            self.jobs[key] = job
            job.add_done_callback(lambda done: (self.jobs.pop(key, None), done.cancelled() or done.exception()))
        return job

    async def _run(self, key, fetch):
        try:
            value = await fetch()
        except FeedError:
            self.failed[key] = self.clock()
            raise
        self.failed.pop(key, None)
        self._store(key, value)
        return value

    def _resting(self, key):
        return key in self.failed and self.clock() - self.failed[key] < RETRY_S

    def refresh(self, key, ttl, fetch):
        """Actualiza por detrás si hace falta. Quien mira no espera: verá lo nuevo la próxima vez."""
        if self.expired(key, ttl) and not self._resting(key):
            self._start(key, fetch)

    async def get(self, key, ttl, fetch, background=False):
        """Devuelve lo fresco; si falla, lo último. Solo lanza FeedError si nunca se consiguió nada."""
        entry = self._load(key)
        if entry and not self.expired(key, ttl):
            return entry["value"]
        if entry and background:
            self.refresh(key, ttl, fetch)
            return entry["value"]
        if self._resting(key):
            if entry:
                return entry["value"]
            raise FeedError("Reintento en espera")
        try:
            return await asyncio.shield(self._start(key, fetch))
        except FeedError:
            if entry:
                return entry["value"]
            raise
