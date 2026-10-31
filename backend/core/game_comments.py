"""Comentarios de cada juego: se generan una vez con Claude y luego rotan sin LLM ni red."""
import datetime
import json
import logging
import random
import re
from pathlib import Path

from claude.cli import ClaudeError
from core.persona import fix_gender

ROOT = Path(__file__).resolve().parents[2]
LOG = logging.getLogger("rina.games")
LATIN = re.compile(r"[A-Za-zＡ-Ｚａ-ｚ]")
POLITE = re.compile(r"(です|ます|でした|ました|ください)")
MAX_JA_CHARS = 32
MAX_ES_CHARS = 110
MIN_LINES = 3
COMMENTS_PER_KIND = 8

SCHEMA_LINE = {
    "type": "object",
    "properties": {"expression": {"type": "string"}, "ja": {"type": "string"}, "es": {"type": "string"}},
    "required": ["expression", "ja", "es"],
}
SCHEMA = {
    "type": "object",
    "properties": {"open": {"type": "array", "items": SCHEMA_LINE}, "close": {"type": "array", "items": SCHEMA_LINE}},
    "required": ["open", "close"],
}


def load_generic():
    return json.loads((ROOT / "persona" / "avisos_juegos.json").read_text(encoding="utf-8"))


def build_prompt(name, expressions):
    return (
        f"Escribe comentarios de Rina sobre el videojuego «{name}». Deben ser concretos de ese juego: mecánicas, facciones, "
        "lugares o situaciones reales que un jugador reconozca. No inventes datos; si dudas de uno, elige otro.\n"
        f"- open: {COMMENTS_PER_KIND} comentarios para cuando Sebas abre el juego.\n"
        f"- close: {COMMENTS_PER_KIND} comentarios o preguntas para cuando lo cierra. No sabes si ganó ni cuánto jugó: no lo afirmes.\n"
        f"Cada uno lleva expression (una de: {', '.join(sorted(expressions))}), ja y es. "
        f"ja: 1 o 2 frases, como máximo {MAX_JA_CHARS - 8} caracteres, solo japonés sin letras latinas, los nombres en katakana. "
        "es: la misma idea en español neutro, breve, con tú, conservando términos de juego en inglés. "
        "Varía los comentarios entre sí y no empieces todos igual."
    )


class LineBank:
    """Frases fijas por grupo, sin repetir la anterior."""

    def __init__(self, groups, seed=None):
        self.groups = groups
        self.random = random.Random(seed)
        self.last = {}

    def pick(self, group):
        data = self.groups[group]
        options = [line for line in data["lines"] if line["ja"] != self.last.get(group)] or data["lines"]
        line = self.random.choice(options)
        self.last[group] = line["ja"]
        return {"expression": data["expression"], "ja": line["ja"], "es": line["es"]}


def valid_lines(lines, expressions, max_ja=MAX_JA_CHARS, max_es=MAX_ES_CHARS):
    """Se descarta lo que rompería la voz o el personaje, sin confiar en el generador."""
    kept = []
    for line in lines if isinstance(lines, list) else []:
        ja, es, expression = line.get("ja"), line.get("es"), line.get("expression")
        if not (isinstance(ja, str) and isinstance(es, str)) or expression not in expressions:
            continue
        ja, es = ja.strip(), fix_gender(es.strip())
        if not ja or not es or len(ja) > max_ja or len(es) > max_es:
            continue
        if LATIN.search(ja) or POLITE.search(ja) or "璃奈ちゃんボード" in ja:
            continue
        kept.append({"expression": expression, "ja": ja, "es": es})
    return kept


class CommentBank:
    def __init__(self, folder, claude, model, expressions, generic=None, seed=None):
        self.folder, self.claude, self.model = Path(folder), claude, model
        self.expressions = expressions
        self.lines = LineBank(generic or load_generic(), seed)
        self.random = self.lines.random
        self.requested = set()

    def _path(self, game):
        return self.folder / f"{re.sub(r'[^\w-]', '_', game.id)}.json"

    def _load(self, game):
        try:
            return json.loads(self._path(game).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def has_bank(self, game):
        return self._load(game) is not None

    def generic_line(self, group, game_name="", duration_ja="", duration_es=""):
        line = self.lines.pick(group)
        return {
            "expression": line["expression"],
            "ja": line["ja"].replace("{d}", duration_ja),
            "es": line["es"].replace("{d}", duration_es).replace("{g}", game_name),
        }

    def next_comment(self, game, kind):
        """Siguiente comentario del juego; el orden se guarda en disco para no repetir tras reiniciar."""
        bank = self._load(game)
        if bank is None or not bank.get(kind):
            return None
        index = bank["cursor"].get(kind, 0)
        lines = bank[kind]
        bank["cursor"][kind] = (index + 1) % len(lines)
        self._path(game).write_text(json.dumps(bank, ensure_ascii=False, indent=1), encoding="utf-8")
        return dict(lines[index % len(lines)])

    async def generate(self, game, system_prompt):
        """Pide el banco a Claude. Solo envía el nombre del juego y el carácter de Rina, ningún dato de Sebas."""
        result = await self.claude.structured(build_prompt(game.name, self.expressions), self.model, system_prompt, SCHEMA)
        opening, closing = valid_lines(result.get("open"), self.expressions), valid_lines(result.get("close"), self.expressions)
        if len(opening) < MIN_LINES or len(closing) < MIN_LINES:
            raise ClaudeError(f"Banco insuficiente: {len(opening)} y {len(closing)} comentarios válidos")
        self.random.shuffle(opening)
        self.random.shuffle(closing)
        self.folder.mkdir(parents=True, exist_ok=True)
        self._path(game).write_text(json.dumps({
            "game": game.name, "model": self.model,
            "created_at": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
            "open": opening, "close": closing, "cursor": {},
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        return len(opening), len(closing)

    async def ensure(self, game, system_prompt):
        """Genera el banco en segundo plano, una vez por juego y arranque. Si falla, sigue el banco genérico."""
        if game.id in self.requested or self.has_bank(game) or self.claude is None:
            return
        self.requested.add(game.id)
        try:
            await self.generate(game, system_prompt)
        except ClaudeError as exc:
            LOG.warning("Sin banco para %s: %s", game.name, exc)
