"""
Pulizia e normalizzazione del testo degli annunci prima di mostrarlo.

Gli annunci arrivano dal web con formati diversi: entità HTML (&amp;), tag (<br>, <p>),
spazi non-breaking (U+00A0), a capo spezzati dentro i paragrafi ed elenchi misti.
Qui li mappiamo in un formato standard coerente, con escape HTML sicuro prima del rendering.
"""
import html
import re

_BR = re.compile(r"<\s*br\s*/?\s*>", re.IGNORECASE)
_BLOCK_CLOSE = re.compile(r"</\s*(?:p|div|li|h[1-6]|tr)\s*>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_NBSP = re.compile(r"[\u00a0\u202f]")
_ZERO_WIDTH = re.compile(r"[\u200b\ufeff]")
_SPACES = re.compile(r"[ \t]+")
_LINE_EDGE_SPACES = re.compile(r"[ \t]*\n[ \t]*")
_BLANK_LINES = re.compile(r"\n{3,}")

_ESC_MD_RE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!:/&|~>])")
_SETEXT_RE = re.compile(r"^([-=]){3,}$")
_HR_RE = re.compile(r"^[-*_]{3,}$")
_ATX_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
_UL_RE = re.compile(r"^(?:[*+\-•◦▪‣–]|•)\s*(.+)$")
_OL_RE = re.compile(r"^(\d+)[.)]\s+(.+)$")
_BOLD_STANDALONE_RE = re.compile(r"^\*{2,3}([^*\n]+?)\*{2,3}:?$")
_BOLD_ITALIC_RE = re.compile(r"\*\*\*([^*\n]+?)\*\*\*")
_BOLD_RE = re.compile(r"\*\*([^*\n]+?)\*\*|__([^_\n]+?)__")
_ITALIC_RE = re.compile(
    r"(?<!\*)\*(?!\*)([^*\n]+?)(?<!\*)\*(?!\*)"
    r"|(?:^|(?<=[\s(]))_([^_\n]+?)_(?=$|[\s.,;:!?)])"
)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_SPACE_BEFORE_PUNCT_RE = re.compile(r"(?<=\S) +([,.;:!?\)\]])(?=$|\s|[,.;:!?\)\]])")
_SPACE_AFTER_OPEN_RE = re.compile(r"([(\[]) +(?=\S)")
_TRAILING_INNER_BOLD_ITALIC_RE = re.compile(r"\*\*\*\s+([^*\n]+?)\s*\*\*\*|\*\*\*\s*([^*\n]+?)\s+\*\*\*")
_TRAILING_INNER_BOLD_RE = re.compile(r"\*\*\s+([^*\n]+?)\s*\*\*|\*\*\s*([^*\n]+?)\s+\*\*")
_TRAILING_INNER_ITALIC_RE = re.compile(r"(?<!\*)\*\s+([^*\n]+?)\s*\*(?!\*)|(?<!\*)\*\s*([^*\n]+?)\s+\*(?!\*)")

# Nomi del modello di selezione per l'interfaccia (senza termini tecnici).
_MODEL_LABELS = {"rocchio": "base", "lgbm": "personalizzato", "lightgbm": "personalizzato"}


def model_label(phase: str | None) -> str:
    """Nome leggibile del modello di selezione: 'base' o 'personalizzato'."""
    return _MODEL_LABELS.get((phase or "").lower(), phase or "-")


def clean_text(value) -> str:
    """Testo semplice pronto per essere mostrato. Mai None."""
    if value is None:
        return ""
    s = str(value).replace("\r\n", "\n").replace("\r", "\n")
    s = _BR.sub("\n", s)          # <br> -> a capo
    s = _BLOCK_CLOSE.sub("\n", s) # </p>, </div>, </li> -> a capo prima di rimuovere i tag
    s = _TAG.sub("", s)           # tag HTML rimossi (prima di decodificare le entità)
    for _ in range(3):            # doppie codifiche (&amp;amp;) -> testo reale
        decoded = html.unescape(s)
        if decoded == s:
            break
        s = decoded
    s = _ZERO_WIDTH.sub("", s)
    s = _NBSP.sub(" ", s)
    s = _SPACES.sub(" ", s)
    s = _LINE_EDGE_SPACES.sub("\n", s)
    s = _BLANK_LINES.sub("\n\n", s)
    return s.strip()


