"""
Pagina principale: flusso di rating quotidiano (Daily Digest).

Flusso:
1. Carica o crea una ranking_session per oggi
2. Seleziona il digest via epsilon-greedy (ranking/selector.py)
3. Mostra una card alla volta con i pulsanti di rating 1–5 + skip + bookmark
4. Dopo ogni rating → scrive in feedback + aggiorna Rocchio
5. A fine sessione mostra un riepilogo
"""
import sys
import logging
from pathlib import Path
from datetime import datetime, timedelta

import streamlit as st

_ROOT = Path(__file__).parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from db.connection import get_connection
from db.logging_config import initialize_logging
from ranking.rocchio import update_profile_embedding
from ranking.selector import build_digest
from ranking.scorer import get_scores
from ui.components.job_card import render_job_card
from ingestion.query_generator import generate_queries
from ingestion.scraper import scrape_and_store
from enrichment.heuristic import tag_unprocessed_jobs
from enrichment.extractor import enrich_jobs, enrich_top_pool

# Initialize logging for UI module
initialize_logging()
logger = logging.getLogger(__name__)


# ─── helpers DB ──────────────────────────────────────────────────────────────

def _get_profile():
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute("SELECT id, model_phase, profile_text, onboarding_answers FROM user_profile LIMIT 1")
        row = cur.fetchone()
    conn.close()
    return row  # (id, model_phase, profile_text, onboarding_answers)


def _load_jobs(job_ids: list[int]) -> list[dict]:
    if not job_ids:
        return []
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, title, company, location, is_remote, job_type,
                   salary_min, salary_max, salary_currency, description,
                   url, date_posted, source,
                   heuristic_tags, enriched_keypoints, enriched_sentences, enriched_at
            FROM jobs WHERE id = ANY(%s)
            """,
            (job_ids,),
        )
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    conn.close()
    # preserva l'ordine del digest
    order = {jid: i for i, jid in enumerate(job_ids)}
    return sorted(rows, key=lambda r: order.get(r["id"], 999))


def _enrich_with_score(jobs: list[dict], scores: dict[int, float]) -> list[dict]:
    """Arricchisce ogni job dict con `match_score` (solo data-plumbing)."""
    for j in jobs:
        j["match_score"] = scores.get(j["id"])
    return jobs


def _load_profile_skills(onboarding_answers: dict) -> list[str]:
    """Estrae le skill tecniche dal profilo utente (CSV in onboarding)."""
    raw = (onboarding_answers or {}).get("skills", "") if onboarding_answers else ""
    if isinstance(raw, list):
        return [str(s).strip() for s in raw if str(s).strip()]
    return [s.strip() for s in str(raw).split(",") if s.strip()]


def _save_rating(job_id: int, rating: int, session_id: int) -> None:
    logger.info("Saving rating: job_id=%d, rating=%d, session_id=%d", job_id, rating, session_id)
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO feedback (job_id, rating, was_opened, session_id)
                VALUES (%s, %s, TRUE, %s)
                ON CONFLICT (job_id) DO UPDATE SET rating = EXCLUDED.rating, rated_at = now()
                """,
                (job_id, rating, session_id),
            )
            cur.execute(
                "UPDATE ranking_sessions SET jobs_rated = jobs_rated + 1 WHERE id = %s",
                (session_id,),
            )
        conn.commit()
        logger.debug("Rating saved and session updated")
    except Exception as exc:
        logger.error("Failed to save rating", exc_info=True)
        raise
    finally:
        conn.close()


def _save_bookmark(job_id: int, session_id: int) -> None:
    logger.debug("Bookmarking job: job_id=%d", job_id)
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO feedback (job_id, was_bookmarked, session_id)
                VALUES (%s, TRUE, %s)
                ON CONFLICT (job_id) DO UPDATE SET was_bookmarked = TRUE
                """,
                (job_id, session_id),
            )
        conn.commit()
    except Exception as exc:
        logger.error("Failed to save bookmark", exc_info=True)
        raise
    finally:
        conn.close()


def _save_skip(job_id: int) -> None:
    logger.debug("Skipping job: job_id=%d", job_id)
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO feedback (job_id, was_skipped)
                VALUES (%s, TRUE)
                ON CONFLICT (job_id) DO UPDATE SET was_skipped = TRUE
                """,
                (job_id,),
            )
        conn.commit()
    except Exception as exc:
        logger.error("Failed to save skip", exc_info=True)
        raise
    finally:
        conn.close()


def _get_or_create_session(profile_id: int, model_phase: str, n_jobs: int) -> int:
    from datetime import date
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM ranking_sessions WHERE session_date = %s LIMIT 1",
            (date.today(),),
        )
        row = cur.fetchone()
        if row:
            session_id = row[0]
        else:
            cur.execute(
                "SELECT updated_at FROM user_profile WHERE id = %s",
                (profile_id,),
            )
            pv = cur.fetchone()
            cur.execute(
                """
                INSERT INTO ranking_sessions (model_phase, jobs_shown, profile_version)
                VALUES (%s, %s, %s) RETURNING id
                """,
                (model_phase, n_jobs, pv[0] if pv else None),
            )
            session_id = cur.fetchone()[0]
    conn.commit()
    conn.close()
    return session_id


