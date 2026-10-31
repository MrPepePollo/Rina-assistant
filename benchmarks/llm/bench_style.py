#!/usr/bin/env python3
"""Prueba de la guía de estilo: compara la longitud y el registro con el corpus."""
import json
import random
import re
import statistics
import sys
from pathlib import Path

from bench import stream_chat, unload

MODEL = "gemma4:12b-it-qat"
ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).parent / "results" / "style_v3"
CALL_COOLDOWN_TURNS = 2
CALL_CHANCE = 0.6
CALL_AFTER_CHANCE = 0.75

GUSTOS = json.loads((ROOT / "persona" / "gustos.json").read_text(encoding="utf-8"))


def tastes_section():
    """Convierte la ficha en texto; los datos de telemetría se añaden aparte."""
    groups = {"perfil": "自分について", "juegos": "ゲーム", "tecnologia": "技術", "anime": "アニメ", "musica": "音楽"}
    parts = ["自分の好み（好みを聞かれたらこれを基に、はっきり答える）:"]
    for key, title in groups.items():
        parts.extend(f"- {title}: {entry['ja']}" for entry in GUSTOS[key])
    sebas = GUSTOS["datos_de_sebas"]
    hours = "、".join(f"{game} {value}時間" for game, value in sebas["horas_steam"].items())
    parts.append(
        f"\nセバスのこと（事実）: スチームの累計プレイ時間は {hours}。使っているシステムは{sebas['sistema']}。"
        f"好きなアニメは{'、'.join(sebas['anime_favoritos'])}。"
        f"好きな音楽は好きな順に{'、'.join(sebas['musica_favorita_en_orden'])}。"
    )
    return "\n".join(parts)


PROMPT = (ROOT / "persona" / "prompt.txt").read_text(encoding="utf-8") + "\n" + tastes_section()
EXAMPLES = json.loads((ROOT / "persona" / "ejemplos.json").read_text(encoding="utf-8"))
CALLS = json.loads((ROOT / "config" / "board_calls.json").read_text(encoding="utf-8"))
EXPRESSIONS = ["neutral", *CALLS]

SCHEMA = {
    "type": "object",
    "properties": {
        "expression": {"type": "string", "enum": EXPRESSIONS},
        "ja": {"type": "string"},
        "es": {"type": "string"},
    },
    "required": ["expression", "ja", "es"],
}

PROBES = [
    "Hola Rina, ya volví del trabajo.",
    "¿Qué anime me recomiendas para esta semana?",
    "¿Qué opinas de Gintama?",
    "¿Y de Full Metal Brotherhood?",
    "¿Te gusta Love Live?",
    "¿Cuál es mi banda favorita?",
    "¿Y a ti qué te parece Babymetal?",
    "Hoy tengo ganas de jugar algo largo, ¿Civ o Baldur's Gate?",
    "Voy a ver Black Clover otra vez, ¿te animas?",
    "Estoy cansado, hoy fue un día difícil.",
    "¡Por fin terminé el proyecto!",
    "¿Crees que 1937 horas en AoE2 son muchas?",
]


def base_messages():
    messages = [{"role": "system", "content": PROMPT}]
    for example in EXAMPLES:
        messages.append({"role": "user", "content": example["user"]})
        messages.append({"role": "assistant", "content": json.dumps(
            {key: example[key] for key in ("expression", "ja", "es")}, ensure_ascii=False)})
    return messages


class BoardVoice:
    """Decide el anuncio por código: intervalo mínimo, azar y sin repetir el último."""

    def __init__(self, seed):
        self.random = random.Random(seed)
        self.since_last = CALL_COOLDOWN_TURNS
        self.last = None

    def apply(self, reply):
        self.since_last += 1
        options = [c for c in CALLS.get(reply["expression"], []) if c["ja"] != self.last]
        if not options or self.since_last <= CALL_COOLDOWN_TURNS or self.random.random() > CALL_CHANCE:
            return reply["ja"], reply["es"], None
        self.since_last = 0
        call = self.random.choice(options)
        self.last = call["ja"]
        spoken, subtitle = f"璃奈ちゃんボード、{call['ja']}。", f"Rina-chan Board: ¡{call['es']}!"
        if self.random.random() < CALL_AFTER_CHANCE:
            return f"{reply['ja']}{spoken}", f"{reply['es']} {subtitle}", call["ja"]
        return f"{spoken}{reply['ja']}", f"{subtitle} {reply['es']}", call["ja"]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows, lines = [], ["# Prueba de la guía de estilo\n"]
    voice = BoardVoice(7)
    history = base_messages()
    for i, probe in enumerate(PROBES):
        history.append({"role": "user", "content": probe})
        res = stream_chat(MODEL, history, 300 + i, schema=SCHEMA)
        reply = json.loads(res["content"])
        history.append({"role": "assistant", "content": res["content"]})
        ja, es, call = voice.apply(reply)
        rows.append({"user": probe, "reply": reply, "ja": ja, "es": es, "call": call, "first_s": res["first_sentence_s"]})
        lines.append(f"\n**Sebas:** {probe}\n\n- `{reply['expression']}` {ja}\n- {es}\n")
    (OUT / "samples.md").write_text("".join(lines), encoding="utf-8")
    (OUT / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    texts = [r["reply"]["ja"] for r in rows]
    print(json.dumps({
        "turnos": len(rows),
        "caracteres_mediana": statistics.median(len(t) for t in texts),
        "caracteres_max": max(len(t) for t in texts),
        "con_pausa_o_coma": sum(bool(re.search("[、…]", t)) for t in texts),
        "formas_corteses": sum(bool(re.search("です|ます|ました|でした|ません|ください", t)) for t in texts),
        "latinas": sum(bool(re.search("[A-Za-z]", t)) for t in texts),
        "expresiones": len({r["reply"]["expression"] for r in rows}),
        "anuncios": sum(bool(r["call"]) for r in rows),
        "exclamaciones": sum("！" in t or "!" in t for t in texts),
        "primera_frase_mediana_s": round(statistics.median(r["first_s"] or 0 for r in rows), 2),
    }, ensure_ascii=False))
    unload(MODEL)


if __name__ == "__main__":
    sys.exit(main())
