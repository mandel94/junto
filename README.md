# Junto — Job Search Agent (Windows Local Version)

Agente open source, single-user, zero-cost, self-hosted per la ricerca e il ranking personalizzato di offerte di lavoro.

**Versione 2.1 — Windows 10/11 con Docker Desktop**

---

## 🎯 Come funziona

1. **Onboarding** (una sola volta): rispondi a 4 blocchi di domande — il tuo profilo viene sintetizzato dall'LLM locale (Ollama) e convertito in un embedding semantico
2. **Refresh manuale**: premi il pulsante "🔄 Aggiorna job" quando vuoi; JobSpy scrapa LinkedIn, Indeed, Glassdoor in 2–3 minuti
3. **Daily Digest**: Streamlit ti mostra 20 job ordinati per rilevanza + 3 casuali per esplorazione; li valuti con 1–5 in < 10 minuti
4. **Feedback loop**: ogni rating aggiorna automaticamente il vettore-profilo (Rocchio); dopo 30 feedback puoi cliccare "Retrain Modello" per passare a LightGBM

---

## 🛠 Stack tecnico

| Layer | Tool | Note |
|---|---|---|
| **Scraping** | `python-jobspy` | LinkedIn + Indeed + Glassdoor |
| **LLM locale** | Ollama — Qwen 2.5 | Query generation + onboarding synthesis |
| **Embedding** | `sentence-transformers` — `intfloat/multilingual-e5-base` | 768 dimensioni, multilingue |
| **Vector DB** | PostgreSQL + pgvector | In **Docker Desktop** |
| **Ranking** | Rocchio → LightGBM | Upgrade automatico a ≥ 30 feedback |
| **UI** | Streamlit | Browser-based, localhost:8501 |
| **Infrastructure** | **Windows 10/11 local machine** | Min 8 GB RAM, 16 GB recommended |

---

## 📋 Requisiti hardware

| Risorsa | Minimo | Consigliato |
|---|---|---|
| **RAM** | 8 GB | **16 GB** |
| **CPU** | 4 core | 6+ core |
| **Disco libero** | 20 GB | 50 GB |
| **GPU** | opzionale | accelera Ollama (CUDA su NVIDIA) |

Con 16 GB di RAM, tutti i componenti (PostgreSQL, sentence-transformers, Ollama, Streamlit) girano comodamente in parallelo.

---

## 🚀 Setup (Windows 10/11)

### Prerequisiti — installa una sola volta

#### 1. **Git for Windows**
- Scarica da **git-scm.com** (versione consigliata: 2.40+)
- Installa con le impostazioni di default
- Fornisce anche Git Bash come terminale alternativo

#### 2. **Python 3.11+**
- Scarica da **python.org/downloads** (versione consigliata: 3.12)
- **IMPORTANTE**: durante l'installazione, checkare **"Add Python to PATH"**
- Verifica:
  ```powershell
  python --version
  ```

