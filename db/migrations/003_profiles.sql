-- Migrazione 003: profili multipli.
-- - user_profile: nome del profilo.
-- - profile_jobs: quali annunci appartengono a quale profilo (l'archivio annunci resta condiviso).
-- - feedback / ranking_sessions / model_checkpoints: profile_id.
-- Tutti i dati esistenti vengono assegnati al profilo più vecchio (quello attuale).
-- Sicura da rieseguire.
-- Applicazione: psql -U junto -d junto < db/migrations/003_profiles.sql

ALTER TABLE user_profile ADD COLUMN IF NOT EXISTS name TEXT;
UPDATE user_profile SET name = 'Il mio profilo' WHERE name IS NULL;

CREATE TABLE IF NOT EXISTS profile_jobs (
    profile_id    INTEGER NOT NULL REFERENCES user_profile(id) ON DELETE CASCADE,
    job_id        INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    found_at      TIMESTAMP NOT NULL DEFAULT now(),
    last_seen_at  TIMESTAMP NOT NULL DEFAULT now(),
    PRIMARY KEY (profile_id, job_id)
);
CREATE INDEX IF NOT EXISTS profile_jobs_job_idx ON profile_jobs (job_id);

ALTER TABLE feedback ADD COLUMN IF NOT EXISTS profile_id INTEGER REFERENCES user_profile(id) ON DELETE CASCADE;
ALTER TABLE ranking_sessions ADD COLUMN IF NOT EXISTS profile_id INTEGER REFERENCES user_profile(id) ON DELETE CASCADE;
ALTER TABLE model_checkpoints ADD COLUMN IF NOT EXISTS profile_id INTEGER REFERENCES user_profile(id) ON DELETE CASCADE;

-- Backfill: tutto ciò che esiste appartiene al profilo più vecchio.
UPDATE feedback SET profile_id = (SELECT MIN(id) FROM user_profile) WHERE profile_id IS NULL;
UPDATE ranking_sessions SET profile_id = (SELECT MIN(id) FROM user_profile) WHERE profile_id IS NULL;
UPDATE model_checkpoints SET profile_id = (SELECT MIN(id) FROM user_profile) WHERE profile_id IS NULL;

INSERT INTO profile_jobs (profile_id, job_id, found_at, last_seen_at)
SELECT (SELECT MIN(id) FROM user_profile), j.id,
       COALESCE(j.scraped_at, now()), COALESCE(j.last_seen_at, now())
FROM jobs j
WHERE EXISTS (SELECT 1 FROM user_profile)
ON CONFLICT (profile_id, job_id) DO NOTHING;

-- Un voto per profilo e annuncio (il vincolo su solo job_id resta finché il codice non è aggiornato).
CREATE UNIQUE INDEX IF NOT EXISTS feedback_profile_job_idx ON feedback (profile_id, job_id);
