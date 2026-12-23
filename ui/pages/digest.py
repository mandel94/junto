"""
Pagina principale: flusso di rating quotidiano (Daily Digest).

Flusso:
1. Carica o crea una ranking_session per oggi
2. Seleziona il digest via epsilon-greedy (ranking/selector.py)
3. Mostra una card alla volta con i pulsanti di rating 1–5 + rimanda + salva
4. Dopo ogni rating → scrive in feedback + aggiorna Rocchio (annullabile)
5. Se il digest è vuoto o finito, lo dice e propone "Cerca nuovi annunci"
"""
import sys
import logging
import time
from pathlib import Path
from datetime import timedelta, timezone, date

import pandas as pd
import streamlit as st

_ROOT = Path(__file__).parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app_config import load_settings
from db.connection import get_connection, vec_to_list
from db.logging_config import initialize_logging
from demo.mode import is_demo_mode
from demo.store import get_demo_store
from ranking.rocchio import maybe_refresh_profile_text_in_background, update_profile_embedding
from ranking.selector import build_digest
from ranking.scorer import get_scores_with_phase, score_to_match_pct
from ui.components.job_card import render_job_card
from ui.text import model_label
from ui.widgets import render_discrete_progress, render_empty_state, render_page_header
from ingestion.refresh import (
    PHASE_LABELS, estimate, get_state as refresh_state, is_running, should_refresh,
)
from ingestion.prep_engine import engine_alive, request as request_preparation
from db.profiles import db_now, get_last_refreshed, reset_digest_state
from enrichment.background import enrich_in_background, is_pending
from enrichment.prefetch import PrefetchBuffer

# Initialize logging for UI module
initialize_logging()
logger = logging.getLogger(__name__)

# ─── helpers DB ──────────────────────────────────────────────────────────────

def _get_profile():
    """Profilo attivo della sessione: (id, model_phase, profile_text, onboarding_answers) oppure None."""
    from db.profiles import get_active_profile
    profile = get_active_profile()
    if profile is None:
        return None
    return (profile.id, profile.model_phase, profile.profile_text, profile.onboarding_answers)


def _load_jobs(job_ids: list[int]) -> list[dict]:
    if not job_ids:
        return []
    if is_demo_mode():
        return get_demo_store().load_jobs(job_ids)
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, title, company, location, is_remote, job_type,
                   salary_min, salary_max, salary_currency, description,
                   url, date_posted, source,
                   heuristic_tags, enriched_keypoints, enriched_at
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


def _enrich_with_score(
    jobs: list[dict],
    scores: dict[int, float],
    model_phase: str = "rocchio",
) -> list[dict]:
    """
    Aggiunge `match_pct` (0-100) a ogni annuncio: corrispondenza assoluta al profilo,
    calcolata direttamente dallo score del modello senza dipendere dalla dimensione del pool.
    """
    for j in jobs:
        s = scores.get(j["id"])
        if s is None:
            j["match_pct"] = None
        else:
            j["match_pct"] = score_to_match_pct(s, model_phase=model_phase)
    return jobs


def _load_profile_skills(onboarding_answers: dict) -> list[str]:
    """Estrae le skill tecniche dal profilo utente (CSV in onboarding)."""
    raw = (onboarding_answers or {}).get("skills", "") if onboarding_answers else ""
    if isinstance(raw, list):
        return [str(s).strip() for s in raw if str(s).strip()]
    return [s.strip() for s in str(raw).split(",") if s.strip()]


