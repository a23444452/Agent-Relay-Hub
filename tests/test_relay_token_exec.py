import importlib.machinery
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOKEN_EXEC = ROOT / "scripts" / "relay-token-exec"
HEADERS = ROOT / "scripts" / "relay-mcp-headers"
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

    def unexpected_load():
        raise AssertionError("token validation must not be loaded")

    monkeypatch.setattr(token_exec, "_load_token_validation", unexpected_load)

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


def make_clean_python(tmp_path: Path) -> Path:
    subprocess.run(  # noqa: S603
        [sys.executable, "-m", "venv", "--without-pip", str(tmp_path / "venv")],
        capture_output=True,
        check=True,
        timeout=30,
    )
    return tmp_path / "venv" / "bin" / "python"


def test_scripts_work_in_clean_python_without_http_dependencies(tmp_path: Path) -> None:
    python = make_clean_python(tmp_path)
    token_dir = tmp_path / "tokens"
    make_token(token_dir, "lead")
    env = {
        "PATH": f"{python.parent}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "RELAY_ROLE": "lead",
        "RELAY_TOKEN_DIR": str(token_dir),
    }

    headers = subprocess.run(  # noqa: S603
        [str(python), "-I", str(HEADERS)],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert headers.returncode == 0
    assert json.loads(headers.stdout) == {"Authorization": f"Bearer {FAKE_TOKEN}"}

    child_code = (
        "import importlib.util, os; "
        "assert importlib.util.find_spec('httpx') is None; "
        "assert importlib.util.find_spec('pydantic') is None; "
        "assert os.environ['RELAY_AGENT_TOKEN']"
    )
    executed = subprocess.run(  # noqa: S603
        [str(python), "-I", str(TOKEN_EXEC), str(python), "-c", child_code],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert executed.returncode == 0
    assert executed.stderr == ""


def test_sibling_httpx_and_agent_package_are_not_loaded(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    scripts = repo / "scripts"
    scripts.mkdir(parents=True)
    for name in ("relay-mcp-headers", "relay-token-exec", "relay_token_file.py"):
        source = ROOT / "scripts" / name
        if source.exists():
            shutil.copy2(source, scripts / name)
    (repo / "src" / "agent_relay_hub").mkdir(parents=True)
    (repo / "src" / "httpx.py").write_text(
        "raise RuntimeError('sibling httpx was loaded')\n", encoding="utf-8"
    )
    (repo / "src" / "agent_relay_hub" / "__init__.py").write_text(
        "raise RuntimeError('agent package was loaded')\n", encoding="utf-8"
    )
    token_dir = tmp_path / "tokens"
    make_token(token_dir, "lead")
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(tmp_path),
        "RELAY_ROLE": "lead",
        "RELAY_TOKEN_DIR": str(token_dir),
    }

    headers = subprocess.run(  # noqa: S603
        [sys.executable, "-I", str(scripts / "relay-mcp-headers")],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert headers.returncode == 0
    assert "was loaded" not in headers.stderr

    executed = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-I",
            str(scripts / "relay-token-exec"),
            sys.executable,
            "-c",
            "import os; assert os.environ['RELAY_AGENT_TOKEN']",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert executed.returncode == 0
    assert "was loaded" not in executed.stderr


def test_token_module_load_failure_is_one_safe_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    token_exec = load_token_exec()
    monkeypatch.setattr(token_exec, "_load_token_validation", lambda: None)

    assert token_exec.main(["agent"]) != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert "Traceback" not in captured.err


SYSTEM_PYTHON = Path("/usr/bin/python3")


@pytest.mark.skipif(not SYSTEM_PYTHON.is_file(), reason="system Python is not installed")
@pytest.mark.parametrize(
    ("script", "arguments", "expect_failure"),
    [
        ("relay-token-exec", [], True),
        ("herdr-agent", [], True),
        ("relay-mcp-headers", [], True),
        ("relay_token_file.py", ["module-check"], False),
    ],
)
def test_scripts_have_one_safe_error_with_system_python_and_empty_environment(
    script: str, arguments: list[str], expect_failure: bool, tmp_path: Path
) -> None:
    module_check = (
        "import runpy, sys\n"
        "module = runpy.run_path(sys.argv[1])\n"
        "try:\n"
        "    module['read_role_token']('invalid')\n"
        "except module['TokenError'] as error:\n"
        "    print(error, file=sys.stderr)\n"
    )
    command = [str(SYSTEM_PYTHON), "-I"]
    if arguments == ["module-check"]:
        command.extend(["-c", module_check, str(ROOT / "scripts" / script)])
    else:
        command.append(str(ROOT / "scripts" / script))
    result = subprocess.run(  # noqa: S603
        ["/usr/bin/env", "-i", f"HOME={tmp_path}", "RELAY_ROLE=invalid", *command],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert (result.returncode != 0) is expect_failure
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 1
    assert "Traceback" not in result.stderr
