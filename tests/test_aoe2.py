"""Pruebas de la sección de AoE2, con la API simulada y una carpeta de juego de mentira."""
import asyncio
import base64
import datetime
import json
import zlib
from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient

from core.aoe2 import Aoe2Director
from core.game_comments import valid_lines
from core.orchestrator import Orchestrator
from memory.store import MemoryStore
from test_backend import FakeLlm, FakeVoice, GOOD, collect
from tools.aoe2 import Aoe2Client, Aoe2Error, GameFiles, find_install, load_config, parse_map_id, parse_match, parse_races, parse_stats
from tools.media import MediaError, MediaStore

ME = 11921169
RIVAL = 42
ROOT = Path(__file__).resolve().parents[1]
ARABIA, NO_ICON, BLACK_FOREST = 10875, 1, 10878
NOW = datetime.datetime(2026, 11, 1, 12, 0).astimezone()
RACES = {"races": [{"id": 0, "name": "Armenians"}, {"id": 15, "name": "Franks"}, {"id": 21, "name": "Indians"}, {"id": 63, "name": "Danes"}]}
STATS = {
    "result": {"code": 0},
    "statGroups": [{"id": 1, "members": [{"profile_id": ME, "alias": "Pepe el Pollo", "country": "pe"}]}, {"id": 2, "members": [{"profile_id": ME}, {"profile_id": RIVAL}]}],
    "leaderboardStats": [
        {"statgroup_id": 1, "leaderboard_id": 4, "wins": 1246, "losses": 1189, "streak": -1, "rank": 29855, "rating": 1097, "highestrating": 1256, "lastmatchdate": 1793469635},
        {"statgroup_id": 1, "leaderboard_id": 3, "wins": 63, "losses": 58, "streak": 2, "rank": -1, "rating": 1094, "highestrating": 1161, "lastmatchdate": 1769994133},
        {"statgroup_id": 2, "leaderboard_id": 4, "wins": 1, "losses": 1, "streak": 1, "rank": 5, "rating": 999, "highestrating": 999, "lastmatchdate": 1},
    ],
}


def options_blob(map_id):
    """Con la misma forma que manda la API: el mapa va entre otras opciones."""
    pairs = b"".join(len(pair).to_bytes(4, "little") + pair for pair in (b"61:3", b"52:p/PKql1DlE==", f"10:{map_id}".encode(), b"58:10"))
    return base64.b64encode(zlib.compress(b'"' + base64.b64encode(b"K" + pairs) + b'"\0')).decode()


def raw_match(match_id, civ=15, won=1, kind=7, start=1793000000, old=1000, new=1016, map_id=ARABIA, map_name="Black_Forest.rms"):
    return {
        "id": match_id, "mapname": map_name, "options": options_blob(map_id), "matchtype_id": kind, "startgametime": start, "completiontime": start + 1500,
        "matchhistoryreportresults": [
            {"profile_id": ME, "resulttype": won, "teamid": 0, "civilization_id": civ},
            {"profile_id": RIVAL, "resulttype": 1 - won if won in (0, 1) else won, "teamid": 1, "civilization_id": 21},
        ],
        "matchhistorymember": [{"profile_id": ME, "oldrating": old, "newrating": new}, {"profile_id": RIVAL, "oldrating": 900, "newrating": 890}],
    }


def fake_api(matches, failing=False):
    calls = []

    def handler(request):
        calls.append(request.url)
        if failing:
            return httpx.Response(503)
        path = request.url.path.rsplit("/", 1)[1]
        if path == "getAvailableLeaderboards":
            return httpx.Response(200, json={"result": {"code": 0}, **RACES})
        if path == "getPersonalStat":
            return httpx.Response(200, json=STATS)
        return httpx.Response(200, json={"result": {"code": 0}, "matchHistoryStats": matches, "profiles": [{"profile_id": ME, "alias": "Pepe el Pollo"}, {"profile_id": RIVAL, "alias": "Rival"}]})

    return httpx.MockTransport(handler), calls


