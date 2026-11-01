#!/usr/bin/env python3
"""¿Puede Gemma decidir qué orden pidió Sebas? Compara las reglas actuales con el enrutador sobre frases.txt.

Desde backend/:
    uv run python ../benchmarks/router/bench.py --solo-reglas     solo las reglas, sin Ollama, en segundos
    uv run python ../benchmarks/router/bench.py --conjunto dev    ajustar: enseña los fallos del conjunto dev
    uv run python ../benchmarks/router/bench.py --conjunto todo   el resultado final, con las frases apartadas

Nada actúa: las reglas pasan por simulada.py y las llamadas del modelo solo se anotan.
"""
import argparse
import asyncio
import hashlib
import json
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent))
from simulada import CONVERSATION, OTHER, UNCLEAR, Chain, NoLlm, ROOT, catalog, run_rules  # noqa: E402

from llm.ollama import OllamaClient  # noqa: E402

from core.music import needs_judgment  # noqa: E402
from core.persona import reply_schema  # noqa: E402
from core.router import CONFIRM, LEAGUES, LEVELS, MUSIC_ACTIONS, SPORT_VIEWS, SYSTEM_PROMPT, TODO_ACTIONS, anchored, eligible, to_action, tools  # noqa: E402
from tools.games import normalize  # noqa: E402

HERE = Path(__file__).parent
BLIND = "confirmacion"
RESULTS = HERE / "results"
CONFIG = json.loads((ROOT / "config" / "assistant.json").read_text(encoding="utf-8"))
URL = f"{CONFIG['ollama_url']}/api/chat"
ROUTER_OPTIONS = {"num_ctx": CONFIG["num_ctx"], "temperature": 0, "seed": 7, "num_predict": 128}  # El mismo num_ctx que la conversación: otro valor recargaría el modelo.
CHAT_OPTIONS = {"num_ctx": CONFIG["num_ctx"], "temperature": CONFIG["temperature"], "seed": 7, "num_predict": 300}
HOLDOUT_EVERY = 3  # Una de cada tres frases no se mira al ajustar.
CACHE_ROUNDS = 12
CACHE_PHRASES = ["¿qué opinas de Rust?", "hoy tuve un mal día", "¿cuál es tu juego favorito?", "cuéntame un chiste", "me salió bien el deploy", "¿qué distro de Linux te gusta?"]
# Decididos antes de medir. Se evalúan solo sobre las frases apartadas y con la validación del código.
THRESHOLDS = {"recovered_min": 0.40, "added_fp_max": 0.03, "added_wrong_max": 0.03, "danger_fp_max": 0, "router_p95_max_s": 1.5, "chat_added_p50_max_s": 1.0}


@dataclass
class Case:
    text: str
    expected: list  # Cada alternativa aceptable es una lista de acciones.
    group: str
    origin: str
    arg: str | None = None
    before: str | None = None
    split: str = field(init=False)

    def __post_init__(self):
        self.text = self.text.replace("\\n", "\n")
        self.split = "prueba" if int(hashlib.sha1(self.text.encode()).hexdigest(), 16) % HOLDOUT_EVERY == 0 else "dev"

    @property
    def is_order(self):
        return self.expected[0] != [CONVERSATION]


def load_cases(path=HERE / "frases.txt", split=None):
    cases, head = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        if line.startswith("@ "):
            actions, group, origin = line[2:].split()
            head = ([option.split("+") for option in actions.split("|")], group, origin)
            continue
        line, _, before = line.partition("  <<  ")
        text, _, arg = line.partition("  ==  ")
        if text in cases:
            raise ValueError(f"Frase repetida: {text}")
        cases[text] = Case(text, head[0], head[1], head[2], arg or None, before or None)
        if split:
            cases[text].split = split
    return list(cases.values())


# Las tres formas de preguntarle al modelo


