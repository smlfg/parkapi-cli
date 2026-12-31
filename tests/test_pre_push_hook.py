"""Isolated git proofs for the fail-closed pre-push hook."""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HOOK = REPO / ".githooks" / "pre-push"

COPY_IGNORE = shutil.ignore_patterns(
    ".git",
    "__pycache__",
    ".pytest_cache",
    "scratch",
    "*.egg-info",
    ".venv",
    "venv",
    "*.pyc",
    "build",
    "verify-gate-report.json",
)


def isolated_env(home: Path, repo: Path) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_")
    }
    env["HOME"] = str(home)
    env["XDG_CONFIG_HOME"] = str(home / "xdg-config")
    env["XDG_CACHE_HOME"] = str(home / "xdg-cache")
    env["GIT_DIR"] = str(repo / ".git")
    env["GIT_WORK_TREE"] = str(repo)
    env["GIT_AUTHOR_NAME"] = "verify-gate"
    env["GIT_AUTHOR_EMAIL"] = "verify-gate@example.com"
    env["GIT_COMMITTER_NAME"] = "verify-gate"
    env["GIT_COMMITTER_EMAIL"] = "verify-gate@example.com"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    Path(env["XDG_CONFIG_HOME"]).mkdir(parents=True, exist_ok=True)
    Path(env["XDG_CACHE_HOME"]).mkdir(parents=True, exist_ok=True)
    return env


def run_git(
    repo: Path, env: dict[str, str], *args: str, check: bool = True
) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    if check and proc.returncode != 0:
        raise AssertionError(
            f"git {' '.join(args)} failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
        )
    return proc


def copy_worktree(dst: Path) -> None:
    shutil.copytree(REPO, dst, ignore=COPY_IGNORE)
    hook = dst / ".githooks" / "pre-push"
    if hook.is_file():
        hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def init_clean_repo(repo: Path, env: dict[str, str]) -> None:
    # git init must not inherit a parent GIT_DIR pointing at the source checkout.
    init_env = dict(env)
    init_env.pop("GIT_DIR", None)
    init_env.pop("GIT_WORK_TREE", None)
    subprocess.run(
        ["git", "init", "-b", "main", str(repo)],
        capture_output=True,
        text=True,
        env=init_env,
        check=True,
    )
    run_git(repo, env, "config", "user.name", "verify-gate")
    run_git(repo, env, "config", "user.email", "verify-gate@example.com")
    run_git(repo, env, "config", "commit.gpgsign", "false")
    run_git(repo, env, "add", "-A")
    run_git(repo, env, "commit", "-m", "verify-gate snapshot")
    porcelain = run_git(repo, env, "status", "--porcelain")
    assert porcelain.stdout.strip() == "", porcelain.stdout


def materialize_hook_repo(tmp_path: Path) -> tuple[Path, Path, dict[str, str]]:
    home = tmp_path / "home"
    home.mkdir()
    repo = tmp_path / "repo"
    remote = tmp_path / "remote.git"
    copy_worktree(repo)
    env = isolated_env(home, repo)
    init_clean_repo(repo, env)
    subprocess.run(
        ["git", "init", "--bare", "-b", "main", str(remote)],
        capture_output=True,
        text=True,
        env={k: v for k, v in env.items() if k not in {"GIT_DIR", "GIT_WORK_TREE"}},
        check=True,
    )
    run_git(repo, env, "remote", "add", "origin", str(remote))
    run_git(repo, env, "config", "core.hooksPath", ".githooks")
    return repo, remote, env


def test_pre_push_hook_blocks_fail_and_allows_pass(tmp_path: Path) -> None:
    assert HOOK.is_file(), "missing .githooks/pre-push"
    repo, remote, env = materialize_hook_repo(tmp_path)

    failing = repo / "tests" / "acceptance" / "test_gate_forced_fail.py"
    failing.write_text("def test_forced_fail():\n    assert False\n", encoding="utf-8")
    run_git(repo, env, "add", "tests/acceptance/test_gate_forced_fail.py")
    run_git(repo, env, "commit", "-m", "introduce failing acceptance test")

    blocked = run_git(repo, env, "push", "origin", "HEAD:main", check=False)
    assert blocked.returncode != 0, blocked.stdout + blocked.stderr
    remote_refs = subprocess.run(
        ["git", "-C", str(remote), "show-ref"],
        capture_output=True,
        text=True,
        env={k: v for k, v in env.items() if k not in {"GIT_DIR", "GIT_WORK_TREE"}},
        check=False,
    )
    assert remote_refs.stdout.strip() == ""

    failing.unlink()
    run_git(repo, env, "add", "-A")
    run_git(repo, env, "commit", "-m", "remove failing acceptance test")
    allowed = run_git(repo, env, "push", "origin", "HEAD:main", check=False)
    assert allowed.returncode == 0, allowed.stdout + allowed.stderr
    pushed = subprocess.run(
        ["git", "-C", str(remote), "rev-parse", "--verify", "HEAD"],
        capture_output=True,
        text=True,
        env={k: v for k, v in env.items() if k not in {"GIT_DIR", "GIT_WORK_TREE"}},
        check=True,
    )
    local = run_git(repo, env, "rev-parse", "HEAD")
    assert pushed.stdout.strip() == local.stdout.strip()
