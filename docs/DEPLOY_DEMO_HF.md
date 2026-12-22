# Guida rapida al Deploy della Modalità Demo su Hugging Face Spaces

Questa guida descrive come pubblicare la **Modalità Demo online (`JUNTO_DEMO_MODE=1`)** su uno Space Docker gratuito di Hugging Face e mantenerlo attivo automaticamente tramite GitHub Actions.

Il comportamento locale in produzione (`JUNTO_DEMO_MODE=0` con PostgreSQL, `pgvector`, Ollama e scraping) resta completamente invariato.

---

## Prerequisiti

- Account [Hugging Face](https://huggingface.co/) e repository GitHub del progetto.
- `demo_data/snapshot.json` aggiornato e tracciato nel repository (rigenerabile in locale con `.junto_venv\Scripts\python.exe tools/export_demo_data.py`).
- `Dockerfile.demo` e `requirements-demo.txt` presenti nella root del progetto.

---

## 1. Creare lo Space Docker su Hugging Face

1. Vai su **Hugging Face -> Spaces -> Create new Space**.
2. Scegli un nome (es. `junto-demo`), visibilità **Public** e SDK **Docker** (template *Blank*).
3. Hardware: **CPU basic (2 vCPU, 16 GB RAM, gratuito)** è sufficiente per la Modalità Demo (il modello `intfloat/multilingual-e5-base` gira su CPU ed è già incluso nell'immagine Docker).
4. Crea lo Space. Nel file `README.md` dello Space, verifica che il frontmatter YAML contenga:

```yaml
---
title: Junto Demo
emoji: 🔍
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
---
```

> **Nota:** l'SDK Docker di Hugging Face Spaces cerca un file chiamato `Dockerfile` nella root del repository dello Space. Qui nel repository GitHub lo teniamo separato come `Dockerfile.demo` per non interferire con il setup locale (`docker-compose.yml`).

---

## 2. Collegare il repository GitHub allo Space

Puoi scegliere uno dei due metodi seguenti.

### Opzione A: Push manuale via `git remote` (rapido)

Da una branch dedicata al deploy demo (o da una copia pulita):

```bash
# 1. Aggiungi il remote dello Space (usa un token HF con permesso Write come password)
git remote add hf https://huggingface.co/spaces/<TUO_UTENTE>/<TUO_SPACE>

# 2. Prepara un commit con Dockerfile copiato da Dockerfile.demo (solo sul branch di deploy)
git checkout -b deploy/hf-demo
cp Dockerfile.demo Dockerfile
git add Dockerfile
git commit -m "chore: expose Dockerfile.demo as Dockerfile for HF Spaces"

# 3. Pubblica sullo Space
git push hf deploy/hf-demo:main --force

# 4. Torna sul branch principale
git checkout main
```

### Opzione B: Sync automatico via GitHub Actions

Se vuoi che ogni push su `main` aggiorni automaticamente lo Space:

1. Crea un Access Token **Write** su Hugging Face (`Settings -> Access Tokens`).
2. Su GitHub, aggiungi il secret **`HF_TOKEN`** in `Settings -> Secrets and variables -> Actions -> Secrets`.
3. Crea un workflow (es. `.github/workflows/sync-hf-space.yml`) che, su push a `main`, copia `Dockerfile.demo` in `Dockerfile`, aggiunge il frontmatter YAML a `README.md` se assente, e fa push su `https://<TUO_UTENTE>:${HF_TOKEN}@huggingface.co/spaces/<TUO_UTENTE>/<TUO_SPACE>` sul branch `main`.

Al termine della build (pochi minuti la prima volta, perché `Dockerfile.demo` scarica `torch` CPU-only e pre-carica `intfloat/multilingual-e5-base` dentro l'immagine), lo Space risponde su:

`https://<TUO_UTENTE>-<TUO_SPACE>.hf.space`

---

## 3. Attivare il Keep-Alive automatico su GitHub

Gli Space gratuiti di Hugging Face vanno in sleep dopo 48 ore di inattività. Il workflow [keep-demo-awake.yml](../.github/workflows/keep-demo-awake.yml) invia automaticamente una richiesta HTTP GET **una volta al giorno alle 07:00 UTC**.

1. Su GitHub, apri il repository e vai in **Settings -> Secrets and variables -> Actions**.
2. Apri la scheda **Variables** (oppure **Secrets**) e clicca **New repository variable**.
3. Inserisci:
   - **Name:** `HF_SPACE_URL`
   - **Value:** l'URL pubblico dello Space, ad esempio `https://<TUO_UTENTE>-<TUO_SPACE>.hf.space`
4. Salva.
5. Per verificare subito, vai nella scheda **Actions -> Keep Hugging Face Demo Awake -> Run workflow**.

Se `HF_SPACE_URL` non è ancora impostata, il workflow termina in modo pulito con un avviso nei log senza segnalare errori.

---

## 4. Verifica locale con Docker

Prima del deploy puoi costruire e avviare il container in locale sulla stessa porta `7860` usata da Hugging Face Spaces:

```bash
docker build -f Dockerfile.demo -t junto-demo .
docker run --rm -p 7860:7860 junto-demo
```

Poi apri `http://localhost:7860` nel browser:
- Il container gira come utente non-root (`uid 1000`, `HOME=/home/user`).
- `JUNTO_DEMO_MODE=1`, `HF_HUB_OFFLINE=1` e `TRANSFORMERS_OFFLINE=1` sono attivi di default.
- Il modello `intfloat/multilingual-e5-base` è già presente nella cache locale dell'immagine, quindi il Wizard e lo scoring funzionano offline fin dal primo avvio.
