"""Dial openab-sb's ``/vm/attach`` and serve the room tools on that socket.

Implements sections 2 and 5 of openab-sb's southbound contract: a ``401`` waits five
minutes, close codes ``4002`` (replaced) and ``4003`` (revoked) stop for good, everything
else redials with backoff (1 s doubling to 60 s, ±20 % jitter, reset after 60 s up).
"""

import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidStatus

from agent_relay_hub.bridge_rpc import handle_frame
from agent_relay_hub.bridge_tools import Room

BACKOFF_START = 1.0
BACKOFF_CAP = 60.0
MAX_DOUBLINGS = 6  # 1 s * 2**6 = 64 s, already past the cap
BACKOFF_JITTER = 0.2
STABLE_AFTER = 60.0
UNAUTHORIZED_RETRY = 300.0
STOP_CODES = frozenset({4002, 4003})
MAX_FRAME = 16 * 1024 * 1024

log = logging.getLogger("agent_relay_hub.bridge")
# websockets logs every request header at DEBUG, including Authorization. Its connection
# logger is pinned to INFO so the secret never reaches a log, whatever the root level is.
socket_log = logging.getLogger("agent_relay_hub.bridge.socket")
socket_log.setLevel(logging.INFO)
# Keep HTTP request logging defensive if library versions add headers at DEBUG.
logging.getLogger("httpx").setLevel(logging.INFO)
logging.getLogger("httpcore").setLevel(logging.INFO)
Sleep = Callable[[float], Awaitable[None]]


@dataclass(frozen=True)
class Stop:
    reason: str


@dataclass
class Backoff:
    rng: random.Random = field(default_factory=random.Random)
    attempt: int = 0

    def next_delay(self) -> float:
        base = min(BACKOFF_START * 2 ** min(self.attempt, MAX_DOUBLINGS), BACKOFF_CAP)
        self.attempt = min(self.attempt + 1, MAX_DOUBLINGS)
        return base * self.rng.uniform(1 - BACKOFF_JITTER, 1 + BACKOFF_JITTER)

    def connected_for(self, seconds: float) -> None:
        if seconds >= STABLE_AFTER:
            self.attempt = 0


def next_action(*, close_code: int | None, status: int | None) -> Stop | float | str:
    """What to do after a dial or a session ends: stop, wait this long, or ``"backoff"``."""
    if close_code in STOP_CODES:
        return Stop(f"close code {close_code}")
    if status == 401:
        return UNAUTHORIZED_RETRY
    return "backoff"


async def run_bridge(
    url: str,
    secret: str,
    room: Room,
    *,
    sleep: Sleep = asyncio.sleep,
    backoff: Backoff | None = None,
) -> str:
    """Keep the bridge attached until the switchboard says stop. Returns why it stopped."""
    backoff = backoff or Backoff()
    while True:
        close_code, status, uptime = await _attach_once(url, secret, room)
        backoff.connected_for(uptime)
        action = next_action(close_code=close_code, status=status)
        if isinstance(action, Stop):
            log.warning("bridge stopped: %s", action.reason)
            return f"stopped: {action.reason}"
        delay = action if isinstance(action, float) else backoff.next_delay()
        log.info("redialing in %.1f s (close=%s status=%s)", delay, close_code, status)
        await sleep(delay)


async def _attach_once(url: str, secret: str, room: Room) -> tuple[int | None, int | None, float]:
    headers = {"Authorization": f"Bearer {secret}"}
    started = time.monotonic()
    try:
        async with connect(
            url, additional_headers=headers, max_size=MAX_FRAME, logger=socket_log
        ) as socket:
            log.info("attached to switchboard")
            started = time.monotonic()
            close_code = await _serve(socket, room)
            return close_code, None, time.monotonic() - started
    except InvalidStatus as error:
        status = error.response.status_code
        log.warning("switchboard refused attach with HTTP %s", status)
        return None, status, 0.0
    except InvalidHandshake as error:
        # Not a WebSocket answer (a proxy error page, garbage): retry with backoff.
        # Only the type is logged; the raw response may echo request headers.
        log.warning("switchboard handshake failed: %s", type(error).__name__)
        return None, None, 0.0
    except ConnectionClosed as error:
        return _close_code(error), None, time.monotonic() - started
    except OSError as error:
        log.warning("could not reach switchboard: %s", type(error).__name__)
        return None, None, 0.0


async def _serve(socket: ClientConnection, room: Room) -> int | None:
    tasks: set[asyncio.Task[None]] = set()
    try:
        async for frame in socket:
            if isinstance(frame, bytes):
                continue
            task = asyncio.create_task(_reply(socket, room, frame))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
    except ConnectionClosed as error:
        return _close_code(error)
    finally:
        for task in tasks:
            task.cancel()
    return socket.close_code


async def _reply(socket: ClientConnection, room: Room, frame: str) -> None:
    reply = await handle_frame(room, frame)
    if reply is None:
        return
    try:
        await socket.send(reply)
    except ConnectionClosed:
        log.info("socket closed before a reply could be sent")


def _close_code(error: ConnectionClosed) -> int | None:
    return error.rcvd.code if error.rcvd is not None else None
