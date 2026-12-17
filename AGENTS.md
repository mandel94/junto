# AGENTS.md - Junto Job Agent

## Context Routing (Lettura On-Demand)

Non precaricare l'intera codebase o `docs/` a inizio sessione. Leggi solo i file pertinenti al task corrente:

| Tipo di task | File / Moduli da leggere |
|---|---|
| **Avvio nuova sessione** | [PROGRESS.md](PROGRESS.md) (una sola volta all'inizio, aggiornare a fine sessione/blocco) |
| **Ingestione, scraping, embedding, LLM** | `ingestion/refresh.py`, `ingestion/scraper.py`, `ingestion/embedder.py`, `ingestion/prep_engine.py`, `enrichment/extractor.py`, `config/settings.yaml` |
| **Ranking, filtri, freshness** | `ranking/scorer.py`, `ranking/filters.py`, `ranking/freshness.py`, `ranking/selector.py`, `ranking/rocchio.py`, `ranking/trainer.py` |
| **UI, temi, CSS, layout, copy, componenti** | [docs/UI_GUIDELINES.md](docs/UI_GUIDELINES.md) (lettura obbligatoria), sezione *Writing Style* sotto, `ui/app.py`, `ui/text.py`, `ui/components/job_card.py`, `ui/pages/*.py`, `ui/theme/` |
| **Database, profili, migrazioni** | `db/schema.sql`, `db/migrations/`, `db/connection.py`, `db/profiles.py` |
| **Test, preflight, setup** | `tests/`, `tools/preflight.py`, `Makefile`, `docker-compose.yml` |
| **Analisi codebase completa** | `docs/complete_codebase_analysis.md` (solo se serve una panoramica storica; il codice sorgente fa sempre fede) |

## Writing Style (always apply)

- **Never use em dashes** (the long dash character) anywhere: UI text, code comments, docstrings, docs, commit messages, replies. Use a comma, a colon, parentheses, a period or a plain hyphen instead. (En dashes in numeric ranges such as `2–5` are fine.)
- UI text is in Italian and written for the end user: no technical jargon (no "embedding", "AI locale", "LLM", "motore", "ranking", "rating", "Rocchio", "LightGBM", "feedback" in messages the user sees). Say what is happening and how long it will take.
- Any wait longer than a few seconds shows a progress bar with elapsed time and an estimate, not a bare spinner.
- **Quality Gate UI/UX:** Nessun task UI può essere considerato completato senza aver superato la Quality Gate in [docs/UI_GUIDELINES.md](docs/UI_GUIDELINES.md) tramite verifica visiva ed E2E nel browser.

## Critical Setup & Prerequisites

- **Python 3.11+** (project uses 3.12 in `.junto_venv`)
- **PostgreSQL 14+ with `pgvector`** (`docker compose up -d --wait`, port `5433`)
- **Ollama** running locally on `http://localhost:11434` with `qwen2.5`
- **`.env`** copied from `.env.example` with valid DB credentials and `OLLAMA_BASE_URL`

## Command Quick Reference

| Task | Command |
|---|---|
| Preflight check | `.junto_venv\Scripts\python.exe tools/preflight.py 8520` |
| Start UI | `.junto_venv\Scripts\python.exe -m streamlit run ui/app.py --server.port 8520` |
| Run tests | `.junto_venv\Scripts\pytest.exe -q` |
| One-time ingestion | `bash cron/daily_ingestion.sh` (from project root) |
| Manual retrain | `bash cron/weekly_retrain.sh` (from project root) |

## Architecture & Boundaries

- **Multi-profile system**: `user_profile` supports multiple profiles; all queries filter by `profile_id` (`profile_jobs`, `feedback` unique on `(profile_id, job_id)`).
- **`ui/app.py`**: only Streamlit entry point; adds project root to `sys.path` and declares `st.navigation` + `st.Page` (disables auto-discovery of `pages/`).
- **Module Import Path**: all scripts outside `ui/app.py` must ensure project root is in `sys.path`.
- **Config & Env**: `.env` loaded once at import in `db/connection.py`; `config/settings.yaml` reloaded dynamically.
- **Embeddings & LLM**: 768-dim vectors via `intfloat/multilingual-e5-base` (`"query: "` / `"passage: "` prefixes); Ollama `qwen2.5` for query generation and key-point extraction.
- **Model Phases**: `rocchio` (base, `< 30` ratings) and `lgbm` (personalized, `>= 30` ratings, trained via `ranking/trainer.py`).

## For Code Changes

- **Add a dependency** -> `requirements.txt`
- **Add a database table/column** -> edit `db/schema.sql` and add a numbered script in `db/migrations/`
- **Add a config param** -> add to `config/settings.yaml` and read via `app_config.load_settings()`
- **Add a UI page** -> create `ui/pages/new_page.py` exposing `run()` and register `st.Page` in `ui/app.py`
