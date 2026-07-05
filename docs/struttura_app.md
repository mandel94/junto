Il progetto è completo. Ecco la struttura finale creata:

```
junto/
├── README.md
├── requirements.txt
├── .env.example
├── config/settings.yaml
├── db/
│   ├── schema.sql          ← schema PostgreSQL + pgvector
│   └── connection.py       ← helper connessione DB
├── ingestion/
│   ├── embedder.py         ← multilingual-e5-base, batch + singolo
│   ├── scraper.py          ← JobSpy → PostgreSQL + embedding automatico
│   └── query_generator.py  ← Ollama genera le query, fallback deterministico
├── ranking/
│   ├── rocchio.py          ← aggiornamento vettore profilo
│   ├── scorer.py           ← scoring Rocchio / LightGBM auto-switch
│   ├── selector.py         ← epsilon-greedy digest builder
│   └── trainer.py          ← training LightGBM + checkpoint DB
├── onboarding/
│   └── wizard.py           ← 4 blocchi A/B/C/D + sintesi LLM + salvataggio
├── ui/
│   ├── app.py              ← entry point + routing + guard onboarding
│   ├── components/
│   │   └── job_card.py     ← card riutilizzabile con rating 1–5, skip, bookmark
│   └── pages/
│       ├── digest.py       ← flusso rating quotidiano con auto-advance
│       ├── bookmarked.py   ← job salvati + stato candidatura
│       ├── history.py      ← storico filtrato per rating/fonte
│       ├── profile.py      ← visualizzazione profilo + reset onboarding
│       └── stats.py        ← KPI, grafici Plotly (distribuzione, trend, fonti)
└── cron/
    ├── daily_ingestion.sh  ← scraping + embedding (cron 07:00)
    └── weekly_retrain.sh   ← retrain LightGBM (cron domenica 02:00)
```

Per avviare:
```bash
# 1. Setup DB
createdb junto && psql junto < db/schema.sql

# 2. Config
cp .env.example .env  # inserisci credenziali DB

# 3. Installa dipendenze
pip install -r requirements.txt

# 4. Avvia
streamlit run ui/app.py
```

Al primo avvio compare automaticamente il wizard di onboarding; dopo, la navigazione porta al Daily Digest.

Made changes.