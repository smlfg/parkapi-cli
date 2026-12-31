#!/usr/bin/env python3
"""Fail-closed offline verification gate for parkapi-cli.

Runs the existing offline layers and emits one JSON object on stdout.

Python 3.10+, standard library only.

Exit codes:
  0  overall_verdict == PASS
  1  overall_verdict == FAIL
  2  overall_verdict == UNKNOWN (or usage error)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pwd
import signal
import site
import subprocess
import sys
import sysconfig
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

PASS, FAIL, UNKNOWN = "PASS", "FAIL", "UNKNOWN"

# Pytest skips fail closed unless the node id is listed here with a reason.
# Current unit, acceptance and harness suites execute every collected test.
SKIP_ALLOWLIST: dict[str, str] = {}

GIT_ENV_BLOCKLIST = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_COMMON_DIR",
    "GIT_PREFIX",
    "GIT_NAMESPACE",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
)

TIMEOUTS = {
    "unit_tests": 120,
    "acceptance_tests": 180,
    "harness_tests": 300,
    "pii_guard": 60,
}

TAIL_CHARS = 4000
HASH_SKIP_DIR_NAMES = {"__pycache__", ".pytest_cache"}
HASH_SKIP_SUFFIXES = {".pyc", ".pyo"}
TRACKED_ARTIFACT_MARKERS = ("__pycache__/",)
TRACKED_ARTIFACT_SUFFIXES = (".pyc", ".pyo")

# Loopback-only sandbox loaded into every pytest subprocess.
NETWORK_SANDBOX = '''\
"""Block non-loopback sockets in the verify-gate pytest subprocess."""
import os
import socket

_ALLOWED_NAMES = {
    "localhost",
    "127.0.0.1",
    "::1",
    "localhost.localdomain",
    "ip6-localhost",
}


def _is_loopback(host):
    if host is None:
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    host = str(host).strip("[]").lower()
    return host in _ALLOWED_NAMES or host.startswith("127.")


_orig_getaddrinfo = socket.getaddrinfo


def _guarded_getaddrinfo(host, *args, **kwargs):
    if not _is_loopback(host):
        raise socket.gaierror(
            socket.EAI_NONAME,
            f"verify-gate sandbox: DNS for {host!r} blocked",
        )
    return _orig_getaddrinfo(host, *args, **kwargs)


_orig_connect = socket.socket.connect
_orig_connect_ex = socket.socket.connect_ex


def _check_addr(sock, address):
    if sock.family in (socket.AF_INET, socket.AF_INET6) and isinstance(address, tuple):
        if not _is_loopback(address[0]):
            raise ConnectionRefusedError(
                f"verify-gate sandbox: connection to {address[0]} blocked"
            )


def _guarded_connect(self, address):
    _check_addr(self, address)
    return _orig_connect(self, address)


def _guarded_connect_ex(self, address):
    _check_addr(self, address)
    return _orig_connect_ex(self, address)


if os.environ.get("VERIFY_GATE_SANDBOX") == "1":
    socket.getaddrinfo = _guarded_getaddrinfo
    socket.socket.connect = _guarded_connect
    socket.socket.connect_ex = _guarded_connect_ex
'''

_STARTUP_SYS_PATH = [entry for entry in sys.path if entry]


def _real_user_site() -> str:
    """User site for the login home, even if $HOME was rewritten by a test."""
    try:
        login_home = pwd.getpwuid(os.getuid()).pw_dir
    except (KeyError, OSError):
        login_home = ""
    version = f"python{sys.version_info.major}.{sys.version_info.minor}"
    if login_home:
        candidate = str(Path(login_home) / ".local" / "lib" / version / "site-packages")
        if Path(candidate).is_dir():
            return candidate
    try:
        return site.getusersitepackages()
    except Exception:  # noqa: BLE001 - site may be unavailable
        return ""


def _interpreter_site_paths() -> list[str]:
    paths: list[str] = []
    for key in ("purelib", "platlib"):
        try:
            value = sysconfig.get_path(key)
        except (KeyError, OSError):
            value = ""
        if value:
            paths.append(value)
    user_site = _real_user_site()
    if user_site:
        paths.append(user_site)
    return paths


def default_repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    if not path.is_file():
        return sha256_bytes(b"")
    return sha256_bytes(path.read_bytes())


def canonical_sha256(payload: Any) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    return sha256_bytes(encoded)


def tree_sha256(repo: Path, relative: str) -> str:
    """Sorted hash over a directory tree, skipping bytecode and pytest cache."""
    base = repo / relative
    hasher = hashlib.sha256()
    if not base.exists():
        return hasher.hexdigest()
    files: list[Path] = []
    for path in base.rglob("*"):
        if not path.is_file():
            continue
        if any(part in HASH_SKIP_DIR_NAMES for part in path.parts):
            continue
        if path.suffix in HASH_SKIP_SUFFIXES:
            continue
        files.append(path)
    for path in sorted(files, key=lambda p: p.relative_to(repo).as_posix()):
        rel = path.relative_to(repo).as_posix()
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(path.read_bytes())
        hasher.update(b"\0")
    return hasher.hexdigest()


def tests_tree_sha256(repo: Path) -> str:
    return tree_sha256(repo, "tests")


def harness_tree_sha256(repo: Path) -> str:
    return tree_sha256(repo, "tests/harness")


def empty_counts() -> dict[str, int]:
    return {"passed": 0, "failed": 0, "skipped": 0, "errors": 0, "collected": 0}


def check_record(
    name: str,
    verdict: str,
    detail: str,
    *,
    counts: dict[str, int] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "name": name,
        "verdict": verdict,
        "detail": detail,
    }
    record.update(counts or empty_counts())
    if extra:
        record.update(extra)
    return record


def sanitized_base_env() -> dict[str, str]:
    env = os.environ.copy()
    for key in GIT_ENV_BLOCKLIST:
        env.pop(key, None)
    for key in list(env):
        if key.startswith("PYTEST") or key.startswith("PARKAPI_"):
            env.pop(key, None)
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)
    env.pop("PYTHONHOME", None)
    return env


def git_env() -> dict[str, str]:
    env = sanitized_base_env()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    return env


def run_git(repo: Path, *args: str, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        env=git_env(),
        check=False,
    )


def git_head(repo: Path) -> str | None:
    try:
        proc = run_git(repo, "rev-parse", "HEAD")
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    head = (proc.stdout or "").strip()
    return head or None


def git_porcelain(repo: Path) -> str | None:
    try:
        proc = run_git(repo, "status", "--porcelain", "--untracked-files=all")
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout or ""


def _git_listed_files(repo: Path, *args: str) -> list[str] | None:
    try:
        proc = run_git(repo, *args)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return [item for item in (proc.stdout or "").split("\0") if item]


def worktree_fingerprint(repo: Path) -> str | None:
    """Hash HEAD plus tracked and untracked non-ignored file contents.

    Porcelain alone misses a second edit to an already-dirty path, because the
    status line stays ` M path` while the bytes change.
    """
    head = git_head(repo)
    porcelain = git_porcelain(repo)
    tracked = _git_listed_files(repo, "ls-files", "-z")
    untracked = _git_listed_files(repo, "ls-files", "-z", "--others", "--exclude-standard")
    if head is None or porcelain is None or tracked is None or untracked is None:
        return None
    hasher = hashlib.sha256()
    hasher.update(head.encode("utf-8"))
    hasher.update(b"\0")
    hasher.update(porcelain.encode("utf-8"))
    hasher.update(b"\0")
    for rel in sorted(set(tracked) | set(untracked)):
        path = repo / rel
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\0")
        try:
            if path.is_file() and not path.is_symlink():
                hasher.update(path.read_bytes())
            elif path.is_symlink():
                hasher.update(b"symlink:")
                hasher.update(os.readlink(path).encode("utf-8", "replace"))
            else:
                hasher.update(b"<missing>")
        except OSError:
            hasher.update(b"<unreadable>")
        hasher.update(b"\0")
    return hasher.hexdigest()


def process_group_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def terminate_process_group(proc: subprocess.Popen[str]) -> None:
    """Stop the whole session, including descendants that ignore SIGTERM.

    Waiting only on the group leader is not enough: pytest can exit while a
    child that ignored SIGTERM is still running.
    """
    pgid = proc.pid
    if pgid is None:
        return
    try:
        os.killpg(pgid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        proc.terminate()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        leader_done = proc.poll() is not None
        if leader_done and not process_group_alive(pgid):
            return
        time.sleep(0.05)
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        proc.kill()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def run_captured(
    argv: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    timeout: int,
) -> tuple[int | None, str, str, bool, str]:
    """Run argv in a new session. Returns (code, stdout, stderr, timed_out, error)."""
    try:
        proc = subprocess.Popen(
            argv,
            cwd=str(cwd),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
    except OSError as exc:
        return None, "", str(exc), False, f"failed to start: {exc}"
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
        return proc.returncode, stdout or "", stderr or "", False, ""
    except subprocess.TimeoutExpired:
        terminate_process_group(proc)
        stdout, stderr = "", ""
        try:
            stdout, stderr = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            terminate_process_group(proc)
        return None, stdout or "", stderr or "", True, f"timed out after {timeout}s"


def tail(text: str, limit: int = TAIL_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[-limit:]


def pinned_pythonpath(repo: Path, sandbox_dir: Path | None = None) -> str:
    """Keep interpreter packages visible after HOME isolation.

    Acceptance helpers rewrite HOME for the CLI subprocess. User-site installs
    would otherwise disappear. Existing PYTHONPATH is preserved by those helpers
    after they prepend harness/src, so pinning site-packages here is enough.
    """
    parts: list[str] = []
    if sandbox_dir is not None:
        parts.append(str(sandbox_dir.resolve()))
    parts.append(str((repo / "src").resolve()))
    extras = list(_STARTUP_SYS_PATH) + _interpreter_site_paths()
    dist = Path("/usr/lib/python3/dist-packages")
    if dist.is_dir():
        extras.append(str(dist))
    for entry in extras:
        if entry and entry not in parts:
            parts.append(entry)
    harness = repo / "tests" / "harness"
    if harness.is_dir():
        harness_s = str(harness.resolve())
        if harness_s not in parts:
            parts.append(harness_s)
    return os.pathsep.join(parts)


def isolated_env(
    repo: Path,
    home: Path,
    tmp: Path,
    sandbox_dir: Path | None = None,
) -> dict[str, str]:
    env = sanitized_base_env()
    env["HOME"] = str(home)
    env["TMPDIR"] = str(tmp)
    env["XDG_CONFIG_HOME"] = str(home / "xdg-config")
    env["XDG_CACHE_HOME"] = str(home / "xdg-cache")
    env["XDG_DATA_HOME"] = str(home / "xdg-data")
    env["XDG_STATE_HOME"] = str(home / "xdg-state")
    env["PYTHONPATH"] = pinned_pythonpath(repo, sandbox_dir)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    env["PIP_NO_INPUT"] = "1"
    env["PIP_NO_INDEX"] = "1"
    env["PIP_NO_BUILD_ISOLATION"] = "1"
    env["VERIFY_GATE_SANDBOX"] = "1"
    env["VERIFY_GATE_OFFLINE"] = "1"
    env["ACCEPTANCE_SANDBOX"] = "1"
    # Fail closed if a test forgets the fake server: never hit the live API.
    env["PARKAPI_BASE_URL"] = "http://127.0.0.1:9"
    env["PARKAPI_GEO_BASE_URL"] = "http://127.0.0.1:9"
    env["PARKAPI_STATE_DIR"] = str(home / "parkapi-state")
    for key in (
        "XDG_CONFIG_HOME",
        "XDG_CACHE_HOME",
        "XDG_DATA_HOME",
        "XDG_STATE_HOME",
        "PARKAPI_STATE_DIR",
    ):
        Path(env[key]).mkdir(parents=True, exist_ok=True)
    return env


def write_network_sandbox(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "sitecustomize.py"
    path.write_text(NETWORK_SANDBOX, encoding="utf-8")
    return directory


def parse_junit_report(xml_text: str) -> tuple[dict[str, int], list[str]]:
    """Parse pytest junitxml. Raises ValueError on malformed input."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"junit xml parse error: {exc}") from exc

    if root.tag == "testsuites":
        suites = [child for child in list(root) if child.tag == "testsuite"]
        if not suites and {"tests", "failures", "errors", "skipped"} <= set(root.attrib):
            suites = [root]
    elif root.tag == "testsuite":
        suites = [root]
    else:
        raise ValueError(f"unexpected junit root element: {root.tag}")

    if not suites:
        raise ValueError("junit xml contains no testsuite")

    collected = failed = skipped = errors = 0
    skipped_names: list[str] = []
    for suite in suites:
        try:
            collected += int(suite.attrib.get("tests", "0"))
            failed += int(suite.attrib.get("failures", "0"))
            skipped += int(suite.attrib.get("skipped", "0"))
            errors += int(suite.attrib.get("errors", "0"))
        except ValueError as exc:
            raise ValueError(f"junit xml has non-integer counts: {exc}") from exc
        for case in suite.iter("testcase"):
            skipped_el = case.find("skipped")
            if skipped_el is None:
                continue
            classname = case.attrib.get("classname", "")
            name = case.attrib.get("name", "")
            node = f"{classname}::{name}" if classname else name
            skipped_names.append(node)

    passed = collected - failed - skipped - errors
    if passed < 0:
        raise ValueError(
            "junit xml counts are inconsistent: "
            f"tests={collected} failures={failed} skipped={skipped} errors={errors}"
        )
    counts = {
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "errors": errors,
        "collected": collected,
    }
    return counts, skipped_names