@pytest.fixture
def game(tmp_path):
    """Una instalación mínima de Steam con el juego dentro, con la forma real de sus archivos."""
    library = tmp_path / "biblioteca"
    (library / "steamapps").mkdir(parents=True)
    (library / "steamapps" / "appmanifest_813780.acf").write_text('"AppState"\n{\n\t"appid"\t"813780"\n\t"installdir"\t"AoE2DE"\n}\n', encoding="utf-8")
    resources = library / "steamapps" / "common" / "AoE2DE" / "resources"
    strings = resources / "mx" / "strings" / "key-value"
    strings.mkdir(parents=True)
    (strings / "key-value-strings-utf8.txt").write_text('// comentario\n10272 "Francos"\n10291 "Indostaníes"\n10875 "Arabia"\n', encoding="utf-8")
    dat = resources / "_common" / "dat"
    dat.mkdir(parents=True)
    (dat / "civilizations.json").write_text(json.dumps({"civilization_list": [
        {"internal_name": "Gaia", "name_string_id": 10102},
        {"internal_name": "Franks", "name_string_id": 10272, "tech_tree_image_path": "/resources/civ_techtree/menu_techtree_franks.png"},
        {"internal_name": "Indians", "name_string_id": 10291, "tech_tree_image_path": "/resources/civ_techtree/menu_techtree_indians.png"},
    ]}), encoding="utf-8")
    (dat / "maps.json").write_text(json.dumps({"map_list": [
        {"script_filename": "Arabia.rms", "name_string_id": 10875, "map_icon_filename": "rm_arabia"},
        {"script_filename": "Sin_Icono.rms", "name_string_id": 1, "map_icon_filename": "rm_nada"},
    ]}), encoding="utf-8")
    art = resources / "_common" / "wpfg" / "resources"
    (art / "mapicons").mkdir(parents=True)
    (art / "civ_techtree").mkdir()
    (art / "mapicons" / "rm_arabia.png").write_bytes(b"png mapa")
    (art / "civ_techtree" / "menu_techtree_franks.png").write_bytes(b"png logo")
    steam = tmp_path / "steam"
    (steam / "steamapps").mkdir(parents=True)
    (steam / "steamapps" / "libraryfolders.vdf").write_text(f'"libraryfolders"\n{{\n\t"0"\n\t{{\n\t\t"path"\t"/no/existe"\n\t}}\n\t"1"\n\t{{\n\t\t"path"\t"{library}"\n\t}}\n}}\n', encoding="utf-8")
    return find_install("813780", steam)


def director(tmp_path, matches=(), game=None, failing=False, clock=None):
    transport, calls = fake_api(list(matches), failing)
    memory = MemoryStore(tmp_path / "rina.db")
    media = MediaStore(tmp_path / "media", public_check=lambda host: True)
    aoe2 = Aoe2Director(memory, Aoe2Client(load_config(), transport=transport), GameFiles(game), media=media, seed=1, clock=clock or (lambda: NOW))
    return aoe2, calls


def run(coroutine):
    return asyncio.run(coroutine)


async def viewed(aoe2, mode=None):
    """La vista después de terminar la consulta que ella misma lanza."""
    aoe2.view(mode)
    await aoe2.task
    return aoe2.view(mode)


# Traducción de la API


def test_civilizations_use_the_api_table_with_its_gaps():
    races = parse_races(RACES)
    assert races[15] == "Franks" and races[63] == "Danes" and 1 not in races


def test_bad_race_table_is_a_controlled_error():
    with pytest.raises(Aoe2Error):
        parse_races({"races": [{"nombre": "x"}]})


def test_stats_ignore_team_groups():
    stats = parse_stats(STATS)
    assert stats["alias"] == "Pepe el Pollo"
    assert sorted((ladder["id"], ladder["rating"]) for ladder in stats["ladders"]) == [(3, 1094), (4, 1097)]


