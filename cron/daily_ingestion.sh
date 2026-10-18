#!/usr/bin/env bash
# Ingestion giornaliera: scraping + embedding nuovi job.
# Schedulare con: 0 7 * * * /path/to/junto/cron/daily_ingestion.sh >> /var/log/junto_ingestion.log 2>&1

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

# Carica variabili d'ambiente dal file .env se presente
if [[ -f "$PROJECT_ROOT/.env" ]]; then
    set -a
    source "$PROJECT_ROOT/.env"
    set +a
fi

echo "=== Junto daily ingestion — $(date '+%Y-%m-%d %H:%M:%S') ==="
cd "$PROJECT_ROOT"

python - <<'EOF'
import sys
sys.path.insert(0, ".")

# Initialize centralized logging at the start of cron execution
from db.logging_config import initialize_logging
initialize_logging()

import logging
logger = logging.getLogger(__name__)
logger.info("Daily ingestion job started")

from db.connection import get_connection
from ingestion.query_generator import generate_queries
from ingestion.scraper import scrape_and_store
import yaml, json

# Leggi config
with open("config/settings.yaml") as f:
    cfg = yaml.safe_load(f)

scraping_cfg = cfg.get("scraping", {})
sites = scraping_cfg.get("sources", ["linkedin", "indeed", "glassdoor"])
results_per_query = scraping_cfg.get("results_per_query", 50)
hours_old = scraping_cfg.get("hours_old", 48)

# Carica profilo
conn = get_connection()
with conn.cursor() as cur:
    cur.execute("SELECT id, profile_text, onboarding_answers FROM user_profile LIMIT 1")
    row = cur.fetchone()
conn.close()

if not row:
    logger.warning("No profile found. Skipping ingestion.")
    sys.exit(0)

profile_id, profile_text, answers = row
answers = answers if isinstance(answers, dict) else json.loads(answers)

# Genera query
queries = generate_queries(profile_text, answers)
logger.info("Generated %d queries for scraping", len(queries))

# Scraping + embedding
try:
    new_jobs = scrape_and_store(
        queries=queries,
        results_per_query=results_per_query,
        hours_old=hours_old,
        sites=sites,
    )
    logger.info("Daily ingestion completed: %d new jobs inserted", new_jobs)
    # Tagging euristico (seniority, skill, area) dei job nuovi: senza, seniority_match resta -1.
    from enrichment.heuristic import tag_unprocessed_jobs
    raw_skills = (answers or {}).get("skills", "")
    profile_skills = [s.strip() for s in raw_skills.split(",") if s.strip()] if isinstance(raw_skills, str) else list(raw_skills or [])
    logger.info("Heuristic tagging: %d jobs tagged", tag_unprocessed_jobs(profile_skills))
    # Enrichment LLM del top pool, come il pulsante "Aggiorna job" in UI.
    from enrichment.extractor import enrich_top_pool
    enriched = enrich_top_pool(profile_id, cfg.get("enrichment", {}).get("max_llm_jobs", 40))
    logger.info("LLM enrichment: %d jobs enriched", enriched)
except Exception as exc:
    logger.error("Daily ingestion failed", exc_info=True)
    raise
EOF
