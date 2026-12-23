# Playbook - Visual-to-Token-to-Code (Restyling UI Atomico e Deterministico)

**Stato:** Sperimentale (in validazione su Junto)  
**Data creazione:** 23 dicembre 2026  
**Riutilizzabilità:** Cross-progetto (Streamlit, React, Next.js, HTML/CSS)

## 1. Obiettivo e Principio Guida

Evitare di chiedere agli agenti di coding di "inventare il design mentre scrivono codice". Separare nettamente la fase di direzione visiva (generazione di mockup di riferimento + token esatti) dalla fase di **implementazione nel codice** (traduzione fedele guidata da vincoli simbolici e verifica automatica).

Il metodo applica a livello pratico il principio del Symbolic Attribute Alignment (evidenziato dal paper UniCoder): affidarsi solo alla somiglianza visiva globale porta gli LLM a sbagliare colori, spaziature e proporzioni; abbinare ogni riferimento visivo a un contratto esplicito di attributi (`tokens.json`) e verificarli sul DOM rende il risultato riproducibile.

## 2. Architettura Atomica: "Design Vision Pack"

Per poter sostituire o ripristinare l'intero aspetto grafico di un'app in modo atomico senza lasciare residui CSS né toccare la logica delle pagine:

- Le pagine/componenti usano **solo classi semantiche neutre** (es. `.app-card`, `.app-progress-segment`, `.app-badge`, `.app-kpi`) e zero colori hardcoded.
- Ogni visione estetica vive in una cartella autonoma e intercambiabile tramite una singola configurazione o variabile d'ambiente:

```text
ui/
└── themes/
    ├── loader.py                  # Compila tokens.json -> variabili CSS :root + overrides.css
    ├── registry.py                # Elenca e valida le visioni disponibili
    ├── legacy-v1/                 # Tema precedente congelato come fallback atomico
    │   ├── tokens.json
    │   └── overrides.css
    └── <nome-visione>/            # Nuova visione completa
        ├── manifest.json          # Nome, versione, autore, palette base del framework
        ├── tokens.json            # Contratto simbolico (hex, radius, blur, spacing, font)
        ├── overrides.css          # Solo regole stilistiche specifiche di questa visione
        └── references/            # Mockup ufficiali generati in fase di design
            ├── 01_entry_or_gate.png
            ├── 02_core_view_and_card.png
            ├── 03_sidebar_and_filters.png
            ├── 04_stats_kpi_and_charts.png
            └── 05_empty_states_and_forms.png
```

## 3. Come ottenere Determinismo Reale (3 Livelli)

Un LLM che traduce un'immagine in CSS non è mai deterministico al 100% da solo. Il determinismo si ottiene con tre controlli automatici in Playwright (su dati demo congelati e animazioni disabilitate):

1. **Determinismo dei Token (Contratto Simbolico):** un test Playwright legge `tokens.json` e confronta i valori attesi con `getComputedStyle()` sui selettori reali nel browser. Se un raggio, padding o colore hex diverge, il test fallisce immediatamente.
2. **Determinismo Geometrico e WCAG:** esecuzione automatica delle invarianti visive (contenimento, assenza di sovrapposizioni, focus ring visibile, troncamenti anomali, contrasto WCAG 2.1 AA >= 4.5:1, allineamento righe, zero overflow orizzontale) su Desktop (`1280x800`) e Mobile (`390x844`).
3. **Determinismo Pixel (Golden Snapshots):** una volta approvata visivamente la schermata, Playwright salva gli screenshot di riferimento ufficiali della visione e verifica con diff pixel-by-pixel (tolleranza < 0.5%) che modifiche future non alterino il layout.

## 4. Workflow Operativo in 4 Fasi

| Fase | Dove si svolge | Output concreto |
| :--- | :--- | :--- |
| 1. Raccolta Contesto Visivo | Agente di coding (Playwright) | Cartella `artifacts/visual_context/` con screenshot full-page di tutte le schermate attuali (Desktop + Mobile) e inventario `ui_inventory.md`. |
| 2. Direzione Creativa & Spec | Chatbot multimodale (design) | Scelta nome e stile della Visione; generazione dei mockup di riferimento (`references/*.png`) + `tokens.json` completo. |
| 3. Motore Temi Atomico + Build | Agente di coding | Setup di `ui/themes/<visione>/` e implementazione fedele dei componenti custom seguendo `references/` e `tokens.json`. |
| 4. Certificazione Deterministica | Agente di coding (Playwright) | Verifica `tokens.json == getComputedStyle()`, superamento Invarianti DOM/WCAG e salvataggio Golden Snapshots. |

