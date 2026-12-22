"""This fork's own release path: .github/workflows/release.yml, the Windows
installer and the checks that run before a build."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tools import release_preflight as preflight
from waves.waves_ui import signing
from waves.waves_ui import updater as u

ROOT = Path(__file__).resolve().parent.parent
REPO = "soundtrackgeek/Waves_JT"
WORKFLOW = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
INSTALLER = (ROOT / "packaging/windows/waves.iss").read_text(encoding="utf-8")


def _asset(key: str) -> str:
    return re.search(rf"^  {key}: (\S+)$", WORKFLOW, re.M).group(1)


def test_this_checkout_can_be_released():
    assert preflight.problems(REPO) == []
    assert u.REPO == REPO


@pytest.mark.parametrize("installer_first", [True, False])
def test_the_updater_takes_the_zip_and_never_the_installer(installer_first):
    names = [_asset("SETUP"), _asset("ZIP"), "SHA256SUMS", "SHA256SUMS.sig"]
    assets = [{"name": n, "browser_download_url": n} for n in (names if installer_first else reversed(names))]
    assert u._select_asset(assets, "windows", "amd64")[0] == _asset("ZIP")


@pytest.mark.parametrize("name", ["waves_windows-x64_setup.exe", "waves_windows-x64-setup.exe", "Waves-Setup-x64.exe"])
def test_an_installer_alone_is_not_an_update(name):
    assert u._select_asset([{"name": name, "browser_download_url": name}], "windows", "amd64") == ("", "", None)


def test_the_installer_is_built_under_the_name_the_workflow_uploads():
    assert f"OutputBaseFilename={_asset('SETUP').removesuffix('.exe')}\n" in INSTALLER


def test_the_installer_goes_where_the_updater_can_swap_the_folder():
    assert "PrivilegesRequired=lowest\n" in INSTALLER
    assert "DefaultDirName={localappdata}\\Programs\\Waves\n" in INSTALLER


def _checkout(tmp_path: Path, **change: str) -> Path:
    values = {"app": "1.2.3", "packaged": "1.2.3", "heading": "## x v1.2.3 (2026-01-01)", "repo": REPO, **change}
    files = {
        "waves/waves_ui/__init__.py": f'__version__ = "{values["app"]}"\n',
        "waves/waves_ui/updater.py": f'REPO = "{values["repo"]}"\n',
        "pyproject.toml": f'[project]\nversion = "{values["packaged"]}"\n',
        "CHANGELOG.md": f"# Log\n\n{values['heading']}\n\n### Fixed\n\n- One.\n\n## x v1.2.2 (2025-01-01)\n\n- Old.\n",
    }
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    return tmp_path


def test_a_good_checkout_passes_and_gives_only_its_own_notes(tmp_path):
    root = _checkout(tmp_path)
    assert preflight.problems(REPO, "v1.2.2", root) == []
    assert preflight.release_notes(root) == "### Fixed\n\n- One."


@pytest.mark.parametrize(
    ("change", "latest", "word"),
    [
        ({"packaged": "1.2.2"}, "", "pyproject.toml"),
        ({"heading": "## x v1.2.30 (2026-01-01)"}, "", "CHANGELOG.md"),
        ({"repo": "iamprivacy/Waves"}, "", "updater.REPO"),
        ({"app": "1.2.3rc1"}, "", "__version__"),
        ({}, "v1.2.10", "not newer"),
        ({}, "v1.2.3", "not newer"),
    ],
)
def test_a_release_that_would_break_updates_is_stopped(tmp_path, change, latest, word):
    found = preflight.problems(REPO, latest, _checkout(tmp_path, **change))
    assert len(found) == 1 and word in found[0]


def test_only_the_matching_signing_key_is_accepted(tmp_path):
    public, private = signing.keygen()
    source = (ROOT / "waves/waves_ui/signing.py").read_text(encoding="utf-8")
    target = tmp_path / "waves/waves_ui/signing.py"
    target.parent.mkdir(parents=True)
    target.write_text(source.replace(signing.UPDATE_PUBLIC_KEY, public), encoding="utf-8")
    assert preflight.key_matches(private, tmp_path)
    assert not preflight.key_matches(signing.keygen()[1], tmp_path)
    assert not preflight.key_matches("not a key", tmp_path)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows DLL search")
def test_a_library_on_path_is_never_loaded(tmp_path):
    """In a process of its own: the setting cannot be undone."""
    import _ctypes

    (tmp_path / "waves_foreign.dll").write_bytes(Path(_ctypes.__file__).read_bytes())
    probe = (
        "import ctypes\n"
        "load = ctypes.WinDLL('kernel32').LoadLibraryW\n"
        "load.restype = ctypes.c_void_p\n"
        "from waves.waves_ui.app import _ignore_dlls_on_path\n"
        "{}\n"
        "print(bool(load('waves_foreign.dll')))\n"
    )
    env = {**os.environ, "PATH": f"{tmp_path};{os.environ['PATH']}"}

    def loads(call: str) -> str:
        out = subprocess.run([sys.executable, "-c", probe.format(call)], env=env, capture_output=True, text=True)
        return out.stdout.strip()

    assert loads("") == "True", "the probe library must load without the guard"
    assert loads("_ignore_dlls_on_path()") == "False"
