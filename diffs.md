diff --git a/.opencode/AGENTS.md b/.opencode/AGENTS.md
new file mode 100644
index 0000000..9df5e32
--- /dev/null
+++ b/.opencode/AGENTS.md
@@ -0,0 +1,147 @@
+# AGENTS.md — Junto
+
+> Operating instructions for coding agents (OpenCode) working on this repository.
+> Read this file once per session. Do not re-read it.
+
+---
+
+## 0. Prime directive: spend the fewest tokens that still solve the task
+
+Every rule below exists to reduce context size. When two approaches work, pick the one
+that loads less text. If you are unsure whether you need a file, you do not need it yet.
+
+---
+
+## 1. Project in one paragraph
+
+Junto is a self-hosted, single-user job search agent. It scrapes job listings (JobSpy),
+embeds them (`intfloat/multilingual-e5-base`), ranks them against a learned user profile
+(Rocchio first, LightGBM after 30 ratings), and shows a daily digest in a Streamlit UI.
+Stack: Python, Streamlit, PostgreSQL + pgvector, Ollama (qwen2.5), LightGBM, Docker on Windows.
+
+That paragraph is usually enough context. Load more only when the task requires it.
+
+---
+
+## 2. Repository map (use this instead of listing the tree)
+
+```
+config/settings.yaml        runtime parameters (digest size, epsilon, Rocchio weights)
+core/                       shared infrastructure (logging, db connection)
+db/schema.sql               full database schema
+ingestion/                  scraper.py, embedder.py, query_generator.py
+ranking/                    rocchio.py, scorer.py, selector.py, trainer.py
+onboarding/wizard.py        multi-step Streamlit onboarding
+ui/app.py                   Streamlit entry point
+ui/pages/                   digest.py, bookmarked.py, history.py, profile.py, stats.py
+ui/components/              reusable widgets (job_card.py, staged_loading.py)
+tools/gen_docs.py           AST + Ollama documentation generator
+docs/                       generated and hand written documentation
+```
+
+Do not run a recursive listing of the whole repo. Use this map, then open only what you need.
+
+---
+
+## 3. Lazy documentation loading
+
+The `docs/` tree is large. Never preload it. Load a page only when the task touches
+that area, and load one page at a time.
+
+| If the task touches | Read only |
+|---|---|
+| scraping, JobSpy, embeddings | `docs/modules/ingestion/<file>.md` |
+| scoring, Rocchio, LightGBM, digest selection | `docs/modules/ranking/<file>.md` |
+| onboarding wizard | `docs/modules/onboarding/wizard.md` |
+| Streamlit pages or components | `docs/modules/ui/<file>.md` |
+| database schema | `docs/architecture/database-schema.md` |
+| "why is it built this way" | `docs/decisions/` (single ADR, by number) |
+| branching, commits, tags | `GIT_WORKFLOW.md` §2 and §4 only |
+
+Never read `job_agent_spec.md` end to end. It is a long document with numbered sections.
+Quote the section number you need (for example §6a for scoring, §3 for the schema) and read
+that section alone.
+
+---
+
+## 4. How to read code
+
+1. Start with `grep` / search for the symbol, not with opening files.
+2. Open a file only after a search confirms the symbol is there.
+3. Prefer reading a line range over the whole file. Files above roughly 300 lines
+   should always be read by range.
+4. Never read `__pycache__/`, `site/`, `.venv/`, model caches, or any `*.pkl`.
+5. Do not re-read a file you already read in this session unless you edited it.
+6. Do not read test fixtures or sample data to "understand the shape". Ask instead.
+
+---
+
+## 5. How to edit code
+
+- Make surgical edits. Replace the smallest block that produces the correct result.
+- Never rewrite a whole file to change a few lines.
+- Never reformat, reorder imports, or "clean up" code you were not asked to touch.
+- Do not add comments explaining obvious code.
+- Do not print the full file back after editing. A short summary of the change is enough.
+
+---
+
+## 6. Project rules that are not negotiable
+
+- **English only in the repository.** Code, comments, docstrings, docs, commit messages,
+  README. Conversations may happen in another language, the repo stays in English.
+- **Lazy imports for heavy dependencies.** `sentence-transformers`, `torch`, `lightgbm`
+  must be imported inside function bodies, never at module top level. Top level imports
+  block Streamlit startup.
+- **Manual triggers, no automation.** No cron jobs, no git hooks, no schedulers.
+  User actions are buttons: "Refresh Jobs", "Retrain Model", docs regeneration.
+- **The local LLM never processes the full job set per session.** Batch LLM extraction
+  runs only inside the manual "Refresh Jobs" trigger.
+- **Do not reduce rating granularity.** The 1 to 5 Likert scale maps to a -1 to +1
+  spectrum that Rocchio needs. Binary interactions destroy the signal.
+- **Empty states must be explicit.** Every page must distinguish "no data at all" from
+  "all data already processed". Never let an unhandled exception produce a blank screen.
+- **`TODO.md` is manual.** Never write to it automatically. Propose changes, let the
+  human apply them.
+
+---
+
+## 7. Git conventions (short version)
+
+Branches: `feature/<scope>-<desc>`, `fix/<scope>-<desc>`, `chore/<desc>`, `db/<desc>`.
+Scopes: `db`, `ingestion`, `ranking`, `ui`, `onboarding`, `config`, `cron`.
+
+Commits: Conventional Commits, imperative mood, subject under 72 characters, no final period.
+
+```
+fix(ui): handle empty job table on digest page
+feat(ingestion): enable linkedin_fetch_description in scraper
+```
+
+Read `GIT_WORKFLOW.md` only if you need merge strategy or tagging rules.
+
+---
+
+## 8. Output discipline
+
+- Answer the question asked. Do not add unrequested analysis, alternatives, or roadmaps.
+- No preamble ("I will now examine..."), no recap of what you just did in detail.
+- Do not restate the plan before executing a small task. Just do it.
+- For a multi step task, state the plan once in at most five lines, then execute.
+- Do not paste large code blocks into the reply when the change is already in the file.
+- If a request is ambiguous, ask one short question instead of exploring several branches.
+
+---
+
+## 9. Stop conditions
+
+Stop and ask the human when:
+
+- The task would require reading more than roughly five files to understand.
+- The change touches the database schema.
+- The change alters the ranking pipeline behaviour (Rocchio weights, epsilon, LightGBM
+  promotion threshold).
+- A dependency needs to be added to `requirements.txt`.
+- You are about to refactor across more than two modules.
+
+Asking costs a few dozen tokens. Guessing wrong costs a full session.
diff --git a/docker-compose.yml b/docker-compose.yml
index f43962b..f9fd4a0 100644
--- a/docker-compose.yml
+++ b/docker-compose.yml
@@ -5,6 +5,7 @@
 services:
   postgres:
     image: pgvector/pgvector:pg16