#### 3. **Docker Desktop**
- Scarica da **docker.com/products/docker-desktop**
- Richiede Windows 10/11 con **WSL2 abilitato** (l'installer te lo guida)
- Docker Desktop deve girare quando usi Junto
- Verifica:
  ```powershell
  docker --version
  docker run hello-world
  ```

#### 4. **Ollama**
- Scarica da **ollama.com** (Windows installer)
- Ollama girerà come background service automaticamente
- Verifica:
  ```powershell
  curl http://localhost:11434/api/tags
  ```

---

### Step 1: Clone il repo e setup ambiente

```powershell
# Apri PowerShell (oppure Git Bash)
cd C:\Progetti  # (o la cartella dove vuoi il progetto)

# Clona il repo
git clone https://github.com/<user>/junto.git
cd junto

# Crea virtual environment
python -m venv .venv

# Attiva l'ambiente (PowerShell)
.venv\Scripts\activate
# Output: (.venv) PS C:\Progetti\junto>

# Installa dipendenze Python
pip install -r requirements.txt
```

---

### Step 2: Scarica il modello LLM via Ollama

```powershell
# Scarica Qwen 2.5 (dimensione: ~8 GB, primo download può impiegare 10-15 minuti)
ollama pull qwen2.5

# Opzionale: se preferisci Llama 3.1
# ollama pull llama2

# Verifica
curl http://localhost:11434/api/tags
# Dovresti vedere "qwen2.5" nella lista
```

---

### Step 3: Avvia PostgreSQL + pgvector via Docker

```powershell
# Dalla root del progetto, con PowerShell:

# Avvia il container
docker compose up -d

# Verifica che il container sia in esecuzione
docker ps
# Dovresti vedere "junto-postgres-1" nella lista

# Verifica che pgvector sia abilitato (attendere ~10 secondi alla prima volta)
docker exec junto-postgres-1 psql -U junto -d junto -c "\dx"
# Output atteso: vector extension nella lista
```

**Primo avvio**: il file `docker-compose.yml` automaticamente:
- Crea il database `junto`
- Applica lo schema da `db/schema.sql`
- Abilita l'estensione `pgvector`

**Avvii successivi**: i dati persisten in Docker volume `junto_pgdata`

---

### Step 4: Verifica la configurazione

Controlla che il file `.env` esista (creato nel root del progetto):
```
DB_HOST=localhost
DB_PORT=5432
DB_NAME=junto
DB_USER=junto
DB_PASSWORD=junto_password
OLLAMA_BASE_URL=http://localhost:11434
```

Se non esiste, copialo da `.env.example`:
```powershell
cp .env.example .env
```

---

### Step 5: Avvia Streamlit

```powershell
# Assicurati che:
# 1. .venv è attivato (output contiene "(.venv)")
# 2. docker compose up -d è stato eseguito

# Avvia l'app
streamlit run ui/app.py

# Output atteso:
#   Watching for file changes...
#   URL: http://localhost:8501
#
# Il browser si apre automaticamente
```

Al primo avvio vedrai il **wizard di onboarding** 📋

---

## 📖 Uso quotidiano

### Sessione standard (5–15 minuti)

```powershell
# Da una qualunque PowerShell nella cartella del progetto:

# 1. Avvia il database
docker compose up -d

# 2. Attiva l'ambiente Python
.venv\Scripts\activate

# 3. Avvia l'app
streamlit run ui/app.py

# 4. Nel browser (http://localhost:8501):
#    - Premi "🔄 Aggiorna job" nella sidebar (facoltativo, se vuoi nuovi annunci)
#    - Seleziona "Daily Digest" e valuta 20 job con 1–5
#    - Quando finisci, puoi passare a "Storico", "Bookmarked", "Stats"

# 5. Al termine, chiudi Streamlit: Ctrl+C
```

### Per interrompere tutto:

```powershell
# Nel terminale dove gira Streamlit:
Ctrl+C

# Ferma il database (i dati rimangono salvati):
docker compose down

# Disattiva venv (opzionale):
deactivate
```

---

## 🎮 Feature principali

### 📋 Daily Digest
- Mostra 20 job ordinati per rilevanza + 3 casuali per esplorazione
- Valuta con 1–5 (😑 1 = no grazie, 🔥 5 = perfetto)
- Clicca "⏭ Rimanda" per saltare un job
- Clicca "🔖 Salva" per aggiungere ai bookmark
- Auto-advance al job successivo

### 🔄 Refresh Jobs
- Pulsante nella sidebar: "🔄 Aggiorna job"
- Genera query intelligenti dal tuo profilo
- Scrapa LinkedIn, Indeed, Glassdoor in 2–3 minuti
- Soft warning se refreshed < 6 ore fa

### 📊 Stats
- Distribuzione rating nel tempo
- Fonti migliori per media rating
- Remoto vs In presenza
- **Pulsante "Retrain Modello"** (attivo se ≥ 30 feedback)
  - Addestra LightGBM
  - Se miglior NDCG@10, salva il modello e passa a LightGBM phase

### 🔖 Bookmarked
- Job salvati con pulsante "Salva"
- Marca come "Candidato" quando fai candidatura
- Filtro per status

### 📜 Storico
- Tutti i job valutati
- Filtro per rating / data / fonte
- Esporta dati (CSV)

### 👤 Profilo
- Visualizza il tuo profile_text sintetizzato
- Pulsante "Reset Profilo" (cancella tutto e riavvia onboarding)

---

## 🔧 Configurazione avanzata

Modifica `config/settings.yaml` per personalizzare:

```yaml
digest:
  n_jobs_per_session: 20        # job per sessione
  epsilon_exploration: 0.15     # % di job casuali per esplorazione
  exploration_pool_offset: 50   # i casuali vengono dal job #50 in poi

rocchio:
  alpha: 1.0    # peso del profilo iniziale
  beta: 0.8     # peso feedback positivi (rating >= 4)
  gamma: 0.5    # peso feedback negativi (rating <= 2)

lgbm:
  min_feedback_to_train: 30     # soglia per attivare LightGBM

scraping:
  sources: [linkedin, indeed, glassdoor]
  results_per_query: 50
  hours_old: 48                 # annunci dei ultimi 2 giorni
  min_refresh_interval_hours: 6 # warning se refresh troppo frequente

embedding:
  model: "intfloat/multilingual-e5-base"
  max_tokens: 512

ollama:
  model: "qwen2.5"              # o "llama2"
  base_url: "http://localhost:11434"

server:
  host: "localhost"             # o "0.0.0.0" per accesso da LAN
  port: 8501
```

Salva le modifiche e riavvia Streamlit.

---

## 🌐 Accesso da LAN (es. smartphone su stesso WiFi)

Se vuoi usare l'app dallo smartphone sulla stessa rete:

```powershell
# 1. Trova il tuo IP locale
ipconfig
# Cercare "IPv4 Address" nella sezione WiFi, es: 192.168.1.42

# 2. Avvia Streamlit su tutte le interfacce
streamlit run ui/app.py --server.address 0.0.0.0

# 3. Dal telefono, visita: http://192.168.1.42:8501
```

---

## 📊 Database: Ispezione visuale

Installa **DBeaver** (free, da **dbeaver.io**) per browsare il database:

| Field | Value |
|---|---|
| Driver | PostgreSQL |
| Host | `localhost` |
| Port | `5433` |
| Database | `junto` |
| User | `junto` |
| Password | `junto_password` |

---

## 🐛 Troubleshooting

### Docker compose non funziona
```powershell
# Verifica che Docker Desktop sia in esecuzione
docker ps

# Se il container non parte:
docker compose logs postgres
```

### Ollama non raggiungibile
```powershell
# Verifica che Ollama sia in ascolto
curl http://localhost:11434/api/tags

# Se fallisce, riavvia Ollama da Start Menu
```

### Errori di connessione DB
```powershell
# Verifica credenziali in .env
# Verifica che docker compose up -d sia stato eseguito
# Aspetta 5–10 secondi al primo avvio per il bootstrap del DB
```

### Python: "ModuleNotFoundError: No module named 'X'"
```powershell
# Assicurati che .venv sia attivato
.venv\Scripts\activate

# Reinstalla dipendenze
pip install -r requirements.txt
```

### Streamlit: "Connection refused" per PostgreSQL
```powershell
# Verifica che Docker sia avviato
docker ps

# Se postgres non è listato:
docker compose up -d
```

---

## 📁 Struttura del progetto

```
junto/
├── README.md                          # questo file
├── requirements.txt                   # dipendenze Python
├── docker-compose.yml                 # PostgreSQL + pgvector
├── .env                               # variabili d'ambiente (creato da .env.example)
│
├── config/
│   └── settings.yaml                  # parametri configurabili
│
├── db/
│   ├── schema.sql                     # schema PostgreSQL + pgvector
│   └── connection.py                  # helper connessione DB
│
├── ingestion/
│   ├── scraper.py                     # JobSpy → PostgreSQL
│   ├── embedder.py                    # batch embedding
│   └── query_generator.py             # LLM → query di ricerca
│
├── ranking/
│   ├── rocchio.py                     # aggiornamento vettore profilo
│   ├── scorer.py                      # scoring Rocchio / LightGBM
│   ├── selector.py                    # selezione epsilon-greedy del digest
│   └── trainer.py                     # training LightGBM + checkpoint
│
├── onboarding/
│   └── wizard.py                      # wizard Streamlit multi-step
│
└── ui/
    ├── app.py                         # entry point Streamlit
    ├── pages/
    │   ├── digest.py                  # flusso rating quotidiano
    │   ├── bookmarked.py              # job salvati
    │   ├── history.py                 # storico valutazioni
    │   ├── profile.py                 # visualizzazione profilo
    │   └── stats.py                   # grafici + pulsante Retrain
    └── components/
        └── job_card.py                # componente card riutilizzabile
```

---

## 🔄 Fasi del modello di ranking

| Fase | Condizione | Algoritmo |
|---|---|---|
| **Rocchio** | < 30 feedback | Cosine similarity su vettore profilo aggiornato dinamicamente |
| **LightGBM** | ≥ 30 feedback | Regressor su 7 feature (sim, title_sim, is_remote, salary, seniority, days, source) |

Passaggio automatico: se alleni LightGBM e supera il checkpoint precedente in NDCG@10, diventa attivo.

---

## 💡 Note d'architettura

- **Single-user by design**: nessuna autenticazione, schema semplificato
- **Docker per pgvector su Windows**: compilare pgvector da source su Windows richiede Visual Studio Build Tools. Docker elimina questo problema completamente
- **Volume persistente**: i dati sopravvivono a `docker compose down` — salvi finché non cancelli il volume con `docker volume rm junto_pgdata`
- **Trigger manuali**: non usiamo Task Scheduler. Pulsanti nell'UI sono più intuitivi e prevedibili per una single-user app
- **Soft refresh guard**: il sistema suggerisce di attendere 6 ore tra refresh per non hammering job boards
- **Epsilon-greedy obbligatorio**: 15% di job casuali nel digest previene overfitting sulla cold-start bias
- **LLM solo dove necessario**: non processa l'intero pool (troppo lento). Usato solo per: query generation, onboarding synthesis, opzionalmente reranking top-10

---

## 📝 Changelog

**v2.1** — Windows Docker Edition
- Docker Compose per PostgreSQL + pgvector
- Pulsante "🔄 Aggiorna job" nella sidebar
- Pulsante "🚀 Retrain Modello" nella Stats page
- Soft warning per refresh troppo frequente
- Setup semplificato senza dependency su C compiler

**v1.0** — Original VM Edition
- Cron jobs per ingestion e retrain
- PostgreSQL nativo su Linux
- Stack predefinito

---

## 📄 Licenza

Open source. Modifica pure e condividi.

---

## ❓ Support

- Consulta la specifica originale: `docs/job_agent_spec_local (1).md`
- Verifica i log: `docker compose logs postgres`
- Fai debug: apri DBeaver per ispezionare il DB

Buona ricerca! 🚀
