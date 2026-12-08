"""MCP JSON-RPC over one text frame, per openab-sb's southbound contract (section 3).

The switchboard is the MCP client and the bridge is the server. Every frame is one plain
JSON-RPC 2.0 message; ``handle_frame`` returns the reply frame, or ``None`` when no reply is
due (notifications, and responses the switchboard sends to our own requests).
"""

import json
from typing import Any

from agent_relay_hub import __version__
from agent_relay_hub.bridge_tools import (
    TOOLS,
    UNTRUSTED_NOTE,
    InvalidParams,
    Room,
    UnknownTool,
    call_tool,
)

PROTOCOL_VERSION = "2025-06-18"
SERVER_INFO = {"name": "agent-relay-hub-bridge", "version": __version__}
INSTRUCTIONS = (
    "Relay chat room for Muse and Grok Bot. Use room_post to send and room_fetch to read; "
    "keep the `next` cursor from room_fetch and pass it back on the following call. "
    + UNTRUSTED_NOTE
)

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602


async def handle_frame(room: Room, text: str) -> str | None:
    try:
        frame = json.loads(text)
    except ValueError:
        return _error(None, PARSE_ERROR, "parse error")
    if not isinstance(frame, dict):
        return _error(None, INVALID_REQUEST, "invalid request")
    if "method" not in frame:
        is_response = "id" in frame and ("result" in frame or "error" in frame)
        return None if is_response else _error(frame.get("id"), INVALID_REQUEST, "invalid request")
    if "id" not in frame:
        return None
    return await _dispatch(room, frame["id"], frame["method"], frame.get("params"))


async def _dispatch(room: Room, request_id: Any, method: object, params: object) -> str:
    if method == "initialize":
        return _result(request_id, _initialize_result())
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        return _result(request_id, {"tools": list(TOOLS)})
    if method == "tools/call":
        return await _tools_call(room, request_id, params)
    return _error(request_id, METHOD_NOT_FOUND, "method not found")


async def _tools_call(room: Room, request_id: Any, params: object) -> str:
    if not isinstance(params, dict) or not isinstance(params.get("name"), str):
        return _error(request_id, INVALID_PARAMS, "params.name is required")
    if "arguments" not in params:
        return _error(request_id, INVALID_PARAMS, "params.arguments is required")
    try:
        result = await call_tool(room, params["name"], params["arguments"])
    except UnknownTool:
        return _error(request_id, METHOD_NOT_FOUND, "unknown tool")
    except InvalidParams as error:
        return _error(request_id, INVALID_PARAMS, str(error))
    return _result(request_id, result)


def _initialize_result() -> dict[str, Any]:
    return {
        "protocolVersion": PROTOCOL_VERSION,
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": SERVER_INFO,
        "instructions": INSTRUCTIONS,
    }


def _result(request_id: Any, result: dict[str, Any]) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result})


def _error(request_id: Any, code: int, message: str) -> str:
    error = {"code": code, "message": message}
    return json.dumps({"jsonrpc": "2.0", "id": request_id, "error": error})
