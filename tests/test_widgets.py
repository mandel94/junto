"""Test unitari per i widget UI riutilizzabili."""
from ui.widgets import empty_state_html


def test_empty_state_html_escapes_content_and_uses_glass_classes():
    out = empty_state_html("🔍", "Titolo <script>", "Testo & dettaglio")
    assert 'class="junto-empty-state"' in out
    assert 'class="junto-empty-icon"' in out
    assert "&lt;script&gt;" in out
    assert "&amp;" in out
    assert "<script>" not in out
    assert "\u2014" not in out