def skip_is_allowlisted(node: str) -> bool:
    if node in SKIP_ALLOWLIST:
        return True
    short = node.rsplit("::", 1)[-1]
    return short in SKIP_ALLOWLIST


def pytest_verdict(
    *,
    exit_code: int | None,
    counts: dict[str, int] | None,
    skipped_names: list[str] | None = None,
    parse_error: str = "",
    timeout: bool = False,
    missing_tool: bool = False,
) -> tuple[str, str]:
    if timeout:
        return UNKNOWN, "pytest timed out"
    if missing_tool:
        return UNKNOWN, "pytest is not available"
    if parse_error:
        return UNKNOWN, parse_error
    if counts is None:
        return UNKNOWN, "pytest produced no parseable junit counts"
    collected = int(counts.get("collected", 0))
    passed = int(counts.get("passed", 0))
    failed = int(counts.get("failed", 0))
    skipped = int(counts.get("skipped", 0))
    errors = int(counts.get("errors", 0))
    if failed > 0 or errors > 0:
        return FAIL, f"{failed} failed, {errors} errors"
    if collected <= 0:
        return UNKNOWN, "0 tests collected"
    unallowed = [
        name
        for name in (skipped_names or [])
        if not skip_is_allowlisted(name)
    ]
    if skipped > 0 and (unallowed or not skipped_names):
        shown = ", ".join(unallowed or ["<unparsed skip>"])
        return UNKNOWN, f"{skipped} skipped test(s) are not allowlisted: {shown}"
    if passed <= 0:
        return UNKNOWN, (
            f"0 tests passed (collected={collected}, skipped={skipped})"
        )
    if exit_code not in (0, None):
        if exit_code in {1}:
            return FAIL, f"pytest exited {exit_code}"
        return UNKNOWN, f"pytest exited {exit_code}"
    if passed + skipped + failed + errors != collected:
        return UNKNOWN, "junit counts do not add up to collected"
    return PASS, "ok"


