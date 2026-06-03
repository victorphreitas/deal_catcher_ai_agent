"""
Auth router — wraps src/auth_service.py behind a JWT + httpOnly cookie layer.

Endpoints:
  POST /api/auth/signup          — register + auto sign-in
  POST /api/auth/signin          — authenticate
  POST /api/auth/signout         — revoke session + clear cookie
  POST /api/auth/refresh         — re-issue cookie (reset max_age)
  POST /api/auth/reset-request   — trigger password-reset email
  POST /api/auth/reset-complete  — validate token + set new password

No bcrypt or SQLite logic lives here — all delegated to AuthService.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from jose import JWTError, jwt
from pydantic import BaseModel, EmailStr

from backend.config import settings
from backend.dependencies import ALGORITHM, COOKIE_NAME, get_auth_service, get_current_user
from backend.limiter import limiter
from src.auth_service import SESSION_TTL_SECONDS, AuthService, UserRecord

router = APIRouter(prefix="/auth", tags=["auth"])

_SECURE = settings.app_base_url.startswith("https://")


# ── Pydantic schemas ──────────────────────────────────────────────────────────

class SignUpRequest(BaseModel):
    email: EmailStr
    password: str


class SignInRequest(BaseModel):
    email: EmailStr
    password: str


class ResetRequestBody(BaseModel):
    email: str


class ResetCompleteBody(BaseModel):
    token: str
    new_password: str


class UserResponse(BaseModel):
    id: int
    email: str
    is_admin: bool


class MessageResponse(BaseModel):
    message: str


# ── Internal helpers ──────────────────────────────────────────────────────────

def _jwt_secret() -> str:
    return os.getenv("JWT_SECRET") or settings.jwt_secret


def _user_response(user: UserRecord) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        is_admin=user.is_admin,
    )


def _make_jwt(user_id: int, email: str, session_token: str) -> str:
    # JWT exp mirrors the DB session TTL; revocation is authoritative at the DB layer.
    payload = {
        "sub": str(user_id),
        "email": email,
        "session_token": session_token,
        "exp": int(datetime.now(timezone.utc).timestamp()) + SESSION_TTL_SECONDS,
        "iat": int(datetime.now(timezone.utc).timestamp()),
    }
    return jwt.encode(payload, _jwt_secret(), algorithm=ALGORITHM)


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        secure=_SECURE,
        samesite="lax",
        max_age=SESSION_TTL_SECONDS,   # 30 days — extended on each /refresh call
    )


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(key=COOKIE_NAME, httponly=True, secure=_SECURE, samesite="lax")


# ── Routes ────────────────────────────────────────────────────────────────────

@router.post(
    "/signup",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new account",
)
@limiter.limit("5/minute")
async def signup(
    request: Request,
    body: SignUpRequest,
    response: Response,
    auth: AuthService = Depends(get_auth_service),
) -> UserResponse:
    ok, msg, session = auth.sign_up(body.email, body.password)
    if not ok or session is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)

    user = auth.verify_session(session.token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Konto erstellt, aber Sitzungsverifizierung fehlgeschlagen.",
        )

    _set_cookie(response, _make_jwt(user.id, user.email, session.token))
    return _user_response(user)


@router.post(
    "/signin",
    response_model=UserResponse,
    summary="Authenticate an existing account",
)
@limiter.limit("10/minute")
async def signin(
    request: Request,
    body: SignInRequest,
    response: Response,
    auth: AuthService = Depends(get_auth_service),
) -> UserResponse:
    ok, msg, session = auth.sign_in(body.email, body.password)
    if not ok or session is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=msg)

    user = auth.verify_session(session.token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Angemeldet, aber Sitzungsverifizierung fehlgeschlagen.",
        )

    _set_cookie(response, _make_jwt(user.id, user.email, session.token))
    return _user_response(user)


@router.post(
    "/signout",
    response_model=MessageResponse,
    summary="Revoke session and clear auth cookie",
)
async def signout(
    request: Request,
    response: Response,
    auth: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        try:
            payload = jwt.decode(token, _jwt_secret(), algorithms=[ALGORITHM])
            session_token: str = payload.get("session_token", "")
            if session_token:
                auth.sign_out(session_token)
        except (JWTError, Exception):
            pass   # malformed token — clear the cookie anyway
    _clear_cookie(response)
    return MessageResponse(message="Erfolgreich abgemeldet.")


@router.post(
    "/refresh",
    response_model=UserResponse,
    summary="Re-issue auth cookie (resets max_age)",
)
async def refresh(
    request: Request,
    response: Response,
    user: UserRecord = Depends(get_current_user),
) -> UserResponse:
    # get_current_user already validated JWT + DB session.
    # Re-decode to extract session_token without another DB round-trip.
    raw = request.cookies[COOKIE_NAME]
    payload = jwt.decode(raw, _jwt_secret(), algorithms=[ALGORITHM])
    session_token: str = payload["session_token"]

    _set_cookie(response, _make_jwt(user.id, user.email, session_token))
    return _user_response(user)


@router.post(
    "/reset-request",
    response_model=MessageResponse,
    summary="Request a password-reset email",
)
async def reset_request(
    body: ResetRequestBody,
    auth: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    # Intentionally fire-and-forget; AuthService never reveals whether the email exists.
    auth.request_password_reset(body.email)
    return MessageResponse(
        message="Falls diese E-Mail-Adresse registriert ist, wurde ein Reset-Link gesendet."
    )


@router.post(
    "/reset-complete",
    response_model=MessageResponse,
    summary="Complete password reset using a valid token",
)
async def reset_complete(
    body: ResetCompleteBody,
    auth: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    ok, msg = auth.complete_password_reset(body.token, body.new_password)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)
    return MessageResponse(message=msg)
