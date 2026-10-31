"""Pruebas de la Etapa 5, con catálogo y procesos simulados. Ninguna abre un juego de verdad."""
import asyncio
import datetime
import json
import sqlite3

import pytest

from claude.cli import ClaudeError, build_command, clean_env
from core.game_comments import CommentBank, build_prompt, valid_lines
from core.games import GameDirector, load_config, period_range
from core.orchestrator import Orchestrator
from memory.store import MemoryStore
from test_backend import FakeLlm, FakeVoice, GOOD, collect
from core.persona import build_system_prompt, character_prompt
from tools.games import Catalog, Game, launch_command, launch_env, load_catalog, normalize, scan_running

EXPRESSIONS = {"neutral", "nikkorin", "wakuwaku", "thinking", "mun", "shun"}
AGE = Game("steam:813780", "Age of Empires II: Definitive Edition", ["age", "aoe2"])
BG3 = Game("steam:1086940", "Baldur's Gate 3", ["bg3"])
CK3 = Game("lutris:crusader-kings-iii", "Crusader Kings III", ["ck3"])
CIV6 = Game("steam:289070", "Sid Meier's Civilization VI")
CIV7 = Game("steam:1295660", "Sid Meier's Civilization VII")
T0 = datetime.datetime(2026, 10, 31, 18, 0, tzinfo=datetime.UTC)
GOOD_LINE = {"expression": "mun", "ja": "今日は、騎馬で行く？", "es": "¿Hoy vas con caballería?"}


def later(**kwargs):
    return T0 + datetime.timedelta(**kwargs)


class FakeClaude:
    def __init__(self, result=None, fail=False):
        self.result, self.fail, self.calls = result, fail, []

    async def structured(self, prompt, model, system_prompt, schema):
        self.calls.append((prompt, model, system_prompt))
        if self.fail:
            raise ClaudeError("sin red")
        return self.result


def full_bank():
    lines = [dict(GOOD_LINE, ja=f"今日は、騎馬で{i}回。") for i in range(5)]
    return {"open": lines, "close": [dict(line, ja=f"勝てた？その{i}。") for i, line in enumerate(lines)]}


def director(tmp_path, memory=None, games=(AGE, BG3, CK3), launcher=None, claude=None):
    memory = memory or MemoryStore(":memory:")
    opened = []
    bank = CommentBank(tmp_path / "bancos", claude, "sonnet", EXPRESSIONS, seed=1)
    result = GameDirector(memory, Catalog(list(games)), launcher or opened.append, bank, config=load_config(), system_prompt=lambda: "guía")
    result.notices = asyncio.Queue()
    result.opened = opened
    return result


def drain(games):
    items = []
    while not games.notices.empty():
        items.append(games.notices.get_nowait())
    return items


def kinds(items):
    return [("mode", item["game_mode"]) if "game_mode" in item else "say" for item in items]


# Catálogo

def test_catalogo_real_de_steam_y_lutris(tmp_path):
    lib = tmp_path / "steam" / "steamapps"
    other = tmp_path / "otra" / "steamapps"
    lib.mkdir(parents=True)
    other.mkdir(parents=True)
    (lib / "libraryfolders.vdf").write_text(
        f'"libraryfolders"\n{{ "0" {{ "path" "{tmp_path}/steam" }} "1" {{ "path" "{tmp_path}/otra" }} "2" {{ "path" "/no/montado" }} }}', encoding="utf-8")
    for folder, appid, name in ((lib, 813780, "Age of Empires II: Definitive Edition"), (lib, 1493710, "Proton Experimental"),
                                (lib, 1391110, "Steam Linux Runtime 2.0 (soldier)"), (other, 550, "Left 4 Dead 2")):
        (folder / f"appmanifest_{appid}.acf").write_text(f'"AppState"\n{{\n"appid" "{appid}"\n"name" "{name}"\n}}', encoding="utf-8")
    db_path = tmp_path / "pga.db"
    db = sqlite3.connect(db_path)
    db.execute("CREATE TABLE games (slug TEXT, name TEXT, runner TEXT, installed INTEGER)")
    db.executemany("INSERT INTO games VALUES (?,?,?,?)", [
        ("crusader-kings-iii", "Crusader Kings III", "wine", 1), ("nba-2k26", "NBA 2K26", "steam", 1),
        ("ea-app", "EA App", "wine", 1), ("viejo", "Viejo", "wine", 0),
    ])
    db.commit()
    db.close()
    catalog = load_catalog(load_config(), tmp_path / "steam", db_path)
    assert set(catalog.games) == {"steam:813780", "steam:550", "lutris:crusader-kings-iii"}
    assert "age" in catalog.games["steam:813780"].aliases


