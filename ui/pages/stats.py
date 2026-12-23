"""
Pagina Statistiche: panoramica delle valutazioni, avanzamento del modello
personalizzato e grafici trasparenti integrati nelle card `aurora-glass`.
"""
import html
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

_ROOT = Path(__file__).parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app_config import load_settings
from db.connection import get_connection
from demo.mode import is_demo_mode
from demo.store import get_demo_store
from ranking.trainer import maybe_retrain
from ui.theme.loader import get_plotly_theme
from ui.widgets import render_empty_state, render_kpi_card, render_page_header, svg_icon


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


def _render_model_card(profile_id: int, feedback_count: int, min_feedback: int) -> None:
    pct = min(100, int(round((feedback_count / max(min_feedback, 1)) * 100)))
    remaining = max(0, min_feedback - feedback_count)
    with st.container(border=True, key="ag_card_stats_model"):
        st.markdown(
            '<div>'
            f'<div class="junto-page-header" style="margin-bottom:8px;">'
            f'<span class="junto-page-header-icon">{svg_icon("sparkles", size=18)}</span>'
            '<span style="font-size:18px;font-weight:600;color:var(--text-primary);">Modello di selezione</span>'
            '</div>'
            '</div>',
            unsafe_allow_html=True,
        )
        col_desc, col_prog, col_cta = st.columns([2.3, 2.2, 1.5], vertical_alignment="center")
        with col_desc:
            st.markdown(
                f"Con almeno **{min_feedback} valutazioni** puoi addestrare il modello **personalizzato**. "
                "Il nuovo modello viene salvato solo se è più preciso del precedente. "
                "Lo usi solo dopo averlo selezionato nella pagina Profilo."
            )
        with col_prog:
            if remaining > 0:
                hint = f"Ti mancano ancora {remaining} valutazioni per sbloccare l'addestramento."
                hint_icon = svg_icon("lock", size=14)
            else:
                hint = "Soglia raggiunta: pronto per l'addestramento del modello personalizzato."
                hint_icon = svg_icon("check", size=14)
            st.markdown(
                '<div class="junto-model-progress-box">'
                '<div class="junto-model-progress-head">'
                f'<span class="junto-model-progress-count">{feedback_count} / {min_feedback} valutazioni</span>'
                f'<span class="junto-model-progress-pct">{pct}%</span>'
                '</div>'
                '<div class="junto-model-track" role="progressbar" '
                f'aria-valuemin="0" aria-valuemax="{min_feedback}" aria-valuenow="{min(feedback_count, min_feedback)}">'
                f'<div class="junto-model-fill" style="width:{pct}%;"></div>'
                '</div>'
                f'<div class="junto-model-hint"><span>{hint_icon}</span><span>{html.escape(hint)}</span></div>'
                '</div>',
                unsafe_allow_html=True,
            )
        with col_cta:
            if is_demo_mode() and feedback_count >= min_feedback:
                st.markdown(
                    '<div class="junto-status-pill junto-status-pill--info">'
                    'Solo versione completa'
                    '</div>',
                    unsafe_allow_html=True,
                )
            elif feedback_count < min_feedback:
                st.button(
                    "Addestra modello personalizzato",
                    disabled=True,
                    width="stretch",
                    key="retrain_model_btn_disabled",
                )
            elif st.button(
                "Addestra modello personalizzato",
                type="primary",
                width="stretch",
                key="retrain_model_btn",
            ):
                with st.spinner("Addestramento del modello personalizzato in corso..."):
                    try:
                        improved = maybe_retrain(profile_id, min_feedback=min_feedback)
                        if improved:
                            st.success("Modello personalizzato salvato. Per usarlo, selezionalo nella pagina Profilo.")
                        else:
                            st.info("Il nuovo modello non è più preciso di quello salvato: non è stato salvato nulla.")
                    except Exception as exc:  # noqa: BLE001
                        st.error(f"Errore durante l'addestramento: {exc}")


