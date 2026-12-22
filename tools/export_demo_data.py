"""
Esporta dal database PostgreSQL locale uno snapshot pulito e anonimizzato per la
Modalità Demo (`JUNTO_DEMO_MODE=1`) in `demo_data/snapshot.json` (o `.json.gz` se > 5 MB).

Caratteristiche dello snapshot:
- 120-180 annunci reali già puliti e completi di embedding e punti chiave, bilanciati
  tra i macro-settori presenti nel DB locale.
- Date salvate come offset relativi (`posted_days_ago` in 1..20, `last_seen_days_ago` in 0..3)
  per essere idratate a runtime rispetto a `now(UTC)` senza mai scadere.
- 3 profili demo fittizi/anonimizzati con storico voti, annunci salvati e sessioni
  (anch'essi con offset temporali relativi).

Uso:
    .junto_venv\\Scripts\\python.exe tools/export_demo_data.py
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import random
import sys

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from db.connection import get_connection, vec_to_list
from demo.synthesizer import synthesize_profile_deterministic
from ingestion.embedder import embed_single
from ranking.filters import from_answers as filters_from_answers

DEFAULT_OUTPUT = ROOT / "demo_data" / "snapshot.json"
MAX_UNCOMPRESSED_BYTES = 5 * 1024 * 1024  # 5 MB

SECTOR_TARGETS = [
    ("AI & Data Science", 50),
    ("Data & Business Analytics", 45),
    ("Software, Cloud & Engineering", 30),
    ("Business, Operations & Consulenza", 20),
    ("Marketing, Content & Comunicazione", 15),
]


def classify_sector(title: str | None, industry: str | None = None) -> str:
    """Assegna un annuncio a uno dei macro-settori principali presenti nel DB."""
    t = (title or "").lower()
    ind = (industry or "").lower()
    if any(k in t for k in [
        "ai ", " ai", "genai", "gen ai", "machine learning", "ml ", "nlp", "llm",
        "data scien", "deep learning", "artificial intelligence", "intelligenza artificiale",
        "computer vision", "mlops", "agentic",
    ]):
        return "AI & Data Science"
    if any(k in t for k in [
        "marketing", "content", "social media", "copywrit", "seo", "brand",
        "comunicazione", "editorial", "video", "creative", "digital content",
    ]):
        return "Marketing, Content & Comunicazione"
    if any(k in t for k in [
        "data analyst", "data engineer", "business intelligence", "bi ", " bi",
        "analytics", "business analyst", "market intelligence", "data architect",
        "data quality", "data strategy", "quantitative analyst", "reporting",
    ]):
        return "Data & Business Analytics"
    if any(k in t for k in [
        "software", "developer", "backend", "frontend", "full stack", "fullstack",
        "devops", "devsecops", "cloud", "cyber", "security", "qa ", "sdet",
        "firmware", "engineer", "architect", "python", "java",
    ]):
        return "Software, Cloud & Engineering"
    if "marketing" in ind or "media" in ind:
        return "Marketing, Content & Comunicazione"
    return "Business, Operations & Consulenza"


def _clean_str(value: str | None) -> str | None:
    if value is None:
        return None
    return str(value).replace("\u2014", "-").strip()


def _clean_keypoints(raw) -> list[str]:
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        s = _clean_str(str(item))
        if s:
            out.append(s)
    return out


def _fetch_eligible_jobs() -> list[dict]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, source, external_id, title, company, location,
                       is_remote, job_type, salary_min, salary_max, salary_currency,
                       description, url, embedding, metadata, heuristic_tags,
                       enriched_keypoints
                FROM jobs
                WHERE embedding IS NOT NULL
                  AND enriched_keypoints IS NOT NULL
                  AND jsonb_typeof(enriched_keypoints) = 'array'
                  AND jsonb_array_length(enriched_keypoints) >= 2
                  AND description IS NOT NULL
                  AND length(description) >= 200
                  AND title IS NOT NULL
                  AND btrim(title) <> ''
                  AND company IS NOT NULL
                  AND btrim(company) <> ''
                ORDER BY id DESC
                """
            )
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        conn.close()

    deduped: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        title = _clean_str(row["title"]) or ""
        company = _clean_str(row["company"]) or ""
        key = (title.lower(), company.lower())
        if key in seen:
            continue
        kps = _clean_keypoints(row.get("enriched_keypoints"))
        if len(kps) < 2:
            continue
        seen.add(key)
        meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        tags = row.get("heuristic_tags") if isinstance(row.get("heuristic_tags"), dict) else {}
        vec = vec_to_list(row["embedding"])
        sector = classify_sector(title, meta.get("company_industry"))
        deduped.append({
            "source": (row.get("source") or "linkedin").strip().lower(),
            "title": title,
            "company": company,
            "location": _clean_str(row.get("location")) or "Italia",
            "is_remote": bool(row["is_remote"]) if row["is_remote"] is not None else False,
            "job_type": _clean_str(row.get("job_type")),
            "salary_min": float(row["salary_min"]) if row["salary_min"] is not None else None,
            "salary_max": float(row["salary_max"]) if row["salary_max"] is not None else None,
            "salary_currency": _clean_str(row.get("salary_currency")),
            "description": _clean_str(row.get("description")) or "",
            "url": _clean_str(row.get("url")) or "",
            "embedding": [round(float(x), 6) for x in vec],
            "metadata": meta,
            "heuristic_tags": tags,
            "enriched_keypoints": kps,
            "sector": sector,
        })
    return deduped


