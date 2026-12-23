# Selettori card Streamlit 1.58, testo bottoni primari e gradienti WCAG

- **Contesto / Trigger:** Styling CSS di card `st.container(border=True)`, bottoni primari `[data-testid="stBaseButton-primary"]`, expander `[data-testid="stExpander"]` e badge/avatar con `linear-gradient(...)` in `ui/themes/*/overrides.css` su Streamlit 1.58+.
- **Sintomo osservato:**
  1. Le regole su `[data-testid="stVerticalBlockBorderWrapper"] > div` non venivano applicate alle card `st.container(border=True)` in Streamlit 1.58, lasciando il bordo grigio standard al posto della superficie vetro (`rgba(255, 255, 255, 0.68)`, `blur(16px)`, `radius: 16px`).
  2. Impostando `[data-testid="stMarkdownContainer"] p { color: var(--text-primary); }`, il testo dentro i bottoni primari blu diventava scuro (`#0F172A` su `#2563EB`, contrasto `3.45:1 < 4.5:1`).
  3. Un badge con `background: linear-gradient(...)` senza `background-color` restituiva `rgba(0,0,0,0)` a `getComputedStyle().backgroundColor`, facendo fallire `INV-WCAG-CONTRAST` (`1.05:1`).
  4. Impostare `overflow: hidden` su `[data-testid="stExpander"] details` tagliava il focus ring `:focus-visible` di `summary` (`INV-FOCUS-RING`).
- **Causa radice:** Streamlit 1.58 ha rimosso `stVerticalBlockBorderWrapper` dai container con bordo rendendoli con classi Emotion hashate; le label dei bottoni sono renderizzate dentro `[data-testid="stMarkdownContainer"] p`; la shorthand `background: linear-gradient(...)` azzera `background-color` a `transparent`; `details` con `overflow: hidden` clippa l'outline del figlio `summary`.
- **Regola operativa / Fix riutilizzabile:**
  1. Assegnare sempre una key semantica ai container card (`st.container(border=True, key="ag_card_...")`) e applicare lo stile glass a `[class*="st-key-ag_card_"]`.
  2. Dichiarare sempre `[data-testid="stBaseButton-primary"]:not(:disabled) *, [data-testid="stBaseButton-primary"]:not(:disabled) p { color: var(--text-inverse) !important; }`.
  3. Per badge/avatar con gradiente, usare sempre la coppia `background-color: var(--brand-primary); background-image: var(--ag-badge-top-bg);` anziché la shorthand `background`.
  4. Mantenere `overflow: visible !important` su `[data-testid="stExpander"] details` e applicare `border-radius` direttamente su `summary`.
- **Verifica automatica collegata:** `tests/e2e_visual_components.py` (`INV-WCAG-CONTRAST`, `INV-FOCUS-RING`) e `tests/e2e_visual_tokens.py` (33/33 check `tokens.json == getComputedStyle()`).
