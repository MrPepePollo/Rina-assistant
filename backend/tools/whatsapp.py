"""Cliente de Green API, la pasarela no oficial de WhatsApp. Recibe por sondeo: no abre ningún puerto hacia internet."""
import dataclasses
import json
import logging
import re
import stat
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[2]
LOG = logging.getLogger("rina.whatsapp")
CREDENTIALS_PATH = ROOT / "data" / "whatsapp.json"
CONFIG_PATH = ROOT / "config" / "whatsapp.json"
SEND_TIMEOUT_S = 20
POLL_MARGIN_S = 10
OWNER = re.compile(r"\d{8,15}")
PUNCTUATION = re.compile(r"[\s+().-]")


class WhatsAppError(Exception):
    """Falló Green API. El mensaje lo escribe este módulo: la URL lleva el token y nunca debe aparecer."""


class WhatsAppRejected(WhatsAppError):
    """Las credenciales no valen. No se arregla reintentando."""


@dataclasses.dataclass(frozen=True)
class Credentials:
    api_url: str
    id_instance: str
    api_token: str = dataclasses.field(repr=False)
    owner: str = dataclasses.field(repr=False)  # El número de Sebas, el único que puede dar órdenes. No es el vinculado.
    notices: bool = False
    orders: bool = False

    @property
    def owner_chat(self):
        return f"{self.owner}@c.us"


def load_config(path=CONFIG_PATH):
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_credentials(data):
    if not isinstance(data, dict):
        return None
    api_url, id_instance, api_token = data.get("api_url"), data.get("id_instance"), data.get("api_token")
    owner = PUNCTUATION.sub("", data["owner"]) if isinstance(data.get("owner"), str) else ""
    if isinstance(id_instance, int) and not isinstance(id_instance, bool):
        id_instance = str(id_instance)
    valid = (isinstance(api_url, str) and urlsplit(api_url).scheme == "https" and urlsplit(api_url).hostname and isinstance(id_instance, str)
             and id_instance.isdecimal() and isinstance(api_token, str) and api_token.strip() and OWNER.fullmatch(owner))
    if not valid:
        return None
    return Credentials(api_url.rstrip("/"), id_instance, api_token.strip(), owner, data.get("notices") is True, data.get("orders") is True)


def load_credentials(path=CREDENTIALS_PATH):
    """Sin un archivo válido no hay canal, y Rina funciona igual. Su contenido nunca se registra."""
    try:
        if stat.S_IMODE(path.stat().st_mode) & 0o077:
            LOG.error("WhatsApp apagado: las credenciales deben tener permisos 600")
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        LOG.error("WhatsApp apagado: no se pudieron leer las credenciales")
        return None
    credentials = _parse_credentials(data)
    if credentials is None:
        LOG.error("WhatsApp apagado: faltan datos en las credenciales o no son válidos")
    return credentials


class WhatsAppClient:
    def __init__(self, credentials, transport=None):
        self.instance, self.token = credentials.id_instance, quote(credentials.api_token, safe="")
        # Sin proxy ni redirecciones: el token solo viaja al servidor configurado.
        self.http = httpx.AsyncClient(base_url=credentials.api_url, transport=transport, trust_env=False, follow_redirects=False)

    async def _call(self, verb, method, tail="", timeout=SEND_TIMEOUT_S, **options):
        path = f"/waInstance{self.instance}/{method}/{self.token}{tail}"
        try:
            response = await self.http.request(verb, path, timeout=timeout, **options)
        except httpx.HTTPError as exc:
            raise WhatsAppError(exc.__class__.__name__) from None
        if response.status_code in (401, 403):
            raise WhatsAppRejected(f"HTTP {response.status_code}")
        if not response.is_success:
            raise WhatsAppError(f"HTTP {response.status_code}")
        if not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            raise WhatsAppError("respuesta inválida") from None

    async def send_message(self, chat_id, text):
        """Va a la cola de Green API, que la entrega con el retraso configurado en la instancia."""
        data = await self._call("POST", "sendMessage", json={"chatId": chat_id, "message": text, "linkPreview": False})
        return data.get("idMessage") if isinstance(data, dict) else None

    async def receive(self, timeout_s):
        """Espera hasta `timeout_s` (de 5 a 60). Devuelve {receipt, body}, o None si la cola sigue vacía."""
        data = await self._call("GET", "receiveNotification", timeout=timeout_s + POLL_MARGIN_S, params={"receiveTimeout": timeout_s})
        if data is None:
            return None
        if not isinstance(data, dict) or not isinstance(data.get("receiptId"), int):
            raise WhatsAppError("notificación inválida")
        return {"receipt": data["receiptId"], "body": data.get("body")}

    async def delete(self, receipt):
        """Sin borrar la notificación, la cola no entrega la siguiente. Devuelve si la borró."""
        data = await self._call("DELETE", "deleteNotification", tail=f"/{int(receipt)}")
        return isinstance(data, dict) and data.get("result") is True

    async def close(self):
        await self.http.aclose()
