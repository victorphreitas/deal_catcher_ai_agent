"""
FastAPI dependencies — shared across all routers.

get_current_user: validates dc_api_token cookie (JWT + DB session check).
require_admin:    requires user.is_admin == True (DB column, not env-var).
get_auth_service: singleton AuthService using the shared ORM engine.
"""
from __future__ import annotations

import os
from functools import lru_cache

from fastapi import Depends, HTTPException, Request, status
from jose import JWTError, jwt

from backend.config import settings
from backend.database import engine as _db_engine
from src.auth_db import init_db
from src.auth_service import AuthService, UserRecord

ALGORITHM = "HS256"
COOKIE_NAME = "dc_api_token"   # distinct from Streamlit's dc_session_token


@lru_cache(maxsize=1)
def _build_auth_service() -> AuthService:
    # Pass the shared ORM engine so auth and North Data queries share one pool.
    return AuthService(engine=init_db(engine=_db_engine))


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
            detail="Nicht authentifiziert.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = jwt.decode(token, _jwt_secret(), algorithms=[ALGORITHM])
        session_token: str = payload.get("session_token", "")
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Ungültiger oder abgelaufener Token.",
        )

    user = auth.verify_session(session_token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sitzung abgelaufen. Bitte erneut anmelden.",
        )
    return user


async def require_admin(
    user: UserRecord = Depends(get_current_user),
) -> UserRecord:
    """Restrict endpoint to users with is_admin=True in the database."""
    if not user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administratorzugriff erforderlich.",
        )
    return user
