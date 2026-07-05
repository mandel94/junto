# Job Search Agent — Local Deployment Spec (Windows)
> Version 2.1 — Windows local machine variant of the architecture document

---

## 1. Goal

Self-hosted, single-user, zero-cost agent that:
1. Aggregates job listings from multiple sources (LinkedIn, Indeed, Glassdoor…) based on a user profile
2. Ranks them by profile fit using semantic embeddings + a learned preference model
3. Presents a **daily digest** of N job cards to rate on a 1–5 Likert scale
4. Uses feedback to iteratively refine the profile and the ranking

**Differences from v1.0 (VM deployment):**
- Runs entirely on a Windows 10/11 local machine — no cloud infrastructure required
- Scheduled cron jobs are replaced by **manual triggers in the Streamlit UI**
- LightGBM retraining is triggered on demand from the Stats page, not by a weekly cron
- PostgreSQL + pgvector run inside **Docker Desktop** — the only reliable way to use pgvector on Windows without a C compiler toolchain

---

## 2. Technology Stack (100% free, local)

| Layer | Tool | Notes |
|---|---|---|
| Scraping | `python-jobspy` | LinkedIn + Indeed + Glassdoor + Google Jobs |
| Local LLM | Ollama (Qwen2.5 / Llama 3.x) | Query generation, onboarding NLP |
| Embedding | `sentence-transformers` — `intfloat/multilingual-e5-base` | 768 dim, multilingual IT/EN |
| Vector storage | PostgreSQL + pgvector | Runs in **Docker Desktop** |
| Preference model | scikit-learn (phase 1) → LightGBM (phase 2) | Automatic progression |
| Scheduler | **Streamlit UI button** | Replaces cron — user-triggered ingestion |
| Interface | **Streamlit** | Browser-based, runs on localhost |
| Infrastructure | **Windows 10/11 local machine** | Min 8 GB RAM, 16 GB recommended |

### Minimum hardware requirements

| Resource | Minimum | Recommended |
|---|---|---|
| RAM | 8 GB | **16 GB** |
| CPU | 4 cores | 6+ cores |
| Free disk | 20 GB | 50 GB |
| GPU | not required | optional (speeds up Ollama) |

With 16 GB RAM, all components run comfortably in parallel: PostgreSQL, sentence-transformers,
Ollama (Qwen2.5), and Streamlit.

---

## 3. Database Schema (PostgreSQL + pgvector)

No changes from v1.0. Install PostgreSQL and pgvector locally.

```sql
-- Vector extension
CREATE EXTENSION IF NOT EXISTS vector;

-- ─────────────────────────────────────────
-- User profile (single-user: always 1 row)
-- ─────────────────────────────────────────
CREATE TABLE user_profile (
    id                  SERIAL PRIMARY KEY,
    onboarding_answers  JSONB NOT NULL,
    profile_text        TEXT NOT NULL,
    profile_embedding   vector(768),
    model_phase         VARCHAR(20) DEFAULT 'rocchio',  -- 'rocchio' | 'lgbm'
    created_at          TIMESTAMP DEFAULT now(),
    updated_at          TIMESTAMP DEFAULT now()
);

-- ─────────────────────────────────────────
-- Job listings
-- ─────────────────────────────────────────
CREATE TABLE jobs (
    id              SERIAL PRIMARY KEY,
    source          VARCHAR(50)  NOT NULL,
    external_id     VARCHAR(255) UNIQUE NOT NULL,
    title           VARCHAR(500) NOT NULL,
    company         VARCHAR(255),
    location        VARCHAR(255),
    is_remote       BOOLEAN,
    job_type        VARCHAR(50),
    salary_min      NUMERIC,
    salary_max      NUMERIC,
    salary_currency VARCHAR(10),
    description     TEXT,
    url             TEXT,
    date_posted     DATE,
    embedding       vector(768),
    scraped_at      TIMESTAMP DEFAULT now(),
    metadata        JSONB
);

CREATE INDEX ON jobs USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- ─────────────────────────────────────────
-- User feedback
-- ─────────────────────────────────────────
CREATE TABLE feedback (
    id              SERIAL PRIMARY KEY,
    job_id          INTEGER REFERENCES jobs(id) ON DELETE CASCADE,
    rating          SMALLINT CHECK (rating BETWEEN 1 AND 5),
    was_opened      BOOLEAN DEFAULT FALSE,
    was_bookmarked  BOOLEAN DEFAULT FALSE,
    was_applied     BOOLEAN DEFAULT FALSE,
    was_skipped     BOOLEAN DEFAULT FALSE,
    rated_at        TIMESTAMP DEFAULT now(),
    session_id      INTEGER
);

CREATE UNIQUE INDEX ON feedback (job_id);

-- ─────────────────────────────────────────
-- Ranking sessions (audit trail)
-- ─────────────────────────────────────────
CREATE TABLE ranking_sessions (
    id              SERIAL PRIMARY KEY,
    session_date    DATE DEFAULT CURRENT_DATE,
    model_phase     VARCHAR(20),
    jobs_shown      INTEGER,
    jobs_rated      INTEGER DEFAULT 0,
    profile_version TIMESTAMP
);

-- ─────────────────────────────────────────
-- LightGBM model checkpoints
-- ─────────────────────────────────────────
CREATE TABLE model_checkpoints (
    id              SERIAL PRIMARY KEY,
    trained_at      TIMESTAMP DEFAULT now(),
    feedback_count  INTEGER,
    model_blob      BYTEA,
    val_ndcg        FLOAT
);
```

