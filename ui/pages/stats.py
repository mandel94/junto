"""
Pagina Stats: grafici sulle valutazioni nel tempo, fonti, seniority.
Include il pulsante "Retrain Model" per addestrare LightGBM quando ci sono >= 30 feedback.
"""
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

_ROOT = Path(__file__).parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app_config import load_settings
from db.connection import get_connection
from ranking.trainer import maybe_retrain


def _load_feedback_df(profile_id: int) -> pd.DataFrame:
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT f.rating, f.rated_at::date AS rated_date,
                   j.source, j.is_remote, j.job_type,
                   f.was_bookmarked, f.was_applied
            FROM feedback f
            JOIN jobs j ON j.id = f.job_id
            WHERE f.profile_id = %s AND f.rating IS NOT NULL
            ORDER BY f.rated_at
            """,
            (profile_id,),
        )
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
    conn.close()
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows, columns=cols)
    df["rated_date"] = pd.to_datetime(df["rated_date"])
    return df


def _get_feedback_count(profile_id: int) -> int:
    """Returns total number of rated jobs."""
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM feedback WHERE profile_id = %s AND rating IS NOT NULL", (profile_id,))
        count = int(cur.fetchone()[0])
    conn.close()
    return count


def _get_profile_id() -> int | None:
    """ID del profilo attivo nella sessione."""
    from db.profiles import get_active_profile
    profile = get_active_profile()
    return profile.id if profile else None


def _load_session_df(profile_id: int) -> pd.DataFrame:
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT session_date, jobs_shown, jobs_rated, model_phase FROM ranking_sessions "
            "WHERE profile_id = %s ORDER BY session_date",
            (profile_id,),
        )
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
    conn.close()
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows, columns=cols)
    df["session_date"] = pd.to_datetime(df["session_date"])
    return df


def run() -> None:
    st.title("📊 Statistiche")

    profile_id = _get_profile_id()
    if profile_id is None:
        st.info("Seleziona un profilo.")
        return

    df = _load_feedback_df(profile_id)
    sessions_df = _load_session_df(profile_id)
    feedback_count = _get_feedback_count(profile_id)
    min_feedback_to_train = int(load_settings().get("lgbm", {}).get("min_feedback_to_train", 30))

    # ── Retrain Model: nel pannello principale (anche senza dati ancora) ──────
    st.subheader("🤖 Modello di ranking")
    st.markdown(
        "Con almeno "
        f"**{min_feedback_to_train} valutazioni** puoi addestrare il modello **avanzato** (LightGBM). "
        "Il nuovo modello viene salvato solo se è più preciso del precedente. "
        "Lo usi solo dopo averlo selezionato nella pagina Profilo."
    )
    if feedback_count < min_feedback_to_train:
        st.button(
            f"🔒 Addestra il modello avanzato ({feedback_count}/{min_feedback_to_train} valutazioni)",
            disabled=True,
        )
        st.caption(f"Ti mancano ancora {min_feedback_to_train - feedback_count} valutazioni per sbloccarlo.")
    elif st.button(
        f"🚀 Addestra il modello avanzato ({feedback_count} valutazioni)",
        key="retrain_model_btn",
    ):
        if profile_id:
            with st.spinner("Addestramento del modello avanzato in corso…"):
                try:
                    improved = maybe_retrain(profile_id, min_feedback=min_feedback_to_train)
                    if improved:
                        st.success("Modello avanzato salvato. Per usarlo, selezionalo nella pagina Profilo.")
                    else:
                        st.info("Il nuovo modello non è più preciso di quello salvato: non è stato salvato nulla.")
                except Exception as e:
                    st.error(f"Errore durante l'addestramento: {str(e)}")
        else:
            st.error("Profilo non trovato.")
    st.divider()

    if df.empty:
        st.info("Nessun dato ancora. Valuta qualche annuncio nel Digest di oggi per vedere le statistiche.")
        return

    RATING_EMOJI = {1: "😑 1", 2: "🤔 2", 3: "😶 3", 4: "👍 4", 5: "🔥 5"}

    # ── KPI top row ───────────────────────────────────────────────────────────
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Totale valutati", len(df))
    with col2:
        liked = int((df["rating"] >= 4).sum())
        st.metric("Piaciuti (≥4)", liked)
    with col3:
        bookmarked = int(df["was_bookmarked"].sum())
        st.metric("Salvati", bookmarked)
    with col4:
        applied = int(df["was_applied"].sum())
        st.metric("Candidature", applied)

    st.divider()

    # ── distribuzione rating ──────────────────────────────────────────────────
    st.subheader("Distribuzione dei rating")
    rating_counts = df["rating"].value_counts().sort_index().reset_index()
    rating_counts.columns = ["rating", "count"]
    rating_counts["label"] = rating_counts["rating"].map(RATING_EMOJI)
    fig_dist = px.bar(
        rating_counts,
        x="label",
        y="count",
        color="count",
        color_continuous_scale="Blues",
        labels={"label": "Rating", "count": "Numero job"},
    )
    fig_dist.update_layout(showlegend=False, coloraxis_showscale=False)
    st.plotly_chart(fig_dist)

    # ── rating nel tempo ──────────────────────────────────────────────────────
    st.subheader("Rating nel tempo")
    time_df = (
        df.groupby(["rated_date", "rating"])
        .size()
        .reset_index(name="count")
    )
    time_df["label"] = time_df["rating"].map(RATING_EMOJI)
    fig_time = px.line(
        time_df,
        x="rated_date",
        y="count",
        color="label",
        markers=True,
        labels={"rated_date": "Data", "count": "Job", "label": "Rating"},
    )
    st.plotly_chart(fig_time)

    # ── fonti ─────────────────────────────────────────────────────────────────
    st.subheader("Fonti migliori (media rating)")
    source_df = (
        df.groupby("source")["rating"]
        .agg(["mean", "count"])
        .reset_index()
        .rename(columns={"mean": "rating_medio", "count": "job_valutati"})
        .sort_values("rating_medio", ascending=False)
    )
    source_df["source"] = source_df["source"].str.capitalize()
    fig_src = px.bar(
        source_df,
        x="source",
        y="rating_medio",
        text="job_valutati",
        color="rating_medio",
        color_continuous_scale="RdYlGn",
        range_color=[1, 5],
        labels={"source": "Fonte", "rating_medio": "Rating medio", "text": "# job"},
    )
    fig_src.update_traces(texttemplate="%{text} job", textposition="outside")
    fig_src.update_layout(coloraxis_showscale=False, yaxis_range=[0, 5.5])
    st.plotly_chart(fig_src)

    # ── remoto vs presenza ────────────────────────────────────────────────────
    col_l, col_r = st.columns(2)
    with col_l:
        st.subheader("Remoto vs Presenza")
        remote_df = df.copy()
        remote_df["modalità"] = remote_df["is_remote"].apply(
            lambda v: "N/D" if pd.isna(v) else ("Remoto" if v else "In presenza")
        )
        remote_counts = remote_df["modalità"].value_counts().reset_index()
        remote_counts.columns = ["modalità", "count"]
        fig_rem = px.pie(remote_counts, names="modalità", values="count", hole=0.4)
        st.plotly_chart(fig_rem)

    with col_r:
        st.subheader("Sessioni nel tempo")
        if not sessions_df.empty:
            fig_sess = px.bar(
                sessions_df,
                x="session_date",
                y=["jobs_shown", "jobs_rated"],
                barmode="overlay",
                labels={"session_date": "Data", "value": "Job", "variable": ""},
            )
            st.plotly_chart(fig_sess)
        else:
            st.info("Nessuna sessione registrata.")
