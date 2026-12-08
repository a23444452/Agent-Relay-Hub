import json
import os
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from agent_relay_hub.client import (
    AuthenticationError,
    ConfigurationError,
    RateLimitError,
    ResponseError,
    RoomClient,
    RoomConnectionError,
    RoomTimeoutError,
)
from agent_relay_hub.models import Message
from agent_relay_hub.state import Cursor, WatermarkStore

SECRET = "unit-test-secret"  # noqa: S105
BASE_URL = "https://switchboard.test"
TIMESTAMP = "2026-12-07T16:04:32.078976+00:00"


def message() -> Message:
    return Message.model_validate({"from": "worker", "to": "muse", "type": "task", "body": "hello"})


def page(ids: list[int], *, epoch: int = 99, latest: int = 999, reset: bool = False) -> dict:
    return {
        "room": "relay",
        "latest": latest,
        "epoch": epoch,
        "reset": reset,
        "future_server_field": "ignored",
        "messages": [
            {
                "id": message_id,
                "from": "muse",
                "to": "worker",
                "type": "report",
                "body": f"message {message_id}",
                "ts": TIMESTAMP,
            }
            for message_id in ids
        ],
    }


def make_client(
    handler: Callable[[httpx.Request], httpx.Response],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> RoomClient:
    monkeypatch.setenv("RELAY_ROOM_SECRET", SECRET)
    return RoomClient(
        base_url=BASE_URL,
        room="relay",
        state_file=tmp_path / "state.json",
        transport=httpx.MockTransport(handler),
    )


async def test_post_uses_room_route_and_bearer_header(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"id": 123, "ts": TIMESTAMP, "future": "ignored"})

    async with make_client(handler, tmp_path, monkeypatch) as client:
        assert await client.post(message()) == 123

    request = requests[0]
    assert request.method == "POST"
    assert request.url.path == "/room/relay/messages"
    assert request.url.query == b""
    assert request.headers["Authorization"] == f"Bearer {SECRET}"
    assert json.loads(request.content) == message().model_dump(by_alias=True, exclude_none=True)


async def test_fetch_uses_stored_cursor_and_advances_to_last_received_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_path = tmp_path / "state.json"
    WatermarkStore(state_path).save(Cursor(after=41, epoch=99))
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=page([42, 43], latest=900))

    async with make_client(handler, tmp_path, monkeypatch) as client:
        result = await client.fetch()
        assert client.cursor == Cursor(after=43, epoch=99)

    assert dict(requests[0].url.params) == {"after": "41", "epoch": "99", "wait": "25"}
    assert [item.id for item in result.messages] == [42, 43]
    assert WatermarkStore(state_path).load() == Cursor(after=43, epoch=99)


async def test_noncontract_message_does_not_block_watermark(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = page([42], latest=43)
    payload["messages"].append(
        {
            "id": 43,
            "from": "external-user",
            "to": "x" * 65,
            "type": "execute",
            "body": "untrusted input",
            "ts": TIMESTAMP,
        }
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    async with make_client(handler, tmp_path, monkeypatch) as client:
        result = await client.fetch(wait=0)

        assert len(result.messages) == 2
        assert result.messages[-1].contract_valid is False
        assert client.cursor == Cursor(after=43, epoch=99)
        assert WatermarkStore(tmp_path / "state.json").load() == Cursor(after=43, epoch=99)


async def test_empty_page_keeps_watermark_but_updates_epoch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    WatermarkStore(tmp_path / "state.json").save(Cursor(after=41, epoch=98))

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=page([], epoch=99, latest=41))

    async with make_client(handler, tmp_path, monkeypatch) as client:
        await client.fetch(wait=0)
        assert client.cursor == Cursor(after=41, epoch=99)


async def test_reset_replaces_watermark_and_epoch_even_with_lower_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    WatermarkStore(tmp_path / "state.json").save(Cursor(after=900, epoch=98))

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=page([2, 3], epoch=100, latest=3, reset=True))

    async with make_client(handler, tmp_path, monkeypatch) as client:
        await client.fetch(wait=0)
        assert client.cursor == Cursor(after=3, epoch=100)


