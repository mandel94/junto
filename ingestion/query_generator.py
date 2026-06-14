"""
Genera query di ricerca JobSpy dal profilo utente usando l'LLM locale (Ollama).
Se Ollama non è disponibile, usa un fallback deterministico.
"""
import json
import logging
from pathlib import Path

import ollama
import yaml

logger = logging.getLogger(__name__)


def _load_config() -> dict:
    cfg_path = Path(__file__).parent.parent / "config" / "settings.yaml"
    with open(cfg_path) as f:
        return yaml.safe_load(f)


def generate_queries(profile_text: str, onboarding_answers: dict) -> list[str]:
    """
    Usa l'LLM locale per generare 5–8 query di ricerca da usare su JobSpy.
    Restituisce una lista di stringhe.
    """
    cfg = _load_config()
    model = cfg.get("ollama", {}).get("model", "qwen2.5")

    role = onboarding_answers.get("current_role", "")
    location = onboarding_answers.get("location", "")
    work_mode = onboarding_answers.get("work_mode", "")
    skills = onboarding_answers.get("skills", "")

    prompt = (
        "Sei un esperto di ricerca lavoro. Dato il profilo di un candidato, "
        "genera una lista di 5-8 query di ricerca da usare su LinkedIn, Indeed e Glassdoor. "
        "Le query devono essere brevi (2-5 parole), in italiano e/o inglese, "
        "e coprire varianti del ruolo, tecnologie e location.\n"
        "Rispondi SOLO con un array JSON di stringhe, senza testo aggiuntivo.\n\n"
        f"PROFILO:\n{profile_text}\n\n"
        f"DETTAGLI STRUTTURATI:\n"
        f"- Ruolo: {role}\n"
        f"- Location: {location}\n"
        f"- Modalità: {work_mode}\n"
        f"- Skills: {skills}\n\n"
        'Esempio output: ["data engineer Milano", "ML engineer remote Italy", "python developer ibrido"]'
    )

    try:
        base_url = cfg.get("ollama", {}).get("base_url", "http://localhost:11434")
        client = ollama.Client(host=base_url)
        response = client.chat(
            model=model,
            messages=[{"role": "user", "content": prompt}],
        )
        content = response["message"]["content"].strip()
        start = content.find("[")
        end = content.rfind("]") + 1
        if start != -1 and end > start:
            queries = json.loads(content[start:end])
            result = [str(q).strip() for q in queries if q and str(q).strip()]
            if result:
                return result
    except Exception as exc:
        logger.warning("LLM query generation fallita: %s. Uso fallback.", exc)

    return _fallback_queries(role, location, work_mode)


def _fallback_queries(role: str, location: str, work_mode: str) -> list[str]:
    """Query deterministiche quando l'LLM non è disponibile."""
    queries = []
    if role:
        queries.append(role)
        if location:
            queries.append(f"{role} {location}")
        if work_mode == "remoto":
            queries.append(f"{role} remote")
    queries.append("software engineer Italy")
    return queries or ["developer Italy"]
