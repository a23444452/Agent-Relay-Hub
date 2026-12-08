import json

import pytest

from agent_relay_hub import cli
from agent_relay_hub.client import AuthenticationError
from agent_relay_hub.models import FetchResult, Message


class FakeRoomClient:
    def __init__(
        self, *, post_id: int = 77, error: Exception | None = None, sender: str = "muse"
    ) -> None:
        self.post_id = post_id
        self.error = error
        self.sender = sender
        self.posted: list[Message] = []
        self.waits: list[int] = []

    async def __aenter__(self) -> "FakeRoomClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def post(self, message: Message) -> int:
        self.posted.append(message)
        if self.error:
            raise self.error
        return self.post_id

    async def fetch(self, wait: int = 25) -> FetchResult:
        self.waits.append(wait)
        if self.error:
            raise self.error
        return FetchResult.model_validate(
            {
                "room": "relay",
                "latest": 2,
                "epoch": 10,
                "messages": [
                    {
                        "id": 2,
                        "from": self.sender,
                        "to": "worker",
                        "type": "answer",
                        "ref": "1",
                        "body": "完成",
                        "ts": "2026-12-07T16:04:32.078976+00:00",
                    }
                ],
            }
        )


@pytest.fixture(autouse=True)
def clear_sender_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RELAY_FROM", raising=False)


def test_post_outputs_id_and_uses_relay_from_default(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    client = FakeRoomClient()
    monkeypatch.setattr(cli, "RoomClient", lambda: client)
    monkeypatch.setenv("RELAY_FROM", "worker")

    result = cli.main(["post", "--to", "muse", "--type", "task", "--body", "hello"])

    assert result == 0
    assert json.loads(capsys.readouterr().out) == {"id": 77}
    assert client.posted[0].from_ == "worker"
    assert client.posted[0].to == "muse"


def test_post_requires_sender_without_environment_default(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    client = FakeRoomClient()
    monkeypatch.setattr(cli, "RoomClient", lambda: client)
    monkeypatch.setenv("RELAY_ROOM_SECRET", "not-a-real-credential")

    with pytest.raises(SystemExit) as caught:
        cli.main(["post", "--to", "muse", "--type", "task", "--body", "hello"])

    error = capsys.readouterr().err
    assert caught.value.code == 2
    assert "--from" in error
    assert "not-a-real-credential" not in error
    assert client.posted == []


@pytest.mark.parametrize(
    ("invalid_sender", "forbidden_echo"),
    [
        ("bogus-sender-7f3a", "bogus-sender-7f3a"),
        ("", "''"),
        ("   ", "'   '"),
    ],
)
def test_invalid_relay_from_is_an_argparse_error(
    invalid_sender: str,
    forbidden_echo: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = FakeRoomClient()
    monkeypatch.setattr(cli, "RoomClient", lambda: client)
    monkeypatch.setenv("RELAY_FROM", invalid_sender)

    with pytest.raises(SystemExit) as caught:
        cli.main(["post", "--to", "muse", "--type", "task", "--body", "hello"])

    error = capsys.readouterr().err
    assert caught.value.code == 2
    assert "RELAY_FROM" in error
    assert forbidden_echo not in error
    assert client.posted == []


def test_post_supports_sender_and_ref(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    client = FakeRoomClient()
    monkeypatch.setattr(cli, "RoomClient", lambda: client)

    result = cli.main(
        [
            "post",
            "--from",
            "lead",
            "--to",
            "worker",
            "--type",
            "answer",
            "--ref",
            "42",
            "--body",
            "done",
        ]
    )

    assert result == 0
    assert client.posted[0].from_ == "lead"
    assert client.posted[0].ref == "42"


def test_fetch_outputs_json_lines_and_wait(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    client = FakeRoomClient()
    monkeypatch.setattr(cli, "RoomClient", lambda: client)

    result = cli.main(["fetch", "--wait", "7"])

    lines = capsys.readouterr().out.splitlines()
    assert result == 0
    assert len(lines) == 1
    assert json.loads(lines[0]) == {
        "id": 2,
        "from": "muse",
        "to": "worker",
        "type": "answer",
        "ref": "1",
        "body": "完成",
        "ts": "2026-12-07T16:04:32.078976+00:00",
        "contract_valid": True,
    }
    assert client.waits == [7]


def test_fetch_marks_noncontract_messages(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    client = FakeRoomClient(sender="external-user")
    monkeypatch.setattr(cli, "RoomClient", lambda: client)

    assert cli.main(["fetch"]) == 0

    output = json.loads(capsys.readouterr().out)
    assert output["from"] == "external-user"
    assert output["contract_valid"] is False


def test_cli_errors_are_concise(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    client = FakeRoomClient(error=AuthenticationError("Room authentication failed"))
    monkeypatch.setattr(cli, "RoomClient", lambda: client)

    result = cli.main(["fetch"])

    assert result == 1
    assert capsys.readouterr().err == "relay: Room authentication failed\n"


def test_validation_errors_do_not_echo_body(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    client = FakeRoomClient()
    monkeypatch.setattr(cli, "RoomClient", lambda: client)
    sensitive_body = "body-that-must-not-be-echoed" + "x" * 65_536

    result = cli.main(
        [
            "post",
            "--from",
            "worker",
            "--to",
            "muse",
            "--type",
            "task",
            "--body",
            sensitive_body,
        ]
    )

    assert result == 1
    assert sensitive_body not in capsys.readouterr().err


@pytest.mark.parametrize("wait", ["-1", "26", "not-a-number"])
def test_cli_rejects_invalid_wait(wait: str) -> None:
    with pytest.raises(SystemExit) as caught:
        cli.main(["fetch", "--wait", wait])

    assert caught.value.code == 2