def test_match_translates_civ_result_and_rating():
    row = parse_match(raw_match(9), ME, parse_races(RACES), {RIVAL: "Rival"})
    assert (row["civ"], row["won"], row["old_rating"], row["new_rating"]) == ("Franks", 1, 1000, 1016)
    assert row["players"][1] == {"id": RIVAL, "alias": "Rival", "civ": "Indians", "team": 1, "won": 0}


def test_map_comes_from_the_options_and_not_from_mapname():
    row = parse_match(raw_match(9, map_id=BLACK_FOREST, map_name="fortified_clearing.rms"), ME, parse_races(RACES), {})
    assert row["map_id"] == BLACK_FOREST


@pytest.mark.parametrize("options", [None, "", "no es base64", base64.b64encode(b"no es zlib").decode(), base64.b64encode(zlib.compress(b'"AAAA"')).decode()])
def test_unreadable_options_leave_the_map_unknown(options):
    assert parse_map_id(options) is None
    assert parse_match({**raw_match(9), "options": options}, ME, parse_races(RACES), {})["map_id"] is None


def test_unknown_result_counts_as_neither_win_nor_loss():
    assert parse_match(raw_match(9, won=4), ME, parse_races(RACES), {})["won"] is None


def test_unknown_civ_keeps_its_number():
    assert parse_match(raw_match(9, civ=99), ME, parse_races(RACES), {})["civ"] == "#99"


def test_match_without_me_is_ignored():
    assert parse_match(raw_match(9), 1, parse_races(RACES), {}) is None


def test_changed_match_shape_is_a_controlled_error():
    with pytest.raises(Aoe2Error):
        parse_match({"matchhistoryreportresults": [{"profile_id": ME}]}, ME, parse_races(RACES), {})


# Archivos del juego


def test_find_install_skips_missing_libraries(game):
    assert game is not None and game.name == "AoE2DE"


def test_find_install_without_steam(tmp_path):
    assert find_install("813780", tmp_path / "nada") is None


def test_game_files_give_real_names_and_images(game):
    files = GameFiles(game)
    assert files.civ("Franks")["name"] == "Francos" and files.civ("Franks")["image"].name == "menu_techtree_franks.png"
    assert files.map(ARABIA)["name"] == "Arabia" and files.map(ARABIA)["image"].name == "rm_arabia.png"
    assert files.map(NO_ICON)["image"] is None
    assert files.map(999)["name"] == files.map(None)["name"] == "Mapa desconocido"


def test_without_the_game_civs_use_the_api_name_and_maps_have_none():
    files = GameFiles(None)
    assert files.civ("Franks") == {"name": "Franks", "image": None}
    assert files.map(ARABIA) == {"name": "Mapa desconocido", "image": None}


def test_media_serves_registered_local_png_only(tmp_path):
    image = tmp_path / "logo.png"
    image.write_bytes(b"png")
    media = MediaStore(tmp_path / "media")
    path = media.register_file(image)
    assert run(media.get(path.rsplit("/", 1)[1])) == (b"png", "image/png")
    assert media.register_file(tmp_path / "secreto.txt") is None
    image.unlink()
    with pytest.raises(MediaError):
        run(media.get(path.rsplit("/", 1)[1]))


# Sincronización


def test_sync_saves_without_duplicates(tmp_path):
    aoe2, _ = director(tmp_path, [raw_match(1), raw_match(2, won=0)])
    run(aoe2.sync())
    run(aoe2.sync())
    assert sorted(row["id"] for row in aoe2.memory.aoe2_matches()) == [1, 2]


def test_saved_matches_are_never_rewritten(tmp_path):
    memory = MemoryStore(tmp_path / "rina.db")
    row = parse_match(raw_match(1), ME, parse_races(RACES), {})
    assert memory.add_aoe2_matches([row]) == 1
    assert memory.add_aoe2_matches([{**row, "civ": "Otra"}]) == 0
    assert memory.aoe2_matches()[0]["civ"] == "Franks"


