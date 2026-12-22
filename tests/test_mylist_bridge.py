"""My List on the bridge (bridge_mylist): what is searched, said and queued."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from waves.waves_ui import bridge_mylist
from waves.waves_ui.bridge_mylist import MyListMixin


class _Signal:
    def __init__(self):
        self.sent = []

    def emit(self, *args):
        self.sent.append(args)


def _album(aid, title, artist="A", year="2026", tracks=10):
    return SimpleNamespace(id=aid, title=title, artist=artist, year=year, tracks=tracks)


class TooManyRequests(Exception):
    pass


@pytest.fixture
def bridge(monkeypatch):
    monkeypatch.setattr(bridge_mylist, "_GAP_S", 0)

    class Bridge(MyListMixin):
        myListRow = _Signal()
        myListDone = _Signal()
        myListFound = _Signal()

        def __init__(self):
            self._mylist_run = self._mylist_request = 0
            self._mylist_last = 0.0
            self._mylist_lock = bridge_mylist.threading.Lock()
            self._logged_in = True
            self.asked, self.answers, self.queued, self.status, self.held = [], {}, [], "", []
            self.gate, self.no_ffmpeg = "ok", False
            self.tidal = SimpleNamespace(
                session=SimpleNamespace(search=self._search, album=lambda i: _album(i, "Linked"))
            )
            self.threadpool = SimpleNamespace(start=lambda w: w.fn())

        def _search(self, query, models, limit):
            self.asked.append(query)
            answer = self.answers.get(query, [])
            if isinstance(answer, Exception):
                raise answer
            return {"albums": answer}

        def _dedup_albums(self, albums):
            return albums

        def _album_dict(self, a):
            return {
                "id": str(a.id), "title": a.title, "artist": a.artist, "artists": [{"name": a.artist, "id": "1"}],
                "year": a.year, "listed": "", "tracks": a.tracks, "audio_tracks": a.tracks, "art": "",
                "quality": "LOSSLESS", "explicit": False, "duration_sec": 60,
            }  # fmt: skip

        def _set_status(self, text):
            self.status = text

        def _download_gate(self):
            return self.gate

        def _ffmpeg_gate_holds(self, _mid, retry):
            if self.no_ffmpeg:
                self.held.append(retry)
            return self.no_ffmpeg

        def _stash_pending_download(self, _mid, retry):
            self.held.append(retry)

        def downloadAlbum(self, album_id):
            self.queued.append(album_id)

    return Bridge()


def _rows(bridge):
    return {key: row for _run, key, row in bridge.myListRow.sent if row["state"] != "searching"}


def test_each_line_is_found_or_said_to_be_missing(bridge):
    bridge.answers = {"A One": [_album(7, "One")]}
    ans = bridge.searchMyList("A - One - 2026\nB - Two - 2026", [])
    assert [r["line"] for r in ans["rows"]] == ["A - One - 2026", "B - Two - 2026"]
    first, second = (_rows(bridge)[r["key"]] for r in ans["rows"])
    assert (first["state"], first["sure"], first["album"]["id"], first["album"]["tracks"]) == ("found", True, "7", 10)
    assert second == {"state": "missing"}
    # A sure match ends the asking; a miss tried its looser search too.
    assert bridge.asked == ["A One", "B Two", "Two"]
    assert bridge.myListDone.sent == [(ans["run"], "")]


def test_lines_found_before_are_not_searched_again(bridge):
    key = bridge.searchMyList("A - One - 2026", [])["rows"][0]["key"]
    bridge.asked.clear()
    ans = bridge.searchMyList("A - One - 2026\nB - Two - 2026", [key])
    assert len(ans["rows"]) == 2
    assert not [q for q in bridge.asked if "One" in q]


def test_a_failed_search_never_reads_as_not_found(bridge):
    bridge.answers = {"A One": OSError("offline"), "B Two": OSError("offline")}
    ans = bridge.searchMyList("A - One\nB - Two\nC - Three", [])
    assert [r["state"] for r in _rows(bridge).values()] == ["failed", "failed"]  # and then it stops trying
    assert bridge.myListDone.sent == [(ans["run"], bridge_mylist._FAILED)]


def test_a_rate_limit_ends_the_run(bridge):
    bridge.answers = {"A One": TooManyRequests()}
    ans = bridge.searchMyList("A - One\nB - Two", [])
    assert bridge.asked == ["A One"]
    assert bridge.myListDone.sent == [(ans["run"], bridge_mylist._BUSY)]


def test_nothing_to_search_and_signed_out(bridge):
    assert bridge.searchMyList("  \n", [])["run"] == 0
    bridge._logged_in = False
    assert bridge.searchMyList("A - One", [])["note"] == bridge_mylist._SIGNED_OUT
    assert bridge.asked == []


def test_a_manual_search_lists_everything_and_takes_an_album_link(bridge):
    bridge.answers = {"my words": [_album(1, "X"), _album(2, "Y")]}
    request = bridge.searchMyListAlbum("k", "my  words")
    assert bridge.myListFound.sent[-1][:2] == (request, "k")
    assert [a["id"] for a in bridge.myListFound.sent[-1][2]["albums"]] == ["1", "2"]
    bridge.searchMyListAlbum("k", "https://tidal.com/browse/album/123456?u")
    assert [a["id"] for a in bridge.myListFound.sent[-1][2]["albums"]] == ["123456"]
    bridge.searchMyListAlbum("k", "https://tidal.com/browse/track/5")
    assert bridge.myListFound.sent[-1][2]["note"] == "That is not a link to an album."
    assert bridge.searchMyListAlbum("k", "  ") == 0


def test_the_ticked_albums_are_queued_in_order_once_each(bridge):
    bridge.downloadMyList(["3", "1", "3", "2"])
    assert bridge.queued == ["3", "1", "2"]
    assert bridge.status == "Added 3 albums to the queue"


@pytest.mark.parametrize("hold", ["folder", "ffmpeg"])
def test_a_gate_holds_the_whole_selection_and_releases_it_together(bridge, hold):
    if hold == "folder":
        bridge.gate = "nudge"
    else:
        bridge.no_ffmpeg = True
    bridge.downloadMyList(["1", "2"])
    assert bridge.queued == []
    assert len(bridge.held) == 1
    bridge.gate, bridge.no_ffmpeg = "ok", False
    bridge.held[0]()
    assert bridge.queued == ["1", "2"]
