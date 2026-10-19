"""
Buffer di lettura anticipata (prefetch) per le card del Digest.

Tiene arricchiti in background i prossimi annunci del digest, così quando l'utente
arriva a una card i punti chiave sono già pronti. Non blocca mai la UI: l'avvio e
l'avanzamento usano il registro condiviso di enrichment/background.py.
"""
from enrichment.background import enrich_in_background


class PrefetchBuffer:
    """Mantiene arricchiti i job vicini alla card corrente."""

    def __init__(
        self,
        job_ids: list[int],
        buffer_size: int = 2,
        initial_sync: int = 2,
        max_concurrent: int = 1,
    ) -> None:
        # initial_sync e max_concurrent restano nella firma per compatibilità con settings.yaml
        self.job_ids = list(job_ids)
        self.buffer_size = buffer_size
        self.initial_sync = initial_sync
        self.max_concurrent = max_concurrent

    def start(self) -> None:
        """Avvia in background l'arricchimento dei primi job del digest. Non blocca."""
        first_n = self.job_ids[: max(self.initial_sync, 1)]
        if first_n:
            enrich_in_background(first_n)

    def advance(self, current_index: int) -> None:
        """Avvia in background il job che entra nella finestra di lettura anticipata."""
        target = current_index + self.buffer_size - 1
        if target < len(self.job_ids):
            enrich_in_background([self.job_ids[target]])
