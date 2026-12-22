"""The Publisher tag: the label out of TIDAL's copyright line, in every format."""

from __future__ import annotations

import pytest
from test_tag_truths import _flac_stub, _mp3_stub, _mp4_stub, _write

from waves.metadata import publisher_of


@pytest.mark.parametrize(
    ("line", "label"),
    [
        ("2016 Nuclear Blast", "Nuclear Blast"),
        ("Nuclear Blast", "Nuclear Blast"),
        ("℗ 2010 Label, under exclusive license", "Label"),
        ("(P) 2026 A Records under exclusive license to B Music", "A Records"),
        ("℗ 2026 Lakeshore Records © 2026 Paramount", "Lakeshore Records"),
        ("℗ 1969, 2019 Sony Music Entertainment", "Sony Music Entertainment"),
        (
            "2024 Parlophone Records Limited, a Warner Music Group Company",
            "Parlophone Records Limited, a Warner Music Group Company",
        ),
        ("2024 WM Norway, a division of Warner Music Norway AS", "WM Norway"),
        ("2020 X Label distributed by Y", "X Label"),
        ("604 Records", "604 Records"),
        ("2026 Milan Records, All Rights Reserved.", "Milan Records"),
        ("2026 Лейбл", "Лейбл"),
        ("2026", ""),
        ("", ""),
        (None, ""),
    ],
)
def test_the_label_is_read_off_the_copyright_line(line, label):
    assert publisher_of(line) == label


def test_every_format_carries_the_publisher_and_an_unknown_one_is_left_out(tmp_path):
    base = {"title": "T", "artists": ["A"], "albumartist": ["A"], "tracknumber": 3}
    for publisher in ("Milan Records", ""):
        kw = {**base, "publisher": publisher}
        mp3 = _write(_mp3_stub(), tmp_path, "t.mp3", **kw).tags
        flac = _write(_flac_stub(), tmp_path, "t.flac", **kw).tags
        mp4 = _write(_mp4_stub(), tmp_path, "t.m4a", **kw).tags
        if publisher:
            assert mp3["TPUB"].text == [publisher]
            assert flac["LABEL"] == flac["PUBLISHER"] == [publisher]
            assert mp4["----:com.apple.iTunes:LABEL"] == publisher.encode()
        else:
            assert "TPUB" not in mp3
            assert "LABEL" not in flac and "PUBLISHER" not in flac
            assert "----:com.apple.iTunes:LABEL" not in mp4


def test_an_mp3_states_its_totals_both_ways_and_never_an_unknown_one(tmp_path):
    base = {"title": "T", "artists": ["A"], "albumartist": ["A"], "tracknumber": 3, "discnumber": 1}
    tags = _write(_mp3_stub(), tmp_path, "t.mp3", totaltrack=19, totaldisc=2, **base).tags
    assert tags["TRCK"].text == ["3/19"] and tags["TPOS"].text == ["1/2"]
    assert tags["TXXX:TOTALTRACKS"].text == ["19"] and tags["TXXX:TOTALDISCS"].text == ["2"]
    tags = _write(_mp3_stub(), tmp_path, "t.mp3", **base).tags
    assert "TXXX:TOTALTRACKS" not in tags and "TXXX:TOTALDISCS" not in tags