def pytest_available(repo: Path) -> bool:
    with tempfile.TemporaryDirectory(prefix="verify-gate-pytest-") as raw:
        root = Path(raw)
        home = root / "home"
        tmp = root / "tmp"
        sandbox = root / "sandbox"
        home.mkdir()
        tmp.mkdir()
        write_network_sandbox(sandbox)
        env = isolated_env(repo, home, tmp, sandbox)
        try:
            proc = subprocess.run(
                [sys.executable, "-c", "import pytest"],
                cwd=str(root),
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return proc.returncode == 0


def run_pytest_check(
    repo: Path,
    name: str,
    target: Path,
    *,
    timeout: int,
) -> dict[str, Any]:
    counts = empty_counts()
    if not target.exists():
        return check_record(
            name,
            UNKNOWN,
            f"{target} is missing",
            counts=counts,
        )
    if not pytest_available(repo):
        return check_record(
            name,
            UNKNOWN,
            "pytest is not importable in the isolated interpreter",
            counts=counts,
        )

    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="verify-gate-") as raw:
        root = Path(raw)
        home = root / "home"
        tmp = root / "tmp"
        work = root / "work"
        sandbox = root / "sandbox"
        home.mkdir()
        tmp.mkdir()
        work.mkdir()
        write_network_sandbox(sandbox)
        junit_path = root / "junit.xml"
        env = isolated_env(repo, home, tmp, sandbox)
        argv = [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-o",
            "addopts=",
            "-o",
            f"cache_dir={tmp / 'pytest-cache'}",
            "--junitxml",
            str(junit_path),
            str(target),
        ]
        # cwd stays the repo: some acceptance fixtures are resolved relative to
        # the process working directory. HOME/TMPDIR/cache live in the isolated
        # temp tree so the run does not share daemons or user state.
        exit_code, raw_stdout, raw_stderr, timed_out, start_error = run_captured(
            argv,
            cwd=repo,
            env=env,
            timeout=timeout,
        )
        duration = time.monotonic() - started
        if start_error and not timed_out:
            return check_record(
                name,
                UNKNOWN,
                f"failed to start pytest: {start_error}",
                counts=counts,
                extra={"duration_s": round(duration, 3)},
            )
        if timed_out:
            verdict, detail = pytest_verdict(
                exit_code=None, counts=None, timeout=True
            )
            return check_record(
                name,
                verdict,
                detail,
                counts=counts,
                extra={
                    "duration_s": round(duration, 3),
                    "stdout_tail": tail(raw_stdout),
                    "stderr_tail": tail(raw_stderr),
                },
            )

        stdout = tail(raw_stdout)
        stderr = tail(raw_stderr)
        combined = f"{stdout}\n{stderr}"
        if exit_code not in (0, None) and "No module named pytest" in combined:
            return check_record(
                name,
                UNKNOWN,
                "pytest is not installed",
                counts=counts,
                extra={
                    "exit_code": exit_code,
                    "duration_s": round(duration, 3),
                    "stdout_tail": stdout,
                    "stderr_tail": stderr,
                },
            )

        parse_error = ""
        parsed: dict[str, int] | None = None
        skipped_names: list[str] = []
        if not junit_path.is_file():
            parse_error = "pytest did not write junit xml"
        else:
            raw_xml = junit_path.read_text(encoding="utf-8")
            if not raw_xml.strip():
                parse_error = "pytest wrote an empty junit xml"
            else:
                try:
                    parsed, skipped_names = parse_junit_report(raw_xml)
                except (OSError, ValueError) as exc:
                    parse_error = str(exc)
        if parsed is not None:
            counts = parsed
        verdict, detail = pytest_verdict(
            exit_code=exit_code,
            counts=parsed,
            skipped_names=skipped_names,
            parse_error=parse_error,
        )
        extra: dict[str, Any] = {
            "exit_code": exit_code,
            "duration_s": round(duration, 3),
            "junit_parsed": parsed is not None and not parse_error,
        }
        if stdout:
            extra["stdout_tail"] = stdout
        if stderr:
            extra["stderr_tail"] = stderr
        if skipped_names:
            extra["skipped_tests"] = skipped_names
        return check_record(name, verdict, detail, counts=counts, extra=extra)


