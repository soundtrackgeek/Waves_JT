"""My List: a pasted list of albums, found on TIDAL and sent to the queue.

``waves.album_list`` reads the lines and judges the matches; this mixin is the
Qt layer: it searches TIDAL for one line after the other on a worker, posts
each line's answer as it lands, and queues the albums the user ticked through
the very same slot a Download click uses.

The searching is polite: one request per ``_GAP_S``, at most three for a line
(see ``album_list.queries``), stopping at the first sure match. A rate limit
or a lost connection is never reported as "not found": the line says it could
not be searched, and a rate limit ends the run.

Threading: the slots run on the GUI thread. The workers only read and emit;
every emit carries the run (or the row's request) it belongs to, so the page
drops the answers of a list that has since been replaced.

A mixin over WavesBridge like ``bridge_flac``; this module must never import
backend.
"""

from __future__ import annotations

import logging
import threading
import time

from PySide6.QtCore import Signal, Slot
from tidalapi.album import Album

from waves import album_list
from waves.helper.tidal import get_tidal_media_id, get_tidal_media_type
from waves.matching import to_year_int
from waves.worker import Worker

logger = logging.getLogger(__name__)

_GAP_S = 0.4
_LIMIT = 50
_MANUAL_ROWS = 25
_GROUP_ID = "mylist"
_MAX_MISSES = 2

_BUSY = "TIDAL is getting too many searches. Wait a minute and try again."
_FAILED = "Could not search TIDAL. Check your connection and try again."
_SIGNED_OUT = "Sign in to search."


class _RateLimited(Exception):
    """TIDAL answered 429: the run stops here."""


def _is_rate_limit(exc: BaseException) -> bool:
    if type(exc).__name__ == "TooManyRequests":
        return True
    return getattr(getattr(exc, "response", None), "status_code", None) == 429


