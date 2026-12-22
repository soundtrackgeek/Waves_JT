"""My List's reader and judge (waves.album_list): lines in, sure matches out."""

from __future__ import annotations

import pytest

from waves.album_list import MAX_LINES, Candidate, best_match, parse_line, parse_list, queries

SAMPLE = """Adrian Leung - Battle For Blackpool - 2026
Ben Prunty - Subnautica 2: Tar Trek - 2026
Benjamin Zecker - About Fate - 2026
Bill Conti - Rocky (Expanded) - 2026
Clinton Shorter - The Rainmaker (Season 2) - 2026
Entropies & Sheida Kiran - Here to Stay - 2026
Halfdan E & Jeppe Kaas - Mord i Mørket - 2026
Harry Gregson-Williams & Rupert Gregson-Williams - The Gilded Age (Season 4) - 2026
Kevin Penkin, Arisa Okehazama, Satoru Kosaki - The Apothecary Diaries (Season 3 - Vol. 1) - 2026
Lee Holdridge - Old Gringo (Expanded) - 2026
Sanne Graulund - Rivalerne - 2026
Santiago Uribe & Selva Volcán - En Diciembre Llegaban las Brisas - 2026
Sebastien Baret - Le Noël sans fin de la famille Berger - 2026
VA - The 12 Dates Of Christmas - 2026
Vittorio Giampietro - Death Has No Master - 2026
"""


def judge(line: str, *candidates: Candidate):
    entry = parse_line(line)
    assert entry is not None
    return best_match(entry, list(candidates))


def test_the_sample_list_reads_whole():
    entries = parse_list(SAMPLE)
    assert len(entries) == 15
    assert {e.year for e in entries} == {2026}
    by_artist = {e.artist: e.title for e in entries}
    assert by_artist["Harry Gregson-Williams & Rupert Gregson-Williams"] == "The Gilded Age (Season 4)"
    assert by_artist["Kevin Penkin, Arisa Okehazama, Satoru Kosaki"] == "The Apothecary Diaries (Season 3 - Vol. 1)"
    assert [e.artist for e in entries if e.various] == ["VA"]


@pytest.mark.parametrize(
    ("line", "artist", "title", "year"),
    [
        ("A – B – 2026", "A", "B", 2026),
        ("A - B", "A", "B", 0),
        ("A - B (2026)", "A", "B", 2026),
        ("  • A   -  B - 2026 ", "A", "B", 2026),
        ("Taylor Swift - 1989", "Taylor Swift", "1989", 0),
        ("Taylor Swift - 1989 - 2014", "Taylor Swift", "1989", 2014),
        ("Beatles - 1967 - 1970 - 1973", "Beatles", "1967 - 1970", 1973),
        ("Just A Title", "", "Just A Title", 0),
    ],
)
def test_line_shapes(line, artist, title, year):
    e = parse_line(line)
    assert (e.artist, e.title, e.year) == (artist, title, year)


def test_blank_lines_and_repeats_are_dropped_and_the_list_is_capped():
    assert parse_line("   ") is None
    assert len(parse_list("A - B - 2026\r\n\r\na - b - 2026\nC - D - 2026")) == 2
    assert len(parse_list("\n".join(f"A - B{i}" for i in range(MAX_LINES + 9)))) == MAX_LINES


def test_queries_go_from_exact_to_loose_and_va_is_never_searched_as_a_name():
    assert queries(parse_line("Bill Conti - Rocky (Expanded) - 2026")) == [
        "Bill Conti Rocky Expanded",
        "Bill Conti Rocky",
        "Rocky",
    ]
    assert queries(parse_line("VA - The 12 Dates Of Christmas - 2026")) == ["The 12 Dates Of Christmas"]


@pytest.mark.parametrize(
    ("line", "title", "artists"),
    [
        # TIDAL's order and TIDAL's soundtrack wording.
        (
            "Halfdan E & Jeppe Kaas - Mord i Mørket - 2026",
            "Mord i Mørket (Prime Original Series Soundtrack)",
            ("Jeppe Kaas", "Halfdan E"),
        ),
        ("Halfdan E & Jeppe Kaas - Mord i Morket - 2026", "Mord i Mørket", ("Jeppe Kaas & Halfdan E",)),
        (
            "Harry Gregson-Williams & Rupert Gregson-Williams - The Gilded Age (Season 4) - 2026",
            "The Gilded Age: Season 4 (Soundtrack from the HBO® Original Series)",
            ("Harry Gregson-Williams", "Rupert Gregson-Williams"),
        ),
        ("Bill Conti - Rocky (Expanded) - 2026", "Rocky (Expanded Edition)", ("Bill Conti",)),
        ("VA - The 12 Dates Of Christmas - 2026", "The 12 Dates of Christmas", ("Various Artists",)),
        (
            "Santiago Uribe - En Diciembre Llegaban las Brisas - 2026",
            "En diciembre llegaban las brisas",
            ("Santiago Uribe",),
        ),
    ],
)
def test_sure_matches(line, title, artists):
    found = judge(line, Candidate(title, artists, (2026,), 20))
    assert found is not None
    assert found.sure


@pytest.mark.parametrize(
    ("line", "candidate"),
    [
        (
            "Clinton Shorter - The Rainmaker (Season 2) - 2026",
            Candidate("The Rainmaker (Season 1)", ("Clinton Shorter",), (2025,)),
        ),
        ("Bill Conti - Rocky (Expanded) - 2026", Candidate("Rocky II", ("Bill Conti",), (1979,))),
        ("Benjamin Zecker - About Fate - 2026", Candidate("About Fate", ("Somebody Else",), (2019,))),
        ("Sanne Graulund - Rivalerne - 2026", Candidate("Something Different", ("Sanne Graulund",), (2026,))),
        ("VA - Old Gringo - 2026", Candidate("Old Gringo", ("Lee Holdridge",), (1989,))),
    ],
)
def test_a_wrong_album_is_no_match(line, candidate):
    assert judge(line, candidate) is None


@pytest.mark.parametrize(
    ("line", "candidate"),
    [
        # The edition asked for is not the one found.
        ("Bill Conti - Rocky (Expanded) - 2026", Candidate("Rocky", ("Bill Conti",), (1976,))),
        # Far-off year, a season the line never named, another artist's name.
        ("Lee Holdridge - Old Gringo - 2026", Candidate("Old Gringo", ("Lee Holdridge",), (1989,))),
        (
            "Clinton Shorter - The Rainmaker - 2026",
            Candidate("The Rainmaker (Season 2)", ("Clinton Shorter",), (2026,)),
        ),
        ("VA - Death Has No Master - 2026", Candidate("Death Has No Master", ("Vittorio Giampietro",), (2026,))),
    ],
)
def test_a_doubtful_album_is_shown_as_doubtful(line, candidate):
    found = judge(line, candidate)
    assert found is not None
    assert not found.sure


def test_the_best_candidate_wins():
    who = ("Bill Conti",)
    line = "Bill Conti - Rocky (Expanded) - 2026"
    plain, expanded = Candidate("Rocky", who, (1976,), 14), Candidate("Rocky (Expanded)", who, (2026,), 40)
    assert judge(line, plain, expanded).index == 1
    # A single named like its album: the album is meant.
    single, album = Candidate("Rivalerne", ("S G",), (2026,), 1), Candidate("Rivalerne", ("S G",), (2026,), 18)
    assert judge("S G - Rivalerne - 2026", single, album).index == 1