def _snapshot_feedback(job_id: int, profile_id: int) -> dict | None:
    """Stato attuale della riga feedback, da ripristinare se l'utente annulla il voto."""
    if is_demo_mode():
        return get_demo_store().snapshot_feedback(job_id, profile_id)
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT rating, was_bookmarked, was_skipped, was_opened, rated_at,
                       like_reason, like_reason_embedding,
                       dislike_reason, dislike_reason_embedding, session_id
                FROM feedback WHERE job_id = %s AND profile_id = %s
                """,
                (job_id, profile_id),
            )
            row = cur.fetchone()
            cols = [d[0] for d in cur.description]
    finally:
        conn.close()
    if not row:
        return None
    snap = dict(zip(cols, row))
    for key in ("like_reason_embedding", "dislike_reason_embedding"):
        if snap[key] is not None:
            snap[key] = vec_to_list(snap[key])
    return snap


def _restore_feedback(job_id: int, profile_id: int, snap: dict | None, session_id: int, was_new_rating: bool) -> None:
    if is_demo_mode():
        get_demo_store().restore_feedback(job_id, profile_id, snap, session_id, was_new_rating)
        return
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            if snap is None:
                cur.execute("DELETE FROM feedback WHERE job_id = %s AND profile_id = %s", (job_id, profile_id))
            else:
                cur.execute(
                    """
                    UPDATE feedback SET rating = %s, was_bookmarked = %s, was_skipped = %s,
                        was_opened = %s, rated_at = %s, like_reason = %s,
                        like_reason_embedding = %s, dislike_reason = %s,
                        dislike_reason_embedding = %s
                    WHERE job_id = %s AND profile_id = %s
                    """,
                    (snap["rating"], snap["was_bookmarked"], snap["was_skipped"],
                     snap["was_opened"], snap["rated_at"], snap["like_reason"],
                     snap["like_reason_embedding"], snap["dislike_reason"],
                     snap["dislike_reason_embedding"], job_id, profile_id),
                )
            if was_new_rating:
                cur.execute(
                    "UPDATE ranking_sessions SET jobs_rated = GREATEST(jobs_rated - 1, 0) WHERE id = %s",
                    (session_id,),
                )
        conn.commit()
    finally:
        conn.close()


def _save_rating(job_id: int, rating: int, session_id: int, profile_id: int,
                 like_reason: str = "", dislike_reason: str = "") -> bool:
    """Salva il voto. Restituisce True se è il primo voto per questo job."""
    logger.info("Saving rating: job_id=%d, rating=%d, session_id=%d", job_id, rating, session_id)
    from ingestion.embedder import embed_single

    like_emb = None
    dislike_emb = None
    if like_reason:
        like_emb = embed_single(like_reason).tolist()
    if dislike_reason:
        dislike_emb = embed_single(dislike_reason).tolist()

    if is_demo_mode():
        return get_demo_store().save_rating(
            job_id,
            rating,
            session_id,
            profile_id,
            like_reason=like_reason,
            dislike_reason=dislike_reason,
            like_emb=like_emb,
            dislike_emb=dislike_emb,
        )

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT rating FROM feedback WHERE job_id = %s AND profile_id = %s", (job_id, profile_id))
            prev = cur.fetchone()
            is_new = prev is None or prev[0] is None
            cur.execute(
                """
                INSERT INTO feedback (job_id, profile_id, rating, was_opened, session_id,
                                      like_reason, like_reason_embedding,
                                      dislike_reason, dislike_reason_embedding)
                VALUES (%s, %s, %s, TRUE, %s, %s, %s, %s, %s)
                ON CONFLICT (profile_id, job_id) DO UPDATE SET rating = EXCLUDED.rating,
                    rated_at = now(),
                    like_reason = EXCLUDED.like_reason,
                    like_reason_embedding = EXCLUDED.like_reason_embedding,
                    dislike_reason = EXCLUDED.dislike_reason,
                    dislike_reason_embedding = EXCLUDED.dislike_reason_embedding
                """,
                (job_id, profile_id, rating, session_id,
                 like_reason or None, like_emb,
                 dislike_reason or None, dislike_emb),
            )
            if is_new:
                cur.execute(
                    "UPDATE ranking_sessions SET jobs_rated = jobs_rated + 1 WHERE id = %s",
                    (session_id,),
                )
        conn.commit()
        return is_new
    except Exception:
        logger.error("Failed to save rating", exc_info=True)
        raise
    finally:
        conn.close()


def _save_bookmark(job_id: int, session_id: int, profile_id: int) -> None:
    logger.debug("Bookmarking job: job_id=%d", job_id)
    if is_demo_mode():
        get_demo_store().save_bookmark(job_id, session_id, profile_id)
        return
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO feedback (job_id, profile_id, was_bookmarked, session_id)
                VALUES (%s, %s, TRUE, %s)
                ON CONFLICT (profile_id, job_id) DO UPDATE SET was_bookmarked = TRUE
                """,
                (job_id, profile_id, session_id),
            )
        conn.commit()
    except Exception:
        logger.error("Failed to save bookmark", exc_info=True)
        raise
    finally:
        conn.close()


