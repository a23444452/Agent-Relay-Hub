"""``relay-bridge``: run the MCP bridge as a long-lived service (launchd on the Mac mini)."""

import asyncio
import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from agent_relay_hub.bridge_daemon import run_bridge
from agent_relay_hub.client import ConfigurationError, RoomClient, read_secret_file

DEFAULT_ATTACH_URL = "ws://127.0.0.1:8790/vm/attach"
DEFAULT_BASE_URL = "http://127.0.0.1:8790"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
EXIT_CONFIG = 78  # sysexits EX_CONFIG
EXIT_INTERRUPTED = 130


@dataclass(frozen=True)
class Settings:
    attach_url: str
    secret: str


def load_settings() -> Settings:
    attach_url = os.environ.get("BRIDGE_ATTACH_URL", DEFAULT_ATTACH_URL)
    secret_path = os.environ.get("BRIDGE_SECRET_FILE")
    if not secret_path:
        raise ConfigurationError("BRIDGE_SECRET_FILE is not configured")
    secret = read_secret_file(Path(secret_path).expanduser())
    _check_attach_url(attach_url, secret)
    return Settings(attach_url, secret)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        settings = load_settings()
        reason = asyncio.run(_serve(settings))
    except ConfigurationError as error:
        sys.stderr.write(f"relay-bridge: {error}\n")
        return EXIT_CONFIG
    except KeyboardInterrupt:
        return EXIT_INTERRUPTED
    logging.getLogger("agent_relay_hub.bridge").info("exiting: %s", reason)
    return 0


async def _serve(settings: Settings) -> str:
    base_url = os.environ.get("RELAY_BASE_URL", DEFAULT_BASE_URL)
    async with RoomClient(base_url=base_url) as room:
        return await run_bridge(settings.attach_url, settings.secret, room)


def _check_attach_url(url: str, secret: str) -> None:
    try:
        parsed = urlsplit(url)
        has_forbidden_parts = (
            parsed.username is not None
            or parsed.password is not None
            or bool(parsed.query)
            or bool(parsed.fragment)
        )
        loopback = parsed.hostname in LOOPBACK_HOSTS
    except ValueError:
        raise ConfigurationError(
            "BRIDGE_ATTACH_URL must use wss:// unless it is loopback"
        ) from None
    if has_forbidden_parts or secret in url:
        raise ConfigurationError("BRIDGE_ATTACH_URL must use wss:// unless it is loopback")
    if parsed.scheme == "wss":
        return
    if parsed.scheme == "ws" and loopback:
        return
    raise ConfigurationError("BRIDGE_ATTACH_URL must use wss:// unless it is loopback")
