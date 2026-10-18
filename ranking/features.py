"""
Helper condivisi per le feature del ranking LightGBM (usate sia da trainer che da scorer,
così training e scoring calcolano le stesse feature allo stesso modo).
"""
import json

SOURCE_MAP = {"linkedin": 0, "indeed": 1, "glassdoor": 2, "google": 3}

# Livelli ordinali. I valori di `heuristic_tags.seniority_level` (enrichment/heuristic.py)
# e di `seniority_target` (onboarding/wizard.py) vengono mappati sulla stessa scala.
_JOB_SENIORITY_LEVEL = {
    "junior": 0,
    "mid": 1,
    "senior": 2,
    "lead": 3,
    "director": 4,
    "c_level": 4,
}
_PROFILE_SENIORITY_LEVEL = {
    "junior": 0,
    "mid": 1,
    "senior": 2,
    "lead": 3,
    "exec": 4,
}


def seniority_match(heuristic_tags, profile_target: str | None) -> int:
    """
    1  = livello del job uguale al target del profilo
    0  = livelli diversi
    -1 = dato mancante (tag non ancora calcolati, job senza seniority riconoscibile, target assente)
    """
    if isinstance(heuristic_tags, str):
        try:
            heuristic_tags = json.loads(heuristic_tags)
        except ValueError:
            heuristic_tags = None
    job_level_name = (heuristic_tags or {}).get("seniority_level") if isinstance(heuristic_tags, dict) else None

    job_level = _JOB_SENIORITY_LEVEL.get(job_level_name)
    profile_level = _PROFILE_SENIORITY_LEVEL.get(profile_target or "")
    if job_level is None or profile_level is None:
        return -1
    return 1 if job_level == profile_level else 0
