# Knowledge Base — Junto

> Documento vivo (append-only): registra qui i **learnings**, le **insidie**
> e i **pattern riutilizzabili** incontrati lavorando su Junto. Ogni voce
> nuova va aggiunta in fondo alla sezione corrispondente con **data + autore
> + breve contesto**. Non cancellare: semmai marca come _stale_ se superato.

## Come aggiornare questa pagina

1. Aggiungi un'entry sotto la sezione pertinente (Learnings / Gotchas /
   Recipes / Librerie esterne).
2. Formato voce:
   ```
   ### YYYY-MM-DD — Titolo breve
   - **Autore:** @handle
   - **Contesto:** perché/importanza
   - **Learning:** cosa hai scoperto
   - **Riferimenti:** file:riga, link, issue
   ```
3. Se il learning influenza le decisioni architetturali → aggiungi anche
   un ADR in `docs/decisions/` e linkalo qui.
4. Committa con messaggio `docs(kb): <titolo>`.

Le convenzioni di stile Markdown seguono il resto del wiki (Material theme,
`pymdownx.superfences`, emoji via `:smile:`).

---

## Learnings

### 2026-07-20 — `facade` su PyPI non è la lib shadcn-ui
- **Autore:** @manuel.deluzi (sessione agente)
- **Contesto:** Volevamo una libreria "facade ispirata a shadcn/ui" per
  Streamlit. PyPI ospita `facade` 0.1.6 ma è un loader di moduli del 2016.
- **Learning:** La lib reale è `streamlit-shadcn-ui` (`import streamlit_shadcn_ui as ui`),
  autore Observed Observer, v0.1.19 (ott 2025), MIT. Comprende `card`,
  `badges`, `progress`, `button`, `tabs`, etc.
- **Riferimenti:** `requirements.txt`, `ui/components/job_card.py`

### 2026-07-20 — `ui.card` di shadcn-ui NON nida widget `st.*`
- **Contesto:** Volevamo usare `ui.card` come container della card job.
- **Learning:** `ui.card` è un custom component React statico: accetta
  `title/content/description` testuali, nonStanze Streamlit widgets
  nativi dentro il suo contesto. Per nidificare `st.markdown`,
  `st.button`, `st.columns` usare invece un `st.container` + classe CSS
  `.junto-card` (vedi `design_tokens.py`) mantenendo l'estetica del design
  system. `ui.badges` invece funziona standalone e va usato per il badge
  score e per le pill skill.
- **Riferimenti:** `ui/components/job_card.py`, `design_tokens.py`

### 2026-07-20 — Score non arriva alla card per default
- **Contesto:** `render_job_card` doveva mostrare il match score %.
- **Learning:** `ranking/selector.build_digest()` ritorna solo
  `list[int]` di job_id; `ui/pages/digest.py:_load_jobs` carica solo
  colonne della tabella `jobs` (no score). Per visualizzare il badge %
  si chiama una volta `ranking.scorer.get_scores(profile_id)`, si cachano
  in `st.session_state["digest_scores"]` e si arricchisce ogni job dict
  con `match_score` (F3 del piano). Modifica solo presentation layer:
  nessun file sotto `ranking/` toccato.
- **Riferimenti:** `ui/pages/digest.py`, `ranking/scorer.py:31`

### 2026-07-20 — Custom component keyboard bidirezionale
- **Contesto:** Aggiungere shortcut 1–5/S/R senza rompere gli handler
  esistenti (`pending_rating`, `pending_skip`, `pending_bookmark`).
