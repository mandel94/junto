"""
Filtri del digest, per profilo.

I filtri stanno in user_profile.digest_filters (JSON) e si applicano a tutti gli annunci
candidati (vedi ranking/scorer.candidate_job_ids): digest, punteggi e punti chiave vedono
quindi lo stesso insieme. Cambiarli non richiede nuovo scraping, tranne l'area geografica,
che guida anche dove cerca lo scraper.

Geografia: i dati degli annunci sono testo libero ("Milan, Lombardy, Italy"), quindi
il filtro confronta il testo con un elenco di nomi. Per questo l'area si sceglie da un elenco
chiuso (Italia, Europa) e le citta' si scrivono a parte: nomi e traduzioni comuni
(Milano/Milan) sono gestiti da una piccola tabella di alias.

Moduli senza dipendenze pesanti: si importa anche dal motore e dallo scraper.
"""
import re

DEFAULT_FILTERS: dict = {
    "geo_areas": [],              # "italia", "europa"
    "cities": [],                 # testo libero, es. "Milano"
    "work_modes": [],             # "remoto", "ibrido", "in sede"
    "company_sizes": [],          # "small", "medium", "large"
    "include_unknown_size": True,
    "min_salary": 0,              # euro/anno; annunci senza stipendio passano sempre
    "seniority": [],              # "junior", "mid", "senior", "lead", "exec"
    "job_types": [],              # "fulltime", "parttime", "contract", "internship"
    "max_age_days": 0,            # 0 = usa il limite generale (settings.yaml)
    "excluded_title_keywords": [], # parole da escludere solo nel titolo
    "excluded_keywords": [],      # parole nel titolo o nel nome dell'azienda
    "excluded_sectors": [],
}

GEO_AREAS = {"italia": "Italia", "europa": "Europa"}
WORK_MODES = ["remoto", "ibrido", "in sede"]
COMPANY_SIZES = {
    "small": "Piccola o startup (fino a 50 persone)",
    "medium": "PMI (da 51 a 250)",
    "large": "Corporate (oltre 250)",
}
SENIORITY = {"junior": "Junior", "mid": "Mid", "senior": "Senior", "lead": "Lead", "exec": "Dirigente"}
JOB_TYPES = {"fulltime": "Tempo pieno", "parttime": "Part time", "contract": "Contratto",
             "internship": "Stage"}
SECTORS = ["Finance / Banking", "Gambling / Betting", "Tobacco", "Defense / Arms", "Oil & Gas"]
MAX_AGE_CHOICES = {0: "Come da impostazioni generali", 3: "Ultimi 3 giorni", 7: "Ultima settimana",
                   14: "Ultime 2 settimane", 30: "Ultimo mese"}

_SIZE_RANGES = {"small": (0, 50), "medium": (51, 250), "large": (251, 10**9)}
_SENIORITY_TAGS = {"junior": ["junior"], "mid": ["mid"], "senior": ["senior"], "lead": ["lead"],
                   "exec": ["director", "c_level"]}

_EUROPE = [
    "europe", "europa", "emea", "italy", "italia", "germany", "germania", "france", "francia",
    "spain", "spagna", "portugal", "portogallo", "netherlands", "paesi bassi", "belgium",
    "belgio", "switzerland", "svizzera", "austria", "ireland", "irlanda", "united kingdom",
    "regno unito", "england", "scotland", "sweden", "svezia", "norway", "norvegia", "denmark",
    "danimarca", "finland", "finlandia", "poland", "polonia", "czech", "repubblica ceca",
    "romania", "greece", "grecia", "hungary", "ungheria", "croatia", "croazia", "slovenia",
    "slovakia", "slovacchia", "bulgaria", "luxembourg", "lussemburgo", "malta", "estonia",
    "latvia", "lithuania",
]
_AREA_TERMS = {"italia": ["italy", "italia"], "europa": _EUROPE}

# alias di citta' (minuscolo): chiave = nome canonico, valori = tutte le grafie
_CITY_ALIASES = {
    "milano": ["milano", "milan"], "roma": ["roma", "rome"], "torino": ["torino", "turin"],
    "firenze": ["firenze", "florence"], "napoli": ["napoli", "naples"],
    "venezia": ["venezia", "venice"], "genova": ["genova", "genoa"], "bologna": ["bologna"],
    "padova": ["padova", "padua"], "verona": ["verona"], "bari": ["bari"], "trieste": ["trieste"],
    "monaco": ["monaco", "munich"], "londra": ["londra", "london"], "parigi": ["parigi", "paris"],
    "vienna": ["vienna", "wien"], "zurigo": ["zurigo", "zurich"], "lisbona": ["lisbona", "lisbon"],
    "madrid": ["madrid"], "barcellona": ["barcellona", "barcelona"], "berlino": ["berlino", "berlin"],
    "amsterdam": ["amsterdam"], "dublino": ["dublino", "dublin"], "bruxelles": ["bruxelles", "brussels"],
}
_ITALIAN_CITIES = {"milano", "roma", "torino", "firenze", "napoli", "venezia", "genova", "bologna",
                   "padova", "verona", "bari", "trieste"}

