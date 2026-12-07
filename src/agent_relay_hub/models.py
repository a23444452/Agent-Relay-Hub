import unicodedata
from typing import Annotated, Literal, get_args

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

Actor = Literal["muse", "grok-bot", "lead", "reviewer", "worker", "scout", "all"]
MessageType = Literal["task", "answer", "report", "ping"]
ACTORS = frozenset(get_args(Actor))
MESSAGE_TYPES = frozenset(get_args(MessageType))
MAX_ID = (1 << 53) - 1


class Message(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True, strict=True)

    from_: Actor = Field(alias="from", min_length=1, max_length=64)
    to: Actor = Field(min_length=1, max_length=64)
    type: MessageType = Field(min_length=1, max_length=64)
    ref: str | None = None
    body: str

    @field_validator("from_", "to", "type")
    @classmethod
    def validate_short_text(cls, value: str) -> str:
        has_control = any(unicodedata.category(character) == "Cc" for character in value)
        if not value.strip() or has_control:
            raise ValueError("must not be blank or contain control characters")
        return value

    @field_validator("ref")
    @classmethod
    def validate_ref_size(cls, value: str | None) -> str | None:
        if value is not None and len(value.encode("utf-8")) > 2 * 1024:
            raise ValueError("must be at most 2 KiB of UTF-8")
        return value

    @field_validator("body")
    @classmethod
    def validate_body_size(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 64 * 1024:
            raise ValueError("must be at most 64 KiB of UTF-8")
        return value


class RoomMessage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", populate_by_name=True, strict=True)

    id: int = Field(ge=0, le=MAX_ID)
    from_: str = Field(alias="from")
    to: str
    type: str
    ref: str | None = None
    body: str
    ts: str | None = None
    contract_valid: bool = Field(default=True, exclude=True)

    @model_validator(mode="before")
    @classmethod
    def mark_contract_validity(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        marked = dict(value)
        marked["contract_valid"] = _contract_valid(value)
        return marked


class FetchResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", strict=True)

    room: str = Field(min_length=1, max_length=64)
    latest: int = Field(ge=0, le=MAX_ID)
    epoch: int = Field(ge=0, le=MAX_ID)
    messages: Annotated[tuple[RoomMessage, ...], BeforeValidator(tuple)]
    reset: bool = False


def _contract_valid(value: dict) -> bool:
    short_fields_valid = (
        _allowed_short_text(value.get("from", value.get("from_")), ACTORS),
        _allowed_short_text(value.get("to"), ACTORS),
        _allowed_short_text(value.get("type"), MESSAGE_TYPES),
    )
    ref = value.get("ref")
    body = value.get("body")
    ref_valid = ref is None or _utf8_size_at_most(ref, 2 * 1024)
    body_valid = _utf8_size_at_most(body, 64 * 1024)
    return all(short_fields_valid) and ref_valid and body_valid


def _allowed_short_text(value: object, allowed: frozenset[str]) -> bool:
    if not isinstance(value, str) or value not in allowed:
        return False
    has_control = any(unicodedata.category(character) == "Cc" for character in value)
    return 1 <= len(value) <= 64 and bool(value.strip()) and not has_control


def _utf8_size_at_most(value: object, limit: int) -> bool:
    return isinstance(value, str) and len(value.encode("utf-8")) <= limit
