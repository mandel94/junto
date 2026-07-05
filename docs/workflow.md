# Workflow

This document describes the day-to-day development and deployment workflow for Junto.

## Branching Strategy

Junto follows a modified Git Flow with two main branches:

- **`develop`** — Integration branch; all PRs merge here via squash
- **`main`** — Production release; only receives squash merges from `develop` with a milestone tag

### Branch Types

| Type | Prefix | Scope | Example |
|---|---|---|---|
| **Feature** | `feature/` | New user-facing functionality | `feature/export-csv` |
| **Chore** | `chore/` | Docs, config, tooling, no business logic | `chore/docs-mkdocs` |
| **Bug** | `bug/` | Fix for user-facing issue | `bug/rank-tie-breaker` |

### Branch Lifecycle

1. Create from `develop`:
   ```bash
   git checkout develop
   git pull origin develop
   git checkout -b feature/my-feature
   ```

2. Commit as you work (see **Commit Convention** below)

3. Push and create PR:
   ```bash
   git push origin feature/my-feature
   ```

4. Code review + merge:
   ```bash
   git checkout develop
   git merge --squash feature/my-feature
   git commit -m "feat: descriptive message"
   git push origin develop
   git branch -d feature/my-feature
   ```

5. Tag release on `main` (only for features and major fixes):
   ```bash
   git checkout main
   git merge --squash develop -m "chore(release): v2.2"
   git tag milestone/v2.2-rangking-lightgbm
   git push origin main --tags
   ```

## Commit Convention

Use [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <subject>

<body (optional)>
```

### Types

- **feat** — New feature
- **fix** — Bug fix
- **docs** — Documentation changes
- **chore** — Build, config, tooling (no code changes)
- **refactor** — Code restructuring (same behavior)
- **perf** — Performance improvement
- **test** — Test-related (not yet in use)

### Scopes

- `docs` — Documentation files
- `ranking` — Ranking logic (Rocchio, LightGBM)
- `ingestion` — Scraping and embedding
- `onboarding` — Onboarding wizard
- `ui` — Streamlit UI
- `db` — Database schema or connection
- `tools` — Tools in `/tools` directory
- `config` — Configuration files

### Examples

```
feat(ranking): add LightGBM regression phase

Adds automatic phase switch from Rocchio to LightGBM at 30 feedback.
Checkpoint is validated against NDCG@10 baseline.

Closes #42

---

fix(ingestion): handle LinkedIn rate limit gracefully

If rate limit is hit, log warning and skip that query.
No crash or data loss.

---

chore(docs): add architecture overview page
```

## Tagging & Releases

### Milestone Tags (for `main` branch)

Format: `milestone/<description>` (no version number)

Examples:
- `milestone/v2.2-ranking-lightgbm`
- `milestone/v2.1-docker-windows`
- `milestone/v1.0-initial`

**When:** Only for significant features or phases. Chores and docs don't get tags unless they're major.

## Code Review Checklist

Before merging, ensure:

- [ ] Commits are atomic and follow Conventional Commits
- [ ] Functionality works locally
- [ ] No secrets or `.env` files committed
- [ ] Database migrations (if any) documented in `db/schema.sql`
- [ ] New config params documented in `config/settings.yaml`
- [ ] New modules include docstrings
- [ ] Tests pass (if applicable)

## Deployment

Junto is a **self-hosted single-user application** — no automated CI/CD pipeline.

### User Deployment

1. User clones `main` branch
2. User runs `python -m venv .venv && pip install -r requirements.txt`
3. User configures `.env` from `.env.example`
4. User runs `docker compose up -d && streamlit run ui/app.py`

### Developer Deployment

Same as above, but from `develop` branch for testing new features.

## Schema Migrations

When modifying `db/schema.sql`:

1. Edit `db/schema.sql` with the new table/column/index
2. Document the change in the migration comment
3. Users must manually apply: `docker exec junto-postgres-1 psql -U junto -d junto < db/schema.sql`
4. Add a note in README or commit message describing the migration

**Example migration:**

```sql
-- Migration: Add session_date column to ranking_sessions (v2.2)
ALTER TABLE ranking_sessions ADD COLUMN session_date DATE DEFAULT CURRENT_DATE;
```

## Config Parameter Changes

When adding a new tuning parameter:

1. Add to `config/settings.yaml` with a default value
2. Document in the architecture or README
3. Update `config/settings.yaml` comment block
4. Users pick up changes automatically on next cron run or app restart

Example:
```yaml
# In settings.yaml
new_parameter: 0.5  # <- Add here with comment

# In code
config = yaml.safe_load(open('config/settings.yaml'))
value = config['new_parameter']
```

## Testing & QA

Currently, Junto has no automated test suite. Testing is:

- **Manual UI testing** — Click through features in Streamlit
- **Ad-hoc validation** — Run cron scripts manually, inspect DB
- **Code review** — Peer review ensures logic is sound

Future: Consider pytest for `ranking/` and `ingestion/` modules.

## CI/CD (Not Implemented)

A future CI/CD pipeline could:

1. Lint Python code (`pylint`, `black`)
2. Run type checks (`mypy`)
3. Run tests (`pytest`)
4. Build Docker image
5. Push to Docker Hub

Currently, all these are manual (or skipped).

## Troubleshooting Common Issues

### "Connection refused" during merge
- Ensure `docker compose up -d` is running before testing locally

### "ModuleNotFoundError" after git pull
- Run `pip install -r requirements.txt` again (dependencies may have changed)

### "pgvector extension not found"
- Run `docker exec junto-postgres-1 psql -U junto -d junto -c "CREATE EXTENSION IF NOT EXISTS vector;"`

### PR merge conflicts
- Rebase against latest `develop`: `git rebase origin/develop`

## Useful Commands

```bash
# See recent commits
git log --oneline -10

# Squash & merge a feature branch
git merge --squash feature/my-feature

# Rebase interactive to clean up commits before PR
git rebase -i develop

# Tag a release
git tag -a milestone/v2.2-feature-name -m "Release v2.2: Feature description"
git push origin main --tags
```