def test_catalogo_sin_steam_ni_lutris(tmp_path):
    assert not load_catalog(load_config(), tmp_path / "nada", tmp_path / "nada.db")


def test_normalizar():
    assert normalize("Baldur's Gate 3") == "baldurs gate 3" and normalize("Assassin’s Creed") == "assassins creed"
    assert normalize("¡Pokémon!") == "pokemon"


@pytest.mark.parametrize("target, expected", [
    ("age", [AGE]), ("AoE2", [AGE]), ("age of empires", [AGE]), ("baldur", [BG3]), ("BALDUR'S GATE 3", [BG3]),
    ("ck3", [CK3]), ("crusader", [CK3]), ("civ", [CIV6, CIV7]), ("Sid Meier's Civilization VII", [CIV7]), ("minecraft", []), ("", []),
])
def test_busqueda(target, expected):
    assert Catalog([AGE, BG3, CK3, CIV6, CIV7]).find(target) == expected


def test_lanzamiento_sin_shell_y_validado():
    assert launch_command(AGE)[1:] == ["steam://rungameid/813780"]
    assert launch_command(CK3)[1:] == ["lutris:rungame/crusader-kings-iii"]
    for bad in (Game("steam:1;rm -rf", "x"), Game("lutris:a b", "x"), Game("otro:1", "x")):
        with pytest.raises(ValueError):
            launch_command(bad)


def write_proc(proc, pid, raw):
    folder = proc / str(pid)
    folder.mkdir(parents=True)
    (folder / "cmdline").write_bytes(raw)


def test_deteccion_con_el_formato_real(tmp_path):
    proc = tmp_path / "proc"
    # Tal como aparece en gameprocess_log.txt de Steam.
    write_proc(proc, 10, b"/home/s/.local/share/Steam/ubuntu12_32/reaper\0SteamLaunch\0AppId=813780\0--\0/x/_v2-entry-point\0")
    write_proc(proc, 11, b"lutris-wrapper: Crusader Kings III\0")
    write_proc(proc, 12, b"/usr/bin/python3\0/usr/share/lutris/bin/lutris-wrapper\0x\0")
    write_proc(proc, 13, b"reaper\0SteamLaunch\0AppId=999\0--\0")
    write_proc(proc, 14, b"zsh\0-c\0grep SteamLaunch AppId=1086940\0")
    (proc / "self").mkdir()
    assert scan_running(Catalog([AGE, BG3, CK3]), proc) == {AGE.id, CK3.id}


def test_deteccion_lutris_sin_setproctitle(tmp_path):
    proc = tmp_path / "proc"
    write_proc(proc, 15, b"lutris-wrapper\0Crusader Kings III\0" + b"0\0")
    assert scan_running(Catalog([CK3]), proc) == {CK3.id}


# Abrir

@pytest.mark.parametrize("text", [
    "abre age", "Abre el age", "Rina, abre age.", "abre el juego age", "lanza aoe2", "inicia age, por favor",
    "por favor abre age", "quiero jugar age", "quiero jugar al age", "vamos a jugar age", "juguemos a age", "¡abre age!".lstrip("¡"),
])
def test_abrir_por_texto(tmp_path, text):
    games = director(tmp_path)
    reply = games.respond(text)
    assert games.opened == [AGE] and reply["expression"] == "wakuwaku" and "Age of Empires" in reply["es"]


