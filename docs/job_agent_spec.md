# Job Search Agent — Project Spec
> Versione 1.0 — Documento di architettura per coding agent

---

## 1. Obiettivo

Agente open source, single-user, zero-cost, che:
1. Aggrega posizioni lavorative da più fonti (LinkedIn, Indeed, Glassdoor…) a partire dal profilo utente
2. Le classifica per aderenza al profilo tramite embedding semantico + modello di preferenza appreso
3. Presenta una **daily digest** di N job card da valutare con scala Likert 1–5
4. Usa il feedback per affinare iterativamente il profilo e il ranking

---

## 2. Stack tecnologico (100% gratuito, self-hosted)

| Layer | Tool | Note |
|---|---|---|
| Scraping | `python-jobspy` | LinkedIn + Indeed + Glassdoor + Google Jobs concorrenti |
| LLM locale | Ollama (Qwen2.5 / Llama 3.x) | Query generation, onboarding NLP, reranking top-K |
| Embedding | `sentence-transformers` — `intfloat/multilingual-e5-base` | 768 dim, multilingue IT/EN |
| Vector storage | PostgreSQL + pgvector | Già disponibile sulla VM |
| Modello di preferenza | scikit-learn (fase 1) → LightGBM (fase 2) | Progressione automatica |
| Scheduler | cron | Già nel flusso esistente |
| Interfaccia | **Streamlit** | Browser-based, accessibile da mobile |
| Infrastruttura | Oracle Cloud Always Free Ubuntu 22.04 VM | Esistente |

---

## 3. Schema del database (PostgreSQL + pgvector)

```sql
-- Estensione vettoriale
CREATE EXTENSION IF NOT EXISTS vector;

-- ─────────────────────────────────────────
-- Profilo utente (single-user: sempre 1 riga)
-- ─────────────────────────────────────────
CREATE TABLE user_profile (
    id                  SERIAL PRIMARY KEY,
    onboarding_answers  JSONB NOT NULL,          -- risposte raw alle domande
    profile_text        TEXT NOT NULL,            -- testo sintetizzato dall'LLM
    profile_embedding   vector(768),              -- embedding del profilo
    model_phase         VARCHAR(20) DEFAULT 'rocchio',  -- 'rocchio' | 'lgbm'
    created_at          TIMESTAMP DEFAULT now(),
    updated_at          TIMESTAMP DEFAULT now()
);

-- ─────────────────────────────────────────
-- Job listings
-- ─────────────────────────────────────────
CREATE TABLE jobs (
    id              SERIAL PRIMARY KEY,
    source          VARCHAR(50)  NOT NULL,        -- linkedin | indeed | glassdoor | google
    external_id     VARCHAR(255) UNIQUE NOT NULL, -- id nativo della fonte
    title           VARCHAR(500) NOT NULL,
    company         VARCHAR(255),
    location        VARCHAR(255),
    is_remote       BOOLEAN,
    job_type        VARCHAR(50),                  -- fulltime | parttime | contract | internship
    salary_min      NUMERIC,
    salary_max      NUMERIC,
    salary_currency VARCHAR(10),
    description     TEXT,
    url             TEXT,
    date_posted     DATE,
    embedding       vector(768),                  -- embedding di title + company + description
    scraped_at      TIMESTAMP DEFAULT now(),
    metadata        JSONB                         -- campi extra fonte-specifici
);

CREATE INDEX ON jobs USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- ─────────────────────────────────────────
-- Feedback utente
-- ─────────────────────────────────────────
CREATE TABLE feedback (
    id              SERIAL PRIMARY KEY,
    job_id          INTEGER REFERENCES jobs(id) ON DELETE CASCADE,
    rating          SMALLINT CHECK (rating BETWEEN 1 AND 5),  -- Likert esplicita
    -- segnali impliciti (etichette deboli)
    was_opened      BOOLEAN DEFAULT FALSE,        -- utente ha espanso la descrizione
    was_bookmarked  BOOLEAN DEFAULT FALSE,        -- salvato per candidatura
    was_applied     BOOLEAN DEFAULT FALSE,        -- marcato come "ho fatto domanda"
    was_skipped     BOOLEAN DEFAULT FALSE,        -- rimandato senza rating
    rated_at        TIMESTAMP DEFAULT now(),
    session_id      INTEGER                       -- FK verso ranking_sessions
);

CREATE UNIQUE INDEX ON feedback (job_id);        -- un solo feedback per job

-- ─────────────────────────────────────────
-- Sessioni di ranking (audit trail)
-- ─────────────────────────────────────────
CREATE TABLE ranking_sessions (
    id              SERIAL PRIMARY KEY,
    session_date    DATE DEFAULT CURRENT_DATE,
    model_phase     VARCHAR(20),
    jobs_shown      INTEGER,
    jobs_rated      INTEGER DEFAULT 0,
    profile_version TIMESTAMP                    -- snapshot di updated_at del profilo
);

-- ─────────────────────────────────────────
-- Modello LightGBM serializzato (quando attivo)
-- ─────────────────────────────────────────
CREATE TABLE model_checkpoints (
    id              SERIAL PRIMARY KEY,
    trained_at      TIMESTAMP DEFAULT now(),
    feedback_count  INTEGER,
    model_blob      BYTEA,                       -- pickle del modello
    val_ndcg        FLOAT                        -- NDCG@10 sul validation set
);
```

