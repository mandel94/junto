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

from db.connection import get_connection
from ingestion.query_generator import generate_queries
from ingestion.scraper import scrape_and_store
import yaml, json

# Leggi config
with open("config/settings.yaml") as f:
    cfg = yaml.safe_load(f)

scraping_cfg = cfg.get("scraping", {})
sites = scraping_cfg.get("sites", ["linkedin", "indeed", "glassdoor"])
results_per_query = scraping_cfg.get("results_per_query", 50)
hours_old = scraping_cfg.get("hours_old", 48)

# Carica profilo
conn = get_connection()
with conn.cursor() as cur:
    cur.execute("SELECT profile_text, onboarding_answers FROM user_profile LIMIT 1")
    row = cur.fetchone()
conn.close()

if not row:
    print("Nessun profilo trovato. Esegui prima l'onboarding da Streamlit.")
    sys.exit(0)

profile_text, answers = row
answers = answers if isinstance(answers, dict) else json.loads(answers)

# Genera query
queries = generate_queries(profile_text, answers)
print(f"Query generate: {queries}")

# Scraping + embedding
new_jobs = scrape_and_store(
    queries=queries,
    results_per_query=results_per_query,
    hours_old=hours_old,
    sites=sites,
)
print(f"Nuovi job inseriti: {new_jobs}")
print("Done.")
EOF
