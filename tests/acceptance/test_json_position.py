from __future__ import annotations

import pytest

from helpers import (
    FakeServer,
    REPO_ROOT,
    assert_no_external_net,
    load_ux_spec,
    parse_single_json_object,
    run_tool,
)

SPEC = load_ux_spec()


def _args(command: str, tmp_path) -> list[str]:
    if command == "suche":
        return ["suche", "48.7758,9.1829", "--limit", "5"]
    if command == "zeige":
        return ["zeige", "402"]
    if command == "quellen":
        return ["quellen", "--limit", "5"]
    if command == "watch":
        return ["watch", "402", "--state", str(tmp_path / "watch.json")]
    raise AssertionError(command)


POSITIONS = ["before", "after"]
COMMANDS = ["suche", "zeige", "quellen", "watch"]


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("position", POSITIONS)
def test_json_before_and_after_subcommand_in_pty(command, position, tmp_path):
    base_args = _args(command, tmp_path)
    if position == "before":
        args = ["--json", *base_args]
    else:
        args = [*base_args, "--json"]
    with FakeServer(SPEC, REPO_ROOT) as server:
        result = run_tool(args, server.base_url, tmp_path, use_pty=True)
    assert result.returncode == 0, (
        f"`parkapi {' '.join(args)}` im TTY endete mit {result.returncode}\n"
        f"{result.combined}"
    )
    assert_no_external_net(result)
    data = parse_single_json_object(result.stdout)
    assert isinstance(data, dict)
    assert "Traceback (most recent call last)" not in result.combined
