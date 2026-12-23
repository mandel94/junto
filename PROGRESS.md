# PROGRESS.md - Junto Job Agent

> **Regola di sessione:** Leggi questo file **una sola volta all'inizio di una nuova sessione** per allineare il contesto, e aggiornalo solo a fine sessione o al completamento di un blocco di lavoro.

## Stato Attuale del Progetto

- **Stato:** Restyling UI atomico **Aurora Glass (`aurora-glass` v1.0.0)** completato e certificato (`2026-12-23`) con architettura Design Vision Pack (`ui/themes/`), playbook riutilizzabile (`docs/playbooks/`), contratto simbolico `tokens.json == getComputedStyle()` (**33/33 PASS**), invarianti DOM L1 (**30/30 PASS**) e L2 (**20/20 PASS**); Modalità Demo online (`JUNTO_DEMO_MODE=1`) pronta per il deploy su Modal (`modal_app.py`).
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
  - Generato `docs/testing/UAT_CERTIFICATE.md` (switch profilo `950-1235 ms`, 0 crash Streamlit, 0 errori HTTP 5xx).
- [x] **Sintesi profilo dinamica (`2026-12-17`):**
  - Rigenerazione automatica in background di `user_profile.profile_text` ogni `profile_text_refresh_every_n_votes: 10` nuovi voti (`ranking/rocchio.py`, `db/profiles.py`, `ui/pages/digest.py`).
  - Nota informativa aggiunta in `ui/pages/profile.py`; lasciata invariata `ranking/freshness.py`.
  - Test unitari dedicati in `tests/test_profile_text_refresh.py` (`173 passed` su `pytest`).
- [x] **Percentuale assoluta di affinità & Digest a 10 annunci (`2026-12-18`):**
  - Sostituito il percentile relativo `Top X%` con percentuale assoluta `match_pct` (`0-100%`) tramite `score_to_match_pct()` e `get_scores_with_phase()` in `ranking/scorer.py` (Rocchio `[0, 1]` -> `0-100%`; LightGBM `[-1, 1]` -> `(score + 1) / 2 * 100`).
  - Aggiornati `ui/pages/digest.py`, `ui/components/job_card.py` (`X% affine` + `al tuo profilo`, soglie colore `>= 75%` / `>= 50%`) e `db/profiles.py` (`digest_score_phase` in `DIGEST_STATE_KEYS`).
  - Garantiti 10 annunci nel digest in `ranking/selector.py` (`n=10` di default, backfill da `n_exploit..exploration_offset` quando lo slice dopo offset non copre gli slot explore, e applicazione di `min_similarity` limitata alla sola fase cosine/Rocchio).
  - Test aggiornati in `tests/test_digest_scoring.py`, `tests/test_job_card.py` e `tests/test_selector.py` (`189 passed` su `pytest`) + Quality Gate UI/UX verificata su Desktop `1280x800` e Mobile `390x844`.
- [x] **Normalizzazione e formato standard descrizioni lavoro (`2026-12-18`):**
  - Aggiunti `normalize_description()` e `format_description_html()` in `ui/text.py` e migliorata `clean_text()` (pulizia spazi su righe vuote, a capo su tag di chiusura blocco, rimozione caratteri zero-width).
  - Ricomposti gli a capo spezzati dentro i paragrafi, normalizzati titoli (`#`, setext `---`/`===`, intestazioni in grassetto), elenchi puntati/numerati (`<ul>`/`<ol>`), grassetto/corsivo (`***`, `**`, `*`, `__`, `_`), escape Markdown (`\.`, `\&`, `\-`, `\#`) e spazi prima della punteggiatura.
  - Aggiornato `ui/components/job_card.py::_show_description_text` e aggiunte le regole `.junto-job-desc` in `ui/theme/css.py` con interlinea e margini uniformi.
  - Test unitari aggiunti in `tests/test_text.py` e `tests/test_job_card.py` (`195 passed` su `pytest`) + verifica visiva nel browser su `1280x800` e `390x844` (0 overflow, 0 escape residui).
