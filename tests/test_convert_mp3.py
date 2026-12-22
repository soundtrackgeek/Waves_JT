"""The "Convert to MP3" setting: a stereo track is saved as a 320 kbps MP3 with
its tags and cover, whatever TIDAL served it as, and nothing else is left."""

import shutil
import subprocess
from threading import Event, Lock
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from ffmpeg import FFmpegError
from mutagen.mp3 import MP3
from tidalapi import Track

from waves.download import Download, mp3_sample_rate
from waves.metadata import Metadata, _lrc_lines, read_item_id
from waves.ownership import quality_rank
from waves.waves_ui.backend import _copy_is_current, _stream_quality

FFMPEG = shutil.which("ffmpeg")
needs_ffmpeg = pytest.mark.skipif(FFMPEG is None, reason="needs ffmpeg")
COVER = b"\xff\xd8\xff\xe0cover\xff\xd9"
STEREO, ATMOS = "STEREO", "DOLBY_ATMOS"


def _downloader(**settings) -> Download:
    dl = Download.__new__(Download)
    data = {
        "convert_mp3": True,
        "extract_flac": True,
        "video_convert_mp4": True,
        "downsample_enabled": False,
        "download_dolby_atmos": False,
        "path_binary_ffmpeg": FFMPEG,
    }
    dl.settings = SimpleNamespace(data=SimpleNamespace(**{**data, **settings}))
    dl.fn_logger = MagicMock()
    dl.event_abort = Event()
    dl.skip_existing = True
    dl._names_reserved, dl._names_written, dl._names_reserved_lock = {}, {}, Lock()
    dl._dirs_ensured, dl._dirs_filled, dl._dirs_filled_lock = set(), set(), Lock()
    return dl


def _encode(path, codec: str, rate: int = 44100, muxer: str = "flac") -> None:
    source = f"sine=frequency=440:duration=2:sample_rate={rate}"
    # argv is ffmpeg from PATH plus literal test arguments.
    subprocess.run(  # noqa: S603
        [
            FFMPEG,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            source,
            "-ac",
            "2",
            "-strict",
            "-2",
            "-c:a",
            codec,
            "-f",
            muxer,
            str(path),
        ],
        check=True,
    )


@needs_ffmpeg
@pytest.mark.parametrize(
    ("codec", "muxer", "rate", "expected"),
    [
        ("flac", "flac", 44100, 44100),
        ("flac", "mp4", 48000, 48000),  # FLAC inside MP4, as hi-res streams come
        ("flac", "flac", 88200, 44100),
        ("flac", "mp4", 96000, 48000),
        ("aac", "mp4", 44100, 44100),  # the fallback when TIDAL has no lossless
    ],
)
def test_every_stream_tidal_serves_becomes_a_320_mp3(tmp_path, codec, muxer, rate, expected):
    raw = tmp_path / "raw"
    _encode(raw, codec, rate, muxer)
    info = MP3(_downloader()._convert_mp3(raw)).info
    assert (info.bitrate, info.sample_rate, info.channels) == (320000, expected, 2)
    assert info.length == pytest.approx(2, abs=0.1)


@needs_ffmpeg
def test_a_failed_conversion_fails_the_track(tmp_path):
    (tmp_path / "raw").write_bytes(b"not audio")
    with pytest.raises(FFmpegError):
        _downloader()._convert_mp3(tmp_path / "raw")


@needs_ffmpeg
@pytest.mark.parametrize(("codec", "muxer"), [("flac", "mp4"), ("aac", "mp4")])
def test_the_library_gets_one_tagged_mp3_and_nothing_else(tmp_path, codec, muxer):
    dl = _downloader()
    library = tmp_path / "library"
    library.mkdir()
    dst = library / "01. Song.mp3"
    media = Track.__new__(Track)
    media.id, media.waves_identity_id = "123", None

    def fetch(*, path_file, **_):
        _encode(path_file.with_suffix(".tmp"), codec, muxer=muxer)
        path_file.with_suffix(".tmp").replace(path_file)
        return True, path_file

    def tag(_media, path, *_):
        Metadata(
            path,
            {"MP3": "UPC"},
            title="Song",
            album="A",
            artists=["X"],
            albumartist=["X"],
            item_id="123",
            cover_data=COVER,
        ).save()

    with (
        patch.object(dl, "_download", side_effect=fetch),
        patch.object(dl, "_handle_metadata_and_extras", side_effect=tag),
        patch("waves.download.name_builder_item", return_value="x"),
    ):
        ok, landed = dl._perform_actual_download(media, dst, None, False, False, SimpleNamespace(is_bts=False))

    assert ok and landed == dst
    assert [f.name for f in library.iterdir()] == ["01. Song.mp3"]
    assert read_item_id(dst) == "123"
    assert MP3(dst).tags.getall("APIC")[0].data == COVER


