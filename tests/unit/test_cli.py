from __future__ import annotations

import json

import pytest

import parkapi.cli as cli
from parkapi.commands import build_signature, _describe_changes
from parkapi.errors import NetworkError


class _ExplodingClient:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def fetch_sources(self):
        raise NetworkError(
            "Netzwerkfehler beim Abruf der Datenquelle.",
            next_step="Nächster Schritt: Verbindung prüfen und erneut versuchen.",
        )


def test_version_and_help_exit_zero(capsys):
    assert cli.main(["--version"]) == 0
    assert "parkapi 0.1.0" in capsys.readouterr().out
    assert cli.main(["--help"]) == 0
    assert "suche" in capsys.readouterr().out
    for command in ("suche", "zeige", "quellen", "watch"):
        assert cli.main([command, "--help"]) == 0
        capsys.readouterr()
    assert cli.main([]) == 0
    assert "usage:" in capsys.readouterr().out


def test_invalid_filter_json_is_usage_error_without_network(monkeypatch, capsys):
    def _forbidden(*args, **kwargs):
        raise AssertionError("Kein Netzwerkzugriff vor der Validierung erlaubt")

    monkeypatch.setattr(cli, "ParkapiClient", _forbidden)
    code = cli.main(
        ["--json", "suche", "48.7758,9.1829", "--zweck", "schiff"]
    )
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    data = json.loads(captured.err)
    assert data["error"]["code"] == "usage"
    assert data["error"]["next_step"].startswith("Nächster Schritt:")
    assert '"anzahl": 0' not in captured.out + captured.err


def test_network_error_exit_3_without_traceback(monkeypatch, capsys):
    monkeypatch.setattr(cli, "ParkapiClient", lambda: _ExplodingClient())
    code = cli.main(["quellen", "--json"])
    captured = capsys.readouterr()
    assert code == 3
    assert captured.out == ""
    data = json.loads(captured.err)
    assert data["error"]["code"] == "netzwerk"
    assert "Traceback" not in captured.err


def test_unknown_command_json_error(monkeypatch, capsys):
    monkeypatch.setattr(
        cli,
        "ParkapiClient",
        lambda: (_ for _ in ()).throw(AssertionError("kein Netz")),
    )
    code = cli.main(["--json", "quatsch"])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert "error" in json.loads(captured.err)


def test_watch_signature_ignores_volatile_timestamps():
    first = {
        "id": 402,
        "name": "Parkgarage Landesbibliothek",
        "has_realtime_data": True,
        "realtime_opening_status": "OPEN",
        "realtime_free_capacity": 104,
        "realtime_data_updated_at": "2026-12-24T08:31:35Z",
        "modified_at": "2026-12-24T08:31:35Z",
    }
    second = dict(
        first,
        realtime_data_updated_at="2026-12-24T08:41:35Z",
        modified_at="2026-12-24T08:41:35Z",
    )
    sig_first = build_signature(first, 50)
    sig_second = build_signature(second, 50)
    assert sig_first == sig_second
    assert _describe_changes(sig_first, sig_second) == []
    assert sig_first["below_threshold"] is False
    changed = build_signature(dict(first, realtime_free_capacity=40), 50)
    assert changed["below_threshold"] is True
    changes = _describe_changes(sig_first, changed)
    assert any("Freie Plätze" in line for line in changes)
    assert any("Schwellenstatus" in line for line in changes)


def test_describe_threshold_transition_from_unset_to_false():
    previous = {
        "id": 402,
        "opening_status": "UNKNOWN",
        "has_realtime_data": True,
        "realtime_free_capacity": 184,
        "below_threshold": None,
    }
    current = dict(previous, below_threshold=False)
    changes = _describe_changes(previous, current)
    assert changes == ["Schwellenstatus: nicht gesetzt -> nein"]


def test_emit_success_pipe_writes_only_json(capsys):
    payload = {"befehl": "suche", "anzahl": 1, "items": [{"name": "Test"}]}
    cli._emit_success(payload, ["Test", "1 frei / 2 Plätze"], False)
    captured = capsys.readouterr()
    assert json.loads(captured.out) == payload
    assert captured.err == ""
