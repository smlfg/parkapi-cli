from __future__ import annotations

import json
import os
import pty
import select
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = REPO_ROOT / "tests" / "harness"
ACCEPTANCE_FIXTURES = Path("tests/fixtures/acceptance")

if str(HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(HARNESS_DIR))

from fake_server import FakeServer
from ux_spec import Route, Step, UxSpec, commands as ux_commands, parse as parse_ux


@dataclass
class ToolResult:
    returncode: int
    stdout: str
    stderr: str
    netlog: Path

    @property
    def combined(self) -> str:
        return self.stdout + self.stderr


def load_ux_spec() -> UxSpec:
    spec = parse_ux(REPO_ROOT / "docs" / "UX.md")
    assert not spec.errors, spec.errors
    return spec


def make_spec(routes: list[Route]) -> UxSpec:
    return UxSpec(
        meta={"tool": "parkapi", "base_url_env": "PARKAPI_BASE_URL"},
        routes=routes,
        formsteps=[],
    )


def fixture(name: str) -> str:
    return str(ACCEPTANCE_FIXTURES / name)


def route(
    path: str,
    response: str,
    *,
    status: int = 200,
    content_type: str = "application/json",
    query_contains: str | None = None,
    method: str = "GET",
) -> Route:
    return Route(
        method=method,
        path=path,
        response=response,
        status=status,
        content_type=content_type,
        query_contains=query_contains,
    )


def build_env(base_url: str, tmp_path: Path) -> tuple[dict[str, str], Path]:
    for name in ("home", "xdg", "state"):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    netlog = tmp_path / "net.log"
    env = os.environ.copy()
    env["PARKAPI_BASE_URL"] = base_url.rstrip("/")
    env["PARKAPI_GEO_BASE_URL"] = base_url.rstrip("/")
    env["PARKAPI_STATE_DIR"] = str(tmp_path / "state")
    env["HOME"] = str(tmp_path / "home")
    env["XDG_CONFIG_HOME"] = str(tmp_path / "xdg")
    env["ACCEPTANCE_SANDBOX"] = "1"
    env["ACCEPTANCE_NET_LOG"] = str(netlog)
    env["PYTHONIOENCODING"] = "utf-8"
    env["NO_COLOR"] = "1"
    env["TERM"] = "xterm-256color"
    existing = env.get("PYTHONPATH", "")
    parts = [str(REPO_ROOT), str(HARNESS_DIR)]
    if existing:
        parts.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    return env, netlog


def _tool_cmd(args: list[str]) -> list[str]:
    return [sys.executable, "-m", "parkapi", *args]


def _run_pty(cmd: list[str], env: dict[str, str], timeout: float) -> tuple[int, str, str]:
    master, slave = pty.openpty()
    proc = subprocess.Popen(
        cmd,
        cwd=REPO_ROOT,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=slave,
        stderr=subprocess.PIPE,
    )
    os.close(slave)
    chunks: list[bytes] = []
    deadline = time.monotonic() + timeout
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                proc.kill()
                proc.wait(timeout=5)
                break
            ready, _, _ = select.select([master], [], [], min(0.2, remaining))
            if not ready:
                if proc.poll() is not None:
                    break
                continue
            try:
                data = os.read(master, 4096)
            except OSError:
                break
            if not data:
                break
            chunks.append(data)
    finally:
        try:
            os.close(master)
        except OSError:
            pass
    stderr_bytes = b""
    try:
        if proc.stderr is not None:
            stderr_bytes = proc.stderr.read()
    except OSError:
        pass
    try:
        returncode = proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        returncode = 124
    stdout = b"".join(chunks).decode("utf-8", "replace").replace("\r\n", "\n")
    stderr = stderr_bytes.decode("utf-8", "replace")
    return returncode, stdout, stderr


def run_tool(
    args: list[str],
    base_url: str,
    tmp_path: Path,
    *,
    use_pty: bool = False,
    timeout: float = 20.0,
    extra_env: dict[str, str] | None = None,
) -> ToolResult:
    env, netlog = build_env(base_url, tmp_path)
    if extra_env:
        env.update(extra_env)
    cmd = _tool_cmd(args)
    if use_pty:
        returncode, stdout, stderr = _run_pty(cmd, env, timeout)
    else:
        try:
            proc = subprocess.run(
                cmd,
                cwd=REPO_ROOT,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            returncode, stdout, stderr = proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as exc:
            returncode = 124
            stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
            stderr = (exc.stderr or "") if isinstance(exc.stderr, str) else ""
    return ToolResult(returncode=returncode, stdout=stdout, stderr=stderr, netlog=netlog)


def assert_no_external_net(result: ToolResult) -> None:
    if result.netlog.exists():
        content = result.netlog.read_text(encoding="utf-8").strip()
        assert content == "", f"Externer Netzwerkzugriff blockiert: {content}"


def parse_single_json_object(text: str) -> dict:
    data = json.loads(text.strip())
    assert isinstance(data, dict), f"JSON ist kein Objekt: {type(data).__name__}"
    return data


def session_commands(session) -> list[str]:
    return ux_commands(session)


def session_expects(session) -> list[str]:
    return [step.text for step in session.steps if step.kind == "expect"]


def session_exit(session) -> int:
    for step in session.steps:
        if step.kind == "exit":
            return int(step.text.replace("exit", "").strip())
    return 0
