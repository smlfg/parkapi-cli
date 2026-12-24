from __future__ import annotations

import json

import pytest

from helpers import (
    FakeServer,
    REPO_ROOT,
    assert_no_external_net,
    fixture,
    make_spec,
    parse_single_json_object,
    route,
    run_tool,
)

EMPTY_SITES = fixture("empty_sites.json")
EMPTY_SOURCES = fixture("empty_sources.json")
HINT_HTML = fixture("hint_too_many.html")
HINT_VALIDATION = fixture("hint_validation_200.json")
HINT_DETAIL = fixture("hint_detail_200.html")


def test_suche_empty_result_is_zero(tmp_path):
    spec = make_spec([route("/parking-sites", EMPTY_SITES)])
    with FakeServer(spec, REPO_ROOT) as server:
        result = run_tool(
            ["suche", "48.7758,9.1829", "--json"],
            server.base_url,
            tmp_path,
        )
    assert result.returncode == 0, result.combined
    assert_no_external_net(result)
    data = parse_single_json_object(result.stdout)
    assert data["anzahl"] == 0
    assert data["items"] == []


def test_quellen_empty_result_is_zero(tmp_path):
    spec = make_spec([route("/sources", EMPTY_SOURCES)])
    with FakeServer(spec, REPO_ROOT) as server:
        result = run_tool(["quellen", "--json"], server.base_url, tmp_path)
    assert result.returncode == 0, result.combined
    assert_no_external_net(result)
    data = parse_single_json_object(result.stdout)
    assert data["anzahl"] == 0
    assert data["items"] == []


@pytest.mark.parametrize(
    "command_id,args,target_path,response,content_type",
    [
        (
            "suche",
            ["suche", "48.7758,9.1829", "--json"],
            "/parking-sites",
            HINT_HTML,
            "text/html; charset=utf-8",
        ),
        (
            "quellen",
            ["quellen", "--json"],
            "/sources",
            HINT_VALIDATION,
            "application/json",
        ),
        (
            "watch",
            ["watch", "402", "--state", "{state_path}", "--json"],
            "/parking-sites/402",
            HINT_DETAIL,
            "text/html; charset=utf-8",
        ),
    ],
)
def test_source_hint_in_200_body_is_error_not_empty(
    command_id, args, target_path, response, content_type, tmp_path
):
    spec = make_spec(
        [route(target_path, response, status=200, content_type=content_type)]
    )
    resolved_args = [
        arg.replace("{state_path}", str(tmp_path / "watch.json")) for arg in args
    ]
    with FakeServer(spec, REPO_ROOT) as server:
        result = run_tool(resolved_args, server.base_url, tmp_path)
        if command_id == "watch":
            assert not (tmp_path / "watch.json").exists()
        assert server.requests, "Fake-Server wurde nicht angefragt"
    assert result.returncode != 0, (
        f"{command_id} meldete bei Quellhinweis Exit 0\n{result.combined}"
    )
    assert "nächster schritt" in result.combined.lower(), result.combined
    assert "Traceback (most recent call last)" not in result.combined
    assert "keine neuen" not in result.combined.lower()
    assert result.stdout.strip() == "", (
        f"{command_id}: stdout muss bei --json-Fehler leer sein: {result.stdout!r}"
    )
    error_data = parse_single_json_object(result.stderr)
    assert "error" in error_data
    assert error_data != {"anzahl": 0}
    assert '"anzahl": 0' not in result.combined
    assert_no_external_net(result)


INVALID_CASES = [
    ("zweck", ["suche", "48.7758,9.1829", "--zweck", "schiff", "--json"]),
    ("typ", ["suche", "48.7758,9.1829", "--typ", "rakete", "--json"]),
    ("radius", ["suche", "48.7758,9.1829", "--radius", "-5", "--json"]),
    ("limit", ["suche", "48.7758,9.1829", "--limit", "0", "--json"]),
    ("quellen-limit", ["quellen", "--limit", "0", "--json"]),
]


@pytest.mark.parametrize(
    "case_id,args", INVALID_CASES, ids=[case[0] for case in INVALID_CASES]
)
def test_invalid_filter_value_is_usage_not_empty(case_id, args, tmp_path):
    spec = make_spec([route("/parking-sites", EMPTY_SITES), route("/sources", EMPTY_SOURCES)])
    with FakeServer(spec, REPO_ROOT) as server:
        result = run_tool(args, server.base_url, tmp_path)
        assert not server.requests, (
            f"{case_id}: ungültiger Filterwert löste vor der Validierung einen Request aus"
        )
    assert result.returncode == 2, (
        f"{case_id}: Exit {result.returncode} statt 2\n{result.combined}"
    )
    assert result.stdout.strip() == ""
    assert "nächster schritt" in result.combined.lower(), result.combined
    assert '"anzahl": 0' not in result.combined
    assert "Traceback (most recent call last)" not in result.combined
    error_data = json.loads(result.stderr.strip())
    assert isinstance(error_data, dict)
    assert "error" in error_data
    assert_no_external_net(result)
