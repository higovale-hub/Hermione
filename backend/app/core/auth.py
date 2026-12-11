"""Authentication service with JWT token creation and verification."""

import hashlib
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.database import get_db
from app.models.refresh_token import RefreshToken
from app.models.user import User

# HTTP Bearer scheme for extracting token from Authorization header
bearer_scheme = HTTPBearer()


class TokenPayload(BaseModel):
    """JWT token payload schema."""

    user_id: str
    email: str
    role: str | None = None
    token_type: str = "access"
    exp: datetime


class TokenPairResponse(BaseModel):
    """Response containing both access and refresh tokens."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"


def create_access_token(user_id: str, email: str, role: str) -> str:
    """Create a JWT access token with role claim.

    Args:
        user_id: The user's unique identifier.
        email: The user's email address.
        role: The user's role (owner/admin/user).

    Returns:
        Encoded JWT access token string.
    """
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.jwt_access_expiration_minutes
    )
    payload = {
        "user_id": user_id,
        "email": email,
        "role": role,
        "type": "access",
        "exp": expire,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_refresh_token_jwt(user_id: str, token_id: str) -> str:
    """Create a JWT refresh token.

    Args:
        user_id: The user's unique identifier.
        token_id: Unique identifier for this refresh token (for DB lookup).

    Returns:
        Encoded JWT refresh token string.
    """
    expire = datetime.now(timezone.utc) + timedelta(
        days=settings.jwt_refresh_expiration_days
    )
    payload = {
        "user_id": user_id,
        "token_id": token_id,
        "type": "refresh",
        "exp": expire,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def hash_token(token: str) -> str:
    """Create a SHA-256 hash of a token for secure storage.

    Args:
        token: The raw token string.

    Returns:
        Hex-encoded SHA-256 hash.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def create_token_pair(user: User, db: AsyncSession) -> TokenPairResponse:
    """Create an access/refresh token pair for a user.

    Stores the refresh token hash in the database. Enforces the 5-token limit
    by revoking the oldest active token if needed.

    Args:
        user: The authenticated user.
        db: Async database session.

    Returns:
        TokenPairResponse with both tokens.
    """
    # Create access token
    access_token = create_access_token(
        user_id=str(user.id), email=user.email, role=user.role
    )

    # Create refresh token
    token_id = str(uuid.uuid4())
    refresh_token = create_refresh_token_jwt(
        user_id=str(user.id), token_id=token_id
    )

    # Enforce 5-token limit: count active tokens for user
    result = await db.execute(
        select(RefreshToken)
        .where(
            RefreshToken.user_id == user.id,
            RefreshToken.is_revoked == False,  # noqa: E712
            RefreshToken.expires_at > datetime.now(timezone.utc),
        )
        .order_by(RefreshToken.created_at.asc())
    )
    active_tokens = result.scalars().all()

    if len(active_tokens) >= 5:
        # Revoke oldest token
        oldest = active_tokens[0]
        oldest.is_revoked = True

    # Store refresh token hash
    token_record = RefreshToken(
        id=uuid.UUID(token_id),
        user_id=user.id,
        token_hash=hash_token(refresh_token),
        expires_at=datetime.now(timezone.utc)
        + timedelta(days=settings.jwt_refresh_expiration_days),
    )
    db.add(token_record)
    await db.flush()

    return TokenPairResponse(
        access_token=access_token,
        refresh_token=refresh_token,
    )


def verify_token(token: str) -> TokenPayload:
    """Verify and decode a JWT token.

    Args:
        token: The JWT token string to verify.

    Returns:
        Decoded token payload.

    Raises:
        HTTPException: If the token is invalid or expired.
    """
    try:
        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
        user_id: str = payload.get("user_id")
        email: str = payload.get("email")
        exp = payload.get("exp")
        role = payload.get("role")
        token_type = payload.get("type", "access")

        if user_id is None or email is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token: missing claims",
                headers={"WWW-Authenticate": "Bearer"},
            )

        return TokenPayload(
            user_id=user_id,
            email=email,
            role=role,
            token_type=token_type,
            exp=datetime.fromtimestamp(exp, tz=timezone.utc),
        )
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )


def hash_password(password: str) -> str:
    """Hash a plain-text password using bcrypt.

    Args:
        password: The plain-text password to hash.

    Returns:
        Bcrypt-hashed password string.
    """
    password_bytes = password.encode("utf-8")
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password_bytes, salt)
    return hashed.decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plain-text password against a hashed password.

    Args:
        plain: The plain-text password to verify.
        hashed: The bcrypt-hashed password to compare against.

    Returns:
        True if the password matches, False otherwise.
    """
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """FastAPI dependency that verifies JWT and returns the user with current role from DB.

    Implements graceful upgrade for tokens without role claim.

    Args:
        credentials: HTTP Bearer credentials extracted from the Authorization header.
        db: Async database session.

    Returns:
        The authenticated User object with current role from database.

    Raises:
        HTTPException: If the token is invalid or the user is not found.
    """
    token_payload = verify_token(credentials.credentials)

    result = await db.execute(
        select(User).where(User.id == token_payload.user_id)
    )
    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user
