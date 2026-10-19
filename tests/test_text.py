"""Pulizia del testo degli annunci (entità HTML, tag, spazi)."""
import pytest

from ui.text import clean_text


@pytest.mark.parametrize("raw, expected", [
    ("Fleet Data Management &amp; Monitoring", "Fleet Data Management & Monitoring"),
    ("Fleet Data Management & Monitoring", "Fleet Data Management & Monitoring"),
    ("Doppia &amp;amp; codifica", "Doppia & codifica"),
    ("riga uno<br>riga due", "riga uno\nriga due"),
    ("<p>Testo <b>in grassetto</b></p>", "Testo in grassetto"),
    ("spazio non breaking", "spazio non breaking"),
    ("troppi   spazi", "troppi spazi"),
    ("  bordi  ", "bordi"),
    (None, ""),
    ("", ""),
])
def test_clean_text(raw, expected):
    assert clean_text(raw) == expected


def test_clean_text_never_leaves_tags_or_entities_for_plain_names():
    out = clean_text("Iveco &amp; <i>Group</i>")
    assert "<" not in out and "&amp;" not in out
