"""
Worker di refresh per profilo: gira in un processo separato (non nel server Streamlit).

Perché un processo separato: lo scraping usa librerie native (torch, JobSpy). Un crash
lì dentro non deve abbattere l'interfaccia, e lo scraping deve poter finire anche se la
pagina viene ricaricata. Lo stato viene scritto su file (vedi ingestion/refresh.py).

Uso: python -m ingestion.refresh_worker <profile_id>
"""
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main(profile_id: int) -> int:
    from app_config import load_settings
    from db.logging_config import initialize_logging
    from db.profiles import get_profile
    from ingestion.refresh import run_refresh

    initialize_logging()
    logger = logging.getLogger(__name__)

    profile = get_profile(profile_id)
    if profile is None:
        logger.error("Refresh worker: profile %d not found", profile_id)
        return 1
    ok = run_refresh(profile_id, profile.profile_text, profile.onboarding_answers, load_settings())
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1])))