def _save_skip(job_id: int, profile_id: int) -> None:
    """'Rimanda': il job non compare per `skip_cooldown_days` giorni (vedi ranking/scorer.py)."""
    logger.debug("Postponing job: job_id=%d", job_id)
    if is_demo_mode():
        get_demo_store().save_skip(job_id, profile_id)
        return
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO feedback (job_id, profile_id, was_skipped, rated_at)
                VALUES (%s, %s, TRUE, now())
                ON CONFLICT (profile_id, job_id) DO UPDATE SET was_skipped = TRUE, rated_at = now()
                """,
                (job_id, profile_id),
            )
        conn.commit()
    except Exception:
        logger.error("Failed to save skip", exc_info=True)
        raise
    finally:
        conn.close()


def _get_or_create_session(profile_id: int, model_phase: str, n_jobs: int) -> int:
    if is_demo_mode():
        return get_demo_store().get_or_create_session(profile_id, model_phase, n_jobs)
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM ranking_sessions WHERE session_date = %s AND profile_id = %s LIMIT 1",
            (date.today(), profile_id),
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
                INSERT INTO ranking_sessions (profile_id, model_phase, jobs_shown, profile_version)
                VALUES (%s, %s, %s, %s) RETURNING id
                """,
                (profile_id, model_phase, n_jobs, pv[0] if pv else None),
            )
            session_id = cur.fetchone()[0]
    conn.commit()
    conn.close()
    return session_id


def _count_today_ratings(profile_id: int) -> dict:
    if is_demo_mode():
        return get_demo_store().count_today_ratings(profile_id)
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT rating, COUNT(*) FROM feedback
            WHERE profile_id = %s AND rated_at::date = %s AND rating IS NOT NULL
            GROUP BY rating
            """,
            (profile_id, date.today()),
        )
        rows = cur.fetchall()
    conn.close()
    return {int(r[0]): int(r[1]) for r in rows}


# ─── refresh per profilo (in background) ─────────────────────────────────────

def _has_candidates(profile_id: int) -> bool:
    if is_demo_mode():
        return len(get_demo_store().candidate_job_ids(profile_id)) > 0
    from ranking.scorer import candidate_job_ids
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            return len(candidate_job_ids(cur, profile_id)) > 0
    finally:
        conn.close()


def _digest_exhausted() -> bool:
    """Digest già costruito e senza più annunci da valutare. Se non è ancora costruito, è False:
    lo costruisce la run corrente (altrimenti il fragment ricaricherebbe la pagina all'infinito)."""
    if "digest_ids" not in st.session_state:
        return False
    total = len(st.session_state.get("digest_ids", []) or [])
    return total == 0 or st.session_state.get("digest_index", 0) >= total


def _reset_digest_state() -> None:
    reset_digest_state()


def _fmt_duration(seconds: float) -> str:
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds} s"
    minutes, sec = divmod(seconds, 60)
    return f"{minutes} min {sec:02d} s"


def _progress_text(state: dict) -> tuple[float, str]:
    """(frazione 0..1, testo) della barra di ricerca: fase e tempo trascorso (stima solo nei log)."""
    label = PHASE_LABELS.get(state.get("phase"), "Cerco nuovi annunci")
    elapsed, remaining = estimate(state, time.time())
    fraction = min(max(float(state.get("progress") or 0), 0.0), 1.0)
    logger.debug(
        "Refresh progress: phase=%s progress=%.2f elapsed=%.1fs remaining_est=%s",
        state.get("phase"),
        fraction,
        elapsed,
        f"{remaining:.1f}s" if remaining is not None else "n/a",
    )
    parts = [label, f"{_fmt_duration(elapsed)} trascorsi"]
    return fraction, " · ".join(parts)


