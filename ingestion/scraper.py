"""
Scraper: chiama python-jobspy con una lista di query e salva i nuovi job in PostgreSQL.
I job duplicati (stessa external_id) vengono ignorati silenziosamente.
Dopo l'insert, calcola gli embedding per i nuovi record senza embedding.

Supporta dry_run (nessuna scrittura DB) e salvataggio raw DataFrame in data/raw/.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import logging
import threading
import time
from datetime import date as date_type
from pathlib import Path

import pandas as pd
import yaml
from jobspy import scrape_jobs
from jobspy.util import extract_salary

from db.connection import get_connection
from db.logging_config import get_scraper_logger
from ingestion.embedder import embed_texts
from ranking.filters import parse_company_size

logger = get_scraper_logger()

_RAW_DIR = Path("data") / "raw"


def _load_scraping_config() -> dict:
    with open("config/settings.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f).get("scraping", {})


def _log_sample_rows(df: pd.DataFrame, query: str) -> None:
    sample_n = min(5, len(df))
    per_source = df["site"].value_counts().to_dict() if "site" in df.columns else {}
    logger.info(
        "Query '%s': %d total | per-source: %s | columns: %s",
        query, len(df), json.dumps(per_source), list(df.columns),
    )
    for idx in range(sample_n):
        row_dict = df.iloc[idx].to_dict()
        row_clean = {}
        for k, v in row_dict.items():
            if pd.isna(v):
                row_clean[k] = None
            elif hasattr(v, "isoformat"):
                row_clean[k] = v.isoformat()
            elif isinstance(v, pd.Timestamp):
                row_clean[k] = v.isoformat()
            else:
                try:
                    json.dumps(v)
                    row_clean[k] = v
                except (TypeError, ValueError):
                    row_clean[k] = str(v)
        logger.info("Sample row %d: %s", idx + 1, json.dumps(row_clean, ensure_ascii=False, default=str))


def _save_dataframe(df: pd.DataFrame, query_index: int, query: str) -> None:
    _RAW_DIR.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    safe_query = "".join(c if c.isalnum() or c in " _-" else "_" for c in query)[:40]
    path = _RAW_DIR / f"{ts}__q{query_index}__{safe_query}.parquet"
    df.to_parquet(path, index=False)
    logger.info("Saved raw DataFrame to %s", path)


def scrape_and_store(
    queries: list[str],
    results_per_query: int = 50,
    hours_old: int = 48,
    sites: list[str] | None = None,
    progress_cb=None,
    *,
    profile_id: int,
    should_stop=None,
    locations: list[tuple[str, str]] | None = None,
    step_cb=None,
) -> int:
    """
    Scrapa le query fornite e salva i nuovi annunci nel DB.
    Restituisce il numero di nuovi job inseriti (0 in dry_run).
    locations: elenco di (localita', paese per Indeed); le query si alternano tra le localita'.
    Senza, cerca in Italia.
    step_cb(fatte, totali) è opzionale: dice quante query sono state completate.
    progress_cb(message: str) è opzionale e serve solo a mostrare l'avanzamento in UI.
    should_stop() è opzionale: se restituisce True, lo scraping si ferma prima della query
    successiva (le query già salvate restano nel DB).
    """
    if sites is None:
        sites = ["linkedin", "indeed", "glassdoor"]

    def _progress(msg: str) -> None:
        if progress_cb:
            progress_cb(msg)

    config = _load_scraping_config()
    dry_run = config.get("dry_run", False)
    save_raw = config.get("save_raw_dataframes", True)

    logger.info(
        "Starting scrape_and_store: %d queries, sites=%s, dry_run=%s, save_raw=%s",
        len(queries), sites, dry_run, save_raw,
    )

    total_new = 0
    conn = None

    places = locations or [("Italy", "italy")]
    active_sites = list(sites)
    empty_site_streak: dict[str, int] = {s: 0 for s in active_sites}
    site_lock = threading.Lock()

    effective_results = results_per_query
    if not dry_run and results_per_query > 30:
        try:
            probe_conn = get_connection()
            with probe_conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM profile_jobs WHERE profile_id = %s", (profile_id,))
                if int(cur.fetchone()[0]) >= 50:
                    effective_results = 30
            probe_conn.close()
        except Exception:  # noqa: BLE001
            pass

    def _scrape_one(idx: int, query: str) -> tuple[int, str, pd.DataFrame | None]:
        if should_stop and should_stop():
            return idx, query, None
        place, country = places[(idx - 1) % len(places)]
        with site_lock:
            query_sites = [s for s in active_sites if empty_site_streak.get(s, 0) < 2] or active_sites
        logger.info("Scraping query %d/%d: '%s' in %s (sites=%s)", idx, len(queries), query, place, query_sites)
        try:
            df = scrape_jobs(
                site_name=query_sites,
                search_term=query,
                results_wanted=effective_results,
                hours_old=hours_old,
                country_indeed=country,
                location=place,
                linkedin_fetch_description=False,
            )
            logger.info("Scraped %d results for query '%s'", len(df), query)
            with site_lock:
                present = set(df["site"].dropna().astype(str).str.lower()) if len(df) and "site" in df.columns else set()
                for s in query_sites:
                    if s.lower() in present:
                        empty_site_streak[s] = 0
                    else:
                        empty_site_streak[s] = empty_site_streak.get(s, 0) + 1
            return idx, query, df
        except Exception as exc:
            exc_name = type(exc).__name__
            if "429" in str(exc) or "rate" in str(exc).lower():
                logger.warning("Rate limiting detected for query '%s': %s", query, exc_name)
            else:
                logger.warning("Scraping failed for query '%s': %s", query, exc, exc_info=True)
            return idx, query, None

    workers = min(3, max(1, len(queries)))
    done_count = 0
    if step_cb:
        step_cb(0, len(queries))
    _progress(f"Cerco annunci ({len(queries)} ricerche in corso)...")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_scrape_one, i, q) for i, q in enumerate(queries, 1)]
        for fut in as_completed(futures):
            if should_stop and should_stop():
                logger.info("Scraping interrupted after %d/%d queries", done_count, len(queries))
                break
            idx, query, df = fut.result()
            done_count += 1
            if step_cb:
                step_cb(done_count, len(queries))

            if df is None:
                continue

            if len(df):
                _log_sample_rows(df, query)

            if save_raw:
                # Il file raw serve solo per il debug: se non si scrive, la ricerca va avanti lo stesso
                try:
                    _save_dataframe(df, idx, query)
                except Exception:  # noqa: BLE001
                    logger.warning("Could not save raw DataFrame for query '%s'", query, exc_info=True)

            if dry_run:
                logger.info("Dry-run: skipping DB insert for query '%s'", query)
                continue

            if conn is None:
                conn = get_connection()

            _fetch_new_linkedin_descriptions(conn, df)
            _enrich_salary(df)
            new = _upsert_jobs(conn, df, profile_id)
            total_new += new
            logger.info("Inserted %d new jobs from query '%s' (total so far: %d)", new, query, total_new)
            # Streaming: embedding subito dopo ogni query, così i nuovi annunci sono
            # candidati nel digest mentre le altre query sono ancora in corso.
            if new > 0:
                _progress(f"Elaboro i nuovi annunci di «{query}» ({done_count}/{len(queries)})...")
                _embed_new_jobs(conn)
            else:
                _progress(f"Ricerca completata {done_count}/{len(queries)}")

    if step_cb:
        step_cb(len(queries), len(queries))

    if dry_run:
        logger.info("Dry-run completed: no jobs inserted (raw data saved in data/raw/)")
        return 0

    if conn is not None:
        conn.close()
    logger.info("scrape_and_store completed: %d total new jobs inserted", total_new)
    return total_new


def _fetch_new_linkedin_descriptions(conn, df: pd.DataFrame) -> None:
    """Scarica la descrizione LinkedIn solo per gli annunci non ancora presenti nel DB."""
    if df.empty or "id" not in df.columns or "site" not in df.columns:
        return
    need_mask = (
        df["site"].astype(str).str.lower().eq("linkedin")
        & df["description"].isna() if "description" in df.columns else df["site"].astype(str).str.lower().eq("linkedin")
    )
    if "description" in df.columns:
        need_mask = df["site"].astype(str).str.lower().eq("linkedin") & (
            df["description"].isna() | df["description"].astype(str).str.strip().eq("")
        )
    candidates = [str(x).strip() for x in df.loc[need_mask, "id"].tolist() if str(x).strip()]
    if not candidates:
        return
    with conn.cursor() as cur:
        cur.execute("SELECT external_id FROM jobs WHERE external_id = ANY(%s)", (candidates,))
        existing = {r[0] for r in cur.fetchall()}
    new_ids = set(candidates) - existing
    if not new_ids:
        return
    try:
        from jobspy.linkedin import LinkedIn
        li = LinkedIn()
        for idx, row in df.loc[need_mask].iterrows():
            ext_id = str(row.get("id") or "").strip()
            if ext_id not in new_ids:
                continue
            raw_id = ext_id.removeprefix("li-")
            try:
                details = li._get_job_details(raw_id)
                desc = details.get("description") if isinstance(details, dict) else None
                if desc:
                    df.at[idx, "description"] = desc
            except Exception:  # noqa: BLE001
                logger.debug("Could not fetch LinkedIn description for %s", ext_id)
    except Exception:  # noqa: BLE001
        logger.debug("LinkedIn detail fetcher unavailable", exc_info=True)


# ─── helpers ─────────────────────────────────────────────────────────────────


def _enrich_salary(df: pd.DataFrame) -> None:
    """Per i job con salary ancora NULL, prova a estrarre il compenso
    dalla description via regex (jobspy.util.extract_salary)."""
    enriched = 0
    for idx, row in df.iterrows():
        if pd.isna(row.get("min_amount")) and row.get("description"):
            try:
                interval, lo, hi, curr = extract_salary(row["description"])
                if lo is not None or hi is not None:
                    df.at[idx, "interval"] = interval
                    df.at[idx, "min_amount"] = lo
                    df.at[idx, "max_amount"] = hi
                    df.at[idx, "currency"] = curr or None
                    df.at[idx, "salary_source"] = "description"
                    enriched += 1
            except Exception:
                pass
    if enriched:
        logger.info("Salary extracted from description for %d jobs", enriched)


def _upsert_jobs(conn, df: pd.DataFrame, profile_id: int) -> int:
    """Inserisce i job nuovi; per quelli già presenti aggiorna solo last_seen_at. Restituisce il numero di job nuovi."""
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

            metadata = {
                k: v
                for k, v in {
                    "company_industry": _truncate(row.get("company_industry"), 255),
                    "job_level": _truncate(row.get("job_level"), 50),
                    "job_function": _truncate(row.get("job_function"), 100),
                    "emails": _truncate(row.get("emails"), 500),
                    "salary_source": _truncate(row.get("salary_source"), 30),
                    "interval": _truncate(row.get("interval"), 20),
                    "company_size_max": parse_company_size(row.get("company_num_employees")),
                }.items()
                if v
            } or None

            cur.execute(
                """
                INSERT INTO jobs (
                    source, external_id, title, company, location, is_remote,
                    job_type, salary_min, salary_max, salary_currency,
                    description, url, date_posted, metadata, last_seen_at
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, now())
                ON CONFLICT (external_id) DO UPDATE SET last_seen_at = now()
                RETURNING id, (xmax = 0) AS inserted
                """,
                (
                    source, external_id, title, company, location, is_remote,
                    job_type, salary_min, salary_max, salary_currency,
                    description, url, posted, json.dumps(metadata) if metadata else None,
                ),
            )
            job_id, is_new = cur.fetchone()
            # L'annuncio appartiene a questo profilo (l'archivio resta condiviso)
            cur.execute(
                """
                INSERT INTO profile_jobs (profile_id, job_id, found_at, last_seen_at)
                VALUES (%s, %s, now(), now())
                ON CONFLICT (profile_id, job_id) DO UPDATE SET last_seen_at = now()
                """,
                (profile_id, job_id),
            )
            # xmax = 0 solo per le righe appena inserite; per le esistenti è un aggiornamento
            if is_new:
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
    """
    Calcola e salva gli embedding per TUTTI i job senza embedding, a batch.
    (Prima si fermava al primo batch di 200: i job in eccesso non venivano mai mostrati.)
    """
    total = 0
    while True:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, title, company, description FROM jobs WHERE embedding IS NULL LIMIT %s",
                (batch_size,),
            )
            rows = cur.fetchall()

        if not rows:
            break

        logger.info("Computing embeddings for %d jobs", len(rows))
        ids = [r[0] for r in rows]
        texts = [
            f"passage: {r[1] or ''} {r[2] or ''} {(r[3] or '')[:512]}"
            for r in rows
        ]

        try:
            embeddings = embed_texts(texts)
        except Exception:
            logger.error("Failed to compute embeddings", exc_info=True)
            raise

        with conn.cursor() as cur:
            for job_id, emb in zip(ids, embeddings):
                cur.execute(
                    "UPDATE jobs SET embedding = %s WHERE id = %s",
                    (emb.tolist(), job_id),
                )
        conn.commit()
        total += len(ids)

    logger.info("Saved embeddings for %d jobs", total)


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
