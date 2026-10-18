-- Migrazione: allinea un database creato con uno schema vecchio a db/schema.sql.
-- Sicura da rieseguire: usa IF NOT EXISTS, non cancella dati.
-- Applicazione (con il container Docker attivo):
--   docker exec -i <nome_container_postgres> psql -U junto -d junto < db/migrations/001_add_missing_columns.sql

-- ── feedback: motivi like/dislike (causa dell'errore "column like_reason does not exist")
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS was_opened BOOLEAN DEFAULT FALSE;
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS was_bookmarked BOOLEAN DEFAULT FALSE;
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS was_applied BOOLEAN DEFAULT FALSE;
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS was_skipped BOOLEAN DEFAULT FALSE;
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS rated_at TIMESTAMP DEFAULT now();
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS session_id INTEGER;
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS like_reason TEXT;
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS like_reason_embedding vector(768);
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS dislike_reason TEXT;
ALTER TABLE feedback ADD COLUMN IF NOT EXISTS dislike_reason_embedding vector(768);

-- ── jobs: tagging euristico e arricchimento LLM
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS heuristic_tags JSONB;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS enriched_keypoints JSONB;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS enriched_sentences JSONB;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS enriched_at TIMESTAMP;

-- ── indice unico richiesto da ON CONFLICT (job_id) in ui/pages/digest.py
CREATE UNIQUE INDEX IF NOT EXISTS feedback_job_id_idx ON feedback (job_id);