@st.fragment(run_every=3)
def _refresh_watch(profile_id: int) -> None:
    """
    Mostra l'avanzamento della ricerca (una sola barra con fase e tempo trascorso) e
    aggiorna il digest in streaming: se il digest è vuoto o finito e arrivano annunci, lo ricostruisce.
    """
    state = refresh_state(profile_id)
    if state is None:
        return
    running, queued = state.get("running"), state.get("queued")
    # Accodato o in corso ma nessun motore attivo: senza questo controllo resterebbe "In coda" per sempre
    if (running or queued) and not engine_alive():
        st.error("La ricerca non può partire in questo momento. "
                 "Il dettaglio dell'errore è nel file data/refresh/engine.log.")
        return
    if running:
        fraction, text = _progress_text(state)
        st.progress(fraction, text=text)
        if _digest_exhausted() and _has_candidates(profile_id):
            _reset_digest_state()
            st.rerun(scope="app")
        return
    if queued:
        stage = state.get("stage") or "In coda: la ricerca parte a breve"
        st.caption(stage if stage.lower().startswith("in coda") else f"In coda: {stage}")
        return
    # Scraping finito: una sola ricarica per ogni conclusione
    finished = state.get("finished_at")
    if finished is not None and st.session_state.get("refresh_reloaded") != finished:
        st.session_state["refresh_reloaded"] = finished
        if state.get("error"):
            st.error(f"Non sono riuscito ad aggiornare gli annunci: {state['error']}. "
                     "Controlla che il database e Ollama siano attivi.")
        else:
            st.session_state["refresh_summary"] = state.get("new_jobs", 0)
        if _digest_exhausted():
            _reset_digest_state()
            st.rerun(scope="app")


def _prepare_active_profile(profile_id: int) -> None:
    """
    Aprire un profilo lo porta in testa alla coda di preparazione. Una volta per selezione:
    il motore decide da solo se serve cercare nuovi annunci (limite di frequenza).
    """
    if is_demo_mode():
        return
    if st.session_state.get("prep_requested") == profile_id:
        return
    st.session_state["prep_requested"] = profile_id
    request_preparation([profile_id], priority=profile_id)


def _handle_demo_refresh(profile_id: int, cfg: dict) -> None:
    """Simula brevemente una ricerca e campiona nuovi annunci dal catalogo demo."""
    steps = [
        (0.25, "Analizzo il tuo profilo aggiornato"),
        (0.55, "Cerco nuovi annunci nel catalogo dimostrativo"),
        (0.85, "Ordino le proposte per affinità"),
    ]
    started = time.time()
    bar = st.progress(0.05, text="Avvio ricerca nel catalogo demo · 0 s trascorsi")
    for frac, label in steps:
        time.sleep(0.55)
        elapsed = time.time() - started
        bar.progress(frac, text=f"{label} · {elapsed:.1f} s trascorsi")

    res = get_demo_store().sample_new_jobs(profile_id, batch_size=20, cfg=cfg)
    bar.progress(1.0, text="Ricerca completata")
    bar.empty()

    if res["added"] > 0:
        st.session_state.pop("demo_refresh_exhausted", None)
        _reset_digest_state()
        st.session_state["flash"] = (
            f"Trovati {res['added']} nuovi annunci dal catalogo demo."
        )
        st.rerun()
    else:
        st.session_state["demo_refresh_exhausted"] = True
        st.rerun()


