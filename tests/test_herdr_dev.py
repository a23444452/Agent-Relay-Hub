import importlib.machinery
import importlib.util
import json
import os
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "scripts" / "herdr-dev"
HC = "/opt/herdr/bin/hc"


def load_launcher():
    loader = importlib.machinery.SourceFileLoader("herdr_dev", str(LAUNCHER))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Calls:
    """Stands in for hc: `get` answers with these labels, `label` with label_code."""

    def __init__(
        self,
        labels: object = None,
        get_code: int = 0,
        get_stdout: str | None = None,
        label_code: int = 0,
    ) -> None:
        self.labels = {"where": "x"} if labels is None else labels
        self.get_code = get_code
        self.get_stdout = get_stdout
        self.label_code = label_code
        self.runs: list[list[str]] = []
        self.execs: list[tuple[str, list[str]]] = []
        self.envs: list[dict[str, str]] = []

    def run(self, argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        self.runs.append(argv)
        if argv[1] == "get":
            out = self.get_stdout
            if out is None:
                out = json.dumps({"address": argv[2], "labels": self.labels})
            return subprocess.CompletedProcess(argv, self.get_code, stdout=out)
        return subprocess.CompletedProcess(argv, self.label_code, stdout="")

    def execvpe(self, file: str, args: list[str], env: dict[str, str]) -> None:
        self.execs.append((file, args))
        self.envs.append(env)

    def labelled(self) -> list[list[str]]:
        return [argv for argv in self.runs if argv[1] == "label"]


@pytest.fixture
def launcher(monkeypatch: pytest.MonkeyPatch):
    module = load_launcher()
    monkeypatch.setenv("HC_TERMINAL_ID", "t3")
    monkeypatch.delenv("RELAY_ROLE", raising=False)
    monkeypatch.setattr(module.shutil, "which", lambda name: HC if name == "hc" else None)
    return module


def patch(monkeypatch: pytest.MonkeyPatch, module, calls: Calls) -> None:
    monkeypatch.setattr(module.subprocess, "run", calls.run)
    monkeypatch.setattr(module.os, "execvpe", calls.execvpe)
    monkeypatch.setattr(module.os, "execvp", _no_execvp)


def _no_execvp(_file: str, _args: list[str]) -> None:
    raise AssertionError("the launcher must start the program with execvpe")


def test_launcher_is_executable() -> None:
    assert stat.S_IMODE(LAUNCHER.stat().st_mode) & stat.S_IXUSR


def test_checks_labels_then_labels_own_terminal_then_execs(
    launcher, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = Calls()
    patch(monkeypatch, launcher, calls)

    launcher.main(["lead", "claude", "--resume", "x"])

    assert calls.runs == [
        [HC, "get", "t3", "--json"],
        [HC, "label", "t3", "dev-role=lead"],
    ]
    assert calls.execs == [("claude", ["claude", "--resume", "x"])]


def test_program_gets_its_role_in_herdr_dev_role(launcher, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = Calls()
    patch(monkeypatch, launcher, calls)
    monkeypatch.setenv("HERDR_DEV_ROLE", "old")

    launcher.main(["reviewer", "codex"])

    env = calls.envs[0]
    assert env["HERDR_DEV_ROLE"] == "reviewer"
    assert env["HC_TERMINAL_ID"] == "t3"
    assert env["PATH"] == os.environ["PATH"]
    assert os.environ["HERDR_DEV_ROLE"] == "old"


@pytest.mark.parametrize("role", ["lead", "reviewer", "worker", "scout", "analyst"])
def test_every_role_is_accepted(role: str, launcher, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = Calls()
    patch(monkeypatch, launcher, calls)

    launcher.main([role, "true"])

    assert calls.labelled() == [[HC, "label", "t3", f"dev-role={role}"]]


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
def test_bad_arguments_are_rejected_before_calling_hc(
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

    assert calls.labelled() == [[HC, "label", "mac/t16", "dev-role=worker"]]


@pytest.mark.parametrize("value", ["lead", ""])
def test_relay_role_environment_is_refused_even_when_empty(
    value: str,
    launcher,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("RELAY_ROLE", value)
    calls = Calls()
    patch(monkeypatch, launcher, calls)

    assert launcher.main(["lead", "claude"]) == 1
    assert calls.runs == [] and calls.execs == []
    assert "relay" in capsys.readouterr().err


@pytest.mark.parametrize("relay", ["reviewer", ""])
def test_terminal_with_relay_role_label_is_refused(
    relay: str,
    launcher,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls = Calls(labels={"relay-role": relay})
    patch(monkeypatch, launcher, calls)

    assert launcher.main(["reviewer", "codex"]) == 1
    assert calls.labelled() == [] and calls.execs == []
    assert "relay" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("get_code", "get_stdout"),
    [
        (1, ""),
        (0, "not json"),
        (0, json.dumps([])),
        (0, json.dumps({"labels": []})),
        (0, json.dumps({"address": "t3"})),
    ],
)
def test_unreadable_labels_skip_labelling_but_start_program(
    get_code: int,
    get_stdout: str,
    launcher,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls = Calls(get_code=get_code, get_stdout=get_stdout)
    patch(monkeypatch, launcher, calls)

    launcher.main(["worker", "kimi"])

    assert calls.labelled() == []
    assert calls.execs == [("kimi", ["kimi"])]
    assert len(capsys.readouterr().err.splitlines()) == 1


def test_label_failure_warns_and_still_starts_program(
    launcher, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = Calls(label_code=2)
    patch(monkeypatch, launcher, calls)

    launcher.main(["reviewer", "codex"])

    assert calls.execs == [("codex", ["codex"])]
    assert len(capsys.readouterr().err.splitlines()) == 1


def test_hc_not_on_path_warns_and_still_starts_program(
    launcher, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = Calls()
    patch(monkeypatch, launcher, calls)
    monkeypatch.setattr(launcher.shutil, "which", lambda _name: None)

    launcher.main(["worker", "kimi"])

    assert calls.runs == []
    assert calls.execs == [("kimi", ["kimi"])]
    assert len(capsys.readouterr().err.splitlines()) == 1


def test_hc_that_cannot_run_warns_and_still_starts_program(
    launcher, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = Calls()
    patch(monkeypatch, launcher, calls)

    def broken(_argv: list[str], **_kwargs: object) -> None:
        raise OSError("not found")

    monkeypatch.setattr(launcher.subprocess, "run", broken)

    launcher.main(["worker", "kimi"])

    assert calls.execs == [("kimi", ["kimi"])]
    assert len(capsys.readouterr().err.splitlines()) == 1


def test_program_that_cannot_start_returns_127(
    launcher, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = Calls()
    patch(monkeypatch, launcher, calls)

    def fail(_file: str, _args: list[str], _env: dict[str, str]) -> None:
        raise OSError("not found")

    monkeypatch.setattr(launcher.os, "execvpe", fail)

    assert launcher.main(["lead", "no-such-program"]) == 127
    assert len(capsys.readouterr().err.splitlines()) == 1
