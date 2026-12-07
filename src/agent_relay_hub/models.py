import unicodedata
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator

Actor = Literal["muse", "grok-bot", "lead", "reviewer", "worker", "scout", "all"]
MessageType = Literal["task", "answer", "report", "ping"]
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


class RoomMessage(Message):
    id: int = Field(ge=0, le=MAX_ID)


class FetchResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    room: str = Field(min_length=1, max_length=64)
    latest: int = Field(ge=0, le=MAX_ID)
    epoch: int = Field(ge=0, le=MAX_ID)
    messages: Annotated[tuple[RoomMessage, ...], BeforeValidator(tuple)]
    reset: bool = False
