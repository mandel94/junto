# Metodologia di Verifica delle Invarianti Visive sul DOM

Questo documento definisce il protocollo operativo e riproducibile usato su **Junto** per intercettare automaticamente difetti grafici e di accessibilità sui widget Streamlit (in particolare `st.multiselect`, `st.selectbox`, `st.text_input`, `st.text_area`, `st.number_input`, `st.button`, `st.expander`, `st.tabs`, `st.progress`) prima del rilascio.

È parte integrante della Quality Gate descritta in [UI_GUIDELINES.md](../guidelines/UI_GUIDELINES.md).

---

## 1. Perché Invarianti DOM invece di Screenshot Diff

Il confronto pixel-to-pixel (screenshot diff) ha tre limiti strutturali nelle app Streamlit data-driven:

1. **Richiede una baseline già perfetta:** se un difetto (es. un focus ring tagliato o un chip che sporge dal bordo) è presente fin dall'inizio, lo screenshot diff lo "congela" come stato atteso anziché segnalarlo.
2. **Fragilità ai dati dinamici:** date relative, conteggi, nomi di annunci campionati in esplorazione e antialiasing dei font producono falsi positivi continui tra macchine o run diversi.
3. **Bassa diagnosi:** una differenza di pixel dice *dove* qualcosa è cambiato, non *quale proprietà grafica* è stata violata.

Le **invarianti geometriche sul DOM renderizzato** (`Element.getBoundingClientRect()` + `window.getComputedStyle()`) ribaltano l'approccio:

- Codificano **aspettative universali di qualità visiva** (contenimento, integrità del focus, assenza di sovrapposizioni, leggibilità, allineamento) valide indipendentemente dai dati mostrati.
- Trovano difetti reali anche al **primo run**, senza alcuna immagine baseline.
- Restituiscono coordinate esatte in pixel, selettore CSS, stato del viewport e uno screenshot ritagliato della sola anomalia per accelerare la diagnosi.

---

## 2. Architettura a 2 Livelli (Anti-Esplosione Combinatoria)

Testare ogni combinazione di *(pagina x stato widget x interazione x viewport)* produrrebbe una matrice esponenziale, lenta e fragile. Il sistema disaccoppia la verifica in due livelli complementari basati sullo stesso motore condiviso (`tests/visual_invariants.py`).

### Livello 1: Verifica Esaustiva a Livello di Componente

- **Harness isolato:** `tests/fixtures/component_catalog_app.py` è un'app Streamlit dedicata (non esposta nella navigazione dell'app reale `ui/app.py`) che inietta il tema reale di Junto (`ui/theme/css.py` + `ui/theme/tokens.py`, tema `frosted_glass`) e renderizza una singola istanza controllata per ogni tipologia di widget negli stati critici:
  - `st.multiselect`: vuoto, 1 tag, 6+ tag lunghi con wrapping multi-riga, dentro sidebar stretta, dentro colonne affiancate (`st.columns`).
  - `st.selectbox`: stato a riposo e dropdown aperto.
  - `st.text_input` e `st.number_input`: vuoto, compilato, valore lungo, affiancati su riga.
  - `st.text_area`: vuoto e multi-riga.
  - `st.button`: primario, secondario, riga di bottoni affiancati, etichetta lunga.
  - `st.expander`: chiuso e aperto con widget interni.
  - `st.tabs`: 3 tab con form e multiselect interni (come `ui/pages/settings.py`).
  - `st.progress`: dentro `.st-key-digest_progress_box` e standalone.
- **Suite dedicata:** `tests/e2e_visual_components.py` avvia il catalogo su porta dedicata (`8521`), attraversa gli stati reali di interazione (riposo, `:hover`, `:focus-visible` attivato da tastiera con `Tab`, apertura dropdown, espansione expander, cambio tab, sidebar aperta) su **Desktop (`1280x800`)** e **Mobile (`390x844`)**, eseguendo `audit_visual_invariants()` ad ogni checkpoint.

### Livello 2: Sensori Passivi a Livello di Applicazione

- Le stesse invarianti di `tests/visual_invariants.py` sono agganciate come **sensori passivi** ai checkpoint di pagina già visitati dalle suite E2E applicative:
  - `tests/e2e_demo_audit.py` (`JUNTO_DEMO_MODE=1`): Profile Gate, Wizard, Digest, Profilo, Impostazioni (tab Filtri con multiselect e Dati del profilo), Salvati, Storico, Statistiche su Desktop e Mobile.
  - `tests/e2e_uat_audit.py` (produzione locale): Gate, Digest, Salvati, Storico, Impostazioni, Statistiche, Wizard.