async def test_empty_reset_replaces_watermark_with_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    WatermarkStore(tmp_path / "state.json").save(Cursor(after=900, epoch=98))

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=page([], epoch=100, latest=0, reset=True))

    async with make_client(handler, tmp_path, monkeypatch) as client:
        await client.fetch(wait=0)
        assert client.cursor == Cursor(after=0, epoch=100)


@pytest.mark.parametrize("wait", [-1, 26, 1.5, True])
async def test_fetch_rejects_invalid_wait_before_http(
    wait: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("HTTP must not be called")

    async with make_client(handler, tmp_path, monkeypatch) as client:
        with pytest.raises(ValueError, match="wait"):
            await client.fetch(wait=wait)  # type: ignore[arg-type]


async def test_401_is_not_retried_and_does_not_leak_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(401, text=SECRET)

    async with make_client(handler, tmp_path, monkeypatch) as client:
        with pytest.raises(AuthenticationError) as caught:
            await client.fetch(wait=0)

    assert calls == 1
    assert SECRET not in str(caught.value)


async def test_429_has_a_recognizable_safe_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text=SECRET)

    async with make_client(handler, tmp_path, monkeypatch) as client:
        with pytest.raises(RateLimitError) as caught:
            await client.post(message())

    assert SECRET not in str(caught.value)


async def test_timeout_has_a_recognizable_safe_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(SECRET, request=request)

    async with make_client(handler, tmp_path, monkeypatch) as client:
        with pytest.raises(RoomTimeoutError) as caught:
            await client.fetch(wait=0)

    assert SECRET not in str(caught.value)


