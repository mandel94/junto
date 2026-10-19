"""
Filtro di freschezza: nasconde gli annunci probabilmente non più aperti.

Due regole, entrambe calcolate dal DB senza nessuna chiamata di rete:
  1. data di pubblicazione (o, se manca, di primo download) non più vecchia di
     `max_posting_age_days`;
  2. ultimo riscontro dello scraping non più vecchio di `max_unseen_days`
     (lo scraper aggiorna `jobs.last_seen_at` ad ogni giro).

Le richieste per singolo annuncio (LinkedIn/JobSpy) sono escluse di proposito:
sarebbero lente, bloccabili e non esiste un'API di JobSpy per un solo annuncio.
"""
from app_config import load_settings

DEFAULT_MAX_POSTING_AGE_DAYS = 30
DEFAULT_MAX_UNSEEN_DAYS = 7


def freshness_clause(cfg: dict | None = None) -> tuple[str, tuple]:
    """
    Frammento SQL (da usare dopo una WHERE su `jobs j`) e relativi parametri.
    Se manca la data di pubblicazione si usa la data in cui l'annuncio è stato scaricato.
    """
    section = (cfg or load_settings()).get("freshness", {}) or {}
    max_age = int(section.get("max_posting_age_days", DEFAULT_MAX_POSTING_AGE_DAYS))
    max_unseen = int(section.get("max_unseen_days", DEFAULT_MAX_UNSEEN_DAYS))
    sql = (
        "AND COALESCE(j.date_posted, j.scraped_at::date) >= CURRENT_DATE - make_interval(days => %s) "
        "AND COALESCE(j.last_seen_at, j.scraped_at) >= now() - make_interval(days => %s)"
    )
    return sql, (max_age, max_unseen)