def run_pii_guard(repo: Path) -> dict[str, Any]:
    script = repo / "scripts" / "pii_guard.py"
    counts = empty_counts()
    if not script.is_file():
        return check_record(
            "pii_guard",
            UNKNOWN,
            "scripts/pii_guard.py is missing",
            counts=counts,
        )
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="verify-gate-pii-") as raw:
        root = Path(raw)
        home = root / "home"
        tmp = root / "tmp"
        sandbox = root / "sandbox"
        home.mkdir()
        tmp.mkdir()
        write_network_sandbox(sandbox)
        env = isolated_env(repo, home, tmp, sandbox)
        exit_code, raw_stdout, raw_stderr, timed_out, start_error = run_captured(
            [sys.executable, str(script)],
            cwd=repo,
            env=env,
            timeout=TIMEOUTS["pii_guard"],
        )
    duration = time.monotonic() - started
    if timed_out:
        return check_record(
            "pii_guard",
            UNKNOWN,
            f"pii_guard.py timed out after {TIMEOUTS['pii_guard']}s",
            counts=counts,
            extra={"duration_s": round(duration, 3)},
        )
    if start_error:
        return check_record(
            "pii_guard",
            UNKNOWN,
            f"failed to start pii_guard.py: {start_error}",
            counts=counts,
            extra={"duration_s": round(duration, 3)},
        )
    stdout = tail(raw_stdout)
    stderr = tail(raw_stderr)
    if exit_code == 0:
        if "pii-guard: OK" not in (raw_stdout or ""):
            verdict, detail = UNKNOWN, "pii_guard.py exited 0 without an OK confirmation"
            counts = {"passed": 0, "failed": 0, "skipped": 0, "errors": 1, "collected": 1}
        else:
            verdict, detail = PASS, "ok"
            counts = {"passed": 1, "failed": 0, "skipped": 0, "errors": 0, "collected": 1}
    elif exit_code == 1:
        verdict, detail = FAIL, "pii_guard.py found personal data"
        counts = {"passed": 0, "failed": 1, "skipped": 0, "errors": 0, "collected": 1}
    else:
        verdict, detail = UNKNOWN, f"pii_guard.py exited {exit_code}"
        counts = {"passed": 0, "failed": 0, "skipped": 0, "errors": 1, "collected": 1}
    extra: dict[str, Any] = {
        "exit_code": exit_code,
        "duration_s": round(duration, 3),
    }
    if stdout:
        extra["stdout_tail"] = stdout
    if stderr:
        extra["stderr_tail"] = stderr
    return check_record("pii_guard", verdict, detail, counts=counts, extra=extra)


