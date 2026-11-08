"""Filtri del digest: normalizzazione, geografia, dimensione azienda e SQL generato."""
from ranking.filters import (
    city_terms, filter_clause, from_answers, geo_terms, normalize, parse_company_size,
    search_locations, summarize,
)


def test_empty_filters_add_no_sql():
    assert filter_clause({}) == ("", [])
    assert filter_clause(None) == ("", [])


def test_normalize_drops_unknown_values_and_fills_defaults():
    f = normalize({"geo_areas": ["italia", "marte"], "min_salary": "30000", "cities": "Milano, Torino"})
    assert f["geo_areas"] == ["italia"]
    assert f["min_salary"] == 30000
    assert f["cities"] == ["Milano", "Torino"]
    assert f["include_unknown_size"] is True


def test_city_aliases_cover_italian_and_english_names():
    assert set(city_terms("Milano")) == {"milano", "milan"}
    assert "milan" in geo_terms({"cities": ["Milano"]})
    assert "rome" in geo_terms({"cities": "Roma"})


def test_europe_area_includes_italy_and_other_countries():
    terms = geo_terms({"geo_areas": ["europa"]})
    assert "italy" in terms and "germany" in terms and "france" in terms


def test_geo_filter_uses_parameters_not_string_building():
    sql, params = filter_clause({"cities": ["Milano"]})
    assert "ILIKE ANY" in sql
    assert "%milan%" in params[0]
    assert "milan" not in sql


def test_search_locations_default_is_italy():
    assert search_locations({}) == [("Italy", "italy")]


def test_search_locations_for_cities_and_areas():
    places = search_locations({"cities": ["Milano", "Parigi"], "geo_areas": ["europa"]})
    assert places[0] == ("Milano", "italy")
    assert places[1] == ("Parigi", "worldwide")
    assert ("Europe", "worldwide") in places


def test_parse_company_size_takes_the_largest_number():
    assert parse_company_size("51-200") == 200
    assert parse_company_size("1,001 to 5,000 employees") == 5000
    assert parse_company_size("10,001+") == 10001
    assert parse_company_size(None) is None
    assert parse_company_size("sconosciuta") is None


def test_company_size_can_keep_or_drop_unknown():
    keep, _ = filter_clause({"company_sizes": ["large"], "include_unknown_size": True})
    drop, _ = filter_clause({"company_sizes": ["large"], "include_unknown_size": False})
    assert "IS NULL" in keep
    assert "IS NULL" not in drop


def test_salary_filter_never_hides_jobs_without_salary():
    sql, params = filter_clause({"min_salary": 40000})
    assert "IS NULL" in sql
    assert params == [40000]


def test_every_placeholder_has_a_parameter():
    f = {
        "geo_areas": ["europa"], "cities": ["Milano"], "work_modes": ["remoto", "ibrido"],
        "company_sizes": ["small"], "min_salary": 30000, "seniority": ["senior"],
        "job_types": ["fulltime"], "max_age_days": 7, "excluded_keywords": ["stage", "sales"],
        "excluded_sectors": ["Tobacco"],
    }
    sql, params = filter_clause(f)
    # %% e' un percento letterale (ILIKE '%%hybrid%%'): non conta come segnaposto
    assert sql.replace("%%", "").count("%s") == len(params)


def test_from_answers_turns_onboarding_into_filters():
    f = from_answers({
        "geo_areas": ["italia"], "cities": "Milano", "company_size": ["PMI", "corporate"],
        "salary_min": 35000, "excluded_roles": "Sales Manager, Support",
        "excluded_sectors": ["Tobacco", "Altro"],
    })
    assert f["geo_areas"] == ["italia"] and f["cities"] == ["Milano"]
    assert f["company_sizes"] == ["medium", "large"]
    assert f["min_salary"] == 35000
    assert f["excluded_keywords"] == ["Sales Manager", "Support"]
    assert f["excluded_sectors"] == ["Tobacco"]


def test_any_company_size_means_no_filter():
    assert from_answers({"company_size": ["qualsiasi"]})["company_sizes"] == []


def test_summarize_lists_only_active_filters():
    assert summarize({}) == []
    parts = summarize({"geo_areas": ["italia"], "min_salary": 30000})
    assert parts[0] == "Luogo: Italia"
    assert any("30.000" in p for p in parts)