- [x] **Modalità Demo online (`JUNTO_DEMO_MODE=1`) - Step 1 & Step 2 (`2026-12-21`):**
  - **Step 1 (Snapshot & Dataset Demo):** creato `tools/export_demo_data.py` e generato `demo_data/snapshot.json` (`2.00 MB`, 160 annunci reali puliti con embedding `e5-base` e punti chiave, bilanciati su 5 macro-settori: AI & Data Science 51, Data & Business Analytics 46, Software/Cloud & Engineering 28, Business/Operations & Consulenza 21, Marketing/Content & Comunicazione 14), con date a offset relativo (`posted_days_ago` 1..20, `last_seen_days_ago` 0..3) e 3 profili fittizi pre-popolati con storico voti, salvati e sessioni.
  - **Step 2 (Backend in-memory, Wizard libero e Trasparenza Demo vs Produzione):** creati `demo/mode.py`, `demo/store.py`, `demo/synthesizer.py`, `demo/ui.py` e aggiunti valutatori Python in `ranking/freshness.py` (`is_job_fresh`) e `ranking/filters.py` (`matches_filters`).
  - Ogni sessione browser riceve una propria copia isolata in `st.session_state` con idratazione dinamica delle date rispetto a `now(UTC)`, scoring cosine similarity e Rocchio reali in `numpy` (aggiornamento live di `X% affine` e ordine annunci), `e5-base` offline-first in cache `@st.cache_resource`, disattivazione completa di `prep_engine`, `scraper` e Ollama.
  - UI dedicata in stile Light Frosted Glass WCAG 2.1 AA: banner Demo su Profile Gate e box compatto in sidebar con `↺ Ripristina demo`, avviso catalogo ristretto nel Wizard, callout Demo vs Produzione (modello deterministico vs LLM) in `ui/pages/profile.py` e `ui/pages/settings.py`, e campionamento simulato su `🔄 Cerca nuovi annunci` in `ui/pages/digest.py`.
  - Test automatici aggiunti in `tests/test_demo_mode.py` (`201 passed` su `pytest --ignore=tests/e2e_uat_audit.py -q`, zero regressioni) + verifica visiva/E2E/WCAG completata nel browser su Desktop `1280x800` e Mobile `390x844` (0 eccezioni, 0 overflow, contrasto >= 5.17:1).
- [x] **Audit Playwright Demo & Certificato UAT Demo (`2026-12-21`):**
  - Creato `tests/e2e_demo_audit.py` (`D0-1`..`D0-7` + Monkey Fuzzer 96 azioni Desktop/Mobile) lasciando intatto `tests/e2e_uat_audit.py`.
  - Eseguito su Streamlit demo isolato (`JUNTO_DEMO_MODE=1`, porta `8520`, senza `tools/preflight.py`, PostgreSQL né Ollama).
  - Generati `artifacts/uat/demo_uat_results.json` e `docs/testing/UAT_DEMO_CERTIFICATE.md` (`isolated: true`, WCAG 10/10 >= `5.17:1`, `0 px` overflow, `0` em dash, `0` `stException`, `0` HTTP `5xx`).
