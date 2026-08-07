"""
Cheap, deterministic heuristic tagging for scraped jobs. No LLM involved.

Produces a small JSONB blob stored on `jobs.heuristic_tags` that the card
can render instantly: seniority level, required languages, matched profile
skills and inferred job area. Runs on every newly scraped job as part of
the manual "refresh jobs" action.
"""
import json
import logging
import re

from db.connection import get_connection

logger = logging.getLogger(__name__)

# ─── pattern dictionaries (checked in order, first match wins) ────────────────

_SENIORITY_PATTERNS = [
    (r"\b(c-level|chief|cfo|cto|ceo|founder)\b", "c_level"),
    (r"\b(director|vp|vice president|head of)\b", "director"),
    (r"\b(lead|manager|head)\b", "lead"),
    (r"\b(senior|sr\.?|staff|principal|architect)\b", "senior"),
    (r"\b(mid(-level)?|intermediate)\b", "mid"),
    (r"\b(junior|jr\.?|entry(-level)?|trainee)\b", "junior"),
]

_LANGUAGE_KEYWORDS = [
    (r"\bitalian\b|\bitaliano\b", "Italian"),
    (r"\benglish\b|\binglese\b", "English"),
    (r"\bgerman\b|\btedesco\b", "German"),
    (r"\bfrench\b|\bfrancese\b", "French"),
    (r"\bspanish\b|\bspagnolo\b", "Spanish"),
]

_JOB_AREA_PATTERNS = [
    (r"\bfull[\s-]?stack\b", "fullstack"),
    (r"\bfront[\s-]?end\b", "frontend"),
    (r"\bback[\s-]?end\b", "backend"),
    (r"\b(data|analytics|machine learning|ml|nlp|database|etl)\b", "data"),
    (r"\b(devops|sre|infrastructure|cloud|kubernetes)\b", "devops"),
    (r"\b(mobile|ios|android)\b", "mobile"),
    (r"\b(design|ux|ui)\b", "design"),
    (r"\b(qa|quality|test)\b", "qa"),
    (r"\b(project manager|product manager)\b", "pm"),
    (r"\b(security|cybersecurity)\b", "security"),
    (r"\bai\b|\bartificial intelligence\b", "ai"),
]


def tag_job(title: str, description: str, profile_skills: list[str]) -> dict:
    """
    Extract heuristic tags from a single job.

    Returns a dict with keys: seniority_level, required_languages,
    skill_matches, job_area.
    """
    title_lower = (title or "").lower()
    full_lower = f"{title_lower} {(description or '').lower()}"

    seniority = "unspecified"
    for pattern, label in _SENIORITY_PATTERNS:
        if re.search(pattern, title_lower):
            seniority = label
            break

    languages = [label for pattern, label in _LANGUAGE_KEYWORDS if re.search(pattern, full_lower)]

    area = "unspecified"
    for pattern, label in _JOB_AREA_PATTERNS:
        if re.search(pattern, title_lower):
            area = label
            break

    return {
        "seniority_level": seniority,
        "required_languages": languages,
        "skill_matches": _match_skills(full_lower, profile_skills),
        "job_area": area,
    }


def _match_skills(haystack: str, profile_skills: list[str], cap: int = 10) -> list[str]:
    """Whole-word, case-insensitive match of profile skills against job text."""
    matched: list[str] = []
    seen: set[str] = set()
    for raw in profile_skills or []:
        s = (raw or "").strip()
        if len(s) < 2 or s.lower() in seen:
            continue
        if f" {s.lower()} " in f" {haystack} ":
            matched.append(s)
            seen.add(s.lower())
        if len(matched) >= cap:
            break
    return matched


def tag_unprocessed_jobs(profile_skills: list[str]) -> int:
    """
    Tag every job that is still missing `heuristic_tags`. Idempotent:
    jobs already tagged are skipped. Returns the number of jobs tagged.
    """
    conn = get_connection()
    tagged = 0
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, title, description FROM jobs WHERE heuristic_tags IS NULL")
            rows = cur.fetchall()
        for job_id, title, description in rows:
            tags = tag_job(title or "", description or "", profile_skills)
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE jobs SET heuristic_tags = %s WHERE id = %s",
                    (json.dumps(tags), job_id),
                )
            tagged += 1
        conn.commit()
    finally:
        conn.close()
    if tagged:
        logger.info("Heuristic tagging: %d jobs tagged", tagged)
    return tagged