---

## 4. Onboarding — flusso a domande

L'onboarding è una **conversazione guidata in Streamlit**, in 4 blocchi, con domande sia strutturate (select/multiselect) sia libere (text input). L'LLM locale sintetizza le risposte in un `profile_text` narrativo, che viene poi embeddato.

### Blocco A — Identità professionale
| Domanda | Tipo input |
|---|---|
| Qual è il tuo ruolo attuale o più recente? | testo libero |
| Quanti anni di esperienza hai in totale? | select (0–1 / 2–5 / 6–10 / 10+) |
| In quale settore/industria hai lavorato principalmente? | multiselect + testo libero |
| Qual è il tuo livello di seniority target? | select (junior / mid / senior / lead / exec) |

### Blocco B — Competenze
| Domanda | Tipo input |
|---|---|
| Elenca le tue 5 competenze tecniche principali | testo libero (comma-separated) |
| Hai competenze trasversali che vuoi valorizzare? | testo libero |
| Ci sono tecnologie/strumenti che vuoi imparare? | testo libero |

### Blocco C — Preferenze lavorative
| Domanda | Tipo input |
|---|---|
| Modalità di lavoro preferita | select (remoto / ibrido / in presenza) |
| Città/area geografica accettabile | testo libero |
| Disponibile a trasferte o relocation? | select (no / occasionali / sì) |
| Range salariale atteso (opzionale) | number input (min–max) |
| Dimensione aziendale preferita | multiselect (startup / PMI / corporate / qualsiasi) |

### Blocco D — Filtri negativi (deal-breaker)
| Domanda | Tipo input |
|---|---|
| Ruoli/titoli che NON vuoi vedere | testo libero |
| Settori che vuoi escludere | multiselect |
| Altro da tenere fuori | testo libero |

### Sintesi LLM
Dopo il completamento, l'LLM locale riceve le risposte strutturate e produce:
```
profile_text = LLM("Sei un esperto di recruitment. 
Sintetizza queste risposte di onboarding in un paragrafo descrittivo 
che catturi l'identità professionale, le competenze chiave, le preferenze 
e i vincoli dell'utente. Scrivi in terza persona, tono neutro, 200 parole max.
RISPOSTE: {onboarding_answers}")
```
Il `profile_text` viene embeddato con `multilingual-e5-base` → salvato come `profile_embedding`.

---

## 5. Pipeline di ingestion (cron — ogni mattina)

```
[cron 07:00] → ingestion.py
    │
    ├─ 1. Genera search queries dall'LLM
    │      Input: profile_text + profilo strutturato
    │      Output: lista di query JobSpy (es. ["data engineer Milano",
    │              "ML engineer remote Italy", "python developer ibrido"])
    │
    ├─ 2. Chiama JobSpy con ogni query
    │      site_name: ["linkedin", "indeed", "glassdoor"]
    │      results_wanted: 50 per query
    │      hours_old: 48 (solo annunci recenti)
    │
    ├─ 3. Deduplication per external_id (UPSERT ON CONFLICT DO NOTHING)
    │
    ├─ 4. Embedding batch (solo nuovi record)
    │      input_text = f"passage: {title} {company} {description[:512]}"
    │      → vector(768) → INSERT in jobs.embedding
    │
    └─ 5. Log in ranking_sessions (jobs scraped oggi)
```

---

## 6. Ranking e selezione del digest

Ogni volta che l'utente avvia Streamlit, il sistema seleziona i **K job da presentare** in quel giorno, tramite due sottoprocessi:

### 6a. Scoring

**Fase Rocchio (< 30 feedback):**
```python
# Profilo aggiornato dinamicamente dopo ogni sessione
profile_vec = (
    alpha * seed_embedding
    + beta  * mean(embeddings dove rating >= 4)
    - gamma * mean(embeddings dove rating <= 2)
)
# Score = cosine similarity
score = cosine_similarity(job_embedding, profile_vec)
```
Parametri di partenza suggeriti: `alpha=1.0`, `beta=0.8`, `gamma=0.5`.

