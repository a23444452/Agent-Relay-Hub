import asyncio
import json
import logging
import random

import pytest
from websockets.asyncio.server import ServerConnection, serve
from websockets.datastructures import Headers
from websockets.http11 import Request, Response

from agent_relay_hub.bridge_daemon import (
    BACKOFF_CAP,
    UNAUTHORIZED_RETRY,
    Backoff,
    Stop,
    next_action,
    run_bridge,
)
from agent_relay_hub.models import FetchResult, Message
from agent_relay_hub.state import Cursor

SECRET = "bridge-unit-secret"  # noqa: S105


class FakeRoom:
    def __init__(self) -> None:
        self.posted: list[Message] = []

    async def post(self, message: Message) -> int:
        self.posted.append(message)
        return 11

    async def fetch_page(self, cursor: Cursor, wait: int = 25) -> FetchResult:
        await asyncio.sleep(0.05)
        return FetchResult.model_validate(
            {"room": "relay", "latest": 0, "epoch": 1, "messages": []}
        )


class RecordingSleep:
    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)


def test_backoff_doubles_to_cap_with_jitter_and_resets() -> None:
    backoff = Backoff(rng=random.Random(1))
    delays = [backoff.next_delay() for _ in range(10)]

    for attempt, delay in enumerate(delays):
        base = min(2**attempt, BACKOFF_CAP)
        assert base * 0.8 <= delay <= base * 1.2
    backoff.connected_for(61)
    assert 0.8 <= backoff.next_delay() <= 1.2


def test_short_connection_does_not_reset_backoff() -> None:
    backoff = Backoff(rng=random.Random(1))
    backoff.next_delay()
    backoff.next_delay()
    backoff.connected_for(5)
    assert backoff.next_delay() >= 3.2


@pytest.mark.parametrize(
    ("close_code", "status", "expected"),
    [
        (4002, None, Stop),
        (4003, None, Stop),
        (4005, None, "backoff"),
        (1001, None, "backoff"),
        (1000, None, "backoff"),
        (None, None, "backoff"),
        (None, 401, UNAUTHORIZED_RETRY),
        (None, 403, "backoff"),
        (None, 502, "backoff"),
    ],
)
def test_next_action_follows_the_contract(
    close_code: int | None, status: int | None, expected: object
) -> None:
    action = next_action(close_code=close_code, status=status)
    if expected is Stop:
        assert isinstance(action, Stop)
    else:
        assert action == expected


