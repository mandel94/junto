"""
Keyboard shortcuts handler per Junto.

Componente custom bidirezionale (declare_component + micro HTML/JS).
Cattura i seguenti tasti sulla finestra principale di Streamlit:

   1 .. 5   -> rating Likert (rate)
   S        -> bookmark
   R        -> rimanda (skip)

L'evento viene riversato in `st.session_state` usando gli STESSI
key già usati dai pulsanti della card (`pending_rating`,
`pending_skip`, `pending_bookmark`), poi si forza un `st.rerun()`.
In questo modo il consumer esistente in `digest.py` resta invariato.

Il componente va montato una sola volta per job corrente, passando
il `job_id` attivo.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional

import streamlit as st
import streamlit.components.v1 as components

logger = logging.getLogger(__name__)

_FRONTEND_DIR = str(Path(__file__).parent / "keyboard_frontend")
_component_func = components.declare_component("junto_keyboard", path=_FRONTEND_DIR)


def attach(current_job_id: int, key: str = "junto_keyboard") -> None:
    """
    Monta il listener di tastiera per il job corrente.
    Se l'utente preme un tasto riconosciuto, scrive un pending_*
    in session_state e forza un rerun.

    Parameters
    ----------
    current_job_id : id del job attualmente mostrato (letto dal digest)
    key            : component key (uno solo per pagina)
    """
    event: Optional[dict[str, Any]] = _component_func(
        job_id=current_job_id,
        key=key,
        default=None,
    )

    if not event:
        return

    etype = event.get("type")
    logger.debug("Keyboard event: type=%s job_id=%d", etype, current_job_id)

    if etype == "rate":
        rating = int(event.get("rating", 0))
        if 1 <= rating <= 5:
            st.session_state["pending_rating"] = (current_job_id, rating)
            st.rerun()
    elif etype == "bookmark":
        st.session_state["pending_bookmark"] = current_job_id
        st.rerun()
    elif etype == "skip":
        st.session_state["pending_skip"] = current_job_id
        st.rerun()