**Fase LightGBM (≥ 30 feedback):**
Feature vector per ogni job:
- `sim_score`: cosine similarity con profile_embedding (float)
- `title_sim`: cosine similarity solo title vs profilo (float)
- `is_remote`: bool
- `salary_match`: 1 se nel range, 0 altrimenti, -1 se assente (int)
- `seniority_match`: match livello seniority (int 0/1)
- `days_since_posted`: int
- `source_id`: encoding della fonte (int)

Target: rating Likert (1–5) → regressione ordinale o LambdaRank se dati sufficienti.

### 6b. Selezione epsilon-greedy del digest

```python
N = 20  # job per sessione (configurabile)
epsilon = 0.15  # 15% exploration

top_jobs    = ranked_jobs[:int(N * (1 - epsilon))]  # exploitation
random_jobs = sample(ranked_jobs[50:], int(N * epsilon))  # exploration
digest = shuffle(top_jobs + random_jobs)
```

L'exploration è fondamentale: senza di essa il modello converge sui bias iniziali e smette di imparare.

---

## 7. Interfaccia Streamlit — UX del rating quotidiano

### Principio guida
**Minimizzare il tempo per rating.** Un utente deve poter valutare 20 job in meno di 10 minuti. La card deve dare abbastanza informazione per decidere senza aprire il link esterno nel caso tipico.

### Struttura della pagina

```
┌─────────────────────────────────────────────────┐
│ 🔍 Job Agent          [⚙ Impostazioni] [📊 Stats] │
├────────────┬────────────────────────────────────┤
│  SIDEBAR   │  JOB CARD                          │
│            │                                    │
│  Oggi:     │  Senior Data Engineer              │
│  8 / 20 ✓  │  Spotify · Milano (ibrido)         │
│            │  💰 70k–90k · Full-time            │
│  🔥 3      │  📅 2 giorni fa · LinkedIn          │
│  👍 3      │                                    │
│  😐 2      │  [Descrizione breve — 150 parole]  │
│            │                                    │
│  [Bookmarked│  [↕ Espandi descrizione]  [🔗 Link]│
│   (2)]     │                                    │
│            │  ─────── Come valuti? ─────────   │
│  [Candidature│                                  │
│   (1)]     │  [1😑] [2🤔] [3😶] [4👍] [5🔥]   │
│            │                                    │
│  Streak: 🔥│  [⏭ Rimanda]  [🔖 Salva]           │
│  5 giorni  │                                    │
└────────────┴────────────────────────────────────┘
```

### Comportamenti chiave dell'UX

- **Click su 1–5 → auto-advance** alla prossima card senza ulteriore conferma
- **Keyboard shortcut** `1`–`5` per rating, `s` per skip, `b` per bookmark
- **"Rimanda"** posticipa il job alla sessione successiva senza registrare rating
- **"Salva"** aggiunge ai bookmarked + imposta `was_bookmarked = TRUE` (segnale implicito forte)
- **Progress bar** in cima alla card area: `████████░░ 8/20`
- Quando il digest è completato → schermata di riepilogo con distribuzione rating del giorno

### Pagine secondarie (sidebar nav)

| Pagina | Contenuto |
|---|---|
| **Daily Digest** | Flusso rating principale (default) |
| **Bookmarked** | Lista job salvati, con stato candidatura |
| **Storico** | Tutti i job valutati, filtrabili per rating/data/fonte |
| **Profilo** | Visualizza profile_text + radar delle skills, bottone "Aggiorna profilo" |
| **Stats** | Grafici: distribuzione rating nel tempo, trend seniority, fonti migliori |

---

## 8. Feedback loop — ciclo di aggiornamento

```
[Sessione rating completata]
        │
        ├─ Scrittura immediata: INSERT INTO feedback (rating, segnali impliciti)
        │
        ├─ Rocchio update (sempre, sincrono):
        │    profile_embedding = rocchio(seed, feedback_positivi, feedback_negativi)
        │    UPDATE user_profile SET profile_embedding = ..., updated_at = now()
        │
        └─ [cron settimanale] se COUNT(feedback) >= 30:
               ├─ Feature extraction per tutti i feedback
               ├─ Train/val split (80/20, stratificato per rating)
               ├─ Train LightGBM regressor (target = rating)
               ├─ Se val_NDCG@10 > checkpoint precedente:
               │    INSERT INTO model_checkpoints (model_blob, val_ndcg)
               │    UPDATE user_profile SET model_phase = 'lgbm'
               └─ Altrimenti: mantieni Rocchio (modello più semplice vince in caso di parità)
```

