"""
Selezione epsilon-greedy del digest giornaliero.

  - (1 - epsilon) * N job dall'alto del ranking (exploitation)
  - epsilon * N job casuali dal fondo del ranking (exploration)
  - Il risultato viene mescolato prima di essere restituito
"""
import random

from ranking.scorer import get_scores


def build_digest(
    profile_id: int,
    n: int = 20,
    epsilon: float = 0.15,
    exploration_offset: int = 50,
) -> list[int]:
    """
    Restituisce una lista di job_id da mostrare nella sessione odierna.
    """
    scores = get_scores(profile_id)
    if not scores:
        return []

    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    ranked_ids = [job_id for job_id, _ in ranked]

    n_exploit = max(1, int(n * (1 - epsilon)))
    n_explore = n - n_exploit

    exploit_pool = ranked_ids[:n_exploit]

    # Pool di exploration: job dopo l'offset, oppure la coda se non abbastanza
    if len(ranked_ids) > exploration_offset:
        explore_pool = ranked_ids[exploration_offset:]
    else:
        explore_pool = ranked_ids[n_exploit:]

    explore = random.sample(explore_pool, min(n_explore, len(explore_pool))) if explore_pool else []

    digest = exploit_pool + explore
    random.shuffle(digest)
    return digest