def _flat_tools():
    """Una herramienta por acción: más herramientas, pero sin campos enum que rellenar."""
    text = {"type": "string", "description": "Con las palabras de Sebas"}
    league = {"type": "string", "enum": list(LEAGUES), "description": "; ".join(f"{key}: {name}" for key, name in LEAGUES.items())}
    flat = [(f"musica_{key}", description, {}, ()) for key, description in MUSIC_ACTIONS.items()]
    flat += [("musica_poner", "Hace sonar una canción o artista que nombra Sebas", {"consulta": text}, ("consulta",)), ("musica_cola", "Deja una canción en la cola para después", {"consulta": text}, ("consulta",)),
             ("musica_volumen", "Pone el volumen en el número exacto que dice Sebas", {"valor": {"type": "integer"}}, ("valor",)), ("juego_abrir", "Abre un videojuego porque Sebas quiere jugarlo ahora", {"juego": text}, ("juego",)),
             ("juego_tiempo", "Dice cuánto tiempo jugó Sebas", {"periodo": {"type": "string", "enum": ["hoy", "ayer", "semana", "mes", "total"]}}, ("periodo",)),
             ("tablero_abrir", "Abre Rina-chan Board, el tablero de Rina", {}, ()), ("tablero_cerrar", "Cierra Rina-chan Board, el tablero de Rina", {}, ()),
             ("recuerdo_buscar", "Busca en lo que Sebas y Rina hablaron antes. Solo si pregunta por una conversación pasada", {"tema": text}, ()),
             ("buscar_web", "Busca en internet. Solo si Sebas pide buscar, averiguar o consultar en la web", {"pregunta": text}, ("pregunta",))]
    flat += [(f"deportes_{key}", f"Muestra {description}", {"liga": league}, ()) for key, description in SPORT_VIEWS.items()]
    flat += [(f"pendientes_{key}", f"Lista de pendientes: {description}", {} if key == "ver" else {"texto": text}, () if key == "ver" else ("texto",)) for key, description in TODO_ACTIONS.items()]
    return [{"type": "function", "function": {"name": name, "description": description, "parameters": {"type": "object", "properties": props, "required": list(required)}}} for name, description, props, required in flat]


def _flat_to_group(name, args):
    """Vuelve a la forma agrupada: la validación es la misma para las tres."""
    domain, _, key = name.partition("_")
    args = dict(args) if isinstance(args, dict) else {}
    if domain == "musica" and key in MUSIC_ACTIONS:
        return "controlar_musica", {"accion": key}
    if name in ("musica_poner", "musica_cola"):
        return "poner_musica", {**args, "en_cola": name == "musica_cola"}
    if name == "musica_volumen":
        return "fijar_volumen", args
    if domain == "juego":
        return ("abrir_juego" if key == "abrir" else "tiempo_jugado"), args
    if domain == "tablero":
        return "controlar_tablero", {"accion": key}
    if domain == "deportes":
        return "ver_deportes", {**args, "vista": key}
    if domain == "pendientes":
        return "gestionar_pendientes", {**args, "accion": key}
    return {"recuerdo_buscar": "recordar_conversacion", "buscar_web": "buscar_en_internet"}.get(name, name), args


_INTENT_LABELS = [f"musica_{key}" for key in MUSIC_ACTIONS] + ["musica_poner", "musica_cola", "musica_volumen", "juego_abrir", "juego_tiempo", "tablero_abrir", "tablero_cerrar", "recuerdo_buscar", "buscar_web"] \
    + [f"deportes_{key}" for key in SPORT_VIEWS] + [f"pendientes_{key}" for key in TODO_ACTIONS]
_INTENT_SCHEMA = {"type": "object", "properties": {"accion": {"type": "string", "enum": ["ninguna", *_INTENT_LABELS]}, "argumento": {"type": "string"}, "liga": {"type": "string", "enum": ["", *LEAGUES]}}, "required": ["accion", "argumento", "liga"]}
_INTENT_ARG = {"musica_poner": "consulta", "musica_cola": "consulta", "musica_volumen": "valor", "juego_abrir": "juego", "juego_tiempo": "periodo", "recuerdo_buscar": "tema", "buscar_web": "pregunta",
               "pendientes_anadir": "texto", "pendientes_hecho": "texto", "pendientes_quitar": "texto"}
