-- Junto - Schema PostgreSQL
-- Richiede l'estensione pgvector

CREATE EXTENSION IF NOT EXISTS vector;

-- ─────────────────────────────────────────
-- Profilo utente (single-user: sempre 1 riga)
-- ─────────────────────────────────────────
CREATE TABLE user_profile (
    id                  SERIAL PRIMARY KEY,
    onboarding_answers  JSONB NOT NULL,
    profile_text        TEXT NOT NULL,
    profile_embedding   vector(768),
    model_phase         VARCHAR(20) DEFAULT 'rocchio',  -- 'rocchio' | 'lgbm'
    name                TEXT,                           -- nome del profilo
    last_active_at      TIMESTAMP,                      -- ultima selezione del profilo
    last_refreshed_at   TIMESTAMP,                      -- ultimo scraping completato
    digest_filters      JSONB NOT NULL DEFAULT '{}'::jsonb,  -- filtri applicati al digest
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
    metadata        JSONB,
    heuristic_tags          JSONB,
    enriched_keypoints      JSONB,
    enriched_sentences      JSONB,
    enriched_at             TIMESTAMP,
    last_seen_at            TIMESTAMP DEFAULT now()  -- ultimo scraping che ha riscontrato l'annuncio
);

CREATE INDEX ON jobs USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- ─────────────────────────────────────────
-- Feedback utente
-- ─────────────────────────────────────────
CREATE TABLE feedback (
    id                          SERIAL PRIMARY KEY,
    job_id                      INTEGER REFERENCES jobs(id) ON DELETE CASCADE,
    rating                      SMALLINT CHECK (rating BETWEEN 1 AND 5),
    was_opened                  BOOLEAN DEFAULT FALSE,
    was_bookmarked              BOOLEAN DEFAULT FALSE,
    was_applied                 BOOLEAN DEFAULT FALSE,
    was_skipped                 BOOLEAN DEFAULT FALSE,
    rated_at                    TIMESTAMP DEFAULT now(),
    session_id                  INTEGER,
    profile_id                  INTEGER REFERENCES user_profile(id) ON DELETE CASCADE,
    like_reason                 TEXT,
    like_reason_embedding       vector(768),
    dislike_reason              TEXT,
    dislike_reason_embedding    vector(768)
);

CREATE UNIQUE INDEX feedback_profile_job_idx ON feedback (profile_id, job_id);

-- Appartenenza annuncio ↔ profilo: l'archivio annunci è condiviso, la visibilità no
CREATE TABLE profile_jobs (
    profile_id    INTEGER NOT NULL REFERENCES user_profile(id) ON DELETE CASCADE,
    job_id        INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    found_at      TIMESTAMP NOT NULL DEFAULT now(),
    last_seen_at  TIMESTAMP NOT NULL DEFAULT now(),
    PRIMARY KEY (profile_id, job_id)
);
CREATE INDEX profile_jobs_job_idx ON profile_jobs (job_id);

-- ─────────────────────────────────────────
-- Sessioni di ranking (audit trail)
-- ─────────────────────────────────────────
CREATE TABLE ranking_sessions (
    id              SERIAL PRIMARY KEY,
    session_date    DATE DEFAULT CURRENT_DATE,
    model_phase     VARCHAR(20),
    jobs_shown      INTEGER,
    jobs_rated      INTEGER DEFAULT 0,
    profile_version TIMESTAMP,
    profile_id      INTEGER REFERENCES user_profile(id) ON DELETE CASCADE
);

-- ─────────────────────────────────────────
-- Checkpoint modello LightGBM
-- ─────────────────────────────────────────
CREATE TABLE model_checkpoints (
    id              SERIAL PRIMARY KEY,
    trained_at      TIMESTAMP DEFAULT now(),
    feedback_count  INTEGER,
    model_blob      BYTEA,
    val_ndcg        FLOAT,
    profile_id      INTEGER REFERENCES user_profile(id) ON DELETE CASCADE
);