### Mappatura rating → target numerico
```
1 → -1.0   (rifiuto netto)
2 → -0.5   (non adatto)
3 →  0.0   (neutro — non usare come training positivo né negativo)
4 → +0.5   (interessante)
5 → +1.0   (perfetta)
```
I rating `3` vengono esclusi dal Rocchio update (non spostano il vettore profilo) ma inclusi nel training LightGBM come campioni neutri.

---

## 9. Struttura del repository

```
job-agent/
├── README.md
├── requirements.txt
│
├── config/
│   └── settings.yaml          # N_digest, epsilon, soglie Rocchio, cron schedule
│
├── db/
│   └── schema.sql             # definizione completa (§3)
│
├── ingestion/
│   ├── scraper.py             # wrapper JobSpy → PostgreSQL
│   ├── embedder.py            # batch embedding con sentence-transformers
│   └── query_generator.py     # LLM → lista query JobSpy
│
├── ranking/
│   ├── rocchio.py             # update vettore profilo
│   ├── scorer.py              # scoring (Rocchio o LightGBM)
│   ├── selector.py            # epsilon-greedy digest builder
│   └── trainer.py             # training LightGBM + checkpoint
│
├── onboarding/
│   └── wizard.py              # Streamlit multi-step onboarding
│
├── ui/
│   ├── app.py                 # entry point Streamlit
│   ├── pages/
│   │   ├── digest.py          # daily rating flow
│   │   ├── bookmarked.py
│   │   ├── history.py
│   │   ├── profile.py
│   │   └── stats.py
│   └── components/
│       └── job_card.py        # componente card riutilizzabile
│
└── cron/
    ├── daily_ingestion.sh
    └── weekly_retrain.sh
```

---

## 10. Sequenza di implementazione consigliata

1. **Schema DB** — `db/schema.sql` + pgvector extension
2. **Onboarding wizard** — Streamlit multi-step, salva in `user_profile`
3. **Scraper + embedder** — `ingestion/`, cron giornaliero funzionante
4. **Rocchio scorer + digest selector** — ranking base, senza LightGBM
5. **UI Digest** — card flow con rating Likert, keyboard shortcuts
6. **Rocchio update loop** — feedback → aggiornamento `profile_embedding`
7. **Pagine secondarie** — bookmarked, history, stats
8. **LightGBM trainer** — cron settimanale, upgrade automatico del modello
9. **Query generator LLM** — migliora le query JobSpy dal profilo dinamicamente

---

## 11. Variabili di configurazione (settings.yaml)

```yaml
digest:
  n_jobs_per_session: 20
  epsilon_exploration: 0.15   # 15% job casuali nel digest
  exploration_pool_offset: 50 # prende i random dal job #50 in poi

rocchio:
  alpha: 1.0    # peso profilo iniziale
  beta:  0.8    # peso feedback positivi (rating >= 4)
  gamma: 0.5    # peso feedback negativi (rating <= 2)

lgbm:
  min_feedback_to_train: 30
  retrain_schedule: "weekly"
  features: [sim_score, title_sim, is_remote, salary_match, seniority_match, days_since_posted, source_id]

scraping:
  sources: [linkedin, indeed, glassdoor]
  results_per_query: 50
  hours_old: 48
  schedule: "0 7 * * *"   # ogni giorno alle 07:00

embedding:
  model: "intfloat/multilingual-e5-base"
  prefix_query: "query: "
  prefix_passage: "passage: "
  max_tokens: 512

ollama:
  model: "qwen2.5"
  base_url: "http://localhost:11434"
```

---

## 12. Note architetturali e decisioni prese

- **Single-user by design**: nessun sistema di autenticazione, nessuna multi-tenancy. Semplifica schema, training e UI.
- **Modello di preferenza progressivo**: il sistema non richiede dati iniziali per funzionare — il Rocchio funziona dal primo feedback, il LightGBM si attiva automaticamente quando i dati lo giustificano.
- **Esplorazione obbligatoria**: senza epsilon-greedy, il modello converge rapidamente sui bias del cold start. Il 15% di exploration è il minimo necessario per un apprendimento sano.
- **Segnali impliciti come etichette deboli**: `was_bookmarked` e `was_applied` valgono come rating `5` implicito se l'utente non ha valutato esplicitamente il job. Non sovrascrivono il rating esplicito.
- **LLM locale solo dove necessario**: l'LLM non tocca i 50+ job per sessione (troppo lento). Viene usato solo per: generare query JobSpy (una volta al giorno), sintetizzare il profilo onboarding (una volta), e facoltativamente per il reranking del top-10 finale.
- **Proxy**: la stessa logica di pool/rotation del FlixPatrol scraper è riapplicabile a JobSpy tramite il parametro `proxies`.