- Scopo: intercettare anomalie che emergono solo dal **contesto applicativo reale** (sidebar stretta con brand/box demo, colonne annidate, form multi-widget, wrapping mobile) con overhead quasi nullo e senza rompere i flussi funzionali.

---

## 3. Catalogo delle Invarianti Geometriche

Tutte le misure geometriche applicano una tolleranza esplicita di sub-pixel rendering (**`±2.0 px`** di default, `±1.5 px` per collisioni interne) per evitare falsi positivi da arrotondamenti DPR/font.

| Rule ID | Nome | Severità | Controllo eseguito sul DOM | Soglia / Tolleranza | Esclusioni anti-falsi positivi |
|---|---|---|---|---|---|
| `INV-CONTAINMENT` | Contenimento interno | `critical` | Figli visibili di `[data-baseweb="select"]`, `[data-baseweb="input"]`, `[data-baseweb="textarea"]`, `[data-baseweb="tag"]`, bottoni e tab devono rientrare nel bounding box del contenitore padre. | Tolleranza `2.0 px` su tutti e 4 i lati (`left`, `top`, `right`, `bottom`). | Elementi `sr-only`, `aria-hidden`, invisibili, `width/height <= 1 px`, contenitori con `overflow-x: auto/scroll` intenzionale, popover/menu portaled fuori flusso. |
| `INV-FOCUS-RING` | Integrità del Focus Ring | `critical` | Sull'elemento attivo (`document.activeElement`) o con `:focus-visible`: verifica che `outline` o `box-shadow` non venga tagliato da un antenato con `overflow: hidden/clip` (distanza dal bordo antenato >= larghezza outline + offset) e che un `outline` interno (`outline-offset < 0`) o un `input` combobox interno a BaseWeb non compenetri il testo/tag adiacente o il bordo del contenitore. | Spazio libero minimo `>= max(2 px, outlineWidth + max(0, outlineOffset))` verso antenati che tagliano; nessun `outline` visibile su `input[role="combobox"]` interno a `[data-baseweb="select"]` che tagli il contenitore o si sovrapponga ai tag. | Elementi non focalizzabili (`body`, `html`), anelli resi tramite `box-shadow: inset` (che non escono dal box). |
| `INV-NO-OVERLAP` | Assenza di sovrapposizioni tra fratelli | `critical` | Verifica che elementi interattivi adiacenti nella stessa riga, chip `[data-baseweb="tag"]` tra loro, testo del tag e pulsante di chiusura (`svg` / `[role="presentation"]` / `button`) dentro lo stesso tag, e controlli interni di select/input (testo/valore vs icone clear/dropdown) non si intersechino. | Intersezione `dx > 2.0 px` e `dy > 2.0 px` (area di collisione reale). | Elementi `position: fixed/sticky` o dropdown aperti sopra la pagina (`[data-baseweb="popover"]`, `[role="listbox"]`), overlay decorativi `pointer-events: none`. |
| `INV-TRUNCATION` | Troncamento involontario | `critical` / `warning` | Su bottoni, tab, label di widget, badge `.junto-badge` / `.junto-chip` e testo di `[data-baseweb="tag"]`: controlla se `scrollWidth > clientWidth + 2` o `scrollHeight > clientHeight + 3` in presenza di `overflow: hidden` senza scroll intenzionale. Per tag molto lunghi con ellissi esplicita (`text-overflow: ellipsis`) su mobile strettissimo segnala solo `warning` se il testo visibile è troncato; su bottoni/tab/label/icon-buttons è `critical`. | Tolleranza `2.0 px` orizzontale, `3.0 px` verticale. | Input editabili (`<input>`, `<textarea>`), elementi con `overflow-x: auto/scroll`, span di misura nascosti BaseWeb. |
| `INV-WCAG-CONTRAST` | Contrasto WCAG 2.1 AA | `critical` | Calcola il contrasto composito effettivo (alpha blending su sfondo reale) di testi in widget interattivi (`[data-baseweb="tag"]`, bottoni, tab, input/select/placeholder visibili, caption, badge, titoli). | `>= 4.5:1` testo normale; `>= 3.0:1` testo grande (`>= 24 px` o `>= 18.66 px` bold) e bordi/indicatori attivi. | Elementi disabilitati (`disabled`, `aria-disabled="true"`), elementi invisibili o vuoti. |
| `INV-ROW-ALIGNMENT` | Coerenza di allineamento su riga | `warning` | Controlla gruppi di controlli affiancati nella stessa riga (es. `st.columns` con bottoni o input affiancati con stessa etichetta/altezza attesa): verifica che i controlli dello stesso tipo abbiano altezza coerente e allineamento verticale regolare. | Differenza altezza `> 6 px` tra bottoni o input dello stesso tipo nella stessa riga (`stHorizontalBlock`). | Colonne con contenuti eterogenei (es. testo multi-riga + pulsante) o wrapping su mobile (`width <= 500 px`). |
| `INV-PAGE-OVERFLOW` | Zero overflow orizzontale di pagina | `critical` | Verifica `document.documentElement.scrollWidth <= window.innerWidth + 1` su ogni stato e viewport (`1280x800` e `390x844`). | Tolleranza `1.0 px`. | Nessuna (sempre attivo). |

