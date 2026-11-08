-- Migrazione 006: filtri del digest per profilo.
-- digest_filters: JSON con area geografica, modalita, dimensione azienda, stipendio, esclusioni.
-- Vuoto ('{}') = nessun filtro. I profili esistenti restano senza filtri geografici.
-- Sicura da rieseguire.
-- Applicazione: psql -U junto -d junto < db/migrations/006_digest_filters.sql

ALTER TABLE user_profile ADD COLUMN IF NOT EXISTS digest_filters JSONB NOT NULL DEFAULT '{}'::jsonb;
