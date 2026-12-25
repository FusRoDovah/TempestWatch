import subprocess
import sys
import threading
import time

import pytest

from tempesttrack.core.errors import AppError
from tempesttrack.core.models import Meta
from tempesttrack.services import videos as module
from tempesttrack.services.backup import Backup
from tempesttrack.services.video_names import read_name, read_title, title_key
from tempesttrack.services.videos import Videos

# The same table as in TempestPlayer, so that both programs recognise the same files.
NAMES = {
    "D:/TV/The.Show.S01E02.The.Name.1080p.WEB-DL.x264-GRP.mkv": "The Show S1 E2 · The Name",
    "D:/TV/The Show - S01E02 - The Name.mkv": "The Show S1 E2 · The Name",
    "D:/TV/The Show - s1e2.mkv": "The Show S1 E2",
    "D:/TV/Show.S01E02-720p.mkv": "Show S1 E2",
    "D:/TV/Show.S01E01E02.mkv": "Show S1 E1-2",
    "D:/TV/Show.S01E01-E02.Pilot.mkv": "Show S1 E1-2 · Pilot",
    "D:/TV/Show.S01E01-02.mkv": "Show S1 E1-2",
    "D:/TV/Show (2010) S02E03.mkv": "Show (2010) S2 E3",
    "D:/TV/Show 3x07 Title.avi": "Show S3 E7 · Title",
    "D:/TV/Show Season 2 Episode 5.mp4": "Show S2 E5",
    "D:/TV/Trailer Park Boys S01E01.mkv": "Trailer Park Boys S1 E1",
    "D:/TV/Show/Season 1/02 - The Name.mkv": "Show S1 E2 · The Name",
    "D:/TV/Show/Season 1/02.mkv": "Show S1 E2",
    "D:/TV/Show/Season 01/Show 02 [1080p].mkv": "Show S1 E2",
    "D:/TV/Show/Staffel 2/Folge 3 - Der Name.mkv": "Show S2 E3 · Der Name",
    "D:/TV/Show/Specials/01 - Extra.mkv": "Show S0 E1 · Extra",
    "D:/TV/Show.S02.1080p.BluRay/S02E04.mkv": "Show S2 E4",
    "D:/TV/Show/S01E02.mkv": "Show S1 E2",
    "D:/TV/Show/Episode 4.mkv": "Show E4",
    "D:/TV/Show/Show - 4.mkv": "Show E4",
    "D:/TV/Show/Show 4.mkv": "Show E4",
    "D:/Anime/[Group] That Time I Got Reincarnated - 13 [1080p][ABCD1234].mkv": "That Time I Got Reincarnated E13",
    "D:/Anime/[Group]_Show_-_12.5v2_[720p].mkv": "Show E12.5",
    "D:/Anime/[Group] Show S2 - 05 (1080p) [ABCD].mkv": "Show S2 E5",
    "D:/Anime/[Group] Show 2nd Season - 05.mkv": "Show S2 E5",
    "D:/Anime/[Group] Show 05 [1080p].mkv": "Show E5",
    "D:/Anime/[Group] Long Show - 1071 [1080p].mkv": "Long Show E1071",
    "D:/Anime/Show/Season 2/[Group] Show - 26 [1080p].mkv": "Show S2 E26",
    "D:/Anime/転生したら - 03.mkv": "転生したら E3",
    "D:/Anime/[Group] Show - NCOP1 [1080p].mkv": "",
    "D:/Metropolis (1927).mkv": "Metropolis (1927)",
    "D:/Metropolis (1927) [1080p] {edition}.mkv": "Metropolis (1927)",
    "D:/The.Big.Film.2010.Extended.1080p.BluRay.x264-GRP.mkv": "The Big Film (2010)",
    "D:/Future 2049 2017 1080p.mkv": "Future 2049 (2017)",
    "D:/2012.1080p.BluRay.mkv": "2012",
    "D:/Metropolis (1927)/metropolis-restored.mkv": "Metropolis (1927)",
    "D:/Saga Episode 4 A Film (1977).mkv": "Saga Episode 4 A Film (1977)",
    "D:/Movies/Sunrise.mkv": "Sunrise",
    "D:/Anime/[Group] Scarlet Bond [1080p].mkv": "Scarlet Bond",
    "D:/Movies/Sunrise Trailer.mkv": "",
    "D:/Videos/VID_20240105_123456.mp4": "",
    "D:/Videos/2024-01-05 12-30-44.mp4": "",
    "D:/Videos/Holiday 2019.mp4": "",
    "D:/Videos/Clip 1920x1080.mp4": "",
    "D:/Videos/Scarlet.Bond_1080p.MKV": "",
    "D:/Videos/Show 2.mkv": "",
    "D:/Course/01 - Introduction.mp4": "",
    "D:/S01E01.mkv": "",
    "": "",
}


def label(name):
    if name.kind == "film":
        return f"{name.title} ({name.year})" if name.year else name.title
    if name.kind == "other":
        return ""
    number = f"{name.episode:g}" + (f"-{name.last}" if name.last else "")
    return (f"{name.title} " + (f"S{name.season} " if name.season_stated else "") + f"E{number}"
            + (f" · {name.episode_title}" if name.episode_title else ""))


@pytest.mark.parametrize("path", NAMES)
def test_names(path):
    assert label(read_name(path)) == NAMES[path]


def test_titles():
    both = read_title("Name 2nd Season Part 2")
    assert both.readings[1] == ("name", 2) and both.part == 2
    assert read_title("Name II").readings[1] == ("name", 2) and read_title("Name Season 3").readings[1] == ("name", 3)
    assert read_title("Name (2019)").year == 2019
    assert title_key("The Show's End") == title_key("the shows.end") and title_key("!!!") == "!!!"


