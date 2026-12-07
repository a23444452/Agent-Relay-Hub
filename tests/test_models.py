import pytest
from pydantic import ValidationError

from agent_relay_hub.models import Message, RoomMessage


def make_message(**changes: object) -> Message:
    data: dict[str, object] = {
        "from": "worker",
        "to": "muse",
        "type": "task",
        "body": "hello",
    }
    data.update(changes)
    return Message.model_validate(data)


@pytest.mark.parametrize(
    "actor", ["muse", "grok-bot", "lead", "reviewer", "worker", "scout", "all"]
)
def test_actor_allowlist(actor: str) -> None:
    message = make_message(**{"from": actor, "to": actor})

    assert message.from_ == actor
    assert message.to == actor


@pytest.mark.parametrize("message_type", ["task", "answer", "report", "ping"])
def test_type_allowlist(message_type: str) -> None:
    assert make_message(type=message_type).type == message_type


@pytest.mark.parametrize("field", ["from", "to", "type"])
@pytest.mark.parametrize("value", ["", " ", "\t", "two\nlines", "bad\x00value", "x" * 65])
def test_short_fields_reject_invalid_text(field: str, value: str) -> None:
    with pytest.raises(ValidationError):
        make_message(**{field: value})


@pytest.mark.parametrize(
    ("field", "value"),
    [("from", "unknown"), ("to", "unknown"), ("type", "execute")],
)
def test_short_fields_enforce_allowlists(field: str, value: str) -> None:
    with pytest.raises(ValidationError):
        make_message(**{field: value})


def test_ref_limit_counts_utf8_bytes() -> None:
    assert make_message(ref="é" * 1024).ref is not None

    with pytest.raises(ValidationError):
        make_message(ref="é" * 1025)


def test_body_limit_counts_utf8_bytes() -> None:
    assert make_message(body="é" * 32_768).body is not None

    with pytest.raises(ValidationError):
        make_message(body="é" * 32_769)


def test_ref_is_omitted_from_post_json_when_absent() -> None:
    assert make_message().model_dump(by_alias=True, exclude_none=True) == {
        "from": "worker",
        "to": "muse",
        "type": "task",
        "body": "hello",
    }


def test_message_is_immutable() -> None:
    message = make_message()

    with pytest.raises(ValidationError):
        message.from_ = "scout"  # type: ignore[misc]


def test_room_message_includes_server_id() -> None:
    message = RoomMessage.model_validate(
        {"id": 42, "from": "muse", "to": "worker", "type": "answer", "body": "done"}
    )

    assert message.id == 42
    assert message.model_dump(by_alias=True)["from"] == "muse"