---

## 4. Comandi di Esecuzione

### Livello 1: Catalogo Componenti Isolato

Avvia automaticamente `tests/fixtures/component_catalog_app.py` su porta `8521`, esegue tutti gli stati su Desktop e Mobile e salva report + screenshot delle sole anomalie:

```powershell
.junto_venv\Scripts\python.exe tests/e2e_visual_components.py
```

Opzioni utili:

- `--port 8521`: porta locale dedicata (default `8521`).
- `--url http://localhost:8521`: collega la suite a un'istanza del catalogo già avviata.
- `--out artifacts/visual/component_audit.json`: percorso del report JSON.

### Livello 2: Sensori Passivi nelle Suite E2E Applicative

Modalità Demo (`JUNTO_DEMO_MODE=1`, senza DB né Ollama):

```powershell
# Terminale 1: avvia app in modalità demo
$env:JUNTO_DEMO_MODE='1'; .junto_venv\Scripts\python.exe -m streamlit run ui/app.py --server.port 8520

# Terminale 2: esegui audit demo con sensori visivi passivi integrati
.junto_venv\Scripts\python.exe tests/e2e_demo_audit.py
```

Aggiungere `--strict-visual` per trasformare anche eventuali violazioni critiche dei sensori passivi in codice di uscita non-zero (di default sono tracciate in `visual_invariants` nel JSON senza interrompere i flussi funzionali).

---

## 5. Formato Report e Criteri PASS / FAIL

### Struttura del report JSON (`artifacts/visual/component_audit.json`)

```json
{
  "target_url": "http://127.0.0.1:8521",
  "viewports": ["1280x800", "390x844"],
  "checkpoints_total": 24,
  "anomalies_total": 0,
  "critical_count": 0,
  "warning_count": 0,
  "status": "PASS",
  "checkpoints": [
    {
      "context": "desktop_1280x800/multiselect_many_focus",
      "viewport": "1280x800",
      "elements_checked": 42,
      "critical_count": 0,
      "warning_count": 0,
      "anomalies": []
    }
  ]
}
```

Ogni singola anomalia segue lo schema standard restituito da `tests/visual_invariants.py`:

```json
{
  "rule_id": "INV-FOCUS-RING",
  "severity": "critical",
  "selector": "[data-testid=\"stMultiSelect\"] [data-baseweb=\"select\"]",
  "element_text": "Nord Italia, Centro Italia",
  "viewport": "1280x800",
  "context": "desktop_1280x800/multiselect_many_focus",
  "details_px": {
    "message": "Focus ring tagliato dall'antenato con overflow:hidden",
    "clip_side": "top",
    "available_px": 0.0,
    "required_px": 4.0
  },
  "screenshot_path": "artifacts/visual/INV-FOCUS-RING_desktop_1280x800_multiselect_many_focus_0.png"
}
```

### Criteri PASS / FAIL

- **PASS:** `critical_count == 0` su tutti i checkpoint Desktop (`1280x800`) e Mobile (`390x844`). Eventuali `warning` vengono riportati nel JSON per revisione ma non bloccano il rilascio.
- **FAIL:** `critical_count > 0`. Ogni anomalia critica produce uno screenshot ritagliato (con margine contestuale di `24 px`) in `artifacts/visual/` per consentire la correzione mirata in `ui/theme/css.py` o `ui/theme/tokens.py`, seguita da nuovo run fino a `critical_count == 0`.