def _balanced_sample(jobs: list[dict], target_total: int, rng: random.Random) -> list[dict]:
    by_sector: dict[str, list[dict]] = defaultdict(list)
    for j in jobs:
        by_sector[j["sector"]].append(j)

    for bucket in by_sector.values():
        # Preferisce mix di fonti (indeed e linkedin) mescolati in modo riproducibile
        rng.shuffle(bucket)

    selected: list[dict] = []
    remaining_by_sector: dict[str, list[dict]] = {}

    # Prima passata: prende fino alla quota di ciascun macro-settore
    for sector_name, quota in SECTOR_TARGETS:
        pool = by_sector.get(sector_name, [])
        take = min(len(pool), quota)
        selected.extend(pool[:take])
        remaining_by_sector[sector_name] = pool[take:]

    # Seconda passata: se mancano annunci per raggiungere target_total, distribuisce round-robin
    sector_order = [name for name, _ in SECTOR_TARGETS]
    while len(selected) < target_total:
        progressed = False
        for sector_name in sector_order:
            rem = remaining_by_sector.get(sector_name, [])
            if rem and len(selected) < target_total:
                selected.append(rem.pop(0))
                progressed = True
        if not progressed:
            break

    selected = selected[:target_total]
    rng.shuffle(selected)

    # Assegna ID sequenziali puliti e offset date realistici (sempre dentro i filtri di freschezza)
    age_buckets = (
        [1, 2, 3] * 25
        + [4, 5, 6, 7] * 35
        + [8, 9, 10, 11, 12, 13, 14] * 25
        + [15, 16, 17, 18, 19, 20] * 15
    )
    exported_jobs: list[dict] = []
    for idx, job in enumerate(selected, start=1):
        posted_ago = rng.choice(age_buckets)
        last_seen_ago = min(posted_ago, rng.choice([0, 0, 1, 1, 2, 3]))
        enriched_ago = min(last_seen_ago, rng.choice([0, 1]))
        exported_jobs.append({
            "id": idx,
            "external_id": f"demo_job_{idx:04d}",
            "source": job["source"],
            "title": job["title"],
            "company": job["company"],
            "location": job["location"],
            "is_remote": job["is_remote"],
            "job_type": job["job_type"],
            "salary_min": job["salary_min"],
            "salary_max": job["salary_max"],
            "salary_currency": job["salary_currency"],
            "description": job["description"],
            "url": job["url"],
            "posted_days_ago": int(posted_ago),
            "last_seen_days_ago": int(last_seen_ago),
            "enriched_days_ago": int(enriched_ago),
            "embedding": job["embedding"],
            "metadata": job["metadata"],
            "heuristic_tags": job["heuristic_tags"],
            "enriched_keypoints": job["enriched_keypoints"],
            "sector": job["sector"],
        })
    return exported_jobs


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    return float(np.dot(a, b) / denom) if denom > 0 else 0.0


