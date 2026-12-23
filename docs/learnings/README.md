# Learnings - Base di Conoscenza Incrementale di Junto

Questa cartella raccoglie **apprendimenti operativi riutilizzabili** emersi durante lo sviluppo, il debug e i test su Junto.
Non è un diario di sessione (quello vive in `PROGRESS.md`): contiene solo pattern tecnici verificati che prevengono il ripetersi di bug, falsi positivi o regressioni.

---

## Tassonomia delle Cartelle

| Cartella | Ambito / Trigger |
|---|---|
| `ui-streamlit/` | Peculiarità DOM/BaseWeb di Streamlit, CSS, tema *Light Frosted Glass*, focus ring, WCAG, responsive |
| `testing-e2e/` | Selettori Playwright, timing dei rerun Streamlit, gestione sidebar mobile, falsi positivi/negativi nelle suite |
| `ranking-ml/` | Embedding `e5-base`, Rocchio, LightGBM, filtri, scoring, selezione digest |
| `ingestion-db/` | Scraping JobSpy, enrichment Ollama, PostgreSQL/`pgvector`, profili, demo snapshot |
| `deploy-infra/` | Modal, Docker, env offline (`HF_HUB_OFFLINE`), CI/CD, Windows venv |

---

## Regole di Lettura e Scrittura (Economie di Apprendimento)

1. **Lettura mirata (Pre-Task):** prima di modificare il codice, leggi solo la cartella `docs/learnings/<categoria>/` pertinente ai file che stai toccando (vedi tabella di routing in `AGENTS.md`). Non caricare cartelle irrilevanti.
2. **Scrittura condizionale (Post-Task):** scrivi o aggiorna una voce **solo se** è emerso un apprendimento non ovvio e riutilizzabile (bug reale di libreria/framework, peculiarità DOM/Playwright, falso positivo risolto, regola che migliora la riproducibilità).
3. **Anti-duplicazione e consolidamento:** prima di creare un nuovo file, verifica se esiste già una voce sullo stesso tema nella categoria. Se sì, **aggiorna e raffina la voce esistente** anziché aggiungerne un'altra.
4. **Stile:** italiano conciso e operativo, zero em dash, nessun log cronologico di sessione.

---

## Formato Compatto Obbligatorio

Ogni voce in `docs/learnings/<categoria>/<slug>.md` deve seguire questo schema a 5 campi (massimo ~30-45 righe per voce):

```markdown
# <Titolo sintetico del pattern>

- **Contesto / Trigger:** Quando e su quali file/componenti si applica.
- **Sintomo osservato:** Cosa succedeva visivamente o nei test.
- **Causa radice:** Perché succede (meccanismo tecnico reale).
- **Regola operativa / Fix riutilizzabile:** Cosa fare o evitare nelle modifiche future (con snippet/selettore minimo se utile).
- **Verifica automatica collegata:** Test unitario, suite E2E o invariante (`INV-*`) che previene la regressione.
```
