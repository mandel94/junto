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

## Implementation Details

### docker-compose.yml

```yaml
services:
  postgres:
    image: pgvector/pgvector:pg14-latest
    environment:
      POSTGRES_DB: junto
      POSTGRES_USER: junto
      POSTGRES_PASSWORD: junto_password
    ports:
      - "5433:5432"
    volumes:
      - junto_pgdata:/var/lib/postgresql/data
      - ./db/schema.sql:/docker-entrypoint-initdb.d/01-schema.sql

volumes:
  junto_pgdata:
```

### Startup Sequence

1. `docker compose up -d` — Starts PostgreSQL + pgvector
2. Schema auto-applies from `/docker-entrypoint-initdb.d/01-schema.sql`
3. Volume `junto_pgdata` persists across restarts
4. Subsequent `docker compose up -d` resumes existing container (data is preserved)

### Cleanup

```bash
# Stop container (data persists)
docker compose down

# Stop and delete data
docker compose down -v
docker volume rm junto_pgdata
```

## Verification

```powershell
# Check container is running
docker ps

# Verify pgvector extension
docker exec junto-postgres-1 psql -U junto -d junto -c "\dx"
# Should show: vector extension
```

## Future Considerations

1. **Multi-machine setup** — Docker Compose can be modified to use external PostgreSQL (e.g., AWS RDS + pgvector)
2. **CI/CD pipeline** — Container can be built once and deployed to multiple environments
3. **Backup strategy** — `docker volume inspect` shows mount point; can backup with standard tools
4. **Resource limits** — Can add `resources.limits` to docker-compose.yml if needed

## Status

✅ Implemented. `docker-compose.yml` is the single source of truth for PostgreSQL setup. All new developers and users follow the same Docker-based workflow.

