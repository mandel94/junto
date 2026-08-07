"""
LLM-based narrative extraction for the top candidate pool.

A single Ollama call produces both the key points (Variant A) and the
verbatim important sentences (Variant B), so the extraction step is never
duplicated. Runs only on the current top-ranked pool during the manual
"refresh jobs" action; jobs surfaced through exploration get a
one-at-a-time on-demand enrichment from the UI.
"""
import json
import logging
from pathlib import Path

import ollama
import yaml

from db.connection import get_connection

logger = logging.getLogger(__name__)


def _load_config() -> dict:
    cfg_path = Path(__file__).parent.parent / "config" / "settings.yaml"
    with open(cfg_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _llm_extract(title: str, company: str, description: str) -> dict | None:
    """
    Run the extraction for a single job. Returns
    {"key_points": [...], "important_sentences": [...]} or None on failure.
    """
    cfg = _load_config()
    model = cfg.get("ollama", {}).get("model", "qwen2.5")
    base_url = cfg.get("ollama", {}).get("base_url", "http://localhost:11434")
    kp_count = cfg.get("enrichment", {}).get("key_points_count", 6)
    s_count = cfg.get("enrichment", {}).get("sentences_count", 5)

    prompt = (
        "You help a user scan job postings in seconds. EXTRACT only: never invent, "
        "never paraphrase, never summarize what is not written.\n\n"
        "Return a JSON object with exactly two keys:\n"
        f'- "key_points": up to {kp_count} short bullets (max 12 words each) stating concrete '
        "facts actually present in the description (requirements, responsibilities, stack, "
        "conditions). Keep the language of the description.\n"
        f'- "important_sentences": up to {s_count} sentences copied VERBATIM from the description '
        "(same words and punctuation, no truncation, no fixes) that best let someone decide in "
        "seconds whether the job fits.\n\n"
        "Return ONLY the JSON object, no other text.\n\n"
        f"TITLE: {title or ''}\n"
        f"COMPANY: {company or ''}\n"
        f"DESCRIPTION:\n{(description or '')[:4000]}"
    )

    try:
        client = ollama.Client(host=base_url)
        response = client.chat(model=model, messages=[{"role": "user", "content": prompt}])
        content = response["message"]["content"].strip()
        start = content.find("{")
        end = content.rfind("}") + 1
        if start == -1 or end <= start:
            logger.warning("LLM enrichment returned no JSON block")
            return None
        data = json.loads(content[start:end])
        key_points = [str(k).strip() for k in data.get("key_points", []) if k and str(k).strip()]
        sentences = [str(s).strip() for s in data.get("important_sentences", []) if s and str(s).strip()]
        if not key_points and not sentences:
            logger.warning("LLM enrichment returned empty result")
            return None
        return {
            "key_points": key_points[:kp_count],
            "important_sentences": sentences[:s_count],
        }
    except Exception as exc:
        logger.warning("LLM enrichment failed: %s", exc)
        return None


def _fetch_pending(job_ids: list[int]) -> list[dict]:
    """Fetch the given jobs that are not yet enriched."""
    if not job_ids:
        return []
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, title, company, description FROM jobs "
                "WHERE id = ANY(%s) AND enriched_at IS NULL",
                (job_ids,),
            )
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        conn.close()


def _store(conn, job_id: int, data: dict) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE jobs SET enriched_keypoints = %s, enriched_sentences = %s, "
            "enriched_at = now() WHERE id = %s",
            (
                json.dumps(data["key_points"]),
                json.dumps(data["important_sentences"]),
                job_id,
            ),
        )
    conn.commit()


def enrich_jobs(job_ids: list[int]) -> dict[int, dict]:
    """
    Enrich the given jobs one at a time, skipping those already enriched.
    Returns {job_id: data} for every successful extraction. Failures are
    skipped silently (the card falls back to the raw description).
    """
    cfg = _load_config()
    if not cfg.get("enrichment", {}).get("llm_enabled", True):
        return {}
    pending = _fetch_pending(job_ids)
    if not pending:
        return {}

    results: dict[int, dict] = {}
    conn = get_connection()
    try:
        for job in pending:
            if not (job["description"] or "").strip():
                continue
            data = _llm_extract(job["title"], job["company"], job["description"])
            if data:
                _store(conn, job["id"], data)
                results[job["id"]] = data
                logger.info("Enriched job %d", job["id"])
    finally:
        conn.close()
    return results


def enrich_top_pool(profile_id: int, max_jobs: int) -> int:
    """
    Enrich the top-ranked candidate pool (jobs that could realistically
    reach the user soon). Only jobs still lacking enrichment are processed.
    Returns the number of jobs enriched.
    """
    if max_jobs <= 0:
        return 0
    from ranking.scorer import get_scores

    scores = get_scores(profile_id)
    if not scores:
        logger.warning("No scores available to build enrichment pool")
        return 0
    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    candidate_ids = [job_id for job_id, _ in ranked[:max_jobs]]
    logger.info("Enriching top pool: %d candidates (max %d)", len(candidate_ids), max_jobs)
    results = enrich_jobs(candidate_ids)
    logger.info("Enriched %d jobs in the top pool", len(results))
    return len(results)