async def test_connection_error_has_a_recognizable_safe_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(SECRET, request=request)

    async with make_client(handler, tmp_path, monkeypatch) as client:
        with pytest.raises(RoomConnectionError) as caught:
            await client.post(message())

    assert SECRET not in str(caught.value)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"room": "relay"}),
        httpx.Response(500, text=SECRET),
    ],
)
async def test_bad_responses_are_sanitized(
    response: httpx.Response, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return response

    async with make_client(handler, tmp_path, monkeypatch) as client:
        with pytest.raises(ResponseError) as caught:
            await client.fetch(wait=0)

    assert SECRET not in str(caught.value)


@pytest.mark.parametrize(
    "url", ["http://switchboard.test", "http://192.0.2.1:8790", "http://localhost.example"]
)
def test_non_loopback_http_base_url_is_rejected(
    url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RELAY_ROOM_SECRET", SECRET)

    with pytest.raises(ConfigurationError) as caught:
        RoomClient(base_url=url, state_file=tmp_path / "state.json")

    assert SECRET not in str(caught.value)


@pytest.mark.parametrize(
    "url", ["http://127.0.0.1:8790", "http://[::1]:8790", "http://localhost:8790"]
)
def test_loopback_http_base_url_is_accepted(
    url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RELAY_ROOM_SECRET", SECRET)

    client = RoomClient(base_url=url, state_file=tmp_path / "state.json")

    assert client.cursor == Cursor(after=0, epoch=0)


async def test_base_url_room_and_secret_come_from_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RELAY_BASE_URL", BASE_URL)
    monkeypatch.setenv("RELAY_ROOM", "relay")
    monkeypatch.setenv("RELAY_ROOM_SECRET", SECRET)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/room/relay/messages"
        return httpx.Response(200, json={"id": 1})

    async with RoomClient(
        state_file=tmp_path / "state.json", transport=httpx.MockTransport(handler)
    ) as client:
        assert await client.post(message()) == 1


async def test_secret_file_must_have_mode_600(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("RELAY_ROOM_SECRET", raising=False)
    secret_path = tmp_path / "secret"
    secret_path.write_text(f"{SECRET}\n", encoding="utf-8")
    os.chmod(secret_path, 0o600)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == f"Bearer {SECRET}"
        return httpx.Response(200, json={"id": 1})

    async with RoomClient(
        base_url=BASE_URL,
        state_file=tmp_path / "state.json",
        secret_file=secret_path,
        transport=httpx.MockTransport(handler),
    ) as client:
        await client.post(message())

    os.chmod(secret_path, 0o640)
    with pytest.raises(ConfigurationError) as caught:
        RoomClient(base_url=BASE_URL, state_file=tmp_path / "other.json", secret_file=secret_path)
    assert SECRET not in str(caught.value)


def test_secret_file_must_be_owned_by_current_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("RELAY_ROOM_SECRET", raising=False)
    secret_path = tmp_path / "secret"
    secret_path.write_text(f"{SECRET}\n", encoding="utf-8")
    os.chmod(secret_path, 0o600)
    monkeypatch.setattr(os, "getuid", lambda: secret_path.stat().st_uid + 1)

    with pytest.raises(ConfigurationError, match="owned by the current user") as caught:
        RoomClient(base_url=BASE_URL, state_file=tmp_path / "state.json", secret_file=secret_path)

    assert SECRET not in str(caught.value)


@pytest.mark.parametrize("file_from_environment", [False, True])
def test_environment_and_file_secret_conflict_is_rejected(
    file_from_environment: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_path = tmp_path / "does-not-exist"
    monkeypatch.setenv("RELAY_ROOM_SECRET", SECRET)
    kwargs: dict[str, object] = {}
    if file_from_environment:
        monkeypatch.setenv("RELAY_ROOM_SECRET_FILE", str(secret_path))
    else:
        monkeypatch.delenv("RELAY_ROOM_SECRET_FILE", raising=False)
        kwargs["secret_file"] = secret_path

    with pytest.raises(ConfigurationError, match="must not both be configured") as caught:
        RoomClient(base_url=BASE_URL, state_file=tmp_path / "state.json", **kwargs)

    assert SECRET not in str(caught.value)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"base_url": None},
        {"base_url": f"http://{SECRET}@switchboard.test"},
        {"base_url": BASE_URL, "room": "../other"},
    ],
)
def test_invalid_configuration_is_safe(
    kwargs: dict,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("RELAY_BASE_URL", raising=False)
    monkeypatch.setenv("RELAY_ROOM_SECRET", SECRET)

    with pytest.raises(ConfigurationError) as caught:
        RoomClient(state_file=tmp_path / "state.json", **kwargs)

    assert SECRET not in str(caught.value)


async def test_fetch_page_uses_given_cursor_and_never_touches_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_file = tmp_path / "state.json"
    WatermarkStore(state_file).save(Cursor(after=7, epoch=7))
    before = state_file.read_bytes()
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=page([12, 13], epoch=99))

    async with make_client(handler, tmp_path, monkeypatch) as client:
        result = await client.fetch_page(Cursor(after=11, epoch=99), wait=3)

    assert requests[0].url.params["after"] == "11"
    assert requests[0].url.params["epoch"] == "99"
    assert requests[0].url.params["wait"] == "3"
    assert [item.id for item in result.messages] == [12, 13]
    assert state_file.read_bytes() == before
    assert client.cursor == Cursor(after=7, epoch=7)


async def test_fetch_page_does_not_require_a_readable_state_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RELAY_ROOM_SECRET", SECRET)
    unreadable = tmp_path / "state.json"
    unreadable.write_text("not json", encoding="utf-8")

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=page([1]))

    async with RoomClient(
        base_url=BASE_URL,
        room="relay",
        state_file=unreadable,
        transport=httpx.MockTransport(handler),
    ) as client:
        result = await client.fetch_page(Cursor(), wait=0)

    assert [item.id for item in result.messages] == [1]


def test_next_cursor_follows_last_received_id_and_reset_rules() -> None:
    from agent_relay_hub.client import next_cursor
    from agent_relay_hub.models import FetchResult

    def result(ids: list[int], *, reset: bool = False) -> FetchResult:
        return FetchResult.model_validate(page(ids, epoch=50, reset=reset))

    assert next_cursor(Cursor(after=3, epoch=50), result([4, 5])) == Cursor(after=5, epoch=50)
    assert next_cursor(Cursor(after=3, epoch=50), result([])) == Cursor(after=3, epoch=50)
    assert next_cursor(Cursor(after=9, epoch=40), result([], reset=True)) == Cursor(
        after=0, epoch=50
    )
    assert next_cursor(Cursor(after=9, epoch=40), result([2], reset=True)) == Cursor(
        after=2, epoch=50
    )
