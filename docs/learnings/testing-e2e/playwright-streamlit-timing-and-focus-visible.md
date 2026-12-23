# Timing di idratazione, :focus-visible e health-check locale su Playwright + Streamlit

- **Contesto / Trigger:** Scrittura o manutenzione di suite Playwright sincrone contro app Streamlit su Windows (`tests/e2e_visual_components.py`, `tests/e2e_demo_audit.py`, `tests/e2e_uat_audit.py`).
- **Sintomo osservato:**
  1. Attendere solo `st.title` prima di scansionare una pagina lunga produce controlli parziali (`30` elementi invece di `133`) e salta i checkpoint intermedi perche' i widget inferiori non sono ancora montati nel DOM.
  2. Chiamare `locator.focus()` da solo in Chromium non garantisce l'attivazione della pseudo-classe `:focus-visible`; inoltre `scroll_into_view_if_needed()` lascia l'elemento sul bordo inferiore del viewport causando falsi positivi di clipping contro `[data-testid="stAppViewContainer"]`.
  3. Chiamare `urllib.request.urlopen("http://127.0.0.1:8521/_stcore/health")` su reti Windows con proxy aziendale restituisce `HTTP 400 Bad Request`.
- **Causa radice:** Streamlit idrata i blocchi verticali in modo progressivo via WebSocket; Chromium attiva `:focus-visible` solo in modalita' tastiera; `[data-testid="stAppViewContainer"]` e' il guscio `100vh` con `overflow: hidden` che racchiude lo scroll di `stMain`; `urllib` eredita i proxy di sistema Windows anche per `127.0.0.1`.
- **Regola operativa / Fix riutilizzabile:**
  1. Attendere sempre un landmark in fondo alla pagina (es. `page.locator('[data-testid="stTabs"]').first.wait_for(state="visible")`) prima di avviare l'audit.
  2. Per testare `:focus-visible`: centrare l'elemento con `scrollIntoView({block: 'center'})`, poi `target.focus()` seguito da `Shift+Tab` e `Tab`; nell'audit di clipping del focus ring, fermare la risalita degli antenati prima di `stMain` / `stAppViewContainer` / `stApp`.
  3. Per ogni health-check locale su `127.0.0.1`, usare `urllib.request.build_opener(urllib.request.ProxyHandler({}))`.
- **Verifica automatica collegata:** `tests/e2e_visual_components.py` (30/30 checkpoint deterministici su Desktop e Mobile) e `tests/visual_invariants.py`.
