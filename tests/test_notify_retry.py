import asyncio
import json
import os
import stat
import subprocess
from contextlib import suppress
from pathlib import Path

import pytest

from agent_relay_hub.client import next_cursor
from agent_relay_hub.models import FetchResult, RoomMessage
from agent_relay_hub.notify import deliver_notifications, run_notify
from agent_relay_hub.notify_state import RoleSummary, SummaryStore
from agent_relay_hub.state import Cursor

PRIVATE_CONTENT = "private-body-that-must-not-be-stored"


def message(
    message_id: int,
    *,
    sender: str = "muse",
    recipient: str = "lead",
    body: str = "hello",
) -> RoomMessage:
    return RoomMessage.model_validate(
        {
            "id": message_id,
            "from": sender,
            "to": recipient,
            "type": "task",
            "body": body,
            "ts": "2026-12-08T00:00:00+00:00",
        }
    )


def page(messages: list[RoomMessage]) -> FetchResult:
    return FetchResult.model_validate(
        {
            "room": "relay",
            "latest": messages[-1].id if messages else 0,
            "epoch": 42,
            "messages": [item.model_dump(by_alias=True, mode="json") for item in messages],
        }
    )


class FakeHC:
    def __init__(
        self,
        terminals_by_role: dict[str, list[dict[str, str]]] | None = None,
        *,
        send_returncodes: list[int] | None = None,
        events: list[str] | None = None,
    ) -> None:
        self.terminals_by_role = terminals_by_role or {"lead": []}
        self.send_returncodes = list(send_returncodes or [])
        self.events = events
        self.sent: list[list[str]] = []

    def __call__(self, argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if argv[1] == "ls":
            role = argv[-1].split("=", 1)[1]
            stdout = json.dumps({"terminals": self.terminals_by_role.get(role, [])})
            return subprocess.CompletedProcess(argv, 0, stdout, "")
        self.sent.append(argv)
        if self.events is not None:
            self.events.append("send")
        returncode = self.send_returncodes.pop(0) if self.send_returncodes else 0
        return subprocess.CompletedProcess(argv, returncode, "", "")


class StopRoom(Exception):
    pass


class FakeRoom:
    def __init__(self, results: list[FetchResult], events: list[str] | None = None) -> None:
        self.results = list(results)
        self.events = events
        self._cursor = Cursor()

    @property
    def cursor(self) -> Cursor:
        return self._cursor

    async def fetch_page(self, cursor: Cursor, wait: int = 25) -> FetchResult:
        await asyncio.sleep(0.01)
        if self.events is not None:
            self.events.append("fetch")
        if not self.results:
            raise StopRoom
        return self.results.pop(0)

    def commit_fetch(self, result: FetchResult) -> FetchResult:
        self._cursor = next_cursor(self.cursor, result)
        return result


def test_summary_store_is_private_atomic_and_separate_from_watermark(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    summary_path = tmp_path / "pending.json"
    watermark_path = tmp_path / "watermark.json"
    replacements: list[tuple[Path, Path]] = []
    real_replace = os.replace

    def record_replace(source: str | Path, destination: str | Path) -> None:
        replacements.append((Path(source), Path(destination)))
        real_replace(source, destination)

    monkeypatch.setattr("agent_relay_hub.notify_state.os.replace", record_replace)
    store = SummaryStore(summary_path)
    summary = RoleSummary(count=2, senders=("muse", "unknown"))

    store.save({"lead": summary})

    assert summary_path != watermark_path
    assert stat.S_IMODE(summary_path.stat().st_mode) == 0o600
    assert replacements[-1][1] == summary_path
    assert replacements[-1][0].parent == summary_path.parent
    assert store.load() == {"lead": summary}
    assert json.loads(summary_path.read_text(encoding="utf-8")) == {
        "version": 1,
        "roles": {"lead": {"count": 2, "senders": ["muse", "unknown"]}},
    }


def test_failed_hc_send_is_retried_then_not_repeated_after_success(tmp_path: Path) -> None:
    store = SummaryStore(tmp_path / "pending.json")
    hc = FakeHC(
        {"lead": [{"address": "t-lead", "state": "live"}]},
        send_returncodes=[1, 0],
    )

    deliver_notifications((message(1, body=PRIVATE_CONTENT),), ("lead",), store=store, runner=hc)
    assert store.load()["lead"].count == 1
    assert PRIVATE_CONTENT not in (tmp_path / "pending.json").read_text(encoding="utf-8")

    deliver_notifications((), ("lead",), store=store, runner=hc)
    assert len(hc.sent) == 2
    assert store.load() == {}

    deliver_notifications((), ("lead",), store=store, runner=hc)
    assert len(hc.sent) == 2


def test_no_live_terminal_keeps_summary_until_one_appears(tmp_path: Path) -> None:
    store = SummaryStore(tmp_path / "pending.json")
    hc = FakeHC()

    deliver_notifications((message(1),), ("lead",), store=store, runner=hc)
    assert hc.sent == []
    assert store.load()["lead"].count == 1

    hc.terminals_by_role = {"lead": [{"address": "t-new", "state": "live"}]}
    deliver_notifications((), ("lead",), store=store, runner=hc)

    assert len(hc.sent) == 1
    assert hc.sent[0][2] == "t-new"
    assert store.load() == {}


async def test_restart_sends_persisted_summary_before_first_fetch(tmp_path: Path) -> None:
    store = SummaryStore(tmp_path / "pending.json")
    store.save({"lead": RoleSummary(count=2, senders=("muse", "worker"))})
    events: list[str] = []
    room = FakeRoom([], events)
    hc = FakeHC({"lead": [{"address": "t-lead", "state": "live"}]}, events=events)

    with pytest.raises(StopRoom):
        await run_notify(room, ("lead",), store=store, runner=hc, delay=0)

    assert events[:2] == ["send", "fetch"]
    assert len(hc.sent) == 1
    assert "有 2 則" in hc.sent[0][3]
    assert "來自 muse、worker" in hc.sent[0][3]
    assert store.load() == {}


async def test_empty_poll_retries_pending_summary(tmp_path: Path) -> None:
    store = SummaryStore(tmp_path / "pending.json")
    room = FakeRoom([page([message(1)]), page([])])
    hc = FakeHC(
        {"lead": [{"address": "t-lead", "state": "live"}]},
        send_returncodes=[1, 0],
    )

    with pytest.raises(StopRoom):
        await run_notify(room, ("lead",), store=store, runner=hc, delay=0)

    assert len(hc.sent) == 2
    assert store.load() == {}


def test_roles_accumulate_and_clear_independently(tmp_path: Path) -> None:
    store = SummaryStore(tmp_path / "pending.json")
    hc = FakeHC({"lead": [{"address": "t-lead", "state": "live"}], "worker": []})

    deliver_notifications(
        (message(1, recipient="all"),), ("lead", "worker"), store=store, runner=hc
    )
    deliver_notifications(
        (message(2, sender="lead", recipient="worker"),),
        ("lead", "worker"),
        store=store,
        runner=hc,
    )

    remaining = store.load()
    assert "lead" not in remaining
    assert remaining["worker"].count == 2
    assert remaining["worker"].senders == ("muse", "lead")


def test_all_local_roles_route_and_clear_summaries_independently(tmp_path: Path) -> None:
    store = SummaryStore(tmp_path / "pending.json")
    roles = ("lead", "reviewer", "worker", "scout")
    hc = FakeHC(
        {
            "lead": [{"address": "t-lead", "state": "live"}],
            "reviewer": [],
            "worker": [],
            "scout": [{"address": "t-scout", "state": "live"}],
        }
    )
    messages = (
        message(1, sender="muse", recipient="all"),
        message(2, sender="lead", recipient="lead"),
        message(3, sender="reviewer", recipient="worker"),
        message(4, sender="worker", recipient="reviewer"),
        message(5, sender="scout", recipient="scout"),
        message(6, sender="outside", recipient="scout"),
    )

    deliver_notifications(messages, roles, store=store, runner=hc)

    remaining = store.load()
    assert set(remaining) == {"reviewer", "worker"}
    assert remaining["reviewer"].count == 2
    assert remaining["worker"].count == 2
    assert len(hc.sent) == 2
    assert hc.sent[0][2] == "t-lead"
    assert "有 1 則寄給 lead" in hc.sent[0][3]
    assert hc.sent[1][2] == "t-scout"
    assert "有 2 則寄給 scout" in hc.sent[1][3]
    assert "unknown" in hc.sent[1][3]

    hc.terminals_by_role["reviewer"] = [{"address": "t-reviewer", "state": "live"}]
    deliver_notifications((), roles, store=store, runner=hc)
    assert set(store.load()) == {"worker"}
    assert "有 2 則寄給 reviewer" in hc.sent[-1][3]

    hc.terminals_by_role["worker"] = [{"address": "t-worker", "state": "live"}]
    deliver_notifications((), roles, store=store, runner=hc)
    assert "有 2 則寄給 worker" in hc.sent[-1][3]
    assert store.load() == {}


def test_summary_count_is_capped_in_reminder_but_not_in_storage(tmp_path: Path) -> None:
    store = SummaryStore(tmp_path / "pending.json")
    hc = FakeHC({"lead": [{"address": "t-lead", "state": "live"}]}, send_returncodes=[1, 0])

    deliver_notifications(
        tuple(message(index + 1) for index in range(100)),
        ("lead",),
        store=store,
        runner=hc,
    )

    assert store.load()["lead"].count == 100
    deliver_notifications((), ("lead",), store=store, runner=hc)
    assert "有 99+ 則" in hc.sent[1][3]
    assert store.load() == {}


class BlockingRoom:
    def __init__(self, result: FetchResult) -> None:
        self.result = result
        self.waiting = asyncio.Event()
        self._cursor = Cursor()

    @property
    def cursor(self) -> Cursor:
        return self._cursor

    async def fetch_page(self, cursor: Cursor, wait: int = 25) -> FetchResult:
        if self.result is not None:
            result = self.result
            self.result = None
            return result
        self.waiting.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    def commit_fetch(self, result: FetchResult) -> FetchResult:
        self._cursor = next_cursor(self.cursor, result)
        return result


async def test_abort_after_fetch_before_delayed_send_is_replayed_on_restart(
    tmp_path: Path,
) -> None:
    store = SummaryStore(tmp_path / "pending.json")
    room = BlockingRoom(page([message(1)]))
    hc = FakeHC({"lead": [{"address": "t-lead", "state": "live"}]})
    task = asyncio.create_task(run_notify(room, ("lead",), store=store, runner=hc, delay=0.2))
    await asyncio.wait_for(room.waiting.wait(), timeout=1)

    task.cancel()
    await asyncio.sleep(0)
    try:
        assert store.load()["lead"].count == 1
        assert hc.sent == []
    finally:
        with suppress(asyncio.CancelledError):
            await task

    with pytest.raises(StopRoom):
        await run_notify(FakeRoom([]), ("lead",), store=store, runner=hc, delay=0)

    assert len(hc.sent) == 1
    assert store.load() == {}
