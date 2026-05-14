"""
src/api_meta.py
──────────────────────────────────────────────────────
Read-only interface for the API metadata ledger written
by src/api_client.py after every live network response.
Also reads data/credit_ledger.json for locally-tracked
credit consumption (OpenRegister exposes no credit API).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_META_PATH    = _PROJECT_ROOT / "data" / "api_meta.json"
_LEDGER_PATH  = _PROJECT_ROOT / "data" / "credit_ledger.json"


def read_meta() -> dict[str, Any]:
    """Returns the latest API metadata dict, or an empty sentinel."""
    if not _META_PATH.exists():
        return {}
    try:
        return json.loads(_META_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def credits_pct(meta: dict) -> float | None:
    """Returns 0.0–1.0 credit usage fraction, or None if data absent."""
    total = meta.get("credits_total")
    remaining = meta.get("credits_remaining")
    if total and remaining is not None and total > 0:
        used = total - remaining
        return min(max(used / total, 0.0), 1.0)
    return None


def rate_status(meta: dict) -> tuple[str, str]:
    """
    Returns (status_label, color_hex).
    Green → healthy, Amber → caution (<20% remaining), Red → exhausted.
    """
    remaining = meta.get("rate_limit_remaining")
    total     = meta.get("rate_limit_total")
    if remaining is None:
        return "UNKNOWN", "#3a5068"
    if total and total > 0:
        pct = remaining / total
        if pct > 0.2:
            return "HEALTHY", "#00c8e0"
        if pct > 0.0:
            return "CAUTION", "#e8a020"
    return "EXHAUSTED", "#ef4444"


def read_credit_ledger() -> dict[str, Any]:
    """
    Returns the credit ledger dict with computed summary fields:
      total_credits     — plan limit (e.g. 5000)
      manual_offset     — credits used before local tracking began
      tracked_used      — credits counted by our pipeline since ledger created
      credits_used      — manual_offset + tracked_used
      credits_remaining — total_credits - credits_used
      used_pct          — 0.0–1.0 fraction used
    Returns sensible zeros if file absent or malformed.
    """
    try:
        raw = json.loads(_LEDGER_PATH.read_text(encoding="utf-8")) if _LEDGER_PATH.exists() else {}
    except (json.JSONDecodeError, OSError):
        raw = {}

    total    = int(raw.get("total_credits") or 0)
    offset   = int(raw.get("manual_offset") or 0)
    tracked  = int(raw.get("tracked_used") or 0)
    used     = offset + tracked
    remaining = max(total - used, 0)
    pct      = min(used / total, 1.0) if total > 0 else 0.0

    return {
        "total_credits":     total,
        "manual_offset":     offset,
        "tracked_used":      tracked,
        "credits_used":      used,
        "credits_remaining": remaining,
        "used_pct":          pct,
    }


def last_seen_age(meta: dict) -> str:
    """Human-readable age of the last recorded API call."""
    iso = meta.get("last_updated_iso")
    if not iso:
        return "never"
    try:
        ts = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        delta = datetime.now(timezone.utc) - ts
        s = int(delta.total_seconds())
        if s < 60:   return f"{s}s ago"
        if s < 3600: return f"{s // 60}m ago"
        return f"{s // 3600}h ago"
    except Exception:
        return "unknown"
