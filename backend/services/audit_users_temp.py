"""
Temporary read-only audit script — lists all registered users.
Run from the project root:
    python -m backend.services.audit_users_temp
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

# Ensure project root is on sys.path so src.auth_db resolves correctly.
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv
load_dotenv(PROJECT_ROOT / ".env", override=False)

from sqlalchemy import select
from src.auth_db import get_engine, users_table


def _fmt_ts(unix_ts: int | None) -> str:
    if not unix_ts:
        return "—"
    return datetime.fromtimestamp(unix_ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def main() -> None:
    engine = get_engine()
    with engine.connect() as conn:
        rows = conn.execute(
            select(
                users_table.c.id,
                users_table.c.email,
                users_table.c.is_admin,
                users_table.c.is_active,
                users_table.c.created_at,
            ).order_by(users_table.c.id)
        ).fetchall()

    if not rows:
        print("No users currently found in the database.")
        return

    col_w = {"id": 4, "email": 36, "admin": 7, "active": 7, "created": 22}
    sep   = "─" * (sum(col_w.values()) + len(col_w) * 3 + 1)
    hdr   = (
        f"│ {'ID':<{col_w['id']}} │ {'Email':<{col_w['email']}} │"
        f" {'is_admin':<{col_w['admin']}} │ {'active':<{col_w['active']}} │"
        f" {'Created (UTC)':<{col_w['created']}} │"
    )

    print(f"\n┌{sep}┐")
    print(hdr)
    print(f"├{sep}┤")
    for r in rows:
        admin_flag  = "✓ YES" if r.is_admin  else "  no"
        active_flag = "✓ YES" if r.is_active else "  no"
        print(
            f"│ {r.id:<{col_w['id']}} │ {r.email:<{col_w['email']}} │"
            f" {admin_flag:<{col_w['admin']}} │ {active_flag:<{col_w['active']}} │"
            f" {_fmt_ts(r.created_at):<{col_w['created']}} │"
        )
    print(f"└{sep}┘")
    print(f"  Total: {len(rows)} user(s)\n")


if __name__ == "__main__":
    main()
