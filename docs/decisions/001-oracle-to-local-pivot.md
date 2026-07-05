# ADR 001: Oracle → Local LLM Pivot

**Date:** 2026-01-15  
**Status:** Accepted  
**Context:** Original design used OpenAI API (cloud-based LLM).  
**Decision:** Switch to Ollama + local Qwen 2.5 for all LLM tasks.

## Motivation

1. **Cost** — Zero API fees; avoid per-token charges at scale
2. **Privacy** — User profile, job descriptions, and feedback never leave the machine
3. **Latency** — LLM runs on local hardware; no network round-trip
4. **Offline capability** — Works without internet (after model download)
5. **Single-user design** — A local LLM is simpler than multi-tenant cloud auth

## Implications

- **Hardware requirement** — 8+ GB RAM needed; Ollama + sentence-transformers + PostgreSQL run in parallel
- **Startup latency** — First inference with Qwen 2.5 is ~3–5 seconds; subsequent calls are <1s (Ollama caches)
- **Model choice** — Qwen 2.5 chosen for speed and quality; no fine-tuning (uses base model)
- **No model updates** — If Ollama model is updated globally, users must manually `ollama pull qwen2.5`

## Trade-offs

| Aspect | Local Ollama | Cloud API (OpenAI) |
|---|---|---|
| **Cost** | Free | $0.002/1K tokens |
| **Privacy** | 100% local | Sent to OpenAI |
| **Latency** | 1–5s (cached) | 500ms–2s (network) |
| **Reliability** | Requires local service | Always available |
| **Model quality** | Qwen 2.5 (good, not best) | GPT-4 (best) |

## Status

✅ Implemented. All query generation, onboarding synthesis use Ollama. No cloud API dependency.

---

# ADR 002: Docker on Windows for pgvector

**Date:** 2026-01-15  
**Status:** Accepted  
**Context:** Original design assumed Linux VM or native PostgreSQL on Linux; pgvector is hard to compile on Windows.  
**Decision:** Use Docker Desktop (WSL2) to run PostgreSQL + pgvector container on Windows.

## Motivation

1. **Zero build tools** — No Visual Studio C++ compiler needed on Windows
2. **Reproducibility** — Docker Compose ensures same PostgreSQL + pgvector version across dev/user machines
3. **Persistence** — Docker volume (`junto_pgdata`) survives container restarts
4. **Multi-tenant ready** — Could scale to multiple users later (though single-user now)
5. **Standard practice** — Docker is the modern way to containerize databases

## Implications

- **Docker Desktop required** — WSL2 must be enabled (automatic installer on Windows 10/11)
- **Resource overhead** — Docker + WSL2 uses ~2–4 GB RAM baseline
- **No native SQL tools** — Must use `psql` via `docker exec` or install DBeaver separately
- **Windows PATH issues** — Bash scripts must account for Windows paths (currently all bash)

## Trade-offs

| Aspect | Docker + WSL2 | Native PostgreSQL on Windows |
|---|---|---|
| **Setup** | ~5 min (Docker install) | ~10 min + build tools |
| **pgvector** | Works out-of-box | Requires Visual Studio Build Tools |
| **Disk space** | ~8 GB (Docker image) | ~200 MB |
| **Resource usage** | Higher (VirtualBox/WSL2) | Lower |
| **Portability** | Identical on all Windows machines | OS-specific |

## Status

✅ Implemented. `docker-compose.yml` is the single source of truth for PostgreSQL setup.

---

# ADR 003: Epsilon-Greedy Exploration

**Date:** 2026-01-15  
**Status:** Accepted  
**Context:** Ranking could be exploited by overfitting to user's first few ratings (cold-start bias).  
**Decision:** Daily digest includes 85% top-ranked jobs + 15% random jobs.

## Motivation

1. **Prevents local optima** — Randomness breaks feedback loops caused by user's initial biases
2. **Discovers surprise matches** — Random jobs may be better than expected
3. **Balances exploration/exploitation** — Classic RL principle; 15/85 split is empirically balanced
4. **Statistically principled** — ε-greedy is standard in bandit algorithms

