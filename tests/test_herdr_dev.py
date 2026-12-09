import importlib.machinery
import importlib.util
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "scripts" / "herdr-dev"


def load_launcher():
    loader = importlib.machinery.SourceFileLoader("herdr_dev", str(LAUNCHER))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Calls:
    def __init__(self, label_code: int = 0) -> None:
        self.label_code = label_code
        self.runs: list[list[str]] = []
        self.execs: list[tuple[str, list[str]]] = []

    def run(self, argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[bytes]:
        self.runs.append(argv)
        return subprocess.CompletedProcess(argv, self.label_code)

    def execvp(self, file: str, args: list[str]) -> None:
        self.execs.append((file, args))


@pytest.fixture
def launcher(monkeypatch: pytest.MonkeyPatch):
    module = load_launcher()
    monkeypatch.setenv("HC_TERMINAL_ID", "t3")
    monkeypatch.delenv("RELAY_ROLE", raising=False)
    return module


def patch(monkeypatch: pytest.MonkeyPatch, module, calls: Calls) -> None:
    monkeypatch.setattr(module.subprocess, "run", calls.run)
    monkeypatch.setattr(module.os, "execvp", calls.execvp)


def test_launcher_is_executable() -> None:
    assert stat.S_IMODE(LAUNCHER.stat().st_mode) & stat.S_IXUSR


def test_labels_own_terminal_then_execs_program(launcher, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = Calls()
    patch(monkeypatch, launcher, calls)

    launcher.main(["lead", "claude", "--resume", "x"])

    assert calls.runs == [["hc", "label", "t3", "dev-role=lead"]]
    assert calls.execs == [("claude", ["claude", "--resume", "x"])]


@pytest.mark.parametrize("role", ["lead", "reviewer", "worker", "scout"])
def test_every_role_is_accepted(role: str, launcher, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = Calls()
    patch(monkeypatch, launcher, calls)

    launcher.main([role, "true"])

    assert calls.runs == [["hc", "label", "t3", f"dev-role={role}"]]


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["lead"],
        ["lead", ""],
        ["admin", "claude"],
        ["LEAD", "claude"],
        ["lead", "FOO=bar"],
        ["lead", "grok"],
        ["worker", "/usr/local/bin/grok"],
    ],
)
def test_bad_arguments_are_rejected_before_labeling(
    argv: list[str], launcher, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = Calls()
    patch(monkeypatch, launcher, calls)

    assert launcher.main(argv) == 1
    assert calls.runs == [] and calls.execs == []
    assert len(capsys.readouterr().err.splitlines()) == 1


def test_grok_is_allowed_as_scout(launcher, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = Calls()
    patch(monkeypatch, launcher, calls)

    launcher.main(["scout", "grok"])

    assert calls.execs == [("grok", ["grok"])]


@pytest.mark.parametrize("value", [None, "", "t3 x", "t3;rm", "-t3", "a" * 65])
def test_missing_or_unsafe_terminal_id_is_rejected(
    value: str | None,
    launcher,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if value is None:
        monkeypatch.delenv("HC_TERMINAL_ID", raising=False)
    else:
        monkeypatch.setenv("HC_TERMINAL_ID", value)
    calls = Calls()
    patch(monkeypatch, launcher, calls)

    assert launcher.main(["lead", "claude"]) == 1
    assert calls.runs == [] and calls.execs == []
    assert len(capsys.readouterr().err.splitlines()) == 1


def test_remote_terminal_id_is_accepted(launcher, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HC_TERMINAL_ID", "mac/t16")
    calls = Calls()
    patch(monkeypatch, launcher, calls)

    launcher.main(["worker", "kimi"])

    assert calls.runs == [["hc", "label", "mac/t16", "dev-role=worker"]]


def test_relay_role_terminal_is_refused(
    launcher, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("RELAY_ROLE", "lead")
    calls = Calls()
    patch(monkeypatch, launcher, calls)

    assert launcher.main(["lead", "claude"]) == 1
    assert calls.runs == [] and calls.execs == []
    assert "relay" in capsys.readouterr().err


def test_label_failure_warns_and_still_starts_program(
    launcher, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = Calls(label_code=2)
    patch(monkeypatch, launcher, calls)

    launcher.main(["reviewer", "codex"])

    assert calls.execs == [("codex", ["codex"])]
    assert len(capsys.readouterr().err.splitlines()) == 1


def test_missing_hc_warns_and_still_starts_program(
    launcher, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = Calls()
    patch(monkeypatch, launcher, calls)

    def no_hc(_argv: list[str], **_kwargs: object) -> None:
        raise OSError("not found")

    monkeypatch.setattr(launcher.subprocess, "run", no_hc)

    launcher.main(["worker", "kimi"])

    assert calls.execs == [("kimi", ["kimi"])]
    assert len(capsys.readouterr().err.splitlines()) == 1


def test_program_that_cannot_start_returns_127(
    launcher, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = Calls()
    patch(monkeypatch, launcher, calls)

    def fail(_file: str, _args: list[str]) -> None:
        raise OSError("not found")

    monkeypatch.setattr(launcher.os, "execvp", fail)

    assert launcher.main(["lead", "no-such-program"]) == 127
    assert len(capsys.readouterr().err.splitlines()) == 1
