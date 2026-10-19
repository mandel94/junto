-- Migrazione: traccia l'ultimo scraping che ha riscontrato ogni annuncio.
-- Serve al filtro di freschezza (ranking/freshness.py).
-- Punto di partenza: gli annunci già presenti partono come "visti ora". Quelli
-- troppo vecchi restano esclusi dalla regola sulla data di pubblicazione (30 gg),
-- e gli altri decadono da soli se non vengono riscontrati entro max_unseen_days.
-- Sicura da rieseguire (aggiorna solo le righe con last_seen_at NULL).
-- Applicazione: psql -U junto -d junto < db/migrations/002_last_seen_at.sql

ALTER TABLE jobs ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMP;
UPDATE jobs SET last_seen_at = now() WHERE last_seen_at IS NULL;
ALTER TABLE jobs ALTER COLUMN last_seen_at SET DEFAULT now();