@pytest.mark.parametrize("name", ["httpx", "httpcore"])
def test_http_loggers_stay_at_info_even_with_debug_root(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(logging.getLogger(), "level", logging.DEBUG)

    logger = logging.getLogger(name)
    assert logger.level == logging.INFO
    assert not logger.isEnabledFor(logging.DEBUG)


# The fake switchboard logs request headers at DEBUG too; keep its log out of the check.
quiet_server_log = logging.getLogger("tests.fake_switchboard")
quiet_server_log.setLevel(logging.INFO)


async def fake_switchboard(handler, process_request=None):
    return await serve(
        handler, "127.0.0.1", 0, process_request=process_request, logger=quiet_server_log
    )


def attach_url(server) -> str:
    port = server.sockets[0].getsockname()[1]
    return f"ws://127.0.0.1:{port}/vm/attach"


async def test_bridge_serves_mcp_session_then_stops_on_replaced() -> None:
    seen: dict = {}
    room = FakeRoom()

    async def handler(connection: ServerConnection) -> None:
        seen["auth"] = connection.request.headers.get("Authorization")
        await connection.send(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}))
        seen["init"] = json.loads(await connection.recv())
        await connection.send(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        slow = {"jsonrpc": "2.0", "id": 2, "method": "tools/call"}
        slow["params"] = {"name": "room_fetch", "arguments": {}}
        fast = {"jsonrpc": "2.0", "id": 3, "method": "tools/call"}
        fast["params"] = {
            "name": "room_post",
            "arguments": {"from": "muse", "to": "grok-bot", "type": "ping", "body": "hi"},
        }
        await connection.send(json.dumps(slow))
        await connection.send(json.dumps(fast))
        replies = [json.loads(await connection.recv()) for _ in range(2)]
        seen["reply_ids"] = [reply["id"] for reply in replies]
        await connection.close(4002, "replaced")

    sleep = RecordingSleep()
    async with await fake_switchboard(handler) as server:
        reason = await asyncio.wait_for(
            run_bridge(attach_url(server), SECRET, room, sleep=sleep), timeout=5
        )

    assert reason == "stopped: close code 4002"
    assert seen["auth"] == f"Bearer {SECRET}"
    assert seen["init"]["result"]["serverInfo"]["name"] == "agent-relay-hub-bridge"
    assert seen["reply_ids"] == [3, 2]
    assert len(room.posted) == 1
    assert sleep.delays == []


async def test_bridge_redials_after_restart_then_stops_on_revoked() -> None:
    dials: list[int] = []

    async def handler(connection: ServerConnection) -> None:
        dials.append(1)
        await connection.close(1001 if len(dials) == 1 else 4003, "bye")

    sleep = RecordingSleep()
    async with await fake_switchboard(handler) as server:
        reason = await asyncio.wait_for(
            run_bridge(attach_url(server), SECRET, FakeRoom(), sleep=sleep), timeout=5
        )

    assert reason == "stopped: close code 4003"
    assert len(dials) == 2
    assert len(sleep.delays) == 1
    assert 0.8 <= sleep.delays[0] <= 1.2


async def test_unauthorized_waits_five_minutes_and_never_logs_secret(
    caplog: pytest.LogCaptureFixture,
) -> None:
    attempts: list[int] = []

    def reject(_connection: ServerConnection, _request: Request) -> Response:
        attempts.append(1)
        return Response(401, "Unauthorized", Headers(), b"no")

    async def handler(_connection: ServerConnection) -> None:  # pragma: no cover
        raise AssertionError("must not attach")

    class StopAfterTwo(RecordingSleep):
        async def __call__(self, delay: float) -> None:
            await super().__call__(delay)
            if len(self.delays) == 2:
                raise asyncio.CancelledError

    sleep = StopAfterTwo()
    caplog.set_level("DEBUG")
    async with await fake_switchboard(handler, process_request=reject) as server:
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(
                run_bridge(attach_url(server), SECRET, FakeRoom(), sleep=sleep), timeout=5
            )

    assert sleep.delays == [UNAUTHORIZED_RETRY, UNAUTHORIZED_RETRY]
    assert len(attempts) == 2
    assert SECRET not in caplog.text


def test_backoff_stays_capped_after_very_many_retries() -> None:
    backoff = Backoff(rng=random.Random(3))
    delays = [backoff.next_delay() for _ in range(2000)]

    assert all(BACKOFF_CAP * 0.8 <= delay <= BACKOFF_CAP * 1.2 for delay in delays[10:])


async def test_malformed_handshake_response_redials_with_backoff() -> None:
    async def not_websocket(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"garbage that is not HTTP\r\n\r\n")
        await writer.drain()
        writer.close()

    class StopAfterTwo(RecordingSleep):
        async def __call__(self, delay: float) -> None:
            await super().__call__(delay)
            if len(self.delays) == 2:
                raise asyncio.CancelledError

    sleep = StopAfterTwo()
    server = await asyncio.start_server(not_websocket, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    async with server:
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(
                run_bridge(f"ws://127.0.0.1:{port}/vm/attach", SECRET, FakeRoom(), sleep=sleep),
                timeout=5,
            )

    assert len(sleep.delays) == 2
    assert 0.8 <= sleep.delays[0] <= 1.2
    assert 1.6 <= sleep.delays[1] <= 2.4
