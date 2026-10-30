COMPREHENSIVE CODEBASE ANALYSIS — Junto Job Agent
1. OVERALL DIRECTORY STRUCTURE
junto/
├── config/
│   └── settings.yaml           # All tunable parameters
├── cron/
│   ├── daily_ingestion.sh      # Scheduled scraper + embedder
│   └── weekly_retrain.sh       # Scheduled LightGBM retraining
├── data/                       # Raw scraped DataFrames (Parquet)
├── db/
│   ├── schema.sql              # PostgreSQL schema (5 tables)
│   ├── connection.py           # psycopg2 + pgvector helper
│   └── logging_config.py       # Centralized rotating-file + console logging
├── docs/                       # MkDocs documentation
├── enrichment/
│   ├── __init__.py             # Package docstring
│   ├── heuristic.py            # Regex-based tagging (no LLM)
│   └── extractor.py            # LLM-based key-point & sentence extraction
├── ingestion/
│   ├── __init__.py
│   ├── scraper.py              # JobSpy wrapper + DB upsert + embedding
│   ├── query_generator.py      # Ollama LLM → search queries
│   └── embedder.py             # sentence-transformers (768-dim, multilingual-e5-base)
├── onboarding/
│   └── wizard.py               # 4-step Streamlit wizard + LLM profile synthesis
├── ranking/
│   ├── __init__.py
│   ├── selector.py             # Epsilon-greedy digest builder
│   ├── scorer.py               # Cosine similarity (Rocchio) or LightGBM scoring
│   ├── rocchio.py              # Rocchio vector update (alpha/beta/gamma)
│   └── trainer.py              # LightGBM trainer with NDCG@10 validation
├── tools/                      # Documentation generators
├── ui/
│   ├── __init__.py
│   ├── app.py                  # Streamlit entry point + navigation
│   ├── components/
│   │   └── job_card.py         # Reusable job card renderer
│   └── pages/
│       ├── digest.py           # Daily Digest (main rating flow)
│       ├── bookmarked.py       # Saved/bookmarked jobs
│       ├── history.py          # Rated job history with filters
│       ├── profile.py          # User profile display + reset
│       └── stats.py            # Charts + retrain button
├── design_tokens.py            # CSS theme, colors, fonts, thresholds
└── utils/
    └── run_pyan.py             # Call-graph generator
