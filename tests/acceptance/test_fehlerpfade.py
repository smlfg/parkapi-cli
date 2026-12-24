from __future__ import annotations

import pytest

from helpers import (
    FakeServer,
    REPO_ROOT,
    assert_no_external_net,
    fixture,
    make_spec,
    route,
    run_tool,
)

FORMS = [
    ("404", 404, "application/json", fixture("not_found_404.json")),
    ("410", 410, "application/json", fixture("not_found_410.json")),
    ("302", 302, "text/html; charset=utf-8", fixture("redirect_302.html")),
    ("text/html", 200, "text/html; charset=utf-8", fixture("wrong_type_200.html")),
]

COMMANDS = [
    ("suche", ["suche", "48.7758,9.1829"], "/parking-sites"),
    ("zeige", ["zeige", "99999999"], "/parking-sites/99999999"),
    ("quellen", ["quellen"], "/sources"),
    (
        "watch",
        ["watch", "99999999", "--state", "{state_path}"],
        "/parking-sites/99999999",
    ),
]


@pytest.mark.parametrize("command_id,base_args,target_path", COMMANDS)
@pytest.mark.parametrize("form_id,status,content_type,response", FORMS)
def test_unknown_identifier_error_forms(
    command_id,
    base_args,
    target_path,
    form_id,
    status,
    content_type,
    response,
    tmp_path,
):
    spec = make_spec(
        [
            route(
                target_path,
                response,
                status=status,
                content_type=content_type,
            )
        ]
    )
    args = [
        arg.replace("{state_path}", str(tmp_path / "watch.json")) for arg in base_args
    ]
    with FakeServer(spec, REPO_ROOT) as server:
        result = run_tool(args, server.base_url, tmp_path)
        assert server.requests, "Fake-Server wurde nicht angefragt"
    assert result.returncode == 1, (
        f"{command_id} mit Form {form_id} ({status}, {content_type}) lieferte "
        f"Exit {result.returncode} statt 1\n{result.combined}"
    )
    text = result.combined
    assert "nicht gefunden" in text.lower(), f"Keine 'nicht gefunden'-Meldung:\n{text}"
    assert "nächster schritt" in text.lower(), f"Kein nächster Schritt:\n{text}"
    assert "Traceback (most recent call last)" not in text
    assert_no_external_net(result)
