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
from db.logging_config import get_scraper_logger
from ingestion.embedder import embed_texts

logger = get_scraper_logger()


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

    logger.info("Starting scrape_and_store: %d queries, sites=%s", len(queries), sites)
    conn = get_connection()
    total_new = 0

    for i, query in enumerate(queries, 1):
        logger.info("Scraping query %d/%d: '%s'", i, len(queries), query)
        try:
            df = scrape_jobs(
                site_name=sites,
                search_term=query,
                results_wanted=results_per_query,
                hours_old=hours_old,
                country_indeed="Italy",
            )
            logger.info("Scraped %d results for query '%s'", len(df), query)
        except Exception as exc:
            exc_name = type(exc).__name__
            # Check for rate limiting errors
            if "429" in str(exc) or "rate" in str(exc).lower():
                logger.warning("Rate limiting detected for query '%s': %s", query, exc_name)
            else:
                logger.warning("Scraping failed for query '%s': %s", query, exc, exc_info=True)
            continue

        new = _upsert_jobs(conn, df)
        total_new += new
        logger.info("Inserted %d new jobs from query '%s' (total so far: %d)", new, query, total_new)

    logger.info("Starting embedding calculation for new jobs")
    _embed_new_jobs(conn)
    conn.close()
    logger.info("scrape_and_store completed: %d total new jobs inserted", total_new)
    return total_new


# ─── helpers ─────────────────────────────────────────────────────────────────

def _upsert_jobs(conn, df: pd.DataFrame) -> int:
    """Inserisce i job, salta i duplicati. Restituisce il numero di righe inserite."""
    logger.debug("Starting upsert of %d job records", len(df))
    inserted = 0
    duplicates = 0
    invalid = 0
    nat_converted = 0  # Track NaT → NULL conversions
    
    with conn.cursor() as cur:
        for idx, row in df.iterrows():
            external_id = str(row.get("id") or "").strip()
            if not external_id:
                invalid += 1
                continue

            title = str(row.get("title") or "")[:500]
            if not title:
                invalid += 1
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
            posted, nat_found = _to_date(row.get("date_posted"))
            if nat_found:
                nat_converted += 1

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
            else:
                duplicates += 1

    conn.commit()
    log_msg = f"Upsert complete: {inserted} inserted, {duplicates} duplicates, {invalid} invalid"
    if nat_converted > 0:
        log_msg += f", {nat_converted} NaT→NULL conversions"
    logger.debug(log_msg)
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
        logger.debug("No jobs without embeddings found")
        return

    logger.info("Computing embeddings for %d jobs", len(rows))
    ids = [r[0] for r in rows]
    texts = [
        f"passage: {r[1] or ''} {r[2] or ''} {(r[3] or '')[:512]}"
        for r in rows
    ]
    
    try:
        embeddings = embed_texts(texts)
        logger.debug("Embeddings computed successfully")
    except Exception as exc:
        logger.error("Failed to compute embeddings", exc_info=True)
        raise

    with conn.cursor() as cur:
        for job_id, emb in zip(ids, embeddings):
            cur.execute(
                "UPDATE jobs SET embedding = %s WHERE id = %s",
                (emb.tolist(), job_id),
            )
    conn.commit()
    logger.info("Saved embeddings for %d jobs", len(ids))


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
    """
    Converts value to date object. Returns (date_value, nat_found).
    nat_found=True when a pandas NaT was converted to None.
    """
    if val is None:
        return None, False
    
    # Gestisci pandas NaT
    import pandas as pd
    if pd.isna(val):  # Questo cattura NaT, NaN, None insieme
        return None, True  # Signal that NaT was found and converted
    
    if hasattr(val, "date"):
        return val.date(), False
    if isinstance(val, date_type):
        return val, False
    try:
        return pd.to_datetime(val).date(), False
    except Exception:
        return None, False
