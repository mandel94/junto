# Guida al Deploy della Modalità Demo su Modal

Questa guida descrive come pubblicare la **Modalità Demo online (`JUNTO_DEMO_MODE=1`)** su [Modal](https://modal.com/) usando l'immagine nativa definita in [modal_app.py](../../modal_app.py).

Il comportamento locale in produzione (`JUNTO_DEMO_MODE=0` con PostgreSQL, `pgvector`, Ollama e scraping) resta completamente invariato.

> **Nota:** `Dockerfile.demo`, `.dockerignore` e [DEPLOY_DEMO_HF.md](DEPLOY_DEMO_HF.md) restano nel repository come fallback Docker portabile, ma il workflow di keep-alive per HF Spaces è stato rimosso perché su Modal non serve (`min_containers=0`, scale-to-zero nativo).

---

## 1. Impostare lo Spend Limit a $0 su Modal

Prima di eseguire il primo deploy, proteggi l'account da spese impreviste:

1. Accedi alla dashboard di [Modal](https://modal.com/).
2. Vai in **Settings -> Billing -> Spend Limit** (oppure **Usage / Limits**).
3. Imposta lo **Spend Limit mensile a `$0`** (rimani entro il tier gratuito mensile; in caso di esaurimento il servizio si ferma senza addebiti).

---

## 2. Installare `modal` in `.junto_venv` e autenticarsi

`modal` è elencato in `requirements-dev.txt` (e **non** in `requirements-demo.txt` per tenere snella l'immagine container).

Da PowerShell nella root del progetto:

```powershell
# Installa la CLI modal nel virtualenv del progetto
.junto_venv\Scripts\python.exe -m pip install modal

# Esegui il login interattivo e salva il token locale
.junto_venv\Scripts\python.exe -m modal setup
```

`modal setup` apre il browser per autorizzare l'account Modal e salva le credenziali in `~/.modal.toml`.

---

## 3. Test temporaneo con `modal serve`

Per provare l'app prima della pubblicazione definitiva, lancia un server effimero con ricaricamento rapido:

```powershell
.junto_venv\Scripts\modal.exe serve modal_app.py
```

- La prima build costruisce l'immagine Debian slim Python 3.12 con `torch` CPU-only, `requirements-demo.txt` e pre-scarica `intfloat/multilingual-e5-base` nella cache interna (`/opt/cache/huggingface`).
- A fine avvio Modal stampa un URL temporaneo `https://<workspace>--junto-demo-serve-dev.modal.run`.
- Premi `Ctrl+C` per terminare la sessione di test.

---

## 4. Pubblicazione con `modal deploy`

Quando il test è andato a buon fine, pubblica l'app in modo persistente:

```powershell
.junto_venv\Scripts\modal.exe deploy modal_app.py
```

Al termine Modal stampa l'URL pubblico stabile:

`https://<workspace>--junto-demo-serve.modal.run`

### Riepilogo configurazione in `modal_app.py`

| Parametro | Valore | Motivo |
|---|---|---|
| `min_containers` / `max_containers` | `0` / `1` | Scale-to-zero quando inattivo, al massimo 1 container attivo |
| `scaledown_window` | `300` s | Spegne il container dopo 5 minuti di inattività |
| `cpu` | `(0.5, 2.0)` | Richiesta base 0.5 vCPU, burst fino a 2.0 vCPU per `e5-base` |
| `memory` | `(1024, 4096)` MB | 1 GB base, fino a 4 GB per caricare `e5-base` |
| `@modal.concurrent` | `max_inputs=30` | Limita le sessioni concorrenti per proteggere RAM e costi |
| `@modal.web_server` | `port=8000`, `startup_timeout=120` | Espone Streamlit con avvio offline-first (`cwd="/app"`) |

---

## 5. Requisiti minimi di sicurezza

Trattandosi di un servizio cloud fatturato a consumo, applica e verifica sempre questa checklist prima di condividere l'URL pubblico.

### Controlli già applicati in `modal_app.py`

- **Utente non-root (`appuser`, uid 1000):** il processo Streamlit viene avviato con privilegi minimi e `HOME=/home/appuser`, non come `root`.
- **Nessuna esposizione di stack trace:** `--client.showErrorDetails=none` e `--global.developmentMode=false` impediscono di mostrare traceback o percorsi interni (`/app/...`) agli utenti.
- **Limiti di risorse e concorrenza:** `max_containers=1`, `scaledown_window=300`, `max_inputs=30`, `--server.maxUploadSize=1` (1 MB) e `--server.maxMessageSize=50` (50 MB) riducono il rischio di OOM e abusi.
- **File watcher disattivato:** `--server.fileWatcherType=none` evita scansioni inutili del filesystem in produzione.
- **Esclusione di segreti e file sensibili:** `LOCAL_IGNORE` esclude `.env`, `.env.*`, `*.pem`, `*.key`, `*.pkl`, `*.pickle`, `*.joblib`, `*.db`, `*.sqlite*`, `.git/**`, oltre a `.streamlit/secrets.toml` e `config/settings.local.yaml`. Nessun `modal.Secret` viene montato nel container.
- **Offline-first a runtime:** `HF_HUB_OFFLINE=1` e `TRANSFORMERS_OFFLINE=1` impediscono download imprevisti durante le richieste degli utenti.

### Controlli obbligatori lato account Modal

1. **Spend Limit attivo:** imposta un tetto mensile fisso (`$0` o un budget massimo tollerabile) in **Settings -> Billing -> Spend Limit** e attiva le notifiche email di consumo (es. al 50% e all'80%).
2. **Custodia delle credenziali locali:** non committare mai `~/.modal.toml` né condividere token API. Se sospetti un'esposizione, revoca subito il token dalla dashboard Modal e rigeneralo con `modal setup`.
3. **Solo dati dimostrativi:** verifica che `demo_data/snapshot.json` non contenga dati personali reali o chiavi prima di ogni deploy.
4. **Accesso privato durante i test (opzionale):** se vuoi impedire accessi esterni mentre provi la demo, aggiungi `requires_proxy_auth=True` al decoratore `@modal.web_server(...)` in `modal_app.py` (richiederà gli header `Modal-Key` e `Modal-Secret`).
5. **Nota su CORS/XSRF:** `--server.enableCORS=false` e `--server.enableXsrfProtection=false` sono impostati per evitare errori di handshake WebSocket dietro il proxy di Modal. Poiché la demo non gestisce autenticazione utente né operazioni sensibili, il rischio è contenuto; se in futuro aggiungerai login o dati privati, abilita sia `enableCORS=true` sia `enableXsrfProtection=true` oppure proteggi l'app con `requires_proxy_auth=True`.
6. **Verifica post-deploy:** dopo il deploy, controlla nei log Modal (`modal app logs junto-demo`) che non compaiano errori di permessi su `/app/logs` e che la pagina risponda senza mostrare dettagli di debug.
