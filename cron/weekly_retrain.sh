#!/usr/bin/env bash
# Retrain settimanale LightGBM (se ci sono >= 30 feedback).
# Schedulare con: 0 2 * * 0 /path/to/junto/cron/weekly_retrain.sh >> /var/log/junto_retrain.log 2>&1

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

if [[ -f "$PROJECT_ROOT/.env" ]]; then
    set -a
    source "$PROJECT_ROOT/.env"
    set +a
fi

echo "=== Junto weekly retrain - $(date '+%Y-%m-%d %H:%M:%S') ==="
cd "$PROJECT_ROOT"

python - <<'EOF'
import sys
sys.path.insert(0, ".")

# Initialize centralized logging at the start of cron execution
from db.logging_config import initialize_logging
initialize_logging()

import logging
logger = logging.getLogger(__name__)
logger.info("Weekly retrain job started")

import yaml
from db.connection import get_connection
from ranking.trainer import maybe_retrain

with open("config/settings.yaml") as f:
    cfg = yaml.safe_load(f)

min_feedback = cfg.get("lgbm", {}).get("min_feedback_to_train", 30)

conn = get_connection()
with conn.cursor() as cur:
    cur.execute("SELECT id FROM user_profile ORDER BY id")
    profile_ids = [r[0] for r in cur.fetchall()]
conn.close()

if not profile_ids:
    logger.warning("No profile found. Skipping retrain.")
    sys.exit(0)

# Ogni profilo ha il suo modello: si riaddestra separatamente, un errore non ferma gli altri
for profile_id in profile_ids:
    try:
        saved = maybe_retrain(profile_id, min_feedback=min_feedback)
        if saved:
            logger.info("Profile %d: new checkpoint saved", profile_id)
        else:
            logger.info("Profile %d: insufficient feedback or no improvement", profile_id)
    except Exception:
        logger.error("Profile %d: retrain failed", profile_id, exc_info=True)
EOF
