"""What the name of a video file and its folders say about the video.

The rules are the ones of TempestPlayer (Core/Library/VideoName.cpp and Core/Anime/AnimeMatch.cpp), so that both
programs recognise the same files. tests/test_videos.py contains the same examples.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PureWindowsPath

from tempesttrack.core.models import fold

_I = re.IGNORECASE
# Words that only releases of films and series use.
_SOURCE = r"blu-?ray|bd-?rip|br-?rip|web[- ]?dl|web-?rip|hdtv|dvd-?rip|hd-?rip|remux"
# Where the title ends and the technical details begin.
_TECHNICAL = re.compile(
    rf"(?<!\w)(?:{_SOURCE}|2160p|1440p|1080[pi]|720p|576p|480p|4k|uhd|x26[45]|h[ .]?26[45]|hevc|av1|xvid|divx|"
    r"(?:8|10)-?bit|hdr(?:10)?|aac|ac3|e-?ac-?3|flac|dts|ddp?\d|dual[- ]audio|multi[- ]subs?)(?!\w)", _I)
# Files that come with a film or series but are neither.
_EXTRA = re.compile(r"(?:^|[ -])(?:nc ?op|nc ?ed|creditless.*|trailer|teaser|sample|featurette|behind the scenes|pv) ?\d*[a-z]?$", _I)
_EDGES = re.compile(r"^[\s\-–.,:~]+|[\s\-–,:~]+$")
_BRACKETS = re.compile(r"\[[^\]]*\]|\{[^}]*\}")
_EMPTY = re.compile(r"\(\s*\)|\(\s*$")
_GROUP = re.compile(r"^\s*\[[^\]]*\][ ._]*")
_SEASON_FOLDER = re.compile(r"^(.*?)(?<!\w)(?:season|staffel|series|s) ?(\d{1,2})(?!\w)", _I)
_SPECIALS = re.compile(r"^(?:specials?|ovas?)$", _I)
_SEASON_END = re.compile(r"^(.+?)[ \-]+(?:(?:season|staffel|s) ?(\d{1,2})|(\d{1,2})(?:st|nd|rd|th) season)$", _I)
# These state the season and cannot mean much else.
_STATED = [re.compile(text, _I) for text in (
    r"^(?P<title>.*?)(?<!\w)s(?P<season>\d{1,2})[ .\-]*e(?P<episode>\d{1,4})(?:-?e(?P<last>\d{1,4})|-(?P<last2>\d{1,3})(?![\dp]))?"
    r"(?:v\d)?(?!\d)(?P<rest>.*)$",
    r"^(?P<title>.*?)(?<!\w)(?:season|staffel) ?(?P<season>\d{1,2})[ ,\-]*(?:episode|folge|ep) ?(?P<episode>\d{1,4})(?!\d)(?P<rest>.*)$",
    r"^(?P<title>.*?)(?<!\w)(?P<season>\d{1,2})x(?P<episode>\d{2,3})(?!\w)(?P<rest>.*)$")]
_WORD = re.compile(r"^(?P<title>.*?)(?<!\w)(?:(?:episode|folge|ep\.?) ?|e(?=\d\d))(?P<episode>\d{1,4}(?:\.\d)?)(?:v\d)?(?!\w)(?P<rest>.*)$", _I)
_DASHED = re.compile(r"^(?P<title>.+?) - (?P<episode>\d{2,4}(?:\.\d)?)(?:v\d)?(?P<rest>| - .*| \(.*)$", _I)
_ENDING = re.compile(r"^(?P<title>.+?) (?P<episode>\d{2,3}(?:\.\d)?)(?:v\d)?(?P<rest>)$", _I)
_LEADING = re.compile(r"^(?P<title>)(?P<episode>\d{1,3}(?:\.\d)?)(?:v\d)?(?P<rest>|[ .\-].*)$", _I)
_NUMBERED = re.compile(r"^(?P<title>.+?)(?: -)? (?P<episode>\d{1,3})(?P<rest>| - .*)$", _I)
_RELEASE_YEAR = re.compile(r"\((?:19|20)\d\d\)")
_FILM = re.compile(r"^(.+?) ?\(((?:19|20)\d\d)\)")
_BARE_FILM = re.compile(r"^(.+) ((?:19|20)\d\d)(?!\w)")
_SOURCE_WORD = re.compile(rf"(?<!\w)(?:{_SOURCE})(?!\w)", _I)
_FILM_FOLDER = re.compile(r"^(?:films?|movies?|filme|spielfilme)$", _I)


@dataclass
class VideoName:
    kind: str = "other"  # film, episode or other
    title: str = ""
    year: int | None = None
    season: int = 1  # 0 for specials
    season_stated: bool = False
    episode: float = 0  # there are episodes such as 12.5
    last: int = 0  # if the file has several episodes
    episode_title: str = ""


def title_key(title: str) -> str:
    """The same for spellings that differ only in case, spaces and punctuation."""
    return fold(title).replace(" ", "") or title


def _with_spaces(name: str) -> str:
    name = name.replace("_", " ")
    if name.count(".") > name.count(" "):
        name = name.replace(".", " ")
    return " ".join(name.split())


def _trimmed(text: str) -> str:
    return " ".join(_EDGES.sub("", text).split())


def _cleaned(text: str) -> str:
    """Without brackets and everything from the technical details on."""
    text = _BRACKETS.sub(" ", text)
    if technical := _TECHNICAL.search(text):
        text = text[:technical.start()]
    return _trimmed(_EMPTY.sub("", text))


def _season_folder(folder: str) -> tuple[int, str] | None:
    name = _with_spaces(folder)
    if _SPECIALS.match(name):
        return 0, ""
    found = _SEASON_FOLDER.match(name)
    return (int(found[2]), _cleaned(found[1])) if found else None


def _episode(name: str, from_group: bool, folder: tuple[int, str] | None, folder_title: str) -> VideoName | None:
    def use(found: re.Match[str]) -> VideoName:
        return VideoName("episode", _cleaned(found["title"]), episode=float(found["episode"]), episode_title=_cleaned(found["rest"]))

    for expression in _STATED:
        if found := expression.match(name):
            result = use(found)
            result.season, result.season_stated = int(found["season"]), True
            groups = found.groupdict()
            last = int(groups.get("last") or groups.get("last2") or 0)
            result.last = last if last > result.episode else 0
            return result

    plain = _cleaned(name)
    if _EXTRA.search(plain):
        return None
    found = _WORD.match(plain) or _DASHED.match(plain) or (folder and _LEADING.match(plain)) \
        or ((folder or from_group) and _ENDING.match(plain)) or None
    if not found:
        # "Show 2" alone could be a film, but not in a folder named "Show".
        found = _NUMBERED.match(plain)
        if not found or title_key(found["title"]) != title_key(folder_title):
            return None
    if re.fullmatch(r"(?:19|20)\d\d", found["episode"]):
        return None
    # "Saga Episode 4 (1977)" is a film.
    if not folder and _RELEASE_YEAR.search(found["rest"]):
        return None
    result = use(found)
    if season := _SEASON_END.match(result.title):  # "Show S2" or "Show 2nd Season"
        result.title, result.season, result.season_stated = _trimmed(season[1]), int(season[2] or season[3]), True
    return result


def _film(name: str, from_group: bool, folders: list[str]) -> VideoName | None:
    plain = _cleaned(name)
    if not plain or _EXTRA.search(plain):
        return None
    technical = bool(_TECHNICAL.search(name))
    if (found := _FILM.match(name)) and _cleaned(found[1]):
        return VideoName("film", _cleaned(found[1]), int(found[2]))
    if technical and (found := _BARE_FILM.match(plain)):
        return VideoName("film", _trimmed(found[1]), int(found[2]))
    if folders and (found := _FILM.match(_with_spaces(folders[-1]))):
        title = _cleaned(found[1])
        if title and title_key(plain).startswith(title_key(title)):
            return VideoName("film", title, int(found[2]))
    if any(_FILM_FOLDER.match(folder) for folder in folders) or _SOURCE_WORD.search(name) or (from_group and technical):
        return VideoName("film", plain)
    return None


def read_name(path: str) -> VideoName:
    """Read "Show.S01E02.Title.1080p.mkv", "[Group] Show - 02.mkv", "Show/Season 1/02 - Title.mkv" or "Film (1927).mkv".

    A name that could mean something else stays an "other" video.
    """
    place = PureWindowsPath(path)
    folders = [part for part in place.parts[:-1] if part != place.anchor]
    if not place.name:
        return VideoName()
    from_group = bool(_GROUP.match(place.stem))
    name = _with_spaces(_GROUP.sub("", place.stem))
    season = _season_folder(folders[-1]) if folders else None
    above = [_cleaned(_with_spaces(_GROUP.sub("", folder))) for folder in folders]
    result = _episode(name, from_group, season, above[-1] if above else "")
    if not result:
        return _film(name, from_group, folders) or VideoName()
    if season:
        if not result.season_stated:
            result.season, result.season_stated = season[0], True
        result.title = result.title or season[1]
        above.pop()
    if not result.title and above:
        result.title = above[-1]
    return result if result.title else VideoName()


_ROMAN = ("II", "III", "IV", "V", "VI", "VII", "VIII", "IX")
_YEAR = re.compile(r"\s*\(?((?:19|20)\d\d)\)?$")
_PART = re.compile(r"[\s:,-]+(?:part|cour)\s+(\d)(?:\s*[&+-]\s*\d)?$", _I)
_SEASON = re.compile(r"[\s:,-]+(?:season\s*(\d{1,2})|(\d{1,2})(?:st|nd|rd|th)\s+season|s(\d{1,2})|"
                     r"((?-i:II|III|IV|V|VI|VII|VIII|IX))|([2-9]))$", _I)


@dataclass(frozen=True)
class Title:
    """The ways to understand the title of an anime, where each season is a title of its own."""
    readings: tuple[tuple[str, int], ...]  # key and season. The first is the title as it is
    part: int = 1
    year: int | None = None


def read_title(text: str) -> Title:
    """Understands "Name 2nd Season Part 2", "Name II", "Name 2" and "Name (2019)"."""
    rest, number, part, year = text.strip(), 1, 1, None
    if (found := _YEAR.search(rest)) and found.start():
        year, rest = int(found[1]), rest[:found.start()]
    if (found := _PART.search(rest)) and found.start():
        part, rest = int(found[1]), rest[:found.start()]
    if (found := _SEASON.search(rest)) and found.start():
        value = next(group for group in found.groups() if group)
        number, rest = _ROMAN.index(value) + 2 if value in _ROMAN else int(value), rest[:found.start()]
    first = (title_key(text), 1)
    second = (title_key(rest), number)
    return Title((first, second) if second[0] != first[0] else (first,), part, year)
