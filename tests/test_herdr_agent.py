import importlib.machinery
import importlib.util
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "scripts" / "herdr-agent"
TOKEN_EXEC = ROOT / "scripts" / "relay-token-exec"


def load_launcher():
    loader = importlib.machinery.SourceFileLoader("herdr_agent", str(LAUNCHER))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_launcher_is_executable() -> None:
    assert stat.S_IMODE(LAUNCHER.stat().st_mode) & stat.S_IXUSR


def test_herdr_agent_builds_background_labeled_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    launcher = load_launcher()
    calls: list[list[str]] = []
    kwargs_seen: list[dict[str, object]] = []

    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(argv)
        kwargs_seen.append(kwargs)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(launcher.subprocess, "run", run)
    monkeypatch.setattr(launcher.secrets, "token_hex", lambda length: "a1b2c3")

    result = launcher.main(["worker", "kimi", "--verbose"])

    assert result == 0
    assert calls == [
        [
            "hc",
            "run",
            "--bg",
            "--no-parent",
            "--name",
            "worker-a1b2c3",
            "--label",
            "relay-role=worker",
            "--",
            "env",
            "RELAY_ROLE=worker",
            str(TOKEN_EXEC),
            "kimi",
            "--verbose",
        ]
    ]
    assert all(not kwargs.get("shell", False) for kwargs in kwargs_seen)


@pytest.mark.parametrize("role", ["lead", "reviewer", "worker", "scout"])
def test_every_local_role_sets_matching_role_environment(
    role: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    launcher = load_launcher()
    calls: list[list[str]] = []

    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(launcher.subprocess, "run", run)
    monkeypatch.setattr(launcher.secrets, "token_hex", lambda length: "abc123")

    assert launcher.main([role, "agent"]) == 0
    assert calls[0][-3:] == [f"RELAY_ROLE={role}", str(TOKEN_EXEC), "agent"]
    assert f"relay-role={role}" in calls[0]
    assert calls[0][5].startswith(f"{role}-")


@pytest.mark.parametrize("role", ["", "all", "muse", "Lead", "bogus-role"])
def test_invalid_role_is_rejected_before_calling_hc(
    role: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    launcher = load_launcher()

    def unexpected_run(argv: list[str], **kwargs: object) -> None:
        raise AssertionError("hc must not run")

    monkeypatch.setattr(launcher.subprocess, "run", unexpected_run)

    assert launcher.main([role, "agent"]) != 0
    assert len(capsys.readouterr().err.splitlines()) == 1


@pytest.mark.parametrize("argv", [[], ["lead"], ["lead", ""]])
def test_missing_program_is_rejected_before_calling_hc(
    argv: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    launcher = load_launcher()

    def unexpected_run(argv: list[str], **kwargs: object) -> None:
        raise AssertionError("hc must not run")

    monkeypatch.setattr(launcher.subprocess, "run", unexpected_run)

    assert launcher.main(argv) != 0
    assert len(capsys.readouterr().err.splitlines()) == 1


@pytest.mark.parametrize("program", ["RELAY_ROLE=worker", "FOO=bar", "_PRIVATE=1", "A1=x"])
def test_program_that_looks_like_env_assignment_is_rejected(
    program: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    launcher = load_launcher()

    def unexpected_run(argv: list[str], **kwargs: object) -> None:
        raise AssertionError("hc must not run")

    monkeypatch.setattr(launcher.subprocess, "run", unexpected_run)

    assert launcher.main(["lead", program]) != 0
    captured = capsys.readouterr()
    assert len(captured.err.splitlines()) == 1
    assert program not in captured.err


def test_hc_exit_code_is_propagated(monkeypatch: pytest.MonkeyPatch) -> None:
    launcher = load_launcher()
    monkeypatch.setattr(
        launcher.subprocess,
        "run",
        lambda argv, **kwargs: subprocess.CompletedProcess(argv, 23),
    )

    assert launcher.main(["lead", "claude"]) == 23


def test_hc_start_failure_has_one_safe_error_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    launcher = load_launcher()

    def fail(argv: list[str], **kwargs: object) -> None:
        raise OSError("local fake failure")

    monkeypatch.setattr(launcher.subprocess, "run", fail)

    assert launcher.main(["lead", "claude"]) != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert "local fake failure" not in captured.err


@pytest.mark.parametrize("name", ["lead-opt", "a" * 32])
def test_custom_terminal_name_option_before_program(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    launcher = load_launcher()
    calls: list[list[str]] = []

    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(launcher.subprocess, "run", run)

    assert launcher.main(["lead", "--name", name, "claude", "--verbose"]) == 0
    command = calls[0]
    assert "--no-parent" in command
    assert command[5] == name
    env_index = command.index("env")
    assert command[env_index + 1 :] == [
        "RELAY_ROLE=lead",
        str(TOKEN_EXEC),
        "claude",
        "--verbose",
    ]


def test_program_arguments_including_name_are_forwarded_verbatim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    launcher = load_launcher()
    calls: list[list[str]] = []

    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(launcher.subprocess, "run", run)
    monkeypatch.setattr(launcher.secrets, "token_hex", lambda length: "abc123")

    assert launcher.main(["reviewer", "codex", "resume", "x", "--name", "child"]) == 0
    command = calls[0]
    assert command[5] == "reviewer-abc123"
    env_index = command.index("env")
    assert command[env_index + 1 :] == [
        "RELAY_ROLE=reviewer",
        str(TOKEN_EXEC),
        "codex",
        "resume",
        "x",
        "--name",
        "child",
    ]


@pytest.mark.parametrize("name", ["", "Lead", "bad.name", "bad/name", "with space", "a" * 33])
def test_invalid_custom_terminal_name_is_rejected(
    name: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    launcher = load_launcher()

    def unexpected_run(argv: list[str], **kwargs: object) -> None:
        raise AssertionError("hc must not run")

    monkeypatch.setattr(launcher.subprocess, "run", unexpected_run)

    assert launcher.main(["lead", "--name", name, "claude"]) != 0
    captured = capsys.readouterr()
    assert len(captured.err.splitlines()) == 1
    if name:
        assert name not in captured.err


@pytest.mark.parametrize("argv", [["lead", "--name"], ["lead", "--name", "only-name"]])
def test_name_option_without_program_is_rejected(
    argv: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    launcher = load_launcher()

    def unexpected_run(argv: list[str], **kwargs: object) -> None:
        raise AssertionError("hc must not run")

    monkeypatch.setattr(launcher.subprocess, "run", unexpected_run)

    assert launcher.main(argv) != 0
    assert len(capsys.readouterr().err.splitlines()) == 1


@pytest.mark.parametrize("role", ["lead", "reviewer", "worker"])
def test_grok_is_rejected_for_non_scout_roles(
    role: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    launcher = load_launcher()

    def unexpected_run(argv: list[str], **kwargs: object) -> None:
        raise AssertionError("hc must not run")

    monkeypatch.setattr(launcher.subprocess, "run", unexpected_run)

    assert launcher.main([role, "/opt/homebrew/bin/grok"]) != 0
    captured = capsys.readouterr()
    assert len(captured.err.splitlines()) == 1
    assert "scout" in captured.err


def test_scout_can_launch_grok_by_absolute_path(monkeypatch: pytest.MonkeyPatch) -> None:
    launcher = load_launcher()
    calls: list[list[str]] = []

    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(launcher.subprocess, "run", run)

    assert launcher.main(["scout", "/opt/homebrew/bin/grok"]) == 0
    assert calls[0][-3:] == ["RELAY_ROLE=scout", str(TOKEN_EXEC), "/opt/homebrew/bin/grok"]
