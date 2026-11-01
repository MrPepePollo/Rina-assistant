"""Envoltorio de `claude -p` con la sesión de Sebas: uno a la vez, con tiempo límite, sin herramientas y en carpeta vacía."""
import asyncio
import json
import os
import re
import shutil
import tempfile

TIMEOUT_S = 180
BLOCKED_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
SESSION_ENDED = re.compile(r"failed to authenticate|not logged in|oauth session|please run /login", re.I)


class ClaudeError(Exception):
    """Claude no respondió o devolvió algo inutilizable."""


class ClaudeSessionExpired(ClaudeError):
    """La sesión de Sebas caducó: ninguna consulta funcionará hasta que vuelva a iniciarla."""


def _check_session(stdout):
    """Claude explica el fallo en su salida JSON, no en stderr."""
    try:
        data = json.loads(stdout)
        failed, reported = data.get("is_error"), data.get("result")
    except (ValueError, AttributeError):
        return
    # Solo si falló: una respuesta normal también podría hablar de iniciar sesión.
    if failed and isinstance(reported, str) and SESSION_ENDED.search(reported):
        raise ClaudeSessionExpired("La sesión de claude caducó")


def clean_env():
    return {key: value for key, value in os.environ.items() if key not in BLOCKED_ENV and not key.startswith("RINA_")}


def build_command(prompt, model, system_prompt, schema, tools=(), allowed=(), deny=(), effort=None):
    """Sin `allowed`, las herramientas de lectura solo alcanzan la carpeta de trabajo y lo demás se deniega."""
    command = [
        shutil.which("claude") or "claude", "-p", prompt, "--model", model, "--output-format", "json",
        "--json-schema", json.dumps(schema), "--system-prompt", system_prompt, "--tools", ",".join(tools),
        "--no-session-persistence", "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands",
    ]
    if allowed:
        command += ["--allowedTools", ",".join(allowed)]
    if deny:
        command += ["--settings", json.dumps({"permissions": {"deny": list(deny)}})]
    if effort:
        command += ["--effort", effort]
    return command


async def _stop(process):
    if process.returncode is None:
        process.kill()
        await process.wait()


class ClaudeCli:
    def __init__(self, timeout_s=TIMEOUT_S):
        self.timeout_s = timeout_s
        self.lock = asyncio.Lock()

    async def structured(self, prompt, model, system_prompt, schema, tools=(), allowed=(), deny=(), cwd=None, timeout_s=None, effort=None):
        """Ejecuta una consulta y devuelve su salida estructurada. Sin `cwd` trabaja en una carpeta vacía y temporal."""
        command = build_command(prompt, model, system_prompt, schema, tools, allowed, deny, effort)
        async with self.lock:
            with tempfile.TemporaryDirectory(prefix="rina-claude-") as empty:
                stdout, code = await self._execute(command, cwd or empty, timeout_s or self.timeout_s)
        _check_session(stdout)
        if code != 0:
            raise ClaudeError(f"claude terminó con código {code}")
        try:
            data = json.loads(stdout)
            if data.get("is_error"):
                raise ClaudeError(f"claude informó un error: {data.get('subtype') or 'desconocido'}")
            return data["structured_output"]
        except (json.JSONDecodeError, KeyError, TypeError, AttributeError) as exc:
            raise ClaudeError("Respuesta de claude inválida") from exc

    async def _execute(self, command, cwd, timeout_s):
        try:
            process = await asyncio.create_subprocess_exec(
                *command, cwd=cwd, env=clean_env(),
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        except OSError as exc:
            raise ClaudeError(f"No se pudo iniciar claude: {exc.__class__.__name__}") from exc
        try:
            stdout, _ = await asyncio.wait_for(process.communicate(), timeout_s)
        except TimeoutError as exc:
            await _stop(process)
            raise ClaudeError("claude superó el tiempo límite") from exc
        except asyncio.CancelledError:
            await _stop(process)
            raise
        return stdout, process.returncode
