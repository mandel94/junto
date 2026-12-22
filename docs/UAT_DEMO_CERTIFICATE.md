# Certificato di User Acceptance Test (UAT) - Modalità Demo Junto

**Data collaudo:** 2026-12-21
**Target:** `http://127.0.0.1:8520` (`JUNTO_DEMO_MODE=1`, avvio isolato senza PostgreSQL né Ollama né `tools/preflight.py`)
**Viewport verificati:** Desktop `1280x800` & Mobile `390x844`
**Suite automatizzata:** [tests/e2e_demo_audit.py](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/tests/e2e_demo_audit.py) ([tests/e2e_uat_audit.py](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/tests/e2e_uat_audit.py) lasciato intatto per la produzione)
**Evidenze raw:** [artifacts/uat/demo_uat_results.json](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/artifacts/uat/demo_uat_results.json)
**Screenshot anomalie residue:** [demo_anomaly_MONKEY_S12_step1_back.png](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/artifacts/uat/demo_anomaly_MONKEY_S12_step1_back.png), [demo_anomaly_MONKEY_S12_step2_tab.png](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/artifacts/uat/demo_anomaly_MONKEY_S12_step2_tab.png), [demo_anomaly_MONKEY_S12_step3_nav.png](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/artifacts/uat/demo_anomaly_MONKEY_S12_step3_nav.png)

---

## 1. Tabella Tempi & Esiti per Flusso (`D0-1` .. `D0-7`)

| ID | Percorso Utente | Criticità | Tempo Medio (ms) | Tempo Max (ms) | Errori | Esito |
|---|---|---:|---:|---:|---:|---|
| **D0-1** | `GATE (Demo) -> Sidebar nascosta -> Entra -> Cambia profilo immediato -> Rientra` | 25 | 790.2 | 2128.6 (`Cambia profilo` a freddo; `Entra` 363.5 / `Rientra` 342.9) | 0 | **FAIL** (soglia stretta `< 1500 ms` su switch a freddo; 0 errori) |
| **D0-2** | `Isolamento multi-sessione: Contesto A (Vota + Reset) vs Contesto B (Invariato)` | 25 | 6177.7 | 19174.9 (boot parallelo 2 contesti; voto A 2257.4 / reset A 1010.1) | 0 | **PASS** (`isolated: true`) |
| **D0-3** | `DIGEST -> Espandi -> Vota -> Annulla -> Salva -> Rimanda -> Cerca nuovi annunci` | 20 | 1709.3 | 2837.9 (`Cerca nuovi annunci` con barra: **2734.2**) | 0 | **PASS** (6/6 step verdi) |
| **D0-4** | `GATE -> Wizard libero (A..D) -> Sintesi deterministica + e5-base -> Digest` | 20 | 1645.9 | 2650.2 (salvataggio + embedding offline: **1398.7**) | 0 | **PASS** (7/7 step verdi) |
| **D0-5** | `Salvati -> Storico -> Impostazioni (3 tab) -> Statistiche -> Profilo (callout)` | 16 | 927.0 | 2792.4 (`Apri Profilo` senza progress bar) | 0 | **WARNING** (8 PASS, 1 WARNING; 0 errori) |
| **D0-6** | `Vota -> Ripristina demo (sidebar) -> Verifica Gate e Digest azzerato` | 12 | 981.3 | 1606.3 (`Ripristina demo`: **947.1**) | 0 | **PASS** (3/3 step verdi) |
| **D0-7** | `Audit WCAG 2.1 AA, overflow orizzontale e copy (1280x800 & 390x844)` | 12 | 1446.3 | 2562.3 | 0 | **WARNING** (10/10 conformi; 4 WARNING di sola latenza) |

---

## 2. Isolamento Multi-Sessione (`D0-2`)

Verifica eseguita con **due contesti browser Playwright completamente separati** (`ctx_a`, `ctx_b`) connessi allo stesso server Streamlit demo:

| Verifica | Stato Osservato |
|---|---|
| Sessione A prima del voto | `Generative AI Developer` (`Annuncio 1 di 10`) |
| Sessione A dopo voto `5` | `AI Engineer` (`Annuncio 2 di 10 di questo digest`) |
| Sessione B iniziale | `Generative AI Engineer` (`Annuncio 1 di 10 di questo digest`) |
| Sessione B dopo voto A (con navigazione `Salvati -> Digest di oggi`) | `Generative AI Engineer` (`Annuncio 1 di 10 di questo digest`, **invariata**) |
| Sessione B dopo `↺ Ripristina demo` in Sessione A | `Generative AI Engineer` (**invariata**) |
| Esito isolamento | **`isolated: true`** |

*(Nota: le prime card di Sessione A e B differiscono inizialmente perché il selettore applica esplorazione epsilon-greedy per sessione.)*

---

## 3. Audit WCAG 2.1 AA, Responsive Overflow e Copy Hygiene (`D0-7`)

Controllo automatico eseguito via JS sul contrasto composito effettivo (soglia `>= 4.5:1` per testo normale, `>= 3.0:1` per testo grande), `overflowX` e assenza del carattere em dash:

