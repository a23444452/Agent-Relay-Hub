import json
import subprocess
from collections.abc import Mapping
from pathlib import Path

import httpx
import pytest

from agent_relay_hub.client import RoomClient
from agent_relay_hub.notify import run_notify
from agent_relay_hub.notify_state import RoleSummary, SummaryStore
from agent_relay_hub.state import Cursor, StateError, WatermarkStore

SECRET = "notify-transaction-fake-secret"  # noqa: S105
TIMESTAMP = "2026-12-08T00:00:00+00:00"


class StopRoom(Exception):
    pass


class AbortCommit(Exception):
    pass


def page() -> dict[str, object]:
    return {
        "room": "relay",
        "latest": 1,
        "epoch": 42,
        "reset": False,
        "messages": [
            {
                "id": 1,
                "from": "muse",
                "to": "lead",
                "type": "task",
                "body": "private body",
                "ts": TIMESTAMP,
            }
        ],
    }


def make_room(handler, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> RoomClient:
    monkeypatch.setenv("RELAY_ROOM_SECRET", SECRET)
    return RoomClient(
        base_url="https://switchboard.test",
        state_file=tmp_path / "watermark.json",
        transport=httpx.MockTransport(handler),
    )


class FlakySummaryStore(SummaryStore):
    def __init__(self, path: Path, watermark_path: Path) -> None:
        super().__init__(path)
        self.watermark_path = watermark_path
        self.cursors_during_failure: list[Cursor] = []
        self.failures = 1

    def save(self, summaries: Mapping[str, RoleSummary]) -> None:
        if self.failures:
            self.failures -= 1
            self.cursors_during_failure.append(WatermarkStore(self.watermark_path).load())
            raise StateError("fake summary write failure")
        super().save(summaries)


class FakeHC:
    def __init__(self, watermark_path: Path | None = None) -> None:
        self.watermark_path = watermark_path
        self.sent: list[list[str]] = []
        self.cursors_at_send: list[Cursor] = []

    def __call__(self, argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if argv[1] == "ls":
            stdout = json.dumps({"terminals": [{"address": "t-lead", "state": "live"}]})
            return subprocess.CompletedProcess(argv, 0, stdout, "")
        self.sent.append(argv)
        if self.watermark_path is not None:
            self.cursors_at_send.append(WatermarkStore(self.watermark_path).load())
        return subprocess.CompletedProcess(argv, 0, "", "")


async def test_summary_write_failure_keeps_real_watermark_and_retries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    requests = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        if requests >= 2:
            raise StopRoom
        requests += 1
        return httpx.Response(200, json=page())

    room = make_room(handler, tmp_path, monkeypatch)
    store = FlakySummaryStore(tmp_path / "pending.json", tmp_path / "watermark.json")
    delays: list[float] = []

    async def sleep(delay: float) -> None:
        delays.append(delay)

    async with room:
        with pytest.raises(StopRoom):
            await run_notify(
                room,
                ("lead",),
                store=store,
                deliver=lambda batch, roles: None,
                sleep=sleep,
            )

    assert requests == 2
    assert delays == [5.0]
    assert store.cursors_during_failure == [Cursor()]
    assert WatermarkStore(tmp_path / "watermark.json").load() == Cursor(after=1, epoch=42)
    assert store.load()["lead"].count == 1


async def test_abort_after_summary_before_watermark_replays_on_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    room = make_room(lambda request: httpx.Response(200, json=page()), tmp_path, monkeypatch)
    store = SummaryStore(tmp_path / "pending.json")
    real_save = room._store.save

    def abort_save(cursor: Cursor) -> None:
        raise AbortCommit

    monkeypatch.setattr(room._store, "save", abort_save)
    async with room:
        with pytest.raises(AbortCommit):
            await run_notify(room, ("lead",), store=store, deliver=lambda batch, roles: None)

    assert store.load()["lead"].count == 1
    assert WatermarkStore(tmp_path / "watermark.json").load() == Cursor()
    monkeypatch.setattr(room._store, "save", real_save)

    requests = 0

    def restart_handler(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        if requests > 1:
            raise StopRoom
        return httpx.Response(200, json=page())

    restarted_room = make_room(restart_handler, tmp_path, monkeypatch)
    hc = FakeHC()
    async with restarted_room:
        with pytest.raises(StopRoom):
            await run_notify(restarted_room, ("lead",), store=store, runner=hc)

    assert len(hc.sent) == 1
    assert "有 1 則" in hc.sent[0][3]
    assert WatermarkStore(tmp_path / "watermark.json").load() == Cursor(after=1, epoch=42)
    assert store.load()["lead"].count == 1


async def test_new_summary_is_cleared_only_after_watermark_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    requests = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        if requests > 2:
            raise StopRoom
        payload = page()
        if requests == 2:
            payload["messages"] = []
        return httpx.Response(200, json=payload)

    room = make_room(handler, tmp_path, monkeypatch)
    store = SummaryStore(tmp_path / "pending.json")
    hc = FakeHC(tmp_path / "watermark.json")

    async with room:
        with pytest.raises(StopRoom):
            await run_notify(room, ("lead",), store=store, runner=hc)

    assert len(hc.sent) == 1
    assert hc.cursors_at_send == [Cursor(after=1, epoch=42)]
    assert store.load() == {}
