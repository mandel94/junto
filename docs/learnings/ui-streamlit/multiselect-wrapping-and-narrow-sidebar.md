# Wrapping multiselect su mobile e flex-shrinking in sidebar stretta

- **Contesto / Trigger:** Styling CSS di `st.multiselect` (`[data-testid="stMultiSelect"]`, `[data-baseweb="select"]`, `[data-baseweb="tag"]`) in `ui/theme/css.py`, specialmente con 6+ chip lunghi su Mobile (`390x844`) o in sidebar (`~239 px`).
- **Sintomo osservato:**
  1. Con gli stili di default di Streamlit 1.58, su mobile (`390x844`) con 7 tag lunghi il contenitore si ferma a `155.5 px` di altezza e taglia a metà verticalmente il 5° chip (`overflow_px: 10.5`), mentre ogni etichetta viene troncata precocemente a `128 px` (`span[title]`) anche su Desktop (`820 px`).
  2. Rimuovendo il cap `128 px` con `overflow: visible` sulla colonna valori senza vincoli flex, nella sidebar stretta (`239 px`) i tag lunghi spingono l'icona `Clear all` e la freccia dropdown di `+26.6 px` fuori dal bordo destro del widget.
- **Causa radice:** Nel layout flex orizzontale di `[data-baseweb="select"] > div`, il primo figlio (colonna tag/valori) ha `min-width: auto` di default. Senza `min-width: 0` e `flex: 1 1 0%`, il figlio non si restringe sotto la larghezza intrinseca del testo dei tag e spinge fuori le icone laterali.
- **Regola operativa / Fix riutilizzabile:**
  - Consentire crescita verticale naturale su `[data-testid="stMultiSelect"] [data-baseweb="select"] > div` (`max-height: none !important; height: auto !important;`).
  - Sul primo figlio (`> div > div:first-child`) impostare sempre `min-width: 0 !important; flex: 1 1 0% !important; overflow: hidden !important; flex-wrap: wrap !important;`.
  - Su `[data-baseweb="tag"]` e `span[title]` usare `max-width: 100% !important; min-width: 0 !important;` con `overflow: hidden; text-overflow: ellipsis;` sullo `span[title]` cosi' i testi si leggono per intero su Desktop/Mobile e troncano solo al limite reale del contenitore in sidebar.
- **Verifica automatica collegata:** `INV-CONTAINMENT` e `INV-TRUNCATION` in `tests/visual_invariants.py` (`tests/e2e_visual_components.py`, checkpoint `rest_initial`, `focus_multiselect_many`, `sidebar_multiselect_focus`).
