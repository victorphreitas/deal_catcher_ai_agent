"""
Config service — safe .env read/write.

Extracted from app.py:safe_set_key() with no behavioural changes.
The write strategy (in-place, no atomic rename) is intentional: Docker
bind-mounts lose the file if the inode changes, so we overwrite in-place.
os.environ is always updated so the current process sees changes immediately.
"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any

from backend.config import ENV_PATH

logger = logging.getLogger(__name__)


def safe_set_key(env_path: str | Path, key: str, value: str) -> None:
    """Write KEY=value into a .env file without atomic rename.

    Replaces an existing KEY=... line if present; otherwise appends.
    Also updates os.environ so the running process sees the new value
    immediately — no server restart needed for subsequent os.getenv() calls.
    """
    os.environ[key] = value
    try:
        path = Path(env_path)
        try:
            content = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            content = ""

        pattern = rf"^{re.escape(key)}=.*$"
        new_line = f"{key}={value}"

        if re.search(pattern, content, re.MULTILINE):
            content = re.sub(pattern, new_line, content, flags=re.MULTILINE)
        else:
            content = content.rstrip("\n") + f"\n{new_line}\n"

        path.write_text(content, encoding="utf-8")
    except OSError as exc:
        # .env is read-only or a bind-mount with restricted permissions.
        # os.environ was already updated — the session works now, but this
        # value will NOT survive a container restart. For JWT_SECRET this
        # means all cookies are invalidated on the next restart.
        logger.critical(
            "Failed to persist %s to %s: %s — value is in-memory only and "
            "will be lost on restart.",
            key, env_path, exc,
        )


def _bool_to_env(value: bool) -> str:
    return "true" if value else "false"


def _int_to_env(value: int) -> str:
    return str(value)


def write_config(updates: dict[str, Any], env_path: str | Path = ENV_PATH) -> None:
    """Write multiple config values to .env in one call.

    Accepts native Python types (bool, int, str) and serialises them to the
    string format that main.py and src/api_client.py expect when they call
    os.getenv().

    Raises:
        ValueError: if a value cannot be serialised.
    """
    for key, value in updates.items():
        if value is None:
            continue
        if isinstance(value, bool):
            serialised = _bool_to_env(value)
        elif isinstance(value, int):
            serialised = _int_to_env(value)
        elif isinstance(value, str):
            serialised = value
        else:
            raise ValueError(f"Cannot serialise config key {key!r} with type {type(value)}")
        safe_set_key(env_path, key.upper(), serialised)


def read_env_str(key: str, default: str = "") -> str:
    """Read a string env var, always from os.getenv() for live visibility."""
    return (os.getenv(key) or default).strip()


def read_env_int(key: str, default: int) -> int:
    """Read an integer env var with a fallback default."""
    raw = (os.getenv(key) or "").strip().strip("'\"")
    try:
        return int(raw) if raw else default
    except (ValueError, TypeError):
        return default


def read_env_bool(key: str, default: bool) -> bool:
    """Read a boolean env var ('true'/'1'/'yes' → True)."""
    raw = (os.getenv(key) or "").strip().lower()
    if not raw:
        return default
    return raw in ("true", "1", "yes")
