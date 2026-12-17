# PROGRESS.md - Junto Job Agent

> **Regola di sessione:** Leggi questo file **una sola volta all'inizio di una nuova sessione** per allineare il contesto, e aggiornalo solo a fine sessione o al completamento di un blocco di lavoro.

## Stato Attuale del Progetto

- **Stato:** Audit E2E Playwright, fix "Blocco su Cambia profilo" e Certificato UAT completati (`2026-12-16`).
- **Servizi:**
  - PostgreSQL + `pgvector` via Docker (`docker-compose.yml`, porta `5433`, DB `junto`).
  - Ollama locale (`http://localhost:11434`, modello `qwen2.5`).
  - Streamlit UI (`ui/app.py`, porta `8520`, `.junto_venv` Python 3.12.10).
  - Motore di preparazione in background (`ingestion/prep_engine.py`, stato in `data/refresh/`).

## Milestone Completate

- [x] Architettura multi-profilo con isolamento feedback/sessioni (`db/profiles.py`, `db/migrations/003-006`).
- [x] **Blocco 0-3:** Context Routing (`AGENTS.md`), offline-first `embedder.py`, parallelizzazione & pre-filter `scraper.py`, tuning LLM `extractor.py`, UI/layout e copy italiano senza gergo tecnico.
- [x] **Consolidamento Coverage:** Suite `pytest` + `pytest-cov` (**41% totale** su 3099 statement; 100% su `prefetch.py`, `background.py`, `selector.py`).
- [x] **Fix "Blocco su Cambia profilo" & Polish UI (`2026-12-16`):**
  - `on_click=clear_active_profile` in `ui/app.py` con pulizia atomica di `st.session_state` e query diretta in `db/profiles.py::get_profile`.
  - Eliminata doppia chiamata `get_scores()` tra `ranking/selector.py` e `ui/pages/digest.py`.
  - Retry su `PermissionError` in `ingestion/refresh.py::_write`.
  - Fix KPI `stMetricValue > div` in `ui/theme/css.py`, `category_orders` date e singolare `1 annuncio` in `ui/pages/stats.py`.
- [x] **Audit Playwright a Grafo Pesato + Certificato UAT:**
  - Creato `tests/e2e_uat_audit.py` (5 flussi P0 + Monkey Fuzzer da 120 azioni).
  - Generato `docs/UAT_CERTIFICATE.md` (switch profilo `950-1235 ms`, 0 crash Streamlit, 0 errori HTTP 5xx).
- [x] **Sintesi profilo dinamica (`2026-12-17`):**
  - Rigenerazione automatica in background di `user_profile.profile_text` ogni `profile_text_refresh_every_n_votes: 10` nuovi voti (`ranking/rocchio.py`, `db/profiles.py`, `ui/pages/digest.py`).
  - Nota informativa aggiunta in `ui/pages/profile.py`; lasciata invariata `ranking/freshness.py`.
  - Test unitari dedicati in `tests/test_profile_text_refresh.py` (`173 passed` su `pytest`).

## KPI Benchmark & UAT

| KPI | Baseline | Post-Fix (`2026-12-16`) |
|---|---|---|
| Tempo ingest singolo profilo (`profile_169`) | 18-32 min (picchi 79.5 min) | **4 min 29 s** (~80% risparmio) |
| Latenza "Cambia profilo" -> Profile Gate | Multi-secondo / blocco | **950 - 1235 ms** (PASS < 1.5s) |
| Monkey Fuzzer (120 azioni Desktop + Mobile) | N/D | **489.2 ms avg**, 0 crash, 0 HTTP 5xx |

## Prossimi Step

1. Ottimizzare la latenza a freddo del primo `Entra` su profilo (`4.6 s`) valutando il caching o il pre-calcolo asincrono di `get_scores()`.
2. Alzare la test coverage su `enrichment/extractor.py` (36%), `ranking/scorer.py` (27%) e `ui/pages/*`.
