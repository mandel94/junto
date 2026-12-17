"""Widget Streamlit con i testi in italiano al posto di quelli di default (inglesi)."""
import html

import streamlit as st


def multiselect(label, options, **kwargs):
    """st.multiselect con segnaposto in italiano (di default Streamlit scrive "Choose options")."""
    kwargs.setdefault("placeholder", "Scegli una o più voci")
    return st.multiselect(label, options, **kwargs)


def empty_state_html(icon: str, title: str, description: str) -> str:
    """Restituisce l'HTML di uno stato vuoto in stile Light Frosted Glass."""
    return (
        '<div class="junto-empty-state">'
        f'<div class="junto-empty-icon">{html.escape(icon)}</div>'
        f'<div class="junto-empty-title">{html.escape(title)}</div>'
        f'<div class="junto-empty-desc">{html.escape(description)}</div>'
        '</div>'
    )


def render_empty_state(icon: str, title: str, description: str) -> None:
    """Mostra uno stato vuoto espressivo in stile Light Frosted Glass."""
    st.markdown(empty_state_html(icon, title, description), unsafe_allow_html=True)
