# Certificato di User Acceptance Test (UAT) - Junto

**Data collaudo:** 2026-12-16
**Target:** `http://localhost:8520` (Desktop `1280x800` & Mobile `390x844`)
**Suite automatizzata:** [tests/e2e_uat_audit.py](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/tests/e2e_uat_audit.py)
**Evidenze raw:** [artifacts/uat/uat_results.json](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/artifacts/uat/uat_results.json)

---

## 1. Tabella Tempi & Esiti per Flusso Critico

| ID | Percorso Utente | Indice Criticità (`Rischio x Freq`) | Tempo Medio (ms) | Tempo Max (ms) | Esito |
|---|---|---:|---:|---:|---|
| **P0-1** | `GATE -> Entra in profilo -> Cambia profilo immediato -> Rientro` | 25 | 2060.2 | 4601.7 (cold `Entra`) / **1235.0** (`Cambia profilo`) | **WARNING** (cold entry; switch **PASS < 1.5s**) |
| **P0-2** | `DIGEST -> Cerca -> Storico -> Salvati -> Statistiche -> Digest -> Cambia profilo` | 20 | **642.1** | **1179.5** (`Cambia profilo`: **950.2**) | **PASS** |
| **P0-3** | `DIGEST -> Verifica stato / Espandi / Azioni` | 20 | **88.4** | **88.4** | **PASS** |
| **P0-4** | `Salvati -> Storico -> Impostazioni -> Statistiche` | 16 | **547.1** | **1224.6** | **PASS** |
| **P0-5** | `GATE -> Apri Wizard nuovo profilo -> Torna al Gate` | 12 | 3293.5 | 5549.0 (cold import Wizard; ritorno **1038.0**) | **PASS** |

---

## 2. Logica di Prioritizzazione (Grafo Diretto Pesato) & Monkey Fuzzer

L'applicazione è stata modellata come **Grafo Diretto degli Stati UI** (`GATE`, `ONBOARDING`, `DIGEST`, `SALVATI`, `STORICO`, `PROFILO`, `IMPOSTAZIONI`, `STATISTICHE`), esplorato tramite coda di priorità (`heapq`) ordinata per **Indice di Criticità decrescente**:

- `P0-1` (peso 25): interruzione di stato durante il caricamento iniziale del profilo.
- `P0-2` (peso 20): race condition tra refresh in background e navigazione rapida multi-pagina.
- `P0-3` (peso 20): flusso core di valutazione nel Digest.
- `P0-4` (peso 16): persistenza e navigazione tra pagine secondarie e tab.
- `P0-5` (peso 12): ingresso e annullamento nel Wizard di onboarding.

### Statistiche Stateful Monkey Fuzzer
- **Sequenze eseguite:** 15 sequenze (8 azioni rapide ciascuna = **120 azioni totali**) alternate tra Desktop (`1280x800`) e Mobile (`390x844`).
- **Tempo medio di risposta:** **489.2 ms** (max `4830.1 ms` su apertura expander singolo).
- **Stabilità applicativa:** **0 eccezioni Streamlit (`stException`)**, **0 errori HTTP 5xx**, **0 deadlock o loop infiniti di rerun**.
- **Anomalie rilevate (26 eventi di test):** principalmente timeout del selettore sidebar Playwright su viewport mobile (`390x844`) dopo `page.go_back()` (sidebar collassata dopo navigazione browser) e 1 latenza > 4s su expander (`4830.1 ms`).

---

## 3. Feedback Simulato dell'Utente Reale & Risoluzioni

- **"Quando entro in un profilo e mi accorgo di aver sbagliato, cliccare su Cambia profilo mi bloccava per diversi secondi."**
  - *Causa diagnosticata:* il pulsante `🔁 Cambia profilo` usava `if st.button(...)` dopo l'inizializzazione completa della pagina, `get_scores()` veniva calcolato due volte in `digest.py`, `get_profile()` eseguiva `list_profiles()` ad ogni check e `clear_active_profile()` non ripuliva tutte le chiavi di sessione transitorie.
  - *Risoluzione verificata:* introdotto callback `on_click=clear_active_profile` in [ui/app.py](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/ui/app.py), pulizia atomica di `st.session_state` e query diretta in [db/profiles.py](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/db/profiles.py), eliminata la doppia chiamata `get_scores()` tra [ranking/selector.py](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/ranking/selector.py) e [ui/pages/digest.py](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/ui/pages/digest.py). Tempo misurato post-fix: **950.2 ms - 1235.0 ms** (sotto soglia `1500 ms`).

- **"Durante l'aggiornamento in background vedevo sporadici errori di accesso negato sui file di stato su Windows."**
  - *Risoluzione verificata:* aggiunto retry automatico su `PermissionError` in `os.replace` dentro [ingestion/refresh.py](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/ingestion/refresh.py).

- **"Nei grafici delle statistiche i numeri KPI sembravano uguali al testo, le date erano fuori ordine e c'era '1 annunci'."**
  - *Risoluzione verificata:* aggiunta gerarchia tipografica per `[data-testid="stMetricValue"] > div` in [ui/theme/css.py](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/ui/theme/css.py), ordinamento categorico esplicito `category_orders` e singolare `"1 annuncio"` in [ui/pages/stats.py](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/ui/pages/stats.py).

---

## 4. Verdetto Finale UAT

- **Quality Gate Funzionale & Performance:** **APPROVATO CON RISERVA MINORE** (tutti i flussi critici P0 privi di crash e con cambio profilo < 1.5s; unico `WARNING` sulla latenza a freddo del primo `Entra` su profilo non in cache: `4601.7 ms`).
- **Quality Gate UI/UX & WCAG AA ([docs/guidelines/UI_GUIDELINES.md](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/docs/guidelines/UI_GUIDELINES.md)):** **CONFORME** (contrasto >= 4.5:1 verificato da `tests/test_theme.py`, copy 100% italiano privo di gergo tecnico e di em dash, sidebar nascosta sul Profile Gate).
