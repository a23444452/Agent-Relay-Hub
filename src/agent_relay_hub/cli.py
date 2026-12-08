import argparse
import asyncio
import json
import os
import sys
from collections.abc import Sequence
from typing import get_args

from pydantic import ValidationError

from agent_relay_hub.client import RoomClient, RoomClientError
from agent_relay_hub.models import Actor, Message, MessageType
from agent_relay_hub.state import StateError


def main(argv: Sequence[str] | None = None) -> int:
    try:
        return asyncio.run(_run(argv))
    except (RoomClientError, StateError, ValidationError) as error:
        sys.stderr.write(f"relay: {_safe_error_message(error)}\n")
        return 1


async def _run(argv: Sequence[str] | None) -> int:
    arguments = _parser().parse_args(argv)
    async with RoomClient() as client:
        if arguments.command == "post":
            message = Message.model_validate(
                {
                    "from": arguments.sender,
                    "to": arguments.to,
                    "type": arguments.type,
                    "ref": arguments.ref,
                    "body": arguments.body,
                }
            )
            _write_json({"id": await client.post(message)})
        else:
            result = await client.fetch(wait=arguments.wait)
            for message in result.messages:
                view = message.model_dump(by_alias=True, mode="json")
                _write_json({**view, "contract_valid": message.contract_valid})
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="relay")
    commands = parser.add_subparsers(dest="command", required=True)

    post = commands.add_parser("post")
    sender_default = os.environ.get("RELAY_FROM")
    post.add_argument(
        "--from",
        dest="sender",
        default=sender_default,
        required=sender_default is None,
        type=_actor,
        choices=get_args(Actor),
    )
    post.add_argument("--to", required=True, choices=get_args(Actor))
    post.add_argument("--type", required=True, choices=get_args(MessageType))
    post.add_argument("--ref")
    post.add_argument("--body", required=True)

    fetch = commands.add_parser("fetch")
    fetch.add_argument("--wait", type=_wait, default=25)
    return parser


def _actor(value: str) -> str:
    if value not in get_args(Actor):
        actors = ", ".join(get_args(Actor))
        raise argparse.ArgumentTypeError(
            f"must be a valid Actor; set --from or RELAY_FROM to one of: {actors}"
        )
    return value


def _wait(value: str) -> int:
    try:
        wait = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("wait must be an integer between 0 and 25") from None
    if not 0 <= wait <= 25:
        raise argparse.ArgumentTypeError("wait must be an integer between 0 and 25")
    return wait


def _write_json(value: object) -> None:
    rendered = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    sys.stdout.write(f"{rendered}\n")


def _safe_error_message(error: Exception) -> str:
    if not isinstance(error, ValidationError):
        return str(error)
    details = []
    for item in error.errors():
        location = ".".join(str(part) for part in item["loc"])
        details.append(f"{location}: {item['msg']}")
    return f"Invalid message ({'; '.join(details)})"
