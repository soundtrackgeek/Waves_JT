"""Several artists read "A & B" and "A, B & C" in names and tags alike."""

from __future__ import annotations

from types import SimpleNamespace

import mutagen
import pytest
from test_convert_mp3 import _encode, needs_ffmpeg

from waves import library_index
from waves.config import _migrate_settings
from waves.helper.tidal import join_artists, name_builder_album_artist, name_builder_artist
from waves.metadata import Metadata
from waves.model.cfg import Settings


def _tagged(path, codec, muxer, **kw):
    _encode(path, codec, muxer=muxer)
    Metadata(path_file=path, target_upc={"MP3": "UPC", "FLAC": "UPC", "MP4": "UPC"}, **kw).save()
    return mutagen.File(path)


@pytest.mark.parametrize(
    ("names", "delimiter", "text"),
    [
        (["A"], " & ", "A"),
        (["A", "B"], " & ", "A & B"),
        (["A", "B", "C"], " & ", "A, B & C"),
        (["A", "B", "C", "D"], " and ", "A, B, C and D"),
        (["A", "B", "C"], ", ", "A, B, C"),
        (["A", "B", "C"], "; ", "A; B; C"),
        ([], " & ", ""),
    ],
)
def test_joining(names, delimiter, text):
    assert join_artists(names, delimiter) == text
    media = SimpleNamespace(artists=[SimpleNamespace(name=n, roles=None) for n in names])
    assert name_builder_artist(media, delimiter) == text
    assert name_builder_album_artist(media, delimiter=delimiter) == text


@needs_ffmpeg
@pytest.mark.parametrize(
    ("name", "codec", "muxer"), [("t.mp3", "libmp3lame", "mp3"), ("t.flac", "flac", "flac"), ("t.m4a", "aac", "mp4")]
)
def test_the_tags_are_joined_and_the_library_still_files_by_the_first_artist(tmp_path, name, codec, muxer):
    kw = {
        "title": "T",
        "album": "X",
        "artists": ["A", "B", "C"],
        "albumartist": ["D", "E"],
        "item_id": "1",
        "delimiter_artist": " & ",
        "delimiter_album_artist": " & ",
    }
    tags = _tagged(tmp_path / name, codec, muxer, **kw).tags
    artist, album_artist = {
        "t.mp3": ("TPE1", "TPE2"),
        "t.flac": ("ARTIST", "ALBUMARTIST"),
        "t.m4a": ("\xa9ART", "aART"),
    }[name]
    assert list(getattr(tags[artist], "text", tags[artist])) == ["A, B & C"]
    assert list(getattr(tags[album_artist], "text", tags[album_artist])) == ["D & E"]

    read = library_index._read_album_tags(str(tmp_path / name))
    assert (read["artist"], read["albumartist"], read["track_artist"]) == ("D", "D", "A")


@needs_ffmpeg
def test_a_credit_waves_did_not_write_or_that_was_edited_stands_whole(tmp_path):
    kw = {"title": "T", "artists": ["A", "B"], "albumartist": ["D", "E"], "album": "X"}
    seps = {"delimiter_artist": " & ", "delimiter_album_artist": " & "}
    _tagged(tmp_path / "t.mp3", "libmp3lame", "mp3", **kw, **seps)
    assert library_index._read_album_tags(str(tmp_path / "t.mp3"))["artist"] == "D & E"

    m = _tagged(tmp_path / "t.mp3", "libmp3lame", "mp3", **kw, **seps, item_id="1")
    m.tags["TPE2"].text = ["Someone Else"]
    m.save()
    assert library_index._read_album_tags(str(tmp_path / "t.mp3"))["artist"] == "Someone Else"


def test_only_an_untouched_separator_moves_to_the_new_default_and_only_once():
    data = Settings(filename_delimiter_artist=" + ", filename_delimiter_album_artist=", ")
    assert _migrate_settings(data)
    assert (data.filename_delimiter_artist, data.filename_delimiter_album_artist) == (" + ", " & ")
    data.filename_delimiter_album_artist = ", "
    _migrate_settings(data)
    assert data.filename_delimiter_album_artist == ", "