def _demo_profile_blueprints() -> list[dict]:
    return [
        {
            "id": 1,
            "name": "Elena R. - AI & ML Engineer",
            "created_days_ago": 14,
            "updated_days_ago": 1,
            "initial_pool_size": 52,
            "n_ratings": 14,
            "n_bookmarks": 3,
            "answers": {
                "current_role": "AI & Machine Learning Engineer",
                "experience_years": "6–10",
                "industries": ["Tech / Software", "Consulting"],
                "industries_other": "",
                "seniority_target": "senior",
                "skills": "Python, PyTorch, LLM, NLP, RAG, Docker, AWS, SQL",
                "soft_skills": "architettura di sistemi, collaborazione con il prodotto, mentoring",
                "skills_to_learn": "MLOps su larga scala, agenti AI in produzione",
                "work_mode": "ibrido",
                "geo_areas": ["italia"],
                "cities": "",
                "location": "Italia",
                "relocation": "occasionali",
                "salary_min": 50000,
                "salary_max": 75000,
                "company_size": ["qualsiasi"],
                "excluded_roles": "Stage, Receptionist",
                "excluded_sectors": [],
                "other_exclusions": "",
            },
            "like_reasons": [
                "Stack moderno su LLM e sistemi AI in produzione",
                "Contesto tecnico solido con spazio per ricerca applicata",
            ],
            "dislike_reasons": [
                "Ruolo troppo lontano dallo sviluppo AI e Machine Learning",
            ],
        },
        {
            "id": 2,
            "name": "Marco B. - Data & BI Analyst",
            "created_days_ago": 11,
            "updated_days_ago": 1,
            "initial_pool_size": 50,
            "n_ratings": 12,
            "n_bookmarks": 2,
            "answers": {
                "current_role": "Data & Business Intelligence Analyst",
                "experience_years": "2–5",
                "industries": ["Consulting", "Finance / Banking", "Retail / E-commerce"],
                "industries_other": "",
                "seniority_target": "mid",
                "skills": "SQL, Python, Power BI, Tableau, Data Visualization, Reporting",
                "soft_skills": "analisi di business, storytelling con i dati, gestione stakeholder",
                "skills_to_learn": "dbt, data modeling avanzato, Snowflake",
                "work_mode": "ibrido",
                "geo_areas": ["italia"],
                "cities": "",
                "location": "Italia",
                "relocation": "no",
                "salary_min": 35000,
                "salary_max": 50000,
                "company_size": ["qualsiasi"],
                "excluded_roles": "Receptionist",
                "excluded_sectors": [],
                "other_exclusions": "",
            },
            "like_reasons": [
                "Ottimo equilibrio tra SQL, dashboard direzionali e impatto di business",
                "Azienda strutturata con team dati dedicato",
            ],
            "dislike_reasons": [
                "Profilo puramente commerciale senza lavoro sui dati",
            ],
        },
        {
            "id": 3,
            "name": "Sofia C. - Content & Digital Marketing",
            "created_days_ago": 9,
            "updated_days_ago": 1,
            "initial_pool_size": 46,
            "n_ratings": 10,
            "n_bookmarks": 3,
            "answers": {
                "current_role": "Digital Content & Social Media Specialist",
                "experience_years": "2–5",
                "industries": ["Media / Publishing", "Retail / E-commerce", "Tech / Software"],
                "industries_other": "",
                "seniority_target": "mid",
                "skills": "Content Strategy, SEO, Social Media, Copywriting, Digital Marketing, Analytics",
                "soft_skills": "creatività editoriale, gestione piani editoriali, comunicazione di brand",
                "skills_to_learn": "Marketing automation, data storytelling",
                "work_mode": "remoto",
                "geo_areas": ["italia"],
                "cities": "",
                "location": "Italia",
                "relocation": "no",
                "salary_min": 30000,
                "salary_max": 45000,
                "company_size": ["qualsiasi"],
                "excluded_roles": "Firmware",
                "excluded_sectors": [],
                "other_exclusions": "",
            },
            "like_reasons": [
                "Focus su strategia editoriale, contenuti digitali e crescita organica",
                "Flessibilità organizzativa e progetti creativi trasversali",
            ],
            "dislike_reasons": [
                "Ruolo eccessivamente tecnico senza componente editoriale o marketing",
            ],
        },
    ]


