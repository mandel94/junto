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
from demo.mode import is_demo_mode
from demo.store import get_demo_store
from ranking.trainer import maybe_retrain


def _load_feedback_df(profile_id: int) -> pd.DataFrame:
    if is_demo_mode():
        rows = get_demo_store().load_feedback_rows(profile_id)
        if not rows:
            return pd.DataFrame()
        df = pd.DataFrame(rows)
        df["rated_date"] = pd.to_datetime(df["rated_date"])
        return df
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
    if is_demo_mode():
        return get_demo_store().count_ratings(profile_id)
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
    if is_demo_mode():
        rows = get_demo_store().load_session_rows(profile_id)
        if not rows:
            return pd.DataFrame()
        df = pd.DataFrame(rows)
        df["session_date"] = pd.to_datetime(df["session_date"])
        return df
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
    st.subheader("🤖 Modello di selezione")
    st.markdown(
        "Con almeno "
        f"**{min_feedback_to_train} valutazioni** puoi addestrare il modello **personalizzato**. "
        "Il nuovo modello viene salvato solo se è più preciso del precedente. "
        "Lo usi solo dopo averlo selezionato nella pagina Profilo."
    )
    if is_demo_mode() and feedback_count >= min_feedback_to_train:
        st.info(
            "In questa modalità demo resta attivo il modello base in memoria. "
            "Nella versione completa in produzione puoi addestrare e salvare il modello personalizzato."
        )
    elif feedback_count < min_feedback_to_train:
        st.button(
            f"🔒 Addestra il modello personalizzato ({feedback_count}/{min_feedback_to_train} valutazioni)",
            disabled=True,
        )
        st.caption(f"Ti mancano ancora {min_feedback_to_train - feedback_count} valutazioni per sbloccarlo.")
    elif st.button(
        f"🚀 Addestra il modello personalizzato ({feedback_count} valutazioni)",
        key="retrain_model_btn",
    ):
        if profile_id:
            with st.spinner("Addestramento del modello personalizzato in corso..."):
                try:
                    improved = maybe_retrain(profile_id, min_feedback=min_feedback_to_train)
                    if improved:
                        st.success("Modello personalizzato salvato. Per usarlo, selezionalo nella pagina Profilo.")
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

    chart_margin = dict(l=20, r=36, t=32, b=32)
    transparent_bg = dict(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#111827"),
    )
    axis_style = dict(
        automargin=True,
        tickfont=dict(color="#374151"),
        title_font=dict(color="#111827"),
    )

    # ── distribuzione voti ────────────────────────────────────────────────────
    st.subheader("Distribuzione dei voti")
    rating_counts = df["rating"].value_counts().sort_index().reset_index()
    rating_counts.columns = ["rating", "count"]
    rating_counts["label"] = rating_counts["rating"].map(RATING_EMOJI)
    fig_dist = px.bar(
        rating_counts,
        x="label",
        y="count",
        color="count",
        color_continuous_scale=[[0.0, "#60A5FA"], [1.0, "#1E3A8A"]],
        labels={"label": "Voto", "count": "Numero annunci"},
    )
    fig_dist.update_traces(marker_line_color="#1D4ED8", marker_line_width=1)
    fig_dist.update_layout(showlegend=False, coloraxis_showscale=False, margin=chart_margin, **transparent_bg)
    fig_dist.update_xaxes(**axis_style)
    fig_dist.update_yaxes(**axis_style)
    st.plotly_chart(fig_dist, use_container_width=True, config={"displayModeBar": False})

    # ── voti nel tempo ────────────────────────────────────────────────────────
    st.subheader("Valutazioni nel tempo")
    time_df = (
        df.groupby(["rated_date", "rating"])
        .size()
        .reset_index(name="count")
        .sort_values("rated_date")
    )
    time_df["label"] = time_df["rating"].map(RATING_EMOJI)
    time_df["data_str"] = pd.to_datetime(time_df["rated_date"]).dt.strftime("%d/%m/%Y")
    ordered_dates = list(dict.fromkeys(time_df["data_str"]))
    fig_time = px.bar(
        time_df,
        x="data_str",
        y="count",
        color="label",
        barmode="stack",
        category_orders={"data_str": ordered_dates},
        labels={"data_str": "Data", "count": "Annunci", "label": "Voto"},
    )
    fig_time.update_layout(xaxis_type="category", margin=chart_margin, **transparent_bg)
    fig_time.update_xaxes(**axis_style)
    fig_time.update_yaxes(**axis_style)
    st.plotly_chart(fig_time, use_container_width=True, config={"displayModeBar": False})

    # ── fonti ─────────────────────────────────────────────────────────────────
    st.subheader("Fonti migliori (media voti)")
    source_df = (
        df.groupby("source")["rating"]
        .agg(["mean", "count"])
        .reset_index()
        .rename(columns={"mean": "voto_medio", "count": "annunci_valutati"})
        .sort_values("voto_medio", ascending=False)
    )
    source_df["source"] = source_df["source"].str.capitalize()
    source_df["annunci_label"] = source_df["annunci_valutati"].apply(
        lambda n: f"{n} annuncio" if n == 1 else f"{n} annunci"
    )
    fig_src = px.bar(
        source_df,
        x="source",
        y="voto_medio",
        text="annunci_label",
        color="voto_medio",
        color_continuous_scale="RdYlGn",
        range_color=[1, 5],
        labels={"source": "Fonte", "voto_medio": "Voto medio", "text": "Annunci"},
    )
    fig_src.update_traces(texttemplate="%{text}", textposition="outside", textfont=dict(color="#111827"), cliponaxis=False)
    fig_src.update_layout(coloraxis_showscale=False, yaxis_range=[0, 5.8], margin=chart_margin, **transparent_bg)
    fig_src.update_xaxes(**axis_style)
    fig_src.update_yaxes(**axis_style)
    st.plotly_chart(fig_src, use_container_width=True, config={"displayModeBar": False})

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
        fig_rem.update_traces(textposition="inside", textinfo="percent+label")
        fig_rem.update_layout(
            margin=dict(l=16, r=16, t=24, b=48),
            showlegend=True,
            legend=dict(orientation="h", yanchor="top", y=-0.12, xanchor="center", x=0.5, font=dict(color="#111827")),
            **transparent_bg,
        )
        st.plotly_chart(fig_rem, use_container_width=True, config={"displayModeBar": False})

    with col_r:
        st.subheader("Sessioni nel tempo")
        if not sessions_df.empty:
            sess_plot = sessions_df.copy().sort_values("session_date")
            sess_plot["data_str"] = pd.to_datetime(sess_plot["session_date"]).dt.strftime("%d/%m/%Y")
            sess_plot = sess_plot.rename(
                columns={"jobs_shown": "Annunci proposti", "jobs_rated": "Annunci valutati"}
            )
            fig_sess = px.bar(
                sess_plot,
                x="data_str",
                y=["Annunci proposti", "Annunci valutati"],
                barmode="group",
                labels={"data_str": "Data", "value": "Annunci", "variable": ""},
            )
            fig_sess.update_layout(
                xaxis_type="category",
                margin=dict(l=20, r=20, t=52, b=32),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="center", x=0.5, font=dict(color="#111827")),
                **transparent_bg,
            )
            fig_sess.update_xaxes(**axis_style)
            fig_sess.update_yaxes(**axis_style)
            st.plotly_chart(fig_sess, use_container_width=True, config={"displayModeBar": False})
        else:
            st.info("Nessuna sessione registrata.")
