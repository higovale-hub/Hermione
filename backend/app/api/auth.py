"""Authentication API endpoints."""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from jose import JWTError, jwt
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth import (
    create_token_pair,
    hash_password,
    hash_token,
    verify_password,
)
from app.core.rate_limiter import check_login_rate_limit
from app.models.database import get_db
from app.models.refresh_token import RefreshToken
from app.models.user import User, UserRole

logger = logging.getLogger(__name__)

router = APIRouter()


# --- Request/Response Schemas ---


class LoginRequest(BaseModel):
    email: str
    password: str


class RegisterRequest(BaseModel):
    email: str
    password: str
    name: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


# --- Endpoints ---


@router.post("/login", response_model=TokenResponse)
async def login(
    request: LoginRequest,
    http_request: Request,
    db: AsyncSession = Depends(get_db),
    _rate_limit: None = Depends(check_login_rate_limit),
):
    """Authenticate user with email/password and return JWT token pair."""
    normalized_email = request.email.strip().lower()
    result = await db.execute(
        select(User).where(func.lower(User.email) == normalized_email)
    )
    user = result.scalar_one_or_none()

    if user is None or not verify_password(request.password, user.hashed_password):
        logger.warning(
            "SECURITY: Failed login | ip=%s | email_attempted=%s | timestamp=%s",
            http_request.client.host if http_request.client else "unknown",
            "***",  # Don't log the email for privacy
            datetime.now(timezone.utc).isoformat(),
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_pair = await create_token_pair(user, db)
    return TokenResponse(
        access_token=token_pair.access_token,
        refresh_token=token_pair.refresh_token,
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(request: RegisterRequest, db: AsyncSession = Depends(get_db)):
    """Create user account and return JWT token pair.

    Returns 403 if registration is disabled.
    """
    # Check registration flag
    if not settings.registration_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Registro desabilitado",
        )

    # Check if email already exists (case-insensitive)
    normalized_email = request.email.strip().lower()
    result = await db.execute(
        select(User).where(func.lower(User.email) == normalized_email)
    )
    existing_user = result.scalar_one_or_none()

    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )

    # Create new user with default role
    hashed = hash_password(request.password)
    user = User(
        email=normalized_email,
        hashed_password=hashed,
        name=request.name,
        role=UserRole.USER.value,
    )
    db.add(user)
    await db.flush()

    token_pair = await create_token_pair(user, db)
    return TokenResponse(
        access_token=token_pair.access_token,
        refresh_token=token_pair.refresh_token,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(request: RefreshRequest, db: AsyncSession = Depends(get_db)):
    """Refresh access token using a valid refresh token.

    Implements token rotation: the old refresh token is invalidated
    and a new pair is issued. If a revoked token is reused (potential theft),
    all user's refresh tokens are invalidated.
    """
    # Decode refresh token JWT
    try:
        payload = jwt.decode(
            request.refresh_token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    # Validate token type
    if payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    token_id = payload.get("token_id")
    user_id = payload.get("user_id")

    if not token_id or not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    # Look up token in database by hash
    token_hash = hash_token(request.refresh_token)
    result = await db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    )
    stored_token = result.scalar_one_or_none()

    if stored_token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    # Check if token was already revoked (potential theft)
    if stored_token.is_revoked:
        # Revoke ALL tokens for this user (theft detection)
        logger.warning(
            "SECURITY: Refresh token reuse detected (possible theft) | user_id=%s | timestamp=%s",
            user_id,
            datetime.now(timezone.utc).isoformat(),
        )
        await db.execute(
            RefreshToken.__table__.update()
            .where(RefreshToken.user_id == stored_token.user_id)
            .values(is_revoked=True)
        )
        await db.flush()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token revoked",
        )

    # Check if token is expired
    if stored_token.expires_at < datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token expired",
        )

    # Revoke the current token (rotation)
    stored_token.is_revoked = True

    # Get user
    result = await db.execute(select(User).where(User.id == stored_token.user_id))
    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    # Issue new token pair
    token_pair = await create_token_pair(user, db)
    return TokenResponse(
        access_token=token_pair.access_token,
        refresh_token=token_pair.refresh_token,
    )