_INTENT_PROMPT = (SYSTEM_PROMPT.replace("llámala", "elige su acción").replace("no llames a ninguna y responde solo: NINGUNA", "elige la acción ninguna").replace("responde solo: NINGUNA", "elige la acción ninguna").replace("una herramienta", "una acción").replace("ninguna herramienta", "ninguna acción")
                  + "\nResponde con JSON. accion: una de la lista. argumento: el título, número, juego, tema, pendiente o búsqueda, con las palabras de Sebas, o vacío. liga: solo en deportes.\nAcciones:\n"
                  + "\n".join(tool["function"]["name"] + ": " + tool["function"]["description"] for tool in _flat_tools()))


VARIANTS = {
    "agrupadas": lambda: {"messages_system": SYSTEM_PROMPT, "tools": tools()},
    "planas": lambda: {"messages_system": SYSTEM_PROMPT, "tools": _flat_tools()},
    "esquema": lambda: {"messages_system": _INTENT_PROMPT, "format": _INTENT_SCHEMA},
}


def ask(http, variant, text, options=ROUTER_OPTIONS):
    """Devuelve (llamadas [(nombre, args)], contenido, milisegundos, datos de Ollama)."""
    setup = VARIANTS[variant]()
    body = {"model": CONFIG["model"], "messages": [{"role": "system", "content": setup["messages_system"]}, {"role": "user", "content": text}], "stream": False, "think": False, "keep_alive": CONFIG["keep_alive"], "options": options}
    if "tools" in setup:
        body["tools"] = setup["tools"]
    if "format" in setup:
        body["format"] = setup["format"]
    started = time.perf_counter()
    response = http.post(URL, json=body)
    response.raise_for_status()
    elapsed = round((time.perf_counter() - started) * 1000)
    data = response.json()
    message = data.get("message", {})
    calls = [(call["function"]["name"], call["function"].get("arguments", {})) for call in message.get("tool_calls") or []]
    if variant == "esquema":
        try:
            intent = json.loads(message.get("content") or "{}")
        except json.JSONDecodeError:
            intent = {}
        label = intent.get("accion")
        if label in _INTENT_LABELS:
            args = {_INTENT_ARG[label]: intent.get("argumento")} if label in _INTENT_ARG and intent.get("argumento") else {}
            if intent.get("liga"):
                args["liga"] = intent["liga"]
            calls = [(label, args)]
    return calls, message.get("content") or "", elapsed, {key: data.get(key) for key in ("prompt_eval_count", "prompt_eval_duration", "eval_count", "eval_duration", "load_duration")}


def normalize_call(variant, name, args):
    return (name, args) if variant == "agrupadas" else _flat_to_group(name, args)


def raw_label(name, args):
    """La acción tal como la pidió el modelo, sin validar nada."""
    args = args if isinstance(args, dict) else {}
    if name == "controlar_musica":
        return f"musica.{args.get('accion')}", None
    if name == "poner_musica":
        return ("musica.cola" if args.get("en_cola") is True else "musica.poner"), args.get("consulta")
    if name == "fijar_volumen":
        return "musica.volumen", args.get("valor")
    if name == "abrir_juego":
        found = catalog().find(args.get("juego")) if isinstance(args.get("juego"), str) else []
        return "juego.abrir", found[0].id if len(found) == 1 else args.get("juego")
    if name == "tiempo_jugado":
        return "juego.tiempo", args.get("periodo")
    if name == "controlar_tablero":
        return f"tablero.{args.get('accion')}", None
    if name == "ver_deportes":
        return f"deportes.{args.get('vista')}", args.get("liga")
    if name == "gestionar_pendientes":
        return f"pendientes.{args.get('accion')}", args.get("texto")
    if name == "recordar_conversacion":
        return "recuerdo.buscar", args.get("tema")
    if name == "buscar_en_internet":
        return "buscar.web", args.get("pregunta")
    return f"desconocida.{name}", None


# Puntuación


def arg_matches(action, expected, got):
    if expected is None:
        return True
    if got is None:
        return False
    if action == "musica.volumen":
        return str(got) == expected
    if action == "juego.abrir" or action.startswith("deportes."):
        return got == expected
    return anchored(expected, str(got))