@pytest.fixture
def media(world, tmp_path):
    folder = tmp_path / "media"
    folder.mkdir()
    videos = Videos(world.db, world.library, tmp_path / "videos.json")
    videos.add_folder(str(folder))

    def make(*names):
        for name in names:
            file = folder / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"x" * (9 if "big" in name else 3))
        return videos.scan(threading.Event())
    return world, videos, folder, make


def test_finds_the_files_of_each_kind(media):
    world, videos, _, make = media
    anime, _ = world.library.add(world.anime("Frieren: Beyond Journey’s End", names=["Sousou no Frieren"]))
    second, _ = world.library.add(world.anime("Slime Season 2", units=24, external_id="2", format="TV"))
    world.library.add(world.anime("Slime Season 2 Part 2", units=12, external_id="3", format="TV"))
    show, _ = world.library.add(world.show())
    movie, _ = world.library.add(Meta("movie", "tmdb", "1", "Dune: Part Two", year=2024))
    world.library.add(Meta("movie", "tmdb", "2", "Dune", year=1984))
    assert make("[G] Sousou no Frieren - 01 [1080p].mkv", "[G] Sousou no Frieren - 02.mkv", "Slime/Season 2/[G] Slime - 05.mkv",
                "Severance.S02E01.1080p.mkv", "Severance/Season 1/03.mkv", "Dune Part Two (2024).mkv", "Dune (2021).mkv",
                "Holiday.mp4", "notes.txt")
    assert {ident: sorted(spots) for ident, spots in videos.playable().items()} == {anime: ["1", "2"], second: ["5"], show: ["1:3", "2:1"], movie: ["1"]}
    assert videos.state()["files"] == 8 and videos.state()["known"] == 7
    assert not videos.scan(threading.Event())  # nothing changed


def test_later_season_under_another_name_of_the_first(media):
    world, videos, _, make = media
    first, _ = world.library.add(world.anime("My Hero", names=["Boku no Hero"], format="TV"))
    second, _ = world.library.add(world.anime("My Hero Season 2", external_id="2", format="TV"))
    make("Boku no Hero S01E01.mkv", "Boku no Hero S02E01.mkv")
    assert videos.playable() == {first: ["1"], second: ["1"]}


def test_files_chosen_by_hand(media):
    world, videos, _, make = media
    title, _ = world.library.add(world.anime("Slime Season 3", units=24, format="TV"))
    make(*[f"Tensura - {n}.mkv" for n in range(40, 75)])
    assert videos.playable() == {}
    group = videos.details(title)["groups"][0]
    videos.link(title, group["id"], 48)  # 49 in the files is the first episode
    assert len(videos.playable()[title]) == 24
    found, number = videos._match()[title]["1"]
    assert found.files[number][1].endswith("Tensura - 49.mkv")
    data = Backup(world.db, world.library).export_json()
    assert b"video_links" in data and b"Tensura - 49" not in data
    videos.link(title, None)
    assert videos.playable() == {}
    videos.unlink(title)
    with pytest.raises(AppError):
        videos.link(title, "episode|1|nothing")


def test_changes_in_the_folder(media):
    world, videos, folder, make = media
    title, _ = world.library.add(world.anime("Show"))
    make("a/Show - 01.mkv", "big/Show - 01.mkv", "a/Show - 02.mkv")
    group, number = videos._match()[title]["1"]
    assert "big" in group.files[number][1]
    (folder / "a" / "Show - 02.mkv").unlink()
    assert videos.scan(threading.Event()) and videos.playable() == {title: ["1"]}
    folder.rename(folder.with_name("unplugged"))
    assert not videos.scan(threading.Event()) and videos.playable() == {title: ["1"]}
    with pytest.raises(AppError):
        videos.play(title, "1")
    videos.remove_folder(str(folder))
    assert videos.playable() == {} and videos.state()["files"] == 0


def test_playing(media, tmp_path, monkeypatch):
    world, videos, folder, make = media
    title, _ = world.library.add(world.anime("Show"))
    make("Show - 01.mkv")
    opened = []
    monkeypatch.setattr(module, "_open", lambda player, path: opened.append((player, path)))
    assert videos.play(title, "1") == "" and opened == [(None, str(folder / "Show - 01.mkv"))]
    with pytest.raises(AppError):
        videos.set_player(str(folder / "Show - 01.mkv"))
    program = tmp_path / "TempestPlayer.exe"
    program.write_bytes(b"")
    videos.set_player(str(program))
    assert videos.play(title, "1") == "TempestPlayer" and opened[-1][0] == str(program)
    with pytest.raises(AppError):
        videos.play(title, "2")
    again = Videos(world.db, world.library, tmp_path / "videos.json").state()
    assert again["player"]["name"] == "TempestPlayer" and len(again["folders"]) == 1
    program.unlink()
    with pytest.raises(AppError):
        videos.play(title, "1")


def test_a_name_with_spaces_arrives_in_one_piece(tmp_path, monkeypatch):
    """Starts a real program, which stands in for the player."""
    out, film = tmp_path / "out.txt", str(tmp_path / "It's a film & more (2020).mkv")
    script = tmp_path / "player.py"
    script.write_text(f"import sys; open({str(out)!r}, 'w', encoding='utf-8').write(sys.argv[1])", encoding="utf-8")
    real = subprocess.Popen
    monkeypatch.setattr(module.subprocess, "Popen", lambda command, **more: real([command[0], str(script), *command[1:]], **more))
    module._open(sys.executable, film)
    for _ in range(100):
        if out.exists() and out.read_text(encoding="utf-8"):
            break
        time.sleep(0.1)
    assert out.read_text(encoding="utf-8") == film
