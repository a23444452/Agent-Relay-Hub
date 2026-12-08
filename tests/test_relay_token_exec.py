import importlib.machinery
import importlib.util
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOKEN_EXEC = ROOT / "scripts" / "relay-token-exec"
FAKE_TOKEN = "fake-exec-token-91c2"  # noqa: S105


def load_token_exec():
    loader = importlib.machinery.SourceFileLoader("relay_token_exec", str(TOKEN_EXEC))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def make_token(token_dir: Path, role: str, mode: int = 0o600) -> Path:
    token_dir.mkdir(parents=True, exist_ok=True)
    path = token_dir / f"client-{role}.token"
    path.write_text(f"{FAKE_TOKEN}\n", encoding="utf-8")
    path.chmod(mode)
    return path


def test_token_exec_is_executable() -> None:
    assert stat.S_IMODE(TOKEN_EXEC.stat().st_mode) & stat.S_IXUSR


@pytest.mark.parametrize("role", ["lead", "reviewer", "worker", "scout"])
def test_valid_token_is_put_in_environment_not_argv(
    role: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    token_dir = tmp_path / "tokens"
    make_token(token_dir, role)
    monkeypatch.setenv("RELAY_ROLE", role)
    monkeypatch.setenv("RELAY_TOKEN_DIR", str(token_dir))
    monkeypatch.delenv("RELAY_AGENT_TOKEN", raising=False)
    token_exec = load_token_exec()
    calls: list[tuple[str, list[str]]] = []

    def execvp(program: str, argv: list[str]) -> None:
        calls.append((program, argv))

    monkeypatch.setattr(token_exec.os, "execvp", execvp)

    assert token_exec.main(["agent", "--flag"]) == 0
    assert calls == [("agent", ["agent", "--flag"])]
    assert os.environ["RELAY_AGENT_TOKEN"] == FAKE_TOKEN
    assert FAKE_TOKEN not in calls[0][1]
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


@pytest.mark.parametrize("role", [None, "", "all", "muse", "Lead", "bogus"])
def test_invalid_role_fails_closed_without_exec(
    role: str | None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    if role is None:
        monkeypatch.delenv("RELAY_ROLE", raising=False)
    else:
        monkeypatch.setenv("RELAY_ROLE", role)
    token_exec = load_token_exec()

    def unexpected_exec(program: str, argv: list[str]) -> None:
        raise AssertionError("program must not execute")

    monkeypatch.setattr(token_exec.os, "execvp", unexpected_exec)

    assert token_exec.main(["agent"]) != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1


def test_invalid_token_file_fails_closed_without_exec(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    token_dir = tmp_path / "tokens"
    make_token(token_dir, "lead", mode=0o640)
    monkeypatch.setenv("RELAY_ROLE", "lead")
    monkeypatch.setenv("RELAY_TOKEN_DIR", str(token_dir))
    token_exec = load_token_exec()

    def unexpected_exec(program: str, argv: list[str]) -> None:
        raise AssertionError("program must not execute")

    monkeypatch.setattr(token_exec.os, "execvp", unexpected_exec)

    assert token_exec.main(["agent"]) != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert FAKE_TOKEN not in captured.err


def test_missing_program_is_rejected_before_reading_token(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    token_exec = load_token_exec()

    def unexpected_read(role: str) -> str:
        raise AssertionError("token must not be read")

    monkeypatch.setattr(token_exec, "read_role_token", unexpected_read)

    assert token_exec.main([]) != 0
    assert len(capsys.readouterr().err.splitlines()) == 1


def test_exec_failure_has_safe_error_without_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    token_dir = tmp_path / "tokens"
    make_token(token_dir, "lead")
    monkeypatch.setenv("RELAY_ROLE", "lead")
    monkeypatch.setenv("RELAY_TOKEN_DIR", str(token_dir))
    token_exec = load_token_exec()

    def fail(program: str, argv: list[str]) -> None:
        raise OSError(FAKE_TOKEN)

    monkeypatch.setattr(token_exec.os, "execvp", fail)

    assert token_exec.main(["agent"]) != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert FAKE_TOKEN not in captured.err


def test_token_exec_runs_under_isolated_python() -> None:
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-I", str(TOKEN_EXEC), "agent"],
        env={"RELAY_ROLE": "invalid"},
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )

    assert result.returncode != 0
    assert "Traceback" not in result.stderr