def _build_demo_profiles(jobs: list[dict], rng: random.Random) -> list[dict]:
    job_vecs = {j["id"]: np.array(j["embedding"], dtype=float) for j in jobs}
    jobs_by_id = {j["id"]: j for j in jobs}

    profiles_out: list[dict] = []
    for bp in _demo_profile_blueprints():
        answers = bp["answers"]
        base_text = synthesize_profile_deterministic(answers)
        seed_emb = embed_single(f"query: {base_text}")

        # Ordina tutti gli annunci esportati per cosine similarity col profilo
        scored = sorted(
            [(j["id"], _cosine(seed_emb, job_vecs[j["id"]])) for j in jobs],
            key=lambda x: x[1],
            reverse=True,
        )
        ranked_ids = [jid for jid, _ in scored]

        pool_size = min(bp["initial_pool_size"], len(ranked_ids))
        # Prende i top più affini + una quota di varietà dalla fascia media/bassa
        # lasciando ~100+ annunci nel catalogo per "Cerca nuovi annunci"
        n_top = int(pool_size * 0.78)
        n_mid = pool_size - n_top
        top_ids = ranked_ids[:n_top]
        tail_candidates = ranked_ids[n_top:]
        variety_ids = rng.sample(tail_candidates, min(n_mid, len(tail_candidates))) if tail_candidates else []
        initial_job_ids = top_ids + variety_ids

        # Costruisce storico voti realistico (es. 10-14 annunci) distribuito sugli ultimi 1..7 giorni
        n_ratings = bp["n_ratings"]
        n_high = max(4, n_ratings // 2)
        n_mid_r = max(2, n_ratings // 4)
        n_low = max(2, n_ratings - n_high - n_mid_r)

        high_ids = top_ids[:n_high]
        mid_slice = top_ids[n_high:n_high + n_mid_r]
        low_slice = variety_ids[:n_low]

        feedback_entries: list[dict] = []
        likes_for_text: list[dict] = []
        dislikes_for_text: list[dict] = []

        like_reasons = list(bp["like_reasons"])
        dislike_reasons = list(bp["dislike_reasons"])
        n_bookmarks = bp["n_bookmarks"]
        bookmark_count = 0

        # Voti positivi (5 e 4)
        for idx, jid in enumerate(high_ids):
            rating = 5 if idx < (n_high // 2 + 1) else 4
            is_bm = bookmark_count < n_bookmarks
            if is_bm:
                bookmark_count += 1
            is_applied = is_bm and bookmark_count == 1
            reason = like_reasons.pop(0) if like_reasons else None
            rated_ago = (idx % 6) + 1
            feedback_entries.append({
                "job_id": jid,
                "rating": rating,
                "was_opened": True,
                "was_bookmarked": is_bm,
                "was_applied": is_applied,
                "was_skipped": False,
                "rated_days_ago": rated_ago,
                "like_reason": reason,
                "dislike_reason": None,
            })
            likes_for_text.append({
                "titolo": jobs_by_id[jid]["title"],
                "azienda": jobs_by_id[jid]["company"],
                "mi_piace_perche": reason,
            })

        # Voti neutri (3)
        for idx, jid in enumerate(mid_slice):
            feedback_entries.append({
                "job_id": jid,
                "rating": 3,
                "was_opened": True,
                "was_bookmarked": False,
                "was_applied": False,
                "was_skipped": False,
                "rated_days_ago": (idx % 5) + 2,
                "like_reason": None,
                "dislike_reason": None,
            })

        # Voti negativi (2 e 1)
        for idx, jid in enumerate(low_slice):
            rating = 1 if idx == 0 else 2
            reason = dislike_reasons.pop(0) if dislike_reasons else None
            feedback_entries.append({
                "job_id": jid,
                "rating": rating,
                "was_opened": True,
                "was_bookmarked": False,
                "was_applied": False,
                "was_skipped": False,
                "rated_days_ago": (idx % 6) + 1,
                "like_reason": None,
                "dislike_reason": reason,
            })
            dislikes_for_text.append({
                "titolo": jobs_by_id[jid]["title"],
                "azienda": jobs_by_id[jid]["company"],
                "non_mi_piace_perche": reason,
            })

        # Sintesi deterministica arricchita con i voti seedati
        profile_text = synthesize_profile_deterministic(
            answers, likes=likes_for_text, dislikes=dislikes_for_text
        )

        # Aggiornamento Rocchio leggero sul vettore seed in base ai voti seedati
        pos_vecs = [job_vecs[f["job_id"]] for f in feedback_entries if f["rating"] >= 4]
        neg_vecs = [job_vecs[f["job_id"]] for f in feedback_entries if f["rating"] <= 2]
        vec = seed_emb.copy()
        if pos_vecs:
            vec = vec + 0.4 * np.mean(pos_vecs, axis=0)
        if neg_vecs:
            vec = vec - 0.25 * np.mean(neg_vecs, axis=0)
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec = vec / norm

        # Sessioni storiche coerenti con i giorni dei voti
        day_counts = Counter(f["rated_days_ago"] for f in feedback_entries)
        sessions = [
            {
                "session_days_ago": day,
                "model_phase": "rocchio",
                "jobs_shown": max(10, count),
                "jobs_rated": count,
            }
            for day, count in sorted(day_counts.items(), reverse=True)
        ]

        # Filtri del digest puliti (non troppo restrittivi così la demo mostra subito 10 card)
        digest_filters = filters_from_answers(answers)
        digest_filters["min_salary"] = 0  # gli annunci reali spesso non riportano RAL strutturata

        profiles_out.append({
            "id": bp["id"],
            "name": bp["name"],
            "onboarding_answers": answers,
            "profile_text": profile_text,
            "profile_embedding": [round(float(x), 6) for x in vec.tolist()],
            "model_phase": "rocchio",
            "digest_filters": digest_filters,
            "created_days_ago": bp["created_days_ago"],
            "updated_days_ago": bp["updated_days_ago"],
            "initial_job_ids": initial_job_ids,
            "feedback": feedback_entries,
            "sessions": sessions,
        })

    return profiles_out


def export_snapshot(output_path: Path = DEFAULT_OUTPUT, target_jobs: int = 160, seed: int = 42) -> tuple[Path, dict]:
    rng = random.Random(seed)
    eligible = _fetch_eligible_jobs()
    if not eligible:
        raise RuntimeError("Nessun annuncio completo (embedding + keypoints + descrizione) trovato nel DB locale.")

    jobs = _balanced_sample(eligible, min(target_jobs, len(eligible)), rng)
    profiles = _build_demo_profiles(jobs, rng)

    sector_counts = Counter(j["sector"] for j in jobs)
    sectors_meta = [
        {"name": name, "count": count}
        for name, count in sector_counts.most_common()
    ]

    snapshot = {
        "version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "metadata": {
            "total_jobs": len(jobs),
            "total_profiles": len(profiles),
            "sectors": sectors_meta,
            "sector_names": [s["name"] for s in sectors_meta],
        },
        "jobs": jobs,
        "profiles": profiles,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    raw_bytes = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    gz_path = output_path.with_suffix(output_path.suffix + ".gz")
    if len(raw_bytes) > MAX_UNCOMPRESSED_BYTES:
        with gzip.open(gz_path, "wb", compresslevel=6) as f:
            f.write(raw_bytes)
        if output_path.exists():
            output_path.unlink()
        final_path = gz_path
    else:
        output_path.write_bytes(raw_bytes)
        if gz_path.exists():
            gz_path.unlink()
        final_path = output_path

    return final_path, snapshot["metadata"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Esporta snapshot demo anonimizzato da PostgreSQL.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Percorso file output JSON")
    parser.add_argument("--target-jobs", type=int, default=160, help="Numero target di annunci (120-180)")
    parser.add_argument("--seed", type=int, default=42, help="Seed random per esportazione riproducibile")
    args = parser.parse_args()

    path, meta = export_snapshot(output_path=args.output, target_jobs=args.target_jobs, seed=args.seed)
    size_mb = path.stat().st_size / (1024 * 1024)
    print(f"Snapshot generato: {path} ({size_mb:.2f} MB)")
    print(f"Totale annunci: {meta['total_jobs']}")
    print(f"Totale profili demo: {meta['total_profiles']}")
    print("Macro-settori inclusi:")
    for item in meta["sectors"]:
        print(f"  - {item['name']}: {item['count']}")


if __name__ == "__main__":
    main()