def is_tracked_artifact(path: str) -> bool:
    normalized = path.replace("\\", "/")
    parts = normalized.split("/")
    if "__pycache__" in parts:
        return True
    return normalized.endswith(TRACKED_ARTIFACT_SUFFIXES)


def run_tracked_artifacts(repo: Path) -> dict[str, Any]:
    tracked = _git_listed_files(repo, "ls-files", "-z")
    counts = empty_counts()
    if tracked is None:
        return check_record(
            "tracked_artifacts",
            UNKNOWN,
            "git ls-files could not be read",
            counts={"passed": 0, "failed": 0, "skipped": 0, "errors": 1, "collected": 1},
        )
    offenders = sorted(path for path in tracked if is_tracked_artifact(path))
    if offenders:
        shown = ", ".join(offenders[:12])
        extra_n = len(offenders) - 12
        if extra_n > 0:
            shown = f"{shown} (+{extra_n} more)"
        return check_record(
            "tracked_artifacts",
            FAIL,
            f"tracked build artifacts in the index: {shown}",
            counts={"passed": 0, "failed": 1, "skipped": 0, "errors": 0, "collected": 1},
            extra={"artifacts": offenders},
        )
    return check_record(
        "tracked_artifacts",
        PASS,
        "ok",
        counts={"passed": 1, "failed": 0, "skipped": 0, "errors": 0, "collected": 1},
    )


