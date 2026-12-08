import importlib.machinery
import importlib.util
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "scripts" / "relay-mcp-headers"
FAKE_TOKEN = "fake-token-7f3a-do-not-use"  # noqa: S105


def run_helper(
    tmp_path: Path,
    *,
    role: str | None = "lead",
    token_dir: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path)}
    if role is not None:
        env["RELAY_ROLE"] = role
    if token_dir is not None:
        env["RELAY_TOKEN_DIR"] = str(token_dir)
    return subprocess.run(  # noqa: S603
        [str(HELPER)],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )


def make_token(token_dir: Path, role: str = "lead", mode: int = 0o600) -> Path:
    token_dir.mkdir(parents=True, exist_ok=True)
    path = token_dir / f"client-{role}.token"
    path.write_text(f"{FAKE_TOKEN}\n", encoding="utf-8")
    path.chmod(mode)
    return path


def load_helper():
    loader = importlib.machinery.SourceFileLoader("relay_mcp_headers", str(HELPER))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_mcp_config_uses_project_relative_headers_helper() -> None:
    config = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))

    assert config == {
        "mcpServers": {
            "relay": {
                "type": "http",
                "url": "http://127.0.0.1:8790/mcp/relay",
                "headersHelper": "scripts/relay-mcp-headers",
            }
        }
    }
    assert stat.S_IMODE(HELPER.stat().st_mode) & stat.S_IXUSR


@pytest.mark.parametrize("role", ["lead", "reviewer", "worker", "scout"])
@pytest.mark.parametrize("mode", [0o600, 0o400])
def test_valid_role_and_private_token_print_only_authorization_json(
    role: str, mode: int, tmp_path: Path
) -> None:
    token_dir = tmp_path / "tokens"
    make_token(token_dir, role, mode)

    result = run_helper(tmp_path, role=role, token_dir=token_dir)

    assert result.returncode == 0
    assert result.stderr == ""
    assert json.loads(result.stdout) == {"Authorization": f"Bearer {FAKE_TOKEN}"}
    assert len(result.stdout.splitlines()) == 1


def test_default_token_directory_uses_home_without_reading_real_config(tmp_path: Path) -> None:
    make_token(tmp_path / ".config" / "openab-sb")

    result = run_helper(tmp_path)

    assert result.returncode == 0
    assert json.loads(result.stdout) == {"Authorization": f"Bearer {FAKE_TOKEN}"}


@pytest.mark.parametrize("role", [None, "", "all", "muse", "Lead", "bogus-role"])
def test_missing_or_invalid_role_fails_with_one_safe_stderr_line(
    role: str | None, tmp_path: Path
) -> None:
    token_dir = tmp_path / "tokens"
    make_token(token_dir)

    result = run_helper(tmp_path, role=role, token_dir=token_dir)

    assert result.returncode != 0
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 1
    assert FAKE_TOKEN not in result.stderr


@pytest.mark.parametrize("mode", [0o640, 0o604, 0o700, 0o777])
def test_token_permissions_wider_than_0600_are_rejected(mode: int, tmp_path: Path) -> None:
    token_dir = tmp_path / "tokens"
    make_token(token_dir, mode=mode)

    result = run_helper(tmp_path, token_dir=token_dir)

    assert result.returncode != 0
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 1
    assert FAKE_TOKEN not in result.stderr


def test_token_must_be_a_regular_file_not_a_symlink(tmp_path: Path) -> None:
    token_dir = tmp_path / "tokens"
    target = make_token(tmp_path / "outside")
    token_dir.mkdir()
    (token_dir / "client-lead.token").symlink_to(target)

    result = run_helper(tmp_path, token_dir=token_dir)

    assert result.returncode != 0
    assert result.stdout == ""
    assert FAKE_TOKEN not in result.stderr


def test_token_file_must_be_owned_by_current_uid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    token_dir = tmp_path / "tokens"
    token_path = make_token(token_dir)
    monkeypatch.setenv("RELAY_ROLE", "lead")
    monkeypatch.setenv("RELAY_TOKEN_DIR", str(token_dir))
    helper = load_helper()
    monkeypatch.setattr(helper.os, "getuid", lambda: token_path.stat().st_uid + 1)

    assert helper.main() != 0

    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert FAKE_TOKEN not in captured.err


@pytest.mark.parametrize("content", ["", "   \n", f"{FAKE_TOKEN}\nsecond-line\n"])
def test_empty_or_multiline_token_is_rejected(content: str, tmp_path: Path) -> None:
    token_dir = tmp_path / "tokens"
    token_dir.mkdir()
    (token_dir / "client-lead.token").write_text(content, encoding="utf-8")
    (token_dir / "client-lead.token").chmod(0o600)

    result = run_helper(tmp_path, token_dir=token_dir)

    assert result.returncode != 0
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 1
    assert FAKE_TOKEN not in result.stderr


def test_missing_token_error_is_safe(tmp_path: Path) -> None:
    result = run_helper(tmp_path, token_dir=tmp_path / "missing")

    assert result.returncode != 0
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 1
    assert FAKE_TOKEN not in result.stderr


def test_helper_runs_in_isolated_python_mode() -> None:
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-I", str(HELPER)],
        env={"RELAY_ROLE": "invalid"},
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )

    assert result.returncode != 0
    assert "Traceback" not in result.stderr