+    restart: unless-stopped
     environment:
       POSTGRES_DB: junto
       POSTGRES_USER: junto
diff --git a/ranking/scorer.py b/ranking/scorer.py
index 5f5ff1d..67b795b 100644
--- a/ranking/scorer.py
+++ b/ranking/scorer.py
@@ -5,6 +5,7 @@ La funzione pubblica principale è get_scores(profile_id).
 import logging
 import pickle
 from datetime import date as date_type
+import streamlit as st
 
 import numpy as np
 import pandas as pd
@@ -28,6 +29,7 @@ SOURCE_MAP = {"linkedin": 0, "indeed": 1, "glassdoor": 2, "google": 3}
 
 # ─── funzione pubblica ────────────────────────────────────────────────────────
 
+@st.cache_data()
 def get_scores(profile_id: int) -> dict[int, float]:
     """
     Restituisce {job_id: score} per tutti i job non ancora valutati.
diff --git a/ui/app.py b/ui/app.py
index 6b4560a..dc11d2c 100644
--- a/ui/app.py
+++ b/ui/app.py
@@ -33,7 +33,7 @@ inject_theme_css()
 
 logger.info("Streamlit app started")
 
-
+@st.cache_data()
 def _has_profile() -> bool:
     try:
         from db.connection import get_connection
diff --git a/ui/pages/digest.py b/ui/pages/digest.py
index b915583..b57d3f5 100644
--- a/ui/pages/digest.py
+++ b/ui/pages/digest.py
@@ -36,6 +36,7 @@ logger = logging.getLogger(__name__)
 
 # ─── helpers DB ──────────────────────────────────────────────────────────────
 
+@st.cache_data()
 def _get_profile():
     conn = get_connection()
     with conn.cursor() as cur:
