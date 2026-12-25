import hashlib
import struct
from datetime import datetime

import pytest

from chroniq.steam import LONG_ID, Account, Steam, read_names, read_values

ME = 1234
UNLOCKED = 1_790_000_000


def text(value):
    return value.encode() + b"\0"


def pack(values, key=text):
    """The opposite of read_values, for text, whole numbers and groups."""
    data = b""
    for name, value in values.items():
        if isinstance(value, dict):
            data += b"\0" + key(name) + pack(value, key)
        elif isinstance(value, str):
            data += b"\1" + key(name) + text(value)
        else:
            data += b"\2" + key(name) + struct.pack("<I", value)
    return data + b"\x08"


def achievement(name, desc="", **more):
    return {"name": name, "display": {"name": {"token": "T", "english": name}, "desc": desc, **more}}


def add_game(folder, game_id, achievements, data=0, times=None, name="Code name"):
    stats = folder / "appcache" / "stats"
    stats.mkdir(parents=True, exist_ok=True)
    bits = {str(bit): a for bit, a in enumerate(achievements)}
    details = {"gamename": name, "stats": {"1": {"type": "4", "bits": bits}, "2": {"type": "1"}}}
    (stats / f"UserGameStatsSchema_{game_id}.bin").write_bytes(pack({str(game_id): details}))
    done = {"crc": 1, "1": {"data": data, "AchievementTimes": times or {}}, "2": {"data": 7}}
    (stats / f"UserGameStats_{ME}_{game_id}.bin").write_bytes(pack({"cache": done}))


def names_file(games):
    """An appinfo file, laid out like Steam's."""
    keys = ["appinfo", "common", "name", "type"]
    entries, details = b"", b""
    for game_id, (name, kind) in games.items():
        values = {"appinfo": {"common": {"name": name, "type": kind}}}
        entries += struct.pack("<2I", game_id, len(details)).ljust(80, b"\0")
        details += b"#" * 20 + pack(values, lambda key: struct.pack("<I", keys.index(key)))
    listed = b"".join(text(key) for key in keys)
    sizes = len(games), len(entries), len(keys), len(listed), len(details)
    header = struct.pack("<9I", 0x0756442A, 1, 0, 256, *sizes) + b"\0" * 8
    return header + entries + listed + details


def test_reading_achievements(tmp_path):
    achievements = [
        achievement("First", "Start", icon="first.jpg"),
        achievement("Second", "Secret", hidden="1"),
        achievement("Third"),
    ]
    add_game(tmp_path, 10, achievements, data=0b101, times={"0": UNLOCKED})
    [game] = Steam(tmp_path).games(ME)
    first, second, third = game.achievements
    assert (game.name, game.unlocked, game.percent, game.status) == ("Code name", 2, 66, "started")
    assert (first.name, first.description, first.unlocked) == ("First", "Start", True)
    assert first.unlocked_at == game.last_unlocked == datetime.fromtimestamp(UNLOCKED)
    assert first.picture.name == hashlib.sha1(b"first.jpg").hexdigest()
    assert second.hidden and not second.unlocked
    assert third.unlocked and third.unlocked_at is None
    assert Steam(tmp_path).games(ME + 1) == []


def test_status_and_rounding(tmp_path):
    add_game(tmp_path, 10, [achievement("A")] * 3, data=0b111)
    add_game(tmp_path, 20, [achievement("A")] * 3)
    add_game(tmp_path, 30, [])  # has statistics but no achievements
    games = {game.id: (game.status, game.percent) for game in Steam(tmp_path).games(ME)}
    assert games == {10: ("completed", 100), 20: ("none", 0)}


def test_a_broken_file_does_not_hide_other_games(tmp_path):
    add_game(tmp_path, 10, [achievement("A")])
    add_game(tmp_path, 20, [achievement("A")])
    stats = tmp_path / "appcache" / "stats"
    (stats / f"UserGameStats_{ME}_20.bin").write_bytes(b"\0cache\0\x02da")
    (stats / f"UserGameStats_{ME}_30.bin").write_bytes(b"")  # no details of this one
    assert [game.id for game in Steam(tmp_path).games(ME)] == [10]


def test_changes_are_noticed(tmp_path):
    steam = Steam(tmp_path)
    add_game(tmp_path, 10, [achievement("A")])
    assert steam.games(ME)[0].unlocked == 0
    add_game(tmp_path, 10, [achievement("A")], data=1, times={"0": UNLOCKED})
    assert steam.games(ME)[0].unlocked == 1


def test_names_come_from_steam(tmp_path):
    for game_id in (10, 20, 30):
        add_game(tmp_path, game_id, [achievement("A")])
    info = tmp_path / "appcache" / "appinfo"
    info.mkdir()
    (info / "appinfo_00.vdf").write_bytes(names_file({10: ("Proper™", "Game"), 40: ("X", "Game")}))
    (info / "appinfo_01.vdf").write_bytes(names_file({20: ("Some Tool", "Application")}))
    (info / "appinfo_02.vdf").write_bytes(b"another format, from a newer Steam version")
    names = {game.id: game.name for game in Steam(tmp_path).games(ME)}
    assert names == {10: "Proper™", 30: "Code name"}


def test_an_unknown_names_file_is_ignored():
    assert read_names(b"", {1}) == {}
    assert read_names(b"?" * 100, {1}) == {}


def test_installed_games_know_their_folder(tmp_path):
    add_game(tmp_path, 10, [achievement("A")])
    apps = tmp_path / "steamapps"
    apps.mkdir()
    library = str(tmp_path).replace("\\", "\\\\")
    (apps / "libraryfolders.vdf").write_text(f'"path" "{library}"')
    (apps / "appmanifest_10.acf").write_text('"appid" "10"\n"name" "Portal"\n"installdir" "Portal"')
    [game] = Steam(tmp_path).games(ME)
    assert game.name == "Portal"
    assert game.folder.endswith(r"steamapps\common\portal")


def test_accounts_most_recent_first(tmp_path):
    (tmp_path / "config").mkdir()
    users = "".join(
        f'\t"{LONG_ID + number}"\n\t{{\n\t\t"AccountName"\t\t"login"\n'
        f'\t\t"PersonaName"\t\t"{name}"\n\t\t"Timestamp"\t\t"{when}"\n\t}}\n'
        for number, name, when in [(1, "Old", 5), (2, 'A } \\"B\\"', 9)]
    )
    (tmp_path / "config" / "loginusers.vdf").write_text(f'"users"\n{{\n{users}}}\n')
    assert Steam(tmp_path).accounts() == [Account(2, 'A } "B"'), Account(1, "Old")]
    assert Steam(tmp_path / "missing").accounts() == []


def test_unknown_values_are_refused():
    with pytest.raises(ValueError):
        read_values(b"\x63name\0")