- **Learning:** Streamlit non ha API native per keydown globale. Si usa
  `streamlit.components.v1.declare_component("junto_keyboard", path=...)`
  con un micro `index.html` che fa `window.Streamlit.setComponentValue(payload)`.
  Il listener va agganciato a `window.parent` (l'app Streamlit) perché il
  iframe del componente è invisibile e mai focalizzato. Debounce 400ms
  per evitare auto-repeat su long-press. Ignora `input/textarea` attivi
  per non catturare tasti durante l'onboarding.
- **Riferimenti:** `ui/components/keyboard_shortcuts.py`,
  `ui/components/keyboard_frontend/index.html`

### 2026-07-20 — `.streamlit/config.toml` non supporta font custom
- **Learning:** Il campo `font` della sezione `[theme]` accetta solo
  `{ sans serif, serif, monospace }` (enum nativo Streamlit). Per Inter
  e JetBrains Mono si caricano le webfont via `@import` Google Fonts
  nel `<style>` iniettato da `design_tokens.inject_theme_css()` e si
  applicano via `font-family` su `html, body, .stApp`.
- **Riferimenti:** `.streamlit/config.toml`, `design_tokens.py`

---

## Gotchas (insidie note)

| # | Sintomo | Causa | Fix |
|---|---------|-------|-----|
| G1 | `facade` installata ma nessun `Card`/`Badge` | Nome ambiguo su PyPI | Usa `streamlit-shadcn-ui`, non `facade` |
| G2 | `ui.badges` non cambia colore passando `variant="warning"` | shadcn-ui mappa `variant` -> classi Tailwind; i nomi validi sono quelli nella doc react | Verificare varianti: `primary`, `secondary`, `outline`, `destructive`; custom (`warning`, `muted`) vanno mappati via CSS override in `design_tokens.py` |
| G3 | Tastiera non funziona dentro `st.expander`/`st.text_area` | Il listener ignora `input/textarea` attivi | Attualmente by design; se serve, togli il guard in `index.html:isTyping()` |
| G4 | Badge score sempre "—" su history/bookmarked | `show_rating=False` e nessuno score cachato | By design (D1 del piano): il badge % si mostra solo nel Daily Digest |
| G5 | LightGBM score negativo o > 100 | Score raw non normalizzato | `_score_pct` in `job_card.py:64-78` fa clamp 0–100; se serve scala diversa, modificare lì |
| G6 | Tasti catturati anche da altri tab del browser | `window.parent.addEventListener` raggiunge solo l'iframe Streamlit | OK in single-tab; in debug multi-tab potrebbe doppio-trigger — `.400ms debounce` mitiga |
| G7 | `st.session_state["digest_scores"]` stale dopo retrain | Non invalidato al cambio model_phase | (TODO futuro) aggiungere invalidazione su `pending_rating` o bottone retrain |

---

## Recipes (snippet riutilizzabili)

### Iniettare design token a runtime
```python
from design_tokens import inject_theme_css
inject_theme_css()  # una volta, dopo st.set_page_config
```

### Scegliere colore badge in base allo score %
```python
from design_tokens import score_variant
variant = score_variant(85.0)  # -> "primary"  (verde)
variant = score_variant(65.0)  # -> "warning"  (arancio)
variant = score_variant(30.0)  # -> "muted"    (grigio)
```
Soglie configurabili in `design_tokens.SCORE_THRESHOLDS`.

### Aggiungere una nuova shortcut da tastiera
1. Modifica `ui/components/keyboard_frontend/index.html`: aggiungi un
   ramo `else if (code === "KeyX") payload = { type: "nuova" };`
2. In `ui/components/keyboard_shortcuts.py::attach` gestisci il nuovo
   `etype` scrivendo in `st.session_state["pending_<azione>"]`.
3. Il consumer (es. `digest.py`) legge `pending_<azione>` come già fa
   per rating/skip/bookmark.
4. Aggiorna la legenda nella riga 4 della card in `job_card.py`.

### Estrarre skill matchate (presentation-only)
```python
from ui.components.job_card import _extract_skills
matched = _extract_skills(job, profile_skills_list, k=3)
```
Matching case-insensitive su parole intere in `title + description`.

### Applicare il design system a una nuova pagina
1. In cima alla pagina (o nel `run()`) chiama `inject_theme_css()` se non
   è già in `ui/app.py`.
2. Usa `<div class="junto-card">...</div>` via `st.markdown(..., unsafe_allow_html=True)`
   per avvolgere il contenuto.
3. Per badge/pill/numeri usa `streamlit_shadcn_ui` alias `ui`.

---

## Librerie esterne (annotazioni operative)

### streamlit-shadcn-ui
- **Pkg:** `streamlit-shadcn-ui==0.1.19` (pin)
- **Import:** `import streamlit_shadcn_ui as ui`
- **Alias progetto:** `facade` (in `ui/components/job_card.py`)
- **Componenti usati:** `ui.badges(badge_list=[(text, variant)], key=...)`
- **Componenti NON usati (perché limitati):** `ui.card` (static React, non
  nidia `st.*`), `ui.progress` (usiamo `st.progress` nativo che si
  integra meglio con session_state)
- **Dipendenza trascinata:** `streamlit-extras>=1.6.0`
- **Path sorgente (per modifiche):** `site-packages/streamlit_shadcn_ui/`
  — il Python è editabile; il frontend React richiede build.

### Custom component `junto_keyboard`
- **Dichiarazione:** `streamlit.components.v1.declare_component("junto_keyboard", path=...)`
- **Frontend:** `ui/components/keyboard_frontend/index.html` (HTML+JS
  vanilla, nessun build step)
- **Bridge dato → Python:** `window.Streamlit.setComponentValue(payload)`
- **Limitazione cross-origin:** funziona solo same-origin (default Streamlit)
- **Rerun:** il setComponentValue triggera automaticamente un rerun;
  l'handler Python poi fa `st.rerun()` esplicito per coerenza.

---

## Open questions / TODO

- [ ] Invalidare `st.session_state["digest_scores"]` al cambio `model_phase`
- [ ] Test end-to-end shortcut con Streamlit 1.57+ custom component su browser
- [ ] Verificare variant badge custom (`warning`, `muted`) con tema Tailwind
  reale di shadcn-ui: se non rendono, mappare via `class_name` custom
- [ ] Considerare porting del design system ad altre pagine (history,
  bookmarked, profile, stats)
- [ ] Metric: misurare latenza `get_scores` + enrrichment su pool > 1000 job

---

## Cronologia aggiornamenti KB

| Data | Autore | Sezioni toccate |
|------|--------|-----------------|
| 2026-07-20 | @manuel.deluzi (+agente) | Creazione KB; Learnings 1–5, Gotchas G1–G7, Recipes, Libreria, Open Q |