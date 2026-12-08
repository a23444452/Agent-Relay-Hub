from __future__ import annotations

import os
import stat
from pathlib import Path

ALLOWED_ROLES = frozenset({"lead", "reviewer", "worker", "scout"})


class TokenError(Exception):
    pass


def read_role_token(role: str | None) -> str:
    if role not in ALLOWED_ROLES:
        raise TokenError("RELAY_ROLE must be one of: lead, reviewer, worker, scout")
    token_root = Path(
        os.environ.get("RELAY_TOKEN_DIR") or Path.home() / ".config" / "openab-sb"
    ).expanduser()
    try:
        return _read_token(token_root / f"client-{role}.token")
    except (OSError, UnicodeError, TokenError):
        raise TokenError("could not read a valid token for the selected role") from None


def _read_token(path: Path) -> str:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        stream = os.fdopen(descriptor, encoding="utf-8")
    except Exception:
        os.close(descriptor)
        raise
    with stream:
        file_stat = os.fstat(stream.fileno())
        mode = stat.S_IMODE(file_stat.st_mode)
        if not stat.S_ISREG(file_stat.st_mode) or mode & ~0o600 or not mode & stat.S_IRUSR:
            raise TokenError("invalid token file type or permissions")
        if file_stat.st_uid != os.getuid():
            raise TokenError("invalid token file owner")
        token = stream.read().strip()
    if not token or any(character.isspace() for character in token):
        raise TokenError("empty or invalid token")
    return token