_SECTOR_KEYWORDS = {
    "Finance / Banking": ["financ", "bank", "banc", "insurance", "assicur"],
    "Gambling / Betting": ["gambling", "betting", "casino", "scommess"],
    "Tobacco": ["tobacco", "tabacc"],
    "Defense / Arms": ["defense", "defence", "military", "difesa", "armament", "weapon"],
    "Oil & Gas": ["oil &", "oil and", "petrol", "gas natural", "energy and gas"],
}


# ─── lettura e normalizzazione ───────────────────────────────────────────────

def _list(value) -> list:
    if value is None:
        return []
    if isinstance(value, str):
        return [p.strip() for p in re.split(r"[,\n;]", value) if p.strip()]
    return [str(v).strip() for v in value if str(v).strip()]


def normalize(raw: dict | None) -> dict:
    """Filtri completi e con tipi corretti: chiavi mancanti prendono il valore di default."""
    raw = raw if isinstance(raw, dict) else {}
    out = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULT_FILTERS.items()}
    for key in ("geo_areas", "work_modes", "company_sizes", "seniority", "job_types", "excluded_sectors"):
        out[key] = _list(raw.get(key))
    out["geo_areas"] = [a for a in out["geo_areas"] if a in GEO_AREAS]
    out["work_modes"] = [m for m in out["work_modes"] if m in WORK_MODES]
    out["company_sizes"] = [s for s in out["company_sizes"] if s in COMPANY_SIZES]
    out["seniority"] = [s for s in out["seniority"] if s in SENIORITY]
    out["job_types"] = [t for t in out["job_types"] if t in JOB_TYPES]
    out["cities"] = _list(raw.get("cities"))
    out["excluded_title_keywords"] = _list(raw.get("excluded_title_keywords"))
    out["excluded_keywords"] = _list(raw.get("excluded_keywords"))
    out["include_unknown_size"] = bool(raw.get("include_unknown_size", True))
    for key in ("min_salary", "max_age_days"):
        try:
            out[key] = max(int(raw.get(key) or 0), 0)
        except (TypeError, ValueError):
            out[key] = 0
    return out


def from_answers(answers: dict | None) -> dict:
    """
    Filtri iniziali ricavati dalle risposte dell'onboarding. L'utente li modifica poi
    dalla pagina Impostazioni. La modalita' di lavoro resta una preferenza (guida il
    ranking e le query), non un filtro: un filtro troppo stretto svuoterebbe il digest.
    """
    a = answers or {}
    size_map = {"startup": "small", "PMI": "medium", "corporate": "large"}
    sizes = [size_map[s] for s in _list(a.get("company_size")) if s in size_map]
    if "qualsiasi" in _list(a.get("company_size")):
        sizes = []
    keywords = _list(a.get("excluded_roles")) + _list(a.get("other_exclusions"))
    return normalize({
        "geo_areas": a.get("geo_areas"),
        "cities": a.get("cities"),
        "company_sizes": sizes,
        "min_salary": a.get("salary_min"),
        "excluded_keywords": keywords,
        "excluded_sectors": [s for s in _list(a.get("excluded_sectors")) if s in SECTORS],
    })


def summarize(filters: dict) -> list[str]:
    """Elenco di frasi brevi per mostrare i filtri attivi."""
    f = normalize(filters)
    parts = []
    where = [GEO_AREAS[a] for a in f["geo_areas"]] + f["cities"]
    if where:
        parts.append("Luogo: " + ", ".join(where))
    if f["work_modes"]:
        parts.append("Modalità: " + ", ".join(f["work_modes"]))
    if f["company_sizes"]:
        parts.append("Azienda: " + ", ".join(COMPANY_SIZES[s].split(" (")[0] for s in f["company_sizes"]))
    if f["min_salary"]:
        parts.append(f"Stipendio da {f['min_salary']:,} €".replace(",", "."))
    if f["seniority"]:
        parts.append("Livello: " + ", ".join(SENIORITY[s] for s in f["seniority"]))
    if f["job_types"]:
        parts.append("Contratto: " + ", ".join(JOB_TYPES[t] for t in f["job_types"]))
    if f["max_age_days"]:
        parts.append(MAX_AGE_CHOICES.get(f["max_age_days"], f"Ultimi {f['max_age_days']} giorni"))
    exclusions = f["excluded_title_keywords"] + f["excluded_keywords"] + f["excluded_sectors"]
    if exclusions:
        parts.append("Esclusioni: " + ", ".join(exclusions))
    return parts