### Local setup (Windows — Docker)

pgvector requires a C compiler to build from source, which makes native Windows installation
impractical. Docker Desktop is the recommended approach: the official `pgvector/pgvector` image
ships with the extension pre-installed.

Add a `docker-compose.yml` at the repo root:

```yaml
# docker-compose.yml
services:
  postgres:
    image: pgvector/pgvector:pg16
    environment:
      POSTGRES_DB: junto
      POSTGRES_USER: junto
      POSTGRES_PASSWORD: junto_password
    ports:
      - "5432:5432"
    volumes:
      - junto_pgdata:/var/lib/postgresql/data
      - ./db/schema.sql:/docker-entrypoint-initdb.d/schema.sql

volumes:
  junto_pgdata:
```

```powershell
# Start the database (from repo root, PowerShell)
docker compose up -d

# Verify pgvector is active
docker exec -it <container_name> psql -U junto -d junto -c "\dx"

# Stop when not in use
docker compose down
```

The schema is applied automatically on first startup via the
`/docker-entrypoint-initdb.d/` mount. On subsequent starts, the
volume preserves all data.

---

## 4. Onboarding — Question Flow

No changes from v1.0. Multi-step Streamlit wizard with four blocks.

### Block A — Professional Identity
| Question | Input type |
|---|---|
| What is your current or most recent role? | free text |
| How many years of total experience do you have? | select (0–1 / 2–5 / 6–10 / 10+) |
| What sector/industry have you mainly worked in? | multiselect + free text |
| What seniority level are you targeting? | select (junior / mid / senior / lead / exec) |

### Block B — Skills
| Question | Input type |
|---|---|
| List your 5 main technical skills | free text (comma-separated) |
| Do you have soft skills you want to highlight? | free text |
| Are there technologies/tools you want to learn? | free text |

### Block C — Work Preferences
| Question | Input type |
|---|---|
| Preferred work arrangement | select (remote / hybrid / on-site) |
| Acceptable city/geographic area | free text |
| Open to travel or relocation? | select (no / occasionally / yes) |
| Expected salary range (optional) | number input (min–max) |
| Preferred company size | multiselect (startup / SME / corporate / any) |

### Block D — Negative Filters (deal-breakers)
| Question | Input type |
|---|---|
| Roles/titles you do NOT want to see | free text |
| Sectors to exclude | multiselect |
| Anything else to filter out | free text |

### LLM Synthesis
```
profile_text = LLM("You are a recruitment expert.
Summarise these onboarding answers into a descriptive paragraph
capturing the user's professional identity, key skills, preferences
and constraints. Write in third person, neutral tone, max 200 words.
ANSWERS: {onboarding_answers}")
```
`profile_text` is embedded with `multilingual-e5-base` → saved as `profile_embedding`.

---

## 5. Ingestion Pipeline (manual trigger)

> **Change from v1.0:** the cron job is replaced by a button in the Streamlit sidebar.
> The user presses "Refresh Jobs" when they want to update the listing pool — typically once a day before reviewing the digest.

### Trigger flow

```
[User clicks "Refresh Jobs" in sidebar] → ingestion.py
    │
    ├─ 1. Generate search queries via LLM
    │      Input:  profile_text + structured profile
    │      Output: list of JobSpy queries
    │              e.g. ["data engineer Milano", "ML engineer remote Italy"]
    │
    ├─ 2. Call JobSpy for each query
    │      site_name:       ["linkedin", "indeed", "glassdoor"]
    │      results_wanted:  50 per query
    │      hours_old:       48 (recent listings only)
    │
    ├─ 3. Deduplication via external_id (UPSERT ON CONFLICT DO NOTHING)
    │
    ├─ 4. Batch embedding (new records only)
    │      input_text = f"passage: {title} {company} {description[:512]}"
    │      → vector(768) → INSERT into jobs.embedding
    │
    └─ 5. Log in ranking_sessions
```