def _strip_outer_bold(text: str) -> str:
    """Rimuove **...** esterni se avvolgono l'intera stringa (preservando eventuale ':' finale)."""
    s = text.strip()
    suffix = ":" if s.endswith(":") else ""
    core = s[:-1].strip() if suffix else s
    if core.startswith("***") and core.endswith("***") and len(core) > 6:
        return core[3:-3].strip() + suffix
    if core.startswith("**") and core.endswith("**") and len(core) > 4:
        return core[2:-2].strip() + suffix
    return s


def _is_heading_line(line: str) -> bool:
    return line.startswith("### ")


def _is_list_line(line: str) -> bool:
    return line.startswith("- ") or bool(re.match(r"^\d+\.\s+", line))


def _is_standalone_bold_header(line: str) -> bool:
    if len(line) > 80:
        return False
    m = _BOLD_STANDALONE_RE.match(line)
    if not m:
        return False
    inner = m.group(1).strip()
    return bool(inner) and not inner.endswith(".")


def _trim_inline_emphasis_spaces(line: str) -> str:
    line = _TRAILING_INNER_BOLD_ITALIC_RE.sub(
        lambda m: f"***{(m.group(1) or m.group(2)).strip()}***",
        line,
    )
    line = _TRAILING_INNER_BOLD_RE.sub(
        lambda m: f"**{(m.group(1) or m.group(2)).strip()}**",
        line,
    )
    if not _is_list_line(line):
        line = _TRAILING_INNER_ITALIC_RE.sub(
            lambda m: f"*{((m.group(1) or m.group(2)) or '').strip()}*",
            line,
        )
    return line


def normalize_description(value, already_clean: bool = False) -> str:
    """Normalizza la descrizione di un annuncio in un formato standard a blocchi."""
    if value is None:
        return ""
    if already_clean:
        s = str(value).replace("\r\n", "\n").replace("\r", "\n")
        s = _ZERO_WIDTH.sub("", s)
        s = _NBSP.sub(" ", s)
        s = _SPACES.sub(" ", s)
        s = _LINE_EDGE_SPACES.sub("\n", s)
        s = _BLANK_LINES.sub("\n\n", s).strip()
    else:
        s = clean_text(value)
    if not s:
        return ""

    s = _ESC_MD_RE.sub(r"\1", s)
    raw_lines = s.split("\n")

    # Passata 1: normalizza titoli, elenchi puntati/numerati, separatori e spazi interni a ** / *.
    parsed: list[str] = []
    for raw in raw_lines:
        line = raw.strip()
        if not line:
            parsed.append("")
            continue

        if _SETEXT_RE.match(line) and parsed and parsed[-1] and not _is_list_line(parsed[-1]):
            parsed[-1] = f"### {_strip_outer_bold(parsed[-1])}"
            continue

        if _HR_RE.match(line):
            if parsed and parsed[-1] != "":
                parsed.append("")
            continue

        h_match = _ATX_HEADING_RE.match(line)
        if h_match:
            parsed.append(f"### {_strip_outer_bold(h_match.group(2))}")
            continue

        # Evita di confondere ***bold*** o *italic* con un elenco puntato (* seguito da spazio).
        if re.match(r"^(?:\*\s+|-\s+|\+\s+|[•◦▪‣–]\s*)", line):
            ul_match = _UL_RE.match(line)
            if ul_match:
                item = _trim_inline_emphasis_spaces(ul_match.group(1).strip())
                if item:
                    parsed.append(f"- {item}")
                continue

        ol_match = _OL_RE.match(line)
        if ol_match:
            item = _trim_inline_emphasis_spaces(ol_match.group(2).strip())
            if item:
                parsed.append(f"{ol_match.group(1)}. {item}")
            continue

        parsed.append(_trim_inline_emphasis_spaces(line))

    # Passata 2: ricompone gli a capo spezzati dentro i paragrafi e separa in modo netto titoli ed elenchi.
    blocks: list[str] = []
    for line in parsed:
        if line == "":
            if blocks and blocks[-1] != "":
                blocks.append("")
            continue

        if not blocks or blocks[-1] == "":
            blocks.append(line)
            continue

        prev = blocks[-1]

        if _is_heading_line(line) or _is_list_line(line):
            if not (_is_list_line(prev) and _is_list_line(line)):
                blocks.append("")
            blocks.append(line)
            continue

        if _is_heading_line(prev):
            blocks.append("")
            blocks.append(line)
            continue

        if _is_list_line(prev):
            if line[0] in ",.;:!?)]" or line[0].islower():
                sep = "" if line[0] in ",.;:!?)]" else " "
                blocks[-1] = f"{prev}{sep}{line}"
            else:
                blocks.append("")
                blocks.append(line)
            continue

        if line[0] in ",.;:!?)]":
            blocks[-1] = f"{prev}{line}"
            continue

        if line[0].islower():
            blocks[-1] = f"{prev} {line}"
            continue

        if _is_standalone_bold_header(prev):
            blocks.append("")
            blocks.append(line)
            continue

        if prev[-1] not in ".!?:;":
            blocks[-1] = f"{prev} {line}"
            continue

        blocks.append("")
        blocks.append(line)

    joined = "\n".join(blocks)
    joined = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", joined)
    joined = _SPACE_AFTER_OPEN_RE.sub(r"\1", joined)
    joined = _BLANK_LINES.sub("\n\n", joined)
    return joined.strip()