# ─── geografia ───────────────────────────────────────────────────────────────

def _city_key(city: str) -> str:
    c = city.strip().lower()
    for key, names in _CITY_ALIASES.items():
        if c in names:
            return key
    return c


def city_terms(city: str) -> list[str]:
    """Tutte le grafie note di una citta' (Milano e Milan), in minuscolo."""
    key = _city_key(city)
    return _CITY_ALIASES.get(key, [city.strip().lower()])


def geo_terms(filters: dict) -> list[str]:
    f = normalize(filters)
    terms: list[str] = []
    for area in f["geo_areas"]:
        terms += _AREA_TERMS[area]
    for city in f["cities"]:
        terms += city_terms(city)
    return list(dict.fromkeys(t for t in terms if t))


def search_locations(filters: dict | None) -> list[tuple[str, str]]:
    """
    Dove cerca lo scraper: elenco di (localita', paese per Indeed). Senza filtro geografico
    resta l'Italia. Le query si alternano tra le localita', cosi' il tempo di ricerca non cresce.
    """
    f = normalize(filters)
    out: list[tuple[str, str]] = []
    for city in f["cities"]:
        key = _city_key(city)
        out.append((city, "italy" if key in _ITALIAN_CITIES else "worldwide"))
    if "italia" in f["geo_areas"]:
        out.append(("Italy", "italy"))
    if "europa" in f["geo_areas"]:
        out.append(("Europe", "worldwide"))
    return out or [("Italy", "italy")]


def parse_company_size(text) -> int | None:
    """Dimensione aziendale dal testo dell'annuncio ("51-200", "1,001 to 5,000"): il numero piu' alto."""
    if text is None:
        return None
    numbers = [int(re.sub(r"[.,]", "", m)) for m in re.findall(r"\d[\d.,]*", str(text))]
    numbers = [n for n in numbers if n > 0]
    return max(numbers) if numbers else None


# ─── SQL ─────────────────────────────────────────────────────────────────────

def _like(term: str) -> str:
    esc = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{esc}%"


def filter_clause(filters: dict | None) -> tuple[str, list]:
    """
    Frammento SQL ("AND ...") per una query con alias `j` (jobs). Restituisce (sql, parametri).
    Ogni condizione lascia passare gli annunci che non hanno il dato (luogo, stipendio,
    dimensione...): un dato mancante non e' una ragione per nascondere l'annuncio.
    """
    f = normalize(filters)
    clauses: list[str] = []
    params: list = []

    terms = geo_terms(f)
    if terms:
        clauses.append(
            "(j.location IS NULL OR btrim(j.location) = '' OR j.location ILIKE ANY(%s) "
            "OR (j.is_remote IS TRUE AND j.location ILIKE ANY(%s)))"
        )
        params += [[_like(t) for t in terms], ["%remote%", "%worldwide%", "%anywhere%"]]

    if f["work_modes"]:
        modes = {
            "ibrido": "(j.is_remote IS TRUE AND COALESCE(j.job_type, '') ILIKE '%%hybrid%%')",
            "remoto": "(j.is_remote IS TRUE AND COALESCE(j.job_type, '') NOT ILIKE '%%hybrid%%')",
            "in sede": "(j.is_remote IS NOT TRUE)",
        }
        clauses.append("(" + " OR ".join(modes[m] for m in f["work_modes"]) + ")")

    if f["company_sizes"]:
        size = "(j.metadata->>'company_size_max')::int"
        parts = [f"({size} BETWEEN {_SIZE_RANGES[s][0]} AND {_SIZE_RANGES[s][1]})" for s in f["company_sizes"]]
        if f["include_unknown_size"]:
            parts.append("(j.metadata->>'company_size_max') IS NULL")
        clauses.append("(" + " OR ".join(parts) + ")")

    if f["min_salary"]:
        # sotto 1000 il valore e' quasi certamente orario o mensile: non e' confrontabile con l'annuo
        clauses.append(
            "(COALESCE(j.salary_max, j.salary_min) IS NULL OR COALESCE(j.salary_max, j.salary_min) < 1000 "
            "OR COALESCE(j.salary_max, j.salary_min) >= %s)"
        )
        params.append(f["min_salary"])

    if f["seniority"]:
        tags = ["unspecified"] + [t for s in f["seniority"] for t in _SENIORITY_TAGS[s]]
        clauses.append("(COALESCE(j.heuristic_tags->>'seniority_level', 'unspecified') = ANY(%s))")
        params.append(tags)

    if f["job_types"]:
        clauses.append("(j.job_type IS NULL OR j.job_type ILIKE ANY(%s))")
        params.append([_like(t) for t in f["job_types"]])

    if f["max_age_days"]:
        clauses.append("COALESCE(j.date_posted, j.scraped_at::date) >= CURRENT_DATE - make_interval(days => %s)")
        params.append(f["max_age_days"])

    if f["excluded_title_keywords"]:
        clauses.append("NOT (j.title ILIKE ANY(%s))")
        params.append([_like(k) for k in f["excluded_title_keywords"]])

    if f["excluded_keywords"]:
        clauses.append("NOT (j.title ILIKE ANY(%s) OR COALESCE(j.company, '') ILIKE ANY(%s))")
        patterns = [_like(k) for k in f["excluded_keywords"]]
        params += [patterns, patterns]

    sector_terms = [t for s in f["excluded_sectors"] for t in _SECTOR_KEYWORDS.get(s, [])]
    if sector_terms:
        clauses.append("NOT COALESCE(j.metadata->>'company_industry', '') ILIKE ANY(%s)")
        params.append([_like(t) for t in sector_terms])

    if not clauses:
        return "", []
    return " AND " + " AND ".join(clauses), params


