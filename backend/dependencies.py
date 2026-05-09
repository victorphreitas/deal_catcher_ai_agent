"""
FastAPI dependencies — shared across all routers.

get_current_user: validates dc_api_token cookie (JWT + SQLite session check).
require_admin:    requires user.email == settings.admin_email.
get_auth_service: singleton AuthService backed by the project's auth.db.
"""
from __future__ import annotations

import os
from functools import lru_cache

from fastapi import Depends, HTTPException, Request, status
from jose import JWTError, jwt

from backend.config import settings
from src.auth_db import init_db
from src.auth_service import AuthService, UserRecord

ALGORITHM = "HS256"
COOKIE_NAME = "dc_api_token"   # distinct from Streamlit's dc_session_token


@lru_cache(maxsize=1)
def _build_auth_service() -> AuthService:
    return AuthService(engine=init_db())


def get_auth_service() -> AuthService:
    """FastAPI dependency — returns the singleton AuthService."""
    return _build_auth_service()


def _jwt_secret() -> str:
    # Read live from os.environ so the lifespan-generated value is visible
    # before the Settings singleton was constructed.
    return os.getenv("JWT_SECRET") or settings.jwt_secret


async def get_current_user(
    request: Request,
    auth: AuthService = Depends(get_auth_service),
) -> UserRecord:
    """Validate the httpOnly JWT cookie; return the active UserRecord or 401."""
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = jwt.decode(token, _jwt_secret(), algorithms=[ALGORITHM])
        session_token: str = payload.get("session_token", "")
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
        )

    user = auth.verify_session(session_token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please sign in again.",
        )
    return user


async def require_admin(
    user: UserRecord = Depends(get_current_user),
) -> UserRecord:
    """Restrict endpoint to the admin email configured in settings."""
    if user.email != settings.admin_email:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required.",
        )
    return user