@pytest.mark.parametrize("text", ["hola", "¿abre age?", "me gusta age", "quiero jugar algo tranquilo hoy", "¿cuánto cuesta el juego?", "abre"])
def test_no_abre_si_no_lo_pide(tmp_path, text):
    games = director(tmp_path)
    assert games.respond(text) is None and games.opened == []


def test_abrir_desconocido_no_finge(tmp_path):
    games = director(tmp_path)
    reply = games.respond("abre minecraft")
    assert games.opened == [] and "minecraft" in reply["es"] and "lista" in reply["es"]


def test_abrir_ambiguo_pregunta(tmp_path):
    games = director(tmp_path, games=(CIV6, CIV7))
    reply = games.respond("abre sid")
    assert games.opened == [] and "Civilization VI" in reply["es"] and "Civilization VII" in reply["es"]


def test_abrir_dos_veces_no_duplica(tmp_path):
    games = director(tmp_path)
    games.respond("abre age")
    assert "ya" in games.respond("abre age")["es"].lower() and len(games.opened) == 1
    games.tick({AGE.id}, T0)
    assert "ya" in games.respond("abre age")["es"].lower() and len(games.opened) == 1


def test_fallo_al_lanzar_se_dice_y_se_registra(tmp_path):
    def broken(_):
        raise FileNotFoundError("sin steam")

    memory = MemoryStore(":memory:")
    games = director(tmp_path, memory, launcher=broken)
    assert games.respond("abre age")["expression"] == "gaan" and not games.pending
    row = memory.db.execute("SELECT name, project, outcome FROM events WHERE kind = 'action'").fetchone()
    assert tuple(row) == ("open_game", AGE.name, "failed")


async def test_abrir_no_usa_el_modelo_y_queda_registrado(tmp_path):
    llm, memory = FakeLlm(GOOD), MemoryStore(":memory:")
    games = director(tmp_path, memory)
    events, audio = await collect(Orchestrator(llm, FakeVoice(), memory, 16, seed=1, games=games), "abre age")
    assert llm.calls == 0 and events[-1]["type"] == "reply" and audio and games.opened == [AGE]
    assert [m["role"] for m in memory.recent_messages(5)] == ["user", "assistant"]
    assert memory.db.execute("SELECT outcome FROM events WHERE kind = 'action'").fetchone()[0] == "ok"


# Sesiones

def test_partida_abierta_por_rina(tmp_path):
    memory = MemoryStore(":memory:")
    games = director(tmp_path, memory)
    games.respond("abre age")
    games.tick(set(), T0)
    assert drain(games) == [] and not games.active
    games.tick({AGE.id}, T0)
    assert kinds(drain(games)) == [("mode", True)] and games.active  # El comentario ya se dijo al abrir.
    games.tick({AGE.id}, later(hours=2, minutes=13))
    games.tick(set(), later(hours=2, minutes=13, seconds=5))
    assert drain(games) == [] and games.active  # Un fallo aislado de lectura no termina la partida.
    games.tick(set(), later(hours=2, minutes=13, seconds=10))
    items = drain(games)
    assert kinds(items) == [("mode", False), "say"] and not games.active
    assert "2 h 13 min" in items[1]["say"]["es"] and "2時間13分" in items[1]["say"]["ja"]
    row = memory.db.execute("SELECT outcome, duration_s, attrs FROM events WHERE kind = 'game'").fetchone()
    assert row["outcome"] == "ended" and row["duration_s"] == 2 * 3600 + 13 * 60
    assert json.loads(row["attrs"]) == {"game_id": AGE.id, "launched_by": "rina"}


def test_partida_abierta_desde_steam_tambien_cuenta(tmp_path):
    memory = MemoryStore(":memory:")
    games = director(tmp_path, memory)
    games.tick({BG3.id}, T0)
    items = drain(games)
    assert kinds(items) == ["say", ("mode", True)] and "Baldur" in items[0]["say"]["es"]
    assert json.loads(memory.db.execute("SELECT attrs FROM events").fetchone()[0])["launched_by"] == "external"