### UI behaviour during ingestion

- Sidebar button shows a spinner while running: `⏳ Fetching new jobs…`
- On completion: `✅ 47 new jobs added` (or `ℹ️ No new listings found`)
- If the last refresh was less than 6 hours ago, a soft warning is shown:
  `⚠️ Last refresh was 2h ago. Refresh again?` with a confirm step to avoid
  hammering job boards unnecessarily

---

## 6. Ranking and Digest Selection

No changes from v1.0.

### 6a. Scoring

**Rocchio phase (< 30 feedback ratings):**
```python
profile_vec = (
    alpha * seed_embedding
    + beta  * mean(embeddings where rating >= 4)
    - gamma * mean(embeddings where rating <= 2)
)
score = cosine_similarity(job_embedding, profile_vec)
```
Starting parameters: `alpha=1.0`, `beta=0.8`, `gamma=0.5`.

**LightGBM phase (≥ 30 feedback ratings):**

Feature vector per job:
- `sim_score`: cosine similarity with profile_embedding (float)
- `title_sim`: cosine similarity title-only vs profile (float)
- `is_remote`: bool
- `salary_match`: 1 if in range, 0 otherwise, -1 if absent (int)
- `seniority_match`: seniority level match (int 0/1)
- `days_since_posted`: int
- `source_id`: source encoding (int)

Target: Likert rating (1–5) → ordinal regression or LambdaRank when data is sufficient.

### 6b. Epsilon-greedy digest selection

```python
N = 20        # jobs per session (configurable)
epsilon = 0.15  # 15% exploration

top_jobs    = ranked_jobs[:int(N * (1 - epsilon))]  # exploitation
random_jobs = sample(ranked_jobs[50:], int(N * epsilon))  # exploration
digest = shuffle(top_jobs + random_jobs)
```

---

## 7. Streamlit Interface — Daily Rating UX

### Layout

```
┌─────────────────────────────────────────────────────┐
│ 🔍 Junto              [⚙ Settings] [📊 Stats]        │
├──────────────┬──────────────────────────────────────┤
│  SIDEBAR     │  JOB CARD                            │
│              │                                      │
│  Today:      │  Senior Data Engineer                │
│  8 / 20 ✓   │  Spotify · Milan (hybrid)            │
│              │  💰 70k–90k · Full-time              │
│  🔥 3        │  📅 2 days ago · LinkedIn             │
│  👍 3        │                                      │
│  😐 2        │  [Short description — 150 words]     │
│              │                                      │
│  [Bookmarked │  [↕ Expand]  [🔗 Link]               │
│   (2)]       │                                      │
│              │  ──────── How do you rate it? ─────  │
│  [Applied    │                                      │
│   (1)]       │  [1😑] [2🤔] [3😶] [4👍] [5🔥]     │
│              │                                      │
│  ─────────── │  [⏭ Skip]  [🔖 Save]                │
│              │                                      │
│  [🔄 Refresh │                                      │
│   Jobs]      │                                      │
│              │                                      │
│  Streak: 🔥  │                                      │
│  5 days      │                                      │
└──────────────┴──────────────────────────────────────┘
```

### Key UX behaviours

- **Click 1–5 → auto-advance** to the next card with no further confirmation
- **Keyboard shortcuts**: `1`–`5` for rating, `s` to skip, `b` to bookmark
- **"Skip"** defers the job to the next session without recording a rating
- **"Save"** adds to bookmarks + sets `was_bookmarked = TRUE`
- **Progress bar** at the top of the card area: `████████░░ 8/20`
- When the digest is complete → summary screen with that day's rating distribution
- **"Refresh Jobs" button** in the sidebar triggers the ingestion pipeline (§5)

### Secondary pages (sidebar nav)

| Page | Content |
|---|---|
| **Daily Digest** | Main rating flow (default) |
| **Bookmarked** | Saved jobs with application status |
| **History** | All rated jobs, filterable by rating / date / source |
| **Profile** | Shows profile_text + skills radar, "Update Profile" button |
| **Stats** | Charts: rating distribution over time, seniority trends, best sources + **"Retrain Model" button** |

---

## 8. Feedback Loop — Update Cycle