def run_worktree_identity(
    repo: Path,
    *,
    head_before: str | None,
    porcelain_before: str | None,
    fingerprint_before: str | None,
    require_clean: bool,
) -> dict[str, Any]:
    head_after = git_head(repo)
    porcelain_after = git_porcelain(repo)
    fingerprint_after = worktree_fingerprint(repo)
    counts = empty_counts()
    reasons: list[str] = []
    verdict = PASS
    dirty = False

    if head_before is None or head_after is None:
        verdict = UNKNOWN
        reasons.append("git HEAD could not be read before and after the run")
    elif head_before != head_after:
        verdict = FAIL
        reasons.append(f"HEAD changed from {head_before} to {head_after}")

    if porcelain_before is None or porcelain_after is None:
        if verdict != FAIL:
            verdict = UNKNOWN
        reasons.append("git status --porcelain could not be read")
    else:
        untracked_before = _git_listed_files(
            repo, "ls-files", "-z", "--others", "--exclude-standard"
        )
        untracked_after = _git_listed_files(
            repo, "ls-files", "-z", "--others", "--exclude-standard"
        )
        dirty = bool(
            porcelain_before.strip()
            or porcelain_after.strip()
            or untracked_before
            or untracked_after
        )
        if porcelain_before != porcelain_after:
            verdict = FAIL
            reasons.append("worktree changed during the run")
        if require_clean and dirty:
            verdict = FAIL
            reasons.append("worktree is dirty and --require-clean is set")

    if fingerprint_before is None or fingerprint_after is None:
        if verdict != FAIL:
            verdict = UNKNOWN
        reasons.append("worktree fingerprint could not be read")
    elif fingerprint_before != fingerprint_after:
        verdict = FAIL
        if "worktree changed during the run" not in reasons:
            reasons.append("worktree changed during the run")

    if verdict == PASS:
        reasons.append("ok")
        counts = {"passed": 1, "failed": 0, "skipped": 0, "errors": 0, "collected": 1}
    elif verdict == FAIL:
        counts = {"passed": 0, "failed": 1, "skipped": 0, "errors": 0, "collected": 1}
    else:
        counts = {"passed": 0, "failed": 0, "skipped": 0, "errors": 1, "collected": 1}

    return check_record(
        "worktree_identity",
        verdict,
        "; ".join(reasons),
        counts=counts,
        extra={
            "git_dirty_runtime": dirty,
            "head_before": head_before or "",
            "head_after": head_after or "",
        },
    )


