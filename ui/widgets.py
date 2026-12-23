"""Widget Streamlit riutilizzabili e componenti semantici `aurora-glass` in italiano."""
from __future__ import annotations

import html

import streamlit as st

_SVG_PATHS: dict[str, str] = {
    "search": '<circle cx="11" cy="11" r="7"/><line x1="20" y1="20" x2="16.65" y2="16.65"/>',
    "document": (
        '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>'
        '<polyline points="14 2 14 8 20 8"/>'
        '<line x1="8" y1="13" x2="16" y2="13"/>'
        '<line x1="8" y1="17" x2="13" y2="17"/>'
    ),
    "bookmark": '<path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/>',
    "history": (
        '<circle cx="12" cy="12" r="9"/>'
        '<polyline points="12 7 12 12 15.5 14"/>'
    ),
    "user": (
        '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/>'
        '<circle cx="12" cy="7" r="4"/>'
    ),
    "settings": (
        '<circle cx="12" cy="12" r="3"/>'
        '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06'
        'a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09'
        'a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06'
        'a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09'
        'a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06'
        'a1.65 1.65 0 0 0 1.82.33h.01a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09'
        'a1.65 1.65 0 0 0 1 1.51h.01a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06'
        'a1.65 1.65 0 0 0-.33 1.82v.01a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09'
        'a1.65 1.65 0 0 0-1.51 1z"/>'
    ),
    "chart": (
        '<line x1="18" y1="20" x2="18" y2="10"/>'
        '<line x1="12" y1="20" x2="12" y2="4"/>'
        '<line x1="6" y1="20" x2="6" y2="14"/>'
    ),
    "info": (
        '<circle cx="12" cy="12" r="9"/>'
        '<line x1="12" y1="16" x2="12" y2="12"/>'
        '<line x1="12" y1="8" x2="12.01" y2="8"/>'
    ),
    "wallet": (
        '<rect x="2" y="6" width="20" height="14" rx="2"/>'
        '<path d="M16 13h2"/>'
        '<path d="M2 10h20"/>'
    ),
    "clock": '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15 15"/>',
    "calendar": (
        '<rect x="3" y="4" width="18" height="18" rx="2"/>'
        '<line x1="16" y1="2" x2="16" y2="6"/>'
        '<line x1="8" y1="2" x2="8" y2="6"/>'
        '<line x1="3" y1="10" x2="21" y2="10"/>'
    ),
    "list": (
        '<line x1="8" y1="6" x2="21" y2="6"/>'
        '<line x1="8" y1="12" x2="21" y2="12"/>'
        '<line x1="8" y1="18" x2="21" y2="18"/>'
        '<line x1="3" y1="6" x2="3.01" y2="6"/>'
        '<line x1="3" y1="12" x2="3.01" y2="12"/>'
        '<line x1="3" y1="18" x2="3.01" y2="18"/>'
    ),
    "flame": (
        '<path d="M12 2c.5 3.5-2 5.5-2 8.5a4 4 0 0 0 8 0c0-3-2-5.5-3.5-7'
        '-.2 1.8-1.2 2.8-2.5 2.5C12.5 4.5 12.2 3.2 12 2z"/>'
        '<path d="M8.5 14.5A5.5 5.5 0 0 0 12 22a6 6 0 0 0 6-6c0-1.6-.6-3-1.5-4.2"/>'
    ),
    "check": (
        '<rect x="3" y="3" width="18" height="18" rx="3"/>'
        '<polyline points="8.5 12.5 11 15 16 9.5"/>'
    ),
    "lock": (
        '<rect x="5" y="11" width="14" height="10" rx="2"/>'
        '<path d="M8 11V7a4 4 0 0 1 8 0v4"/>'
    ),
    "sparkles": (
        '<path d="M12 3l1.8 4.8L18.5 9.5l-4.7 1.7L12 16l-1.8-4.8L5.5 9.5l4.7-1.7z"/>'
    ),
}


def svg_icon(name: str, size: int = 18) -> str:
    """Restituisce un'icona SVG minimale in linea (`stroke=currentColor`)."""
    body = _SVG_PATHS.get(name, _SVG_PATHS["info"])
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true">{body}</svg>'
    )


def multiselect(label, options, **kwargs):
    """st.multiselect con segnaposto in italiano (di default Streamlit scrive 'Choose options')."""
    kwargs.setdefault("placeholder", "Scegli una o più voci")
    return st.multiselect(label, options, **kwargs)