def _handle_refresh_button(profile_id: int, cfg: dict) -> None:
    """Pulsante manuale: in demo campiona dallo snapshot, in produzione rispetta il limite di frequenza."""
    if is_demo_mode():
        _handle_demo_refresh(profile_id, cfg)
        return
    if is_running(profile_id):
        st.info("Una ricerca è già in corso per questo profilo.")
        return
    if not should_refresh(profile_id, cfg):
        last = get_last_refreshed(profile_id)
        min_hours = float(cfg.get("scraping", {}).get("min_refresh_interval_hours", 6))
        remaining = timedelta(hours=min_hours) - (db_now() - last)
        minutes = max(int(remaining.total_seconds() // 60), 1)
        st.warning(f"Gli annunci di questo profilo sono stati aggiornati da poco. "
                   f"Puoi cercarne di nuovi tra circa {minutes // 60} h {minutes % 60} min.")
        return
    request_preparation([profile_id], priority=profile_id)
    st.toast("Ricerca avviata: i nuovi annunci compaiono qui in alto.")


def _ensure_keypoints_in_background(job: dict) -> dict:
    """
    Se l'annuncio non ha ancora i punti chiave, avvia il calcolo in background.
    Non blocca: la card mostra la descrizione grezza finché non arrivano.
    """
    if is_demo_mode():
        return job
    if not job.get("enriched_at"):
        enrich_in_background([job["id"]])
    return job


@st.fragment(run_every=3)
def _wait_for_keypoints(job_id: int) -> None:
    """Controlla ogni 3 s e ricarica la pagina quando i punti chiave sono pronti."""
    rows = _load_jobs([job_id])
    if rows and rows[0].get("enriched_at"):
        st.rerun(scope="app")
    if is_pending(job_id):
        st.caption("Preparo i punti chiave di questo annuncio: nel frattempo puoi leggere la descrizione.")


# ─── azioni: annulla / rimanda / salva ───────────────────────────────────────

def _refresh_demo_scores_live(profile_id: int, from_index: int) -> None:
    """Ricalcola affinità e ordine degli annunci rimanenti nel digest subito dopo un voto in demo."""
    if not is_demo_mode():
        return
    scores, score_phase = get_scores_with_phase(profile_id)
    st.session_state["digest_scores"] = scores
    st.session_state["digest_score_phase"] = score_phase
    ids = list(st.session_state.get("digest_ids") or [])
    if 0 <= from_index < len(ids):
        head = ids[:from_index]
        tail = sorted(ids[from_index:], key=lambda jid: scores.get(jid, -1.0), reverse=True)
        st.session_state.digest_ids = head + tail


def _handle_pending_actions(profile_id: int, session_id: int) -> None:
    """Esegue le azioni richieste dai pulsanti (voto, rimanda, salva, annulla)."""
    if st.session_state.pop("pending_undo", False):
        last = st.session_state.pop("last_action", None)
        if last:
            _restore_feedback(last["job_id"], profile_id, last["snap"], last["session_id"], last["is_new_rating"])
            if last["kind"] == "rating":
                update_profile_embedding(profile_id)
                _refresh_demo_scores_live(profile_id, last["index_before"])
            st.session_state.digest_index = last["index_before"]
            st.session_state["flash"] = "Voto annullato: l'annuncio precedente torna da valutare."
            st.rerun()

    if "pending_rating" in st.session_state:
        job_id, rating, like_reason, dislike_reason = st.session_state.pop("pending_rating")
        snap = _snapshot_feedback(job_id, profile_id)
        is_new = _save_rating(job_id, rating, session_id, profile_id, like_reason, dislike_reason)
        update_profile_embedding(profile_id)
        try:
            maybe_refresh_profile_text_in_background(profile_id, is_new_rating=is_new)
        except Exception:  # noqa: BLE001 - non deve mai bloccare il voto
            logger.debug("Background profile_text refresh skipped", exc_info=True)
        st.session_state["last_action"] = {
            "kind": "rating", "job_id": job_id, "snap": snap,
            "session_id": session_id, "is_new_rating": is_new,
            "index_before": st.session_state.digest_index,
        }
        st.session_state.digest_index += 1
        _refresh_demo_scores_live(profile_id, st.session_state.digest_index)
        _advance_buffer()
        st.rerun()

    if "pending_skip" in st.session_state:
        job_id = st.session_state.pop("pending_skip")
        snap = _snapshot_feedback(job_id, profile_id)
        _save_skip(job_id, profile_id)
        st.session_state["last_action"] = {
            "kind": "skip", "job_id": job_id, "snap": snap,
            "session_id": session_id, "is_new_rating": False,
            "index_before": st.session_state.digest_index,
        }
        st.session_state.digest_index += 1
        _advance_buffer()
        st.rerun()

    if "pending_bookmark" in st.session_state:
        job_id = st.session_state.pop("pending_bookmark")
        _save_bookmark(job_id, session_id, profile_id)
        st.toast("Annuncio salvato (lo trovi nella pagina Salvati)")


def _advance_buffer() -> None:
    buffer = st.session_state.get("prefetch_buffer")
    if buffer is not None:
        buffer.advance(st.session_state.digest_index)


# ─── pagina ───────────────────────────────────────────────────────────────────

def _render_refresh_header(profile_id, profile_text, onboarding_answers, cfg) -> None:
    demo = is_demo_mode()
    state = None if demo else refresh_state(profile_id)
    is_active = bool(state and (state.get("running") or state.get("queued")) and engine_alive())
    col_title, col_btn = st.columns([4, 2], vertical_alignment="center")
    with col_title:
        render_page_header("Digest di oggi", icon="document")
    min_hours = int(float(cfg.get("scraping", {}).get("min_refresh_interval_hours", 1)))
    help_text = (
        "Campiona un nuovo lotto di annunci affini dal catalogo dimostrativo."
        if demo
        else f"Cerca nuovi annunci per questo profilo (al massimo una volta ogni {min_hours} h)."
    )
    with col_btn:
        clicked = st.button(
            "Ricerca in corso..." if is_active else "Cerca nuovi annunci",
            icon=":material/refresh:",
            width="stretch",
            key="refresh_btn",
            disabled=is_active,
            help=help_text,
        )
    # Fuori dalla colonna: il pannello di avanzamento deve avere tutta la larghezza
    if clicked:
        _handle_refresh_button(profile_id, cfg)
    if demo and st.session_state.get("demo_refresh_exhausted"):
        st.info(
            "Hai già esplorato tutti gli annunci disponibili nel set dimostrativo per i filtri attivi. "
            "Prova ad allargare i filtri dalla pagina Impostazioni oppure clicca «↺ Ripristina demo» "
            "nella barra laterale per ricominciare da capo."
        )
    if state is not None:
        _refresh_watch(profile_id)


def _render_empty_state(message: str, profile_id: int, cfg: dict) -> None:
    render_empty_state(
        "search",
        message,
        "Gli annunci che hai già valutato, salvato o rimandato di recente non ricompaiono.",
    )
    state = None if is_demo_mode() else refresh_state(profile_id)
    is_active = bool(state and (state.get("running") or state.get("queued")) and engine_alive())
    col_l, col_btn, col_r = st.columns([2, 2, 2])
    with col_btn:
        if st.button(
            "Ricerca in corso..." if is_active else "Cerca nuovi annunci",
            icon=":material/refresh:",
            type="primary",
            width="stretch",
            disabled=is_active,
            key="empty_refresh_btn",
        ):
            _handle_refresh_button(profile_id, cfg)


def run() -> None:
    profile = _get_profile()
    if not profile:
        render_page_header("Digest di oggi", icon="document")
        st.warning("Nessun profilo selezionato. Scegline uno dalla sidebar.")
        return

    profile_id, model_phase, profile_text, onboarding_answers = profile
    cfg = load_settings()

    # Il motore prepara questo profilo per primo (vedi ingestion/prep_engine.py)
    _prepare_active_profile(profile_id)
    _render_refresh_header(profile_id, profile_text, onboarding_answers, cfg)

    # Inizializza il digest per questa sessione
    if "digest_ids" not in st.session_state:
        if "profile_skills" not in st.session_state:
            st.session_state["profile_skills"] = _load_profile_skills(onboarding_answers)
        with st.spinner("Preparo il digest di oggi. La prima volta può richiedere un minuto."):
            dcfg = cfg.get("digest", {})
            try:
                scores, score_phase = get_scores_with_phase(profile_id)
            except Exception:
                logger.warning("Score computation failed; punteggio nascosto", exc_info=True)
                scores, score_phase = {}, model_phase
            digest_ids = build_digest(
                profile_id,
                n=int(dcfg.get("n_jobs_per_session", 10)),
                epsilon=float(dcfg.get("epsilon_exploration", 0.15)),
                exploration_offset=int(dcfg.get("exploration_pool_offset", 50)),
                min_similarity=float(dcfg.get("explore_min_similarity", 0.35)),
                scores=scores,
                score_phase=score_phase,
            )
            st.session_state["digest_scores"] = scores
            st.session_state["digest_score_phase"] = score_phase
        st.session_state.digest_ids = digest_ids
        st.session_state.digest_index = 0
        st.session_state.digest_session_id = _get_or_create_session(
            profile_id, model_phase, len(digest_ids)
        )
        if not is_demo_mode() and "prefetch_buffer" not in st.session_state and digest_ids:
            pcfg = cfg.get("prefetch", {})
            buffer = PrefetchBuffer(
                job_ids=digest_ids,
                buffer_size=pcfg.get("buffer_depth", 2),
                initial_sync=pcfg.get("initial_sync_count", 2),
                max_concurrent=pcfg.get("max_concurrent", 1),
            )
            buffer.start()
            st.session_state.prefetch_buffer = buffer

    digest_ids: list[int] = st.session_state.digest_ids
    session_id: int = st.session_state.digest_session_id

    if flash := st.session_state.pop("flash", None):
        st.toast(flash)

    _handle_pending_actions(profile_id, session_id)

    idx: int = st.session_state.digest_index
    total = len(digest_ids)
    today_ratings = _count_today_ratings(profile_id)

    # ── sidebar: distribuzione voti di oggi ───────────────────────────────────
    with st.sidebar:
        if today_ratings:
            st.divider()
            st.caption("Voti dati oggi")
            for r in range(5, 0, -1):
                cnt = today_ratings.get(r, 0)
                st.caption(f"Voto {r} · {cnt}")

    # ── digest vuoto: nessun job da valutare ──────────────────────────────────
    if total == 0:
        _render_empty_state("Non ci sono annunci da valutare adesso", profile_id, cfg)
        return

    # ── digest completato ─────────────────────────────────────────────────────
    if idx >= total:
        render_empty_state(
            "check",
            f"Hai completato il digest di oggi ({total} annunci)",
            "Ottimo lavoro. Puoi cercare nuovi annunci oppure rivedere quelli che hai salvato.",
        )
        col_a, col_b, col_c = st.columns([1, 2, 2])
        with col_b:
            state = None if is_demo_mode() else refresh_state(profile_id)
            is_active = bool(state and (state.get("running") or state.get("queued")) and engine_alive())
            if st.button(
                "Ricerca in corso..." if is_active else "Cerca altri annunci",
                icon=":material/refresh:",
                type="primary",
                width="stretch",
                disabled=is_active,
                key="done_refresh_btn",
            ):
                _handle_refresh_button(profile_id, cfg)
        with col_c:
            nav_pages = st.session_state.get("_nav_pages", {})
            if "bookmarked" in nav_pages and st.button(
                "Vai ai salvati",
                icon=":material/bookmark_border:",
                width="stretch",
                key="done_saved_btn",
            ):
                st.switch_page(nav_pages["bookmarked"])
        ratings = _count_today_ratings(profile_id)
        if ratings:
            st.subheader("Voti di oggi")
            df = pd.DataFrame([{"voto": k, "annunci": v} for k, v in sorted(ratings.items())])
            st.bar_chart(df.set_index("voto"))
        return

    # ── contatore unico con barra discreta a segmenti (aurora-glass) ──────────
    render_discrete_progress(
        title="Digest di oggi",
        badge_text=f"Annuncio {idx + 1} di {total}",
        current=idx + 1,
        total=total,
        footnote="La percentuale indica quanto l'annuncio è affine al tuo profilo (da 0% a 100%).",
    )

    if "last_action" in st.session_state:
        col_u, _ = st.columns([2, 5])
        with col_u:
            if st.button(
                "Annulla l'ultimo voto",
                icon=":material/undo:",
                key="undo_btn",
                width="stretch",
                help="Riporta l'annuncio precedente nel digest e ripristina il voto precedente.",
            ):
                st.session_state["pending_undo"] = True
                st.rerun()

    # ── card corrente ─────────────────────────────────────────────────────────
    current_id = digest_ids[idx]
    jobs = _load_jobs([current_id])
    if not jobs:
        st.warning("Questo annuncio non è più disponibile e viene saltato.")
        st.session_state.digest_index += 1
        st.rerun()
        return

    scores = st.session_state.get("digest_scores", {}) or {}
    score_phase = st.session_state.get("digest_score_phase") or model_phase
    _enrich_with_score(jobs, scores, model_phase=score_phase)

    jobs[0] = _ensure_keypoints_in_background(jobs[0])
    render_job_card(jobs[0], show_rating=True)
    if not is_demo_mode() and not jobs[0].get("enriched_at") and is_pending(jobs[0]["id"]):
        _wait_for_keypoints(jobs[0]["id"])