def aggregate_overall(checks: list[dict[str, Any]]) -> str:
    if not checks:
        return UNKNOWN
    verdicts = [str(item.get("verdict", UNKNOWN)) for item in checks]
    if any(v == FAIL for v in verdicts):
        return FAIL
    if any(v != PASS for v in verdicts):
        return UNKNOWN
    return PASS


def exit_code_for(overall: str) -> int:
    if overall == PASS:
        return 0
    if overall == FAIL:
        return 1
    return 2


_VOLATILE_REPORT_KEYS = {"result_sha256", "duration_s"}
_VOLATILE_CHECK_KEYS = {"duration_s", "stdout_tail", "stderr_tail"}


def deterministic_payload(report: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for key, value in report.items():
        if key in _VOLATILE_REPORT_KEYS:
            continue
        if key == "checks" and isinstance(value, list):
            cleaned = []
            for item in value:
                if isinstance(item, dict):
                    cleaned.append(
                        {
                            ck: cv
                            for ck, cv in item.items()
                            if ck not in _VOLATILE_CHECK_KEYS
                        }
                    )
                else:
                    cleaned.append(item)
            payload[key] = cleaned
        else:
            payload[key] = value
    return payload


def run_gate(
    repo: Path,
    *,
    unit_dir: Path | None = None,
    acceptance_dir: Path | None = None,
    harness_dir: Path | None = None,
    require_clean: bool = False,
    include_pii: bool = True,
) -> dict[str, Any]:
    started = time.monotonic()
    repo = repo.resolve()
    unit = (
        Path(unit_dir).resolve()
        if unit_dir is not None
        else (repo / "tests" / "unit")
    )
    acceptance = (
        Path(acceptance_dir).resolve()
        if acceptance_dir is not None
        else (repo / "tests" / "acceptance")
    )
    harness = (
        Path(harness_dir).resolve()
        if harness_dir is not None
        else (repo / "tests" / "harness")
    )

    head_before = git_head(repo)
    porcelain_before = git_porcelain(repo)
    fingerprint_before = worktree_fingerprint(repo)
    dirty_before = bool(porcelain_before.strip()) if porcelain_before is not None else False

    checks = [
        run_pytest_check(repo, "unit_tests", unit, timeout=TIMEOUTS["unit_tests"]),
        run_pytest_check(
            repo,
            "acceptance_tests",
            acceptance,
            timeout=TIMEOUTS["acceptance_tests"],
        ),
        run_pytest_check(
            repo,
            "harness_tests",
            harness,
            timeout=TIMEOUTS["harness_tests"],
        ),
        run_tracked_artifacts(repo),
    ]
    if include_pii:
        checks.append(run_pii_guard(repo))
    identity = run_worktree_identity(
        repo,
        head_before=head_before,
        porcelain_before=porcelain_before,
        fingerprint_before=fingerprint_before,
        require_clean=require_clean,
    )
    checks.append(identity)

    overall = aggregate_overall(checks)
    tests_sha = tests_tree_sha256(repo)
    report: dict[str, Any] = {
        "overall_verdict": overall,
        "checks": checks,
        "product_git_commit": head_before or "",
        "git_dirty": dirty_before,
        "git_dirty_runtime": bool(identity.get("git_dirty_runtime", dirty_before)),
        "gate_sha256": sha256_file(Path(__file__).resolve()),
        "harness_sha256": harness_tree_sha256(repo),
        "config_sha256": sha256_file(repo / "pyproject.toml"),
        "tests_tree_sha256": tests_sha,
        "task_file_sha256": tests_sha,
        "require_clean": require_clean,
        "duration_s": round(time.monotonic() - started, 3),
        "passed": sum(int(item.get("passed", 0)) for item in checks),
        "failed": sum(int(item.get("failed", 0)) for item in checks),
        "errors": sum(int(item.get("errors", 0)) for item in checks),
        "skipped": sum(int(item.get("skipped", 0)) for item in checks),
        "collected": sum(int(item.get("collected", 0)) for item in checks),
    }
    report["result_sha256"] = canonical_sha256(deterministic_payload(report))
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fail-closed offline verification gate (JSON verdict on stdout)."
    )
    parser.add_argument("--repo-root", metavar="PATH")
    parser.add_argument(
        "--unit-dir",
        metavar="PATH",
        help="Override tests/unit (injectable fixture directory).",
    )
    parser.add_argument(
        "--acceptance-dir",
        metavar="PATH",
        help="Override tests/acceptance (injectable fixture directory).",
    )
    parser.add_argument(
        "--harness-dir",
        metavar="PATH",
        help="Override tests/harness (injectable fixture directory).",
    )
    parser.add_argument(
        "--require-clean",
        action="store_true",
        help="Fail closed when git status --porcelain is non-empty.",
    )
    parser.add_argument(
        "--skip-pii",
        action="store_true",
        help="Skip pii_guard (used by isolated fixture proofs).",
    )
    parser.add_argument("--out", metavar="PATH", help="Write the JSON report to PATH.")
    parser.add_argument("--report", metavar="PATH", help="Alias for --out.")
    return parser.parse_args(argv)