def _count_today_ratings() -> dict:
    from datetime import date
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT rating, COUNT(*) FROM feedback
            WHERE rated_at::date = %s AND rating IS NOT NULL
            GROUP BY rating
            """,
            (date.today(),),
        )
        rows = cur.fetchall()
    conn.close()
    return {int(r[0]): int(r[1]) for r in rows}


def _get_last_refresh_time() -> datetime | None:
    """Retrieves the timestamp of the last successful job scraping."""
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT MAX(scraped_at) FROM jobs"
        )
        row = cur.fetchone()
    conn.close()
    if row and row[0]:
        return row[0]
    return None


def _execute_refresh_attempt(profile_id: int, profile_text: str, onboarding_answers: dict) -> tuple[int | None, str]:
    """
    Execute the refresh pipeline and return (new_count, error_msg).
    error_msg is empty string on success, error description on failure.
    """
    try:
        new_count = _refresh_jobs(profile_id, profile_text, onboarding_answers)
        return new_count, ""
    except Exception as e:
        return None, f"❌ Errore durante l'aggiornamento: {str(e)}"


def _refresh_jobs(profile_id: int, profile_text: str, onboarding_answers: dict) -> int:
    """
    Triggers the ingestion pipeline:
    1. Generate queries from profile
    2. Scrape job listings
    3. Embed and store
    4. Heuristic-tag every job lacking tags (no LLM)
    5. LLM-enrich the current top-ranked pool (manual trigger only)
    """
    import yaml
    
    cfg_path = Path(__file__).parent.parent.parent / "config" / "settings.yaml"
    with open(cfg_path) as f:
        cfg = yaml.safe_load(f)
    
    sources = cfg.get("scraping", {}).get("sources", ["linkedin", "indeed", "glassdoor"])
    results_per_query = cfg.get("scraping", {}).get("results_per_query", 50)
    hours_old = cfg.get("scraping", {}).get("hours_old", 48)
    
    # Generate queries from profile + onboarding answers
    queries = generate_queries(profile_text, onboarding_answers)
    
    # Scrape and store
    new_count = scrape_and_store(
        queries,
        results_per_query=results_per_query,
        hours_old=hours_old,
        sites=sources
    )

    # ── enrichment (pre-computed and stored, never at render time) ───────────
    enrichment_cfg = cfg.get("enrichment", {})
    if enrichment_cfg.get("heuristic_enabled", True):
        profile_skills = _load_profile_skills(onboarding_answers)
        tag_unprocessed_jobs(profile_skills)
    if enrichment_cfg.get("llm_enabled", True):
        enrich_top_pool(profile_id, enrichment_cfg.get("max_llm_jobs", 40))

    return new_count


def _handle_refresh_button(profile_id: int, profile_text: str, onboarding_answers: dict, cfg: dict) -> None:
    """
    Handle the refresh button logic: check interval, show spinner, display result.
    """
    last_refresh = _get_last_refresh_time()
    min_interval = cfg.get("scraping", {}).get("min_refresh_interval_hours", 6)
    
    if last_refresh:
        # Handle timezone-aware datetimes
        from datetime import timezone
        now = datetime.now(timezone.utc) if last_refresh.tzinfo else datetime.now()
        last_refresh_naive = last_refresh.replace(tzinfo=None) if last_refresh.tzinfo else last_refresh
        time_since = now - last_refresh_naive
        
        if time_since < timedelta(hours=min_interval):
            st.warning(
                f"⚠️ Ultimo aggiornamento: {time_since.seconds // 3600}h fa. "
                f"Attendere almeno {min_interval}h prima di fare refresh."
            )
            return
    
    with st.spinner("🔄 Aggiornamento job in corso..."):
        new_count, error_msg = _execute_refresh_attempt(profile_id, profile_text, onboarding_answers)
    
    if error_msg:
        st.error(error_msg)
    elif new_count and new_count > 0:
        st.success(f"✅ {new_count} nuovi job aggiunti")
        # Reset digest per mostrare i nuovi job
        for key in ["digest_ids", "digest_index", "digest_session_id"]:
            st.session_state.pop(key, None)
    else:
        st.info("ℹ️ Nessun nuovo annuncio trovato")


def _ensure_jobs_enriched(jobs: list[dict]) -> list[dict]:
    """
    On-demand enrichment fallback for jobs shown outside the pre-enriched
    pool (exploration). Enriches one job at a time, right before rendering,
    and merges the stored result back into the job dicts.
    """
    missing = [j for j in jobs if not j.get("enriched_at")]
    if not missing:
        return jobs
    missing_ids = [j["id"] for j in missing]
    with st.spinner("Analizzo la descrizione..."):
        results = enrich_jobs(missing_ids)
    for j in jobs:
        if j["id"] in results:
            data = results[j["id"]]
            j["enriched_keypoints"] = data["key_points"]
            j["enriched_sentences"] = data["important_sentences"]
            j["enriched_at"] = True
    return jobs


# ─── pagina ───────────────────────────────────────────────────────────────────

def run() -> None:
    st.title("📋 Daily Digest")

    profile = _get_profile()
    if not profile:
        st.warning("Nessun profilo trovato. Completa prima l'onboarding.")
        return

    profile_id, model_phase, profile_text, onboarding_answers = profile
    
    # ── Gestione pulsante "Aggiorna job" ───────────────────────────────────────
    import yaml
    
    cfg_path = Path(__file__).parent.parent.parent / "config" / "settings.yaml"
    with open(cfg_path) as f:
        cfg = yaml.safe_load(f)
    
    if st.session_state.get("trigger_refresh"):
        st.session_state.pop("trigger_refresh", None)
        _handle_refresh_button(profile_id, profile_text, onboarding_answers, cfg)

    # Inizializza il digest per questa sessione
    if "digest_ids" not in st.session_state:
        # cache skill del profilo per il matching presentazionale
        if "profile_skills" not in st.session_state:
            st.session_state["profile_skills"] = _load_profile_skills(onboarding_answers)
        with st.spinner("Seleziono i job di oggi…"):
            digest_ids = build_digest(profile_id)
            # pre-calcolo degli score una sola volta (nessuna modifica ranking)
            try:
                scores = get_scores(profile_id)
            except Exception as exc:
                logger.warning("Score computation failed (%s); badge % nascosto", exc)
                scores = {}
            st.session_state["digest_scores"] = scores
        st.session_state.digest_ids = digest_ids
        st.session_state.digest_index = 0
        st.session_state.digest_session_id = _get_or_create_session(
            profile_id, model_phase, len(digest_ids)
        )

    digest_ids: list[int] = st.session_state.digest_ids
    idx: int = st.session_state.digest_index
    session_id: int = st.session_state.digest_session_id

    # ── gestione azioni pendenti (rating / skip / bookmark) ───────────────────
    if "pending_rating" in st.session_state:
        job_id, rating = st.session_state.pop("pending_rating")
        _save_rating(job_id, rating, session_id)
        update_profile_embedding(profile_id)
        st.session_state.digest_index += 1
        idx = st.session_state.digest_index
        st.rerun()

    if "pending_skip" in st.session_state:
        job_id = st.session_state.pop("pending_skip")
        _save_skip(job_id)
        st.session_state.digest_index += 1
        idx = st.session_state.digest_index
        st.rerun()

    if "pending_bookmark" in st.session_state:
        job_id = st.session_state.pop("pending_bookmark")
        _save_bookmark(job_id, session_id)
        st.toast("Salvato nei bookmark 🔖")

    total = len(digest_ids)
    today_ratings = _count_today_ratings()
    already_rated = sum(today_ratings.values())

    # ── sidebar stats ─────────────────────────────────────────────────────────
    with st.sidebar:
        st.caption(f"Modello: **{model_phase.upper()}**")
        daily_done = idx
        daily_total = max(total, 1)
        st.progress(min(daily_done / daily_total, 1.0), text=f"Oggi: {daily_done} / {daily_total} ✓")
        if today_ratings:
            st.divider()
            st.caption("Distribuzione di oggi")
            for r in range(5, 0, -1):
                cnt = today_ratings.get(r, 0)
                label = {5: "🔥", 4: "👍", 3: "😶", 2: "🤔", 1: "😑"}.get(r, str(r))
                st.caption(f"{label} × {cnt}")

    # ── digest completato ──────────────────────────────────────────────────────
    if idx >= total:
        st.success("Hai completato il digest di oggi! 🎉")
        ratings = _count_today_ratings()
        if ratings:
            st.subheader("Distribuzione rating di oggi")
            import pandas as pd
            df = pd.DataFrame(
                [{"rating": k, "count": v} for k, v in sorted(ratings.items())]
            )
            st.bar_chart(df.set_index("rating"))
        if st.button("🔄 Ricomincia da capo (nuova sessione)"):
            for key in ["digest_ids", "digest_index", "digest_session_id"]:
                st.session_state.pop(key, None)
            st.rerun()
        return

    # ── progress bar ──────────────────────────────────────────────────────────
    st.progress(min(daily_done / daily_total, 1.0), text=f"{daily_done} / {daily_total}")

    # ── card corrente ─────────────────────────────────────────────────────────
    current_id = digest_ids[idx]
    jobs = _load_jobs([current_id])
    if not jobs:
        st.warning("Job non trovato, salto al successivo.")
        st.session_state.digest_index += 1
        st.rerun()
        return

    # arricchisce con match_score (solo presentazione, no scoring logic)
    scores = st.session_state.get("digest_scores", {}) or {}
    _enrich_with_score(jobs, scores)

    # on-demand enrichment fallback (exploration jobs) + presentazione
    jobs = _ensure_jobs_enriched(jobs)
    variant = st.radio(
        "Presentazione card",
        options=["keypoints", "highlighted"],
        format_func={"keypoints": "Punti chiave", "highlighted": "Testo evidenziato"}.get,
        horizontal=True,
        index=0,
        key="card_variant",
    )

    render_job_card(jobs[0], show_rating=True, card_variant=variant)
