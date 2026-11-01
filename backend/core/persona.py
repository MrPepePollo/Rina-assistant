"""Construye el prompt de Rina y aplica las reglas que no conviene dejar al modelo."""
import datetime
import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CALL_COOLDOWN_TURNS = 2
CALL_CHANCE = 0.6
CALL_AFTER_CHANCE = 0.75
ELLIPSIS_KEEP_CHANCE = 0.45
ELLIPSIS = re.compile(r"[…‥]+")
# Sebas es hombre: se corrigen errores frecuentes y seguros de género gramatical.
GENDER_FIXES = [(re.compile(r"\bBienvenida\b"), "Bienvenido"), (re.compile(r"\bjuntas\b"), "juntos"), (re.compile(r"\bJuntas\b"), "Juntos")]
TASTE_GROUPS = {"perfil": "自分について", "juegos": "ゲーム", "tecnologia": "技術", "anime": "アニメ", "musica": "音楽"}


def load_board_calls():
    return json.loads((ROOT / "config" / "board_calls.json").read_text(encoding="utf-8"))


def _load_tastes():
    return json.loads((ROOT / "persona" / "gustos.json").read_text(encoding="utf-8"))


def _tastes_section(tastes):
    lines = ["自分の好み（好みを聞かれたらこれを基に、はっきり答える）:"]
    for key, title in TASTE_GROUPS.items():
        lines.extend(f"- {title}: {entry['ja']}" for entry in tastes[key])
    sebas = tastes["datos_de_sebas"]
    hours = "、".join(f"{game} {value}時間" for game, value in sebas["horas_steam"].items())
    bands = sebas["musica_favorita_en_orden"]
    animes = sebas["anime_favoritos"]
    lines += [
        "",
        "セバスについて知っている事実（聞かれたらそのまま答える。聞き返さない）:",
        f"- 一番好きなバンドは{bands[0]}。好きな順に{'、'.join(bands)}。",
        f"- 好きなアニメは{'、'.join(animes)}。",
        f"- スチームの累計プレイ時間は {hours}。",
        f"- 使っているシステムは{sebas['sistema']}。",
    ]
    return "\n".join(lines)


def relative_day(day, today):
    """La fecha la calcula el código: el modelo no debe deducir qué fue «ayer»."""
    days = (today - datetime.date.fromisoformat(day)).days
    return {0: "今日", 1: "昨日", 2: "一昨日"}.get(days, f"{days}日前")


def character_prompt():
    """Solo la forma de ser de Rina, sin datos de Sebas: es lo único de la persona que puede salir del PC."""
    return (ROOT / "persona" / "prompt.txt").read_text(encoding="utf-8")


def build_system_prompt(remembered=(), summaries=(), artists=()):
    prompt = character_prompt() + "\n" + _tastes_section(_load_tastes())
    if artists:
        prompt += "\n\nセバスが最近よく聴いているアーティスト（ピアの記録。名前はカタカナで言う）: " + "、".join(artists)
    if summaries:
        prompt += "\n\n最近の日々の要約（あなた自身の記憶。文中の「yo」はあなた。スペイン語の原文。「昨日」などを聞かれたら、ここから答える）:\n" + "\n".join(f"- {item}" for item in summaries)
    if remembered:
        prompt += "\n\nセバスに頼まれて覚えていること（スペイン語の原文）:\n" + "\n".join(f"- {item}" for item in remembered)
    return prompt


def example_messages():
    examples = json.loads((ROOT / "persona" / "ejemplos.json").read_text(encoding="utf-8"))
    messages = []
    for example in examples:
        messages.append({"role": "user", "content": example["user"]})
        messages.append({"role": "assistant", "content": json.dumps(
            {key: example[key] for key in ("expression", "ja", "es")}, ensure_ascii=False)})
    return messages


def reply_schema(calls):
    return {
        "type": "object",
        "properties": {
            "expression": {"type": "string", "enum": ["neutral", *calls]},
            "ja": {"type": "string"},
            "es": {"type": "string"},
        },
        "required": ["expression", "ja", "es"],
    }


def limit_ellipsis(text, rng):
    """Deja como máximo una pausa larga y solo en parte de las respuestas."""
    found = list(ELLIPSIS.finditer(text))
    if not found:
        return text
    keep = found[0].start() if rng.random() < ELLIPSIS_KEEP_CHANCE else None
    parts, last = [], 0
    for match in found:
        parts.append(text[last:match.start()])
        if match.start() == keep:
            parts.append("……")
        elif parts[-1] and parts[-1][-1] not in "、。！？" and text[match.end():match.end() + 1] not in ("", "。", "！", "？", "、"):
            parts.append("、")
        last = match.end()
    parts.append(text[last:])
    return "".join(parts)


def fix_gender(text):
    for pattern, replacement in GENDER_FIXES:
        text = pattern.sub(replacement, text)
    return text


class BoardVoice:
    """Decide por código cuándo y cómo se anuncia el tablero."""

    def __init__(self, calls, seed=None):
        self.calls = calls
        self.random = random.Random(seed)
        self.since_last = CALL_COOLDOWN_TURNS
        self.last = None

    def apply(self, expression, ja, es):
        self.since_last += 1
        options = [c for c in self.calls.get(expression, []) if c["ja"] != self.last]
        if not options or self.since_last <= CALL_COOLDOWN_TURNS or self.random.random() > CALL_CHANCE:
            return ja, es, None
        self.since_last = 0
        call = self.random.choice(options)
        self.last = call["ja"]
        spoken, subtitle = f"璃奈ちゃんボード、{call['ja']}。", f"Rina-chan Board: ¡{call['es']}!"
        if self.random.random() < CALL_AFTER_CHANCE:
            return f"{ja}{spoken}", f"{es} {subtitle}", call["ja"]
        return f"{spoken}{ja}", f"{subtitle} {es}", call["ja"]
