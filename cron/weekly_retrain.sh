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

echo "=== Junto weekly retrain — $(date '+%Y-%m-%d %H:%M:%S') ==="
cd "$PROJECT_ROOT"

python - <<'EOF'
import sys
sys.path.insert(0, ".")

import yaml
from db.connection import get_connection
from ranking.trainer import maybe_retrain

with open("config/settings.yaml") as f:
    cfg = yaml.safe_load(f)

min_feedback = cfg.get("lgbm", {}).get("min_feedback_to_train", 30)

conn = get_connection()
with conn.cursor() as cur:
    cur.execute("SELECT id FROM user_profile LIMIT 1")
    row = cur.fetchone()
conn.close()

if not row:
    print("Nessun profilo. Salto.")
    raise SystemExit(0)

profile_id = row[0]
saved = maybe_retrain(profile_id, min_feedback=min_feedback)
print(f"Nuovo checkpoint salvato: {saved}")
print("Done.")
EOF
