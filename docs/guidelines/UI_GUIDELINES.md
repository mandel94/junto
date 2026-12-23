# UI_GUIDELINES.md - Standard Visivo, UX e Accessibilità WCAG AA

Ogni modifica a `ui/`, temi, CSS, layout, copy o nuovi componenti deve rispettare questa **Quality Gate UI/UX** prima di poter essere considerata completata.

---

## 1. Contrasto WCAG 2.1 AA

- **Testo normale:** rapporto di contrasto minimo **4.5:1** tra colore del testo e sfondo composito effettivo (titoli card, punti chiave, etichette, metadata, pulsanti, KPI).
- **Testo grande e componenti attivi:** rapporto minimo **3.0:1** per testo >= 18pt (o >= 14pt bold), bordi di input, focus ring e badge/elementi UI attivi.
- **Regola Glassmorphism:** nei temi traslucidi l'opacità delle superfici vetro (`--glass-bg`) deve restare **>= 0.72** (`>= 0.84` per sidebar e pannelli di navigazione) in modo da garantire >= 4.5:1 anche sopra le aree più colorate del mesh gradient di sfondo.

---

## 2. Gerarchia Visiva e Leggibilità

- **Massimo 3 livelli visivi per card:**
  1. Intestazione (titolo, azienda, metadata essenziali, badge match)
  2. Contenuto chiave (punti chiave, tag competenze, descrizione espandibile)
  3. Azioni (pulsanti voto, salva, rimanda, link esterno)
- **Tipografia e interlinea:** `line-height >= 1.45` (target `1.5` - `1.6`) per testi lunghi e descrizioni; nessuna trasparenza eccessiva su testi densi.
- **Grafici e KPI:** valore numerico visivamente dominante rispetto all'etichetta; sfondi grafici trasparenti (`rgba(0,0,0,0)`) integrati nelle card; etichette 100% in italiano senza troncamenti.

---

## 3. Stati Interattivi e Feedback UX

- **Hover e Focus accessibile:** ogni elemento cliccabile (pulsanti, link, card interattive) deve avere stato `:hover` percepibile e `:focus-visible` ad alto contrasto (`outline: 2px solid ...`) per la navigazione da tastiera.
- **Attese > 2 secondi:** mostrare sempre una barra di avanzamento con tempo trascorso, oppure uno stato disabilitato chiaro (`"Ricerca in corso..."`), mai un blocco silenzioso.
- **Copy e Lingua:** italiano semplice per l'utente finale, zero gergo tecnico (`Rocchio`, `LightGBM`, `ranking`, `rating`, `feedback`, `embedding`, `LLM`), zero anglicismi evitabili (`job`) e zero em dash.

---

## 4. Responsive & Layout Integrity

- **Desktop (`1280x800`):** nessuna sovrapposizione tra sidebar e contenuti principali; card affiancate con altezza uniforme e pulsanti CTA allineati.
- **Profile Gate (`/`):** sidebar e toggle nascosti quando non c'è un profilo attivo.
- **Mobile (`390x844`):** impilamento verticale pulito senza overflow orizzontale né etichette o badge tagliati.

---

## 5. Checklist di Verifica (Quality Gate)

1. `pytest` (incluso `tests/test_theme.py`) 100% verde.
2. Verifica automatica delle invarianti visive sul DOM (`tests/e2e_visual_components.py`) con **0 violazioni critiche** su `1280x800` e `390x844` (vedi [VISUAL_INVARIANTS_METHODOLOGY.md](../testing/VISUAL_INVARIANTS_METHODOLOGY.md)).
3. Verifica visiva ed E2E nel browser su `1280x800` e `390x844` per tutte le pagine toccate, incluso contrasto WCAG effettivo (>= 4.5:1 sui testi principali).
