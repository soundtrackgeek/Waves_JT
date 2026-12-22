"""My List: the pasted album list, read line by line and matched to TIDAL.

A line is ``Artist(s) - Album - Year``. ``VA`` stands for Various Artists.
The year may be missing, and an album title may hold " - " itself: the first
part is the artist, a trailing year is the year, and the rest is the title.

Matching never decides on one word alone. A candidate is judged on its title,
its artists (in any order: a list says "A & B" where TIDAL says "B & A") and
its year. A match is ``sure`` only when all of them agree; anything weaker
that is still plausible is returned as not sure, for the page to say so, and
anything below that is no match at all: "not found" is a better answer than a
wrong album.

Qt-free and network-free: the bridge (``waves.waves_ui.bridge_mylist``) does
the searching. Nothing here logs, the list is the user's.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher

from waves.matching import canon, is_various_artists

MAX_LINES = 500

_SEP_RE = re.compile(r"\s+[-\u2010-\u2015\u2212]+\s+")
_YEAR_PART_RE = re.compile(r"^[(\[]?((?:19|20)\d\d)[)\]]?$")
_YEAR_TAIL_RE = re.compile(r"\s*[(\[]((?:19|20)\d\d)[)\]]\s*$")
_BULLET_RE = re.compile(r"^[\s\u2022\u00b7*]+")
_ARTIST_SPLIT_RE = re.compile(r"\s*(?:[,;/&+]|\band\b|\bfeat\b\.?|\bft\b\.?|\bfeaturing\b)\s*", re.IGNORECASE)
_BRACKETS_RE = re.compile(r"\s*[(\[][^)\]]*[)\]]")
_WORD_RE = re.compile(r"[^\W_]+")

# What a soundtrack's or a reissue's title may carry in one catalog and not in
# the other. Never the whole difference between two albums.
_NOISE = frozenset([
    "a",
    "an",
    "the",
    "of",
    "from",
    "and",
    "original",
    "motion",
    "picture",
    "movie",
    "film",
    "films",
    "soundtrack",
    "soundtracks",
    "score",
    "ost",
    "music",
    "television",
    "tv",
    "series",
    "show",
    "netflix",
    "prime",
    "amazon",
    "hbo",
    "max",
    "apple",
    "disney",
    "hulu",
    "video",
    "limited",
    "edition",
    "version",
    "album",
    "selections",
])
# Words that name a different cut of the same album: a match across one of
# them is shown, but never called sure.
_EDITION = frozenset([
    "expanded",
    "deluxe",
    "remaster",
    "remastered",
    "anniversary",
    "live",
    "acoustic",
    "instrumental",
    "demo",
    "demos",
    "remix",
    "remixes",
    "remixed",
    "bonus",
    "complete",
    "karaoke",
    "mono",
    "stereo",
    "ep",
    "single",
])
_EDITION_FOLD = {"remastered": "remaster", "remixes": "remix", "remixed": "remix", "demos": "demo"}
_ROMAN = {"ii": "2", "iii": "3", "iv": "4", "vi": "6", "vii": "7", "viii": "8", "ix": "9"}
_WORD_FOLD = {"volume": "vol", "part": "pt"}
_UNITS = frozenset(["season", "vol", "pt", "disc", "disk", "cd", "chapter", "episode", "act", "book"])
_SEASON_RE = re.compile(r"^s(\d{1,2})$")


@dataclass(frozen=True)
class Entry:
    """One line of the list."""

    line: str
    artist: str
    title: str
    year: int = 0

    @property
    def key(self) -> str:
        """The same for two spellings of one line."""
        words = " ".join(_words(self.artist)), " ".join(_words(self.title))
        return "|".join((*words, str(self.year or ""))) if any(words) else self.line

    @property
    def various(self) -> bool:
        return is_various_artists(self.artist)


@dataclass(frozen=True)
class Candidate:
    """What matching needs to know about one TIDAL album."""

    title: str
    artists: tuple[str, ...]
    years: tuple[int, ...] = ()
    tracks: int = 0


@dataclass(frozen=True)
class Match:
    index: int
    sure: bool


def parse_line(line: str) -> Entry | None:
    """One line as an Entry; None for a blank one."""
    text = " ".join(_BULLET_RE.sub("", line or "").split())
    if not text:
        return None
    parts = [p.strip() for p in _SEP_RE.split(text) if p.strip()]
    year = 0
    # Never the only part, nor all that is left of a title: "Artist - 1989".
    if len(parts) > 2 and (m := _YEAR_PART_RE.match(parts[-1])):
        year = int(m.group(1))
        parts.pop()
    elif parts and (m := _YEAR_TAIL_RE.search(parts[-1])) and parts[-1][: m.start()].strip():
        year = int(m.group(1))
        parts[-1] = parts[-1][: m.start()].strip()
    if not parts:
        return None
    artist = parts[0] if len(parts) > 1 else ""
    title = " - ".join(parts[1:]) if len(parts) > 1 else parts[0]
    return Entry(text, artist, title, year)


def parse_list(text: str) -> list[Entry]:
    """Every distinct album of a pasted list, in its order."""
    out: list[Entry] = []
    seen: set[str] = set()
    for line in (text or "").splitlines():
        entry = parse_line(line)
        if entry is None:
            continue
        if entry.key in seen:
            continue
        seen.add(entry.key)
        out.append(entry)
        if len(out) >= MAX_LINES:
            break
    return out


def queries(entry: Entry) -> list[str]:
    """The searches to try for an entry, the most exact one first."""
    plain = " ".join(re.sub(r"[()\[\]]", " ", entry.title).replace(" - ", " ").split())
    base = " ".join(_BRACKETS_RE.sub(" ", entry.title).split()) or plain
    names = [] if entry.various else artist_names(entry.artist)
    first = names[0] if names else ""
    wanted = [f"{first} {plain}", f"{first} {base}", base] if first else [plain, base]
    out: list[str] = []
    for q in wanted:
        q = " ".join(q.split())
        if q and q.casefold() not in (o.casefold() for o in out):
            out.append(q)
    return out


def artist_names(credit: str) -> list[str]:
    """The people in one credit line."""
    return [n for n in (p.strip() for p in _ARTIST_SPLIT_RE.split(credit or "")) if n]


def _words(text: str) -> list[str]:
    folded = canon(text).casefold().replace("'", "")
    return _WORD_RE.findall(folded)


def _title_words(title: str) -> list[str]:
    out: list[str] = []
    for word in _words(title):
        if m := _SEASON_RE.match(word):
            out += ["season", str(int(m.group(1)))]
            continue
        word = _ROMAN.get(word, _WORD_FOLD.get(word, word))
        out.append(str(int(word)) if word.isdecimal() and word.isascii() else word)
    return out


def _numbers(words: list[str]) -> dict[str, list[str]]:
    """The numbers in a title by the word they count ("season", "vol", or ""
    for a bare one). A year is not a number of that kind ("2026 Remaster")."""
    out: dict[str, list[str]] = {}
    for before, word in zip(["", *words], words, strict=False):
        if word.isdecimal() and len(word) != 4:
            out.setdefault(before if before in _UNITS else "", []).append(word)
    return out


def _title_score(want: str, have: str) -> tuple[float, bool]:
    """How alike two titles are (0 to 1), and whether they name one album."""
    a, b = _title_words(want), _title_words(have)
    editions_a = {_EDITION_FOLD.get(w, w) for w in a if w in _EDITION}
    editions_b = {_EDITION_FOLD.get(w, w) for w in b if w in _EDITION}

    def core(words: list[str]) -> list[str]:
        return [w for w in words if w not in _NOISE and w not in _EDITION] or words

    ca, cb = core(a), core(b)
    if not ca or not cb:
        return (1.0, True) if canon(want).strip().casefold() == canon(have).strip().casefold() else (0.0, False)
    # Season 3 is not season 2, and Rocky is not Rocky II.
    na, nb = _numbers(ca), _numbers(cb)
    if any(na.get(unit) != nb.get(unit) for unit in ({""} | (na.keys() & nb.keys())) if unit in na or unit in nb):
        return 0.0, False
    if ca == cb:
        return (1.0, True) if editions_a == editions_b else (0.9, False)
    if na != nb:
        # One side names a season or a volume and the other does not.
        plain = [[w for w in words if w not in _UNITS and not w.isdecimal()] for words in (ca, cb)]
        return (0.65, False) if plain[0] == plain[1] else (0.0, False)
    sa, sb = set(ca), set(cb)
    share = len(sa & sb) / len(sa | sb)
    alike = SequenceMatcher(None, " ".join(ca), " ".join(cb)).ratio()
    if alike >= 0.93:  # a typo, or "Color" for "Colour"
        return (0.95, True) if editions_a == editions_b else (0.85, False)
    # One title inside the other ("Rivalerne" in "Rivalerne: Songs from ..."),
    # when the shorter one opens the longer.
    short, long_ = sorted((ca, cb), key=len)
    if long_[: len(short)] == short:
        return 0.75, False
    return (max(share, alike) * 0.9 if share >= 0.5 else 0.0), False


def _same_name(a: str, b: str) -> bool:
    wa, wb = _words(a), _words(b)
    if wa[:1] == ["the"] and len(wa) > 1:
        wa = wa[1:]
    if wb[:1] == ["the"] and len(wb) > 1:
        wb = wb[1:]
    if not wa or not wb:
        return a.strip().casefold() == b.strip().casefold() != ""
    if sorted(wa) == sorted(wb):  # family name first, too
        return True
    return SequenceMatcher(None, " ".join(wa), " ".join(wb)).ratio() >= 0.88


def _artist_score(entry: Entry, have: Iterable[str]) -> float:
    """The share of the line's artists TIDAL credits (0 to 1)."""
    names = [n for credit in have for n in (artist_names(credit) or [credit])]
    credited_various = any(is_various_artists(n) for n in have)
    if entry.various:
        return 1.0 if credited_various else 0.0
    want = artist_names(entry.artist) or ([entry.artist] if entry.artist else [])
    if not want or not names:
        return 0.0
    return sum(any(_same_name(w, h) for h in names) for w in want) / len(want)