def test_retorno_enseguida_de_una_sesion_breve(tmp_path):
    games = director(tmp_path)
    games.tick({AGE.id}, T0)
    drain(games)
    games.tick({AGE.id}, later(seconds=30))
    games.tick(set(), later(seconds=35))
    games.tick(set(), later(seconds=40))
    say = drain(games)[1]["say"]
    assert say["expression"] == "bikkuri" and "30 s" in say["es"] and "30秒" in say["ja"]


def test_dos_juegos_a_la_vez(tmp_path):
    games = director(tmp_path)
    games.tick({AGE.id}, T0)
    games.tick({AGE.id, BG3.id}, later(minutes=5))
    assert kinds(drain(games)).count(("mode", True)) == 1
    games.tick({BG3.id}, later(minutes=10))
    games.tick({BG3.id}, later(minutes=11))
    assert kinds(drain(games)) == ["say"] and games.active
    games.tick(set(), later(minutes=12))
    games.tick(set(), later(minutes=13))
    assert kinds(drain(games)) == [("mode", False), "say"]


def test_reinicio_del_backend_continua_la_sesion(tmp_path, monkeypatch):
    # GameDirector cierra al iniciar las sesiones viejas según el reloj real, que T0 no controla.
    monkeypatch.setattr("core.games._utcnow", lambda: later(minutes=31))
    memory = MemoryStore(":memory:")
    games = director(tmp_path, memory)
    games.tick({AGE.id}, T0)
    games.tick({AGE.id}, later(minutes=30))
    second = GameDirector(memory, Catalog([AGE]), lambda _: None, games.bank, config=load_config())
    second.notices = asyncio.Queue()
    second.tick({AGE.id}, later(minutes=31))
    assert kinds(drain(second)) == [("mode", True)]  # Sin saludo repetido.
    second.tick({AGE.id}, later(minutes=60))
    second.tick(set(), later(minutes=61))
    second.tick(set(), later(minutes=62))
    assert "1 h" in drain(second)[1]["say"]["es"]
    assert memory.db.execute("SELECT count(*) FROM events WHERE kind = 'game'").fetchone()[0] == 1


def test_sesion_huerfana_se_cierra_al_arrancar():
    memory = MemoryStore(":memory:")
    old = datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=1)
    event = memory.open_game_session(AGE.id, AGE.name, old, "rina")
    memory.touch_game_session(event, old + datetime.timedelta(minutes=40))
    GameDirector(memory, Catalog([AGE]), lambda _: None, None, config=load_config())
    row = memory.db.execute("SELECT outcome, duration_s FROM events").fetchone()
    assert row["outcome"] == "ended" and row["duration_s"] == 2400


def test_rina_show_la_devuelve_durante_la_partida(tmp_path):
    games = director(tmp_path)
    games.tick({AGE.id}, T0)
    drain(games)
    games.dismiss()
    assert kinds(drain(games)) == [("mode", False)] and not games.active
    games.tick({AGE.id}, later(minutes=1))
    assert drain(games) == [] and not games.active  # No se vuelve a ocultar sola.
    games.tick(set(), later(minutes=2))
    games.tick(set(), later(minutes=3))
    assert kinds(drain(games)) == [("mode", False), "say"]


async def test_modelo_se_descarga_al_empezar(tmp_path):
    unloaded = []

    async def unload():
        unloaded.append(True)

    games = director(tmp_path)
    games.unload = unload
    games.tick({AGE.id}, T0)
    await asyncio.sleep(0)
    assert unloaded == [True]


async def test_comandos_no_hablan_durante_la_partida(tmp_path):
    memory = MemoryStore(":memory:")
    games = director(tmp_path, memory)
    orchestrator = Orchestrator(FakeLlm(GOOD), FakeVoice(), memory, 16, seed=1, games=games)
    games.tick({AGE.id}, T0)
    drain(games)
    assert orchestrator.record_command("make", 1, 90, "/tmp", "", "run") == "recorded"
    assert orchestrator.notices.empty()
    assert memory.db.execute("SELECT count(*) FROM events WHERE kind = 'command'").fetchone()[0] == 1