def test_saved_match_only_gets_its_missing_map(tmp_path):
    memory = MemoryStore(tmp_path / "rina.db")
    row = parse_match(raw_match(1), ME, parse_races(RACES), {})
    memory.add_aoe2_matches([{**row, "map_id": None}])
    assert memory.add_aoe2_matches([{**row, "civ": "Otra"}]) == 0
    assert (memory.aoe2_matches()[0]["map_id"], memory.aoe2_matches()[0]["civ"]) == (ARABIA, "Franks")
    memory.add_aoe2_matches([{**row, "map_id": BLACK_FOREST}])
    assert memory.aoe2_matches()[0]["map_id"] == ARABIA


def test_database_without_the_map_column_is_upgraded(tmp_path):
    path = tmp_path / "rina.db"
    memory = MemoryStore(path)
    memory.add_aoe2_matches([parse_match(raw_match(1), ME, parse_races(RACES), {})])
    memory.db.execute("ALTER TABLE aoe2_matches DROP COLUMN map_id")
    memory.db.commit()
    memory.db.close()
    assert MemoryStore(path).aoe2_matches()[0]["map_id"] is None


def test_failed_sync_keeps_what_was_saved(tmp_path):
    aoe2, _ = director(tmp_path, [raw_match(1)])
    run(aoe2.sync())
    aoe2.client = Aoe2Client(load_config(), transport=fake_api([], failing=True)[0])
    run(aoe2.sync())
    assert aoe2.failed and len(aoe2.memory.aoe2_matches()) == 1


def test_only_the_profile_number_reaches_the_api(tmp_path):
    aoe2, calls = director(tmp_path, [raw_match(1)])
    run(aoe2.sync())
    assert {call.host for call in calls} == {"aoe-api.worldsedgelink.com"}
    assert all(set(call.params) <= {"title", "profile_ids"} for call in calls)


def test_view_does_not_query_again_while_fresh(tmp_path):
    aoe2, calls = director(tmp_path, [raw_match(1)])

    async def scenario():
        await viewed(aoe2)
        before = len(calls)
        aoe2.view()
        return before, aoe2.task.done()

    before, done = run(scenario())
    assert done and len(calls) == before


def test_view_queries_again_when_stale(tmp_path):
    moments = [NOW]
    aoe2, calls = director(tmp_path, [raw_match(1)], clock=lambda: moments[0])

    async def scenario():
        await viewed(aoe2)
        before = len(calls)
        moments[0] = NOW + datetime.timedelta(seconds=aoe2.config["stale_seconds"] + 1)
        aoe2.view()
        await aoe2.task
        return before

    before = run(scenario())
    assert len(calls) > before


# Vista


def test_view_totals_by_civ_and_map(tmp_path, game):
    matches = [raw_match(1, start=100), raw_match(2, won=0, start=200), raw_match(3, civ=21, start=300), raw_match(4, map_id=NO_ICON, start=400)]
    aoe2, _ = director(tmp_path, matches, game)
    data = run(viewed(aoe2))
    assert [(civ["name"], civ["games"], civ["wins"], civ["losses"], civ["rate"]) for civ in data["civs"]] == [("Francos", 3, 2, 1, 67), ("Indostaníes", 1, 1, 0, 100)]
    assert data["civs"][0]["image"].startswith("/media/")
    assert data["civs"][1]["image"] is None
    assert [item["games"] for item in data["maps"]] == [3, 1]
    assert data["since"] == 100


def test_view_shows_the_map_played_and_groups_unknown_ones(tmp_path, game):
    aoe2, _ = director(tmp_path, [raw_match(1, map_id=ARABIA, map_name="fortified_clearing.rms", start=100), raw_match(2, map_id=999, start=200)], game)
    aoe2.memory.add_aoe2_matches([{**parse_match(raw_match(3, start=50), ME, parse_races(RACES), {}), "map_id": None}])
    data = run(viewed(aoe2))
    assert [match["map"]["name"] for match in data["matches"]] == ["Mapa desconocido", "Arabia", "Mapa desconocido"]
    assert [(item["name"], item["games"]) for item in data["maps"]] == [("Mapa desconocido", 2), ("Arabia", 1)]