> **Change from v1.0:** the weekly cron for LightGBM retraining is replaced by a
> **"Retrain Model" button** on the Stats page. The button is shown only when
> `COUNT(feedback) >= 30` and is disabled with a tooltip otherwise.

```
[Rating session completed]
        │
        ├─ Immediate write: INSERT INTO feedback (rating, implicit signals)
        │
        ├─ Rocchio update (always, synchronous):
        │    profile_embedding = rocchio(seed, positive_feedback, negative_feedback)
        │    UPDATE user_profile SET profile_embedding = ..., updated_at = now()
        │
        └─ [User clicks "Retrain Model" on Stats page] if COUNT(feedback) >= 30:
               ├─ Feature extraction for all feedback records
               ├─ Train/val split (80/20, stratified by rating)
               ├─ Train LightGBM regressor (target = rating)
               ├─ If val_NDCG@10 > previous checkpoint:
               │    INSERT INTO model_checkpoints (model_blob, val_ndcg)
               │    UPDATE user_profile SET model_phase = 'lgbm'
               └─ Otherwise: keep Rocchio (simpler model wins on tie)
```

### Rating → numeric target mapping
```
1 → -1.0   (hard no)
2 → -0.5   (not a fit)
3 →  0.0   (neutral — excluded from Rocchio, kept in LightGBM training)
4 → +0.5   (interesting)
5 → +1.0   (perfect fit)
```

---

## 9. Repository Structure

> **Change from v1.0:** the `cron/` directory is removed. Shell scripts are no longer needed since all pipelines are triggered from the UI.

```
junto/
├── README.md
├── requirements.txt
├── docker-compose.yml         # PostgreSQL + pgvector via Docker
│
├── config/
│   └── settings.yaml          # N_digest, epsilon, Rocchio thresholds
│
├── db/
│   └── schema.sql             # full schema (§3)
│
├── ingestion/
│   ├── scraper.py             # JobSpy → PostgreSQL
│   ├── embedder.py            # batch embedding with sentence-transformers
│   └── query_generator.py     # LLM → list of JobSpy queries
│
├── ranking/
│   ├── rocchio.py             # profile vector update
│   ├── scorer.py              # scoring (Rocchio or LightGBM)
│   ├── selector.py            # epsilon-greedy digest builder
│   └── trainer.py             # LightGBM training + checkpoint
│
├── onboarding/
│   └── wizard.py              # Streamlit multi-step onboarding
│
└── ui/
    ├── app.py                 # Streamlit entry point
    ├── pages/
    │   ├── digest.py          # daily rating flow
    │   ├── bookmarked.py
    │   ├── history.py
    │   ├── profile.py
    │   └── stats.py           # includes "Retrain Model" button
    └── components/
        └── job_card.py        # reusable card component
```

---

## 10. Recommended Implementation Sequence

1. **DB schema** — `db/schema.sql` + local pgvector installation
2. **Onboarding wizard** — Streamlit multi-step, saves to `user_profile`
3. **Scraper + embedder** — `ingestion/`, manually triggered from UI
4. **Rocchio scorer + digest selector** — base ranking, no LightGBM yet
5. **UI Digest** — card flow with Likert rating, keyboard shortcuts
6. **"Refresh Jobs" button** — wires the sidebar trigger to the ingestion pipeline
7. **Rocchio update loop** — feedback → `profile_embedding` update
8. **Secondary pages** — bookmarked, history, stats
9. **LightGBM trainer** — "Retrain Model" button on Stats page
10. **Query generator LLM** — improves JobSpy queries from dynamic profile

---

## 11. Configuration (settings.yaml)

> **Change from v1.0:** `scraping.schedule` and `lgbm.retrain_schedule` removed —
> both pipelines are now user-triggered.

```yaml
digest:
  n_jobs_per_session: 20
  epsilon_exploration: 0.15     # 15% random jobs in digest
  exploration_pool_offset: 50   # random pool starts at job #50

rocchio:
  alpha: 1.0    # weight of initial profile
  beta:  0.8    # weight of positive feedback (rating >= 4)
  gamma: 0.5    # weight of negative feedback (rating <= 2)

lgbm:
  min_feedback_to_train: 30
  features: [sim_score, title_sim, is_remote, salary_match,
             seniority_match, days_since_posted, source_id]

scraping:
  sources: [linkedin, indeed, glassdoor]
  results_per_query: 50
  hours_old: 48
  min_refresh_interval_hours: 6   # soft warning if refreshed too recently

embedding:
  model: "intfloat/multilingual-e5-base"
  prefix_query: "query: "
  prefix_passage: "passage: "
  max_tokens: 512

ollama:
  model: "qwen2.5"
  base_url: "http://localhost:11434"

server:
  host: "localhost"     # change to "0.0.0.0" for LAN access
  port: 8501
```

