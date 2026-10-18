"""
Read-ahead enrichment buffer for job cards during a rating session.

Maintains a lookahead buffer of N not-yet-shown jobs whose LLM enrichment
is already finished.  Background work is triggered only by explicit user
actions (rating / skip) inside an active session.

Thread safety: daemon threads survive Streamlit reruns because the
underlying Tornado process keeps running.  The buffer object lives in
`st.session_state` and is pickled across reruns; thread references are
re-hydrated on the next execution and don't need to persist.
"""
import logging
import threading

logger = logging.getLogger(__name__)


class PrefetchBuffer:
    """Read-ahead enrichment buffer controlled by card advances."""

    def __init__(
        self,
        job_ids: list[int],
        buffer_size: int = 2,
        initial_sync: int = 2,
        max_concurrent: int = 1,
    ) -> None:
        self.job_ids = list(job_ids)
        self.buffer_size = buffer_size
        self.initial_sync = initial_sync
        self.max_concurrent = max_concurrent
        self._lock = threading.Lock()
        self._active_job_ids: set[int] = set()

    # ── public API ───────────────────────────────────────────────────────────

    def start(self) -> None:
        """Synchronously enrich the first N jobs (the only intentional wait)."""
        from enrichment.extractor import enrich_jobs

        first_n = self.job_ids[: self.initial_sync]
        if not first_n:
            return
        logger.info("prefetch start: enriching first %d jobs", len(first_n))
        enrich_jobs(first_n)

    def advance(self, current_index: int) -> None:
        """
        Trigger background enrichment for the slot that just left the
        buffer window.  Call AFTER digest_index has been incremented.
        """
        target = current_index + self.buffer_size - 1
        if target >= len(self.job_ids):
            return
        job_id = self.job_ids[target]
        self._enqueue(job_id)

    # ── internal ─────────────────────────────────────────────────────────────

    def _enqueue(self, job_id: int) -> None:
        with self._lock:
            if job_id in self._active_job_ids:
                return
            if len(self._active_job_ids) >= self.max_concurrent:
                return
            self._active_job_ids.add(job_id)

        logger.debug("prefetch: starting background enrichment for job %d", job_id)
        t = threading.Thread(target=self._run, args=(job_id,), daemon=True)
        t.start()

    def _run(self, job_id: int) -> None:
        try:
            from enrichment.extractor import enrich_jobs

            enrich_jobs([job_id])
        except Exception:
            logger.debug("background enrichment failed for job %d", job_id, exc_info=True)
        finally:
            with self._lock:
                self._active_job_ids.discard(job_id)