def page_header_html(title: str, subtitle: str | None = None, icon: str | None = None) -> str:
    """HTML semantico per l'intestazione di pagina (singolo contenitore `<div>`)."""
    icon_part = (
        f'<span class="junto-page-header-icon">{svg_icon(icon, size=24)}</span>'
        if icon
        else ""
    )
    sub_part = f'<div class="junto-page-sub">{html.escape(subtitle)}</div>' if subtitle else ""
    return (
        '<div>'
        f'<div class="junto-page-header">{icon_part}'
        f'<h1 class="junto-page-title">{html.escape(title)}</h1></div>'
        f'{sub_part}'
        '</div>'
    )


def render_page_header(title: str, subtitle: str | None = None, icon: str | None = None) -> None:
    """Mostra l'intestazione di pagina con stile `aurora-glass`."""
    st.markdown(page_header_html(title, subtitle=subtitle, icon=icon), unsafe_allow_html=True)


def discrete_progress_html(
    title: str,
    badge_text: str,
    current: int,
    total: int,
    footnote: str | None = None,
    inline: bool = False,
) -> str:
    """
    Barra di avanzamento discreta a segmenti (Digest a 10 segmenti, Wizard a 5 segmenti).
    Espone `role="progressbar"` e attributi ARIA per accessibilità e test automatici.
    """
    safe_total = max(int(total), 1)
    safe_current = max(0, min(int(current), safe_total))
    segments: list[str] = []
    for i in range(safe_total):
        if i < safe_current - 1:
            cls = "junto-progress-segment junto-progress-segment--done"
        elif i == safe_current - 1 and safe_current > 0:
            cls = "junto-progress-segment junto-progress-segment--active"
        else:
            cls = "junto-progress-segment"
        segments.append(f'<span class="{cls}"></span>')

    foot_html = ""
    if footnote:
        foot_html = (
            '<div class="junto-progress-foot">'
            f'<span class="junto-progress-foot-icon">{svg_icon("info", size=15)}</span>'
            f'<span>{html.escape(footnote)}</span>'
            '</div>'
        )

    card_cls = "junto-progress-card junto-progress-card--inline" if inline else "junto-progress-card"
    return (
        f'<div class="{card_cls}">'
        '<div class="junto-progress-head">'
        f'<span class="junto-progress-title">{html.escape(title)}</span>'
        f'<span class="junto-progress-pill">{html.escape(badge_text)}</span>'
        '</div>'
        f'<div class="junto-progress-segments" role="progressbar" '
        f'aria-valuemin="0" aria-valuemax="{safe_total}" aria-valuenow="{safe_current}" '
        f'aria-label="{html.escape(badge_text)}">'
        f'{"".join(segments)}'
        '</div>'
        f'{foot_html}'
        '</div>'
    )


def render_discrete_progress(
    title: str,
    badge_text: str,
    current: int,
    total: int,
    footnote: str | None = None,
    inline: bool = False,
) -> None:
    """Mostra la barra discreta a segmenti in stile `aurora-glass`."""
    st.markdown(
        discrete_progress_html(
            title=title,
            badge_text=badge_text,
            current=current,
            total=total,
            footnote=footnote,
            inline=inline,
        ),
        unsafe_allow_html=True,
    )


def kpi_card_html(label: str, value: str | int, icon: str | None = None) -> str:
    """Restituisce l'HTML di una KPI card in stile `aurora-glass`."""
    icon_html = f'<span class="junto-kpi-icon">{svg_icon(icon, size=16)}</span>' if icon else ""
    return (
        '<div class="junto-kpi-card">'
        '<div class="junto-kpi-head">'
        f'<span class="junto-kpi-label">{html.escape(label)}</span>'
        f'{icon_html}'
        '</div>'
        f'<div class="junto-kpi-value">{html.escape(str(value))}</div>'
        '</div>'
    )


def render_kpi_card(label: str, value: str | int, icon: str | None = None) -> None:
    """Mostra una KPI card in stile `aurora-glass`."""
    st.markdown(kpi_card_html(label, value, icon=icon), unsafe_allow_html=True)


def empty_state_html(icon: str, title: str, description: str) -> str:
    """Restituisce l'HTML di uno stato vuoto in stile Light Frosted Glass."""
    icon_content = svg_icon(icon, size=24) if icon in _SVG_PATHS else html.escape(icon)
    return (
        '<div class="junto-empty-state">'
        f'<div class="junto-empty-icon">{icon_content}</div>'
        f'<div class="junto-empty-title">{html.escape(title)}</div>'
        f'<div class="junto-empty-desc">{html.escape(description)}</div>'
        '</div>'
    )


def render_empty_state(icon: str, title: str, description: str) -> None:
    """Mostra uno stato vuoto espressivo in stile Light Frosted Glass."""
    st.markdown(empty_state_html(icon, title, description), unsafe_allow_html=True)
