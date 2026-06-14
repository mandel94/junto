# Junto — Job Search Agent

Agente open source, single-user, zero-cost, self-hosted per la ricerca e il ranking personalizzato di offerte di lavoro.

## Come funziona

1. **Onboarding**: compila il wizard una volta sola — il profilo viene sintetizzato dall'LLM locale e convertito in un embedding semantico
2. **Ingestion giornaliera** (cron 07:00): JobSpy scrapa LinkedIn, Indeed e Glassdoor; ogni annuncio viene embeddato
3. **Daily Digest**: Streamlit ti mostra 20 job ordinati per rilevanza; li valuti con 1–5 in < 10 minuti
4. **Feedback loop**: ogni rating aggiorna automaticamente il vettore-profilo (Rocchio); dopo 30 feedback si passa a LightGBM

## Stack tecnico

| Layer | Tool |
|---|---|
| Scraping | `python-jobspy` (LinkedIn + Indeed + Glassdoor) |
| LLM locale | Ollama — Qwen2.5 / Llama 3.x |
| Embedding | `sentence-transformers` — `intfloat/multilingual-e5-base` |
| Vector DB | PostgreSQL + pgvector |
| Ranking | Rocchio → LightGBM (upgrade automatico) |
| UI | Streamlit |
| Infrastruttura | Oracle Cloud Always Free Ubuntu 22.04 (o qualsiasi VM) |

## Setup

### 1. Prerequisiti

- Python 3.11+
- PostgreSQL 14+ con estensione `pgvector` installata
- [Ollama](https://ollama.com) in esecuzione con il modello desiderato

```bash
# Installa pgvector (Ubuntu)
sudo apt install postgresql-16-pgvector

# Scarica il modello LLM
ollama pull qwen2.5
```

### 2. Clona e installa

```bash
git clone <repo-url>
cd junto
pip install -r requirements.txt
```

### 3. Configura il database

```bash
createdb junto
psql junto < db/schema.sql
```

### 4. Variabili d'ambiente

```bash
cp .env.example .env
# Modifica .env con le credenziali PostgreSQL e l'URL Ollama
```

### 5. Avvia l'app

```bash
# Dalla root del progetto
streamlit run ui/app.py
```

Al primo avvio vedrai il wizard di onboarding.

### 6. Cron jobs (opzionale, consigliato in produzione)

```bash
# Ingestion giornaliera — ogni mattina alle 07:00
0 7 * * * /path/to/junto/cron/daily_ingestion.sh >> /var/log/junto_ingestion.log 2>&1

# Retrain LightGBM — ogni domenica alle 02:00
0 2 * * 0 /path/to/junto/cron/weekly_retrain.sh >> /var/log/junto_retrain.log 2>&1
```

Per eseguire manualmente la prima ingestion:

```bash
bash cron/daily_ingestion.sh
```

## Struttura del progetto

```
junto/
├── README.md
├── requirements.txt
├── .env.example
├── config/
│   └── settings.yaml          # parametri configurabili (N digest, epsilon, soglie)
├── db/
│   ├── schema.sql             # schema PostgreSQL + pgvector
│   └── connection.py          # helper connessione DB
├── ingestion/
│   ├── scraper.py             # JobSpy → PostgreSQL
│   ├── embedder.py            # batch embedding (sentence-transformers)
│   └── query_generator.py     # LLM → lista query di ricerca
├── ranking/
│   ├── rocchio.py             # aggiornamento vettore profilo
│   ├── scorer.py              # scoring Rocchio / LightGBM
│   ├── selector.py            # selezione epsilon-greedy del digest
│   └── trainer.py             # training LightGBM + checkpoint
├── onboarding/
│   └── wizard.py              # wizard Streamlit multi-step
├── ui/
│   ├── app.py                 # entry point Streamlit
│   ├── pages/
│   │   ├── digest.py          # flusso rating quotidiano
│   │   ├── bookmarked.py      # job salvati
│   │   ├── history.py         # storico valutazioni
│   │   ├── profile.py         # visualizzazione profilo
│   │   └── stats.py           # grafici e statistiche
│   └── components/
│       └── job_card.py        # componente card riutilizzabile
└── cron/
    ├── daily_ingestion.sh
    └── weekly_retrain.sh
```

## Fasi del modello di ranking

| Fase | Condizione | Algoritmo |
|---|---|---|
| **Rocchio** | < 30 feedback | Cosine similarity su vettore profilo aggiornato |
| **LightGBM** | ≥ 30 feedback | Regressor su 7 feature (sim, salary, remote…) |

Il passaggio da Rocchio a LightGBM avviene automaticamente se il nuovo modello supera il checkpoint precedente in NDCG@10.
