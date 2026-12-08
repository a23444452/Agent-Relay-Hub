import asyncio
import os
import re
import stat
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field

from agent_relay_hub.models import MAX_ID, FetchResult, Message
from agent_relay_hub.state import Cursor, WatermarkStore, default_state_path

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class RoomClientError(Exception):
    pass


class ConfigurationError(RoomClientError):
    pass


class AuthenticationError(RoomClientError):
    pass


class RateLimitError(RoomClientError):
    pass


class ResponseError(RoomClientError):
    pass


class RoomTimeoutError(RoomClientError):
    pass


class RoomConnectionError(RoomClientError):
    pass


class _PostResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", strict=True)

    id: int = Field(ge=0, le=MAX_ID)


class RoomClient:
    def __init__(
        self,
        base_url: str | None = None,
        room: str | None = None,
        *,
        state_file: str | Path | None = None,
        secret_file: str | Path | None = None,
        timeout: float = 35.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        secret = _resolve_secret(secret_file)
        self._base_url = _validate_base_url(_setting(base_url, "RELAY_BASE_URL"), secret)
        self._room = _validate_room(_setting(room, "RELAY_ROOM") or "relay", secret)
        self._secret = secret
        state_path = state_file or os.environ.get("RELAY_STATE_FILE")
        self._store = WatermarkStore(state_path or default_state_path(self._room))
        self._cursor: Cursor | None = None
        self._client = httpx.AsyncClient(transport=transport, timeout=timeout)
        self._fetch_lock = asyncio.Lock()

    @property
    def cursor(self) -> Cursor:
        if self._cursor is None:
            self._cursor = self._store.load()
        return self._cursor

    async def __aenter__(self) -> "RoomClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def post(self, message: Message) -> int:
        response = await self._request(
            "POST", json_body=message.model_dump(by_alias=True, exclude_none=True)
        )
        return _parse_response(response, _PostResponse).id

    async def fetch(self, wait: int = 25) -> FetchResult:
        """Fetch the next page after the stored watermark, then persist the new one."""
        async with self._fetch_lock:
            result = await self.fetch_page(self.cursor, wait=wait)
            return self.commit_fetch(result)

    def commit_fetch(self, result: FetchResult) -> FetchResult:
        """Persist the watermark for a page fetched with ``fetch_page``."""
        cursor = next_cursor(self.cursor, result)
        self._store.save(cursor)
        self._cursor = cursor
        return result

    async def fetch_page(self, cursor: Cursor, wait: int = 25) -> FetchResult:
        """Fetch one page after ``cursor`` without reading or writing the watermark file."""
        _validate_wait(wait)
        params = {"after": str(cursor.after), "epoch": str(cursor.epoch), "wait": str(wait)}
        response = await self._request("GET", params=params)
        result = _parse_response(response, FetchResult)
        if result.room != self._room:
            raise ResponseError("Switchboard returned a response for another room")
        return result

    async def _request(
        self,
        method: str,
        *,
        params: dict[str, str] | None = None,
        json_body: dict[str, object] | None = None,
    ) -> httpx.Response:
        url = f"{self._base_url}/room/{self._room}/messages"
        headers = {"Authorization": f"Bearer {self._secret}"}
        try:
            response = await self._client.request(
                method,
                url,
                params=params,
                json=json_body,
                headers=headers,
                follow_redirects=False,
            )
        except httpx.TimeoutException:
            raise RoomTimeoutError("Switchboard request timed out") from None
        except httpx.RequestError:
            raise RoomConnectionError("Could not connect to the switchboard") from None
        _validate_status(response)
        return response


def next_cursor(cursor: Cursor, result: FetchResult) -> Cursor:
    """The watermark after ``result``: its last id, or the origin of a reset sequence."""
    if result.messages:
        after = result.messages[-1].id
    else:
        after = 0 if result.reset else cursor.after
    return Cursor(after=after, epoch=result.epoch)


def _setting(value: str | None, environment_name: str) -> str | None:
    return value if value is not None else os.environ.get(environment_name)


def _validate_base_url(value: str | None, secret: str) -> str:
    if not value:
        raise ConfigurationError("RELAY_BASE_URL is not configured")
    try:
        parsed = urlsplit(value)
        secure_or_loopback = parsed.scheme == "https" or (
            parsed.scheme == "http" and parsed.hostname in LOOPBACK_HOSTS
        )
        valid = (
            secure_or_loopback
            and bool(parsed.netloc)
            and parsed.username is None
            and parsed.password is None
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        valid = False
    if not valid or secret in value:
        raise ConfigurationError("The switchboard base URL is invalid")
    return value.rstrip("/")


def _validate_room(room: str, secret: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", room) or secret in room:
        raise ConfigurationError("The switchboard room name is invalid")
    return room


def _resolve_secret(secret_file: str | Path | None) -> str:
    environment_secret = os.environ.get("RELAY_ROOM_SECRET")
    configured_file = secret_file or os.environ.get("RELAY_ROOM_SECRET_FILE")
    if environment_secret is not None and configured_file:
        raise ConfigurationError(
            "RELAY_ROOM_SECRET and RELAY_ROOM_SECRET_FILE must not both be configured"
        )
    if environment_secret is not None:
        return _validate_secret(environment_secret)
    if configured_file:
        return read_secret_file(Path(configured_file).expanduser())
    raise ConfigurationError("RELAY_ROOM_SECRET is not configured")


def read_secret_file(path: Path) -> str:
    try:
        with path.open(encoding="utf-8") as secret_file:
            file_stat = os.fstat(secret_file.fileno())
            if not stat.S_ISREG(file_stat.st_mode) or stat.S_IMODE(file_stat.st_mode) != 0o600:
                raise ConfigurationError(
                    "The room secret file must be a regular file with mode 600"
                )
            if file_stat.st_uid != os.getuid():
                raise ConfigurationError("The room secret file must be owned by the current user")
            # ACL inspection has no reliable, portable stdlib API to enforce and test here.
            secret = secret_file.read().strip()
    except ConfigurationError:
        raise
    except OSError:
        raise ConfigurationError("Could not read the room secret file") from None
    return _validate_secret(secret)


def _validate_secret(secret: str) -> str:
    has_control = any(unicodedata.category(character) == "Cc" for character in secret)
    if not secret or secret.strip() != secret or has_control:
        raise ConfigurationError("The room secret is empty or invalid")
    return secret


def _validate_wait(wait: int) -> None:
    if isinstance(wait, bool) or not isinstance(wait, int) or not 0 <= wait <= 25:
        raise ValueError("wait must be an integer between 0 and 25")


def _validate_status(response: httpx.Response) -> None:
    if response.status_code == 401:
        raise AuthenticationError("Room authentication failed; check the configured credential")
    if response.status_code == 429:
        raise RateLimitError("Switchboard rate limit exceeded")
    if not 200 <= response.status_code < 300:
        raise ResponseError(f"Switchboard returned HTTP {response.status_code}")


def _parse_response[ResponseModel: BaseModel](
    response: httpx.Response, model: type[ResponseModel]
) -> ResponseModel:
    try:
        return model.model_validate(response.json())
    except ValueError:
        raise ResponseError("Switchboard returned an invalid response") from None