- [x] **Modalità Demo online (`JUNTO_DEMO_MODE=1`) - Step 3 (Docker HF Spaces & Keep-Alive) (`2026-12-21`):**
  - Creato `requirements-demo.txt` con sole dipendenze demo (`streamlit`, `plotly`, `numpy`, `pandas`, `torch` CPU-only, `sentence-transformers`, `pyyaml`, `python-dotenv`), escludendo DB, scraping, Ollama, LightGBM e test/Playwright; aggiunto import guard opzionale su `ollama` in `ollama_client.py` (analogo a `db/connection.py`).
  - Creati `Dockerfile.demo` (SDK Docker HF Spaces porta `7860`, utente non-root `uid 1000` / `HOME=/home/user`, `torch` CPU-only, pre-download offline di `intfloat/multilingual-e5-base` in fase di build, `JUNTO_DEMO_MODE=1`, `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, `HEALTHCHECK` su `/_stcore/health`) e `.dockerignore` (build context `2.97 MB`).
  - Creato `.github/workflows/keep-demo-awake.yml` (cron giornaliero `0 7 * * *` + `workflow_dispatch`, ping HTTP GET verso `HF_SPACE_URL` con gestione pulita se non ancora configurata).
  - Creata guida `docs/deploy/DEPLOY_DEMO_HF.md` e aggiornato Context Routing in `AGENTS.md`.
  - Verifiche: `pytest --ignore=tests/e2e_uat_audit.py --ignore=tests/e2e_demo_audit.py -q` -> **`201 passed`** (zero regressioni); `docker build --check -f Dockerfile.demo .` -> **0 warning**; YAML workflow validato. (Il pull completo dei blob `python:3.12-slim` da `production.cloudfront.docker.com` ha restituito `503 Service Unavailable` sulla rete locale al momento del test.)
- [x] **Contrasto progress bar e didascalia Digest WCAG 2.1 AA (`2026-12-22`):**
  - Racchiusi barra di avanzamento e didascalia superiore in `st.container(key="digest_progress_box")` in `ui/pages/digest.py`.
  - Aggiunte variabili CSS theme-aware (`--progress-track`, `--progress-track-border`, `--progress-fill`) in `:root` in `ui/theme/css.py` e stili mirati sui selettori effettivi di Streamlit 1.58 (`[data-testid="stProgressBarTrack"]`, `[data-testid="stProgressBarTrack"] > div`, `.st-key-digest_progress_box`).
  - Quality Gate superata: `pytest tests/test_theme.py -q` (`54 passed`); verifica visiva e audit nel browser su `http://localhost:8521` (desktop `1280x800` e mobile `390x844`): `.st-key-digest_progress_box` coerente con `frosted_glass` (`--glass-bg: rgba(255, 255, 255, 0.76)`), contrasto didascalia `10.31:1` su `#FFFFFF` (`9.22:1` su `#EEF2FF`), bordo track `4.76:1` su `#FFFFFF`, riempimento vs track `3.48:1`, `0` overflow orizzontale su mobile e nessun troncamento.
- [x] **Configurazione Deploy Modalità Demo su Modal (`2026-12-22`):**
  - Creato `modal_app.py` con immagine nativa `modal.Image.debian_slim(python_version="3.12")`, `torch` CPU-only, `requirements-demo.txt`, pre-download offline di `intfloat/multilingual-e5-base` nella cache interna (`/opt/cache/huggingface`), whitelist file allineata a `Dockerfile.demo`, `@modal.web_server(port=8000, startup_timeout=120)`, `cwd="/app"`, `min_containers=0`, `max_containers=1`, `scaledown_window=300`, `@modal.concurrent(max_inputs=30)`, `cpu=(0.5, 2.0)`, `memory=(1024, 4096)`.
  - Hardening minimo applicato in `modal_app.py`: utente non-root `appuser` (uid 1000), `--client.showErrorDetails=none`, `--global.developmentMode=false`, `--server.fileWatcherType=none`, `--server.maxUploadSize=1`, `--server.maxMessageSize=50` ed esclusione estesa di `.env`, chiavi, `.pkl`/`.db` e `.git`.
  - Aggiunto `modal` a `requirements-dev.txt` (escluso da `requirements-demo.txt`).
  - Rimosso `.github/workflows/keep-demo-awake.yml` (non necessario su Modal); mantenuti `Dockerfile.demo`, `.dockerignore` e `docs/deploy/DEPLOY_DEMO_HF.md` come fallback Docker portabile.
  - Creata guida `docs/deploy/DEPLOY_DEMO_MODAL.md` e aggiornato `AGENTS.md` (Context Routing e comandi rapidi).
- [x] **Sistema di Invarianti Visive sul DOM (Livello 1 + Livello 2), Alberatura `docs/` e Learnings Routing (`2026-12-22`):**
  - Riorganizzata `docs/` in `docs/guidelines/` (`UI_GUIDELINES.md`), `docs/testing/` (`VISUAL_INVARIANTS_METHODOLOGY.md`, `UAT_CERTIFICATE.md`, `UAT_DEMO_CERTIFICATE.md`), `docs/deploy/` (`DEPLOY_DEMO_MODAL.md`, `DEPLOY_DEMO_HF.md`) e `docs/learnings/` (`README.md`, `ui-streamlit/`, `testing-e2e/`, `ranking-ml/`, `ingestion-db/`, `deploy-infra/`).
  - Creato motore condiviso `tests/visual_invariants.py` (`INV-PAGE-OVERFLOW`, `INV-CONTAINMENT`, `INV-FOCUS-RING`, `INV-NO-OVERLAP`, `INV-TRUNCATION`, `INV-WCAG-CONTRAST`, `INV-ROW-ALIGNMENT`) con screenshot ritagliati delle sole anomalie.
  - Creato Livello 1 isolato (`tests/fixtures/component_catalog_app.py` + `tests/e2e_visual_components.py` su porta `8521`, 30 checkpoint Desktop `1280x800` e Mobile `390x844`) e agganciato Livello 2 come sensore passivo in `tests/e2e_demo_audit.py` (20 checkpoint) e `tests/e2e_uat_audit.py`.
  - Bug reali individuati al primo run (`32` critici, `291` warning) e corretti in `ui/theme/css.py`: focus ring sovrapposto al testo sul combobox interno di `st.multiselect`/`st.selectbox`, focus ring tagliato su `st.text_input`/`st.text_area` e `st.tabs`, clipping verticale dei chip di `st.multiselect` su mobile (`390x844`) e troncamento precoce a `128 px`, più flex-shrinking (`min-width: 0; flex: 1 1 0%`) per non spingere `Clear all` fuori bordo nella sidebar stretta.
  - Introdotto il *Protocollo di Apprendimento Condizionale (Learnings Routing)* in `AGENTS.md` e popolate le prime 3 voci reali in `docs/learnings/ui-streamlit/` e `docs/learnings/testing-e2e/`.
  - Comandi di verifica: `.junto_venv\Scripts\python.exe tests/e2e_visual_components.py` (Livello 1: **30/30 PASS, 0 critici, 0 warning**), `.junto_venv\Scripts\python.exe tests/e2e_demo_audit.py` (Livello 2 passivo: **20/20 PASS, 0 critici, 0 warning**).
- [x] **Restyling UI Atomico `aurora-glass` v1.0.0 & Playbook Visual-to-Token-to-Code (`2026-12-23`):**
  - Consolidato il playbook riutilizzabile in `docs/playbooks/visual-to-token-to-code.md` (con `docs/playbooks/README.md` e routing in `AGENTS.md`) e archiviati i 4 mockup di riferimento PNG in `ui/themes/aurora-glass/references/`.
  - Implementata architettura Design Vision Pack in `ui/themes/` (`registry.py`, `loader.py`, `aurora-glass/{manifest.json,tokens.json,overrides.css}`, fallback atomico `legacy-v1/`) e compilatore dinamico `ui/theme/loader.py` (`tokens.json` -> `:root` CSS + configurazione Plotly trasparente, override via `JUNTO_THEME` o `config/settings.yaml` `ui.theme: aurora-glass`, aggiornato `.streamlit/config.toml`).
  - Riconfigurati i componenti UI su classi semantiche `aurora-glass` senza emoji pesanti (icone Material bundled `:material/...` e SVG inline `stroke="currentColor"`): `ui/widgets.py` (barra discreta a segmenti, KPI card 32px, header di pagina), `ui/app.py`, `ui/profile_gate.py` (avatar gradiente con ring e card allineate via `key="ag_card_*"`), `ui/components/job_card.py` (badge gradiente, metadata strip SVG, pulsanti puliti), `ui/pages/digest.py` (progress card a 10 segmenti), `ui/pages/stats.py` (card modello `14/30`, 4 KPI 32px, grafici Plotly trasparenti), `onboarding/wizard.py` (step card a 5 segmenti), `demo/ui.py`, `ui/pages/{bookmarked,history,profile,settings}.py`, `ui/splash.py`.
  - Aggiunta certificazione deterministica dei token `tests/e2e_visual_tokens.py` (**33/33 PASS** su `getComputedStyle()` Desktop & Mobile), estesa `tests/test_theme.py`, aggiornati `tests/fixtures/component_catalog_app.py`, `tests/e2e_demo_audit.py` e `tests/e2e_uat_audit.py`.
  - Verifiche: `pytest` (`225 passed`, 0 regressioni), `tests/e2e_visual_components.py` (**30/30 PASS**, 0 critici, 0 warning), `tests/e2e_visual_tokens.py` (**33/33 PASS**), `tests/e2e_demo_audit.py --strict-visual` (**20/20 PASS** invarianti L2, WCAG 10/10, 0 overflow, 0 em dash), switch atomico live verificato (`JUNTO_THEME=legacy-v1` -> `aurora-glass`, 0 eccezioni su Gate e Digest) + ispezione visiva di tutti gli screenshot Desktop (`1280x800`) e Mobile (`390x844`).
  - Allineamento demo deploy: `ui/themes/` incluso integralmente nei container (`manifest.json`, `tokens.json`, `overrides.css`, `loader.py`, `registry.py`), escludendo i 4 PNG pesanti di `ui/themes/*/references/` (`4.09 MB`) in `modal_app.py` (`UI_IGNORE`) e `.dockerignore` (usato da `Dockerfile.demo`).
  - Aggiunto apprendimento riutilizzabile in `docs/learnings/ui-streamlit/container-border-keys-and-gradient-wcag.md`.

## KPI Benchmark & UAT

| KPI | Baseline | Post-Fix (`2026-12-16`) |
|---|---|---|
| Tempo ingest singolo profilo (`profile_169`) | 18-32 min (picchi 79.5 min) | **4 min 29 s** (~80% risparmio) |
| Latenza "Cambia profilo" -> Profile Gate | Multi-secondo / blocco | **950 - 1235 ms** (PASS < 1.5s) |
| Monkey Fuzzer (120 azioni Desktop + Mobile) | N/D | **489.2 ms avg**, 0 crash, 0 HTTP 5xx |

## Checkpoint / TODO (Modalità Demo Online)

- **Fatto:**
  - [x] **Step 1:** `tools/export_demo_data.py` e `demo_data/snapshot.json` (160 annunci reali bilanciati su 5 macro-settori, offset date relativi, 3 profili pre-popolati anonimizzati).
  - [x] **Step 2:** Modalità Demo in-memory isolata per sessione (`JUNTO_DEMO_MODE=1`) con idratazione date a runtime, Wizard libero con `e5-base` e avviso catalogo ristretto, `profile_text` deterministico con avviso potenzialità LLM in produzione, aggiornamento live Rocchio, campionamento su "Cerca nuovi annunci", banner Demo + `↺ Ripristina demo`, test automatici verdi (`201 passed`) e verifica visiva Desktop/Mobile.
  - [x] **Step 3:** `requirements-demo.txt`, `Dockerfile.demo` (porta `7860`, non-root `uid 1000`, `torch` CPU-only, pre-download `e5-base` offline), `.dockerignore` e `docs/deploy/DEPLOY_DEMO_HF.md` mantenuti come fallback Docker portabile.
  - [x] **Step 4 (Modal):** `modal_app.py`, `modal` in `requirements-dev.txt`, rimosso `.github/workflows/keep-demo-awake.yml`, creata guida `docs/deploy/DEPLOY_DEMO_MODAL.md`.
- **Prossima azione lato utente (deploy online su Modal):**
  1. Impostare lo Spend Limit a `$0` nella dashboard Modal.
  2. Installare `modal` in `.junto_venv` ed eseguire `.junto_venv\Scripts\python.exe -m modal setup`.
  3. Testare con `modal serve modal_app.py` e pubblicare con `modal deploy modal_app.py`.

## Altri Prossimi Step

1. Ottimizzare la latenza a freddo del primo `Entra` su profilo (`4.6 s`) valutando il caching o il pre-calcolo asincrono di `get_scores()`.
2. Alzare la test coverage su `enrichment/extractor.py` (36%), `ranking/scorer.py` (27%) e `ui/pages/*`.