def _coerce_date(value):
    from datetime import date, datetime
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def matches_filters(job: dict, filters: dict | None, *, today=None) -> bool:
    """
    Valuta in Python le stesse regole di `filter_clause()` su un dizionario `job`.
    Un dato mancante sull'annuncio (luogo, stipendio, dimensione, livello) lascia passare
    l'annuncio, coerentemente con la query SQL.
    """
    from datetime import date, timedelta

    f = normalize(filters)
    ref_today = today or date.today()

    terms = geo_terms(f)
    if terms:
        loc_raw = (job.get("location") or "").strip()
        if loc_raw:
            loc_low = loc_raw.lower()
            is_remote = job.get("is_remote") is True
            remote_global = is_remote and any(
                w in loc_low for w in ("remote", "worldwide", "anywhere")
            )
            if not (any(t in loc_low for t in terms) or remote_global):
                return False

    if f["work_modes"]:
        is_remote = job.get("is_remote") is True
        jt_low = (job.get("job_type") or "").lower()
        mode_ok = False
        for mode in f["work_modes"]:
            if mode == "ibrido" and is_remote and "hybrid" in jt_low:
                mode_ok = True
            elif mode == "remoto" and is_remote and "hybrid" not in jt_low:
                mode_ok = True
            elif mode == "in sede" and not is_remote:
                mode_ok = True
        if not mode_ok:
            return False

    if f["company_sizes"]:
        meta = job.get("metadata") if isinstance(job.get("metadata"), dict) else {}
        raw_size = meta.get("company_size_max")
        if raw_size is None:
            if not f["include_unknown_size"]:
                return False
        else:
            try:
                size_val = int(raw_size)
            except (TypeError, ValueError):
                if not f["include_unknown_size"]:
                    return False
            else:
                if not any(_SIZE_RANGES[s][0] <= size_val <= _SIZE_RANGES[s][1] for s in f["company_sizes"]):
                    return False

    if f["min_salary"]:
        sal = job.get("salary_max") if job.get("salary_max") is not None else job.get("salary_min")
        if sal is not None:
            try:
                sal_val = float(sal)
            except (TypeError, ValueError):
                sal_val = None
            if sal_val is not None and sal_val >= 1000 and sal_val < f["min_salary"]:
                return False

    if f["seniority"]:
        tags = job.get("heuristic_tags") if isinstance(job.get("heuristic_tags"), dict) else {}
        level = tags.get("seniority_level") or "unspecified"
        allowed = {"unspecified"} | {t for s in f["seniority"] for t in _SENIORITY_TAGS[s]}
        if level not in allowed:
            return False

    if f["job_types"]:
        jt = job.get("job_type")
        if jt is not None:
            jt_low = str(jt).lower()
            if not any(t.lower() in jt_low for t in f["job_types"]):
                return False

    if f["max_age_days"]:
        post_date = _coerce_date(job.get("date_posted")) or _coerce_date(job.get("scraped_at"))
        if post_date is None or post_date < ref_today - timedelta(days=f["max_age_days"]):
            return False

    title_low = (job.get("title") or "").lower()
    if f["excluded_title_keywords"]:
        if any(k.lower() in title_low for k in f["excluded_title_keywords"]):
            return False

    if f["excluded_keywords"]:
        company_low = (job.get("company") or "").lower()
        if any(k.lower() in title_low or k.lower() in company_low for k in f["excluded_keywords"]):
            return False

    sector_terms = [t for s in f["excluded_sectors"] for t in _SECTOR_KEYWORDS.get(s, [])]
    if sector_terms:
        meta = job.get("metadata") if isinstance(job.get("metadata"), dict) else {}
        industry_low = (meta.get("company_industry") or "").lower()
        if any(t in industry_low for t in sector_terms):
            return False

    return True
