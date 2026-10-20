-- Migrazione 005: attività e ultimo aggiornamento per profilo.
-- last_active_at: ultima volta che il profilo è stato selezionato (il cron aggiorna solo i profili attivi).
-- last_refreshed_at: ultimo scraping completato per il profilo (limite di frequenza).
-- I profili già esistenti partono come "attivi ora" e "aggiornati ora": il primo refresh
-- avverrà alla prima selezione dopo il limite di frequenza.
-- Sicura da rieseguire.
-- Applicazione: psql -U junto -d junto < db/migrations/005_profile_activity.sql

ALTER TABLE user_profile ADD COLUMN IF NOT EXISTS last_active_at TIMESTAMP;
ALTER TABLE user_profile ADD COLUMN IF NOT EXISTS last_refreshed_at TIMESTAMP;
UPDATE user_profile SET last_active_at = now() WHERE last_active_at IS NULL;
UPDATE user_profile SET last_refreshed_at = now() WHERE last_refreshed_at IS NULL;
