#!/usr/bin/env bash
# Ingestion giornaliera: scraping + tagging + enrichment per ogni profilo.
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

python - <<'PYEOF'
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
from enrichment.heuristic import tag_unprocessed_jobs
from enrichment.extractor import enrich_top_pool
from app_config import load_settings
import json

cfg = load_settings()
scraping_cfg = cfg.get("scraping", {})
sites = scraping_cfg.get("sources", ["linkedin", "indeed", "glassdoor"])
results_per_query = scraping_cfg.get("results_per_query", 50)
hours_old = scraping_cfg.get("hours_old", 720)
max_llm_jobs = cfg.get("enrichment", {}).get("max_llm_jobs", 40)

# Tutti i profili: ogni profilo ha le sue query e il suo archivio di annunci
conn = get_connection()
with conn.cursor() as cur:
    cur.execute("SELECT id, name, profile_text, onboarding_answers FROM user_profile ORDER BY id")
    profiles = cur.fetchall()
conn.close()

if not profiles:
    logger.warning("No profile found. Skipping ingestion.")
    sys.exit(0)

for profile_id, name, profile_text, answers in profiles:
    answers = answers if isinstance(answers, dict) else json.loads(answers)
    logger.info("Ingestion for profile %d (%s)", profile_id, name)
    try:
        queries = generate_queries(profile_text, answers)
        new_jobs = scrape_and_store(
            queries=queries,
            results_per_query=results_per_query,
            hours_old=hours_old,
            sites=sites,
            profile_id=profile_id,
        )
        logger.info("Profile %d: %d new jobs", profile_id, new_jobs)

        raw_skills = answers.get("skills", "")
        profile_skills = (
            [s.strip() for s in raw_skills.split(",") if s.strip()]
            if isinstance(raw_skills, str) else list(raw_skills or [])
        )
        logger.info("Profile %d: heuristic tagging %d jobs", profile_id, tag_unprocessed_jobs(profile_skills))
        logger.info("Profile %d: LLM enrichment %d jobs", profile_id, enrich_top_pool(profile_id, max_llm_jobs))
    except Exception:
        # Un profilo che fallisce non blocca gli altri
        logger.error("Ingestion failed for profile %d", profile_id, exc_info=True)

logger.info("Daily ingestion finished")
PYEOF
