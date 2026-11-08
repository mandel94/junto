"""Widget Streamlit con i testi in italiano al posto di quelli di default (inglesi)."""
import streamlit as st


def multiselect(label, options, **kwargs):
    """st.multiselect con segnaposto in italiano (di default Streamlit scrive "Choose options")."""
    kwargs.setdefault("placeholder", "Scegli una o più voci")
    return st.multiselect(label, options, **kwargs)
