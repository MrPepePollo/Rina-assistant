"""Cliente mínimo de Ollama: una respuesta completa con esquema JSON y sin razonamiento, o una elección de herramienta."""
import httpx


ROUTE_PREDICT = 128


class LlmError(Exception):
    """El modelo no respondió o devolvió algo inutilizable."""


class OllamaClient:
    def __init__(self, url, model, keep_alive, num_ctx, temperature, timeout_s=120):
        self.url, self.model, self.keep_alive = url, model, keep_alive
        self.options = {"num_ctx": num_ctx, "temperature": temperature, "num_predict": 300}
        self.http = httpx.AsyncClient(timeout=timeout_s)

    async def chat(self, messages, schema, seed=None):
        options = dict(self.options)
        if seed is not None:
            options["seed"] = seed
        body = {"model": self.model, "messages": messages, "stream": False, "think": False,
                "format": schema, "keep_alive": self.keep_alive, "options": options}
        try:
            response = await self.http.post(f"{self.url}/api/chat", json=body)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LlmError(f"Ollama no responde: {exc.__class__.__name__}") from exc
        return response.json().get("message", {}).get("content", "")

    async def route(self, messages, tools, timeout_s):
        """Devuelve las herramientas que el modelo pide. Sin `format`: medido en Ollama 0.40.13, con un esquema gana el JSON y nunca llegan `tool_calls`.

        Usa el mismo `num_ctx` que la conversación: otro valor haría que Ollama recargue el modelo.
        """
        options = {**self.options, "temperature": 0, "num_predict": ROUTE_PREDICT}
        body = {"model": self.model, "messages": messages, "stream": False, "think": False, "tools": tools, "keep_alive": self.keep_alive, "options": options}
        try:
            response = await self.http.post(f"{self.url}/api/chat", json=body, timeout=timeout_s)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LlmError(f"Ollama no responde: {exc.__class__.__name__}") from exc
        calls = response.json().get("message", {}).get("tool_calls") or []
        return [(call.get("function", {}).get("name"), call.get("function", {}).get("arguments")) for call in calls]

    async def unload(self):
        """Libera la VRAM ahora mismo. Si falla, el modelo se descarga solo por inactividad."""
        try:
            await self.http.post(f"{self.url}/api/generate", json={"model": self.model, "keep_alive": 0})
        except httpx.HTTPError:
            pass

    async def close(self):
        await self.http.aclose()
