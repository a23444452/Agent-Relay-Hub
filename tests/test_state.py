import json
import os
import stat
from pathlib import Path

import pytest

from agent_relay_hub.state import Cursor, StateError, WatermarkStore


def test_missing_state_returns_origin(tmp_path: Path) -> None:
    assert WatermarkStore(tmp_path / "state.json").load() == Cursor(after=0, epoch=0)


def test_save_loads_immutable_cursor_and_uses_mode_600(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "state.json"
    store = WatermarkStore(path)

    store.save(Cursor(after=42, epoch=99))

    assert store.load() == Cursor(after=42, epoch=99)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert json.loads(path.read_text(encoding="utf-8")) == {"after": 42, "epoch": 99}


def test_atomic_replace_preserves_previous_state_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "state.json"
    store = WatermarkStore(path)
    store.save(Cursor(after=1, epoch=2))

    def fail_replace(source: object, destination: object) -> None:
        raise OSError("simulated rename failure")

    monkeypatch.setattr(os, "replace", fail_replace)

    with pytest.raises(StateError, match="persist"):
        store.save(Cursor(after=3, epoch=4))
    assert store.load() == Cursor(after=1, epoch=2)
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("content", ["not json", '{"after": -1, "epoch": 2}', "[]"])
def test_invalid_state_is_a_recognizable_error(tmp_path: Path, content: str) -> None:
    path = tmp_path / "state.json"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(StateError, match="read"):
        WatermarkStore(path).load()
