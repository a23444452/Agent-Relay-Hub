import os
import uuid
from pathlib import Path

import pytest

from agent_relay_hub.client import RoomClient
from agent_relay_hub.models import Message

pytestmark = pytest.mark.skipif(
    not os.environ.get("RELAY_ROOM_SECRET"),
    reason="RELAY_ROOM_SECRET is required for the local switchboard integration test",
)


async def test_local_switchboard_post_and_fetch(tmp_path: Path) -> None:
    marker = uuid.uuid4().hex
    message = Message.model_validate(
        {
            "from": "worker",
            "to": "all",
            "type": "report",
            "ref": marker,
            "body": f"room client integration test {marker}",
        }
    )

    async with RoomClient(
        base_url="http://127.0.0.1:8790",
        room="relay",
        state_file=tmp_path / "state.json",
    ) as client:
        for _ in range(20):
            previous = await client.fetch(wait=0)
            if not previous.messages:
                break
        else:
            pytest.fail("Could not drain the local room backlog")

        message_id = await client.post(message)
        result = await client.fetch(wait=0)

    received = [item for item in result.messages if item.id == message_id]
    assert len(received) == 1
    assert received[0].ref == marker