def run() -> None:
    render_page_header(
        "Statistiche",
        subtitle="Panoramica delle valutazioni e performance del modello",
        icon="chart",
    )

    profile_id = _get_profile_id()
    if profile_id is None:
        st.info("Seleziona un profilo.")
        return

    df = _load_feedback_df(profile_id)
    sessions_df = _load_session_df(profile_id)
    feedback_count = _get_feedback_count(profile_id)
    min_feedback_to_train = int(load_settings().get("lgbm", {}).get("min_feedback_to_train", 30))

    _render_model_card(profile_id, feedback_count, min_feedback_to_train)

    if df.empty:
        render_empty_state(
            "chart",
            "Nessun dato ancora",
            "Valuta qualche annuncio nel Digest di oggi per vedere le statistiche e l'andamento delle tue scelte.",
        )
        return

    # ── KPI top row (4 card aurora-glass a 32px) ──────────────────────────────
    liked = int((df["rating"] >= 4).sum())
    bookmarked = int(df["was_bookmarked"].sum())
    applied = int(df["was_applied"].sum())

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        render_kpi_card("Totale valutati", len(df), icon="list")
    with col2:
        render_kpi_card("Piaciuti (≥4)", liked, icon="flame")
    with col3:
        render_kpi_card("Salvati", bookmarked, icon="bookmark")
    with col4:
        render_kpi_card("Candidature", applied, icon="check")

    st.markdown('<div style="height:16px;"></div>', unsafe_allow_html=True)

    pt = get_plotly_theme()
    chart_margin = dict(l=16, r=20, t=12, b=36)
    layout_base = pt["layout"]
    axis_style = pt["axis"]

    # ── Riga grafici principali: Distribuzione dei voti + Valutazioni nel tempo
    c_left, c_right = st.columns(2)
    with c_left:
        with st.container(border=True, key="ag_card_stats_dist"):
            st.subheader("Distribuzione dei voti")
            counts_map = df["rating"].value_counts().to_dict()
            rating_rows = [{"rating": r, "label": str(r), "count": int(counts_map.get(r, 0))} for r in (1, 2, 3, 4, 5)]
            rating_df = pd.DataFrame(rating_rows)
            bar_colors = [pt["rating_colors"][r] for r in rating_df["rating"]]
            fig_dist = go.Figure(
                go.Bar(
                    x=rating_df["count"],
                    y=rating_df["label"],
                    orientation="h",
                    marker=dict(color=bar_colors, line=dict(width=0)),
                    hovertemplate="Voto %{y}: %{x} annunci<extra></extra>",
                )
            )
            fig_dist.update_layout(
                showlegend=False,
                height=300,
                margin=chart_margin,
                **layout_base,
            )
            fig_dist.update_xaxes(title=None, dtick=1, **axis_style)
            fig_dist.update_yaxes(title=None, autorange="reversed", **axis_style)
            st.plotly_chart(fig_dist, use_container_width=True, config={"displayModeBar": False})

    with c_right:
        with st.container(border=True, key="ag_card_stats_time"):
            st.subheader("Valutazioni nel tempo")
            daily_df = (
                df.groupby("rated_date")
                .size()
                .reset_index(name="count")
                .sort_values("rated_date")
            )
            daily_df["data_str"] = pd.to_datetime(daily_df["rated_date"]).dt.strftime("%d/%m")
            ordered_dates = list(dict.fromkeys(daily_df["data_str"]))
            fig_time = go.Figure()
            fig_time.add_trace(
                go.Bar(
                    x=daily_df["data_str"],
                    y=daily_df["count"],
                    name="Annunci",
                    marker=dict(color="rgba(96, 165, 250, 0.35)"),
                    hovertemplate="%{x}: %{y} valutazioni<extra></extra>",
                )
            )
            fig_time.add_trace(
                go.Scatter(
                    x=daily_df["data_str"],
                    y=daily_df["count"],
                    mode="lines+markers",
                    name="Andamento",
                    line=dict(color=pt["brand_primary"], width=2.5, shape="spline"),
                    marker=dict(color=pt["brand_primary"], size=7, line=dict(color="#FFFFFF", width=1.5)),
                    hovertemplate="%{x}: %{y} valutazioni<extra></extra>",
                )
            )
            fig_time.update_layout(
                showlegend=False,
                height=300,
                xaxis_type="category",
                xaxis_categoryarray=ordered_dates,
                margin=chart_margin,
                **layout_base,
            )
            fig_time.update_xaxes(title=None, **axis_style)
            fig_time.update_yaxes(title=None, dtick=1, **axis_style)
            st.plotly_chart(fig_time, use_container_width=True, config={"displayModeBar": False})

    # ── Riga grafici secondari: Fonti migliori + Remoto vs Presenza + Sessioni
    st.markdown('<div style="height:12px;"></div>', unsafe_allow_html=True)
    with st.container(border=True, key="ag_card_stats_src"):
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
            color_continuous_scale=pt["bar_scale"],
            range_color=[1, 5],
            labels={"source": "Fonte", "voto_medio": "Voto medio", "text": "Annunci"},
        )
        fig_src.update_traces(
            texttemplate="%{text}",
            textposition="outside",
            textfont=dict(color=pt["text_primary"]),
            cliponaxis=False,
        )
        fig_src.update_layout(
            coloraxis_showscale=False,
            yaxis_range=[0, 5.8],
            height=260,
            margin=dict(l=16, r=24, t=24, b=28),
            **layout_base,
        )
        fig_src.update_xaxes(**axis_style)
        fig_src.update_yaxes(**axis_style)
        st.plotly_chart(fig_src, use_container_width=True, config={"displayModeBar": False})

    st.markdown('<div style="height:12px;"></div>', unsafe_allow_html=True)
    col_l, col_r = st.columns(2)
    with col_l:
        with st.container(border=True, key="ag_card_stats_rem"):
            st.subheader("Remoto vs Presenza")
            remote_df = df.copy()
            remote_df["modalità"] = remote_df["is_remote"].apply(
                lambda v: "N/D" if pd.isna(v) else ("Remoto" if v else "In presenza")
            )
            remote_counts = remote_df["modalità"].value_counts().reset_index()
            remote_counts.columns = ["modalità", "count"]
            fig_rem = px.pie(
                remote_counts,
                names="modalità",
                values="count",
                hole=0.45,
                color_discrete_sequence=pt["colorway"],
            )
            fig_rem.update_traces(textposition="inside", textinfo="percent+label")
            fig_rem.update_layout(
                height=280,
                margin=dict(l=16, r=16, t=16, b=48),
                showlegend=True,
                legend=dict(
                    orientation="h",
                    yanchor="top",
                    y=-0.12,
                    xanchor="center",
                    x=0.5,
                    font=dict(color=pt["text_primary"]),
                ),
                **layout_base,
            )
            st.plotly_chart(fig_rem, use_container_width=True, config={"displayModeBar": False})

    with col_r:
        with st.container(border=True, key="ag_card_stats_sess"):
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
                    color_discrete_sequence=[pt["brand_primary"], pt["brand_accent"]],
                    labels={"data_str": "Data", "value": "Annunci", "variable": ""},
                )
                fig_sess.update_layout(
                    height=280,
                    xaxis_type="category",
                    margin=dict(l=16, r=16, t=44, b=28),
                    legend=dict(
                        orientation="h",
                        yanchor="bottom",
                        y=1.02,
                        xanchor="center",
                        x=0.5,
                        font=dict(color=pt["text_primary"]),
                    ),
                    **layout_base,
                )
                fig_sess.update_xaxes(**axis_style)
                fig_sess.update_yaxes(**axis_style)
                st.plotly_chart(fig_sess, use_container_width=True, config={"displayModeBar": False})
            else:
                st.info("Nessuna sessione registrata.")
