"""
Generatore deterministico in italiano naturale per `profile_text` in modalità demo.

Sostituisce la chiamata a Ollama quando `JUNTO_DEMO_MODE=1`, producendo una sintesi
chiara e leggibile a partire dalle risposte del profilo e, quando presenti, dalle
preferenze emerse dagli annunci valutati positivamente o negativamente.
"""
from __future__ import annotations

from ranking.filters import GEO_AREAS

_SENIORITY_LABELS = {
    "junior": "Junior",
    "mid": "Intermedio",
    "senior": "Senior",
    "lead": "Lead / Responsabile",
    "exec": "Dirigente",
}


def _clean(text: str | None) -> str:
    if not text:
        return ""
    return str(text).replace("\u2014", "-").strip()


def _split_items(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value if _clean(v)]
    return [_clean(p) for p in str(value).split(",") if _clean(p)]


def _join_italian(items: list[str]) -> str:
    clean = [i for i in items if i]
    if not clean:
        return ""
    if len(clean) == 1:
        return clean[0]
    return ", ".join(clean[:-1]) + f" e {clean[-1]}"


def _format_location(answers: dict) -> str:
    geo = [GEO_AREAS.get(g, g) for g in _split_items(answers.get("geo_areas"))]
    cities = _split_items(answers.get("cities"))
    parts = list(dict.fromkeys(geo + cities))
    if parts:
        return ", ".join(parts)
    loc = _clean(answers.get("location"))
    return loc or "Italia"


def _format_salary(answers: dict) -> str:
    try:
        smin = int(answers.get("salary_min") or 0)
    except (TypeError, ValueError):
        smin = 0
    try:
        smax = int(answers.get("salary_max") or 0)
    except (TypeError, ValueError):
        smax = 0
    if smin and smax:
        return f"tra {smin:,} e {smax:,} euro all'anno".replace(",", ".")
    if smin:
        return f"a partire da {smin:,} euro all'anno".replace(",", ".")
    if smax:
        return f"fino a {smax:,} euro all'anno".replace(",", ".")
    return ""


def _summarize_feedback_items(items: list[dict] | None, reason_key: str) -> tuple[list[str], list[str]]:
    titles: list[str] = []
    reasons: list[str] = []
    seen_titles: set[str] = set()
    seen_reasons: set[str] = set()
    for item in items or []:
        title = _clean(item.get("titolo") or item.get("title"))
        reason = _clean(item.get(reason_key))
        if title and title.lower() not in seen_titles and len(titles) < 3:
            titles.append(title)
            seen_titles.add(title.lower())
        if reason and reason.lower() not in seen_reasons and len(reasons) < 2:
            reasons.append(reason)
            seen_reasons.add(reason.lower())
    return titles, reasons


def synthesize_profile_deterministic(
    answers: dict | None,
    likes: list[dict] | None = None,
    dislikes: list[dict] | None = None,
) -> str:
    """
    Costruisce una sintesi testuale coerente del profilo senza chiamare Ollama.

    Integra ruolo, esperienza, livello cercato, settori, competenze, modalità di lavoro,
    preferenze logistiche/salariali, esclusioni e (se presenti) tendenze emerse dai voti.
    """
    a = answers or {}
    paragraphs: list[str] = []

    role = _clean(a.get("current_role")) or "Professionista"
    exp = _clean(a.get("experience_years"))
    seniority_raw = _clean(a.get("seniority_target")).lower()
    seniority = _SENIORITY_LABELS.get(seniority_raw, seniority_raw.capitalize() if seniority_raw else "")
    industries = _split_items(a.get("industries"))
    other_ind = _clean(a.get("industries_other"))
    if other_ind and other_ind not in industries:
        industries.append(other_ind)
    industries = [i for i in industries if i.lower() != "altro"]

    # Frase 1: identita' professionale
    intro_parts = [f"Cerchi opportunità in linea con il ruolo di {role}"]
    if seniority:
        intro_parts.append(f"con livello target {seniority}")
    if exp:
        intro_parts.append(f"a partire da {exp} anni di esperienza")
    intro = ", ".join(intro_parts) + "."
    if industries:
        intro += f" Hai maturato esperienza principalmente nei settori {_join_italian(industries)}."
    paragraphs.append(intro)

    # Frase 2: competenze
    skills = _split_items(a.get("skills"))
    soft = _split_items(a.get("soft_skills"))
    to_learn = _split_items(a.get("skills_to_learn"))
    comp_sentences: list[str] = []
    if skills:
        comp_sentences.append(f"Le tue competenze tecniche principali includono {_join_italian(skills[:8])}.")
    if soft:
        comp_sentences.append(f"Sul piano trasversale valorizzi {_join_italian(soft[:5])}.")
    if to_learn:
        comp_sentences.append(f"Guardi con interesse anche a ruoli in cui approfondire {_join_italian(to_learn[:5])}.")
    if comp_sentences:
        paragraphs.append(" ".join(comp_sentences))

    # Frase 3: preferenze lavorative
    work_mode = _clean(a.get("work_mode")) or "ibrido"
    location = _format_location(a)
    relocation = _clean(a.get("relocation")).lower()
    sizes = [s for s in _split_items(a.get("company_size")) if s.lower() != "qualsiasi"]
    salary_str = _format_salary(a)

    pref_sentences = [f"Preferisci una modalità di lavoro {work_mode} nell'area {location}."]
    if relocation in ("sì", "si"):
        pref_sentences.append("Sei disponibile a trasferte o a un eventuale trasferimento.")
    elif relocation == "occasionali":
        pref_sentences.append("Valuti volentieri trasferte occasionali.")
    if sizes:
        pref_sentences.append(f"Come contesto aziendale preferisci realtà di tipo {_join_italian(sizes)}.")
    if salary_str:
        pref_sentences.append(f"La fascia retributiva attesa è {salary_str}.")
    paragraphs.append(" ".join(pref_sentences))

    # Frase 4: esclusioni
    excluded_roles = _split_items(a.get("excluded_roles"))
    excluded_sectors = [s for s in _split_items(a.get("excluded_sectors")) if s.lower() != "altro"]
    other_excl = _clean(a.get("other_exclusions"))
    excl_parts: list[str] = []
    if excluded_roles:
        excl_parts.append(f"ruoli come {_join_italian(excluded_roles[:5])}")
    if excluded_sectors:
        excl_parts.append(f"settori come {_join_italian(excluded_sectors[:5])}")
    if other_excl:
        excl_parts.append(other_excl)
    if excl_parts:
        paragraphs.append(f"Preferisci evitare {_join_italian(excl_parts)}.")

    # Frase 5: preferenze emerse dai voti (se presenti)
    like_titles, like_reasons = _summarize_feedback_items(likes, "mi_piace_perche")
    dislike_titles, dislike_reasons = _summarize_feedback_items(dislikes, "non_mi_piace_perche")
    fb_sentences: list[str] = []
    if like_titles:
        fb_sentences.append(
            f"Dalle valutazioni recenti emerge un forte interesse per posizioni come {_join_italian(like_titles)}."
        )
    if like_reasons:
        fb_sentences.append(f"Tra gli aspetti apprezzati ricorrono: {'; '.join(like_reasons)}.")
    if dislike_titles:
        fb_sentences.append(
            f"Hai invece scartato offerte come {_join_italian(dislike_titles)}."
        )
    if dislike_reasons:
        fb_sentences.append(f"Tra i motivi di scarto indicati: {'; '.join(dislike_reasons)}.")
    if fb_sentences:
        paragraphs.append(" ".join(fb_sentences))

    return "\n\n".join(paragraphs).replace("\u2014", "-")
