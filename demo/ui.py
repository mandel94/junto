"""
Componenti UI riutilizzabili per la Modalità Demo (`JUNTO_DEMO_MODE=1`).

Tutti gli stili usano classi `.junto-demo-*` definite in `ui/theme/css.py`
tramite le variabili semantiche del tema Light Frosted Glass (contrasto WCAG 2.1 AA)
e zero em dash.
"""
from __future__ import annotations

import html

import streamlit as st

from demo.store import get_demo_metadata, reset_demo_session


def _format_sectors(meta: dict) -> str:
    names = meta.get("sector_names") or [
        s.get("name", "") for s in meta.get("sectors", []) if isinstance(s, dict)
    ]
    clean = [str(n).strip() for n in names if str(n).strip()]
    return ", ".join(clean) if clean else "Tech, Data e Digital"


def render_demo_gate_banner() -> None:
    """Banner informativo chiaro sul Profile Gate in modalità demo."""
    meta = get_demo_metadata()
    total_jobs = int(meta.get("total_jobs") or 0)
    sectors = _format_sectors(meta)
    st.markdown(
        '<div class="junto-demo-callout">'
        '<div class="junto-demo-callout-head">'
        '<span class="junto-demo-pill">DEMO INTERATTIVA</span>'
        '<span class="junto-demo-callout-title">Stai esplorando Junto in modalità dimostrativa</span>'
        '</div>'
        f'<p>Questa sessione è completamente isolata nel tuo browser e usa un catalogo dimostrativo di '
        f'<strong>{total_jobs} annunci reali</strong> ({html.escape(sectors)}). '
        f'Puoi entrare in uno dei profili già pronti oppure crearne uno nuovo: ogni voto ricalcola '
        f'in tempo reale l\'affinità e l\'ordine delle proposte.</p>'
        '</div>',
        unsafe_allow_html=True,
    )
    _, col_reset, _ = st.columns([2.2, 1.6, 2.2])
    with col_reset:
        st.button(
            "↺ Ripristina demo",
            key="gate_reset_demo_btn",
            width="stretch",
            help="Ripristina i profili, i voti e i salvati iniziali di questa sessione demo.",
            on_click=reset_demo_session,
        )


def render_demo_sidebar_box() -> None:
    """Box compatto Light Frosted Glass in sidebar con stato demo e pulsante Ripristina demo."""
    meta = get_demo_metadata()
    total_jobs = int(meta.get("total_jobs") or 0)
    st.markdown(
        '<div class="junto-demo-sidebar">'
        '<div class="junto-demo-pill">DEMO INTERATTIVA</div>'
        f'<p>Catalogo dimostrativo ({total_jobs} annunci) isolato alla tua sessione. '
        'Nessuna modifica è condivisa con altri visitatori.</p>'
        '</div>',
        unsafe_allow_html=True,
    )
    st.button(
        "↺ Ripristina demo",
        key="sidebar_reset_demo_btn",
        width="stretch",
        help="Azzera voti, profili creati e filtri di questa sessione per ricominciare da capo.",
        on_click=reset_demo_session,
    )


def render_demo_wizard_notice() -> None:
    """Avviso obbligatorio nel Wizard: catalogo ristretto in demo vs ricerca live in produzione."""
    meta = get_demo_metadata()
    total_jobs = int(meta.get("total_jobs") or 0)
    sectors = _format_sectors(meta)
    st.markdown(
        '<div class="junto-demo-callout">'
        '<div class="junto-demo-callout-head">'
        '<span class="junto-demo-pill">MODALITÀ DEMO</span>'
        '<span class="junto-demo-callout-title">Catalogo dimostrativo ristretto</span>'
        '</div>'
        f'<p>Puoi creare liberamente qualsiasi profilo, ma questa demo online lavora su un '
        f'<strong>catalogo ristretto di {total_jobs} annunci di esempio</strong> nei principali '
        f'settori inclusi: <strong>{html.escape(sectors)}</strong>.</p>'
        '<p>Nella <strong>versione completa in produzione</strong>, Junto esegue ricerche automatiche '
        'in tempo reale sui portali di lavoro per qualunque ruolo o settore inserito.</p>'
        '</div>',
        unsafe_allow_html=True,
    )


def render_demo_synthesis_notice() -> None:
    """Avviso obbligatorio accanto alla Sintesi del profilo: modello deterministico vs LLM in produzione."""
    st.markdown(
        '<div class="junto-demo-callout junto-demo-callout--warn">'
        '<div class="junto-demo-callout-head">'
        '<span class="junto-demo-pill junto-demo-pill--warn">DEMO VS PRODUZIONE</span>'
        '<span class="junto-demo-callout-title">Sintesi generata con modello deterministico</span>'
        '</div>'
        '<p>In questa demo online la sintesi del profilo è generata tramite un '
        '<strong>modello deterministico</strong> per limiti di memoria e risorse del server gratuito.</p>'
        '<p>Nella <strong>versione completa in produzione</strong>, Junto utilizza un '
        '<strong>modello linguistico AI (LLM)</strong> che rielabora in modo dinamico e personalizzato '
        'il profilo imparando dai voti e dalle motivazioni scritte dall\'utente, oltre a estrarre '
        'automaticamente i punti chiave dagli annunci appena raccolti.</p>'
        '</div>',
        unsafe_allow_html=True,
    )
