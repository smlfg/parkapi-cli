"""Deterministic proofs for the fail-closed offline verify gate."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GATE = REPO / "scripts" / "verify_gate.py"
GATE_TIMEOUT = 480


def load_gate_module():
    spec = importlib.util.spec_from_file_location("verify_gate", GATE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_gate_cli(
    *args: str,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> tuple[subprocess.CompletedProcess[str], dict]:
    proc = subprocess.run(
        [sys.executable, str(GATE), *args],
        cwd=str(cwd or REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=GATE_TIMEOUT,
        check=False,
    )
    if not (proc.stdout or "").strip():
        raise AssertionError(
            f"verify_gate.py emitted empty stdout (exit {proc.returncode}); "
            "empty output is never success"
        )
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(
            f"verify_gate.py did not emit JSON (exit {proc.returncode}):\n"
            f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        ) from exc
    return proc, payload


def check_named(payload: dict, name: str) -> dict:
    for item in payload["checks"]:
        if item["name"] == name:
            return item
    raise AssertionError(f"missing check {name}: {payload['checks']}")


def write_pytest_dir(path: Path, body: str) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / "test_fixture.py").write_text(body, encoding="utf-8")
    return path


def fixture_args(unit: Path, acceptance: Path, harness: Path) -> list[str]:
    return [
        "--unit-dir",
        str(unit),
        "--acceptance-dir",
        str(acceptance),
        "--harness-dir",
        str(harness),
        "--skip-pii",
    ]


def passing_layers(tmp_path: Path) -> tuple[Path, Path, Path]:
    unit = write_pytest_dir(tmp_path / "unit", "def test_ok():\n    assert True\n")
    acceptance = write_pytest_dir(
        tmp_path / "acceptance", "def test_ok():\n    assert True\n"
    )
    harness = write_pytest_dir(tmp_path / "harness", "def test_ok():\n    assert True\n")
    return unit, acceptance, harness


def init_git_repo(repo: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "gate@example.test"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "gate"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "commit.gpgsign", "false"],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def test_pass_on_clean_stand() -> None:
    proc, payload = run_gate_cli()
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert payload["overall_verdict"] == "PASS"
    assert payload["product_git_commit"]
    assert payload["harness_sha256"]
    assert payload["config_sha256"]
    assert payload["task_file_sha256"]
    assert payload["result_sha256"]
    assert "git_dirty_runtime" in payload
    unit = check_named(payload, "unit_tests")
    acceptance = check_named(payload, "acceptance_tests")
    harness = check_named(payload, "harness_tests")
    artifacts = check_named(payload, "tracked_artifacts")
    pii = check_named(payload, "pii_guard")
    identity = check_named(payload, "worktree_identity")
    assert unit["verdict"] == "PASS", unit
    assert acceptance["verdict"] == "PASS", acceptance
    assert harness["verdict"] == "PASS", harness
    assert artifacts["verdict"] == "PASS", artifacts
    assert pii["verdict"] == "PASS", pii
    assert identity["verdict"] == "PASS", identity
    assert unit["passed"] >= 1
    assert acceptance["passed"] >= 1
    assert harness["passed"] >= 1
    assert unit["failed"] == 0
    assert acceptance["failed"] == 0
    assert harness["failed"] == 0
    assert unit["skipped"] == 0
    assert acceptance["skipped"] == 0
    assert harness["skipped"] == 0
    assert unit["errors"] == 0
    assert acceptance["errors"] == 0
    assert harness["errors"] == 0
    assert payload["collected"] >= 3
    assert payload["failed"] == 0


def test_identical_result_sha256_on_two_runs() -> None:
    first_proc, first = run_gate_cli()
    second_proc, second = run_gate_cli()
    assert first_proc.returncode == 0, first_proc.stdout
    assert second_proc.returncode == 0, second_proc.stdout
    assert first["overall_verdict"] == "PASS"
    assert second["overall_verdict"] == "PASS"
    assert first["result_sha256"] == second["result_sha256"]
    assert first["result_sha256"]


def test_fail_on_injected_failing_fixture(tmp_path: Path) -> None:
    unit, acceptance, harness = passing_layers(tmp_path)
    write_pytest_dir(acceptance, "def test_forced_fail():\n    assert False\n")
    proc, payload = run_gate_cli(*fixture_args(unit, acceptance, harness))
    assert proc.returncode == 1
    assert payload["overall_verdict"] == "FAIL"
    layer = check_named(payload, "acceptance_tests")
    assert layer["verdict"] == "FAIL"
    assert layer["failed"] >= 1


def test_unknown_on_zero_tests(tmp_path: Path) -> None:
    unit = tmp_path / "unit"
    acceptance = tmp_path / "acceptance"
    harness = tmp_path / "harness"
    unit.mkdir()
    acceptance.mkdir()
    harness.mkdir()
    proc, payload = run_gate_cli(*fixture_args(unit, acceptance, harness))
    assert proc.returncode == 2
    assert payload["overall_verdict"] == "UNKNOWN"
    layer = check_named(payload, "acceptance_tests")
    assert layer["verdict"] == "UNKNOWN"
    assert layer["collected"] == 0
    assert payload["overall_verdict"] != "PASS"


def test_unknown_on_skip_is_not_pass(tmp_path: Path) -> None:
    unit, acceptance, harness = passing_layers(tmp_path)
    write_pytest_dir(
        acceptance,
        "import pytest\n\n"
        "@pytest.mark.skip(reason='gate proof: skip is not pass')\n"
        "def test_skipped():\n"
        "    assert True\n",
    )
    proc, payload = run_gate_cli(*fixture_args(unit, acceptance, harness))
    assert proc.returncode == 2
    assert payload["overall_verdict"] != "PASS"
    layer = check_named(payload, "acceptance_tests")
    assert layer["verdict"] == "UNKNOWN"
    assert layer["skipped"] >= 1
    assert payload["overall_verdict"] == "UNKNOWN"


def test_unknown_on_broken_or_missing_junit() -> None:
    gate = load_gate_module()
    try:
        gate.parse_junit_report("this is not xml")
        raise AssertionError("broken junit xml must raise")
    except ValueError:
        pass
    try:
        gate.parse_junit_report("<testsuites><testsuite tests='1'")
        raise AssertionError("truncated junit xml must raise")
    except ValueError:
        pass
    verdict, detail = gate.pytest_verdict(
        exit_code=0,
        counts=None,
        parse_error="junit xml parse error",
    )
    assert verdict == "UNKNOWN"
    assert verdict != "PASS"
    assert "junit" in detail

    missing_verdict, _ = gate.pytest_verdict(
        exit_code=0,
        counts=None,
        parse_error="pytest did not write junit xml",
    )
    assert missing_verdict == "UNKNOWN"

    empty_verdict, _ = gate.pytest_verdict(
        exit_code=0,
        counts=None,
        parse_error="pytest wrote an empty junit xml",
    )
    assert empty_verdict == "UNKNOWN"


def test_fail_on_tracked_pyc(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    init_git_repo(repo)
    (repo / "pyproject.toml").write_text("[project]\nname='gate-proof'\n", encoding="utf-8")
    pycache = repo / "pkg" / "__pycache__"
    pycache.mkdir(parents=True)
    tracked = pycache / "mod.cpython-312.pyc"
    tracked.write_bytes(b"not-real-bytecode")
    subprocess.run(["git", "add", "-f", "pyproject.toml", str(tracked.relative_to(repo))], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "track pyc"], cwd=repo, check=True, capture_output=True)
    unit, acceptance, harness = passing_layers(tmp_path / "layers")
    proc, payload = run_gate_cli(
        "--repo-root",
        str(repo),
        *fixture_args(unit, acceptance, harness),
        cwd=repo,
    )
    assert proc.returncode == 1
    assert payload["overall_verdict"] == "FAIL"
    artifacts = check_named(payload, "tracked_artifacts")
    assert artifacts["verdict"] == "FAIL"
    assert artifacts["failed"] >= 1


def test_require_clean_rejects_dirty_tree(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    init_git_repo(repo)
    (repo / "pyproject.toml").write_text("[project]\nname='gate-proof'\n", encoding="utf-8")
    (repo / "product.py").write_text("value = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "pyproject.toml", "product.py"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    (repo / "product.py").write_text("value = 2\n", encoding="utf-8")
    unit, acceptance, harness = passing_layers(tmp_path / "layers")
    proc, payload = run_gate_cli(
        "--repo-root",
        str(repo),
        "--require-clean",
        *fixture_args(unit, acceptance, harness),
        cwd=repo,
    )
    assert proc.returncode != 0
    assert payload["overall_verdict"] != "PASS"
    identity = check_named(payload, "worktree_identity")
    assert identity["verdict"] in {"FAIL", "UNKNOWN"}
    assert payload["git_dirty_runtime"] is True


def test_exit_code_nonzero_for_fail_and_unknown() -> None:
    gate = load_gate_module()
    assert gate.exit_code_for("PASS") == 0
    assert gate.exit_code_for("FAIL") == 1
    assert gate.exit_code_for("UNKNOWN") == 2

    fail_checks = [
        {"name": "acceptance_tests", "verdict": "FAIL"},
        {"name": "harness_tests", "verdict": "PASS"},
    ]
    unknown_checks = [
        {"name": "acceptance_tests", "verdict": "UNKNOWN"},
        {"name": "harness_tests", "verdict": "PASS"},
    ]
    assert gate.aggregate_overall(fail_checks) == "FAIL"
    assert gate.aggregate_overall(unknown_checks) == "UNKNOWN"
    assert gate.exit_code_for(gate.aggregate_overall(fail_checks)) == 1
    assert gate.exit_code_for(gate.aggregate_overall(unknown_checks)) == 2


def test_pytest_addopts_collect_only_cannot_yield_vacuous_pass(tmp_path: Path) -> None:
    gate = load_gate_module()
    env_probe = gate.sanitized_base_env()
    assert "PYTEST_ADDOPTS" not in env_probe

    collect_only_xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<testsuites name="pytest tests">'
        '<testsuite name="pytest" errors="0" failures="0" skipped="0" tests="0"/>'
        "</testsuites>"
    )
    counts, _skipped = gate.parse_junit_report(collect_only_xml)
    verdict, _detail = gate.pytest_verdict(exit_code=0, counts=counts)
    assert verdict == "UNKNOWN"
    assert counts["collected"] == 0

    unit, acceptance, harness = passing_layers(tmp_path)
    env = os.environ.copy()
    env["PYTEST_ADDOPTS"] = "--collect-only"
    proc, payload = run_gate_cli(*fixture_args(unit, acceptance, harness), env=env)
    layer = check_named(payload, "acceptance_tests")
    executed = int(layer.get("passed") or 0) > 0 and int(layer.get("collected") or 0) > 0
    if not executed:
        assert proc.returncode == 2
        assert payload["overall_verdict"] == "UNKNOWN"
        assert payload["overall_verdict"] != "PASS"
    else:
        assert layer["passed"] >= 1
        assert payload["overall_verdict"] == "PASS"
        assert proc.returncode == 0


def test_fingerprint_detects_content_change_when_porcelain_is_unchanged(
    tmp_path: Path,
) -> None:
    gate = load_gate_module()
    repo = tmp_path / "repo"
    repo.mkdir()
    init_git_repo(repo)
    tracked = repo / "product.py"
    tracked.write_text("value = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "product.py"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "init"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    tracked.write_text("value = 2\n", encoding="utf-8")
    porcelain_before = gate.git_porcelain(repo)
    fingerprint_before = gate.worktree_fingerprint(repo)
    tracked.write_text("value = 3\n", encoding="utf-8")
    porcelain_after = gate.git_porcelain(repo)
    fingerprint_after = gate.worktree_fingerprint(repo)
    assert porcelain_before == porcelain_after
    assert fingerprint_before != fingerprint_after

    identity = gate.run_worktree_identity(
        repo,
        head_before=gate.git_head(repo),
        porcelain_before=porcelain_before,
        fingerprint_before=fingerprint_before,
        require_clean=False,
    )
    assert identity["verdict"] == "FAIL"
    assert "worktree changed during the run" in identity["detail"]


def test_timeout_kills_test_descendants(tmp_path: Path) -> None:
    gate = load_gate_module()
    marker = tmp_path / "child-writes.txt"
    child = (
        "import time\n"
        "from pathlib import Path\n"
        f"marker = Path({str(marker)!r})\n"
        "while True:\n"
        "    marker.write_text(str(time.time()), encoding='utf-8')\n"
        "    time.sleep(0.1)\n"
    )
    acceptance = write_pytest_dir(
        tmp_path / "acceptance",
        "import subprocess, sys, time\n"
        "def test_hang():\n"
        f"    subprocess.Popen([sys.executable, '-c', {child!r}])\n"
        "    time.sleep(30)\n",
    )
    record = gate.run_pytest_check(
        REPO,
        "acceptance_tests",
        acceptance,
        timeout=2,
    )
    assert record["verdict"] == "UNKNOWN", record
    assert "timed out" in record["detail"]
    deadline = time.time() + 2
    while time.time() < deadline and not marker.exists():
        time.sleep(0.05)
    first = marker.read_text(encoding="utf-8") if marker.exists() else ""
    time.sleep(1.0)
    second = marker.read_text(encoding="utf-8") if marker.exists() else ""
    assert first == second


def test_timeout_kills_sigterm_ignoring_descendants(tmp_path: Path) -> None:
    gate = load_gate_module()
    marker = tmp_path / "stubborn-child-writes.txt"
    child = (
        "import signal, time\n"
        "from pathlib import Path\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        f"marker = Path({str(marker)!r})\n"
        "while True:\n"
        "    marker.write_text(str(time.time()), encoding='utf-8')\n"
        "    time.sleep(0.1)\n"
    )
    acceptance = write_pytest_dir(
        tmp_path / "acceptance",
        "import subprocess, sys, time\n"
        "def test_hang():\n"
        f"    subprocess.Popen([sys.executable, '-c', {child!r}])\n"
        "    time.sleep(30)\n",
    )
    record = gate.run_pytest_check(
        REPO,
        "acceptance_tests",
        acceptance,
        timeout=2,
    )
    assert record["verdict"] == "UNKNOWN", record
    assert "timed out" in record["detail"]
    deadline = time.time() + 2
    while time.time() < deadline and not marker.exists():
        time.sleep(0.05)
    first = marker.read_text(encoding="utf-8") if marker.exists() else ""
    time.sleep(1.0)
    second = marker.read_text(encoding="utf-8") if marker.exists() else ""
    assert first == second


def test_require_clean_sees_untracked_files_when_status_hides_them(
    tmp_path: Path,
) -> None:
    gate = load_gate_module()
    repo = tmp_path / "repo"
    repo.mkdir()
    init_git_repo(repo)
    subprocess.run(
        ["git", "config", "status.showUntrackedFiles", "no"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    tracked = repo / "product.py"
    tracked.write_text("value = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "product.py"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "init"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    (repo / "untracked.py").write_text("value = 2\n", encoding="utf-8")
    porcelain = gate.git_porcelain(repo)
    assert porcelain is not None
    assert "untracked.py" in porcelain
    identity = gate.run_worktree_identity(
        repo,
        head_before=gate.git_head(repo),
        porcelain_before=porcelain,
        fingerprint_before=gate.worktree_fingerprint(repo),
        require_clean=True,
    )
    assert identity["verdict"] == "FAIL"
    assert "require-clean" in identity["detail"]


def test_network_sandbox_blocks_non_loopback() -> None:
    gate = load_gate_module()
    with __import__("tempfile").TemporaryDirectory(prefix="gate-net-") as raw:
        root = Path(raw)
        home = root / "home"
        tmp = root / "tmp"
        sandbox = root / "sandbox"
        home.mkdir()
        tmp.mkdir()
        gate.write_network_sandbox(sandbox)
        env = gate.isolated_env(REPO, home, tmp, sandbox)
        probe = (
            "import socket\n"
            "try:\n"
            "    socket.getaddrinfo('example.com', 80)\n"
            "except OSError:\n"
            "    raise SystemExit(0)\n"
            "raise SystemExit(1)\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", probe],
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
