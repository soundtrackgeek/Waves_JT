#!/usr/bin/env python
"""Checks a release must pass before CI spends time building it.

Every rule here guards something that cannot be repaired once people have the
build: a copy that looks for updates in the wrong repo, holds the wrong key or
reports the wrong version can never update itself.

Usage::

    python tools/release_preflight.py version
    python tools/release_preflight.py check --repo owner/name [--latest vX.Y.Z]
    WAVES_SIGNING_KEY=... python tools/release_preflight.py check-key
    python tools/release_preflight.py notes > RELEASE_NOTES.md
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _constant(root: Path, rel: str, name: str) -> str:
    match = re.search(rf'^{name} = "([^"]*)"', (root / rel).read_text(encoding="utf-8"), re.M)
    return match.group(1) if match else ""


def app_version(root: Path = ROOT) -> str:
    return _constant(root, "waves/waves_ui/__init__.py", "__version__")


def release_notes(root: Path = ROOT) -> str:
    """The body of this version's CHANGELOG section, "" when there is none."""
    tag = f"v{app_version(root)}"
    body: list[str] = []
    inside = False
    for line in (root / "CHANGELOG.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            inside = tag in line.split()
        elif inside:
            body.append(line)
    return "\n".join(body).strip()


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.removeprefix("v").split("."))


def problems(repo: str, latest: str = "", root: Path = ROOT) -> list[str]:
    """Everything that makes this checkout unfit to release, in plain words."""
    found = []
    version = app_version(root)
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        return [f"__version__ is {version!r}, not a plain X.Y.Z number"]
    packaged = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    if packaged != version:
        found.append(f"pyproject.toml says {packaged} but waves/waves_ui/__init__.py says {version}")
    if not release_notes(root):
        found.append(f"CHANGELOG.md has no entries under a '## v{version} (YYYY-MM-DD)' heading")
    update_repo = _constant(root, "waves/waves_ui/updater.py", "REPO")
    if update_repo.lower() != repo.lower():
        found.append(f"updater.REPO is {update_repo!r}, but this release would be published to {repo!r}")
    if latest and _numbers(version) <= _numbers(latest):
        found.append(f"version {version} is not newer than the latest release {latest}, so nobody would be offered it")
    return found


def key_matches(private_pem: str, root: Path = ROOT) -> bool:
    """True when ``private_pem`` is the other half of the key built into the app."""
    # Loaded by path: importing the waves package pulls in the whole engine.
    spec = importlib.util.spec_from_file_location("_waves_signing", root / "waves/waves_ui/signing.py")
    signing = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(signing)
    probe = b"waves release preflight"
    try:
        return signing.verify(probe, signing.sign(probe, private_pem), signing.UPDATE_PUBLIC_KEY)
    except (ValueError, TypeError, IndexError):
        return False


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("version")
    sub.add_parser("notes")
    sub.add_parser("check-key")
    check = sub.add_parser("check")
    check.add_argument("--repo", required=True)
    check.add_argument("--latest", default="")
    args = parser.parse_args(argv)

    if args.command == "version":
        print(app_version())
        return 0
    if args.command == "notes":
        sys.stdout.buffer.write((release_notes() + "\n").encode("utf-8"))
        return 0
    if args.command == "check":
        found = problems(args.repo, args.latest)
    else:
        key = os.environ.get("WAVES_SIGNING_KEY", "").strip()
        if not key:
            found = ["the WAVES_SIGNING_KEY secret is not set"]
        elif not key_matches(key):
            found = ["WAVES_SIGNING_KEY does not match signing.UPDATE_PUBLIC_KEY; every update would be refused"]
        else:
            found = []
    for problem in found:
        print(f"::error::{problem}")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
