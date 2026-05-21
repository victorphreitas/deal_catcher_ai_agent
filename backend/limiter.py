"""
Rate-limiter singleton — imported by main.py (middleware setup)
and by auth_router.py (per-route decorators).

Keeping the limiter in its own module prevents the circular-import that
would result from auth_router importing from main.py.
"""
from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
