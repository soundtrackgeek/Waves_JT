"""This fork shows no donation note or button, and an upstream merge must not bring
them back."""

from __future__ import annotations

import re
from pathlib import Path

QML = Path(__file__).resolve().parent.parent / "waves" / "waves_ui" / "qml"
MAIN = (QML / "Main.qml").read_text(encoding="utf-8")


def test_no_note_opens_over_the_app():
    assert "readonly property bool noteUp: false" in MAIN
    for gone in ("supportNote", "CoffeeButton", "I need your help"):
        assert gone not in MAIN


def test_the_artist_card_stays_under_every_prompt():
    # z 1300 lifts the card over every z-1200 prompt in the overlay, and a
    # hover passes through their backdrops: only the import review may
    # have it on top.
    card = re.search(r"id: ahcCard\n(.*?)modal: false", MAIN, re.S).group(1)
    assert "z: root.ahcInReview ? 1300 : 0" in card


def test_no_page_asks_for_a_donation():
    for page in QML.glob("*.qml"):
        text = page.read_text(encoding="utf-8")
        assert "CoffeeButton" not in text and "buymeacoffee" not in text, page.name
