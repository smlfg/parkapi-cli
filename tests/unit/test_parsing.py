from __future__ import annotations

import json
from pathlib import Path

import pytest

from parkapi.errors import UsageError
from parkapi.parsing import (
    format_detail_lines,
    format_free_line,
    format_timestamp,
    name_matches,
    name_query_variants,
    normalize_text,
    parse_coordinates,
    site_matches,
    sort_sites,
)

UX_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "ux"
ACCEPTANCE_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "acceptance"


def _load(name: str):
    base = ACCEPTANCE_FIXTURES if name.startswith("sites_filter_") else UX_FIXTURES
    return json.loads((base / name).read_text(encoding="utf-8"))


def test_normalize_text_umlauts_and_punctuation():
    assert normalize_text("Münchener Straße") == "muenchener strasse"
    assert normalize_text("Muenchener Strasse") == "muenchener strasse"
    assert normalize_text("  Parkgarage  Landesbibliothek! ") == (
        "parkgarage landesbibliothek"
    )


def test_name_matches_contains_without_foreign_similarity():
    assert name_matches("Landesbibliothek", "Parkgarage Landesbibliothek")
    assert name_matches("Muenchener", "Münchener Freiheit")
    assert not name_matches("Hno Arzt", "Zahnarzt")
    assert not name_matches("Hno Arzt", "Zahnarztpraxis")


def test_parse_coordinates_valid_and_invalid():
    lat, lon, lat_s, lon_s = parse_coordinates("48.7758,9.1829")
    assert (lat, lon) == (48.7758, 9.1829)
    assert (lat_s, lon_s) == ("48.7758", "9.1829")
    assert parse_coordinates("Stuttgart, Deutschland") is None
    with pytest.raises(UsageError):
        parse_coordinates("999,9")
    with pytest.raises(UsageError):
        parse_coordinates("48.7,abc")


def test_site_filters_match_fixture_items():
    page1 = _load("sites_filter_page1.json")["items"]
    page2 = _load("sites_filter_page2.json")["items"]
    all_items = page1 + page2

    realtime = [i for i in all_items if site_matches(i, echtzeit=True)]
    assert len(realtime) == 7
    assert all(i["has_realtime_data"] is True for i in realtime)

    free_min = [
        i
        for i in all_items
        if site_matches(i, frei_min=200)
    ]
    assert len(free_min) == 3

    charging = [i for i in all_items if site_matches(i, ladeplatz=True)]
    assert len(charging) == 5
    disabled = [i for i in all_items if site_matches(i, barrierefrei=True)]
    assert len(disabled) == 5
    high = [i for i in all_items if site_matches(i, min_hoehe=190)]
    assert len(high) == 9
    underground = [i for i in all_items if site_matches(i, typ="tiefgarage")]
    assert len(underground) == 6
    car_parks = [i for i in all_items if site_matches(i, typ="parkhaus")]
    assert len(car_parks) == 8
    parking_lots = [i for i in all_items if site_matches(i, typ="parkplatz")]
    assert len(parking_lots) == 2
    bikes = [i for i in all_items if site_matches(i, zweck="fahrrad")]
    assert len(bikes) == 4
    assert all(i["purpose"] == "BIKE" for i in bikes)


def test_sort_sites_realtime_known_first_by_free_descending_without_coordinates():
    items = _load("sites_filter_page1.json")["items"]
    ordered = sort_sites(items)
    assert ordered[0]["id"] == 9001
    assert ordered[0]["realtime_free_capacity"] == 250
    assert ordered[1]["id"] == 9005
    assert ordered[2]["id"] == 9007
    assert ordered[3]["id"] == 9002


def test_sort_sites_realtime_first_then_distance_with_coordinates():
    items = _load("sites_stuttgart.json")["items"]
    ordered = sort_sites(items, (48.7758, 9.1829))
    assert ordered[0]["id"] == 402
    assert ordered[0]["name"] == "Parkgarage Landesbibliothek"


def test_format_detail_site_402():
    item = _load("site_402.json")
    lines = format_detail_lines(item)
    text = "\n".join(lines)
    assert lines[0] == "Parkgarage Landesbibliothek"
    assert "104 frei / 266 Plätze" in lines
    assert "Auslastung: 61 %" in lines
    assert "Öffnungsstatus: UNKNOWN" in lines
    assert "Einfahrthöhe: 200 cm" in lines
    assert "Ladesäulen: 32" in lines
    assert "Behindertenparkplätze: 4" in lines
    assert "Frauenparkplätze: 33" in lines
    assert "Aktualisiert: 24.12.2026 09:31:35 (Europe/Berlin)" in lines
    assert "Koordinaten: 48.7772151, 9.1843155" in lines
    assert "Web: https://www.pbw.de/?menu=parkplatz-finder&search=*244" in lines
    assert "ID: 402" in lines
    assert "Typ: UNDERGROUND (Zweck: CAR)" in text


def test_format_free_line_variants():
    assert format_free_line(
        {"realtime_free_capacity": 104, "capacity": 266}
    ) == "104 frei / 266 Plätze"
    assert format_free_line(
        {"realtime_free_capacity": None, "capacity": 116}
    ) == "keine Echtzeitdaten / 116 Plätze"
    assert format_free_line(
        {"realtime_free_capacity": None, "capacity": None}
    ) == "keine Echtzeitdaten / Kapazität unbekannt"


def test_format_timestamp_handles_missing_and_invalid():
    assert format_timestamp("2026-12-24T08:31:35Z") == "24.12.2026 09:31:35"
    assert format_timestamp(None) == "unbekannt"
    assert format_timestamp("kein-datum") == "unbekannt"


def test_name_query_variants_cover_case_and_umlauts():
    assert "Parkgarage Landesbibliothek" in name_query_variants(
        "parkgarage landesbibliothek"
    )
    assert "Landesbibliothek" in name_query_variants("LANDESBIBLIOTHEK")
    assert "Bülow Carre" in name_query_variants("Buelow Carre")
    assert "Muenchener Freiheit" in name_query_variants("Münchener Freiheit")
