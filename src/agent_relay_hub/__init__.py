"""Relay messages between cloud bots and local agents through an openab-sb chat room."""

from agent_relay_hub.client import (
    AuthenticationError,
    ConfigurationError,
    RateLimitError,
    ResponseError,
    RoomClient,
    RoomClientError,
    RoomConnectionError,
    RoomTimeoutError,
)
from agent_relay_hub.models import FetchResult, Message, RoomMessage
from agent_relay_hub.state import Cursor, StateError, WatermarkStore

__version__ = "0.1.0"

__all__ = [
    "AuthenticationError",
    "ConfigurationError",
    "Cursor",
    "FetchResult",
    "Message",
    "RateLimitError",
    "ResponseError",
    "RoomClient",
    "RoomClientError",
    "RoomConnectionError",
    "RoomMessage",
    "RoomTimeoutError",
    "StateError",
    "WatermarkStore",
]
