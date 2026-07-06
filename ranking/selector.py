"""
Selezione epsilon-greedy del digest giornaliero.

  - (1 - epsilon) * N job dall'alto del ranking (exploitation)
  - epsilon * N job casuali dal fondo del ranking (exploration)
  - Il risultato viene mescolato prima di essere restituito
"""
import logging
import random

from ranking.scorer import get_scores

logger = logging.getLogger(__name__)


def build_digest(
    profile_id: int,
    n: int = 20,
    epsilon: float = 0.15,
    exploration_offset: int = 50,
) -> list[int]:
    """
    Restituisce una lista di job_id da mostrare nella sessione odierna.
    """
    logger.info("Building daily digest: profile_id=%d, n=%d, epsilon=%.2f", profile_id, n, epsilon)
    scores = get_scores(profile_id)
    if not scores:
        logger.warning("No scores available for digest building")
        return []

    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    ranked_ids = [job_id for job_id, _ in ranked]
    logger.info("Ranked %d jobs total", len(ranked_ids))

    n_exploit = max(1, int(n * (1 - epsilon)))
    n_explore = n - n_exploit
    logger.debug("Digest breakdown: %d from exploitation pool, %d from exploration pool", n_exploit, n_explore)

    exploit_pool = ranked_ids[:n_exploit]

    # Pool di exploration: job dopo l'offset, oppure la coda se non abbastanza
    if len(ranked_ids) > exploration_offset:
        explore_pool = ranked_ids[exploration_offset:]
        logger.debug("Exploration pool: %d jobs from offset %d", len(explore_pool), exploration_offset)
    else:
        explore_pool = ranked_ids[n_exploit:]
        logger.debug("Exploration pool smaller than offset, using tail: %d jobs", len(explore_pool))

    explore = random.sample(explore_pool, min(n_explore, len(explore_pool))) if explore_pool else []
    logger.debug("Selected %d exploration jobs", len(explore))

    digest = exploit_pool + explore
    random.shuffle(digest)
    logger.info("Daily digest built: %d jobs selected", len(digest))
    return digest
