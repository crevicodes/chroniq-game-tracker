import json
import sqlite3
from datetime import datetime

import pytest

from chroniq import games
from chroniq.__main__ import mark_app
from chroniq.database import SCHEMA, Database, Session
from chroniq.games import GameLibrary
from chroniq.models import App

NOW = datetime(2026, 12, 25, 12, 0)
POE_FOLDER = r"d:\steam\steamapps\common\path of exile"
POE = App(POE_FOLDER, "Path of Exile", POE_FOLDER + r"\PathOfExileSteam.exe", is_game=True)
CHAT = App(r"c:\chat.exe", "Chat", r"C:\chat.exe")


@pytest.fixture
def database(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


def use(database, app, seconds):
    database.save([Session(app, NOW, NOW, seconds, seconds)])


def report(database):
    return {t.name: (t.open_seconds, t.is_game) for t in database.totals()}


def test_every_program_in_a_game_folder_is_that_game():
    def launcher():
        yield "D:/Games/Half-Life 2/", "Half-Life 2"

    library = GameLibrary(launchers=(launcher,))
    game = (r"d:\games\half-life 2", "Half-Life 2")
    assert library.find(r"D:\Games\Half-Life 2\hl2.exe") == game
    assert library.find(r"D:\Games\Half-Life 2\bin\crash.exe") == game
    assert library.find(r"D:\Games\Half-Life 2 Mods\tool.exe") is None
    assert library.find("protected.exe") is None


def test_a_broken_launcher_or_bad_folder_does_not_affect_others():
    def broken():
        raise ValueError("unexpected file")
        yield

    def bad():
        yield "", "Nameless"
        yield "D:\\", "Whole drive"

    def good():
        yield r"D:\Portal", "Portal"

    library = GameLibrary(launchers=(broken, bad, good))
    library.scan()
    assert library.games == {r"d:\portal": "Portal"}


def test_steam(tmp_path, monkeypatch):
    apps = tmp_path / "steamapps"
    apps.mkdir()
    path = str(tmp_path).replace("\\", "\\\\")
    (apps / "libraryfolders.vdf").write_text(f'"libraryfolders"\n{{\n "0"\n {{\n  "path"\t\t"{path}"\n }}\n}}')
    for app_id, name in [("238960", "Path of Exile"), ("228980", "Steamworks Common")]:
        (apps / f"appmanifest_{app_id}.acf").write_text(
            f'"AppState"\n{{\n\t"appid"\t\t"{app_id}"\n\t"name"\t\t"{name}"\n\t"installdir"\t\t"{name}"\n}}'
        )
    monkeypatch.setattr(games, "_read_value", lambda key, name: str(tmp_path))
    assert list(games.steam()) == [(str(apps / "common" / "Path of Exile"), "Path of Exile")]


def test_steam_unescapes_paths():
    assert games.steam_values('  "path"  "D:\\\\Steam Library"', "path") == ["D:\\Steam Library"]


def test_epic_skips_unreal_engine_and_broken_files(tmp_path, monkeypatch):
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path))
    folder = tmp_path / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"
    folder.mkdir(parents=True)
    game = {"DisplayName": "Hades", "InstallLocation": r"E:\Hades", "AppCategories": ["games"]}
    engine = {"DisplayName": "UE", "InstallLocation": r"E:\UE", "AppCategories": ["engines"]}
    (folder / "a.item").write_text(json.dumps(game))
    (folder / "b.item").write_text(json.dumps(engine))
    (folder / "c.item").write_text("{")
    assert list(games.epic()) == [(r"E:\Hades", "Hades")]


@pytest.mark.parametrize(
    "path, expected",
    [
        ("C:/Riot Games/League of Legends", r"C:\Riot Games\League of Legends"),
        ("C:/Riot Games/VALORANT/live", r"C:\Riot Games\VALORANT"),
        ("C:/Riot Games/Teamfight Tactics/Live", r"C:\Riot Games\Teamfight Tactics"),
        ("C:/Riot Games/Riot Client", None),
    ],
)
def test_riot(path, expected):
    assert games.riot_folder(f'a: 1\nproduct_install_full_path: "{path}"\nb: 2') == expected


def test_marking_moves_past_time_and_can_be_undone(database):
    use(database, POE, 60)
    use(database, CHAT, 30)
    assert report(database) == {"Path of Exile": (60, True), "Chat": (30, False)}
    assert mark_app(database, "chat", "game") == 0
    assert mark_app(database, "Path of Exile", "app") == 0
    use(database, CHAT, 30)  # playing on doesn't undo what you said
    assert report(database) == {"Path of Exile": (60, False), "Chat": (60, True)}
    assert mark_app(database, "chat", "auto") == 0
    assert report(database)["Chat"] == (60, False)


def test_marking_refuses_to_guess(database, capsys):
    use(database, CHAT, 30)
    use(database, App(r"c:\chatter.exe", "Chatter", ""), 30)
    use(database, App(r"c:\chatty.exe", "Chatty", ""), 30)
    assert mark_app(database, "chatt", "game") == 1
    assert "Chatty" in capsys.readouterr().out
    assert mark_app(database, "nothing", "game") == 1
    assert mark_app(database, "Chat", "game") == 0  # an exact name wins
    assert report(database)["Chatter"] == (30, False)


def test_a_database_from_the_first_version_keeps_its_time(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(SCHEMA)
    key = POE_FOLDER + r"\pathofexilesteam.exe"
    old.execute("INSERT INTO apps VALUES (1, ?, 'PathOfExileSteam', '')", (key,))
    old.execute("INSERT INTO sessions VALUES (1, 1, '2026-12-25', '', '', 52, 52)")
    old.commit()
    old.close()

    for _ in range(2):  # opening it again must not repeat the upgrade
        database = Database(path)
        database.close()
    database = Database(path)
    assert report(database) == {"PathOfExileSteam": (52, False)}
    use(database, POE, 60)
    assert report(database) == {"Path of Exile": (112, True)}
    database.close()
