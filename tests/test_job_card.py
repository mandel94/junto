"""Mapping della percentuale assoluta di affinità verso la classe del badge e rendering testo."""
import pytest

from ui.components import job_card
from ui.components.job_card import _show_description_text, match_badge_class
from ui.text import clean_text


@pytest.mark.parametrize("pct, expected", [
    (100, "junto-badge--top"),
    (75, "junto-badge--top"),
    (74, "junto-badge--mid"),
    (50, "junto-badge--mid"),
    (49, "junto-badge--muted"),
    (0, "junto-badge--muted"),
])
def test_match_badge_class_thresholds(pct, expected):
    assert match_badge_class(pct) == expected


def test_show_description_text_formats_markdown_and_escapes_html(monkeypatch):
    rendered = []
    monkeypatch.setattr(job_card.st, "markdown", lambda html_str, **kw: rendered.append(html_str))

    raw = clean_text("**Senior** *Dev* &amp; <script>alert(1)</script>")
    _show_description_text(raw)
    _show_description_text("<img src=x onerror=alert(1)>")

    assert len(rendered) == 2
    out = rendered[0]
    assert 'class="junto-job-desc"' in out
    assert "<strong>Senior</strong>" in out
    assert "<em>Dev</em>" in out
    assert "&amp;amp;" not in out
    assert "&amp;" in out
    assert "<script>" not in out
    assert "&lt;img src=x onerror=alert(1)&gt;" in rendered[1]
