import os
import tempfile
from contextlib import suppress
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from agent_relay_hub.models import MAX_ID


class StateError(Exception):
    pass


class Cursor(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    after: int = Field(default=0, ge=0, le=MAX_ID)
    epoch: int = Field(default=0, ge=0, le=MAX_ID)


class WatermarkStore:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path).expanduser()

    def load(self) -> Cursor:
        if not self._path.exists():
            return Cursor()
        try:
            return Cursor.model_validate_json(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise StateError("Could not read the room watermark state") from None

    def save(self, cursor: Cursor) -> None:
        temporary_path: Path | None = None
        try:
            self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self._path.parent,
                prefix=f".{self._path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
                os.chmod(temporary.name, 0o600)
                temporary.write(f"{cursor.model_dump_json()}\n")
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_path, self._path)
        except OSError:
            if temporary_path is not None:
                with suppress(OSError):
                    temporary_path.unlink()
            raise StateError("Could not persist the room watermark state") from None


def default_state_path(room: str) -> Path:
    state_home = os.environ.get("XDG_STATE_HOME")
    root = Path(state_home).expanduser() if state_home else Path.home() / ".local" / "state"
    return root / "agent-relay-hub" / f"{room}.json"