async def test_modo_juego_llega_al_cliente_y_no_caduca(tmp_path):
    games = director(tmp_path)
    orchestrator = Orchestrator(FakeLlm(GOOD), FakeVoice(), games.memory, 16, seed=1, games=games)
    sent = []

    async def send_json(event):
        sent.append(event)

    async def send_bytes(_):
        sent.append("audio")

    await orchestrator.deliver({"game_mode": True, "queued_at": -10**9}, send_json, send_bytes)
    assert sent == [{"type": "game_mode", "on": True}]
    await orchestrator.deliver({"say": GOOD_LINE, "queued_at": -10**9}, send_json, send_bytes)
    assert len(sent) == 1
    games.tick({AGE.id}, T0)
    item = orchestrator.notices.get_nowait()
    await orchestrator.deliver(item, send_json, send_bytes)
    assert sent[-1] == "audio" and sent[-2]["notice"] is True


# Tiempo jugado

def played(memory, game, day, seconds):
    start = datetime.datetime.combine(day, datetime.time(12), datetime.UTC)
    event = memory.open_game_session(game.id, game.name, start, "rina")
    memory.close_game_session(event, start + datetime.timedelta(seconds=seconds))


def seeded(tmp_path):
    memory = MemoryStore(":memory:")
    games = director(tmp_path, memory)
    today = datetime.datetime.now().date()
    played(memory, AGE, today, 7980)
    played(memory, BG3, today, 3600)
    played(memory, AGE, today - datetime.timedelta(days=1), 1800)
    return games


@pytest.mark.parametrize("text, ja, es", [
    ("¿Cuánto jugué ayer?", "昨日は、30分。", "Ayer: 30 min"),
    ("¿cuánto he jugado hoy?", "今日は、3時間13分。", "Hoy: 3 h 13 min"),
    ("¿Cuánto tiempo jugué a age hoy?", "今日は、2時間13分。", "2 h 13 min a Age of Empires"),
    ("¿Cuántas horas llevo jugando age en total?", "全部で、2時間43分。", "2 h 43 min a Age of Empires"),
    ("¿Cuánto jugué a bg3?", "全部で、1時間。", "1 h a Baldur"),
])
def test_tiempo_jugado_exacto(tmp_path, text, ja, es):
    reply = seeded(tmp_path).respond(text)
    assert reply["ja"] == ja and es in reply["es"]


def test_tiempo_jugado_sin_registro(tmp_path):
    reply = director(tmp_path).respond("¿Cuánto jugué a age ayer?")
    assert reply["ja"] == "記録に、ないよ。" and "Age of Empires" in reply["es"] and "ayer" in reply["es"]


def test_rango_de_periodos():
    day = datetime.date(2026, 10, 31)  # Sábado.
    assert period_range("ayer", day) == (datetime.date(2026, 10, 30),) * 2
    assert period_range("semana", day) == (datetime.date(2026, 10, 26), day)
    assert period_range("mes", day) == (datetime.date(2026, 10, 1), day)
    assert period_range("total", day) == (None, None)


# Banco de comentarios

def test_filtro_de_comentarios():
    lines = [
        GOOD_LINE,
        dict(GOOD_LINE, expression="otra"),
        dict(GOOD_LINE, ja="トルコで、いきます。"),
        dict(GOOD_LINE, ja="AoE2、やる？"),
        dict(GOOD_LINE, ja="璃奈ちゃんボード、むん。"),
        dict(GOOD_LINE, ja="あ" * 40),
        dict(GOOD_LINE, es="x" * 200),
        dict(GOOD_LINE, ja=""),
        {"expression": "mun", "ja": 3, "es": "x"},
        dict(GOOD_LINE, es="Bienvenida otra vez."),
    ]
    kept = valid_lines(lines, EXPRESSIONS)
    assert len(kept) == 2 and kept[1]["es"] == "Bienvenido otra vez."
    assert valid_lines(None, EXPRESSIONS) == []


