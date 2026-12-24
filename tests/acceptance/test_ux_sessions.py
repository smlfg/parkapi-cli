from __future__ import annotations

import shlex

import pytest

from helpers import (
    FakeServer,
    REPO_ROOT,
    assert_no_external_net,
    load_ux_spec,
    run_tool,
    session_commands,
    session_exit,
    session_expects,
)

SPEC = load_ux_spec()
SESSIONS = SPEC.sessions


@pytest.mark.parametrize(
    "session",
    SESSIONS,
    ids=[f"{index}-{session.title}" for index, session in enumerate(SESSIONS)],
)
def test_ux_session(session, tmp_path):
    tool_commands = session_commands(session)
    expected_outputs = session_expects(session)
    expected_exit = session_exit(session)
    assert tool_commands, f"Sitzung {session.title!r} hat keinen Tool-Befehl"
    combined = ""
    with FakeServer(SPEC, REPO_ROOT) as server:
        for command in tool_commands:
            argv = shlex.split(command)
            assert argv[0] == SPEC.meta["tool"], f"Unerwarteter Befehl: {command!r}"
            result = run_tool(
                argv[1:], server.base_url, tmp_path, use_pty=True
            )
            combined += result.stdout + result.stderr
            assert result.returncode == expected_exit, (
                f"`{command}` endete mit Exit {result.returncode}, erwartet {expected_exit}\n"
                f"{result.output if hasattr(result, 'output') else result.combined}"
            )
            assert_no_external_net(result)
        assert server.requests, "Am Fake-Server kam kein Request an"
    for expected in expected_outputs:
        assert expected in combined, (
            f"Sitzung {session.title!r}: erwartete Ausgabe {expected!r} fehlt\n{combined}"
        )
    assert "Traceback (most recent call last)" not in combined
