# Junto — Job Search Agent

Agente open source, single-user, zero-cost, self-hosted per la ricerca e il ranking personalizzato di offerte di lavoro.

**Versione 2.1 — Windows 10/11 con Docker Desktop**

## 🎯 Come funziona

1. **Onboarding** (una sola volta): rispondi a 4 blocchi di domande — il tuo profilo viene sintetizzato dall'LLM locale (Ollama) e convertito in un embedding semantico
2. **Refresh manuale**: premi il pulsante "🔄 Aggiorna job" quando vuoi; JobSpy scrapa LinkedIn, Indeed, Glassdoor in 2–3 minuti
3. **Daily Digest**: Streamlit ti mostra 20 job ordinati per rilevanza + 3 casuali per esplorazione; li valuti con 1–5 in < 10 minuti
4. **Feedback loop**: ogni rating aggiorna automaticamente il vettore-profilo (Rocchio); dopo 30 feedback puoi cliccare "Retrain Modello" per passare a LightGBM

## 🛠 Stack tecnico

| Layer | Tool | Note |
|---|---|---|
| **Scraping** | `python-jobspy` | LinkedIn + Indeed + Glassdoor |
| **LLM locale** | Ollama — Qwen 2.5 | Query generation + onboarding synthesis |
| **Embedding** | `sentence-transformers` — `intfloat/multilingual-e5-base` | 768 dimensioni, multilingue |
| **Vector DB** | PostgreSQL + pgvector | In **Docker Desktop** |
| **Ranking** | Rocchio → LightGBM | Upgrade automatico a ≥ 30 feedback |
| **UI** | Streamlit | Browser-based, localhost:8501 |
| **Infrastructure** | **Windows 10/11 local machine** | Min 8 GB RAM, 16 GB recommended |

## 🔄 Fasi del modello di ranking

| Fase | Condizione | Algoritmo |
|---|---|---|
| **Rocchio** | < 30 feedback | Cosine similarity su vettore profilo aggiornato dinamicamente |
| **LightGBM** | ≥ 30 feedback | Regressor su 7 feature (sim, title_sim, is_remote, salary, seniority, days, source) |

Passaggio automatico: se alleni LightGBM e supera il checkpoint precedente in NDCG@10, diventa attivo.

## 💡 Note d'architettura

- **Single-user by design**: nessuna autenticazione, schema semplificato
- **Docker per pgvector su Windows**: compilare pgvector da source su Windows richiede Visual Studio Build Tools. Docker elimina questo problema completamente
- **Volume persistente**: i dati sopravvivono a `docker compose down` — salvi finché non cancelli il volume con `docker volume rm junto_pgdata`
- **Trigger manuali**: non usiamo Task Scheduler. Pulsanti nell'UI sono più intuitivi e prevedibili per una single-user app
- **Soft refresh guard**: il sistema suggerisce di attendere 6 ore tra refresh per non hammering job boards
- **Epsilon-greedy obbligatorio**: 15% di job casuali nel digest previene overfitting sulla cold-start bias
- **LLM solo dove necessario**: non processa l'intero pool (troppo lento). Usato solo per: query generation, onboarding synthesis, opzionalmente reranking top-10