async def test_banco_se_genera_y_rota_sin_repetir_tras_reiniciar(tmp_path):
    claude = FakeClaude(full_bank())
    games = director(tmp_path, claude=claude)
    await games.bank.ensure(AGE, "guía")
    prompt, model, system = claude.calls[0]
    assert AGE.name in prompt and model == "sonnet" and system == "guía"
    assert "Sebas" in prompt and "horas" not in prompt.lower()
    await games.bank.ensure(AGE, "guía")
    assert len(claude.calls) == 1
    first = [games.bank.next_comment(AGE, "open")["ja"] for _ in range(3)]
    fresh = CommentBank(tmp_path / "bancos", None, "", EXPRESSIONS)
    rest = [fresh.next_comment(AGE, "open")["ja"] for _ in range(2)]
    assert len(set(first + rest)) == 5
    assert fresh.next_comment(AGE, "open")["ja"] == first[0]


async def test_banco_fallido_usa_el_generico_y_no_rompe(tmp_path):
    games = director(tmp_path, claude=FakeClaude(fail=True))
    assert games.respond("abre age")["expression"] == "wakuwaku"
    await asyncio.gather(*games.background)
    assert not games.bank.has_bank(AGE)


async def test_banco_insuficiente_no_se_guarda(tmp_path):
    games = director(tmp_path, claude=FakeClaude({"open": [GOOD_LINE], "close": [GOOD_LINE]}))
    await games.bank.ensure(AGE, "guía")
    assert not games.bank.has_bank(AGE)


async def test_primera_vez_genera_en_segundo_plano_y_despues_lo_usa(tmp_path):
    games = director(tmp_path, claude=FakeClaude(full_bank()))
    games.respond("abre age")
    await asyncio.gather(*games.background)
    games.tick({AGE.id}, T0)
    drain(games)
    games.tick({AGE.id}, later(hours=1))
    games.tick(set(), later(hours=1, seconds=5))
    games.tick(set(), later(hours=1, seconds=10))
    say = drain(games)
    assert "その" in say[-1]["say"]["ja"]


def test_a_claude_no_salen_datos_de_sebas():
    guide = character_prompt()
    assert "天王寺璃奈" in guide
    for private in ("エアロスミス", "スチームの累計", "1937", "persas"):
        assert private not in guide
    assert "エアロスミス" in build_system_prompt()


def test_juego_no_hereda_el_entorno_del_backend():
    env = launch_env({"PATH": "/x/.venv/bin:/usr/bin", "VIRTUAL_ENV": "/x/.venv", "RINA_DATABASE": "a", "DISPLAY": ":0", "PYTHONPATH": "."})
    assert env == {"PATH": "/usr/bin", "DISPLAY": ":0"}


def test_prompt_de_banco_solo_lleva_el_juego():
    prompt = build_prompt("Age of Empires II", EXPRESSIONS)
    assert "Age of Empires II" in prompt and "mun" in prompt


def test_entorno_de_claude_limpio(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "clave")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "otra")
    monkeypatch.setenv("RINA_DATABASE", "x")
    monkeypatch.setenv("PATH", "/bin")
    env = clean_env()
    assert "ANTHROPIC_API_KEY" not in env and "ANTHROPIC_AUTH_TOKEN" not in env and "RINA_DATABASE" not in env and env["PATH"] == "/bin"


def test_claude_sin_herramientas():
    command = build_command("hola", "sonnet", "guía", {"type": "object"})
    assert command[command.index("--tools") + 1] == "" and "--no-session-persistence" in command and "--strict-mcp-config" in command


def test_textos_genericos_validos():
    calls = json.loads(open(__import__("pathlib").Path(__file__).parents[1] / "config" / "board_calls.json", encoding="utf-8").read())
    bank = json.load(open(__import__("pathlib").Path(__file__).parents[1] / "persona" / "avisos_juegos.json", encoding="utf-8"))
    for group in bank.values():
        assert group["expression"] in calls