## 5. Template Riutilizzabile - Prompt Fase 1 (Cattura Contesto Visivo)

Da adattare sostituendo l'elenco delle schermate specifiche del progetto:

```text
Crea uno script leggero `tools/capture_visual_context.py` (usando Playwright sincrono, senza modificare l'app) per catturare lo stato visivo attuale di tutte le schermate principali in modalità demo/seedata, così da avere un pacchetto completo di contesto visivo prima di progettare il restyling.

1. Avvia l'app in modalità isolata su una porta dedicata.
2. Cattura screenshot `full_page=True` in `artifacts/visual_context/` su Desktop (`1280x800`) e Mobile (`390x844`, suffisso `_mobile.png`) per ogni schermata chiave del progetto.
3. Genera `artifacts/visual_context/ui_inventory.md` elencando i file UI, i componenti custom (classi principali) e i token di stile attuali.
4. Esegui lo script e riporta la lista dei file salvati.
```

## 6. Regola Pratica per Framework con Widget Nativi (es. Streamlit)

- **Elementi di visualizzazione** (header di stato, card di contenuto, badge, KPI, banner, stati vuoti): puntare al 95–100% di fedeltà al mockup tramite HTML/CSS custom pulito.
- **Controlli interattivi nativi** (multiselect, selectbox, pulsanti, tab, expander): usare il mockup come direzione stilistica (colori, bordi, ombre, spaziature) mantenendo il widget nativo per non rompere interattività e accessibilità.

## 7. Registro Learnings (da aggiornare dopo il test sul campo)

- **Progetto pilota:** Junto (Light Frosted Glass -> `aurora-glass` v1.0.0)
- **Cosa ha funzionato bene:**
  - Separare `tokens.json` (contratto simbolico) da `overrides.css` e compilare `:root` + Plotly via `ui/theme/loader.py` ha garantito zero colori hardcoded fuori da `:root` e piena intercambiabilità atomica (`JUNTO_THEME=legacy-v1` o `aurora-glass`).
  - Il test Playwright di contratto simbolico (`tests/e2e_visual_tokens.py`, `tokens.json == getComputedStyle()`, 33/33 check) ha intercettato immediatamente che Streamlit 1.58 non emette più `stVerticalBlockBorderWrapper` per `st.container(border=True)`.
  - I due livelli di invarianti DOM (`tests/e2e_visual_components.py` 30/30 + sensori passivi in `tests/e2e_demo_audit.py` 20/20) hanno catturato subito 3 difetti reali prima ancora dell'ispezione visiva (ereditarietà colore `<p>` nei bottoni primari, `background-color` mancante sui badge con gradiente, `overflow: hidden` su `details` dell'expander).
  - Le icone Material bundled di Streamlit 1.58 (`:material/...`) e icone SVG inline con `stroke="currentColor"` funzionano 100% offline ed eliminano le emoji pesanti.
- **Attriti / bug emersi:**
  - In Streamlit 1.58 i container con `border=True` vanno sempre marcati con `key="ag_card_..."` per avere un selettore CSS deterministico (`[class*="st-key-ag_card_"]`) indipendente dagli hash Emotion.
  - Il token `text.muted` (`#64748B`) supera WCAG 4.5:1 su `#FFFFFF` (`4.76:1`) e `#F8FAFC` (`4.55:1`), ma scende a `4.44:1` su `#F5F7FB`: i sottotitoli fuori dalle card vetro vanno quindi mappati a `text.secondary` (`#334155`, `9.90:1`).
  - Nelle suite Playwright, evitare animazioni `translateY` in ingresso sui bottoni o card cliccate subito dopo il mount per non interferire con i controlli di stabilità di Chromium.
- **Modelli ed effort più efficienti per fase:** Fase 2 (direzione visiva + mockup + `tokens.json`) su modello multimodale dedicato; Fasi 3 e 4 (motore temi, refactoring componenti, test contratto token + invarianti + audit visivo screenshot) in una singola sessione deterministica con verifica automatica.
