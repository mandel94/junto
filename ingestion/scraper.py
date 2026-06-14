"""
Scraper: chiama python-jobspy con una lista di query e salva i nuovi job in PostgreSQL.
I job duplicati (stessa external_id) vengono ignorati silenziosamente.
Dopo l'insert, calcola gli embedding per i nuovi record senza embedding.
"""
import logging
from datetime import date as date_type

import pandas as pd
from jobspy import scrape_jobs

from db.connection import get_connection
from ingestion.embedder import embed_texts

logger = logging.getLogger(__name__)


def scrape_and_store(
    queries: list[str],
    results_per_query: int = 50,
    hours_old: int = 48,
    sites: list[str] | None = None,
) -> int:
    """
    Scrapa le query fornite e salva i nuovi annunci nel DB.
    Restituisce il numero di nuovi job inseriti.
    """
    if sites is None:
        sites = ["linkedin", "indeed", "glassdoor"]

    conn = get_connection()
    total_new = 0

    for query in queries:
        logger.info("Scraping query: %s", query)
        try:
            df = scrape_jobs(
                site_name=sites,
                search_term=query,
                results_wanted=results_per_query,
                hours_old=hours_old,
                country_indeed="Italy",
            )
        except Exception as exc:
            logger.warning("Scraping fallita per '%s': %s", query, exc)
            continue

        new = _upsert_jobs(conn, df)
        total_new += new
        logger.info("  → %d nuovi job da '%s'", new, query)

    _embed_new_jobs(conn)
    conn.close()
    return total_new


# ─── helpers ─────────────────────────────────────────────────────────────────

def _upsert_jobs(conn, df: pd.DataFrame) -> int:
    """Inserisce i job, salta i duplicati. Restituisce il numero di righe inserite."""
    inserted = 0
    with conn.cursor() as cur:
        for _, row in df.iterrows():
            external_id = str(row.get("id") or "").strip()
            if not external_id:
                continue

            title = str(row.get("title") or "")[:500]
            if not title:
                continue

            source = str(row.get("site") or "unknown")[:50]
            company = _truncate(row.get("company"), 255)
            location = _truncate(row.get("location"), 255)
            is_remote = _to_bool(row.get("is_remote"))
            job_type = _truncate(row.get("job_type"), 50)
            salary_min = _to_float(row.get("min_amount"))
            salary_max = _to_float(row.get("max_amount"))
            salary_currency = _truncate(row.get("currency"), 10)
            description = str(row.get("description") or "") or None
            url = str(row.get("job_url") or "") or None
            posted = _to_date(row.get("date_posted"))

            cur.execute(
                """
                INSERT INTO jobs (
                    source, external_id, title, company, location, is_remote,
                    job_type, salary_min, salary_max, salary_currency,
                    description, url, date_posted
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (external_id) DO NOTHING
                """,
                (
                    source, external_id, title, company, location, is_remote,
                    job_type, salary_min, salary_max, salary_currency,
                    description, url, posted,
                ),
            )
            if cur.rowcount > 0:
                inserted += 1

    conn.commit()
    return inserted


def _embed_new_jobs(conn, batch_size: int = 200) -> None:
    """Calcola e salva gli embedding per i job senza embedding."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, title, company, description FROM jobs WHERE embedding IS NULL LIMIT %s",
            (batch_size,),
        )
        rows = cur.fetchall()

    if not rows:
        return

    ids = [r[0] for r in rows]
    texts = [
        f"passage: {r[1] or ''} {r[2] or ''} {(r[3] or '')[:512]}"
        for r in rows
    ]
    embeddings = embed_texts(texts)

    with conn.cursor() as cur:
        for job_id, emb in zip(ids, embeddings):
            cur.execute(
                "UPDATE jobs SET embedding = %s WHERE id = %s",
                (emb.tolist(), job_id),
            )
    conn.commit()
    logger.info("Calcolati embedding per %d job.", len(ids))


# ─── type helpers ─────────────────────────────────────────────────────────────

def _truncate(val, max_len: int) -> str | None:
    if val is None or (isinstance(val, float) and val != val):
        return None
    return str(val)[:max_len]


def _to_bool(val) -> bool | None:
    if val is None:
        return None
    return bool(val)


def _to_float(val) -> float | None:
    try:
        return float(val) if val is not None else None
    except (ValueError, TypeError):
        return None


def _to_date(val):
    if val is None:
        return None
    if hasattr(val, "date"):
        return val.date()
    if isinstance(val, date_type):
        return val
    try:
        import pandas as pd
        return pd.to_datetime(val).date()
    except Exception:
        return None
