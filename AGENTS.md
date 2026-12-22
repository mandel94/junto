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
| **Modalità Demo online (`JUNTO_DEMO_MODE=1`)** | `demo/mode.py`, `demo/store.py`, `demo/synthesizer.py`, `demo/ui.py`, `tools/export_demo_data.py`, `demo_data/snapshot.json`, `requirements-demo.txt`, `Dockerfile.demo`, `.dockerignore`, `.github/workflows/keep-demo-awake.yml`, [docs/DEPLOY_DEMO_HF.md](docs/DEPLOY_DEMO_HF.md) |
| **Test, preflight, setup** | `tests/`, `tools/preflight.py`, `Makefile`, `docker-compose.yml` |
| **Analisi codebase completa** | `docs/complete_codebase_analysis.md` (solo se serve una panoramica storica; il codice sorgente fa sempre fede) |

## Writing Style (always apply)

- **Never use em dashes** (the long dash character) anywhere: UI text, code comments, docstrings, docs, commit messages, replies. Use a comma, a colon, parentheses, a period or a plain hyphen instead. (En dashes in numeric ranges such as `2–5` are fine.)
- UI text is in Italian and written for the end user: no technical jargon (no "embedding", "AI locale", "LLM", "motore", "ranking", "rating", "Rocchio", "LightGBM", "feedback" in messages the user sees). Say what is happening and how long it will take.
- Any wait longer than a few seconds shows a progress bar with elapsed time, not a bare spinner.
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
| Start UI (Demo Mode) | `$env:JUNTO_DEMO_MODE='1'; .junto_venv\Scripts\python.exe -m streamlit run ui/app.py --server.port 8520` |
| Export demo snapshot | `.junto_venv\Scripts\python.exe tools/export_demo_data.py` |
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
- **Add a per-profile `st.session_state` key** -> register it in `DIGEST_STATE_KEYS` (or `SESSION_TRANSIENT_KEYS`) in `db/profiles.py` so switching profiles resets it cleanly

## Pitfalls & Lessons Learned

- **Non inferire mai la fase del modello dal range degli score:** `rocchio` produce cosine similarity in `[0, 1]`, mentre `lgbm` (`LGBMRegressor` in `ranking/trainer.py`) è addestrato su target in `[-1.0, 1.0]`. Controllare `max(scores) <= 1.0` matcha entrambi e applica soglie coseno (es. `min_similarity = 0.35`) a punteggi LightGBM negativi. Passa sempre la fase effettiva (`score_phase` da `get_scores_with_phase()`), anche per gestire i fallback runtime da LightGBM a Rocchio.
- **Testare sempre il digest con pool medi (`51-83` annunci) e score LightGBM:** con `exploration_pool_offset: 50`, lo slice `ranked_ids[50:]` su pool medi cade interamente sotto il 40° percentile (`p40`). Senza backfill su `ranked_ids[n_exploit:exploration_offset]`, il digest si riduce silenziosamente da 10 a 8 annunci.
- **Hot-reload parziale di Streamlit sui moduli core:** aggiungere o rinominare simboli in `ranking/`, `db/`, `ingestion/` o `enrichment/` mentre Streamlit è in esecuzione può lasciare il vecchio modulo in `sys.modules` e causare `ImportError` al ricaricamento delle pagine UI. Riavvia sempre il server Streamlit dopo modifiche alle esportazioni dei moduli non-pagina prima della verifica nel browser.
- **HTML misto in `st.markdown(..., unsafe_allow_html=True)`:** uno `<span>` seguito direttamente da un `<div>` viene avvolto da Markdown in un `<p>`, introducendo ~16-18 px di margine verticale indesiderato. Racchiudi sempre blocchi misti dentro un unico `<div>` contenitore.
- **Verifica nel browser anche su profili in fase `lgbm`:** i soli test unitari possono restare verdi mentre bug reali (scale LightGBM, hot-reload, spacing HTML) emergono solo entrando nei profili reali in Streamlit.