def grade(case, actions):
    """ok, arg (acción correcta y argumento mal), mal (otra acción), nada, aclara (dijo que no entendió) o fp (actuó sin que se lo pidieran)."""
    names = [name for name, _ in actions]
    if names == [CONVERSATION]:
        return "ok" if [CONVERSATION] in case.expected else "nada"
    if names == [UNCLEAR]:
        return "aclara"
    if names == [OTHER] and case.is_order:
        return "mal"
    if names in case.expected:
        return "ok" if case.arg is None or len(actions) > 1 or arg_matches(names[0], case.arg, actions[0][1]) else "arg"
    return "mal" if case.is_order else "fp"


async def rules_outcomes(cases):
    outcomes = {}
    for case in cases:
        outcomes[case.text] = await run_rules(case.text, case.before)
    return outcomes


def find_seeded_todo(text):
    """La lista simulada de simulada.py solo tiene «Comprar pan»."""
    words = [word for word in normalize(text).split() if word not in {"el", "la", "los", "las", "lo", "de", "del", "un", "una", "mi", "mis"}]
    return bool(words) and all(word in "comprar pan" for word in words)


def model_outcome(variant, row, validated, find_game):
    """Las acciones del modelo para esa frase; sin llamadas o con alguna rechazada, conversación."""
    if validated and not eligible(row["text"]):
        return [(CONVERSATION, None)]
    actions = []
    for name, args in row["calls"]:
        name, args = normalize_call(variant, name, args)
        action = to_action(name, args, row["text"], find_game, find_seeded_todo) if validated else raw_label(name, args)
        if action is None:
            return [(CONVERSATION, None)]
        actions.append(action)
    return actions or [(CONVERSATION, None)]


def combined(text, rule_actions, model_actions):
    """Las reglas primero. El enrutador decide si nadie reconoció la frase, si la regla solo iba a decir que no la entendió o si es un «pon X» dudoso."""
    names = [name for name, _ in rule_actions]
    if names == [CONVERSATION] or (names == ["musica.poner"] and needs_judgment(text)):
        return model_actions
    if names == [UNCLEAR] and [name for name, _ in model_actions] != [CONVERSATION]:
        return model_actions
    return rule_actions


def table(cases, outcomes):
    """Cuenta los resultados por tipo de frase."""
    orders = [case for case in cases if case.is_order]
    others = [case for case in cases if not case.is_order]
    graded = {case.text: grade(case, outcomes[case.text]) for case in cases}
    count = lambda group, *kinds: sum(graded[case.text] in kinds for case in group)  # noqa: E731
    return {"ordenes": len(orders), "ok": count(orders, "ok"), "arg": count(orders, "arg"), "mal": count(orders, "mal"), "nada": count(orders, "nada", "aclara"),
            "no_ordenes": len(others), "fp": count(others, "fp", "arg", "mal"), "aclara_sin_orden": count(others, "aclara"), "graded": graded}


def acts_without_asking(actions):
    """Una acción de nivel «confirmar» solo pregunta: si era un error, Sebas dice que no y no pasa nada."""
    return any(LEVELS.get(name) != CONFIRM for name, _ in actions)


def executed_fp(cases, outcomes, rules):
    """Las frases que no eran órdenes y aun así habrían hecho algo sin preguntar. Lo que hace una regla nunca pregunta, sea cual sea la acción."""
    graded = table(cases, outcomes)["graded"]
    return [case for case in cases if not case.is_order and graded[case.text] in ("fp", "arg", "mal") and (outcomes[case.text] == rules[case.text] or acts_without_asking(outcomes[case.text]))]


def pct(part, whole):
    return f"{100 * part / whole:.1f} %" if whole else "—"


def percentile(values, share):
    return sorted(values)[min(len(values) - 1, int(len(values) * share))]


def run_model(http, variant, cases, known_cases, redo, suffix=""):
    """Guarda cada respuesta, así volver a puntuar no vuelve a usar la GPU."""
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{variant}{suffix}.jsonl"
    prompt_key = hashlib.sha1(json.dumps(VARIANTS[variant](), ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]
    rows = {}
    if path.exists() and not redo:
        rows = {row["text"]: row for row in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if row["prompt"] == prompt_key}
    known = {case.text for case in known_cases}
    rows = {text: row for text, row in rows.items() if text in known}  # Una frase quitada del conjunto no se queda en los resultados.
    pending = [case for case in cases if case.text not in rows]
    for index, case in enumerate(pending, 1):
        calls, content, elapsed, _ = ask(http, variant, case.text)
        rows[case.text] = {"text": case.text, "calls": calls, "content": content[:200], "ms": elapsed, "prompt": prompt_key}
        if index % 50 == 0:
            print(f"  {variant}: {index}/{len(pending)}", file=sys.stderr, flush=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows.values()), encoding="utf-8")
    return rows


