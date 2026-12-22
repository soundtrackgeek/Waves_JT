"""The Windows update helper waits for Waves to close, whatever is on PATH.

Field report: with a coreutils ``find`` ahead of the Windows one, the helper's
"is the app still running" check failed at once, so it swapped the install and
relaunched while the old copy was still open. The real script is run here.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

import pytest

from waves.waves_ui import updater as u


@pytest.mark.skipif(sys.platform != "win32", reason="runs the real .bat")
@pytest.mark.parametrize("layout", ["tree", "exe"])
def test_the_helper_waits_past_a_foreign_find(tmp_path, monkeypatch, layout):
    # A "find" that always fails, first on PATH, as coreutils' does here.
    shadow = tmp_path / "shadow"
    shadow.mkdir()
    fail = os.path.join(os.environ["SYSTEMROOT"], "System32", "where.exe")
    for tool in ("find", "tasklist", "ping", "robocopy"):
        shutil.copy2(fail, shadow / f"{tool}.exe")
    # Set in some shells (never in a desktop session): cmd then skips the cwd.
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    monkeypatch.setenv("PATH", f"{shadow}{os.pathsep}{os.environ['PATH']}")

    install = tmp_path / "Waves"
    install.mkdir()
    target = install / "Waves.exe"
    target.write_text("OLD")
    up = u.AppUpdater(tmp_path / "cfg", "1.0.0", repo="owner/Waves")
    up.staging_dir.mkdir(parents=True)

    app = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    real_popen, helpers = subprocess.Popen, []
    monkeypatch.setattr(u.subprocess, "Popen", lambda *a, **k: helpers.append(real_popen(*a, **k)))
    monkeypatch.setattr(u.os, "getpid", lambda: app.pid)
    # Nothing may really be launched by the test: the relaunch becomes a no-op.
    spawn = up._spawn_helper

    def no_launch(helper, *args):
        text = helper.read_bytes().replace(b'start "" "%TARGET%"', b"ver >nul")
        helper.write_bytes(text)
        spawn(helper, *args)

    monkeypatch.setattr(up, "_spawn_helper", no_launch)
    try:
        if layout == "tree":
            new = tmp_path / "Waves.new"
            new.mkdir()
            (new / "Waves.exe").write_text("NEW")
            up._arm_tree_helper(install, new, target)
        else:
            new = tmp_path / "Waves.exe.new"
            new.write_text("NEW")
            up._arm_exe_helper(target, new)
        time.sleep(3)
        assert target.read_text() == "OLD", "the helper swapped while the app was still running"
        assert helpers[0].poll() is None
    finally:
        app.kill()
        app.wait()
    helpers[0].wait(timeout=30)
    assert target.read_text() == "NEW"
    assert "app exited after" in (up.staging_dir / "update.log").read_text(errors="replace")
