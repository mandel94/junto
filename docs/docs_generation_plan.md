# Implementation Plan: Automated Module Documentation

> Adds MkDocs as the documentation site generator, plus an AST + Ollama pipeline
> (`tools/gen_docs.py`) that produces one atomic Markdown page per module.

---

## 1. Goal

Give Junto a documentation site that:
1. Is structured atomically, one page per module, always following the same template
2. Is generated from the actual code (AST extraction), not written by hand
3. Uses the local LLM already available (Ollama, qwen2.5) to turn extracted structure into readable prose
4. Is regenerated manually, on demand, consistent with Junto's "manual trigger" philosophy (no cron, no git hook)

---

## 2. Scope of this addition

```
docs/
├── index.md
├── architecture/
│   ├── overview.md
│   └── database-schema.md
├── modules/
│   ├── ingestion/
│   ├── ranking/
│   ├── onboarding/
│   └── ui/
├── decisions/
│   ├── 001-oracle-to-local-pivot.md
│   └── 002-docker-windows.md
└── workflow.md

tools/
└── gen_docs.py

mkdocs.yml
```

`tools/gen_docs.py` is the only new piece of application code. Everything else is Markdown content and MkDocs configuration.

---

## 3. Implementation phases

### Phase 1 — MkDocs skeleton
- Add `mkdocs-material` to `requirements.txt` (dev-only, could go in a separate `requirements-dev.txt`)
- Create `mkdocs.yml` at repo root: site name, Material theme, nav structure mirroring `docs/`
- Create `docs/index.md` with the project overview (can reuse content from `README.md`)
- Verify locally with `mkdocs serve`

### Phase 2 — Static architecture pages
- `docs/architecture/overview.md`: high-level diagram + key decisions (single-user design, Rocchio to LightGBM progression, epsilon-greedy exploration)
- `docs/architecture/database-schema.md`: derived from `db/schema.sql`, written by hand (schema doesn't change often, low value in automating this one)
- `docs/decisions/001-oracle-to-local-pivot.md` and `002-docker-windows.md`: short ADRs capturing the infrastructure pivots already made
- `docs/workflow.md`: thin wrapper linking to `GIT_WORKFLOW.md`

### Phase 3 — `tools/gen_docs.py` (the skeleton already drafted)
- Finalize AST extraction (currently covers imports, classes, top-level functions, docstrings; methods inside classes could be added later)
- Finalize the Ollama call (`/api/generate`, non-streaming, `qwen2.5`)
- Add basic error handling around the Ollama request (connection refused if Ollama isn't running)
- Add a `--scope` flag to regenerate a whole scope (e.g. `ranking`) at once, not just one file or everything

### Phase 4 — First generation pass
- Run `python tools/gen_docs.py --dry-run` first, read the prompts, sanity-check them
- Run `python tools/gen_docs.py` for real, review the generated pages by hand
- Fix the template or the prompt if output quality is inconsistent across modules
- Commit the generated `docs/modules/**` pages as a first snapshot

### Phase 5 — Wire into MkDocs nav
- Update `mkdocs.yml` nav to include all generated `docs/modules/**` pages
- Confirm `mkdocs serve` renders everything, including Mermaid diagrams if any are added later

---

## 4. Git strategy

Following the conventions in `GIT_WORKFLOW.md`, this is docs + tooling work, not a spec-numbered implementation phase, so it does not get a `milestone/*` tag. It uses the `chore` scope.

### Branch
```
git checkout develop
git pull origin develop
git checkout -b chore/docs-mkdocs-gen
```

One branch for the whole addition is fine here: it's a single logical unit of work (documentation tooling), even though it spans several phases above. If Phase 3 (`gen_docs.py`) turns out to be substantial enough to iterate on separately, split it out into its own branch:

```
git checkout -b feature/tools-gen-docs
```

using `feature/` instead of `chore/`, since `gen_docs.py` is application code with its own logic to test, not just config or docs.

### Commits
Keep commits atomic, one per phase, following Conventional Commits:

```
chore(docs): add MkDocs skeleton with Material theme

chore(docs): add architecture overview and database schema pages

chore(docs): add ADRs for Oracle-to-local and Docker/Windows pivots

feat(tools): add gen_docs.py, AST extraction and Ollama prompt pipeline

docs(modules): first generated pass over ingestion, ranking, onboarding, ui

chore(docs): wire generated module pages into mkdocs.yml nav
```

### Merge
- Squash merge into `develop`, per the standard rule for `feature/*` and `chore/*` branches:
```
git checkout develop
git merge --squash chore/docs-mkdocs-gen
git commit -m "chore(docs): MkDocs site with AST+Ollama generated module pages"
git branch -d chore/docs-mkdocs-gen
```
- No `milestone/*` tag needed on `develop` → `main` promotion for this specific merge, unless you want to mark it as a standalone reference point (optional: `docs/mkdocs-baseline`)

### `.gitignore` addition
MkDocs' build output (`site/`) should never be committed:
```
site/
```
Add this line to the existing `.gitignore` alongside the current entries.

---

## 5. Open questions to settle before Phase 3

- Should `gen_docs.py` also document methods inside classes, or only top-level functions and module-level classes (current skeleton stops at class name, no method extraction)?
- Should regeneration overwrite existing pages unconditionally, or diff against the previous version and only overwrite on explicit `--force`, to avoid losing manual edits to a generated page?
- Where does `mkdocs-material` go: main `requirements.txt` or a separate dev-only requirements file? Given Junto has no CI/deploy pipeline consuming `requirements.txt` in production, a single file is probably simpler, but worth deciding explicitly rather than defaulting.