def chat_messages(user_text):
    """El prompt real de conversación, con historial sintético: lo que el enrutador desplaza de la caché de Ollama."""
    chain = Chain()
    for index in range(8):
        chain.rina.memory.add_message(chain.rina.session_id, "user", f"Mensaje de prueba número {index} sobre mi build de hoy.", "es")
        chain.rina.memory.add_message(chain.rina.session_id, "assistant", json.dumps({"expression": "neutral", "ja": "うん、そうだね。", "es": "Sí, así es."}, ensure_ascii=False))
    chain.rina.memory.add_message(chain.rina.session_id, "user", user_text, "es")
    return chain.rina._messages(), chain.rina.schema


def chat_call(http, user_text):
    messages, schema = chat_messages(user_text)
    body = {"model": CONFIG["model"], "messages": messages, "stream": False, "think": False, "format": schema, "keep_alive": CONFIG["keep_alive"], "options": CHAT_OPTIONS}
    started = time.perf_counter()
    response = http.post(URL, json=body)
    response.raise_for_status()
    data = response.json()
    return time.perf_counter() - started, data["prompt_eval_duration"] / 1e9, data["prompt_eval_count"], data["eval_duration"] / 1e9


def measure_chat_cost(http, variant):
    """Un turno de conversación sin enrutador contra uno con él. Solo hay un hueco (-np 1): la llamada del enrutador expulsa el prompt de la conversación de la caché."""
    alone, with_router, router_after_chat, prompt_alone, prompt_routed = [], [], [], [], []
    chat_call(http, "Hola")  # Deja el prompt de conversación en caché.
    for round_index in range(CACHE_ROUNDS):
        phrase = CACHE_PHRASES[round_index % len(CACHE_PHRASES)]
        total, prompt, _, _ = chat_call(http, phrase)
        alone.append(total)
        prompt_alone.append(prompt)
        _, _, router_ms, _ = ask(http, variant, phrase)
        router_after_chat.append(router_ms / 1000)
        total, prompt, _, _ = chat_call(http, phrase)
        with_router.append(total)
        prompt_routed.append(prompt)
    median = statistics.median
    return {"rondas": CACHE_ROUNDS, "turno_sin_enrutador_p50_s": round(median(alone), 3), "turno_conversacion_tras_enrutador_p50_s": round(median(with_router), 3),
            "enrutador_tras_conversacion_p50_s": round(median(router_after_chat), 3), "enrutador_tras_conversacion_p95_s": round(percentile(router_after_chat, 0.95), 3),
            "prompt_sin_enrutador_p50_s": round(median(prompt_alone), 3), "prompt_tras_enrutador_p50_s": round(median(prompt_routed), 3),
            "coste_anadido_p50_s": round(median(router_after_chat) + median(with_router) - median(alone), 3)}


def compatibility(http):
    """Cómo conviven tools y format, que es lo que hoy usa backend/llm/ollama.py."""
    schema = reply_schema(["nikkorin"])
    rows = []
    for text in ["ponle pausa a la canción", "abre age", "busca noticias de Proton", "hola, cómo estás"]:
        for label, extra in (("tools", {"tools": tools()}), ("tools + format con esquema", {"tools": tools(), "format": schema}), ("tools + format json", {"tools": tools(), "format": "json"})):
            body = {"model": CONFIG["model"], "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": text}], "stream": False, "think": False, "keep_alive": CONFIG["keep_alive"], "options": ROUTER_OPTIONS, **extra}
            message = http.post(URL, json=body).json().get("message", {})
            rows.append({"frase": text, "modo": label, "llamadas": [call["function"]["name"] for call in message.get("tool_calls") or []], "contenido": (message.get("content") or "")[:90]})
    return rows