def test_filters_separate_modes_and_custom_games(tmp_path):
    aoe2, _ = director(tmp_path, [raw_match(1, kind=6, start=1), raw_match(2, kind=7, start=2), raw_match(3, kind=0, start=3)])

    async def scenario():
        await viewed(aoe2)
        return [aoe2.view(mode)["count"] for mode in ("ranked", "solo", "team", "all", "inventado")]

    assert run(scenario()) == [2, 1, 1, 3, 2]


def test_custom_games_do_not_show_rating_change(tmp_path):
    aoe2, _ = director(tmp_path, [raw_match(1, kind=0, old=999, new=1030)])
    match = run(viewed(aoe2, "all"))["matches"][0]
    assert match["delta"] is None and match["rating"] is None and match["mode"] == "Personalizada"


def test_ladder_totals_come_from_the_game_and_series_from_saved_matches(tmp_path):
    aoe2, _ = director(tmp_path, [raw_match(1, kind=7, start=1, new=1010), raw_match(2, kind=9, start=2, new=1020), raw_match(3, kind=6, start=3, new=900)])
    ladders = {ladder["id"]: ladder for ladder in run(viewed(aoe2))["ladders"]}
    assert ladders[4]["wins"] == 1246 and ladders[4]["rate"] == 51
    assert [point["r"] for point in ladders[4]["series"]] == [1010, 1020]
    assert [point["r"] for point in ladders[3]["series"]] == [900]


def test_win_rate_ignores_matches_without_result(tmp_path):
    aoe2, _ = director(tmp_path, [raw_match(1, won=1), raw_match(2, won=4)])
    civ = run(viewed(aoe2))["civs"][0]
    assert (civ["games"], civ["wins"], civ["losses"], civ["rate"]) == (2, 1, 0, 100)


def test_view_lists_the_players_and_marks_me(tmp_path, game):
    aoe2, _ = director(tmp_path, [raw_match(1)], game)
    players = run(viewed(aoe2))["matches"][0]["players"]
    assert [(player["alias"], player["civ"]["name"], player["me"]) for player in players] == [("Pepe el Pollo", "Francos", True), ("Rival", "Indostaníes", False)]


def test_empty_view_without_client(tmp_path):
    assert Aoe2Director(MemoryStore(tmp_path / "rina.db"), seed=1).view() == {"available": False}


# Órdenes


@pytest.mark.parametrize("text,tab", [
    ("¿Cómo voy en Age?", "summary"), ("mis estadísticas de age of empires 2", "summary"), ("cuál es mi elo", "summary"), ("abre mis estadísticas de aoe2", "summary"),
    ("¿con qué civilización juego más?", "civs"), ("mis civilizaciones", "civs"), ("¿cuál es mi civilización favorita en aoe?", "civs"),
    ("mis mapas de age", "maps"), ("¿en qué mapa juego más?", "maps"),
    ("mis últimas partidas de age", "matches"), ("cómo me fue en mi última partida", "matches"),
])
def test_orders_open_their_tab(tmp_path, game, text, tab):
    aoe2, _ = director(tmp_path, [raw_match(1)], game)
    reply = run(aoe2.respond(text))
    assert reply["widget"] == {"type": "aoe2", "open": True, "title": "AoE2", "tab": tab}


@pytest.mark.parametrize("text", ["abre age", "abre age of empires", "mis estadísticas", "mis partidas", "cómo voy en el trabajo", "qué mapas hay en la ciudad", "cómo me va con el jefe", "hola rina"])
def test_other_phrases_are_not_mine(tmp_path, game, text):
    aoe2, calls = director(tmp_path, [raw_match(1)], game)
    assert run(aoe2.respond(text)) is None
    assert not calls


