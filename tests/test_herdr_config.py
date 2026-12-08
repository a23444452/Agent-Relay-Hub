import plistlib
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("role", ["lead", "reviewer", "worker", "scout"])
def test_local_clients_have_only_room_tools_and_inflight_limit(role: str) -> None:
    config = tomllib.loads((ROOT / "config" / "openab-sb.toml.example").read_text())

    client = next(client for client in config["client"] if client["name"] == role)
    assert client == {
        "name": role,
        "token_sha256": "sha256:REPLACE_ME",
        "computers": {"relay": ["room_post", "room_fetch"]},
        "max_inflight": 4,
    }


def test_notify_launchd_template_uses_secret_file_and_dedicated_state() -> None:
    path = ROOT / "config" / "launchd" / "dev.agent-relay-hub.notify.plist.example"
    with path.open("rb") as plist_file:
        plist = plistlib.load(plist_file)

    assert plist["Label"] == "dev.agent-relay-hub.notify"
    assert plist["ProgramArguments"] == ["__HOME__/.local/bin/relay-notify"]
    environment = plist["EnvironmentVariables"]
    assert environment["RELAY_BASE_URL"] == "http://127.0.0.1:8790"
    assert environment["RELAY_NOTIFY_ROLES"] == "lead"
    assert environment["RELAY_HC_PATH"] == "__HOME__/.local/bin/hc"
    assert environment["RELAY_ROOM_SECRET_FILE"].endswith("/room-relay.secret")
    assert environment["RELAY_NOTIFY_STATE_FILE"].endswith("/relay-notify.json")
    assert environment["RELAY_NOTIFY_SUMMARY_FILE"].endswith("/relay-notify-summary.json")
    assert environment["RELAY_NOTIFY_SUMMARY_FILE"] != environment["RELAY_NOTIFY_STATE_FILE"]
    assert "RELAY_ROOM_SECRET" not in environment
    assert "BRIDGE_SECRET_FILE" not in environment
    assert plist["RunAtLoad"] is True
    assert plist["KeepAlive"] == {"SuccessfulExit": False}