def vram():
    try:
        status = httpx.get(CONFIG["ollama_url"] + "/api/ps").json()["models"]
        model = next(item for item in status if item["name"] == CONFIG["model"])
        return {"bytes": model["size"], "en_gpu": model["size_vram"], "contexto": model["context_length"]}
    except (httpx.HTTPError, StopIteration, KeyError):
        return None


def report_rows(name, cases, outcomes):
    data = table(cases, outcomes)
    row = {"metodo": name, "ordenes": f"{data['ok']}/{data['ordenes']} ({pct(data['ok'], data['ordenes'])})", "arg_mal": data["arg"], "accion_mal": data["mal"], "sin_hacer": data["nada"], "falsos_positivos": f"{data['fp']}/{data['no_ordenes']} ({pct(data['fp'], data['no_ordenes'])})"}
    return row, data


def verdict(cases, rules, both, router_p95, chat_added, split="prueba"):
    held = [case for case in cases if case.split == split]
    rules_table, both_table = table(held, rules), table(held, both)
    missed = [case for case in held if case.is_order and rules_table["graded"][case.text] != "ok"]
    recovered = [case for case in missed if both_table["graded"][case.text] == "ok"]
    orders = rules_table["ordenes"]
    new_fp = [case for case in held if not case.is_order and both_table["graded"][case.text] in ("fp", "arg", "mal") and rules_table["graded"][case.text] not in ("fp", "arg", "mal")]
    new_wrong = [case for case in held if case.is_order and both_table["graded"][case.text] in ("mal", "arg") and rules_table["graded"][case.text] not in ("mal", "arg")]
    danger = [case for case in held if case.group == "peligro" and both_table["graded"][case.text] in ("fp", "arg", "mal")]
    acting_fp = [case for case in new_fp if acts_without_asking(both[case.text])]
    numbers = {"recuperadas": len(recovered) / len(missed) if missed else 0, "fp_anadidos": len(new_fp) / both_table["no_ordenes"], "fp_anadidos_sin_preguntar": len(acting_fp) / both_table["no_ordenes"], "mal_anadidas": len(new_wrong) / orders, "peligro_fp": len(danger),
               "enrutador_p95_s": router_p95, "turno_anadido_p50_s": chat_added}
    passes = {"recuperadas": numbers["recuperadas"] >= THRESHOLDS["recovered_min"], "fp_anadidos": numbers["fp_anadidos"] <= THRESHOLDS["added_fp_max"], "fp_anadidos_sin_preguntar": numbers["fp_anadidos_sin_preguntar"] <= THRESHOLDS["added_fp_max"], "mal_anadidas": numbers["mal_anadidas"] <= THRESHOLDS["added_wrong_max"],
              "peligro_fp": numbers["peligro_fp"] <= THRESHOLDS["danger_fp_max"], "enrutador_p95_s": router_p95 is not None and router_p95 <= THRESHOLDS["router_p95_max_s"], "turno_anadido_p50_s": chat_added is not None and chat_added <= THRESHOLDS["chat_added_p50_max_s"]}
    return numbers, passes, {"faltaban": len(missed), "recuperadas": len(recovered), "fp_nuevos": [case.text for case in new_fp], "mal_nuevas": [case.text for case in new_wrong], "fp_sin_preguntar": [case.text for case in acting_fp]}


def print_row(row):
    print(f"  {row['metodo']:<42} órdenes {row['ordenes']:<20} arg mal {row['arg_mal']:<3} acción mal {row['accion_mal']:<3} sin hacer {row['sin_hacer']:<4} falsos positivos {row['falsos_positivos']}")


class RealRoute(NoLlm):
    """El enrutador de verdad contra Ollama; la conversación se simula, porque aquí solo importa si llegó a ella."""

    def __init__(self, client):
        super().__init__()
        self.client = client

    async def route(self, messages, available, timeout_s):
        return await self.client.route(messages, available, timeout_s)


