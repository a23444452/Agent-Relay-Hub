import os
import tempfile
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator

from agent_relay_hub.models import ACTORS
from agent_relay_hub.state import StateError

LOCAL_ROLES = frozenset({"lead", "reviewer", "worker", "scout"})
ALLOWED_SENDERS = ACTORS | {"unknown"}


class RoleSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    count: int = Field(ge=1)
    senders: Annotated[tuple[str, ...], BeforeValidator(tuple)] = Field(min_length=1)

    @field_validator("senders")
    @classmethod
    def validate_senders(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(sender not in ALLOWED_SENDERS for sender in value):
            raise ValueError("sender must be an Actor or unknown")
        if len(set(value)) != len(value):
            raise ValueError("senders must be unique")
        return value


class SummaryDocument(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    version: Literal[1] = 1
    roles: dict[str, RoleSummary] = Field(default_factory=dict)

    @field_validator("roles")
    @classmethod
    def validate_roles(cls, value: dict[str, RoleSummary]) -> dict[str, RoleSummary]:
        if any(role not in LOCAL_ROLES for role in value):
            raise ValueError("unknown local role")
        return value


class SummaryStore:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path).expanduser()
        self._lock = threading.RLock()

    @contextmanager
    def locked(self) -> Iterator[None]:
        with self._lock:
            yield

    def load(self) -> dict[str, RoleSummary]:
        with self._lock:
            if not self._path.exists():
                return {}
            try:
                document = SummaryDocument.model_validate_json(
                    self._path.read_text(encoding="utf-8")
                )
            except (OSError, ValueError):
                raise StateError("Could not read the relay notification summaries") from None
            return dict(document.roles)

    def save(self, summaries: Mapping[str, RoleSummary]) -> None:
        document = SummaryDocument(roles=dict(summaries))
        with self._lock:
            self._write(document.model_dump_json())

    def _write(self, serialized: str) -> None:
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
                temporary.write(f"{serialized}\n")
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_path, self._path)
        except OSError:
            if temporary_path is not None:
                with suppress(OSError):
                    temporary_path.unlink()
            raise StateError("Could not persist the relay notification summaries") from None
