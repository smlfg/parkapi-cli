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

PAGE1 = fixture("sites_filter_page1.json")
PAGE2 = fixture("sites_filter_page2.json")


def _paged_spec():
    return make_spec(
        [
            route(
                "/parking-sites",
                PAGE2,
                query_contains="start=",
                content_type="application/json",
            ),
            route(
                "/parking-sites",
                PAGE1,
                content_type="application/json",
            ),
        ]
    )


def _has_charging(item: dict) -> bool:
    return any(
        entry.get("type") == "CHARGING" and (entry.get("capacity") or 0) > 0
        for entry in (item.get("restrictions") or [])
    )


def _has_disabled(item: dict) -> bool:
    return any(
        entry.get("type") == "DISABLED" and (entry.get("capacity") or 0) > 0
        for entry in (item.get("restrictions") or [])
    )


FILTER_CASES = [
    (
        "echtzeit",
        ["--echtzeit"],
        5,
        lambda item: item.get("has_realtime_data") is True,
    ),
    (
        "frei-min",
        ["--frei-min", "200"],
        3,
        lambda item: item.get("realtime_free_capacity") is not None
        and item.get("realtime_free_capacity") >= 200,
    ),
    ("ladeplatz", ["--ladeplatz"], 4, _has_charging),
    ("barrierefrei", ["--barrierefrei"], 4, _has_disabled),
    (
        "min-hoehe",
        ["--min-hoehe", "190"],
        5,
        lambda item: item.get("max_height") is not None
        and item.get("max_height") >= 190,
    ),
    (
        "typ-tiefgarage",
        ["--typ", "tiefgarage"],
        5,
        lambda item: item.get("type") == "UNDERGROUND",
    ),
    (
        "typ-parkhaus",
        ["--typ", "parkhaus"],
        6,
        lambda item: item.get("type") == "CAR_PARK",
    ),
    (
        "typ-parkplatz",
        ["--typ", "parkplatz"],
        2,
        lambda item: item.get("type") in {"OFF_STREET_PARKING_GROUND", "ON_STREET"},
    ),
    (
        "zweck-fahrrad",
        ["--zweck", "fahrrad"],
        3,
        lambda item: item.get("purpose") == "BIKE",
    ),
]


@pytest.mark.parametrize(
    "filter_id,filter_args,limit,matches",
    FILTER_CASES,
    ids=[case[0] for case in FILTER_CASES],
)
def test_filter_before_limit_loads_next_page(
    filter_id, filter_args, limit, matches, tmp_path
):
    spec = _paged_spec()
    args = [
        "suche",
        "--quelle",
        "filtertest",
        *filter_args,
        "--limit",
        str(limit),
        "--json",
    ]
    with FakeServer(spec, REPO_ROOT) as server:
        result = run_tool(args, server.base_url, tmp_path)
        start_requests = [r for r in server.requests if "start=" in r.query]
    assert result.returncode == 0, f"Filter {filter_id} endete mit {result.returncode}\n{result.combined}"
    assert_no_external_net(result)
    assert start_requests, (
        f"Filter {filter_id}: Seite 2 wurde nicht über start= nachgeladen"
    )
    data = parse_single_json_object(result.stdout)
    assert data["anzahl"] == limit, (
        f"Filter {filter_id}: anzahl {data.get('anzahl')} statt {limit} bei --limit"
    )
    items = data["items"]
    assert len(items) == limit
    assert len({item["id"] for item in items}) == limit
    for item in items:
        assert matches(item), f"Filter {filter_id} verletzt durch Treffer {item!r}"


def test_limit_without_filter_over_two_pages_is_unique(tmp_path):
    spec = _paged_spec()
    limit = 15
    with FakeServer(spec, REPO_ROOT) as server:
        result = run_tool(
            ["suche", "--quelle", "filtertest", "--limit", str(limit), "--json"],
            server.base_url,
            tmp_path,
        )
        assert any("start=" in r.query for r in server.requests)
    assert result.returncode == 0, result.combined
    assert_no_external_net(result)
    data = parse_single_json_object(result.stdout)
    assert data["anzahl"] == limit
    ids = [item["id"] for item in data["items"]]
    assert len(ids) == limit
    assert len(set(ids)) == limit
    assert set(ids).issubset(set(range(9001, 9021)))