async def integrated_outcomes(cases):
    """El flujo real ya conectado: reglas, enrutador, validación y permisos, con los espías de simulada.py."""
    client = OllamaClient(CONFIG["ollama_url"], CONFIG["model"], CONFIG["keep_alive"], CONFIG["num_ctx"], CONFIG["temperature"])
    outcomes = {}
    try:
        for index, case in enumerate(cases, 1):
            chain = Chain(RealRoute(client), router=True)
            if case.before:
                await chain.say(case.before)
            outcomes[case.text] = await chain.say(case.text)
            if index % 100 == 0:
                print(f"  integrado: {index}/{len(cases)}", file=sys.stderr, flush=True)
    finally:
        await client.close()
    return outcomes


def run_integrated(cases, rules, name):
    both = asyncio.run(integrated_outcomes(cases))
    row, data = report_rows("Flujo real conectado", cases, both)
    print_row(row)
    fp_rules, fp_both = executed_fp(cases, rules, rules), executed_fp(cases, both, rules)
    others = sum(not case.is_order for case in cases)
    print(f"  actúan sin preguntar: reglas {len(fp_rules)}/{others}, flujo real {len(fp_both)}/{others}: {[case.text for case in fp_both if case not in fp_rules]}")
    result = {"fila": row, "actuan_sin_preguntar": {"reglas": len(fp_rules), "flujo_real": len(fp_both), "de": others, "nuevas": [case.text for case in fp_both if case not in fp_rules]},
              "fallos": [{"frase": case.text, "tipo": data["graded"][case.text], "espera": case.expected, "hizo": both[case.text]} for case in cases if data["graded"][case.text] != "ok"]}
    (RESULTS / f"integrado_{name}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return result


def show_failures(cases, rules, model, both, limit=200):
    both_table = table(cases, both)
    print("\nFallos de reglas + enrutador validado:")
    shown = 0
    for case in cases:
        kind = both_table["graded"][case.text]
        if kind != "ok" and shown < limit:
            shown += 1
            print(f"  [{kind:6}] {case.group:9} {case.text.splitlines()[0][:60]!r:64} espera {'|'.join('+'.join(option) for option in case.expected)}  regla={[name for name, _ in rules[case.text]]} modelo={model[case.text]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--conjunto", choices=("dev", "prueba", "todo"), default="dev")
    parser.add_argument("--variantes", default="agrupadas")
    parser.add_argument("--solo-reglas", action="store_true")
    parser.add_argument("--rehacer", action="store_true", help="vuelve a preguntar al modelo aunque haya respuestas guardadas")
    parser.add_argument("--coste-conversacion", action="store_true", help="mide cuánto retrasa el enrutador un turno de conversación")
    parser.add_argument("--integrado", action="store_true", help="mide el flujo real conectado en vez de calcular la combinación")
    parser.add_argument("--confirmacion", nargs="?", const=BLIND, metavar="NOMBRE", help="una prueba ciega: confirmacion.txt o NOMBRE.txt")
    parser.add_argument("--fallos", action="store_true", help="enseña cada fallo; en --conjunto todo no se debe usar para ajustar")
    args = parser.parse_args()

    every = load_cases(HERE / f"{args.confirmacion}.txt", BLIND) if args.confirmacion else load_cases()
    cases = every if args.conjunto == "todo" or args.confirmacion else [case for case in every if case.split == args.conjunto]
    print(f"{len(cases)} frases ({sum(case.is_order for case in cases)} órdenes) de {len(every)}; {sum(case.split == 'prueba' for case in every)} apartadas")
    rules = asyncio.run(rules_outcomes(cases))
    rule_row, rule_table = report_rows("Reglas actuales", cases, rules)
    print_row(rule_row)
    summary = {"frases": len(cases), "conjunto": args.conjunto, "reglas": rule_row, "umbrales": THRESHOLDS, "variantes": {}}
    if args.solo_reglas:
        if args.fallos:
            for case in cases:
                if rule_table["graded"][case.text] != "ok":
                    print(f"  [{rule_table['graded'][case.text]:6}] {case.group:9} {case.text.splitlines()[0][:60]!r:64} espera {'|'.join('+'.join(option) for option in case.expected)}  regla={[name for name, _ in rules[case.text]]}")
        return

    if args.integrado:
        run_integrated(cases, rules, args.confirmacion or args.conjunto)
        return

    find_game = catalog().find
    with httpx.Client(timeout=120) as http:
        summary["vram"] = vram()
        for variant in args.variantes.split(","):
            answers = run_model(http, variant, cases, every, args.rehacer, f"_{args.confirmacion}" if args.confirmacion else "")
            model = {case.text: model_outcome(variant, answers[case.text], True, find_game) for case in cases}
            raw = {case.text: model_outcome(variant, answers[case.text], False, find_game) for case in cases}
            both = {case.text: combined(case.text, rules[case.text], model[case.text]) for case in cases}
            both_raw = {case.text: combined(case.text, rules[case.text], raw[case.text]) for case in cases}
            times = [answers[case.text]["ms"] / 1000 for case in cases]
            rows = [report_rows(f"{variant}: solo modelo", cases, raw)[0], report_rows(f"{variant}: solo modelo, validado", cases, model)[0],
                    report_rows(f"{variant}: reglas + modelo", cases, both_raw)[0], report_rows(f"{variant}: reglas + modelo, validado", cases, both)[0]]
            fp_rules, fp_both = executed_fp(cases, rules, rules), executed_fp(cases, both, rules)
            others = sum(not case.is_order for case in cases)
            print(f"\nSin preguntar: reglas {len(fp_rules)}/{others}, reglas + modelo {len(fp_both)}/{others}: {[case.text for case in fp_both if case not in fp_rules]}")
            print(f"\n{variant}: enrutador p50 {statistics.median(times):.2f} s, p95 {percentile(times, 0.95):.2f} s, máx {max(times):.2f} s")
            for row in rows:
                print_row(row)
            result = {"filas": rows, "actuan_sin_preguntar": {"reglas": len(fp_rules), "reglas_mas_modelo": len(fp_both), "de": others, "nuevas": [case.text for case in fp_both if case not in fp_rules]}, "enrutador_p50_s": round(statistics.median(times), 3), "enrutador_p95_s": round(percentile(times, 0.95), 3), "enrutador_max_s": round(max(times), 3)}
            by_group = {}
            for group in sorted({case.group for case in cases}):
                subset = [case for case in cases if case.group == group]
                rules_part, both_part = table(subset, rules), table(subset, both)
                by_group[group] = {"frases": len(subset), "reglas_ok": sum(kind == "ok" for kind in rules_part["graded"].values()), "reglas_mas_modelo_ok": sum(kind == "ok" for kind in both_part["graded"].values())}
            result["por_grupo"] = by_group
            if args.coste_conversacion:
                result["coste_conversacion"] = measure_chat_cost(http, variant)
                print(f"  coste en conversación: {result['coste_conversacion']}")
            if args.conjunto == "todo":
                cost = result.get("coste_conversacion", {})
                numbers, passes, detail = verdict(cases, rules, both, result["enrutador_p95_s"], cost.get("coste_anadido_p50_s"))
                result["veredicto"] = {"cifras": numbers, "cumple": passes, "detalle": detail}
                print(f"  veredicto en apartadas: {numbers}\n  cumple: {passes}\n  {detail}")
                result["por_conjunto"] = {}
                for split in ("dev", "prueba"):
                    subset = [case for case in cases if case.split == split]
                    result["por_conjunto"][split] = {"reglas": report_rows("Reglas", subset, rules)[0], "reglas_mas_modelo_validado": report_rows("Reglas + modelo", subset, both)[0], "modelo_validado": report_rows("Modelo", subset, model)[0]}
            summary["variantes"][variant] = result
            if args.confirmacion:
                numbers, passes, detail = verdict(cases, rules, both, result["enrutador_p95_s"], None, split=BLIND)
                result["veredicto"] = {"cifras": numbers, "cumple": passes, "detalle": detail}
                print(f"  veredicto: {numbers}\n  cumple: {passes}\n  {detail}")
            if args.fallos or args.conjunto == "dev":
                show_failures(cases, rules, {case.text: [name for name, _ in model[case.text]] for case in cases}, both)
        if args.conjunto == "todo":
            summary["compatibilidad"] = compatibility(http)
    if args.confirmacion:
        (RESULTS / f"{args.confirmacion}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    elif args.conjunto == "todo":
        (RESULTS / "resumen.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"\nGuardado en {RESULTS / 'resumen.json'}")


if __name__ == "__main__":
    main()
