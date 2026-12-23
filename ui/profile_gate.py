"""
Schermata di selezione profilo (all'avvio e dal pulsante "Cambia profilo").

Ogni profilo è un ambiente separato: scegliere un profilo carica solo i suoi
annunci, voti, statistiche e modello. Nessuno scraping parte qui: lo scraping è
lazy e si avvia dalla pagina Digest (vedi ui/pages/digest.py).
"""
import html

import streamlit as st

from db.profiles import list_profiles, set_active_profile
from demo.mode import is_demo_mode
from ui.text import model_label
from ui.widgets import svg_icon

COLUMNS = 4
_AVATAR_VARIANTS = ("junto-avatar--v0", "junto-avatar--v1", "junto-avatar--v2")


def _initials(name: str) -> str:
    parts = [p for p in name.split() if p]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[1][0]).upper()


ENTERING_KEY = "entering_profile"


def loading_html(name: str) -> str:
    return (
        '<div>'
        f'<div class="junto-gate-title">Apro «{html.escape(name)}»</div>'
        '<div class="junto-gate-sub">Un attimo, preparo il tuo digest.</div>'
        '</div>'
    )


def render_gate() -> None:
    """
    Mostra le card dei profili e 'Nuovo profilo'. Chiama st.rerun dopo la scelta.

    Tutto sta in UN solo elemento (st.empty): quando l'app passa al digest, basta che il
    nuovo script scriva in quella posizione e l'intero gate sparisce. Con elementi sparsi,
    quelli non sovrascritti restavano sullo schermo, sbiaditi, per tutto il caricamento.
    """
    holder = st.empty()
    with holder.container():
        st.markdown(
            "<style>"
            '[data-testid="stSidebar"], [data-testid="collapsedControl"], '
            '[data-testid="stSidebarCollapsedControl"] { display: none !important; }'
            "</style>"
            '<div>'
            f'<div class="junto-gate-topbar"><span class="junto-brand-icon">{svg_icon("search", size=16)}</span>'
            '<span><strong>Junto</strong> · Agente per la ricerca di lavoro</span></div>'
            '<div class="junto-gate-title">Chi sta cercando lavoro?</div>'
            '<div class="junto-gate-sub">Scegli un profilo: ogni profilo ha i suoi annunci, '
            'i suoi voti e il suo modello.</div>'
            '</div>',
            unsafe_allow_html=True,
        )

        if flash := st.session_state.pop("flash", None):
            st.toast(flash)

        if is_demo_mode():
            from demo.ui import render_demo_gate_banner
            render_demo_gate_banner()

        profiles = list_profiles()
        # card dei profili + una card per "Nuovo profilo"
        items = [("profile", p) for p in profiles] + [("add", None)]

        for row_start in range(0, len(items), COLUMNS):
            row = items[row_start:row_start + COLUMNS]
            if len(row) < COLUMNS:
                side = COLUMNS - len(row)
                all_cols = st.columns([side] + [2] * len(row) + [side])
                cols = all_cols[1:-1]
            else:
                cols = st.columns(COLUMNS)
            for idx_in_row, (col, (kind, profile)) in enumerate(zip(cols, row)):
                with col:
                    # height="stretch": tutte le card della riga hanno la stessa altezza
                    card_key = f"ag_card_profile_{profile.id}" if kind == "profile" else "ag_card_profile_add"
                    with st.container(border=True, height="stretch", key=card_key):
                        if kind == "profile":
                            name = profile.name
                            role = str((profile.onboarding_answers or {}).get("current_role") or "").strip()
                            avatar_cls = _AVATAR_VARIANTS[(row_start + idx_in_row) % len(_AVATAR_VARIANTS)]
                            role_html = (
                                f'<div class="junto-gate-role">{html.escape(role)}</div>'
                                if role
                                else '<div class="junto-gate-role">&nbsp;</div>'
                            )
                            st.markdown(
                                '<div>'
                                f'<div class="junto-avatar {avatar_cls}">{html.escape(_initials(name))}</div>'
                                f'<div class="junto-gate-name">{html.escape(name)}</div>'
                                f'{role_html}'
                                f'<div class="junto-gate-phase">Modello {html.escape(model_label(profile.model_phase))}</div>'
                                '</div>',
                                unsafe_allow_html=True,
                            )
                            if st.button("Entra", key=f"enter_{profile.id}", type="primary",
                                         width="stretch"):
                                set_active_profile(profile.id)
                                st.session_state[ENTERING_KEY] = name
                                st.rerun()
                        else:
                            st.markdown(
                                '<div>'
                                '<div class="junto-avatar junto-avatar--add">+</div>'
                                '<div class="junto-gate-name">Nuovo profilo</div>'
                                '<div class="junto-gate-role">Configurazione guidata</div>'
                                '<div class="junto-gate-phase">&nbsp;</div>'
                                '</div>',
                                unsafe_allow_html=True,
                            )
                            st.button(
                                "+ Crea profilo",
                                key="create_profile_btn",
                                width="stretch",
                                on_click=lambda: st.session_state.__setitem__("creating_profile", True),
                            )