def test_civ_question_answers_with_real_numbers(tmp_path, game):
    aoe2, _ = director(tmp_path, [raw_match(1), raw_match(2, won=0), raw_match(3)], game)
    reply = run(aoe2.respond("¿cómo me va con los francos?"))
    assert reply["es"] == "Francos: 3 partidas guardadas, 2 victorias y 1 derrota, 67 % de victorias."
    assert run(aoe2.respond("cómo me va con franks"))["es"].startswith("Francos:")


def test_civ_never_played_says_so(tmp_path, game):
    aoe2, _ = director(tmp_path, [raw_match(1, civ=0)], game)
    assert run(aoe2.respond("cómo me va con los indostaníes"))["es"] == "No tengo partidas tuyas con Indostaníes."


def test_last_match_gives_the_result(tmp_path, game):
    aoe2, _ = director(tmp_path, [raw_match(1, start=1), raw_match(2, won=0, start=2, old=1114, new=1097)], game)
    reply = run(aoe2.respond("cómo me fue en mi última partida"))
    assert reply["es"] == "Perdiste (-17): Francos en Arabia, 2v2."
    assert reply["expression"] == "shun"


def test_no_invented_answer_without_data(tmp_path):
    aoe2, _ = director(tmp_path)
    assert run(aoe2.respond("cómo voy en age"))["es"] == "Aún no tengo partidas tuyas guardadas."


def test_failure_without_data_says_so(tmp_path):
    aoe2, _ = director(tmp_path, failing=True)
    assert run(aoe2.respond("cómo voy en age"))["es"] == "Perdón, no pude consultar tus partidas ahora."


def test_failure_with_saved_data_still_answers(tmp_path, game):
    moments = [NOW]
    aoe2, _ = director(tmp_path, [raw_match(1)], game, clock=lambda: moments[0])
    run(aoe2.sync())
    aoe2.client = Aoe2Client(load_config(), transport=fake_api([], failing=True)[0])
    moments[0] = NOW + datetime.timedelta(hours=1)
    assert "Francos" in run(aoe2.respond("con qué civilización juego más"))["es"]


def test_orchestrator_answers_without_the_model(tmp_path, game):
    aoe2, _ = director(tmp_path, [raw_match(1)], game)
    llm = FakeLlm(GOOD)
    orchestrator = Orchestrator(llm, FakeVoice(), aoe2.memory, 16, seed=1, aoe2=aoe2)
    events, _ = run(collect(orchestrator, "¿cómo voy en Age?"))
    assert any(event.get("widget", {}).get("type") == "aoe2" for event in events)
    assert llm.calls == 0


def test_lines_are_valid_and_voice_never_names_a_civ():
    bank = json.loads((ROOT / "persona" / "avisos_aoe2.json").read_text(encoding="utf-8"))
    for group in bank.values():
        lines = [{**line, "expression": group["expression"]} for line in group["lines"]]
        assert len(valid_lines(lines, {group["expression"]})) == len(lines)
        assert not any("{" in line["ja"] for line in lines)


def test_websocket_serves_the_section(monkeypatch, tmp_path):
    import main

    class NoClose(FakeLlm):
        async def close(self):
            pass

    aoe2, _ = director(tmp_path, [raw_match(1)])
    run(aoe2.sync())
    monkeypatch.setenv("RINA_TOKEN_FILE", str(tmp_path / "event.token"))
    monkeypatch.setattr(main, "build_orchestrator", lambda: Orchestrator(NoClose(GOOD), FakeVoice(), aoe2.memory, 16, seed=1, aoe2=aoe2))
    with TestClient(main.app) as client, client.websocket_connect("/ws", headers={"origin": "rina://app"}) as socket:
        socket.send_json({"type": "aoe2", "mode": "solo", "seq": 7})
        while (reply := socket.receive_json())["type"] != "memory_data":
            pass
    assert (reply["view"], reply["seq"], reply["data"]["mode"], reply["data"]["total"]) == ("aoe2", 7, "solo", 1)