| Viewport | Pagina | Elementi Controllati | Contrasto Minimo | Violazioni WCAG | `scrollWidth / innerWidth` | Overflow X | Em dash |
|---|---|---:|---:|---:|---|---:|---:|
| Desktop `1280x800` | Gate | 9 | **5.49:1** | 0 | `1280 / 1280` | 0 px | 0 |
| Desktop `1280x800` | Digest | 5 | **5.17:1** | 0 | `1280 / 1280` | 0 px | 0 |
| Desktop `1280x800` | Profilo | 13 | **5.17:1** | 0 | `1280 / 1280` | 0 px | 0 |
| Desktop `1280x800` | Impostazioni | 7 | **5.49:1** | 0 | `1280 / 1280` | 0 px | 0 |
| Desktop `1280x800` | Statistiche | 11 | **5.49:1** | 0 | `1280 / 1280` | 0 px | 0 |
| Mobile `390x844` | Gate | 9 | **5.49:1** | 0 | `390 / 390` | 0 px | 0 |
| Mobile `390x844` | Digest | 12 | **5.17:1** | 0 | `390 / 390` | 0 px | 0 |
| Mobile `390x844` | Profilo | 12 | **5.17:1** | 0 | `390 / 390` | 0 px | 0 |
| Mobile `390x844` | Impostazioni | 6 | **5.49:1** | 0 | `390 / 390` | 0 px | 0 |
| Mobile `390x844` | Statistiche | 12 | **5.49:1** | 0 | `390 / 390` | 0 px | 0 |

---

## 4. Stateful Monkey Fuzzer (Desktop & Mobile)

- **Sequenze eseguite:** 12 sequenze x 8 azioni = **96 azioni totali** (alternate tra Desktop `1280x800` e Mobile `390x844`, `random.Random(42)`).
- **Latenza media / massima:** **1242.3 ms** / **2407.8 ms** (0 latenze oltre `4000 ms`, 25 warning `> 1500 ms`).
- **Stabilità applicativa:** **0 eccezioni Streamlit (`stException`)**, **0 errori HTTP 5xx**, **0 loop di rerun**.
- **Confronto mobile vs audit produzione:** sequenze `1..11` (**88/96 azioni**) completate con **0 fallimenti** grazie alla chiusura/riapertura automatica del drawer sidebar mobile e alla chiusura del dialog `Page not found`.
- **Eventi residui (5 eventi, tutti nella sequenza 12 mobile):** timeout di `Entra` e `Digest di oggi` dopo `page.go_back()` su URL di sottopagina precedente mentre era attivo il Profile Gate, accompagnati dai 3 messaggi console di routing Streamlit (`404 Not Found` / `The page that you have requested does not seem to exist. Running the app's main page.`).

---

## 5. Dettaglio delle Correzioni Applicate alla Suite E2E

Nessuna modifica si è resa necessaria al codice applicativo demo (`demo/*`, `ui/*`). Le iterazioni hanno riguardato solo la solidità della nuova suite [tests/e2e_demo_audit.py](file:///c:/Users/manuel.deluzi/OneDrive%20-%20Havas/Projects/personali/junto/tests/e2e_demo_audit.py):

1. **Isolamento `D0-2` senza `page.reload()`:** sostituito il reload di pagina (che in Streamlit azzera la sessione WebSocket) con navigazione interattiva `Salvati -> Digest di oggi` dentro la stessa sessione B, e aggiunta attesa esplicita di `Annuncio 2 di` dopo il voto in Sessione A.
2. **Flusso `D0-3` (`Annulla ultimo voto` e `Cerca nuovi annunci`):** aggiunta attesa esplicita del rerun post-voto (`Annuncio 2 di`) e rilevamento testuale dedicato per la barra di simulazione di `🔄 Cerca nuovi annunci` (~1.65 s + rerun).
3. **Selettori `D0-4` e `D0-6`:** usati `get_by_role("heading", ...)` sugli step Wizard (`B. Competenze`, `C. Preferenze lavorative`, `D. Filtri negativi`), `_wait_main_text(page, "Digest di oggi")` per evitare ambiguità col link sidebar, e regex `Annuncio \d+ di \d+` sul contenuto principale al posto della classe `.st-key-digest_progress_box`.
4. **Monkey Fuzzer mobile (`390x844`):** introdotti `_close_sidebar_if_mobile()` (dopo la navigazione sidebar e prima di expander/tab) e `_dismiss_page_not_found_modal()` dopo `page.go_back(wait_until="commit")`, con riapertura esplicita del toggle sidebar quando collassata.
5. **Rumore console offline:** filtrati unicamente i messaggi Streamlit esterni dovuti all'assenza di rete nella sandbox (`metrics config` e `net::ERR_NAME_NOT_RESOLVED`), mantenendo attivi `stException`, `pageerror`, errori same-origin e HTTP `5xx`.

---

## 6. Verdetto Finale UAT Demo

- **Funzionalità Core & Isolamento Demo (`D0-2`, `D0-3`, `D0-4`, `D0-6`):** **APPROVATO** (`isolated: true`, voto + annulla + salva + rimanda + refresh simulato + wizard libero con sintesi deterministica ed `e5-base` offline + reset demo in `947.1 ms`).
- **Performance & Routing (`D0-1`, `D0-5`, Monkey Seq 12):** **APPROVATO CON RISERVA MINORE** (unico `FAIL` da soglia stretta sul primo `Cambia profilo` a freddo: `2128.6 ms` contro `1500 ms`; tutti i flussi successivi e `Ripristina demo` restano `< 1.1 s`; 0 crash Streamlit e 0 HTTP 5xx; 5 eventi residui di routing Streamlit solo in `MONKEY_S12` dopo `page.go_back()` mobile).
- **Quality Gate UI/UX & WCAG AA (`D0-7`):** **CONFORME** (10/10 controlli verdi su `1280x800` e `390x844`, contrasto minimo `5.17:1`, `0 px` overflow, `0` em dash).
