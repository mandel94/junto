"""Pulizia e normalizzazione del testo degli annunci (entità HTML, tag, spazi, blocchi)."""
import pytest

from ui.text import clean_text, format_description_html, normalize_description


@pytest.mark.parametrize("raw, expected", [
    ("Fleet Data Management &amp; Monitoring", "Fleet Data Management & Monitoring"),
    ("Fleet Data Management & Monitoring", "Fleet Data Management & Monitoring"),
    ("Doppia &amp;amp; codifica", "Doppia & codifica"),
    ("riga uno<br>riga due", "riga uno\nriga due"),
    ("<p>Testo <b>in grassetto</b></p>", "Testo in grassetto"),
    ("<p>Primo</p><p>Secondo</p>", "Primo\nSecondo"),
    ("spazio non breaking", "spazio non breaking"),
    ("troppi   spazi", "troppi spazi"),
    ("uno\n  \n\n\ndue", "uno\n\ndue"),
    ("  bordi  ", "bordi"),
    (None, ""),
    ("", ""),
])
def test_clean_text(raw, expected):
    assert clean_text(raw) == expected


def test_clean_text_never_leaves_tags_or_entities_for_plain_names():
    out = clean_text("Iveco &amp; <i>Group</i>")
    assert "<" not in out and "&amp;" not in out


def test_normalize_description_fixes_broken_lines_and_punctuation():
    raw = (
        "**CHI SIAMO** \n\n\n  \n\n"
        "In\n **Mavriq** \n , parte di Moltiply Group, operiamo in\n"
        "**14 Paesi con oltre 8\\.500 collaboratori** \n .\n"
        "**IL TUO RUOLO**\n"
        "Cerchiamo un/a\n **Backend Engineer** \nper R\\&D e \\#1 AI."
    )
    out = normalize_description(raw)
    assert out == (
        "**CHI SIAMO**\n\n"
        "In **Mavriq**, parte di Moltiply Group, operiamo in "
        "**14 Paesi con oltre 8.500 collaboratori**.\n\n"
        "**IL TUO RUOLO**\n\n"
        "Cerchiamo un/a **Backend Engineer** per R&D e #1 AI."
    )


def test_normalize_description_handles_headings_and_lists():
    raw = (
        "**Posizione:**\n--------------\n"
        "***Python Developer***\n"
        "* Primo requisito\n"
        "• Secondo requisito\n"
        "1) Primo passo\n"
        "2) Secondo passo"
    )
    out = normalize_description(raw)
    assert "### Posizione:" in out
    assert "- Primo requisito" in out
    assert "- Secondo requisito" in out
    assert "1. Primo passo" in out
    assert "2. Secondo passo" in out


def test_format_description_html_renders_consistent_semantic_blocks():
    raw = (
        "**Competenze richieste:**\n"
        "* Esperienza **Python**\n"
        "* Approccio *agile* &amp; R\\&D\n\n"
        "Unisciti a ***Team AI***!"
    )
    html_out = format_description_html(raw)
    assert html_out.startswith('<div class="junto-job-desc">')
    assert '<h4 class="junto-desc-heading">Competenze richieste:</h4>' in html_out
    assert "<ul><li>Esperienza <strong>Python</strong></li><li>Approccio <em>agile</em> &amp; R&amp;D</li></ul>" in html_out
    assert "<p>Unisciti a <strong><em>Team AI</em></strong>!</p>" in html_out
