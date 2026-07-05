# Architecture Overview

## System Design

Junto is a **single-user, self-hosted job search agent** designed to run on Windows machines with minimal dependencies. The system combines web scraping, semantic search, and machine learning to deliver personalized job recommendations.

### Design Principles

1. **Single-user by design** — No authentication, no multi-tenancy. All code assumes exactly one `user_profile` row in the database.
2. **Local LLM first** — Ollama (Qwen 2.5) runs locally; all embeddings and query generation are done offline.
3. **Manual triggers** — No cron jobs or git hooks. Users explicitly click buttons in the UI to refresh jobs or retrain the model.
4. **Docker for Windows compatibility** — pgvector is included in Docker; eliminates need for Visual Studio Build Tools on Windows.
5. **Epsilon-greedy exploration** — 15% of daily recommendations are random; prevents overfitting to early feedback.

## Core Modules

### Ingestion Pipeline (`ingestion/`)

Runs on demand when the user clicks "🔄 Aggiorna job" in the UI.

- **`scraper.py`** — Uses `python-jobspy` to fetch jobs from LinkedIn, Indeed, and Glassdoor (last 48 hours, 50 results per query)
- **`query_generator.py`** — Uses Ollama + Qwen 2.5 to generate search terms from the user profile
- **`embedder.py`** — Batch embeds job descriptions using `sentence-transformers` (768-dim vectors)

**Output:** New job listings stored in `jobs` table with embeddings ready for ranking.

### Ranking Pipeline (`ranking/`)

- **Phase 1: Rocchio** (< 30 feedback) — Cosine similarity scoring on the dynamically-updated user profile vector
  - **`rocchio.py`** — Updates profile vector using Rocchio formula (alpha/beta/gamma weights in `settings.yaml`)
  - **`scorer.py`** — Scores all jobs against the updated profile vector
  
- **Phase 2: LightGBM** (≥ 30 feedback) — Regression-based ranking on 7 engineered features
  - **`trainer.py`** — Trains LightGBM on user feedback, validates via NDCG@10, saves checkpoint to DB
  - **`scorer.py`** — Uses trained model for scoring (if active)
  - **Auto-switch:** On retrain, if LightGBM checkpoint improves over previous best, `user_profile.model_phase` switches to 'lgbm'

- **Selection** — **`selector.py`** uses epsilon-greedy: 85% from top 20 by score, 15% random from pool of 50+

### Onboarding (`onboarding/`)

Runs once on first app load. Multi-step Streamlit wizard:

1. Career level (junior/mid/senior)
2. Desired roles (free text, ~50 words)
3. Tech stack (comma-separated)
4. Preferences (remote, salary, etc.)

**Output:** Synthesized into `profile_text` via Ollama, embedded, and stored in `user_profile`.

### UI (`ui/`)

Streamlit app with multi-page navigation:

- **Daily Digest** — Shows 20 ranked jobs + 3 random; user rates 1–5
- **Bookmarked** — Saved jobs; mark as "applied"
- **History** — All jobs ever rated; filter by date/rating/source
- **Profile** — View synthesized profile; reset option
- **Stats** — Charts over time; "Retrain Model" button (appears if ≥ 30 feedback)

## Data Flow

```
┌──────────────────┐
│  User Onboarding │
└────────┬─────────┘
         │ synthesizes profile + embeds
         ↓
    ┌─────────────┐
    │user_profile │ (768-dim embedding)
    └─────────────┘
         │
         │ periodically queries
         ↓
  ┌─────────────────────┐
  │ Ingestion Pipeline  │ (manual trigger)
  │ - JobSpy scraper    │
  │ - Query generation  │
  │ - Batch embedding   │
  └────────┬────────────┘
           │
           ↓
      ┌─────────┐
      │  jobs   │ (with embeddings)
      └────┬────┘
           │
           │ daily digest request
           ↓
  ┌──────────────────────────┐
  │  Ranking Pipeline        │
  │ - Rocchio or LightGBM    │
  │ - Epsilon-greedy select  │
  └────────┬─────────────────┘
           │
           ↓
   ┌──────────────────┐
   │ Digest (23 jobs) │
   └────────┬─────────┘
            │ user rates
            ↓
    ┌──────────────┐
    │  feedback    │
    └────────┬─────┘
             │ updates
             ↓
    ┌────────────────┐
    │ user_profile   │ (Rocchio update)
    │ (or retrain)   │ (LightGBM if ≥30)
    └────────────────┘
```

## Database Schema

The schema consists of 4 core tables + 1 checkpoint table (see `architecture/database-schema.md` for details).

**Key constraints:**
- `feedback(job_id)` is UNIQUE — each job can only be rated once
- `jobs(external_id)` is UNIQUE — prevents duplicates across scrapes
- `user_profile` is single-row (applications assume LIMIT 1)

## Model Phases

### Rocchio Phase (< 30 feedback)

Uses the formula:
```
new_profile = alpha * profile + beta * sum(positive) - gamma * sum(negative)
```

where:
- `alpha`, `beta`, `gamma` are configurable weights in `settings.yaml`
- `positive` = jobs rated ≥ 4
- `negative` = jobs rated ≤ 2

**Why:** Fast, interpretable, works with cold-start (few ratings). Cosine similarity on profile vector is the score.

### LightGBM Phase (≥ 30 feedback)

Auto-trained when feedback count reaches 30. Features:

| Feature | Source |
|---|---|
| `cosine_sim` | Profile embedding vs. job embedding |
| `title_sim` | Profile roles vs. job title (semantic) |
| `is_remote` | Job location metadata |
| `salary_match` | Salary range vs. user preferences |
| `seniority_match` | Job level vs. user level |
| `days_old` | How recent the job posting is |
| `source` | Which job board (LinkedIn, Indeed, etc.) |

**Checkpoint logic:** Model is saved only if it improves NDCG@10 over the previous checkpoint. Phase auto-switches if checkpoint passes validation.

## Configuration

All parameters in `config/settings.yaml`:

```yaml
digest:
  n_jobs_per_session: 20
  epsilon_exploration: 0.15
  exploration_pool_offset: 50

rocchio:
  alpha: 1.0
  beta: 0.8
  gamma: 0.5

lgbm:
  min_feedback_to_train: 30

scraping:
  sources: [linkedin, indeed, glassdoor]
  results_per_query: 50
  hours_old: 48
  min_refresh_interval_hours: 6

embedding:
  model: "intfloat/multilingual-e5-base"
  max_tokens: 512

ollama:
  model: "qwen2.5"
  base_url: "http://localhost:11434"
```

Settings are reloaded on every cron run; no app restart needed.

## Dependencies

### External Services
- **Ollama** (local LLM, port 11434)
- **PostgreSQL + pgvector** (Docker container, port 5432)
- **Job boards** (LinkedIn, Indeed, Glassdoor via JobSpy)

### Python Libraries
- `sentence-transformers` — 768-dim embeddings
- `python-jobspy` — Job scraping
- `lightgbm` — Gradient boosting
- `streamlit` — Web UI
- `psycopg2` — PostgreSQL driver
- `ollama` — Ollama API client

## Known Quirks

1. **Onboarding must run first** — Database won't have `user_profile` until wizard completes
2. **Ollama latency** — Embedding and query generation hang if Ollama is down or slow (no timeout set)
3. **No automated tests** — Manual testing and ad-hoc validation only
4. **Windows bash scripts** — Cron tasks are bash; would need adaptation for Task Scheduler
5. **Single-page sessions** — Streamlit refreshes on each interaction; session state is in `st.session_state` dict