---

## 12. Windows Setup Guide

### Prerequisites — install once

**1. Git for Windows**
Download from **git-scm.com** and install with default settings.
This also installs Git Bash, which can be used as an alternative terminal.

**2. Python 3.11+**
Download from **python.org/downloads**. During installation, check
**"Add Python to PATH"** — this is required.

**3. Docker Desktop**
Download from **docker.com/products/docker-desktop**.
Requires Windows 10/11 with WSL2 enabled (the installer guides you through it).
Docker Desktop must be running whenever Junto is active.

**4. Ollama**
Download from **ollama.com** and run the Windows installer.
Ollama runs as a background service after installation.

---

### Step-by-step setup (PowerShell)

```powershell
# 1. Clone the repo
git clone https://github.com/<user>/junto.git
cd junto

# 2. Create and activate virtual environment
python -m venv .venv
.venv\Scripts\activate
# Prompt changes to: (.venv) PS C:\...\junto>

# 3. Install Python dependencies
pip install -r requirements.txt

# 4. Pull the LLM model via Ollama
ollama pull qwen2.5

# 5. Start PostgreSQL + pgvector via Docker
docker compose up -d
# First run: downloads the image and applies db/schema.sql automatically
# Subsequent runs: restores existing data from the Docker volume

# 6. Verify the database is ready
docker exec junto-postgres-1 psql -U junto -d junto -c "\dx"
# Expected: vector extension listed

# 7. Start Streamlit
streamlit run ui/app.py
# Browser opens automatically at http://localhost:8501
```

---

### Daily usage

```powershell
# Each session — from the junto folder:
docker compose up -d          # start the DB (skip if already running)
.venv\Scripts\activate        # activate Python environment
streamlit run ui/app.py       # launch the app
```

To stop everything when done:

```powershell
# Ctrl+C in the Streamlit terminal, then:
docker compose down           # stops the DB container (data is preserved)
```

---

### Database client (optional)

To inspect the database visually, install **DBeaver** (free, from dbeaver.io).

Connection settings:
| Field | Value |
|---|---|
| Host | `localhost` |
| Port | `5432` |
| Database | `junto` |
| User | `junto` |
| Password | `junto_password` |

---

### Optional: LAN access (mobile on same WiFi)

```powershell
# Find your local IP
ipconfig
# Look for "IPv4 Address" under your WiFi adapter, e.g. 192.168.1.42

# Start Streamlit on all interfaces
streamlit run ui/app.py --server.address 0.0.0.0

# Access from phone: http://192.168.1.42:8501
```

---

## 13. Architectural Notes and Decisions

- **Single-user by design**: no authentication, no multi-tenancy. Simplifies schema, training and UI.
- **Docker for pgvector on Windows**: compiling pgvector from source on Windows requires Visual Studio Build Tools and a complex toolchain. The official `pgvector/pgvector` Docker image eliminates this entirely — one `docker compose up` and the database is ready with the extension pre-installed.
- **Persistent Docker volume**: `junto_pgdata` survives `docker compose down`. Data is never lost between sessions unless the volume is explicitly deleted with `docker volume rm`.
- **Manual triggers over cron**: Windows Task Scheduler could replace cron, but for a single-user local app, user-driven refresh from the UI is simpler and more predictable. The user refreshes when they sit down to review the digest.
- **Soft refresh guard**: a 6-hour minimum interval between refreshes avoids hammering job boards and triggering rate limits, while still allowing multiple refreshes per day if needed.
- **Progressive preference model**: the system works from the first feedback rating. Rocchio requires no training data; LightGBM activates automatically when the data justifies it.
- **Mandatory exploration**: without epsilon-greedy, the model converges on cold-start biases. The 15% exploration floor is the minimum for healthy learning.
- **Implicit signals as weak labels**: `was_bookmarked` and `was_applied` count as an implicit rating of 5 if the user has not explicitly rated the job. They do not override an explicit rating.
- **LLM only where necessary**: the LLM does not process the full job pool (too slow). It is used only for: generating JobSpy queries (once per refresh), synthesising the onboarding profile (once), and optionally reranking the top-10 final candidates.
- **Ollama on Windows**: Ollama runs natively on Windows as a background service since v0.1.17. No WSL2 required. GPU acceleration is supported via CUDA if an NVIDIA card is present.