def _year_gap(entry: Entry, years: Iterable[int]) -> int | None:
    """Years apart, by whichever of the album's dates is nearest."""
    known = [y for y in years if y]
    if not entry.year or not known:
        return None
    return min(abs(entry.year - y) for y in known)


def best_match(entry: Entry, candidates: list[Candidate]) -> Match | None:
    """The album the line names, or None when no candidate is plausible."""
    best: tuple[tuple, Match] | None = None
    for i, c in enumerate(candidates):
        title, same = _title_score(entry.title, c.title)
        if title < 0.6:
            continue
        artist = _artist_score(entry, c.artists)
        gap = _year_gap(entry, c.years)
        if artist == 0:
            # Another artist's name on it: only an exact title from the very
            # year the line gives is worth showing, and only as a question.
            if not (same and gap == 0):
                continue
        elif title < 0.7 and artist < 0.5:
            continue
        near = 1.0 if gap == 0 else 0.8 if gap == 1 else 0.5 if gap is None else 0.0
        sure = same and artist >= 0.5 and (gap is None or gap <= 1)
        # A single often shares its album's title: the longer one is the album.
        rank = (sure, round(0.5 * title + 0.35 * artist + 0.15 * near, 3), c.tracks, -i)
        if best is None or rank > best[0]:
            best = (rank, Match(i, sure))
    return best[1] if best else None
