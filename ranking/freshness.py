"""
Filtro di freschezza: nasconde gli annunci probabilmente non più aperti.

Due regole, entrambe calcolate dal DB senza nessuna chiamata di rete:
  1. data di pubblicazione (o, se manca, di primo download) non più vecchia di
     `max_posting_age_days`;
  2. ultimo riscontro dello scraping per QUESTO profilo non più vecchio di
     `max_unseen_days` (profile_jobs.last_seen_at).

Le richieste per singolo annuncio (LinkedIn/JobSpy) sono escluse di proposito:
sarebbero lente, bloccabili e non esiste un'API di JobSpy per un solo annuncio.
"""
from datetime import date, datetime, timedelta

from app_config import load_settings

DEFAULT_MAX_POSTING_AGE_DAYS = 30
DEFAULT_MAX_UNSEEN_DAYS = 7


def freshness_limits(cfg: dict | None = None) -> tuple[int, int]:
    """Restituisce (max_posting_age_days, max_unseen_days) da settings.yaml o default."""
    section = (cfg or load_settings()).get("freshness", {}) or {}
    max_age = int(section.get("max_posting_age_days", DEFAULT_MAX_POSTING_AGE_DAYS))
    max_unseen = int(section.get("max_unseen_days", DEFAULT_MAX_UNSEEN_DAYS))
    return max_age, max_unseen


def freshness_clause(cfg: dict | None = None) -> tuple[str, tuple]:
    """
    Frammento SQL da usare in una query che abbia gli alias `j` (jobs) e `pj` (profile_jobs).
    Restituisce (sql, parametri).
    """
    max_age, max_unseen = freshness_limits(cfg)
    sql = (
        "AND COALESCE(j.date_posted, j.scraped_at::date) >= CURRENT_DATE - make_interval(days => %s) "
        "AND COALESCE(pj.last_seen_at, pj.found_at) >= now() - make_interval(days => %s)"
    )
    return sql, (max_age, max_unseen)


def _to_date(value) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _to_naive_datetime(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.replace(tzinfo=None)
    except ValueError:
        return None


def is_job_fresh(
    job: dict,
    *,
    last_seen_at=None,
    found_at=None,
    now_utc: datetime | None = None,
    cfg: dict | None = None,
) -> bool:
    """
    Valuta in Python le stesse due regole di `freshness_clause()` per la modalità in-memory:
      1. COALESCE(date_posted, scraped_at::date) >= today - max_posting_age_days
      2. COALESCE(pj.last_seen_at, pj.found_at) >= now_utc - max_unseen_days
    """
    max_age, max_unseen = freshness_limits(cfg)
    ref_now = _to_naive_datetime(now_utc) or datetime.utcnow()
    ref_today = ref_now.date()

    post_date = _to_date(job.get("date_posted")) or _to_date(job.get("scraped_at"))
    if post_date is None or post_date < ref_today - timedelta(days=max_age):
        return False

    seen_dt = (
        _to_naive_datetime(last_seen_at)
        or _to_naive_datetime(found_at)
        or _to_naive_datetime(job.get("last_seen_at"))
        or _to_naive_datetime(job.get("scraped_at"))
    )
    if seen_dt is None or seen_dt < ref_now - timedelta(days=max_unseen):
        return False

    return True
