from __future__ import annotations

import json
from pathlib import Path

import pytest

from parkapi.client import (
    ParkapiClient,
    extract_next_cursor,
    validate_site_detail,
    validate_site_list,
)
from parkapi.errors import SourceError, UsageError
from parkapi.client import configured_base_url

REPO_ROOT = Path(__file__).resolve().parents[2]
UX_FIXTURES = REPO_ROOT / "tests" / "fixtures" / "ux"
ACCEPTANCE_FIXTURES = REPO_ROOT / "tests" / "fixtures" / "acceptance"


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_validate_site_list_on_live_fixtures():
    for name in (
        "sites_stuttgart.json",
        "sites_mannheim_page1.json",
        "sites_mannheim_page2.json",
        "sites_ulm_bike.json",
        "sources.json",
    ):
        data = validate_site_list(_load(UX_FIXTURES / name))
        assert isinstance(data["items"], list)


def test_validate_empty_list_is_valid():
    data = validate_site_list(_load(ACCEPTANCE_FIXTURES / "empty_sites.json"))
    assert data["items"] == []
    assert data["total_count"] == 0


def test_validate_hint_response_is_source_error():
    hint = _load(ACCEPTANCE_FIXTURES / "hint_validation_200.json")
    with pytest.raises(SourceError) as excinfo:
        validate_site_list(hint)
    assert "Hinweis" in excinfo.value.message
    assert "nächster schritt" in excinfo.value.next_step.lower()


def test_validate_site_detail_accepts_fixture_and_rejects_hint():
    item = validate_site_detail(_load(UX_FIXTURES / "site_402.json"))
    assert item["id"] == 402
    assert item["name"] == "Parkgarage Landesbibliothek"
    with pytest.raises(SourceError):
        validate_site_detail({"error": {"code": "not_found", "message": "weg"}})
    with pytest.raises(SourceError):
        validate_site_detail(json.loads("[]"))


def test_extract_next_cursor_prefers_next_id_and_reads_next_path():
    page1 = _load(UX_FIXTURES / "sites_mannheim_page1.json")
    assert extract_next_cursor(page1) == "47475"
    assert extract_next_cursor({"next_path": "/x/y?source_uid=a&start=123"}) == "123"
    assert extract_next_cursor({}) is None
    assert extract_next_cursor(_load(UX_FIXTURES / "sites_mannheim_page2.json")) == "55483"


def test_configured_base_url_validation(monkeypatch):
    monkeypatch.setenv("PARKAPI_BASE_URL", "https://beispiel.invalid/api/")
    assert configured_base_url("PARKAPI_BASE_URL", "https://default.invalid") == (
        "https://beispiel.invalid/api"
    )
    monkeypatch.setenv("PARKAPI_BASE_URL", "kein-url")
    with pytest.raises(UsageError):
        configured_base_url("PARKAPI_BASE_URL", "https://default.invalid")
    monkeypatch.setenv("PARKAPI_BASE_URL", "")
    with pytest.raises(UsageError):
        configured_base_url("PARKAPI_BASE_URL", "https://default.invalid")


def test_fetch_name_matches_retries_case_and_umlaut_variants():
    sites = [
        {"id": 402, "name": "Parkgarage Landesbibliothek"},
        {"id": 41787, "name": "Bülow Carre"},
    ]
    calls: list[str] = []

    def fake_get_site_list(params):
        calls.append(params["name"])
        items = [item for item in sites if params["name"] in item["name"]]
        return {"items": items, "total_count": len(items)}

    client = ParkapiClient(
        base_url="https://example.invalid",
        geo_base_url="https://example.invalid",
    )
    try:
        client.get_site_list = fake_get_site_list  # type: ignore[method-assign]
        assert [item["id"] for item in client.fetch_name_matches("LANDESBIBLIOTHEK")] == [
            402
        ]
        assert [
            item["id"] for item in client.fetch_name_matches("parkgarage landesbibliothek")
        ] == [402]
        assert [item["id"] for item in client.fetch_name_matches("Buelow Carre")] == [
            41787
        ]
    finally:
        client.close()
    assert calls
