from pathlib import Path

import pytest

from agent_relay_hub import bridge_cli

SECRET = "bridge-cli-secret"  # noqa: S105


def secret_file(tmp_path: Path, name: str, mode: int = 0o600) -> Path:
    path = tmp_path / name
    path.write_text(f"{SECRET}\n", encoding="utf-8")
    path.chmod(mode)
    return path


@pytest.fixture
def configured(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("RELAY_ROOM_SECRET", raising=False)
    monkeypatch.setenv("BRIDGE_SECRET_FILE", str(secret_file(tmp_path, "bridge.secret")))
    monkeypatch.setenv("RELAY_ROOM_SECRET_FILE", str(secret_file(tmp_path, "room.secret")))
    monkeypatch.setenv("RELAY_STATE_FILE", str(tmp_path / "unused-state.json"))
    return tmp_path


def test_defaults_point_at_the_local_switchboard(configured: Path) -> None:
    settings = bridge_cli.load_settings()

    assert settings.attach_url == "ws://127.0.0.1:8790/vm/attach"
    assert settings.secret == SECRET


def test_missing_bridge_secret_file_fails_safely(
    configured: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("BRIDGE_SECRET_FILE")

    assert bridge_cli.main() == bridge_cli.EXIT_CONFIG
    assert "BRIDGE_SECRET_FILE" in capsys.readouterr().err


def test_bridge_secret_file_must_be_mode_600(
    configured: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    loose = secret_file(configured, "loose.secret", mode=0o644)
    monkeypatch.setenv("BRIDGE_SECRET_FILE", str(loose))

    assert bridge_cli.main() == bridge_cli.EXIT_CONFIG
    error = capsys.readouterr().err
    assert "mode 600" in error
    assert SECRET not in error


def test_non_loopback_plain_ws_is_refused(
    configured: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BRIDGE_ATTACH_URL", "ws://switchboard.example/vm/attach")

    assert bridge_cli.main() == bridge_cli.EXIT_CONFIG
    assert "wss://" in capsys.readouterr().err


@pytest.mark.parametrize(
    "url",
    [
        "wss://user@switchboard.example/vm/attach",
        "wss://switchboard.example/vm/attach?token=bridge-cli-secret",
        "wss://switchboard.example/vm/attach#bridge-cli-secret",
        "wss://switchboard.example/bridge-cli-secret/vm/attach",
    ],
)
def test_wss_attach_url_rejects_credentials_and_secret(
    url: str,
    configured: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("BRIDGE_ATTACH_URL", url)

    assert bridge_cli.main() == bridge_cli.EXIT_CONFIG
    assert SECRET not in capsys.readouterr().err


def test_valid_wss_attach_url_is_accepted() -> None:
    bridge_cli._check_attach_url("wss://switchboard.example/vm/attach", SECRET)


def test_stop_exits_zero_so_launchd_does_not_restart(
    configured: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_run_bridge(url: str, secret: str, room: object) -> str:
        assert url == "ws://127.0.0.1:8790/vm/attach"
        assert secret == SECRET
        return "stopped: close code 4002"

    monkeypatch.setattr(bridge_cli, "run_bridge", fake_run_bridge)

    assert bridge_cli.main() == 0


def test_interrupt_exits_quietly(
    configured: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def interrupted(url: str, secret: str, room: object) -> str:
        raise KeyboardInterrupt

    monkeypatch.setattr(bridge_cli, "run_bridge", interrupted)

    assert bridge_cli.main() == bridge_cli.EXIT_INTERRUPTED
    assert "Traceback" not in capsys.readouterr().err
