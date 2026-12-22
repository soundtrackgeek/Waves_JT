"""My List end to end on the real Main.qml: tab, search, ticks, manual pick.

The bridge is built offline and given a stand-in TIDAL session, so the real
slots, signals and page run with no network. Runs in a SUBPROCESS like the
other Main.qml scenarios: building the bridge installs process-global handlers
that must not leak into the suite.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

_EXIT_OK = 0
_EXIT_REGRESSED = 1
_EXIT_NO_QT = 77
_EXIT_PRECONDITION = 78

_ROOT = Path(__file__).resolve().parent.parent
QML_MAIN = _ROOT / "waves" / "waves_ui" / "qml" / "Main.qml"

_LIST = "Bill Conti - Rocky (Expanded) - 2026\nLee Holdridge - Old Gringo - 2026\nNobody - Nothing At All - 2026"


def test_my_list_finds_ticks_queues_and_takes_a_manual_pick() -> None:
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    sandbox = tempfile.mkdtemp(prefix="waves-my-list-")
    env["XDG_CONFIG_HOME"] = sandbox
    env["HOME"] = sandbox
    proc = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--run-scenario"],
        env=env,
        capture_output=True,
        text=True,
        timeout=240,
    )
    tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-30:])
    if proc.returncode == _EXIT_NO_QT:
        pytest.skip("PySide6 / offscreen Qt unavailable")
    if proc.returncode == _EXIT_PRECONDITION:
        pytest.skip(f"could not set up the scenario in this environment:\n{tail}")
    assert proc.returncode == _EXIT_OK, f"My List regressed:\n{tail}"


def _run_scenario() -> int:  # noqa: C901
    sys.path.insert(0, str(_ROOT))
    try:
        from types import SimpleNamespace

        from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression
        from PySide6.QtQuick import QQuickWindow
        from PySide6.QtTest import QTest
    except Exception as exc:
        print(f"Qt unavailable: {exc}", file=sys.stderr)
        return _EXIT_NO_QT

    from _qml_offline import PARK_LOGIN_QML, patch_offline

    patch_offline()
    app = QGuiApplication.instance() or QGuiApplication([])
    app.setApplicationName("Waves")
    app.setOrganizationName("Waves")
    try:
        from datetime import datetime

        from tidalapi.artist import Role

        from waves.waves_ui import bridge_mylist
        from waves.waves_ui.app import _load_mono
        from waves.waves_ui.backend import WavesBridge
    except Exception as exc:
        print(f"Qt platform/backend unavailable: {exc}", file=sys.stderr)
        return _EXIT_NO_QT

    def album(aid, title, artist, year, tracks):
        who = SimpleNamespace(id=aid * 10, name=artist, roles=[Role.main])
        return SimpleNamespace(
            id=aid, name=title, artist=who, artists=[who], num_tracks=tracks, num_videos=0, duration=3000,
            release_date=datetime(year, 5, 1), tidal_release_date=datetime(year, 5, 1), explicit=False,
            audio_quality="LOSSLESS", media_metadata_tags=["LOSSLESS"], popularity=5, type="ALBUM",
        )  # fmt: skip

    catalog = [
        album(1, "Rocky (Expanded Edition)", "Bill Conti", 2026, 40),
        album(2, "Rocky II", "Bill Conti", 1979, 11),
        album(3, "Old Gringo", "Lee Holdridge", 1989, 12),
        album(4, "Nothing Much", "Nobody Special", 2020, 1),
    ]

    def search(query, models, limit):
        words = query.casefold().split()
        return {"albums": [a for a in catalog if words[-1] in f"{a.artist.name} {a.name}".casefold()
                           or words[0] in a.name.casefold()]}  # fmt: skip

    bridge_mylist._GAP_S = 0.0
    engine = QQmlApplicationEngine()
    warnings: list[str] = []
    engine.warnings.connect(lambda ws: warnings.extend(w.toString() for w in ws))
    bridge = WavesBridge(tidal=None)
    ctx = engine.rootContext()
    ctx.setContextProperty("waves", bridge)
    ctx.setContextProperty("monoFont", _load_mono())
    ctx.setContextProperty("uiFontFamily", app.font().family())
    engine.load(QUrl.fromLocalFile(str(QML_MAIN)))
    roots = engine.rootObjects()
    if not roots or not isinstance(roots[0], QQuickWindow):
        print("Main.qml failed to load", file=sys.stderr)
        return _EXIT_PRECONDITION
    root = roots[0]

    def q(expr: str):
        e = QQmlExpression(QQmlEngine.contextForObject(root), root, expr)
        r = e.evaluate()
        if e.hasError():
            raise RuntimeError(f"{expr}: {e.error().toString()}")
        return r[0] if isinstance(r, tuple) else r

    def settle(ms: int = 150) -> None:
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def until(expr: str) -> bool:
        for _ in range(80):
            if q(expr):
                return True
            settle(50)
        return False

    def named(name: str) -> list:
        out, stack = [], [root.contentItem()]
        while stack:
            it = stack.pop()
            if it.objectName() == name and it.isVisible():
                out.append(it)
            stack.extend(it.childItems())
        return sorted(out, key=lambda it: it.mapToScene(it.boundingRect().center()).y())

    def click(it) -> None:
        p = it.mapToScene(it.boundingRect().center())
        QTest.mouseClick(
            root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(p.x()), int(p.y()))
        )
        settle()

    shots = os.environ.get("WAVES_MY_LIST_SHOTS", "")

    def shot(name: str) -> None:
        if shots:
            settle(400)
            root.grabWindow().save(str(Path(shots) / f"{name}.png"))

    root.setVisible(True)
    settle(120)
    q("bootOverlay.done = true")
    q("bootContentShown = 1")
    q(PARK_LOGIN_QML)
    q("termsGate.visible = false")
    q("ffmpegGate.visible = false")
    root.resize(int(root.property("minimumWidth")), int(root.property("minimumHeight")))
    settle(400)
    bridge.tidal = SimpleNamespace(session=SimpleNamespace(search=search), settings=bridge.settings)
    bridge._logged_in = True
    bridge.loggedInChanged.emit()
    queued: list[str] = []
    bridge.downloadAlbum = queued.append
    bridge._download_gate = lambda: "ok"
    bridge._ffmpeg_gate_holds = lambda *_a: False

    failures: list[str] = []

    def check(ok, what: str) -> None:
        if not ok:
            failures.append(what)

    # The tab sits between Search and Releases and opens the page.
    tab, releases = named("myListTab"), named("releasesTab")
    if not tab or not releases:
        print("no My List tab", file=sys.stderr)
        return _EXIT_REGRESSED
    check(tab[0].x() < releases[0].x(), "My List is not before Releases")
    click(tab[0])
    check(q("myListOpen && navOrigin === 'mylist' && currentNavLabel === 'My List'"), "the tab did not open the page")
    check(len(named("myListPane")) == 1 and not named("releasesPane"), "the page is not the one showing")
    shot("empty")

    named("myListInput")[0].setProperty("text", _LIST)
    click(named("myListSearch")[0])
    check(until("!myListBusy"), "the search never ended")
    settle(400)
    texts = [t.property("text") for t in named("myListText")]
    states = [t.property("text") for t in named("myListState")]
    check(texts[:1] == ["Bill Conti - Rocky (Expanded Edition) - 2026 - 40 tracks"], f"row text: {texts}")
    check(texts[1:2] == ["Lee Holdridge - Old Gringo - 1989 - 12 tracks"], f"row text: {texts}")
    check(texts[2:] == ["Nobody - Nothing At All - 2026"], f"row text: {texts}")
    check(len(states) == 3 and states[1].startswith("Check this one"), f"the doubtful row does not say so: {states}")
    check(states[-1:] == ["Not found on TIDAL"], f"the missing row does not say so: {states}")
    # Only the sure one is ticked; the missing one has no box.
    check([c.property("checked") for c in named("myListCheck")] == [True, False], "wrong boxes ticked")
    shot("found")

    # One box, then all, then none.
    click(named("myListDownload")[0])
    check(queued == ["1"], f"queued {queued}")
    click(named("myListCheck")[1])
    check(q("myListPickedN") == 2, "ticking a box did nothing")
    click(named("myListSelectAll")[0])
    check(q("myListPickedN") == 0 and not named("myListDownload"), "UNSELECT ALL left a tick")
    click(named("myListSelectAll")[0])
    check(q("myListPickedN") == 2, "SELECT ALL missed a row")

    # The missing line, searched by hand.
    click(named("myListManualButton")[2])
    box = named("myListNeedle")
    check(len(box) == 1 and box[0].property("text") == "Nobody Nothing At All", "the manual box is not prefilled")
    if box:
        box[0].setProperty("text", "nothing much")
        click(named("myListNeedleGo")[0])
        settle(400)
        hits = [t.property("text") for t in named("myListHit")]
        check(hits == ["Nobody Special - Nothing Much - 2020 - 1 track"], f"manual hits: {hits}")
        q("myListView.positionViewAtEnd()")
        shot("manual")
        if named("myListUse"):
            click(named("myListUse")[0])
    check(q("myListModel.get(2).albumId === '4' && myListModel.get(2).picked && myListModel.get(2).chosen"),
          "USE THIS did not take the album")  # fmt: skip
    check(not named("myListNeedle"), "the manual box stayed open")
    queued.clear()
    click(named("myListDownload")[0])
    check(queued == ["1", "3", "4"], f"queued {queued}")

    # Another tab and back: everything is still there, and Back returns.
    q("openReleases()")
    settle()
    check(not named("myListPane"), "My List stayed on screen under Releases")
    q("navBack()")
    settle()
    check(q("myListOpen && !releasesOpen && navOrigin === 'mylist'"), "Back did not return to My List")
    check(q("myListModel.count") == 3 and named("myListInput")[0].property("text") == _LIST, "the list was lost")
    for flag in ("openSearch()", "openBrowse()", "openLibrary()", "openDownloadSetting()"):
        q("openMyList()")
        q(flag)
        settle()
        check(not q("myListOpen") and not named("myListPane"), f"{flag} left My List open")

    # A second search keeps what was found and chosen.
    q("openMyList()")
    settle()
    click(named("myListSearch")[0])
    check(until("!myListBusy"), "the second search never ended")
    check(q("myListModel.get(2).albumId === '4' && myListFoundN === 3"), "a second search dropped a chosen album")

    # One more tab still leaves a window that fits a small laptop.
    check(int(root.property("minimumWidth")) <= 1280, f"the header needs {root.property('minimumWidth')} px")
    mine = [w for w in warnings if "myList" in w or "ReferenceError" in w or "TypeError" in w]
    check(not mine, f"QML warnings: {mine[:5]}")
    for f in failures:
        print("FAIL", f, file=sys.stderr)
    return _EXIT_REGRESSED if failures else _EXIT_OK


if __name__ == "__main__" and "--run-scenario" in sys.argv:
    sys.exit(_run_scenario())