## Implications

- **User experience** — 3 out of 20 daily jobs feel "weird" (by design)
- **Feedback quality** — More diverse feedback → better model training
- **Deterministic seeding** — Randomness is seeded per session for reproducibility
- **Pool offset** — Random jobs come from rank 50+ (not top 50) to add diversity without ignoring signal

## Configuration

```yaml
epsilon_exploration: 0.15            # 15% random
exploration_pool_offset: 50          # Random jobs from rank 50+
n_jobs_per_session: 20               # 20 total = 17 top + 3 random
```

## Status

✅ Implemented in `ranking/selector.py`. Daily digest uses epsilon-greedy selection.

---

# ADR 004: Manual Triggers Over Cron

**Date:** 2026-01-15  
**Status:** Accepted  
**Context:** Original design used cron jobs for daily ingestion and weekly retraining.  
**Decision:** Remove all cron; make ingestion and retraining manual UI button clicks.

## Motivation

1. **User control** — User decides when to refresh jobs (no surprise background tasks)
2. **Predictability** — Single-user local machine; no need for scheduled jobs
3. **Debugging** — Manual runs show output immediately; cron logs are hard to inspect
4. **Windows portability** — Bash cron doesn't exist on Windows; Task Scheduler is different
5. **Lower complexity** — No daemon processes, no cron expressions to tune

## Implications

- **Responsibility on user** — Must click "Refresh" button; won't auto-update
- **Graceful degradation** — If user forgets to refresh, digest shows old jobs (acceptable for single-user)
- **Soft warning** — UI warns if jobs > 6 hours old or no refresh in past week
- **Cron scripts still exist** — Operators can still run `bash cron/daily_ingestion.sh` manually or via external task scheduler

## Trade-offs

| Aspect | Manual Triggers | Cron-based |
|---|---|---|
| **User control** | High (explicit clicks) | Low (background) |
| **Automation** | Minimal | Maximal |
| **Debugging** | Immediate terminal output | Cron logs (hard to access) |
| **Windows portability** | Native (UI buttons) | Requires WSL or Git Bash |
| **For single-user** | Perfect fit | Overkill |

## Status

✅ Implemented. UI has "Refresh" button in sidebar and "Retrain Model" button in Stats page.

---

# ADR 005: Model Phase Auto-Switch (Rocchio → LightGBM)

**Date:** 2026-01-15  
**Status:** Accepted  
**Context:** Start with simple Rocchio; upgrade to LightGBM once enough feedback exists.  
**Decision:** Auto-switch `user_profile.model_phase` from 'rocchio' to 'lgbm' if retrained model improves.

## Motivation

1. **Cold-start problem** — Rocchio works with just a few ratings; LightGBM needs 30+
2. **No manual intervention** — Users don't have to understand model types; upgrade is automatic
3. **Backward compatible** — If LightGBM performance drops, can always retrain and revert
4. **Checkpoint-based** — Models are versioned; can audit history of phase switches

## Implications

- **Threshold is hard-coded** — 30 feedback to unlock retraining (configurable in `settings.yaml`)
- **NDCG@10 is validation metric** — Must improve over last checkpoint to switch
- **Retraining is on-demand** — Not automatic; user must click "Retrain Model" button
- **No downgrade logic** — If LightGBM underperforms, manual retrain with fresh data required

## Algorithm

```
IF feedback_count >= 30 AND user clicks "Retrain Model":
  1. Train LightGBM on all feedback
  2. Compute val_ndcg@10 on validation set
  3. IF val_ndcg@10 > last_checkpoint.val_ndcg:
       - Save model to model_checkpoints table
       - Set user_profile.model_phase = 'lgbm'
       - Show success message
     ELSE:
       - Don't switch; keep using Rocchio
       - Show "Model didn't improve" message
```

## Status

✅ Implemented in `ranking/trainer.py` and `ui/pages/stats.py`.