class MyListMixin:
    # (run, key, {state, sure, album, note}): one line's search moved.
    myListRow = Signal(int, str, "QVariant")
    # (run, note): the run ended; note says why when it was cut short.
    myListDone = Signal(int, str)
    # (request, key, {albums, note}): a line's own search answered.
    myListFound = Signal(int, str, "QVariant")

    def _mylist_init(self) -> None:
        """Create the family's state (called from WavesBridge.__init__)."""
        self._mylist_run = 0
        self._mylist_request = 0
        self._mylist_lock = threading.Lock()
        self._mylist_last = 0.0

    # ---- searching ---------------------------------------------------------

    def _mylist_pace(self) -> None:
        """(worker) Sleep out what is left of the gap since the last request."""
        with self._mylist_lock:
            left = _GAP_S - (time.monotonic() - self._mylist_last)
            if left > 0:
                time.sleep(left)
            self._mylist_last = time.monotonic()

    def _mylist_albums(self, needle: str) -> list:
        """(worker) TIDAL's albums for one search, duplicates folded by the
        user's own explicit and quality preferences."""
        self._mylist_pace()
        try:
            found = self.tidal.session.search(" ".join(needle.split())[:99], models=[Album], limit=_LIMIT)
        except Exception as exc:
            if _is_rate_limit(exc):
                raise _RateLimited from exc
            raise
        return self._dedup_albums(list((found or {}).get("albums") or []))

    def _mylist_row(self, album) -> dict:
        """(worker) The album as the page shows it."""
        row = self._album_dict(album)
        return {
            "id": row["id"],
            "title": row["title"],
            "artist": row["artist"] or ", ".join(a["name"] for a in row["artists"]),
            # A reissue's own year over the original's, as everywhere else.
            "year": (row["listed"] or row["year"] or "")[:4],
            "tracks": row["tracks"],
            "audio_tracks": row["audio_tracks"],
            "art": row["art"],
            "quality": row["quality"],
            "explicit": row["explicit"],
            "duration": row["duration_sec"],
        }

    def _mylist_candidate(self, album) -> album_list.Candidate:
        row = self._album_dict(album)
        years = {to_year_int(row["year"]) or 0, to_year_int(row["listed"]) or 0} - {0}
        names = tuple(a["name"] for a in row["artists"]) or ((row["artist"],) if row["artist"] else ())
        return album_list.Candidate(row["title"], names, tuple(years), row["tracks"])

    def _mylist_find(self, entry: album_list.Entry, live) -> tuple[object, bool] | None:
        """(worker) (album, sure) for one line, or None when TIDAL has nothing
        that fits. ``live()`` False gives up between two requests."""
        albums: list = []
        seen: set[str] = set()
        match = None
        for needle in album_list.queries(entry):
            if not live():
                return None
            for album in self._mylist_albums(needle):
                key = str(getattr(album, "id", id(album)))
                if key not in seen:
                    seen.add(key)
                    albums.append(album)
            match = album_list.best_match(entry, [self._mylist_candidate(a) for a in albums])
            if match is not None and match.sure:
                break
        return (albums[match.index], match.sure) if match is not None else None

    def _mylist_answer(self, entry: album_list.Entry, live) -> tuple[dict, str]:
        """(worker) One line's row, and the problem when it was not searched."""
        try:
            found = self._mylist_find(entry, live)
            if found is None:
                return {"state": "missing"}, ""
            return {"state": "found", "sure": found[1], "album": self._mylist_row(found[0])}, ""
        except _RateLimited:
            return {"state": "failed"}, _BUSY
        except Exception:
            logger.exception("My List search failed")
            return {"state": "failed"}, _FAILED

    @Slot(str, "QVariantList", result="QVariant")
    def searchMyList(self, text: str, keep: list) -> dict:
        """Search every line of ``text``. Returns ``{run, note, rows}`` at
        once, a row being ``{key, line, query}``; the answers follow as
        ``myListRow``. Lines whose key is in ``keep`` (found already) are
        listed but not searched again."""
        if not self._logged_in:
            return {"run": 0, "note": _SIGNED_OUT, "rows": []}
        entries = album_list.parse_list(text)
        rows = [{"key": e.key, "line": e.line, "query": (album_list.queries(e) or [e.line])[0]} for e in entries]
        self._mylist_run += 1
        run = self._mylist_run
        if not entries:
            return {"run": 0, "note": "Paste at least one album first.", "rows": []}
        kept = {str(k) for k in keep or []}
        todo = [e for e in entries if e.key not in kept]

        def live() -> bool:
            return run == self._mylist_run and self._logged_in

        def work() -> None:
            note, misses = "", 0
            for entry in todo:
                if not live():
                    break
                self.myListRow.emit(run, entry.key, {"state": "searching"})
                row, problem = self._mylist_answer(entry, live)
                if not live():
                    break
                self.myListRow.emit(run, entry.key, row)
                note = problem or note
                misses = misses + 1 if problem else 0
                # A rate limit, or offline: the other lines would only fail too.
                if problem == _BUSY or misses >= _MAX_MISSES:
                    break
            self.myListDone.emit(run, note)

        self.threadpool.start(Worker(work))
        return {"run": run, "note": "", "rows": rows}

    @Slot()
    def stopMyList(self) -> None:
        """End the running search; what it found stays."""
        self._mylist_run += 1

    @Slot(str, str, result=int)
    def searchMyListAlbum(self, key: str, needle: str) -> int:
        """SEARCH MANUALLY: the albums for the user's own words (or a pasted
        TIDAL album link), in TIDAL's order, unjudged. Returns the request's
        number (0 when it cannot run); ``myListFound`` carries it back."""
        needle = " ".join((needle or "").split())
        if not needle or not self._logged_in:
            return 0
        self._mylist_request += 1
        request = self._mylist_request

        def work() -> None:
            try:
                if "tidal.com" in needle.lower():
                    albums = self._mylist_link(needle)
                    note = "" if albums else "That is not a link to an album."
                else:
                    albums = self._mylist_albums(needle)[:_MANUAL_ROWS]
                    note = "" if albums else "No albums found. Try fewer words."
                answer = {"albums": [self._mylist_row(a) for a in albums], "note": note}
            except _RateLimited:
                answer = {"albums": [], "note": _BUSY}
            except Exception:
                logger.exception("My List manual search failed")
                answer = {"albums": [], "note": _FAILED}
            self.myListFound.emit(request, key, answer)

        self.threadpool.start(Worker(work))
        return request

    def _mylist_link(self, url: str) -> list:
        kind = get_tidal_media_type(url)
        if not kind or getattr(kind, "value", kind) != "album":
            return []
        self._mylist_pace()
        try:
            return [self.tidal.session.album(get_tidal_media_id(url))]
        except Exception as exc:
            if _is_rate_limit(exc):
                raise _RateLimited from exc
            raise

    # ---- downloading -------------------------------------------------------

    @Slot("QVariantList")
    def downloadMyList(self, album_ids: list) -> None:
        """Queue the ticked albums, in the list's order, each through
        ``downloadAlbum``: the same job a Download click on it makes. The two
        gates (no folder, no FFmpeg) are asked once for the lot, so one
        dialog holds the whole selection and releases it together."""
        ids = list(dict.fromkeys(str(i) for i in album_ids or [] if i))
        if not ids:
            return
        if not self._logged_in:
            self._set_status("Sign in before downloading")
            return
        gate = self._download_gate()
        if gate == "block":
            return
        if gate == "nudge":
            self._stash_pending_download(_GROUP_ID, lambda: self.downloadMyList(ids))
            return
        if self._ffmpeg_gate_holds(_GROUP_ID, lambda: self.downloadMyList(ids)):
            return
        for album_id in ids:
            self.downloadAlbum(album_id)
        self._set_status(f"Added {len(ids)} album{'' if len(ids) == 1 else 's'} to the queue")