2. COMPLETE FLOW: FROM SESSION START TO JOB CARD DISPLAY TO RATING
Step 0: Onboarding
- File: ui/app.py lines 53-57 → onboarding/wizard.py
- Before any page is shown, _has_profile() checks if the user_profile table has a row (uncached — must reflect fresh DB state after onboarding).
- If no profile, the 4-step wizard runs: (A) identity, (B) skills, (C) preferences, (D) deal-breakers.
- On save, the wizard calls _synthesize_profile() which uses Ollama LLM to generate a narrative profile_text, then embed_single() computes a 768-dim embedding. Both are written to user_profile.
Step 1: Navigation Activation
- File: ui/app.py lines 59-85
- Once profile exists, st.navigation declares 5 pages: Daily Digest (default), Bookmarked, Storico, Profilo, Stats.
- Sidebar has a "🔄 Aggiorna job" button that sets st.session_state.trigger_refresh = True.
Step 2: Daily Digest — Session Initialization
- File: ui/pages/digest.py, function run()
- On first render of the digest page:
1. _get_profile() fetches id, model_phase, profile_text, onboarding_answers.
2. _load_profile_skills() extracts CSV skills from onboarding JSONB.
3. build_digest(profile_id) from ranking/selector.py uses epsilon-greedy (85% exploitation from top scores, 15% random from offset 50+ pool). Returns a shuffled list of job_ids (default 20).
4. get_scores(profile_id) from ranking/scorer.py pre-computes match scores (cosine similarity or LightGBM) once.
5. _get_or_create_session() creates/retrieves a ranking_sessions row for today.
Step 3: Refresh Jobs (Manual Trigger)
- File: ui/pages/digest.py, _handle_refresh_button() and _refresh_jobs()
- When the user clicks "Aggiorna job" in the sidebar:
1. Checks min_refresh_interval_hours (default 6h) from last scraped_at.
2. generate_queries() calls Ollama LLM to produce 5-8 search queries.
3. scrape_and_store() calls JobSpy for each query on LinkedIn/Indeed/Glassdoor, upserts to DB.
4. _embed_new_jobs() computes 768-dim embeddings for new rows.
5. tag_unprocessed_jobs() runs heuristic tagging (regex seniority/language/skill matching).
6. enrich_top_pool() runs LLM enrichment on the top-40 ranked jobs (configurable).
7. Session state keys digest_ids, digest_index, digest_session_id are cleared to force recalc.
Step 4: Job Card Display
- File: ui/pages/digest.py lines 432-454 → ui/components/job_card.py
- One job at a time is shown at digest_ids[digest_index].
- _load_jobs() fetches the full row from jobs table, including enriched_keypoints, enriched_sentences, enriched_at.
- _enrich_with_score() adds match_score from pre-computed scores dict.
- _ensure_jobs_enriched() is an on-demand enrichment fallback: if the job lacks enriched_at (exploration jobs outside the pre-enriched top pool), it calls enrich_jobs() with a spinner one-at-a-time.
- User picks card variant: "keypoints" (bullet list) or "highlighted" (full text with important sentences highlighted in green).
- render_job_card() renders:
- Title + match % badge (color-coded: green >= 80%, amber 50-79%, gray < 50%).
- Company · location · work mode.
- Skill match pills (intersection of profile skills with job text).
- Salary, job type, days ago, source.
- Description variant: key-point bullets or highlighted sentences.
- Link to original job posting.
Step 5: Rating
- File: ui/components/job_card.py lines 277-296
- 7 columns of buttons: ratings 1-5 (emojis), "Rimanda" (skip), "Salva" (bookmark).
- Clicking a rating button sets st.session_state["pending_rating"] = (job_id, rating) and calls st.rerun().
- Back in digest.py (lines 373-379), the pending rating is popped, _save_rating() writes to feedback table (with ON CONFLICT UPDATE), increments jobs_rated in the session, calls update_profile_embedding() (Rocchio), advances digest_index, and reruns.
- Skip: saves was_skipped = TRUE, advances index.
- Bookmark: saves was_bookmarked = TRUE, shows toast, stays on same card.
Step 6: Session Completion
- When idx >= total, shows congratulations with today's rating bar chart and a "Restart" button that clears session state keys.
3. WHERE/HOW ENRICHMENT AND LLM CALLS HAPPEN
Three separate LLM usage points (all via Ollama):
#	Module	Function	What It Does
1	onboarding/wizard.py	_synthesize_profile()	Takes onboarding answers as JSON, prompts Qwen to write a 200-word narrative profile in 3rd person. Fallback: template string.
2	ingestion/query_generator.py	generate_queries()	Takes profile_text + answers, prompts Qwen to output a JSON array of 5-8 2-5 word search queries. Fallback: role + location combos.
3	enrichment/extractor.py	_llm_extract()	Takes title + company + description (first 4000 chars), prompts Qwen to return JSON with key_points (up to 6 bullets) and important_sentences (up to 5 verbatim sentences).
Enrichment Pipeline (two layers):
1. Heuristic layer (enrichment/heuristic.py):
- Regex-based, no LLM, runs on every scraped job.
- Outputs heuristic_tags (JSONB): seniority_level, required_languages, skill_matches, job_area.
- Called by tag_unprocessed_jobs() which processes all jobs WHERE heuristic_tags IS NULL.
2. LLM layer (enrichment/extractor.py):
- Single Ollama call per job produces both key_points and important_sentences.
- enrich_top_pool(profile_id, max_jobs=40): scores all jobs, takes top-N ranked, enriches only those lacking enriched_at.
- enrich_jobs(job_ids): one-at-a-time enrichment for specific jobs. Used as on-demand fallback in ui/pages/digest.py:_ensure_jobs_enriched() for exploration jobs.
- Stores results in jobs.enriched_keypoints (JSONB) and jobs.enriched_sentences (JSONB), also sets jobs.enriched_at timestamp.
- Toggle: settings.yaml → enrichment.llm_enabled: true/false.
- Key config: max_llm_jobs: 40, key_points_count: 6, sentences_count: 5, sentence_match_threshold: 85 (RapidFuzz similarity).
Important: enrichment is always pre-computed and stored in the DB, never done at render time, except for the on-demand fallback in _ensure_jobs_enriched() which shows a spinner.
4. DATA STRUCTURES FOR JOBS AND SESSIONS
jobs table (from db/schema.sql):
Column	Type
id	SERIAL PK
source	VARCHAR(50)
external_id	VARCHAR(255) UNIQUE
title	VARCHAR(500)
company	VARCHAR(255)
location	VARCHAR(255)
is_remote	BOOLEAN
job_type	VARCHAR(50)
salary_min/max	NUMERIC
salary_currency	VARCHAR(10)
description	TEXT
url	TEXT
date_posted	DATE
embedding	vector(768)
scraped_at	TIMESTAMP
metadata	JSONB
heuristic_tags	JSONB
enriched_keypoints	JSONB
enriched_sentences	JSONB
enriched_at	TIMESTAMP
Index: IVFFlat on embedding vector_cosine_ops.
feedback table:
Column	Type
id	SERIAL PK
job_id	FK → jobs
rating	SMALLINT 1-5
was_opened	BOOLEAN
was_bookmarked	BOOLEAN
was_applied	BOOLEAN
was_skipped	BOOLEAN
rated_at	TIMESTAMP
session_id	INTEGER
ranking_sessions table:
Column	Type
id	SERIAL PK
session_date	DATE DEFAULT today
model_phase	VARCHAR(20)
jobs_shown	INTEGER
jobs_rated	INTEGER DEFAULT 0
profile_version	TIMESTAMP
user_profile table:
Column	Type
id	SERIAL PK
onboarding_answers	JSONB
profile_text	TEXT
profile_embedding	vector(768)
model_phase	VARCHAR(20)
created_at/updated_at	TIMESTAMP
model_checkpoints table:
Column	Type
id	SERIAL PK
trained_at	TIMESTAMP
feedback_count	INTEGER
model_blob	BYTEA
val_ndcg	FLOAT
5. SESSION STATE MANAGEMENT
Streamlit session state keys used across the app:
Key	Set In	Used In
trigger_refresh	ui/app.py sidebar button	digest.py:_handle_refresh_button()
digest_ids	digest.py:run()	digest.py continuously
digest_index	digest.py:run()	digest.py continuously
digest_session_id	digest.py:run()	digest.py:_save_rating()
digest_scores	digest.py:run()	digest.py:_enrich_with_score()
profile_skills	digest.py:run()	job_card.py:render_job_card()
pending_rating	job_card.py button handler	digest.py:run()
pending_skip	job_card.py button handler	digest.py:run()
pending_bookmark	job_card.py button handler	digest.py:run()
card_variant	digest.py:run()	digest.py:render_job_card()
ob_step	onboarding/wizard.py	wizard
ob_answers	onboarding/wizard.py	wizard
Persistence pattern: All digest state (digest_ids, digest_index, digest_session_id) persists across reruns/resets but is cleared when:
- User clicks "Restart" after completing the digest.
- Jobs are refreshed (new scraping happens).
- Onboarding is reset (profile deleted).
No st.cache_data or st.cache_resource decorators are used anywhere except @lru_cache(maxsize=1) on _sentence_match_threshold() in job_card.py which caches the YAML config read for sentence match threshold. The @st.cache_data decorator on get_scores() in scorer.py is commented out (line 32).
6. RANKING MODULE STRUCTURE
ranking/
├── __init__.py          # Empty
├── selector.py          # build_digest() — epsilon-greedy selection
├── scorer.py            # get_scores() — dispatches Rocchio or LightGBM
├── rocchio.py           # update_profile_embedding() — vector update after rating
└── trainer.py           # maybe_retrain() — LightGBM training + checkpoint comparison
Phase logic:
- Rocchio phase (< 30 feedback): get_scores() computes cosine similarity between user_profile.profile_embedding and each job's embedding. After each rating, update_profile_embedding() pushes the profile vector toward positive jobs (rating >= 4, weight beta=0.8) and away from negative jobs (rating <= 2, weight gamma=0.5), anchored by the original seed (weight alpha=1.0).
- LightGBM phase (>= 30 feedback): get_scores() loads the best checkpoint from model_checkpoints, extracts 7 features per job (sim_score, title_sim, is_remote, salary_match, seniority_match (hardcoded 0), days_since_posted, source_id), and returns model predictions. seniority_match is a placeholder set to 0 — not yet implemented.
Epsilon-greedy digest (selector.py):
- n = 20 jobs: 17 exploitation (top-ranked), 3 exploration (random from jobs beyond offset 50).
- Result is shuffled to intermix.
7. EXISTING CACHING MECHANISMS
1. Session-level caching (Streamlit session state — in-memory, per browser session):
- digest_ids, digest_scores, profile_skills are computed once per digest session and reused across reruns.
- Cleared on refresh or digest restart.
2. Database-level caching (idempotent writes, computed-once):
- jobs.enriched_keypoints, jobs.enriched_sentences, jobs.enriched_at — pre-computed and only regenerated when missing.
- jobs.heuristic_tags — pre-computed, only for rows where it's NULL.
- jobs.embedding — pre-computed, only for rows where it's NULL.
3. @lru_cache (in ui/components/job_card.py:90-99):
- _sentence_match_threshold() caches the YAML config read for the sentence_match_threshold value.
4. Module-level singleton (in ingestion/embedder.py):
- The SentenceTransformer model is a module-level global _model, loaded once and reused.
5. Commented-out cache (in ranking/scorer.py:32):
- # @st.cache_data() — deliberately disabled to ensure scores always reflect the latest Rocchio updates.
8. COMPLETE FILE INDEX WITH ROLES
File	Lines	Role
ui/app.py	85	Streamlit entry point, onboarding guard, navigation declaration, injects CSS
ui/pages/digest.py	455	Main daily rating flow: digest build, job loading, refresh pipeline, rating/skip/bookmark handlers, session management
ui/pages/bookmarked.py	85	Bookmarks page: loads bookmarked jobs, toggle applied status
ui/pages/history.py	94	History page: filterable list of rated jobs
ui/pages/profile.py	148	Profile display: model phase badge, skills as badges, deal-breakers, reset button
ui/pages/stats.py	224	Charts (ratings, time series, sources, remote vs. office), retrain model button
ui/components/job_card.py	298	Reusable card renderer: skill extraction, score badge, key-point/highlighted variants, rating buttons
design_tokens.py	176	Centralized CSS theme, color tokens, score-to-color mapping
enrichment/__init__.py	10	Package docstring describing two-layer architecture
enrichment/heuristic.py	123	Regex tagging: seniority, languages, skill matches, job area
enrichment/extractor.py	177	LLM extraction: _llm_extract(), enrich_jobs(), enrich_top_pool()
ranking/selector.py	55	Epsilon-greedy digest builder
ranking/scorer.py	202	Score dispatcher: cosine similarity or LightGBM prediction
ranking/rocchio.py	88	Rocchio profile vector update after each rating
ranking/trainer.py	186	LightGBM training with NDCG@10 validation, checkpoint save
onboarding/wizard.py	306	4-step Streamlit wizard, LLM profile synthesis, DB save
ingestion/scraper.py	321	JobSpy wrapper, DB upsert, salary extraction, embedding batch
ingestion/query_generator.py	80	LLM → search queries (with fallback)
ingestion/embedder.py	35	Sentence transformer wrapper (multilingual-e5-base, 768-dim)
db/schema.sql	86	PostgreSQL schema: 5 tables with indices and constraints
db/connection.py	19	psycopg2 + pgvector connection factory
db/logging_config.py	121	Rotating file + console logging, scraper-specific logger
config/settings.yaml	54	All parameters: digest size, Rocchio weights, LLM model, scraping, enrichment
cron/daily_ingestion.sh	76	Scheduled scraper run
cron/weekly_retrain.sh	60	Scheduled retrain run