def emit_report(report: dict[str, Any], report_path: str | None) -> None:
    text = json.dumps(report, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    sys.stdout.write(text)
    sys.stdout.flush()
    if report_path:
        path = Path(report_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def crashed_report(repo: Path, error: str) -> dict[str, Any]:
    tests_sha = tests_tree_sha256(repo)
    report: dict[str, Any] = {
        "overall_verdict": UNKNOWN,
        "checks": [
            check_record("unit_tests", UNKNOWN, "gate crashed"),
            check_record("acceptance_tests", UNKNOWN, "gate crashed"),
            check_record("harness_tests", UNKNOWN, "gate crashed"),
            check_record("tracked_artifacts", UNKNOWN, "gate crashed"),
            check_record("pii_guard", UNKNOWN, "gate crashed"),
            check_record("worktree_identity", UNKNOWN, "gate crashed"),
        ],
        "product_git_commit": "",
        "git_dirty": False,
        "git_dirty_runtime": False,
        "gate_sha256": sha256_file(Path(__file__).resolve()),
        "harness_sha256": harness_tree_sha256(repo),
        "config_sha256": sha256_file(repo / "pyproject.toml"),
        "tests_tree_sha256": tests_sha,
        "task_file_sha256": tests_sha,
        "passed": 0,
        "failed": 0,
        "errors": 0,
        "skipped": 0,
        "collected": 0,
        "error": error,
    }
    report["result_sha256"] = canonical_sha256(deterministic_payload(report))
    return report


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    repo = Path(args.repo_root).resolve() if args.repo_root else default_repo_root()
    report_path = args.out or args.report
    if not repo.is_dir():
        sys.stderr.write(f"verify_gate: repo root is not a directory: {repo}\n")
        return 2
    try:
        report = run_gate(
            repo,
            unit_dir=Path(args.unit_dir) if args.unit_dir else None,
            acceptance_dir=Path(args.acceptance_dir) if args.acceptance_dir else None,
            harness_dir=Path(args.harness_dir) if args.harness_dir else None,
            require_clean=bool(args.require_clean),
            include_pii=not bool(args.skip_pii),
        )
    except Exception as exc:  # noqa: BLE001 - fail closed with UNKNOWN
        report = crashed_report(repo, str(exc))
        emit_report(report, report_path)
        return 2
    emit_report(report, report_path)
    overall = str(report.get("overall_verdict") or UNKNOWN)
    if overall not in {PASS, FAIL, UNKNOWN}:
        return 2
    if not report.get("result_sha256"):
        return 2
    return exit_code_for(overall)


if __name__ == "__main__":
    sys.exit(main())