def _format_inline_html(text: str) -> str:
    """Applica escape HTML e formatta link, grassetto e corsivo in linea."""
    escaped = html.escape(text, quote=True)
    escaped = _MD_LINK_RE.sub(
        lambda m: f'<a href="{m.group(2)}" target="_blank" rel="noopener noreferrer">{m.group(1)}</a>',
        escaped,
    )
    escaped = _BOLD_ITALIC_RE.sub(r"<strong><em>\1</em></strong>", escaped)
    escaped = _BOLD_RE.sub(lambda m: f"<strong>{m.group(1) or m.group(2)}</strong>", escaped)
    escaped = _ITALIC_RE.sub(lambda m: f"<em>{m.group(1) or m.group(2)}</em>", escaped)
    return escaped


def format_description_html(value, already_clean: bool = False) -> str:
    """Converte la descrizione normalizzata in HTML semantico uniforme e sicuro."""
    normalized = normalize_description(value, already_clean=already_clean)
    if not normalized:
        return ""

    parts: list[str] = []
    list_type: str | None = None
    list_items: list[str] = []

    def _flush_list() -> None:
        nonlocal list_type, list_items
        if list_type and list_items:
            items_html = "".join(f"<li>{_format_inline_html(item)}</li>" for item in list_items)
            parts.append(f"<{list_type}>{items_html}</{list_type}>")
        list_type = None
        list_items = []

    for block in normalized.split("\n\n"):
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue

        for line in lines:
            if line.startswith("### "):
                _flush_list()
                parts.append(f'<h4 class="junto-desc-heading">{_format_inline_html(line[4:].strip())}</h4>')
            elif line.startswith("- "):
                if list_type != "ul":
                    _flush_list()
                    list_type = "ul"
                list_items.append(line[2:].strip())
            elif re.match(r"^\d+\.\s+", line):
                if list_type != "ol":
                    _flush_list()
                    list_type = "ol"
                list_items.append(re.sub(r"^\d+\.\s+", "", line))
            else:
                _flush_list()
                if _is_standalone_bold_header(line):
                    parts.append(
                        f'<h4 class="junto-desc-heading">{_format_inline_html(_strip_outer_bold(line))}</h4>'
                    )
                else:
                    parts.append(f"<p>{_format_inline_html(line)}</p>")

        _flush_list()

    return f'<div class="junto-job-desc">{"".join(parts)}</div>'
