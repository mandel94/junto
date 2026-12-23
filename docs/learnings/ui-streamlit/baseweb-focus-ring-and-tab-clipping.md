# Focus ring su widget BaseWeb e clipping nel tab-list

- **Contesto / Trigger:** Qualsiasi modifica a `:focus-visible`, bordi, padding o regole CSS in `ui/theme/css.py` che coinvolga `st.multiselect`, `st.selectbox`, `st.text_input`, `st.number_input`, `st.text_area` o `st.tabs`.
- **Sintomo osservato:** Con la regola globale `:focus-visible { outline: 2px solid var(--focus) !important; outline-offset: 2px; }`, navigando da tastiera (`Tab`):
  - Su `st.multiselect` e `st.selectbox` compare un rettangolo blu stretto (`18x28 px` o `2x20 px`) sopra le lettere del placeholder/testo o fluttuante accanto all'ultimo tag.
  - Su `st.text_input` e `st.text_area` l'outline viene completamente tagliato dal contenitore BaseWeb.
  - Su `st.tabs` l'outline viene tagliato su 3 lati da `[data-baseweb="tab-list"]`, lasciando solo una barra blu verticale sul lato destro.
- **Causa radice:** BaseWeb incapsula `<input role="combobox">`, `<input>` e `<textarea>` dentro wrapper con `overflow: hidden` (`[data-baseweb="select"]`, `[data-baseweb="base-input"]`). Analogamente `[data-baseweb="tab-list"]` ha `overflow: hidden` e `padding-top: 0`. L'outline sul figlio interno finisce quindi tagliato o disegnato sul box interno di digitazione anziché sul controllo visibile.
- **Regola operativa / Fix riutilizzabile:**
  1. Disattivare l'outline sui soli `<input>`/`<textarea>` interni a BaseWeb (`outline: none !important`) e spostare l'anello sul contenitore esterno tramite `:has(:focus-visible)`:
     `[data-baseweb="select"]:has(:focus-visible) > div`, `[data-baseweb="input"]:has(:focus-visible)`, `[data-baseweb="textarea"]:has(:focus-visible)`.
  2. Impostare `overflow: visible !important` sui wrapper esterni BaseWeb (`[data-baseweb="select"]`, `[data-baseweb="input"]`, `[data-baseweb="textarea"]`).
  3. Dare `padding: 4px 4px 2px 4px !important` a `[data-testid="stTabs"] [data-baseweb="tab-list"]` e `outline-offset: 1px !important; border-radius: var(--radius-sm)` su `[data-testid="stTab"]:focus-visible`.
- **Verifica automatica collegata:** `INV-FOCUS-RING` in `tests/visual_invariants.py`, eseguito da `tests/e2e_visual_components.py` su Desktop (`1280x800`) e Mobile (`390x844`).
