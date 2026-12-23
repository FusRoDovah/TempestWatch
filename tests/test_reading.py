"""What TempestRead tells TempestWatch through files: followed titles that AniList does not know."""

import json

import pytest

from tempestwatch.core.errors import AppError
from tempestwatch.core.models import Meta, category_of
from tempestwatch.services.reading import Reading


@pytest.fixture
def reading(world, tmp_path):
    return Reading(world.db, world.library, tmp_path / "TempestRead")


def note(tmp_path, *titles, name="00000000000000000001-aa"):
    folder = tmp_path / "TempestRead" / "notes"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps({"format": 1, "from": "TempestRead", "titles": list(titles)}), encoding="utf-8")


def title(key="a" * 24, name="Storm Lord", kind="manhwa", chapter=12, **more):
    return {"key": key, "name": name, "kind": kind, "chapter": chapter, "genres": ["Action"], "website": "https://site.example/t",
            "cover_url": "https://site.example/c.jpg", "source": "Weeb Central", "following": True, **more}


def test_categories():
    assert category_of("manga", "NOVEL", "JP") == "lightnovel" and category_of("manga", "MANGA", "KR") == "manhwa"
    assert category_of("manga", None, "CN") == "manhua" and category_of("manga", "MANGA", "JP") == "manga"
    assert category_of("manga", "MANGA", "KR", "webtoon") == "webtoon" and category_of("anime", None, "KR") is None


def test_followed_titles_are_added_and_move_forward(world, reading, tmp_path):
    note(tmp_path, title(), title(key="b" * 24, name="Quiet Sea", kind="webtoon", chapter=0),
         title(key="c" * 24, name="Lantern", kind="lightnovel", chapter=3))
    assert reading.take_notes()
    cards = {card["name"]: card for card in world.library.cards("manga")}
    storm, sea, lantern = cards["Storm Lord"], cards["Quiet Sea"], cards["Lantern"]
    assert storm["category"] == "manhwa" and storm["progress"] == 12 and storm["status"] == "current" and storm["genres"] == ["Action"]
    assert sea["category"] == "webtoon" and sea["status"] == "planned" and sea["progress"] == 0
    assert lantern["category"] == "lightnovel" and lantern["format"] == "NOVEL"
    assert not list((tmp_path / "TempestRead" / "notes").iterdir())
    assert reading.state() == {"connected": True, "titles": 3}

    # Later notes: the same title, never backwards, and nothing for titles no longer followed.
    note(tmp_path, title(chapter=8), name="00000000000000000002-aa")
    note(tmp_path, title(chapter=20), title(key="d" * 24, name="Gone", following=False), name="00000000000000000003-aa")
    assert reading.take_notes()
    assert world.library.card(storm["id"])["progress"] == 20 and len(world.library.cards("manga")) == 3


def test_same_name_joins_and_bad_notes(world, reading, tmp_path):
    known, _ = world.library.add(Meta("manga", "anilist", "77", "Storm Lord", year=2020, country="KR"))
    (tmp_path / "TempestRead" / "notes").mkdir(parents=True)
    (tmp_path / "TempestRead" / "notes" / "0-broken.json").write_text("{not json", encoding="utf-8")
    note(tmp_path, title(chapter=5), {"key": "../../x", "name": "Bad"}, {"key": "e" * 24, "name": ""})
    assert reading.take_notes()
    assert [c["id"] for c in world.library.cards("manga")] == [known]
    assert world.library.card(known)["progress"] == 5
    assert not list((tmp_path / "TempestRead" / "notes").iterdir())


def test_category_can_be_chosen(world):
    manga, _ = world.library.add(Meta("manga", "anilist", "1", "Solo Story", year=2018, country="KR"))
    assert world.library.card(manga)["category"] == "manhwa"
    assert world.library.update(manga, {"edits": {"category": "webtoon"}})["category"] == "webtoon"
    assert world.library.update(manga, {"edits": {"category": None}})["category"] == "manhwa"
    anime, _ = world.library.add(world.anime())
    with pytest.raises(AppError):
        world.library.update(anime, {"edits": {"category": "manhwa"}})
    with pytest.raises(AppError):
        world.library.update(manga, {"edits": {"category": "novel"}})
    made, _ = world.library.add_manual("manga", {"name": "Hand Made", "category": "manhua"})
    assert world.library.card(made)["category"] == "manhua"