@needs_ffmpeg
def test_the_mp3_carries_every_tag_the_flac_would(tmp_path):
    _encode(tmp_path / "raw", "flac")
    path = _downloader()._convert_mp3(tmp_path / "raw")
    Metadata(
        path,
        {"MP3": "UPC"},
        title="Mord",
        album="Mørket",
        artists=["Jeppe Kaas", "Halfdan E"],
        albumartist=["Jeppe Kaas", "Halfdan E"],
        tracknumber=3,
        totaltrack=12,
        discnumber=1,
        totaldisc=2,
        date="2026-10-02",
        isrc="DK1",
        upc="55",
        copy_right="(C)",
        lyrics="[00:01.50]one\n[00:03.00][00:09.00]two",
        lyrics_unsynced="one\ntwo",
        release_type="album",
        bpm=120,
        initial_key="8A",
        genre="Score",
        cover_data=COVER,
        track_replay_gain=-7.5,
        track_peak_amplitude=0.9,
    ).save()
    tags = MP3(path).tags

    def text(frame):
        return [str(t) for t in tags[frame].text]

    assert text("TRCK") == ["3/12"] and text("TPOS") == ["1/2"]
    assert text("TIT2") == ["Mord"] and text("TALB") == ["Mørket"]
    assert text("TPE1") == text("TPE2") == ["Jeppe Kaas", "Halfdan E"]
    assert text("TDRC") == text("TDOR") == ["2026-10-02"]
    assert text("TSRC") == ["DK1"] and text("TXXX:UPC") == ["55"] and text("TCOP") == ["(C)"]
    assert text("TBPM") == ["120"] and text("TKEY") == ["8A"] and text("TCON") == ["Score"]
    assert text("TXXX:REPLAYGAIN_TRACK_GAIN") == ["-7.50 dB"]
    assert tags.getall("USLT")[0].text.startswith("[00:01.50]one")
    assert tags.getall("SYLT")[0].text == [("one", 1500), ("two", 3000), ("two", 9000)]
    # Unknown values leave no blank frame behind.
    assert "TCOM" not in tags and not tags.getall("WOAS")


def test_lyrics_and_sample_rate_helpers():
    assert _lrc_lines("[ar:Someone]\nplain") == []
    assert (
        [mp3_sample_rate(r) for r in (0, 32000, 48000, 88200, 176400, 192000)]
        == [0, 32000, 48000, 44100, 44100, 48000]
    )


@pytest.mark.parametrize(
    ("on", "mode", "codecs", "served", "expected"),
    [
        (True, STEREO, "FLAC", ".flac", ".mp3"),
        (True, STEREO, "FLAC", ".m4a", ".mp3"),
        (True, STEREO, "MP4A", ".m4a", ".mp3"),
        (True, ATMOS, "EAC3", ".m4a", ".m4a"),
        (False, STEREO, "FLAC", ".m4a", ".flac"),
        (False, STEREO, "MP4A", ".m4a", ".m4a"),
    ],
)
def test_the_file_name_is_decided_by_the_stream(on, mode, codecs, served, expected):
    dl = _downloader(convert_mp3=on)
    dl.tidal = MagicMock()
    dl.session = MagicMock()
    stream = MagicMock(audio_mode=mode)
    stream.get_stream_manifest.return_value = SimpleNamespace(codecs=codecs, file_extension=served)
    media = SimpleNamespace(id=1, audio_modes=[mode], get_stream=lambda: stream)
    dl.session.track.return_value.get_stream.return_value = stream
    info = dl._get_track_stream_info(media)
    assert info.file_extension == expected
    assert info.requires_flac_extraction is (expected == ".flac")


def _record(served: str, asked: str = "LOSSLESS", ext: str = ".mp3", tries: int = 0) -> dict:
    stream = SimpleNamespace(audio_quality=served, audio_mode=STEREO, bit_depth=16, sample_rate=44100)
    q = _stream_quality(SimpleNamespace(media_stream=stream, stream_manifest=None, file_extension=ext))
    return {
        "quality_rank": quality_rank(q["tier"]),
        "codecs": q["codecs"],
        "requested_rank": quality_rank(asked),
        "ceiling_rank": quality_rank("HI_RES_LOSSLESS"),
        "degraded_tries": tries,
    }


def test_an_mp3_is_recorded_as_what_it_is_and_not_downloaded_again():
    made = _record("LOSSLESS")
    assert made["quality_rank"] == quality_rank("HIGH") and made["codecs"] == "mp3"
    for target in ("HIGH", "LOSSLESS", "HI_RES_LOSSLESS"):
        assert _copy_is_current(made, quality_rank(target), False, 3), target


def test_an_mp3_from_a_lesser_source_is_still_upgraded():
    lossless = quality_rank("LOSSLESS")
    assert not _copy_is_current(_record("HIGH", asked="HIGH"), lossless, False, 3)
    assert not _copy_is_current(_record("LOW", asked="LOW"), lossless, False, 3)
    assert not _copy_is_current(_record("HIGH", tries=1), lossless, False, 3)  # asked lossless, served AAC
