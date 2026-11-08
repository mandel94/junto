# AGENTS.md - Junto Job Agent

## Documentation

This project has a MkDocs wiki under `docs/`. Do NOT preload the entire `docs/` tree at the start of a session, only load what's relevant to the current task.

- Before working on a specific module, read the matching page(s) under `docs/modules/`. Folder names match the repo's own module names, so the right page is always the one under the scope you're touching.
- For "why did we choose X" questions, or before making an architectural change, check `docs/decisions/` first.
- For a general system overview (only needed once per session, if at all), check `docs/architecture/overview.md`.
- Treat loaded doc content as context, not as ground truth for volatile details: if a doc page and the actual source code disagree, the code wins, and the doc is likely stale (docs are regenerated manually, not on every change).

## Writing Style (always apply)

- **Never use em dashes** (the long dash character) anywhere: UI text, code comments, docstrings, docs, commit messages, replies. Use a comma, a colon, parentheses, a period or a plain hyphen instead. (En dashes in numeric ranges such as `2–5` are fine.)
- UI text is in Italian and written for the end user: no technical jargon (no "embedding", "AI locale", "LLM", "motore" in messages the user sees). Say what is happening and how long it will take.
- Any wait longer than a few seconds shows a progress bar with elapsed time and an estimate, not a bare spinner.

## Critical Setup & Prerequisites

**Required before running anything:**
- Python 3.11+ (project uses 3.12, verify with `python --version`)
- PostgreSQL 14+ with `pgvector` extension installed
- Ollama running locally with a model loaded (default: `qwen2.5`)
- `.env` file copied from `.env.example` with valid DB credentials and `OLLAMA_BASE_URL`

**Database initialization (one-time):**
```bash
createdb junto
psql junto < db/schema.sql
```
The schema requires `pgvector` extension, if `CREATE EXTENSION IF NOT EXISTS vector` fails, install it first:
```bash
# Ubuntu: sudo apt install postgresql-16-pgvector
```

## Project Structure & Boundaries

- **Single-user, self-hosted system**, all code assumes exactly 1 `user_profile` row
- `ui/app.py`: **only** entry point; Streamlit app adds root to `sys.path` so modules import correctly from anywhere
- `ingestion/`: scraper + embedder; runs daily via cron or manually
- `ranking/`: Rocchio vector updater + LightGBM trainer; model phase auto-switches at 30+ feedback
- `onboarding/`: wizard runs once; creates `user_profile` + initial embedding
- `cron/`: bash scripts source `.env` and run Python inline; **must run from project root**
- `config/settings.yaml`: all tunable params; loaded by both ingestion & ranking scripts

## Command Quick Reference

| Task | Command |
|------|---------|
| Start UI | `streamlit run ui/app.py` (from project root) |
| One-time ingestion | `bash cron/daily_ingestion.sh` |
| Manual retrain | `bash cron/weekly_retrain.sh` |
| Run tests (if added) | Not yet present, would be `pytest` |

**Important:** Cron scripts fail silently if `.env` is missing or DB unreachable. Always test manually first with `bash cron/daily_ingestion.sh 2>&1 | head -50`.

## Model Phases & Ranking Logic

- **Phase: Rocchio** (`< 30 feedback`): cosine similarity against updated profile vector; uses Rocchio formula (alpha/beta/gamma in settings.yaml)
- **Phase: LightGBM** (`>= 30 feedback`): auto-trained if checkpoint passes NDCG@10 threshold; trained weekly
- Auto-switch triggers on retrain; checkpoint saved to `model_checkpoints` table (BYTEA blob)
- **Daily digest:** epsilon-greedy selection (15% random exploration from pool of 50+, 85% top 20 by score)

## Database Single-User Assumption

- `user_profile` table holds exactly 1 row, all queries assume `LIMIT 1`
- First retrain/ingestion checks `SELECT id FROM user_profile LIMIT 1`; fails gracefully if onboarding hasn't run
- `feedback` has `UNIQUE(job_id)`, a job can only be rated once per user

## Module Import Path

All code assumes **project root is in `sys.path`**. The Streamlit app (`ui/app.py:10-12`) handles this, but cron scripts hardcode `sys.path.insert(0, ".")`. If agents run Python code outside a cron script, prepend:
```python
import sys
sys.path.insert(0, ".")  # or str(Path(__file__).parent.parent) for relative safety
```

## Config & Env Loading

- `.env` loaded once at import time in `db/connection.py:6`; changes require app restart
- `settings.yaml` re-loaded on each cron run (safe to edit without restart)
- Cron scripts do `set -a; source .env; set +a`; paths must be absolute or relative to `PROJECT_ROOT`

## Embedding & LLM

- Embeddings: 768-dim vectors via `sentence-transformers` model `intfloat/multilingual-e5-base`
- LLM: Ollama + Qwen 2.5 (configurable in settings.yaml)
- Query generation adds prefixes: `"query: "` for search terms, `"passage: "` for job descriptions
- All embeddings stored in PostgreSQL `pgvector` columns with IVFFlat index on `jobs.embedding`

## Known Quirks

1. **Onboarding must complete before ingestion**, `daily_ingestion.sh` checks profile existence and exits if missing
2. **Windows vs. Unix paths**, cron scripts are bash; would need adaptation for Windows Task Scheduler
3. **Ollama latency**, if Ollama is slow or down, query generation & embedding hang; no timeout set
4. **No test suite**, no pytest, unittest, or fixtures present
5. **Duplicate job detection**, uses `external_id` UNIQUE constraint; if scraper logic changes, may violate integrity

## Streamlit Multi-Page Navigation

- Navigation is declared via `st.navigation` + `st.Page` in `ui/app.py`; calling it disables Streamlit's auto-discovery of `pages/` folders (no duplicate native nav)
- Pages are modules under `ui/pages/` exposing `run()`; they are wired to `st.Page(<module>.run, title=..., url_path=...)`
- Session state persists across page switches; DB connection opened fresh per page load
- `_has_profile()` is intentionally **not** cached: it must reflect the DB right after onboarding completes in the same session

## Operators & Maintenance

- **Ingestion failure**: check logs in cron output; inspect `scraper.py` for rate-limit or network errors
- **Retrain stuck**: verify >= 30 feedback rows and NDCG metric calculation in `trainer.py`
- **Embedding staleness**: if model changed in settings.yaml, old vectors are orphaned; no migration script present
- **DB reset**: `psql junto -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"; psql junto < db/schema.sql`

## For Code Changes

- **Add a dependency** -> `requirements.txt` (no lock file; pinned versions)
- **Add a database table** -> edit `db/schema.sql` and apply manually (`psql junto < db/schema.sql`)
- **Add a config param** -> add to `config/settings.yaml` and read via `yaml.safe_load()`
- **Add a UI page** -> create `ui/pages/new_page.py` and add an `st.Page(new_page.run, title=...)` entry to the `st.navigation` list in `ui/app.py`