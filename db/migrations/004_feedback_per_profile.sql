-- Migrazione 004: un voto per profilo e annuncio, non più uno per annuncio.
-- Rimuove l'indice univoco su feedback(job_id) che impediva a due profili
-- di valutare lo stesso annuncio. Resta feedback_profile_job_idx (profile_id, job_id).
-- Sicura da rieseguire.
-- Applicazione: psql -U junto -d junto < db/migrations/004_feedback_per_profile.sql

DROP INDEX IF EXISTS feedback_job_id_idx;
CREATE UNIQUE INDEX IF NOT EXISTS feedback_profile_job_idx ON feedback (profile_id, job_id);
