"""
Schermata di selezione profilo (all'avvio e dal pulsante "Cambia profilo").

Ogni profilo è un ambiente separato: scegliere un profilo carica solo i suoi
annunci, voti, statistiche e modello. Nessuno scraping parte qui: lo scraping è
lazy e si avvia dalla pagina Digest (vedi ui/pages/digest.py).
"""
import html

import streamlit as st

from db.profiles import list_profiles, set_active_profile

COLUMNS = 4


def _initials(name: str) -> str:
    parts = [p for p in name.split() if p]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[1][0]).upper()


def render_gate() -> None:
    """Mostra le card dei profili e 'Aggiungi profilo'. Chiama st.rerun dopo la scelta."""
    st.markdown(
        '<div class="junto-gate-title">Chi sta cercando lavoro?</div>'
        '<div class="junto-gate-sub">Scegli un profilo: ogni profilo ha i suoi annunci, '
        'i suoi voti e il suo modello.</div>',
        unsafe_allow_html=True,
    )

    profiles = list_profiles()
    # card dei profili + una card per "Aggiungi profilo"
    items = [("profile", p) for p in profiles] + [("add", None)]

    for row_start in range(0, len(items), COLUMNS):
        row = items[row_start:row_start + COLUMNS]
        cols = st.columns(COLUMNS)
        for col, (kind, profile) in zip(cols, row):
            with col:
                with st.container(border=True):
                    if kind == "profile":
                        name = profile.name
                        st.markdown(
                            f'<div class="junto-avatar">{html.escape(_initials(name))}</div>'
                            f'<div class="junto-gate-name">{html.escape(name)}</div>',
                            unsafe_allow_html=True,
                        )
                        st.caption(f"Modello: {profile.model_phase.upper()}")
                        if st.button("Entra", key=f"enter_{profile.id}", type="primary",
                                     use_container_width=True):
                            set_active_profile(profile.id)
                            st.rerun()
                    else:
                        st.markdown(
                            '<div class="junto-avatar junto-avatar--add">+</div>'
                            '<div class="junto-gate-name">Aggiungi profilo</div>',
                            unsafe_allow_html=True,
                        )
                        st.caption("Un nuovo profilo parte da zero, con un suo archivio di voti.")
                        if st.button("Crea", key="create_profile_btn", use_container_width=True):
                            st.session_state["creating_profile"] = True
                            st.rerun()
