"""Cliente mínimo de Ollama: una respuesta completa con esquema JSON y sin razonamiento."""
import httpx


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

    async def unload(self):
        """Libera la VRAM ahora mismo. Si falla, el modelo se descarga solo por inactividad."""
        try:
            await self.http.post(f"{self.url}/api/generate", json={"model": self.model, "keep_alive": 0})
        except httpx.HTTPError:
            pass

    async def close(self):
        await self.http.aclose()
